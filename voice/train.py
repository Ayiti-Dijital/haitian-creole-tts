"""Teach the voice with the recordings.

    python3 -m voice.train                 checks the recordings, then learns
    python3 -m voice.train --minutes 60    stops by itself after one hour

It continues where it stopped the last time. Stop it with Ctrl+C or in the studio:
it finishes the current step and saves. All results are in runs/<name>/:

    metrics.jsonl  one line per report, for the dashboard
    samples/       what the voice says on the way
    voice.pt       the voice as it is now
    last.pt        everything needed to continue
"""

import argparse
import itertools
import json
import os
import signal
import sys
import time
from pathlib import Path

os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")  # the Mac's processor helps its graphics chip

import soundfile
import torch
import torch.nn.functional as F

from voice.base import get_base
from voice.data import SYMBOL_COUNT, Clips, Mel, hide_fill, picture
from voice.model import HOP, SEGMENT, Judge, Voice
from voice.prepare import LEAST, ROOT, SAMPLE_RATE, prepare


def pick_device() -> str:
    return "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"


def cut(audio: torch.Tensor, start: torch.Tensor) -> torch.Tensor:
    """The piece of each recording that the voice has just practised."""
    place = start[:, None] * HOP + torch.arange(SEGMENT * HOP, device=audio.device)
    return audio.gather(1, place)[:, None]


class Trainer:
    def __init__(self, run: Path, clips: Clips, steps: int, batch: int = 8, rate: float = 1e-4,
                 base: Path | None = None, device: str | None = None):
        self.run, self.steps, self.batch, self.device = run, steps, batch, device or pick_device()
        self.voice, self.judge = Voice(SYMBOL_COUNT).to(self.device), Judge().to(self.device)
        self.mel = Mel().to(self.device)
        # Each "knob" moves a little against its gradient: the direction that makes the mistake bigger.
        settings = {"lr": rate, "betas": (0.8, 0.99), "eps": 1e-9}
        self.voice_step = torch.optim.AdamW(self.voice.parameters(), **settings)
        self.judge_step = torch.optim.AdamW(self.judge.parameters(), **settings)
        self.step, self.stop = 0, False
        # Every 20th clip is never used for learning. It shows if the voice also works on new sentences.
        self.check = [clip for i, clip in enumerate(clips) if i % 20 == 5][:16]
        self.lessons = [clip for i, clip in enumerate(clips) if i % 20 != 5]
        (run / "samples").mkdir(parents=True, exist_ok=True)
        if (run / "last.pt").is_file():
            self.load(run / "last.pt")
        elif base:
            parts = torch.load(base, map_location=self.device, weights_only=True)
            self.voice.load_state_dict(parts["voice"])
            self.judge.load_state_dict(parts["judge"])

    def parts(self) -> dict:
        return {"voice": self.voice, "judge": self.judge,
                "voice_step": self.voice_step, "judge_step": self.judge_step}

    def load(self, file: Path) -> None:
        saved = torch.load(file, map_location=self.device, weights_only=True)
        for name, part in self.parts().items():
            part.load_state_dict(saved[name])
        self.step = saved["step"]

    def save(self) -> None:
        """Written next to the old file first, so a crash never destroys the last one."""
        everything = {name: part.state_dict() for name, part in self.parts().items()} | {"step": self.step}
        for name, content in (("last.pt", everything), ("voice.pt", {"voice": everything["voice"]})):
            torch.save(content, self.run / f"{name}.new")
            (self.run / f"{name}.new").replace(self.run / name)

    def batches(self):
        """Mix the clips anew in every round, without end."""
        while True:
            order = torch.randperm(len(self.lessons)).tolist()
            for i in range(0, len(order), self.batch):
                yield [self.lessons[j] for j in order[i : i + self.batch]]

    def listen(self, clips: list) -> tuple:
        """Let the voice try a batch. Returns the made piece, the real piece and the mistakes."""
        batch = {name: value.to(self.device) for name, value in Clips.batch(clips).items()}
        exact = hide_fill(picture(batch["audio"]), batch["lengths"])
        made, start, kl, length_error = self.voice(batch["ids"], batch["id_lengths"], exact, batch["lengths"])
        real = cut(batch["audio"], start)
        difference = F.l1_loss(self.mel(picture(made[:, 0])), self.mel(picture(real[:, 0])))
        return made, real, 45 * difference + kl + length_error

    def learn(self, clips: list) -> torch.Tensor:
        """One learning step."""
        self.voice.train()
        made, real, mistakes = self.listen(clips)

        # 1. The judge learns: a recording is 1, a made sound is 0.
        judge_loss = sum(((r[-1] - 1) ** 2).mean() + (m[-1] ** 2).mean()
                         for r, m in zip(self.judge(real), self.judge(made.detach())))
        self.move(self.judge_step, judge_loss)

        # 2. The voice learns: fewer mistakes, and the judge should say 1.
        self.judge.requires_grad_(False)
        heard_real, heard_made = self.judge(real), self.judge(made)
        fool = sum(((m[-1] - 1) ** 2).mean() for m in heard_made)
        same = 2 * sum(F.l1_loss(b, a.detach()) for r, m in zip(heard_real, heard_made)
                       for a, b in zip(r[:-1], m[:-1]))
        self.move(self.voice_step, mistakes + fool + same)
        self.judge.requires_grad_(True)
        return mistakes.detach()

    @staticmethod
    def move(optimizer: torch.optim.Optimizer, loss: torch.Tensor) -> None:
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_([p for g in optimizer.param_groups for p in g["params"]], 1000.0)
        optimizer.step()

    @torch.no_grad()
    def exam(self) -> float | None:
        """The mistakes on sentences it never learned. The same dice each time, to compare fairly."""
        if not self.check:
            return None
        self.voice.eval()
        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(0)
            return sum(self.listen([clip])[2].item() for clip in self.check) / len(self.check)

    @torch.no_grad()
    def speak(self, count: int = 4) -> None:
        self.voice.eval()
        for name, ids, _ in (self.check + self.lessons)[:count]:
            sound = self.voice.speak(ids[None].to(self.device)).cpu().numpy()
            soundfile.write(self.run / "samples" / f"step_{self.step:06}_{name}.wav", sound, SAMPLE_RATE)

    def config(self, running: bool) -> None:
        (self.run / "config.json").write_text(json.dumps(
            {"steps": self.steps, "running": running, "clips": len(self.lessons), "device": self.device}))

    def report(self, losses: list) -> None:
        loss, check = torch.stack(losses).mean().item(), self.exam()
        if not loss < float("inf"):
            raise SystemExit("The numbers exploded. Start again with a smaller --rate, such as 0.00005.")
        with (self.run / "metrics.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps({"step": self.step, "loss": loss, "check_loss": check, "time": time.time()}) + "\n")
        print(f"step {self.step}  mistakes {loss:.1f}" + (f"  on new sentences {check:.1f}" if check else ""), flush=True)

    def train(self, report: int = 25, save: int = 500, minutes: float = 0) -> None:
        end = time.time() + minutes * 60 if minutes else float("inf")
        stop_file = self.run / "stop"
        self.config(running=True)
        losses, saved = [], self.step
        try:
            if self.step == 0:
                self.speak()  # how it sounds before it learned anything
            for clips in itertools.takewhile(lambda _: self.step < self.steps, self.batches()):
                losses.append(self.learn(clips))
                self.step += 1
                if self.step % report == 0:
                    self.report(losses)
                    losses = []
                if self.step % save == 0:
                    self.speak()
                    self.save()
                    saved = self.step
                if self.stop or stop_file.exists() or time.time() > end:
                    break
            if saved != self.step:
                if losses:
                    self.report(losses)
                self.speak()
                self.save()
        finally:
            stop_file.unlink(missing_ok=True)
            self.config(running=False)


def main() -> None:
    parser = argparse.ArgumentParser(description="Teach the voice with the recordings.")
    parser.add_argument("--name", default="wanga-neges", help="the folder in runs/")
    parser.add_argument("--steps", type=int, default=20000)
    parser.add_argument("--batch", type=int, default=8, help="sentences per step; use 4 if memory is full")
    parser.add_argument("--rate", type=float, default=1e-4, help="how far the knobs move in one step")
    parser.add_argument("--minutes", type=float, default=0, help="stop by itself after this time")
    args = parser.parse_args()
    run, folder = ROOT / "runs" / args.name, ROOT / "data" / "prepared"
    (run / "stop").unlink(missing_ok=True)
    prepare(ROOT / "script" / "pilot.tsv", ROOT / "data" / "raw", folder)
    clips = Clips(folder)
    if len(clips) < LEAST:
        sys.exit(f"Only {len(clips)} good recordings. Record at least {LEAST} first.")
    trainer = Trainer(run, clips, args.steps, args.batch, args.rate, get_base())
    if trainer.step >= args.steps:
        sys.exit(f"All {args.steps} steps are done. To go on: python3 -m voice.train --steps {args.steps + 10000}")
    print(f"Learning from {len(trainer.lessons)} recordings on {trainer.device}, from step {trainer.step}.", flush=True)

    def ask_to_stop(*_) -> None:
        trainer.stop = True

    signal.signal(signal.SIGINT, ask_to_stop)
    signal.signal(signal.SIGTERM, ask_to_stop)
    trainer.train(minutes=args.minutes)


if __name__ == "__main__":
    main()

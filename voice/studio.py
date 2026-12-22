"""The recording studio: the server behind the Angular app in studio/.

    python3 -m voice.studio

It runs only on this computer. The app shows the sentences of script/pilot.tsv,
saves corrected texts there and corrected pronunciations in
lexicon/exceptions.tsv, and saves recordings in data/raw/ (never in git).
The page "Sons" checks the sounds of lexicon/sounds.json; its answers and
recordings stay in data/studio.json and data/sounds/.
"""

import argparse
import json
import mimetypes
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
from functools import lru_cache
from http.server import ThreadingHTTPServer
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import unquote, urlsplit

from kreyol.g2p import TOKEN, load_lexicon, text_to_phones, word_to_phones
from kreyol.normalize import normalize_text
from kreyol.phones import PHONES, PUNCTUATION
from voice.dashboard import handler, newest_run, read_run
from voice.prepare import LEAST, ROOT, load_clip, read_script

RUN = "wanga-neges"  # the folder in runs/ where the training of the studio is
LOCAL = ("localhost", "127.0.0.1")
MAX_BYTES = 50_000_000
SAMPLE = re.compile(r"step_(\d+)_(.+)\.wav")  # step_012000_clip_0007.wav


def write(path: Path, content: str | bytes) -> None:
    """Write a file completely or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(path.name + ".new")
    draft.write_bytes(content.encode() if isinstance(content, str) else content)
    draft.replace(path)


def need_wav(data: bytes) -> None:
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("The recording is not a WAV file.")


class Studio:
    def __init__(self, root: Path = ROOT):
        self.script = root / "script" / "pilot.tsv"
        self.lexicon_file = root / "lexicon" / "exceptions.tsv"
        self.sounds_file = root / "lexicon" / "sounds.json"
        self.raw = root / "data" / "raw"
        self.sound_takes = root / "data" / "sounds"
        self.reviews_file = root / "data" / "studio.json"
        self.runs = root / "runs"
        self.app = root / "studio" / "dist" / "studio" / "browser"
        self.lock = threading.Lock()
        self.process: subprocess.Popen | None = None

    def reviews(self) -> dict:
        if not self.reviews_file.is_file():
            return {"checked": {}, "trials": {}}
        return json.loads(self.reviews_file.read_text(encoding="utf-8"))

    def clips(self) -> list[dict]:
        lexicon, checked = load_lexicon(self.lexicon_file), self.reviews()["checked"]
        return [self.clip(name, text, lexicon, checked.get(name) == text)
                for name, text in read_script(self.script)]

    def clip(self, name: str, text: str, lexicon: dict, checked: bool) -> dict:
        path = self.raw / name
        note = path.with_suffix(".txt")
        stamps = tuple(f.stat().st_mtime_ns if f.is_file() else 0 for f in (path, note))
        words = [{"word": word, "phones": " ".join(word_to_phones(word, lexicon)),
                  "corrected": word.lower() in lexicon} for word in self.words(text)]
        errors, warnings = check_clip(path, text, stamps, tuple((w, tuple(p)) for w, p in lexicon.items()))
        status = ("missing" if not path.is_file() else "changed" if "text changed" in " ".join(errors)
                  else "problem" if errors else "ready")
        return {"name": name, "text": text, "checked": checked, "words": words, "status": status,
                "notes": [] if status == "missing" else [*errors, *warnings], "version": str(stamps[0])}

    def words(self, text: str) -> list[str]:
        return [t for t in TOKEN.findall(normalize_text(text)) if t not in PUNCTUATION]

    def clean(self, text: str) -> str:
        """The text on one line; raises ValueError when the rules cannot read it."""
        text = " ".join(str(text).split())
        words = self.words(text)
        if not words or len(text) > 300:
            raise ValueError("Write a sentence of 1 to 300 characters.")
        for word in words:
            word_to_phones(word)
        return text

    def text_of(self, name: str) -> str:
        return dict(read_script(self.script))[name]  # KeyError: no such clip

    def add(self, text: str) -> None:
        text = self.clean(text)
        numbers = [int(m[1]) for name, _ in read_script(self.script) if (m := re.match(r"clip_(\d+)", name))]
        old = self.script.read_text(encoding="utf-8")
        write(self.script, f"{old.rstrip()}\nclip_{max(numbers, default=0) + 1:04}.wav\t{text}\n")

    def edit(self, name: str, text: str, checked: bool) -> None:
        self.text_of(name)
        text = self.clean(text)
        lines = self.script.read_text(encoding="utf-8").splitlines()
        write(self.script, "\n".join(f"{name}\t{text}" if line.split("\t")[0] == name else line
                                     for line in lines) + "\n")
        reviews = self.reviews()
        reviews["checked"].pop(name, None)
        if checked:
            reviews["checked"][name] = text
        write(self.reviews_file, json.dumps(reviews, ensure_ascii=False, indent=1))

    def record(self, name: str, wav: bytes, text: str) -> None:
        self.text_of(name)
        need_wav(wav)
        path = self.raw / name
        if path.is_file():  # keep the earlier take
            write(self.raw.parent / "takes" / f"{path.stem}-{time.time_ns()}.wav", path.read_bytes())
        write(path, wav)
        write(path.with_suffix(".txt"), text)

    def keep(self, name: str) -> None:
        """The person says: the recording still fits the corrected text."""
        write((self.raw / name).with_suffix(".txt"), self.text_of(name))

    def pronounce(self, word: str, phones: str) -> None:
        """Save how a word sounds; empty phones go back to the spelling rules."""
        word = unicodedata.normalize("NFC", str(word)).lower()
        if not re.fullmatch(r"[^\W\d_]+", word):
            raise ValueError("That is not one word.")
        sounds = unicodedata.normalize("NFC", str(phones)).split()
        if unknown := [p for p in sounds if p not in PHONES]:
            raise ValueError(f"Unknown sound: {' '.join(unknown)}")
        lines = [line for line in self.lexicon_file.read_text(encoding="utf-8").splitlines()
                 if line.split("\t")[0].strip().lower() != word]
        if sounds:
            lines.append(f"{word}\t{' '.join(sounds)}\t# corrected in the studio")
        write(self.lexicon_file, "\n".join(lines) + "\n")

    def sounds(self) -> list[dict]:
        """The sounds and rules to check. Each word has the person's answer, wherever it stands."""
        lexicon, reviews = load_lexicon(self.lexicon_file), self.reviews()
        answers, added = reviews.get("words", {}), reviews.get("added", {})
        found = []
        for sound in json.loads(self.sounds_file.read_text(encoding="utf-8")):
            words = sound["words"] + [{"word": word, "file": ""} for word in added.get(sound["id"], [])]
            for word in words:
                take = self.sound_take(word["word"])
                word.update({"phones": " ".join(text_to_phones(word["word"], lexicon)), "verdict": "", "note": "",
                             **answers.get(word["word"], {}),
                             "version": str(take.stat().st_mtime_ns) if take.is_file() else ""})
            found.append({**sound, "words": words})
        return found

    def sound_take(self, word: str) -> Path:
        return self.sound_takes / f"{word}.wav"

    def need_word(self, word: str) -> None:
        if not any(word == known["word"] for sound in self.sounds() for known in sound["words"]):
            raise KeyError(word)

    def add_word(self, sound: str, word: str, remove: bool) -> None:
        """Add a similar word to a sound, or take an added one away; its recording stays on the disk."""
        words = {s["id"]: [w["word"] for w in s["words"]] for s in self.sounds()}[sound]  # KeyError: no such sound
        word = " ".join(unicodedata.normalize("NFC", str(word)).lower().split())
        if not re.fullmatch(r"[^\W\d_]+( [^\W\d_]+){0,3}", word) or len(word) > 40:
            raise ValueError("Écris un mot, avec des lettres seulement.")
        text_to_phones(word)  # ValueError: the rules cannot read it
        reviews = self.reviews()
        added = reviews.setdefault("added", {}).setdefault(sound, [])
        if remove and word in added:
            added.remove(word)
        elif not remove and word not in words:
            added.append(word)
        write(self.reviews_file, json.dumps(reviews, ensure_ascii=False, indent=1))

    def judge_word(self, word: str, change: dict) -> None:
        """Save the verdict, the note, or both."""
        self.need_word(word)
        if change.get("verdict", "") not in ("", "good", "wrong"):
            raise ValueError("Choose good or wrong.")
        reviews = self.reviews()
        answer = reviews.setdefault("words", {}).setdefault(word, {})
        answer.update({key: str(change[key])[:500] for key in ("verdict", "note") if key in change})
        write(self.reviews_file, json.dumps(reviews, ensure_ascii=False, indent=1))

    def record_word(self, word: str, wav: bytes) -> None:
        self.need_word(word)
        need_wav(wav)
        write(self.sound_take(word), wav)

    def trials(self) -> list[dict]:
        run = newest_run(self.runs)
        texts, reviews = dict(read_script(self.script)), self.reviews()["trials"]
        found = []
        for file in run.glob("samples/*.wav") if run else ():
            if match := SAMPLE.fullmatch(file.name):
                clip = match[2] + ".wav"
                review = reviews.get(f"{run.name}/{file.name}", {})
                found.append({"name": file.name, "run": run.name, "step": int(match[1]), "clip": clip,
                              "text": texts.get(clip, match[2]), "verdict": review.get("verdict", ""),
                              "note": review.get("note", ""), "words": review.get("words", [])})
        return sorted(found, key=lambda t: (-t["step"], t["clip"]))

    def training(self) -> dict:
        """How far the newest training is, with at most 200 points of its curve."""
        run = read_run(self.runs)
        metrics = run["metrics"]
        thin = max(1, len(metrics) // 200)
        last = metrics[-1] if metrics else {"step": 0, "time": 0}
        ended = self.process.poll() if self.process else 0
        log = self.runs / "training.log"
        lines = log.read_text(encoding="utf-8").split("\n") if self.process and log.is_file() else []
        said = next((line.strip() for line in reversed(lines) if line.strip()), "")
        # A training that this studio did not start is seen by its newest report.
        running = ended is None or (run["running"] and run["now"] - last["time"] < 120)
        return {"name": run["name"], "step": last["step"], "steps": run["steps"], "running": running,
                "stopping": running and (self.runs / RUN / "stop").is_file(),
                "message": said[:300] if ended is None or ended else "",
                "points": [[m["step"], m["loss"], m.get("check_loss")] for m in metrics[:-1:thin] + metrics[-1:]]}

    def start(self) -> None:
        """Start the training as a program of its own: it goes on when the studio is closed."""
        if self.training()["running"]:
            raise ValueError("The AI is already learning.")
        ready = sum(clip["status"] == "ready" for clip in self.clips())
        if ready < LEAST:
            raise ValueError(f"Record at least {LEAST} good sentences first. You have {ready}.")
        if not find_spec("torch"):
            raise ValueError("Install the training tools first: pip install -r voice/requirements-train.txt")
        command = [sys.executable, "-m", "voice.train", "--name", RUN]
        if shutil.which("caffeinate"):  # a Mac stays awake while this runs
            command = ["caffeinate", "-i", *command]
        self.runs.mkdir(parents=True, exist_ok=True)
        with (self.runs / "training.log").open("w", encoding="utf-8") as log:
            self.process = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=log, start_new_session=True)

    def stop(self) -> None:
        """The training looks for this file after every step, then saves and ends."""
        if self.training()["running"]:
            write(self.runs / RUN / "stop", "")

    def judge(self, name: str, verdict: str, note: str, words: list) -> None:
        """Save what a person heard; `words` are the positions of the wrong words."""
        trial = next((t for t in self.trials() if t["name"] == name), None)
        if not trial:
            raise KeyError(name)
        if verdict not in ("", "good", "wrong"):
            raise ValueError("Choose good or wrong.")
        count = len(trial["text"].split())
        if not isinstance(words, list) or any(type(w) is not int or not 0 <= w < count for w in words):
            raise ValueError("These words are not in the sentence.")
        reviews = self.reviews()
        reviews["trials"][f"{trial['run']}/{name}"] = {
            "verdict": verdict, "note": str(note)[:500], "words": sorted(set(words))}
        write(self.reviews_file, json.dumps(reviews, ensure_ascii=False, indent=1))


@lru_cache(maxsize=5000)
def check_clip(path: Path, text: str, stamps: tuple, lexicon: tuple) -> tuple[list, list]:
    """Checks a recording again only when it, its text or a pronunciation changed."""
    _, errors, warnings = load_clip(path, text, {word: list(phones) for word, phones in lexicon})
    return errors, warnings


def studio_handler(studio: Studio) -> type:
    class Handler(handler(studio.runs)):
        def allowed(self) -> bool:
            """Other websites open in the same browser must not reach the studio."""
            origin = self.headers.get("Origin")
            hosts = [urlsplit("//" + self.headers.get("Host", "")).hostname]
            if origin:
                hosts.append(urlsplit(origin).hostname)
            if all(host in LOCAL for host in hosts):
                return True
            self.send_error(403)
            return False

        def do_GET(self) -> None:
            if not self.allowed():
                return
            path = unquote(urlsplit(self.path).path)
            if path == "/api/clips":
                self.answer(studio.clips)
            elif path == "/api/trials":
                self.answer(studio.trials)
            elif path == "/api/training":
                self.answer(studio.training)
            elif path == "/api/sounds":
                self.answer(studio.sounds)
            elif match := re.fullmatch(r"/api/sounds/((?:[^\W\d_]| )+)/recording", path):
                file = studio.sound_take(match[1])
                self.reply(file.read_bytes(), "audio/wav") if file.is_file() else self.send_error(404)
            elif match := re.fullmatch(r"/api/clips/([^/]+)/recording", path):
                file = studio.raw / match[1]
                known = match[1] in dict(read_script(studio.script)) and file.is_file()
                self.reply(file.read_bytes(), "audio/wav") if known else self.send_error(404)
            elif path == "/training":
                self.path = "/"
                super().do_GET()
            elif path == "/data" or path.startswith("/samples/"):
                super().do_GET()
            elif path.startswith("/api/"):
                self.send_error(404)
            else:
                self.send_app(path)

        def send_app(self, path: str) -> None:
            file = (studio.app / path.lstrip("/")).resolve()
            if not (file.is_file() and file.is_relative_to(studio.app.resolve())):
                file = studio.app / "index.html"
            if not file.is_file():
                self.reply(b"The app is not built yet. Run: cd studio && pnpm install && pnpm build",
                           "text/plain; charset=utf-8")
                return
            self.reply(file.read_bytes(), mimetypes.guess_type(file.name)[0] or "application/octet-stream")

        def do_POST(self) -> None:
            self.change()

        def do_PUT(self) -> None:
            self.change()

        def change(self) -> None:
            if not self.allowed():
                return
            size = int(self.headers.get("Content-Length") or 0)
            if size > MAX_BYTES:
                self.send_error(413)
                return
            body, path = self.rfile.read(size), unquote(urlsplit(self.path).path)

            def run() -> list | dict:
                if match := re.fullmatch(r"/api/clips/([^/]+)/recording", path):
                    studio.record(match[1], body, unquote(self.headers.get("X-Text", "")))
                    return studio.clips()
                if match := re.fullmatch(r"/api/sounds/([^/]+)/recording", path):
                    studio.record_word(match[1], body)
                    return studio.sounds()
                if path in ("/api/training/start", "/api/training/stop"):
                    studio.start() if path.endswith("start") else studio.stop()
                    return studio.training()
                data = json.loads(body or b"{}")
                if path == "/api/clips":
                    studio.add(data["text"])
                elif match := re.fullmatch(r"/api/clips/([^/]+)/keep", path):
                    studio.keep(match[1])
                elif match := re.fullmatch(r"/api/clips/([^/]+)", path):
                    studio.edit(match[1], data["text"], bool(data["checked"]))
                elif path == "/api/words":
                    studio.pronounce(data["word"], data["phones"])
                elif path == "/api/sounds":
                    studio.add_word(data["sound"], data["word"], bool(data.get("remove")))
                    return studio.sounds()
                elif match := re.fullmatch(r"/api/sounds/([^/]+)", path):
                    studio.judge_word(match[1], data)
                    return studio.sounds()
                elif match := re.fullmatch(r"/api/trials/([^/]+)", path):
                    studio.judge(match[1], data["verdict"], data["note"], data["words"])
                    return studio.trials()
                else:
                    raise KeyError(path)
                return studio.clips()

            self.answer(run)

        def answer(self, action) -> None:
            try:
                with studio.lock:
                    body, code = action(), 200
            except KeyError:
                body, code = {"error": "Not found."}, 404
            except ValueError as error:
                body, code = {"error": str(error)}, 400
            data = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="Record and correct sentences in the browser.")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), studio_handler(Studio()))
    print(f"Open http://localhost:{args.port}  (Ctrl+C stops the studio)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

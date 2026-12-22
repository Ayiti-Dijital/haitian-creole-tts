"""Let the voice speak.

    python3 -m voice.speak "Bonjou, kijan ou ye?"          the newest trained voice
    python3 -m voice.speak "Bonjou" --base --out a.wav     the French starting voice
"""

import argparse
import re
from pathlib import Path

import numpy as np
import soundfile
import torch

from kreyol.g2p import load_lexicon, text_to_phones
from voice.base import get_base
from voice.data import SYMBOL_COUNT, to_ids
from voice.model import Voice
from voice.prepare import ROOT, SAMPLE_RATE

RUNS = ROOT / "runs"


def load_voice(path: Path) -> Voice:
    voice = Voice(SYMBOL_COUNT)
    voice.load_state_dict(torch.load(path, map_location="cpu", weights_only=True)["voice"])
    return voice.eval()


def newest_voice() -> Path:
    files = sorted(RUNS.glob("*/voice.pt"), key=lambda file: file.stat().st_mtime)
    if not files:
        raise SystemExit("There is no trained voice yet. Add --base to hear the starting voice.")
    return files[-1]


@torch.no_grad()
def say(voice: Voice, text: str, **settings: float) -> np.ndarray:
    """Speak a text sentence by sentence, with a short pause in between."""
    lexicon, pause = load_lexicon(), np.zeros(SAMPLE_RATE // 5, np.float32)
    device = next(voice.parameters()).device
    parts = []
    for sentence in re.split(r"(?<=[.!?…])\s+", text.strip()):
        ids = torch.tensor([to_ids(text_to_phones(sentence, lexicon))], device=device)
        parts += [voice.speak(ids, **settings).cpu().numpy(), pause]
    return np.concatenate(parts[:-1])


def main() -> None:
    parser = argparse.ArgumentParser(description="Let the voice speak.")
    parser.add_argument("text")
    parser.add_argument("--voice", type=Path, help="a voice.pt file (normally the newest one)")
    parser.add_argument("--base", action="store_true", help="use the French starting voice")
    parser.add_argument("--out", type=Path, default=Path("speech.wav"))
    parser.add_argument("--noise", type=float, default=0.5, help="0 = always the same, 1 = lively")
    parser.add_argument("--slow", type=float, default=1.0, help="1.2 = 20%% slower")
    args = parser.parse_args()
    voice = load_voice(get_base() if args.base else args.voice or newest_voice())
    soundfile.write(args.out, say(voice, args.text, noise=args.noise, slow=args.slow), SAMPLE_RATE)
    print("Saved", args.out)


if __name__ == "__main__":
    main()

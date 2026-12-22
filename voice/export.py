"""Make one file (ONNX) that runs on websites, phones and computers without PyTorch.

    python3 -m voice.export        writes wanga-neges.onnx and wanga-neges.json

Inputs:  ids (1 x sounds) and settings (noise, slow, rhythm), such as 0.5, 1.0, 0.333
Output:  the sound, 22,050 values per second
"""

import argparse
import json
import warnings
from pathlib import Path

import torch
from torch import nn
from torch.nn.utils import parametrize

from voice.data import BASE_IDS, NASAL, NASALS, STRESS
from voice.model import Voice
from voice.prepare import SAMPLE_RATE
from voice.speak import load_voice, newest_voice


class Speaker(nn.Module):
    """Only the parts that are needed for speaking."""
    def __init__(self, voice: Voice):
        super().__init__()
        self.voice = voice

    def forward(self, ids: torch.Tensor, settings: torch.Tensor) -> torch.Tensor:
        return self.voice.speak(ids, settings[0], settings[1], settings[2])


def export(voice: Voice, out: Path) -> None:
    for part in voice.modules():
        if parametrize.is_parametrized(part):  # a helper for learning, slow for speaking
            parametrize.remove_parametrizations(part, "weight")
    example = (torch.randint(14, 38, (1, 41)), torch.tensor([0.5, 1.0, 0.333]))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        torch.onnx.export(Speaker(voice).eval(), example, str(out), input_names=["ids", "settings"],
                          output_names=["sound"], dynamic_axes={"ids": {1: "sounds"}, "sound": {0: "values"}},
                          opset_version=17, dynamo=False)
    out.with_suffix(".json").write_text(json.dumps(
        {"sample_rate": SAMPLE_RATE, "ids": BASE_IDS, "nasal_vowels": NASALS, "nasal": NASAL, "stress": STRESS,
         "settings": [0.5, 1.0, 0.333]}, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Make the file for websites and phones.")
    parser.add_argument("--voice", type=Path, help="a voice.pt file (normally the newest one)")
    parser.add_argument("--out", type=Path, default=Path("wanga-neges.onnx"))
    args = parser.parse_args()
    export(load_voice(args.voice or newest_voice()), args.out)
    print(f"Saved {args.out} ({args.out.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()

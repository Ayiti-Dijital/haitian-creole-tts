"""The starting voice: French "siwis" from Piper. Wanga Nègès v0.1 learns on top of it.

    python3 -m voice.base        downloads it once (849 MB) and keeps the 280 MB we need

License: CC BY 4.0. We may publish our voice if we name the source; see CREDITS.md.
Recordings: SIWIS French Speech Synthesis Database, University of Edinburgh.
"""

import hashlib
import pathlib
import urllib.request
from pathlib import Path

import torch

from voice.prepare import ROOT

URL = ("https://huggingface.co/datasets/rhasspy/piper-checkpoints/resolve/bcaab0ac11eeae422d699b123bf1d5793394e91d/"
       "fr/fr_FR/siwis/medium/epoch%3D815-step%3D671824.ckpt")
SHA256 = "ccfedfae99c36fc1c298e1920efd0e300fc71a1ccf017925442d492bd45ebdc0"
FILE = ROOT / "data" / "base" / "siwis.pt"


def convert(checkpoint: Path, out: Path) -> None:
    """Keep only the numbers of the voice and of the judge."""
    # weights_only refuses to run any code that could hide in the file.
    with torch.serialization.safe_globals([pathlib.PosixPath]):
        state = torch.load(checkpoint, map_location="cpu", weights_only=True, mmap=True)["state_dict"]
    parts = {part: {name.removeprefix(prefix): value.clone() for name, value in state.items()
                    if name.startswith(prefix)}
             for part, prefix in (("voice", "model_g."), ("judge", "model_d."))}
    draft = out.with_suffix(".new")
    torch.save(parts, draft)
    draft.replace(out)


def get_base() -> Path:
    """The path of the starting voice; downloads it the first time."""
    if FILE.is_file():
        return FILE
    FILE.parent.mkdir(parents=True, exist_ok=True)
    big, check, done = FILE.with_suffix(".download"), hashlib.sha256(), 0
    print("Downloading the starting voice (849 MB, only once) ...", flush=True)
    with urllib.request.urlopen(URL, timeout=60) as source, big.open("wb") as file:
        while block := source.read(1 << 22):
            file.write(block)
            check.update(block)
            done += len(block)
            if done % (100 << 20) < len(block):
                print(f"  {done >> 20} MB", flush=True)
    if check.hexdigest() != SHA256:
        big.unlink()
        raise SystemExit("The download is damaged. Please try again.")
    convert(big, FILE)
    big.unlink()
    return FILE


if __name__ == "__main__":
    print("Ready:", get_base())

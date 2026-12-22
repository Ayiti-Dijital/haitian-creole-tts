"""Lesson 2 and step 1 of training: check the recordings and turn them into numbers.

    python3 -m voice.prepare

Reads   script/pilot.tsv and the recordings in data/raw/
Writes  data/prepared/  one clean WAV and one spectrogram (.npy) per clip,
                        train.tsv for the training, report.html for you

Everything in data/ stays on your computer: git ignores it.
"""

import argparse
import base64
import html
import math
import struct
import sys
import zlib
from pathlib import Path

import numpy as np
import soundfile
from scipy.signal import resample_poly

from kreyol.g2p import load_lexicon, text_to_phones
from kreyol.phones import BOS, EOS, PHONES, SYMBOL_TO_ID

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_RATE = 22050  # numbers per second of audio
FFT = 1024           # size of the window we look through (46 ms)
HOP = 256            # how far the window moves each time (12 ms)
MELS = 80            # rows of the picture, from low to high pitch
LEAST = 10           # recordings needed before training makes sense
LEVEL = 0.08         # every clip gets the same loudness (RMS)


def loudness(audio: np.ndarray) -> np.ndarray:
    """Loudness (RMS) of each 20 ms piece."""
    size = SAMPLE_RATE // 50
    pieces = audio[: len(audio) // size * size].reshape(-1, size)
    return np.sqrt((pieces**2).mean(axis=1) + 1e-12)


def trim(audio: np.ndarray, keep: float = 0.1) -> np.ndarray:
    """Cut the silence at both ends, but keep 0.1 s so that no sound is lost."""
    level = loudness(audio)
    loud = np.flatnonzero(level > max(level.max() * 0.05, 1e-4))
    if not len(loud):
        return audio[:0]
    size, extra = SAMPLE_RATE // 50, int(keep * SAMPLE_RATE)
    return audio[max(0, loud[0] * size - extra) : (loud[-1] + 1) * size + extra]


def mel_filters() -> np.ndarray:
    """Groups the frequencies like the ear does: fine for low, coarse for high pitch."""
    def to_mel(hz):
        return 2595 * np.log10(1 + hz / 700)

    points = 700 * (10 ** (np.linspace(0, to_mel(SAMPLE_RATE / 2), MELS + 2) / 2595) - 1)
    hz = np.fft.rfftfreq(FFT, 1 / SAMPLE_RATE)
    low, middle, high = points[:-2, None], points[1:-1, None], points[2:, None]
    return np.maximum(0, np.minimum((hz - low) / (middle - low), (high - hz) / (high - middle)))


def spectrogram(audio: np.ndarray) -> np.ndarray:
    """The picture of the sound: 80 rows (pitch), one column every 12 ms."""
    padded = np.pad(audio, FFT // 2, mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(padded, FFT)[::HOP]
    strength = np.abs(np.fft.rfft(frames * np.hanning(FFT), axis=1))
    return np.log(np.maximum(mel_filters() @ strength.T, 1e-5)).astype(np.float32)


def check(raw: np.ndarray, rate: int, audio: np.ndarray, phones: int) -> tuple[list, list]:
    """Returns (errors, warnings). A clip with an error is not used for training."""
    errors, warnings = [], []
    if rate < SAMPLE_RATE:
        errors.append(f"sample rate is {rate}, record with at least {SAMPLE_RATE}")
    if len(raw) and np.mean(np.abs(raw) > 0.99) > 0.0001:
        errors.append("too loud, the sound is cut off: lower the microphone level")
    if not len(audio) or loudness(audio).max() < 0.01:
        return [*errors, "almost silent: check the microphone"], warnings
    seconds = len(audio) / SAMPLE_RATE
    if not 1 <= seconds <= 15:
        errors.append(f"{seconds:.1f} s long, it should be 1 to 15 s")
    if not 0.04 <= seconds / phones <= 0.25:
        warnings.append("very fast or slow: does the text match the recording?")
    level = loudness(raw)
    noise = 20 * math.log10(np.percentile(level, 95) / np.percentile(level, 5))
    if noise < 30:
        warnings.append(f"voice only {noise:.0f} dB above the background: find a quieter room, "
                        "and leave half a second of silence before and after")
    return errors, warnings


def png(picture: np.ndarray) -> str:
    """The spectrogram as a small image inside the report."""
    low, high = picture.min(), picture.max()
    pixels = ((picture[::-1] - low) / (high - low + 1e-9) * 255).astype(np.uint8)
    rows = b"".join(b"\0" + row.tobytes() for row in pixels)

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    head = struct.pack(">IIBBBBB", pixels.shape[1], pixels.shape[0], 8, 0, 0, 0, 0)
    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows))
            + chunk(b"IEND", b""))
    return base64.b64encode(data).decode()


def read_script(path: Path) -> list[tuple[str, str]]:
    """Lines of file<TAB>text; # starts a comment line."""
    clips = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        name, tab, text = line.partition("\t")
        if not tab or not text.strip() or Path(name).name != name:
            raise ValueError(f"{path}:{number}: expected file<TAB>text")
        clips.append((name, text.strip()))
    return clips


def load_clip(path: Path, text: str, lexicon: dict) -> tuple[np.ndarray, list, list]:
    """Read one recording of `text`: the clean audio, the errors and the warnings."""
    empty = np.zeros(0)
    if not path.is_file():
        return empty, ["not recorded yet"], []
    phones = text_to_phones(text, lexicon)
    # The studio saves what was read aloud next to the recording.
    note = path.with_suffix(".txt")
    if note.is_file() and text_to_phones(note.read_text(encoding="utf-8"), lexicon) != phones:
        return empty, ["the text changed after the recording"], []
    try:
        raw, rate = soundfile.read(path, always_2d=True)
    except soundfile.LibsndfileError:
        return empty, ["this is not a WAV file that can be read"], []
    raw = raw.mean(axis=1)
    common = math.gcd(rate, SAMPLE_RATE)
    full = resample_poly(raw, SAMPLE_RATE // common, rate // common) if len(raw) else raw
    audio = trim(full) if len(full) >= SAMPLE_RATE // 50 else full[:0]
    errors, warnings = check(full, rate, audio, max(1, sum(p in PHONES for p in phones)))
    if len(audio):
        audio = audio * min(LEVEL / np.sqrt((audio**2).mean() + 1e-12), 0.95 / (np.abs(audio).max() + 1e-12))
    return audio, errors, warnings


def prepare(script: Path, raw_dir: Path, out: Path) -> int:
    """Prepare every clip of the script; returns how many can be used."""
    out.mkdir(parents=True, exist_ok=True)
    lexicon = load_lexicon()
    lines, cards, heard, seconds = [], [], set(), 0.0
    for name, text in read_script(script):
        phones = text_to_phones(text, lexicon)
        clip = Path(name).stem
        picture = ""
        audio, errors, warnings = load_clip(raw_dir / name, text, lexicon)
        if len(audio) > FFT:
            mel = spectrogram(audio)
            picture = f'<img alt="Spectrogram" src="data:image/png;base64,{png(mel)}">'
        if not errors:
            soundfile.write(out / f"{clip}.wav", audio, SAMPLE_RATE, subtype="PCM_16")
            np.save(out / f"{clip}.npy", mel)
            ids = " ".join(str(SYMBOL_TO_ID[p]) for p in [BOS, *phones, EOS])
            lines.append(f"{clip}\t{text}\t{ids}\n")
            heard.update(phones)
            seconds += len(audio) / SAMPLE_RATE
            picture += f'<audio controls src="{html.escape(clip)}.wav"></audio>'
        status = "PROBLEM" if errors else "CHECK" if warnings else "OK"
        notes = "; ".join([*errors, *warnings])
        print(f"{status:8} {name}  {notes}")
        cards.append(f"<section><h2>{html.escape(text)}</h2><p><b>{status}</b> {html.escape(name)}"
                     f" {html.escape(notes)}</p><p>{html.escape(' '.join(phones))}</p>{picture}</section>")
    missing = [p for p in PHONES if p not in heard]
    summary = (f"{len(lines)} of {len(cards)} clips ready, {seconds / 60:.1f} minutes, "
               f"{len(PHONES) - len(missing)} of {len(PHONES)} sounds")
    if missing and lines:
        summary += f". Missing sounds: {' '.join(missing)}"
    (out / "train.tsv").write_text("".join(lines), encoding="utf-8")
    (out / "report.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Recording check</title><style>'
        "body{font:17px/1.5 system-ui;max-width:900px;margin:32px auto;padding:0 16px;color:#161c3b}"
        "section{border-top:1px solid #ccd;padding:16px 0}h2{margin:0}p{margin:4px 0}"
        "img{width:100%;height:160px;margin:8px 0}audio{width:100%}</style>"
        f"<h1>Recording check</h1><p>{html.escape(summary)}</p>"
        "<p>In each picture, time runs from left to right, low sounds are at the bottom and high "
        "sounds at the top. Bright means loud.</p>" + "".join(cards), encoding="utf-8")
    print(f"\n{summary}\nOpen {out / 'report.html'}")
    return len(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Check and prepare the recordings.")
    parser.add_argument("--script", type=Path, default=ROOT / "script" / "pilot.tsv")
    parser.add_argument("--raw", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "prepared")
    args = parser.parse_args()
    sys.exit(0 if prepare(args.script, args.raw, args.out) else 1)


if __name__ == "__main__":
    main()

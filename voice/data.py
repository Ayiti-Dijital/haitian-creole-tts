"""The lessons for the voice: pairs of sounds (as numbers) and recordings."""

from pathlib import Path

import soundfile
import torch
import torch.nn.functional as F

from kreyol.phones import BOS, EOS, NASAL_VOWELS, PAD, PHONES, SPACE, SYMBOLS, VOWELS
from voice.model import HOP, SEGMENT, make_mask
from voice.prepare import FFT, SAMPLE_RATE, mel_filters

# The starting voice has its own number for each sound. Kreyòl sounds that French
# writes differently get the closest French sound; the recordings teach the rest.
BASE_IDS = {PAD: 0, BOS: 1, EOS: 2, SPACE: 3, "!": 4, ",": 8, ".": 10, ":": 11, ";": 12, "?": 13, "…": 10,
            "a": 14, "b": 15, "d": 17, "e": 18, "f": 19, "h": 20, "i": 21, "j": 22, "k": 23, "l": 24,
            "m": 25, "n": 26, "o": 27, "p": 28, "s": 31, "t": 32, "u": 33, "v": 34, "w": 35, "z": 38,
            "ŋ": 44, "ɔ": 54, "ɛ": 61, "ɡ": 66, "ʃ": 96, "ʒ": 108,
            "ɣ": 94,   # the French r
            "ɥ": 37}   # the French u, as in "lune"
STRESS, NASAL = 120, 141
NASALS = {"ã": 51, "ɛ̃": 61, "ɔ̃": 54, "ũ": 33}  # two numbers: the vowel, then "through the nose"
SYMBOL_COUNT = 256


def to_ids(phones: list[str]) -> list[int]:
    """Sounds as the numbers the voice reads. The last vowel of a longer word is stressed."""
    ids, word = [], []

    def end_word():
        vowels = [i for i, p in enumerate(word) if p in VOWELS or p in NASAL_VOWELS]
        for i, phone in enumerate(word):
            if len(vowels) > 1 and i == vowels[-1]:
                ids.append(STRESS)
            ids.extend((NASALS[phone], NASAL) if phone in NASALS else (BASE_IDS[phone],))
        word.clear()

    for phone in phones:
        if phone in PHONES:
            word.append(phone)
        else:
            end_word()
            ids.append(BASE_IDS[phone])
    end_word()
    # An empty number between all sounds gives the voice room for the changes between them.
    result = [BASE_IDS[BOS], BASE_IDS[PAD]]
    for number in ids:
        result += [number, BASE_IDS[PAD]]
    return [*result, BASE_IDS[EOS]]


def picture(audio: torch.Tensor) -> torch.Tensor:
    """The exact picture of the sound: 513 pitch rows, one column every 12 ms."""
    edge = (FFT - HOP) // 2
    audio = F.pad(audio[:, None], (edge, edge), mode="reflect")[:, 0]
    window = torch.hann_window(FFT, device=audio.device)
    wave = torch.stft(audio, FFT, HOP, window=window, center=False, return_complex=True)
    return torch.sqrt(wave.real**2 + wave.imag**2 + 1e-6)


class Mel(torch.nn.Module):
    """The picture the way an ear hears it: 80 rows, on a logarithmic scale."""
    def __init__(self):
        super().__init__()
        self.register_buffer("filters", torch.from_numpy(mel_filters()).float())

    def forward(self, exact: torch.Tensor) -> torch.Tensor:
        return torch.log((self.filters @ exact).clamp_min(1e-5))


class Clips(torch.utils.data.Dataset):
    """All prepared clips, kept in memory (an hour of speech needs 320 MB)."""
    def __init__(self, folder: Path):
        self.clips = []
        for line in (folder / "train.tsv").read_text(encoding="utf-8").splitlines():
            name, _, numbers = line.split("\t")
            phones = [SYMBOLS[int(n)] for n in numbers.split()][1:-1]
            audio, rate = soundfile.read(folder / f"{name}.wav", dtype="float32")
            assert rate == SAMPLE_RATE
            audio = audio[: len(audio) // HOP * HOP]
            ids = to_ids(phones)
            if len(audio) // HOP >= max(SEGMENT, len(ids)):  # else too short to speak every sound
                self.clips.append((name, torch.tensor(ids), torch.from_numpy(audio)))

    def __len__(self) -> int:
        return len(self.clips)

    def __getitem__(self, index: int):
        return self.clips[index]

    @staticmethod
    def batch(clips: list) -> dict:
        """Put clips of different lengths together; shorter ones are filled up with zeros."""
        _, ids, audio = zip(*clips)
        fill = torch.nn.utils.rnn.pad_sequence
        return {"ids": fill(ids, batch_first=True), "id_lengths": torch.tensor([len(i) for i in ids]),
                "audio": fill(audio, batch_first=True), "lengths": torch.tensor([len(a) // HOP for a in audio])}


def hide_fill(exact: torch.Tensor, lengths: torch.Tensor) -> torch.Tensor:
    return exact * make_mask(lengths, exact.shape[2])

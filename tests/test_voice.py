import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from kreyol.g2p import load_lexicon, text_to_phones
from kreyol.phones import PHONES
from voice.dashboard import read_run

try:
    import numpy as np
    import soundfile
    from voice.prepare import MELS, ROOT, prepare, read_script, spectrogram
except ImportError:
    np = None


class DashboardTest(unittest.TestCase):
    def test_reads_a_run_and_skips_a_half_written_line(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(read_run(Path(folder))["name"])
            run = Path(folder) / "first"
            run.mkdir()
            (run / "metrics.jsonl").write_text('{"step": 1, "loss": 2, "time": 3}\n{"step": 2, "lo')
            (run / "config.json").write_text(json.dumps({"steps": 10}))
            result = read_run(Path(folder))
        self.assertEqual((result["name"], result["steps"], len(result["metrics"])), ("first", 10, 1))


@unittest.skipIf(np is None, "needs voice/requirements.txt")
class PrepareTest(unittest.TestCase):
    def clip(self, seconds=2.0, rate=44100, volume=0.3):
        """A pretend voice: a tone between two silences, with a little noise."""
        t = np.arange(int(seconds * rate)) / rate
        tone = volume * np.sin(2 * np.pi * 440 * t)
        silence = np.zeros(rate // 2)
        audio = np.concatenate([silence, tone, silence])
        return audio + np.random.default_rng(0).normal(0, 0.0005, len(audio)), rate

    def run_with(self, *clip):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / "script.tsv").write_text("a.wav\tChat la ap dòmi sou chèz la.\n", encoding="utf-8")
            if clip:
                soundfile.write(folder / "a.wav", *clip)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                count = prepare(folder / "script.tsv", folder, folder / "out")
            wav = folder / "out" / "a.wav"
            info = soundfile.info(wav) if wav.exists() else None
            return count, output.getvalue(), info

    def test_good_clip_is_resampled_and_trimmed(self):
        count, output, info = self.run_with(*self.clip())
        self.assertEqual(count, 1, output)
        self.assertIn("OK ", output)
        self.assertEqual(info.samplerate, 22050)
        self.assertAlmostEqual(info.duration, 2.2, delta=0.05)

    def test_bad_clips_are_refused(self):
        for clip, reason in (((), "not recorded"), (self.clip(rate=16000), "sample rate"),
                             (self.clip(volume=0.0001), "almost silent"),
                             (self.clip(seconds=20), "1 to 15 s"),
                             ((np.clip(self.clip(volume=3)[0], -1, 1), 44100), "too loud"),
                             ((np.zeros(0), 44100), "almost silent")):
            count, output, _ = self.run_with(*clip)
            self.assertEqual(count, 0)
            self.assertIn(reason, output)

    def test_a_higher_tone_is_higher_in_the_picture(self):
        t = np.arange(22050) / 22050
        rows = [spectrogram(np.sin(2 * np.pi * hz * t)).mean(axis=1).argmax() for hz in (200, 1000, 5000)]
        self.assertEqual(rows, sorted(set(rows)))
        self.assertEqual(spectrogram(t).shape[0], MELS)

    def test_pilot_sentences_cover_every_sound(self):
        lexicon = load_lexicon()
        heard = {p for _, text in read_script(ROOT / "script" / "pilot.tsv")
                 for p in text_to_phones(text, lexicon)}
        # No word has the nasal "oun" since the pronunciation of oungan was corrected.
        self.assertEqual(set(PHONES) - heard, {"ũ"})


if __name__ == "__main__":
    unittest.main()

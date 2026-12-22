"""Tests of the voice and its training. They use random numbers, no recordings and no download."""

import json
import math
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    import torch
    from voice.data import SYMBOL_COUNT, Clips, to_ids
    from voice.model import DurationPredictor, Flow, Voice, align, spline
    from voice.train import Trainer
except ImportError:
    torch = None


@unittest.skipIf(torch is None, "needs voice/requirements-train.txt")
class ModelTest(unittest.TestCase):
    def setUp(self):
        torch.manual_seed(0)

    def test_sounds_become_numbers(self):
        # maten: m a t + stress, then e through the nose, with an empty number between all.
        self.assertEqual(to_ids(["m", "a", "t", "ɛ̃"]), [1, 0, 25, 0, 14, 0, 32, 0, 120, 0, 61, 0, 141, 0, 2])

    def test_align_finds_the_most_likely_lengths(self):
        score = np.full((3, 6), -5.0)
        for sound, moment in ((0, 0), (0, 1), (1, 2), (2, 3), (2, 4), (2, 5)):
            score[sound, moment] = 0
        self.assertEqual(align(score).tolist(), [2, 1, 3])
        self.assertEqual(align(np.zeros((4, 4))).tolist(), [1, 1, 1, 1])

    def test_flow_can_be_undone(self):
        flow, mask = Flow(), torch.ones(1, 1, 40)
        for step in list(flow.flows)[::2]:
            torch.nn.init.normal_(step.post.weight, 0, 0.1)
        x = torch.randn(1, 192, 40)
        with torch.no_grad():
            moved = flow(x, mask)
            self.assertGreater((moved - x).abs().max(), 0.1)
            self.assertLess((flow(moved, mask, back=True) - x).abs().max(), 1e-3)

    def test_spline_can_be_undone_and_knows_its_slope(self):
        x = torch.linspace(-7, 7, 200, dtype=torch.float64, requires_grad=True)
        shape = [torch.randn(200, n, dtype=torch.float64)[:1].expand(200, n) for n in (10, 10, 9)]
        y, log_slope = spline(x, *shape, back=False)
        slope = torch.autograd.grad(y.sum(), x)[0]
        self.assertLess((slope.log() - log_slope).abs().max(), 1e-6)
        self.assertLess((spline(y, *shape, back=True)[0] - x).abs().max(), 1e-6)

    def test_length_error_is_a_number_and_teaches(self):
        predictor = DurationPredictor()
        error = predictor(torch.randn(2, 192, 9), torch.ones(2, 1, 9), torch.full((2, 1, 9), 4.0)).sum()
        error.backward()
        self.assertTrue(math.isfinite(error.item()))
        self.assertGreater(predictor.flows[1].proj.weight.grad.abs().sum(), 0)

    def test_filled_up_places_change_nothing(self):
        voice = Voice(SYMBOL_COUNT).eval()
        ids = torch.randint(1, 60, (1, 21))
        with torch.no_grad():
            _, alone, _ = voice.enc_p(ids, torch.ones(1, 1, 21))
            longer = torch.nn.functional.pad(ids, (0, 9))
            _, filled, _ = voice.enc_p(longer, torch.nn.functional.pad(torch.ones(1, 1, 21), (0, 9)))
        self.assertLess((alone - filled[:, :, :21]).abs().max(), 1e-4)


@unittest.skipIf(torch is None, "needs voice/requirements-train.txt")
class TrainTest(unittest.TestCase):
    def test_learn_stop_and_continue(self):
        torch.manual_seed(0)
        clips = [(f"clip_{i:04}", torch.tensor(to_ids(["m", "a"])), 0.1 * torch.randn(256 * 40)) for i in range(7)]
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder) / "a"
            first = Trainer(run, clips, steps=9, batch=2, device="cpu")
            self.assertEqual((len(first.lessons), len(first.check)), (6, 1))  # one clip is never learned
            before = first.voice.dec.conv_pre.weight.detach().clone()
            (run / "stop").touch()
            first.train(report=1)
            self.assertFalse((run / "stop").exists())
            self.assertFalse(torch.equal(before, first.voice.dec.conv_pre.weight))
            row = json.loads((run / "metrics.jsonl").read_text())
            self.assertEqual(row["step"], 1)
            self.assertTrue(math.isfinite(row["loss"]) and math.isfinite(row["check_loss"]))
            self.assertFalse(json.loads((run / "config.json").read_text())["running"])
            self.assertTrue(list(run.glob("samples/step_000001_clip_0005.wav")))
            again = Trainer(run, clips, steps=9, batch=2, device="cpu")
            self.assertEqual(again.step, 1)
            self.assertTrue(torch.equal(again.voice.dec.conv_pre.weight, first.voice.dec.conv_pre.weight))


if __name__ == "__main__":
    unittest.main()

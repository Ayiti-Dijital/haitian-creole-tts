import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

try:
    import numpy as np
    import soundfile
    from voice.studio import Studio, studio_handler
except ImportError:
    np = None


@unittest.skipIf(np is None, "needs voice/requirements.txt")
class StudioTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name, text in (("script/pilot.tsv", "# note\nclip_0001.wav\tMoun yo la.\n"),
                           ("lexicon/exceptions.tsv", "# note\noungan\tũ ɡ ã\n"),
                           ("runs/a/metrics.jsonl", ""), ("runs/a/samples/step_000500_clip_0001.wav", "x")):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(text, encoding="utf-8")
        server = ThreadingHTTPServer(("127.0.0.1", 0), studio_handler(Studio(self.root)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"

    def call(self, path, data=None, method="PUT", **headers):
        body = data if isinstance(data, bytes) or data is None else json.dumps(data).encode()
        request = urllib.request.Request(self.url + path, body, headers, method=method if body else "GET")
        try:
            with urllib.request.urlopen(request) as answer:
                return answer.status, json.loads(answer.read())
        except urllib.error.HTTPError as error:
            with error:
                return error.code, None

    def record(self, text):
        t = np.arange(88200) / 44100
        tone = np.concatenate([np.zeros(22050), 0.3 * np.sin(2 * np.pi * 300 * t[:44100]), np.zeros(22050)])
        file = self.root / "take.wav"
        soundfile.write(file, tone, 44100)
        return self.call("/api/clips/clip_0001.wav/recording", file.read_bytes(), **{"X-Text": text})

    def test_edit_text_keeps_comments_and_cancels_the_check(self):
        _, clips = self.call("/api/clips/clip_0001.wav", {"text": "Moun yo  rive.", "checked": True})
        self.assertEqual((clips[0]["text"], clips[0]["checked"]), ("Moun yo rive.", True))
        self.assertTrue((self.root / "script/pilot.tsv").read_text().startswith("# note\n"))
        self.assertEqual(self.call("/api/clips/clip_0001.wav", {"text": " ", "checked": True})[0], 400)
        self.assertEqual(self.call("/api/clips/other.wav", {"text": "Wi.", "checked": True})[0], 404)

    def test_check_a_word(self):
        sounds = [{"id": f"rule-{n}", "title": "", "hint": "", "words": [{"word": "fenèt", "file": "x"}]} for n in "ab"]
        (self.root / "lexicon/sounds.json").write_text(json.dumps(sounds), encoding="utf-8")
        url = "/api/sounds/fen%C3%A8t"
        self.assertEqual(self.call(url, {"verdict": "wrong"})[0], 200)
        _, found = self.call(url, {"note": "f e n e t"})  # the note keeps the verdict
        for sound in found:  # one answer for the word, wherever it stands
            word = sound["words"][0]
            self.assertEqual((word["verdict"], word["note"], word["version"]), ("wrong", "f e n e t", ""))
            self.assertEqual(word["phones"], "f e n ɛ t")
        self.record("Moun yo la.")
        wav = (self.root / "take.wav").read_bytes()
        self.assertTrue(self.call(url + "/recording", wav)[1][1]["words"][0]["version"])
        with urllib.request.urlopen(self.url + url + "/recording") as answer:
            self.assertEqual(answer.read(), wav)
        self.assertEqual(self.call(url + "/recording", b"no sound")[0], 400)
        self.assertEqual(self.call(url, {"verdict": "maybe"})[0], 400)
        self.assertEqual(self.call("/api/sounds/other", {"verdict": "good"})[0], 404)
        self.assertEqual(self.call("/api/sounds/..%2F..%2Fraw/recording")[0], 404)

    def test_add_a_similar_word(self):
        sound = {"id": "rule-in", "title": "in", "hint": "", "words": [{"word": "fin", "file": "fin"}]}
        (self.root / "lexicon/sounds.json").write_text(json.dumps([sound]), encoding="utf-8")

        def add(word, **more):
            code, found = self.call("/api/sounds", {"sound": "rule-in", "word": word, **more}, "POST")
            return [w["word"] for w in found[0]["words"]] if code == 200 else code

        self.assertEqual(add("  Kizin "), ["fin", "kizin"])
        self.assertEqual(add("kizin"), ["fin", "kizin"])
        self.assertEqual(add("../x"), 400)
        self.assertEqual(add("fin", remove=True), ["fin", "kizin"])  # only added words can go
        self.assertEqual(self.call("/api/sounds/kizin", {"verdict": "good"})[0], 200)
        self.assertEqual(add("kizin", remove=True), ["fin"])
        self.assertEqual(self.call("/api/sounds", {"sound": "other", "word": "fin"}, "POST")[0], 404)

    def test_every_sound_has_its_examples(self):
        root = Path(__file__).parent.parent
        sounds = json.loads((root / "lexicon/sounds.json").read_text(encoding="utf-8"))
        self.assertEqual(sum(sound["id"].startswith("letter-") for sound in sounds), 32)
        files = {word["file"] for sound in sounds for word in sound["words"]} | {"sentence"}
        for voice in "fm":
            found = {path.stem for path in (root / "studio/public/sounds" / voice).glob("*.mp3")}
            self.assertEqual(files, found)

    def test_add_a_sentence(self):
        _, clips = self.call("/api/clips", {"text": "Bonjou."}, "POST")
        self.assertEqual(clips[1]["name"], "clip_0002.wav")

    def test_correct_a_pronunciation_and_undo_it(self):
        _, clips = self.call("/api/words", {"word": "moun", "phones": "m ũ"})
        self.assertEqual(clips[0]["words"][0], {"word": "moun", "phones": "m ũ", "corrected": True})
        _, clips = self.call("/api/words", {"word": "Moun", "phones": ""})
        self.assertEqual(clips[0]["words"][0]["phones"], "m u n")
        self.assertIn("oungan\tũ ɡ ã", (self.root / "lexicon/exceptions.tsv").read_text(encoding="utf-8"))
        self.assertEqual(self.call("/api/words", {"word": "moun", "phones": "m x"})[0], 400)

    def test_record_then_change_the_text(self):
        _, clips = self.record("Moun%20yo%20la.")
        self.assertEqual((clips[0]["status"], clips[0]["notes"]), ("ready", []))
        _, clips = self.call("/api/clips/clip_0001.wav", {"text": "Moun yo rive.", "checked": False})
        self.assertEqual(clips[0]["status"], "changed")
        _, clips = self.call("/api/clips/clip_0001.wav/keep", {})
        self.assertEqual(clips[0]["status"], "ready")
        self.record("Moun%20yo%20rive.")
        self.assertEqual(len(list((self.root / "data/takes").iterdir())), 1)
        self.assertEqual(self.call("/api/clips/clip_0001.wav/recording", b"no")[0], 400)

    def test_judge_a_trial(self):
        name = "step_000500_clip_0001.wav"
        _, trials = self.call(f"/api/trials/{name}", {"verdict": "wrong", "note": "yo", "words": [1]})
        self.assertEqual(trials[0]["words"], [1])
        self.assertEqual((trials[0]["text"], trials[0]["verdict"], trials[0]["note"]), ("Moun yo la.", "wrong", "yo"))
        self.assertEqual(self.call("/api/trials/no.wav", {"verdict": "good", "note": "", "words": []})[0], 404)
        self.assertEqual(self.call(f"/api/trials/{name}", {"verdict": "wrong", "note": "", "words": [3]})[0], 400)

    def test_training_progress(self):
        self.assertEqual(self.call("/api/training")[1]["points"], [])
        rows = [{"step": n, "loss": 9.0, "check_loss": 9.5, "time": 1} for n in range(1, 1001)]
        (self.root / "runs/a/metrics.jsonl").write_text("\n".join(map(json.dumps, rows)))
        _, training = self.call("/api/training")
        self.assertEqual((training["step"], training["running"]), (1000, False))
        self.assertLessEqual(len(training["points"]), 201)

    def test_training_needs_recordings(self):
        self.assertEqual(self.call("/api/training/start", {}, "POST")[0], 400)
        self.assertFalse(self.call("/api/training/stop", {}, "POST")[1]["running"])
        self.assertFalse((self.root / "runs/wanga-neges").exists())

    def test_start_and_stop_the_training(self):
        studio = Studio(self.root)
        studio.clips = lambda: [{"status": "ready"}] * 10
        with mock.patch("voice.studio.find_spec"), mock.patch("voice.studio.subprocess.Popen") as program:
            program.return_value.poll.return_value = None
            studio.start()
            self.assertIn("voice.train", program.call_args.args[0])
            self.assertTrue(studio.training()["running"])
            self.assertRaises(ValueError, studio.start)
            studio.stop()
            self.assertTrue(studio.training()["stopping"])
            (self.root / "runs/training.log").write_text("Only 3 good recordings.\n")
            program.return_value.poll.return_value = 1
            self.assertEqual(studio.training()["message"], "Only 3 good recordings.")

    def test_other_websites_are_refused(self):
        self.assertEqual(self.call("/api/clips", {"text": "Wi."}, "POST", Origin="https://example.com")[0], 403)
        self.assertEqual(self.call("/api/clips", Host="example.com")[0], 403)
        self.assertEqual(self.call("/api/clips/..%2F..%2Fscript%2Fpilot.tsv/recording")[0], 404)


if __name__ == "__main__":
    unittest.main()

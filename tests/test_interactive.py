import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pysubs2

import subextract


class InteractiveTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.source = Path(work.name) / "课程.mp4"
        self.source.touch()
        self.target = self.source.with_suffix(".srt")
        self.argv = ["extract", str(self.source), "-o", str(self.target)]
        self.streams = [{"index": 1, "codec_type": "audio"},
                        {"index": 2, "codec_type": "subtitle", "codec_name": "mov_text"}]
        probe = patch("subextract.probe", return_value={"streams": self.streams})
        probe.start()
        self.addCleanup(probe.stop)

    def test_existing_text_skips_audio_questions_and_model(self):
        def extract(source, index, target, options):
            target.write_text("1\n00:00:01,000 --> 00:00:03,000\n课程\n", encoding="utf8")

        with patch("builtins.input", side_effect=[""]) as answer, \
                patch("subextract.extract_media", side_effect=extract), \
                patch("subextract.validate_model", side_effect=AssertionError):
            self.assertEqual(subextract.main(self.argv, interactive=True), 0)
        self.assertEqual(answer.call_count, 1)
        self.assertIn("课程", self.target.read_text(encoding="utf8"))

    def test_forced_audio_validates_preset_and_selects_track(self):
        self.streams.append({"index": 4, "codec_type": "audio"})
        result = pysubs2.SSAFile()
        result.append(pysubs2.SSAEvent(start=0, end=1000, text="Python"))
        with patch("builtins.input", side_effect=["a", "4", "12", "2", "NumPy"]), \
                patch("subextract.validate_model"), \
                patch("subextract.extract_audio", return_value=("audio.wav", 1)) as audio, \
                patch("subextract.transcribe", return_value=result) as asr:
            self.assertEqual(subextract.main(self.argv, interactive=True), 0)
        self.assertEqual(audio.call_args.args[1]["index"], 4)
        args = asr.call_args.args[-1]
        self.assertTrue(args.denoise and args.cs_terms)
        self.assertEqual((args.language, args.hotwords), ("zh", "NumPy"))

    def test_continue_then_cancel_file_picker(self):
        with patch.object(subextract, "FROZEN", True), \
                patch("sys.argv", ["SubExtract.exe"]), \
                patch("subextract.select_files", side_effect=[("a.mp4", "a.srt"), None]) as choose, \
                patch("subextract.main", return_value=0) as run, \
                patch("builtins.input", side_effect=["3"]):
            self.assertEqual(subextract.launch(), 0)
        self.assertEqual(choose.call_count, 2)
        run.assert_called_once_with(["extract", "a.mp4", "-o", "a.srt"], interactive=True)

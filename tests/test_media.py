"""Integration checks for explicit stream selection and media timestamps."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

import subextract


class MediaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.ffmpeg = subextract.executable("ffmpeg")
            subextract.executable("ffprobe")
        except subextract.UserError as error:
            raise unittest.SkipTest(str(error)) from error

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        first = self.folder / "first.srt"
        second = self.folder / "second.srt"
        first.write_text("1\n00:00:01,000 --> 00:00:02,000\nFirst track\n", encoding="utf-8")
        second.write_text("1\n00:00:03,000 --> 00:00:04,000\n第二条轨道\n", encoding="utf-8")
        self.media = self.folder / "样例 空格.mkv"
        subprocess.run([
            self.ffmpeg, "-nostdin", "-v", "error",
            "-f", "lavfi", "-i", "color=size=32x32:duration=5",
            "-itsoffset", "2", "-f", "lavfi", "-i", "sine=duration=2",
            "-i", str(first), "-i", str(second),
            "-map", "0:v", "-map", "1:a", "-map", "2:s", "-map", "3:s",
            "-c:v", "mpeg4", "-c:a", "pcm_s16le", "-c:s", "srt", str(self.media),
        ], check=True)

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, str(subextract.ROOT / "subextract.py"), *map(str, args)],
            env={**os.environ, "PYTHONUTF8": "1"}, capture_output=True,
            encoding="utf-8", timeout=30,
        )

    def test_extract_selected_subtitle_and_refuse_overwrite(self):
        listing = self.cli("probe", self.media)
        self.assertEqual(listing.returncode, 0, listing.stderr)
        self.assertIn("3  subtitle  subrip", listing.stdout)
        for suffix, expected in [("srt", "00:00:03,000"), ("txt", "第二条轨道")]:
            with self.subTest(suffix=suffix):
                target = self.folder / f"字幕.{suffix}"
                args = ("extract", self.media, "--mode", "text", "--stream", 3, "-o", target)
                result = self.cli(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                content = target.read_text(encoding="utf-8")
                self.assertIn(expected, content)
                self.assertIn("第二条轨道", content)
                self.assertNotIn("First track", content)
                self.assertEqual(self.cli(*args).returncode, 1)
                self.assertEqual(target.read_text(encoding="utf-8"), content)

    def test_extract_audio_preserves_two_second_delay(self):
        wav, duration = subextract.extract_audio(self.media, {"index": 1}, self.folder)
        self.assertAlmostEqual(duration, 4, delta=0.05)
        with wave.open(str(wav), "rb") as samples:
            self.assertEqual(samples.getframerate(), 16000)
            self.assertEqual(samples.getnchannels(), 1)
            self.assertFalse(any(samples.readframes(31500)))
            self.assertTrue(any(samples.readframes(1000)))

    def test_auto_honors_explicit_audio_track_and_rejects_empty_model(self):
        model = self.folder / "incomplete"
        model.mkdir()
        for name in ("config.json", "model.bin", "tokenizer.json"):
            (model / name).touch()
        target = self.folder / "result.txt"
        result = self.cli("extract", self.media, "--stream", 1, "--model-dir", model, "-o", target)
        self.assertEqual(result.returncode, 1)
        self.assertIn("model.bin", result.stderr)
        self.assertFalse(target.exists())

    def test_auto_prefers_text_even_without_model(self):
        target = self.folder / "default.txt"
        result = self.cli("extract", self.media, "--model-dir", self.folder / "missing", "-o", target)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(target.read_text(encoding="utf-8").strip(), "First track")

    def test_empty_text_tracks_fall_back_to_audio(self):
        import pysubs2
        from argparse import Namespace

        target = self.folder / "fallback.srt"
        args = Namespace(mode="auto", stream=None, output=target, model_dir=self.folder,
                         denoise=True)
        info = subextract.probe(self.media)
        transcript = pysubs2.SSAFile()
        transcript.append(pysubs2.SSAEvent(start=2000, end=3000, text="语音"))
        with patch("pysubs2.load", side_effect=lambda *a, **kw: pysubs2.SSAFile()), \
                patch("subextract.validate_model"), \
                patch("subextract.transcribe", return_value=transcript) as asr:
            subextract.process(args, self.media, info["streams"], info["format"])
        asr.assert_called_once()
        self.assertIn("语音", target.read_text(encoding="utf-8"))

    def test_auto_device_falls_back_but_forced_cuda_fails(self):
        from argparse import Namespace

        args = Namespace(device="auto")
        with patch("subextract.prepare_cuda", side_effect=OSError("missing CUDA")), \
                patch("subextract.recognize") as recognize:
            subextract.transcribe("audio.wav", 3, self.folder, args)
            recognize.assert_called_once_with("audio.wav", 3, self.folder, args, "cpu")
            args.device = "cuda"
            with self.assertRaises(subextract.UserError):
                subextract.transcribe("audio.wav", 3, self.folder, args)


if __name__ == "__main__":
    unittest.main()

"""No model weights or sd-cli installation required for these tests."""

import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

from aether import diffusion
from aether.genio import GenerationError


def chunk(name, data):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


def sample_png(*, extra=b"", data=None):
    header = struct.pack(">IIBBBBB", 256, 256, 8, 2, 0, 0, 0)
    if data is None:
        data = zlib.compress(bytes(256 * (3 * 256 + 1)))
    return (
        diffusion._PNG + chunk(b"IHDR", header) + extra + chunk(b"IDAT", data) + chunk(b"IEND", b"")
    )


class DiffusionTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.cli = Path(sys.executable).resolve()
        self.checkpoint = Path(root) / "checkpoint with spaces.safetensors"
        self.checkpoint.write_bytes(b"test")
        self.options = {
            "width": 256,
            "height": 256,
            "steps": 17,
            "cfg": 5.5,
            "seed": 123,
            "negative": "blurry background",
        }
        self.progress = Mock()
        self.cancelled = Mock(return_value=False)
        self.popen = self.enterContext(patch.object(diffusion.subprocess, "Popen"))
        self.process = MagicMock()
        self.process.__enter__.return_value = self.process
        self.process.wait.return_value = 0
        self.process.poll.return_value = 0
        self.popen.return_value = self.process

    def render(self, prompt="A field in spring"):
        return diffusion.generate(
            self.cli, self.checkpoint, prompt, self.options, self.progress, self.cancelled
        )

    def test_one_local_png_without_prompt_metadata(self):
        prompt = "Un champ à l’aube\nMatin d’été 🌼"

        def launch(args, **kwargs):
            work = kwargs["cwd"]
            self.assertTrue(work.is_absolute())
            if os.name == "posix":
                self.assertEqual(work.stat().st_mode & 0o077, 0)
            self.assertIs(kwargs["shell"], False)
            for io in ("stdin", "stdout", "stderr"):
                self.assertEqual(kwargs[io], subprocess.DEVNULL)
            self.assertEqual(args[0], str(self.cli))
            self.assertIn("--disable-image-metadata", args)
            self.assertNotIn("--script", args)
            self.assertNotIn("--autodl", args)
            self.assertNotIn("--rpc-servers", args)
            values = {
                "--mode": "img_gen",
                "--model": str(self.checkpoint),
                "--batch-count": "1",
                "--width": "256",
                "--height": "256",
                "--steps": "17",
                "--cfg-scale": "5.5",
                "--seed": "123",
                "--output": "result.png",
            }
            for flag, value in values.items():
                self.assertEqual(args[args.index(flag) + 1], value)
            for flag, value in (
                ("--prompt-file", prompt),
                ("--negative-prompt-file", self.options["negative"]),
            ):
                path = work / args[args.index(flag) + 1]
                self.assertEqual(path.parent, work)
                self.assertEqual(path.read_text(encoding="utf8"), value)
                self.assertNotIn(value, " ".join(args))
                self.assertNotIn(value, str(kwargs["env"]))
                if os.name == "posix":
                    self.assertEqual(path.stat().st_mode & 0o077, 0)
            self.assertNotIn("OPENAI_API_KEY", kwargs["env"])
            self.assertNotIn("LD_PRELOAD", kwargs["env"])
            self.assertNotIn("HTTPS_PROXY", kwargs["env"])
            extra = chunk(b"tEXt", b"prompt\x00secret") + chunk(b"eXIf", b"private")
            (work / "result.png").write_bytes(sample_png(extra=extra))
            return self.process

        self.popen.side_effect = launch
        with patch.dict(
            os.environ,
            {"OPENAI_API_KEY": "secret", "LD_PRELOAD": "library", "HTTPS_PROXY": "private"},
        ):
            result = self.render(prompt)
        self.popen.assert_called_once()
        self.assertEqual(result, {"mime": "image/png", "data": sample_png()})
        self.assertFalse(self.popen.call_args.kwargs["cwd"].exists())
        self.assertNotIn(prompt, str(self.progress.mock_calls))
        self.process.kill.assert_not_called()

    def test_invalid_prompts_rejected_before_launch(self):
        for text in (
            "",
            "x" * 4097,
            "<lora:foo:1>",
            "embedding:dynamic",
            "http://example.org",
            "file:local",
            "@file",
            "C:\\local",
            "../path",
            "weights.safetensors",
            "＜tag＞",
            "a\x00b",
            "--script code",
            "\udfff",
            42,
        ):
            with self.subTest(text=repr(text)[:30]), self.assertRaises(GenerationError):
                self.render(text)
        self.options["negative"] = "embedding:special"
        with self.assertRaises(GenerationError):
            self.render()
        self.popen.assert_not_called()

    def test_settings_are_typed_and_bounded(self):
        for change in (
            {"width": 255},
            {"height": 266},
            {"height": 2048},
            {"width": True},
            {"seed": 4294967296},
            {"seed": -2},
            {"steps": 0},
            {"steps": 101},
            {"cfg": float("nan")},
            {"cfg": "1"},
            {"cfg": 31},
            {"extra": "--script"},
            {"workflow": {}},
        ):
            with self.subTest(change=change), self.assertRaises(GenerationError):
                diffusion.generate(
                    self.cli, self.checkpoint, "sunset", change, self.progress, self.cancelled
                )
        self.popen.assert_not_called()
        with patch.object(diffusion.secrets, "randbits", return_value=99):
            self.assertEqual(diffusion._settings({})["seed"], 99)
        self.assertEqual(diffusion._settings({"seed": 0})["seed"], 0)

    def test_reject_relative_or_ineligible_files(self):
        for path in (Path("foo.safetensors"), self.checkpoint.parent, self.cli):
            with self.assertRaises(GenerationError):
                diffusion.generate(self.cli, path, "lake", {}, self.progress, self.cancelled)
        self.popen.assert_not_called()

    def test_cancellation_before_launch(self):
        self.cancelled.return_value = True
        with self.assertRaisesRegex(GenerationError, "stopped"):
            self.render()
        self.popen.assert_not_called()

    def test_cancellation_reaps_and_cleans(self):
        self.process.poll.return_value = None
        self.process.wait.side_effect = [subprocess.TimeoutExpired("sd-cli", 0.15), 0]
        self.cancelled.side_effect = [False, False, False, True]
        with self.assertRaisesRegex(GenerationError, "stopped"):
            self.render()
        self.process.kill.assert_called_once()
        self.process.wait.assert_called_with()
        self.assertFalse(self.popen.call_args.kwargs["cwd"].exists())

    def test_timeout_stops_the_process(self):
        self.process.poll.return_value = None
        with (
            patch.object(diffusion, "_TIMEOUT", 0),
            self.assertRaisesRegex(GenerationError, "minutes"),
        ):
            self.render()
        self.process.kill.assert_called_once()
        self.assertFalse(self.popen.call_args.kwargs["cwd"].exists())

    def test_failures_cleanup_and_keep_paths_private(self):
        self.process.wait.return_value = 1
        with self.assertRaisesRegex(GenerationError, "render failed"):
            self.render()
        self.assertFalse(self.popen.call_args.kwargs["cwd"].exists())
        self.popen.side_effect = OSError("private filename")
        with self.assertRaises(GenerationError) as raised:
            self.render()
        self.assertNotIn("private", str(raised.exception))
        self.assertFalse(self.popen.call_args.kwargs["cwd"].exists())

    def test_invalid_or_wrong_dimension_png_rejected(self):
        path = self.checkpoint.parent / "result.png"
        for data in (
            b"not PNG",
            sample_png()[:-1],
            sample_png() + b"trailing",
            sample_png(data=b"broken"),
            sample_png(data=zlib.compress(b"x")),
            sample_png(data=zlib.compress(bytes(1 << 20))),
            sample_png(extra=chunk(b"FAKE", b"unexpected")),
        ):
            path.write_bytes(data)
            with self.assertRaises(GenerationError):
                diffusion._png(path, 256, 256)
        path.write_bytes(sample_png())
        with self.assertRaises(GenerationError):
            diffusion._png(path, 512, 512)
        with patch.object(diffusion, "_MAX_OUTPUT", 128), self.assertRaises(GenerationError):
            diffusion._png(path, 256, 256)


if __name__ == "__main__":
    unittest.main()

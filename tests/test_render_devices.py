"""Device detection and validated sd-cli flags, independent of GPU hardware."""

import hashlib
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from aether import diffusion
from aether import render_devices as rd
from aether.app import Workspace
from aether.genio import GenerationError
from tests.test_diffusion import sample_png


class RenderDevices(unittest.TestCase):
    def setUp(self):
        self.cpu = Path(sys.executable).resolve()
        self.card_a = rd._device_id("vulkan0", "Card A")
        self.card_b = rd._device_id("vulkan1", "Card B")
        self.probe = self.enterContext(patch.object(rd.subprocess, "run"))
        self.probe.return_value = SimpleNamespace(
            stdout=b"CPU\tHost\nVulkan0\tCard A\nVulkan1\tCard B\n"
        )

    def test_discovery_exposes_only_local_devices_and_skips_cpu_emulation(self):
        devices = rd._parse(
            "CPU\tLocal\nCUDA0\tCard A\nCUDA0\tDuplicate\nMetal\tApple\n"
            "Vulkan2\tllvmpipe (LLVM)\nVulkan3\tSwiftShader\nRPC0\tRemote\n"
            "Vulkan4=other\tUnrecognized\nCUDA1\t\ncuda01--help\tx"
        )
        self.assertEqual(devices, {"cuda0": ("CUDA0", "Card A"), "metal": ("Metal", "Apple")})

    def test_probe_cannot_forward_app_keys_or_load_remote_backends(self):
        with patch.dict(os.environ, {"HTTP_PROXY": "unused", "OPENAI_API_KEY": "unused"}):
            choices = rd.devices(self.cpu)
        self.assertEqual([c["id"] for c in choices], ["cpu", self.card_a, self.card_b])
        self.assertEqual(self.probe.call_args.args[0], [str(self.cpu), "--list-devices"])
        kwargs = self.probe.call_args.kwargs
        self.assertFalse(kwargs["shell"])
        self.assertNotIn("HTTP_PROXY", kwargs["env"])
        self.assertNotIn("OPENAI_API_KEY", kwargs["env"])
        self.assertFalse(Path(kwargs["cwd"]).exists())

    def test_timeout_and_missing_card_do_not_silently_change_the_requested_device(self):
        self.probe.side_effect = subprocess.TimeoutExpired("device probe", 12)
        self.assertEqual(rd.devices(self.cpu), [{"id": "cpu", "label": "CPU", "gpu": False}])
        with self.assertRaisesRegex(GenerationError, "GPU unavailable"):
            rd.arguments(self.cpu, self.card_a, {}, tiled=False)
        self.assertEqual(
            rd.arguments(self.cpu, "cpu", {}, tiled=False), (self.cpu, ["--backend", "cpu"])
        )

    def test_backend_slot_reassigned_to_different_gpu_requires_a_new_selection(self):
        card = rd.devices(self.cpu)[1]["id"]
        self.probe.return_value.stdout = b"Vulkan0\tCard B\nVulkan1\tCard A\n"
        with self.assertRaisesRegex(GenerationError, "GPU unavailable"):
            rd.arguments(self.cpu, card, {}, tiled=False)
        with self.assertRaisesRegex(GenerationError, "GPU unavailable"):
            rd.arguments(self.cpu, "cpu", {"decoder": card}, tiled=False)

    def test_independent_stages_and_soft_budgets(self):
        settings = {
            "encoder": "cpu",
            "decoder": self.card_b,
            "ram": 9,
            "vram": 5.25,
            "offload": True,
            "threads": 3,
            "attention": "flash",
            "segmented": "on",
            "batchedCfg": "off",
            "loraApply": "forward",
            "tileSize": 192,
            "tileOverlap": 0.4,
        }
        _, args = rd.arguments(self.cpu, self.card_a, settings, tiled=True)
        self.probe.assert_called_once()
        self.assertEqual(
            args,
            [
                "--backend",
                "diffusion=Vulkan0,clip=cpu,vae=Vulkan1",
                "--threads",
                "3",
                "--max-ram",
                "9",
                "--max-vram",
                "5.25",
                "--offload-to-cpu",
                "--attn-type",
                "flash",
                "--segmented-compute",
                "on",
                "--batched-cfg",
                "off",
                "--lora-apply-mode",
                "forward",
                "--vae-tile-size",
                "192",
                "--vae-tile-overlap",
                "0.4",
            ],
        )
        _, args = rd.arguments(self.cpu, self.card_b, {}, tiled=False)
        self.assertEqual(args, ["--backend", "Vulkan1"])

    def test_cpu_never_needs_a_gpu_probe(self):
        self.assertEqual(
            rd.arguments(self.cpu, "cpu", {"threads": 2, "ram": 3.5}, tiled=False)[1],
            ["--backend", "cpu", "--threads", "2", "--max-ram", "3.5"],
        )
        self.probe.assert_not_called()

    def test_invalid_requests_are_rejected_before_accessing_any_device(self):
        for device in ("rpc0", "cuda0,cpu", "diffusion=cpu", "-h", None, "", ["cpu"]):
            with self.subTest(device=device), self.assertRaises(GenerationError):
                rd.arguments(self.cpu, device, {}, tiled=False)
        for controls in (
            {"threads": True},
            {"threads": -1},
            {"threads": 257},
            {"ram": 0.01},
            {"offload": 1},
            {"vram": 5},
            {"decoder": "remote"},
            {"attention": "flash,clip=auto"},
            {"tileSize": 129},
            {"tileOverlap": 1},
            {"ram": float("nan")},
            {"loraApply": "unsupported"},
            {"segmented": []},
            {"encoder": None},
            {"batchedCfg": False},
            {"unrecognized": "flag"},
            {"tileOverlap": 0.7},
            {"tileSize": 384},
            None,
        ):
            with self.subTest(settings=controls), self.assertRaises(GenerationError):
                rd.arguments(self.cpu, "cpu", controls, tiled=False)
        self.probe.assert_not_called()

    @unittest.skipUnless(sys.platform == "linux", "Linux dual-engine layout")
    def test_bundle_uses_a_separate_engine_and_never_searches_the_path(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(sys, "frozen", True, create=True),
            patch.object(sys, "_MEIPASS", tmp, create=True),
        ):
            cpu = Path(tmp) / "diffusion/sd-cli"
            gpu = Path(tmp) / "diffusion-gpu/sd-cli"
            gpu.parent.mkdir()
            self.assertEqual(len(rd.devices(cpu)), 1)
            gpu.symlink_to(self.cpu)
            self.assertEqual(len(rd.devices(cpu)), 1)
            gpu.unlink()
            gpu.write_bytes(b"mock")
            gpu.chmod(0o700)
            self.assertEqual(rd.arguments(cpu, self.card_a, {}, tiled=False)[0], gpu)
            self.assertEqual(rd.arguments(cpu, "cpu", {}, tiled=False)[0], cpu)


class RenderChecks(unittest.TestCase):
    """Keep real job handling, device validation, private staging and PNG checks."""

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = Workspace(root / "models", data_root=root / "profile", offline=True)
        self.addCleanup(self.app.close)
        self.checkpoint = root / "example.safetensors"
        self.checkpoint.write_bytes(b"test")
        self.model = "a" * 64
        self.device = rd._device_id("vulkan0", "Graphics")
        self.request = {
            "model": self.model,
            "device": self.device,
            "size": 256,
            "confirm": f"{self.model}:{self.device}:256",
        }
        self.scan = self.enterContext(
            patch.object(rd, "_scan", return_value={self.device: ("Vulkan0", "Graphics")})
        )
        self.engine = self.enterContext(patch.object(diffusion, "_render"))
        self.models = self.enterContext(
            patch.object(self.app.hub, "image_model", side_effect=self.verified)
        )

    @contextmanager
    def verified(self, model, cancelled, progress):
        self.assertEqual(model, self.model)
        self.assertFalse(cancelled())
        progress(100)
        yield Path(sys.executable).resolve(), self.checkpoint

    def start(self):
        return self.app.dispatch("render-check", self.request)

    def collect(self, ticket):
        job = self.app.jobs.get(ticket["id"])
        self.assertEqual((job.channel, job.outbound), ("media", ""))
        job.thread.join(5)
        self.assertFalse(job.thread.is_alive())
        status = self.app.dispatch("status", ticket)
        self.assertFalse(self.app.jobs.tasks)
        return status

    def test_approval_is_bound_to_the_full_selection_and_no_custom_options(self):
        for change in (
            {"device": "cpu"},
            {"model": "b" * 64},
            {"size": 512},
            {"size": 256.0},
            {"model": "../other.safetensors"},
            {"confirm": True},
            {"device": "vulkan0,cpu"},
            {"device": ["cpu"]},
            {"prompt": "secret"},
            {"options": {}},
            {"comfyDesktop": True},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.app.dispatch("render-check", self.request | change)
        self.models.assert_not_called()
        self.scan.assert_not_called()
        self.engine.assert_not_called()
        self.assertFalse(self.app.jobs.tasks)

    def test_check_is_repeatable_and_returns_real_timings_without_an_image(self):
        image = sample_png()

        def simulate(args, work, report, cancelled):
            self.assertEqual(
                (work / "positive.txt").read_text(),
                "Blue mountains above a still lake, early morning light, watercolor",
            )
            self.assertEqual((work / "negative.txt").read_bytes(), b"")
            for flag, value in {
                "--backend": "Vulkan0",
                "--width": "256",
                "--height": "256",
                "--steps": "2",
                "--cfg-scale": "1",
                "--seed": "42",
                "--sampling-method": "euler",
                "--scheduler": "simple",
                "--batch-count": "1",
            }.items():
                self.assertEqual(args[args.index(flag) + 1], value)
            (work / "result.png").write_bytes(image)

        self.engine.side_effect = simulate
        clock = SimpleNamespace(perf_counter=Mock(side_effect=[5, 6, 10]))
        with patch.object(rd, "time", clock):
            status = self.collect(self.start())
        self.scan.assert_called_once()
        self.engine.assert_called_once()
        self.assertFalse(self.engine.call_args.args[1].exists())
        self.assertEqual(status["status"], "done", status)
        self.assertEqual(
            status["result"],
            {
                "model": self.model,
                "device": self.device,
                "size": 256,
                "verifySeconds": 1,
                "renderSeconds": 4,
                "totalSeconds": 5,
                "stepsPerSecond": 0.5,
                "imagesPerMinute": 12,
                "sha256": hashlib.sha256(image).hexdigest(),
            },
        )

    def test_missing_gpu_bad_output_or_verification_failure_emit_no_result(self):
        self.scan.return_value = {}
        self.assertIn("GPU unavailable", self.collect(self.start())["message"])
        self.engine.assert_not_called()
        self.request.update(device="cpu", confirm=self.model + ":cpu:256")
        self.engine.side_effect = lambda args, work, *_: (work / "result.png").write_bytes(b"bad")
        self.assertIn("invalid", self.collect(self.start())["message"])
        self.models.side_effect = ValueError("File changed")
        self.assertEqual(self.collect(self.start()), {"status": "error", "message": "File changed"})
        self.scan.assert_called_once()
        self.engine.assert_called_once()

    def test_cancellation_releases_the_single_media_slot(self):
        entered, resume = threading.Event(), threading.Event()

        def simulate(args, work, report, cancelled):
            entered.set()
            resume.wait(5)
            self.assertTrue(cancelled())
            (work / "result.png").write_bytes(sample_png())

        self.engine.side_effect = simulate
        ticket = self.start()
        try:
            self.assertTrue(entered.wait(5))
            with self.assertRaisesRegex(ValueError, "Another job"):
                self.start()
            self.app.dispatch("cancel", ticket)
        finally:
            resume.set()
        self.assertEqual(self.collect(ticket), {"status": "error", "message": "Stopped."})
        self.assertFalse(self.engine.call_args.args[1].exists())

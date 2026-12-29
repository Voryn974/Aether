"""Device detection and validated sd-cli flags, independent of GPU hardware."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aether import render_devices as rd
from aether.genio import GenerationError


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

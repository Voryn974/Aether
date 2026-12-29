"""Offline checks for the managed local checkpoint path. No model runtime is loaded."""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from aether import models
from aether.app import Workspace
from aether.image_components import Component
from scripts import windows_sandbox
from tests.test_image_controls import LORA, VAE, weights
from tests.test_models import hardware


def checkpoint(family="sd15", *, partial=False):
    """Small tensors with the model, decoder and CLIP signatures of supported families."""
    context = {"sd15": 768, "sd2": 1024, "sdxl": 2048, "refiner": 1280}[family]
    layers = [
        ("model.diffusion_model.input_blocks.0.0.weight", [320, 4, 3, 3]),
        ("model.diffusion_model.out.2.weight", [4, 320, 3, 3]),
        ("model.diffusion_model.block.attn2.to_k.weight", [2, context]),
        ("first_stage_model.encoder.conv_in.weight", [128, 3, 3, 3]),
        ("first_stage_model.decoder.conv_in.weight", [512, 4, 3, 3]),
        ("first_stage_model.decoder.conv_out.weight", [3, 128, 3, 3]),
    ]
    if not partial:
        if family == "sdxl":
            layers.extend(
                [
                    ("conditioner.embedders.0.transformer.token_embedding.weight", [2, 768]),
                    ("conditioner.embedders.1.model.token_embedding.weight", [2, 1280]),
                ]
            )
        else:
            layers.append(("cond_stage_model.transformer.token_embedding.weight", [2, context]))
    return weights(layers)


class LocalCheckpoints(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.hub = models.ModelHub(self.root / "library")
        self.addCleanup(self.hub.stop)
        self.enterContext(patch.object(self.hub, "hardware", return_value=hardware()))
        self.enterContext(patch.object(models, "_tool", return_value=Path("sd-cli")))
        self.source = self.root / "Sketch (1) vae.safetensors"
        self.source.write_bytes(checkpoint())

    def install(self, path=None, report=None, cancelled=lambda: False):
        return self.hub.import_checkpoint(path or self.source, report, cancelled)["id"]

    def assert_empty(self):
        for folder in (".index", "checkpoints"):
            self.assertEqual(list((self.hub.root / folder).iterdir()), [])
        self.assertEqual(list(self.hub.root.glob(".checkpoint-*")), [])

    def test_local_sandbox_compatible_copy_without_network_or_source_path(self):
        progress = Mock()
        for family in ("sd15", "sd2", "sdxl"):
            with self.subTest(family=family), patch.object(models, "_open") as network:
                data = checkpoint(family)
                self.source.write_bytes(data)
                uid = self.install(report=progress)
                progress.assert_called_with(len(data), len(data))
                record = self.hub.inventory()[0]
                self.assertEqual(record["id"], uid)
                self.assertEqual(record["file"], self.source.name)
                self.assertEqual(record["family"], family)
                self.assertEqual(record["source"], "local")
                self.assertEqual(record["category"], "checkpoints")
                self.assertEqual(record["sha256"], hashlib.sha256(data).hexdigest())
                manifest = json.loads(self.hub._manifest(uid).read_text())
                self.assertNotIn(str(self.root), json.dumps(manifest))
                self.assertEqual(manifest["revision"], "")
                self.assertEqual(self.hub.image_components()["checkpoints"][0]["id"], uid)
                self.assertEqual(
                    windows_sandbox._library(self.hub.root, "image"), (len(data), len(data))
                )
                with self.hub.image_model(uid, lambda: False) as (_, path):
                    self.assertFalse(self.source.samefile(path))
                    self.assertEqual(path.stat().st_nlink, 1)
                    self.assertEqual(path.read_bytes(), data)
                self.hub.remove(uid)
                self.assertEqual(self.source.read_bytes(), data)
                self.assert_empty()
                network.assert_not_called()

    def test_rejects_masked_components_split_files_unknown_layout_and_tampering(self):
        for data in (
            b"not a model",
            LORA,
            VAE,
            checkpoint(partial=True),
            checkpoint("refiner"),
            checkpoint()[:-1],
            checkpoint() + b"extra",
        ):
            self.source.write_bytes(data)
            with self.assertRaises(ValueError):
                self.install()
            self.assert_empty()
        for filename in ("image.ckpt", "image-01-of-02.safetensors", "nul.safetensors"):
            path = self.root / filename
            if os.name != "nt":
                path.write_bytes(checkpoint())
            with self.assertRaises(ValueError):
                self.install(path)
            self.assert_empty()
        with self.assertRaises(ValueError):
            self.hub.import_image_component(self.source, "checkpoints")

    def test_duplicate_and_changed_copy(self):
        uid = self.install()
        other = self.root / "other.safetensors"
        other.write_bytes(checkpoint())
        with self.assertRaisesRegex(ValueError, "already"):
            self.install(other)
        self.assertEqual(len(self.hub.inventory()), 1)
        path = Path(self.hub.inventory()[0]["path"])
        path.write_bytes(checkpoint()[:-1] + b"\x01")
        with self.assertRaisesRegex(ValueError, "changed after import"):
            with self.hub.image_model(uid, lambda: False):
                self.fail("Changed checkpoint was loaded")
        self.assertEqual(self.source.read_bytes(), checkpoint())

    def test_stop_disk_and_source_change_leave_no_partial_copy(self):
        reports = []
        with self.assertRaisesRegex(RuntimeError, "cancelled"):
            self.install(report=lambda n, total: reports.append(n), cancelled=lambda: bool(reports))
        self.assert_empty()
        with patch(
            "aether.image_components.shutil.disk_usage", return_value=SimpleNamespace(free=5)
        ):
            with self.assertRaisesRegex(ValueError, "space"):
                self.install()
        self.assert_empty()
        source = Component.inspect("checkpoints", self.source)
        self.source.write_bytes(checkpoint() + b"changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            source.copy(self.root / "staged")
        self.assertFalse((self.root / "staged").exists())

    def test_conflict_does_not_overwrite_weights_or_metadata(self):
        original = models.publish_new
        for parent in ("checkpoints", ".index"):

            def publish(staged, target):
                if target.parent.name == parent:
                    target.write_bytes(b"keep me")
                original(staged, target)

            with patch.object(models, "publish_new", side_effect=publish):
                with self.assertRaisesRegex(ValueError, "already exists"):
                    self.install()
            (conflict,) = (self.hub.root / parent).iterdir()
            self.assertEqual(conflict.read_bytes(), b"keep me")
            conflict.unlink()
            self.assert_empty()

    @unittest.skipIf(os.name == "nt", "Link creation needs developer privileges on Windows.")
    def test_rejects_links_and_linked_directories(self):
        linked = self.root / "alias.safetensors"
        linked.symlink_to(self.source)
        folder = self.root / "alias"
        folder.symlink_to(self.root, target_is_directory=True)
        for path in (linked, folder / self.source.name):
            with self.assertRaises(ValueError):
                self.install(path)
        hard = self.root / "link.safetensors"
        os.link(self.source, hard)
        with self.assertRaises(ValueError):
            self.install(hard)
        self.assert_empty()

    def test_renderer_cannot_supply_a_path(self):
        app = Workspace(self.root / "other", offline=True, data_root=self.root / "data")
        self.addCleanup(app.close)
        with self.assertRaises(ValueError):
            app.dispatch("checkpoint-import", {"confirm": True, "path": str(self.source)})
        self.assertEqual(app.hub.inventory(), [])

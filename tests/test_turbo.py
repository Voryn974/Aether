"""Turbo identification depends on reviewed, managed checkpoints, never their names alone."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from aether import comfy, generation, models
from aether.genio import Call, GenerationError
from tests.test_models import Response, hardware, sibling, snapshot


def checkpoint(width):
    header = json.dumps(
        {
            "model.diffusion_model.block.attn2.to_k.weight": {"shape": [320, width]},
            "cond_stage_model.clip.token_embedding.weight": {},
            "first_stage_model.decoder.conv_in.weight": {},
        }
    ).encode()
    return len(header).to_bytes(8, "little") + header + bytes(20)


class TurboTests(unittest.TestCase):
    def setUp(self):
        self.hub = models.ModelHub(Path(self.enterContext(tempfile.TemporaryDirectory())))
        self.hw = hardware(sd_cli=True, sd_cpu=True)
        self.enterContext(patch.object(self.hub, "hardware", return_value=self.hw))

    def test_official_complete_files_only_with_matching_sha_size_and_repository(self):
        catalog = [item for item in self.hub.catalog() if item["repo"] in models._TURBO_REPOS]
        self.assertEqual(
            {item["suggested_file"] for item in catalog},
            {"sd_turbo.safetensors", "sd_xl_turbo_1.0_fp16.safetensors"},
        )
        for preset in models._TURBO:
            with self.subTest(filename=preset.filename):
                expected = {
                    "rfilename": preset.filename,
                    "size": preset.size,
                    "lfs": {"size": preset.size, "sha256": preset.sha256},
                }
                changed = {**expected, "lfs": {"size": preset.size, "sha256": "f" * 64}}
                wrong_size = {
                    **expected,
                    "size": 4200,
                    "lfs": {"size": 4200, "sha256": preset.sha256},
                }
                response = snapshot(
                    expected,
                    changed,
                    wrong_size,
                    {**expected, "rfilename": "renamed.safetensors"},
                    sibling("vae/diffusion_pytorch_model.safetensors"),
                    id=preset.repo,
                    pipeline_tag="text-to-image",
                )
                (item,) = models._artifacts(preset.repo, response)
                offer = item.describe(self.hw)
                self.assertEqual(offer["family"], "sd2" if preset.variant == "sd" else "sdxl")
                self.assertEqual(offer["turboVariant"], preset.variant)
                self.assertFalse(offer["comfy_only"])
                response.update(id="Example/sd-turbo", siblings=[expected])
                (other,) = models._artifacts(response["id"], response)
                self.assertNotIn("turboVariant", other.describe(self.hw))

    def install(self, preset, data):
        fixture = preset._replace(size=len(data), sha256=hashlib.sha256(data).hexdigest())
        self.enterContext(patch.object(models, "_TURBO", (fixture,)))
        response = snapshot(
            sibling(preset.filename, data), id=preset.repo, pipeline_tag="text-to-image"
        )
        with patch.object(models, "_open", return_value=Response(json.dumps(response).encode())):
            offer = self.hub.lookup(preset.repo)[0]
        with patch.object(models, "_open", return_value=Response(data)):
            return self.hub.download(offer["id"], Mock(), lambda: False)

    def test_library_and_comfy_refresh_keep_only_locally_verified_variant(self):
        saved = self.install(models._TURBO[0], checkpoint(1024))
        self.assertEqual(self.hub.inventory()[0]["turboVariant"], "sd")
        self.assertEqual(self.hub.image_index()["checkpoints"][0]["turboVariant"], "sd")
        name, adapter = saved["local_name"], "a" * 64
        with (
            patch.object(comfy, "checkpoints", return_value=[name]),
            patch.object(comfy, "_component_names", return_value={adapter: "art.safetensors"}),
            patch.object(Call, "send", return_value={}) as metadata,
        ):
            selected = (name, [adapter])
            for request in (None, selected):
                rows = generation.comfy_components(self.hub.image_index, request)
                self.assertEqual(rows["checkpoints"][0]["turboVariant"], "sd")
            metadata.return_value = {"modelspec.architecture": "stable-diffusion-xl-turbo-v1"}
            untrusted = generation.comfy_components()
            self.assertNotIn("turboVariant", untrusted["checkpoints"][0])
            changed = generation.comfy_components(self.hub.image_index, selected)
            self.assertEqual(changed["checkpoints"][0]["family"], "conflict")
            self.assertNotIn("turboVariant", changed["checkpoints"][0])

    def test_comfy_rechecks_the_file_before_queuing(self):
        data = checkpoint(2048)
        saved = self.install(models._TURBO[1], data)
        graph = comfy.templates()["image"]["workflow"]
        graph["1"]["inputs"]["ckpt_name"] = saved["local_name"]
        call = Call("comfy")
        with (
            patch.object(Call, "send", return_value={}),
            patch.object(self.hub, "_verify", wraps=self.hub._verify) as verify,
        ):
            for _ in range(2):
                comfy._check_image_files(call, graph, None, self.hub.image_index)
            self.assertEqual(verify.call_count, 1)
            path = Path(saved["path"])
            stamp = path.stat().st_mtime_ns + 2_000_000_000
            path.write_bytes(data[:-1] + b"x")
            os.utime(path, ns=(stamp, stamp))
            with self.assertRaisesRegex(GenerationError, "Turbo verification failed"):
                comfy._check_image_files(call, graph, None, self.hub.image_index)
            self.assertEqual(verify.call_count, 2)

    def test_inconsistent_header_never_gets_a_turbo_profile(self):
        saved = self.install(models._TURBO[0], checkpoint(768))
        self.assertNotIn("turboVariant", saved)
        self.assertEqual(saved["family"], "conflict")
        self.assertEqual(self.hub.image_index()["checkpoints"], [])

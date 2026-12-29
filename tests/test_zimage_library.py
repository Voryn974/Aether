"""The Z-Image Turbo starter requires three specific, independently verified files."""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from aether import models
from aether import zimage_library as zimage
from aether.genio import GenerationError
from tests.test_models import Response, hardware, sibling, snapshot


class ZImageLibrary(unittest.TestCase):
    def setUp(self):
        self.hub = models.ModelHub(Path(self.enterContext(tempfile.TemporaryDirectory())))
        self.enterContext(patch.object(self.hub, "hardware", side_effect=hardware))

    def test_one_catalog_choice_and_three_exact_public_offers(self):
        (choice,) = [row for row in self.hub.catalog() if row["repo"] == zimage.REPO]
        self.assertEqual(choice["size"], 20_690_152_836)
        self.assertEqual(choice["suggested_file"], zimage.PARTS["diffusion_models"].file)
        self.assertEqual(choice["fit"]["level"], "unknown")
        self.assertIn("ComfyUI", choice["fit"]["reason"])
        self.assertEqual(
            models._fit(
                next(m for m in models._CATALOG if m.repo == zimage.REPO),
                hardware(disk=choice["size"]),
            )["level"],
            "unlikely",
        )
        files = []
        for part in zimage.PARTS.values():
            row = {
                "rfilename": part.file,
                "size": part.size,
                "lfs": {"size": part.size, "sha256": part.sha256},
            }
            files.extend(
                (
                    row,
                    {**row, "lfs": {"size": part.size, "sha256": "a" * 64}},
                    {**row, "rfilename": part.file.replace(".safetensors", "_fp8.safetensors")},
                )
            )
        response = snapshot(*files, id=zimage.REPO, pipeline_tag=None)
        matches = list(models._artifacts(zimage.REPO, response))
        self.assertEqual(len(matches), 3)
        self.assertEqual({m.category for m in matches}, zimage.PARTS.keys())
        self.assertTrue(all(m.describe(hardware())["zImage"] for m in matches))
        response.update(id="Example/Z-Image-Turbo")
        self.assertFalse(any(m.z_image for m in models._artifacts(response["id"], response)))

    def install(self):
        data = {
            category: (2).to_bytes(8, "little") + b"{}" + category.encode()
            for category in zimage.PARTS
        }
        parts = {
            key: part._replace(size=len(data[key]), sha256=hashlib.sha256(data[key]).hexdigest())
            for key, part in zimage.PARTS.items()
        }
        self.enterContext(patch.object(zimage, "PARTS", parts))
        entries = [sibling(part.file, data[key]) for key, part in parts.items()]
        response = snapshot(*entries, id=zimage.REPO, pipeline_tag=None)
        with patch.object(models, "_open", return_value=Response(json.dumps(response).encode())):
            offers = self.hub.lookup(zimage.REPO)
        saved = {}
        for offer in offers:
            self.assertEqual(self.hub.image_index(query_zimage=True), {})
            with self.assertRaisesRegex(GenerationError, "complete"):
                self.hub.image_index(verify_zimage=True)
            key = offer["category"]
            with patch.object(models, "_open", return_value=Response(data[key])):
                saved[key] = self.hub.download(offer["id"], Mock(), lambda: False)
        return saved

    def test_complete_set_excludes_components_from_individual_sd_pickers(self):
        installed = self.install()
        files = {k: row["local_name"] for k, row in installed.items()}
        self.assertEqual(self.hub.image_index(query_zimage=True), files)
        self.assertEqual(self.hub.image_index(), {"checkpoints": [], "vae": [], "loras": []})
        self.assertTrue(all(row["zImage"] and row["comfy_only"] for row in self.hub.inventory()))
        filtered = self.hub.image_index({k: {name} for k, name in files.items()})
        for category, filename in files.items():
            self.assertEqual(filtered[category], [{"label": filename, "kind": "zimage"}])
        path = Path(installed["vae"]["path"])
        path.rename(self.hub.root / "checkpoints" / path.name)
        self.assertEqual(self.hub.image_index(query_zimage=True), {})

    def test_cancelled_or_changed_set_cannot_reach_the_renderer(self):
        installed = self.install()
        with patch.object(self.hub, "_verify", wraps=self.hub._verify) as verify:
            with self.assertRaisesRegex(RuntimeError, "cancelled"):
                self.hub.image_index(verify_zimage=True, cancelled=lambda: verify.call_count > 0)
            verify.reset_mock()
            for _ in range(2):
                self.assertEqual(
                    self.hub.image_index(verify_zimage=True),
                    {k: row["local_name"] for k, row in installed.items()},
                )
            self.assertEqual(verify.call_count, 3)
            path = Path(installed["text_encoders"]["path"])
            stamp = path.stat().st_mtime_ns + 2_000_000_000
            path.write_bytes(path.read_bytes()[:-1] + b"x")
            os.utime(path, ns=(stamp, stamp))
            with self.assertRaisesRegex(GenerationError, "verification failed"):
                self.hub.image_index(verify_zimage=True)
            self.assertEqual(verify.call_count, 4)

    def test_replacement_of_earlier_file_while_verifying_others_fails(self):
        self.install()
        verified = []
        real = self.hub._verify

        def replace_during_check(item, path, cancelled):
            real(item, path, cancelled)
            verified.append(path)
            if len(verified) == 3:
                verified[0].write_bytes(b"changed")

        with (
            patch.object(self.hub, "_verify", side_effect=replace_during_check),
            self.assertRaisesRegex(GenerationError, "verification failed"),
        ):
            self.hub.image_index(verify_zimage=True)

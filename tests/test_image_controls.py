"""Image controls using tiny synthetic tensors, local fixtures and simulated providers."""

import hashlib
import json
import math
import os
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from aether import comfy, diffusion, generation, image_options, models
from aether.app import Workspace
from aether.genio import Call, ComfyImage, GenerationError
from aether.image_components import Component
from tests.test_diffusion import chunk, sample_png


def weights(parts, *, duplicate=False):
    offset = 0
    header = {}
    for name, shape in parts:
        end = offset + 2 * math.prod(shape)
        header[name] = {"dtype": "F16", "shape": shape, "data_offsets": [offset, end]}
        offset = end
    raw = json.dumps(header).encode()
    if duplicate:
        raw = raw[:-1] + b"," + raw[1:]
    return len(raw).to_bytes(8, "little") + raw + bytes(offset)


LORA = weights([("layer.lora_up.weight", [4, 2]), ("layer.lora_down.weight", [2, 3])])
VAE = weights([("decoder.conv_in.weight", [2, 4, 3, 3]), ("decoder.conv_out.weight", [3, 2, 3, 3])])
SD15 = weights([("unet.attn2.to_k.weight", [4, 768])])
XL_LORA = weights(
    [("unet.attn2.to_k.lora_up.weight", [4, 2]), ("unet.attn2.to_k.lora_down.weight", [2, 2048])]
)


class Components(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.hub = models.ModelHub(self.root / "library")
        self.enterContext(patch.object(models, "_tool", return_value=None))
        self.addCleanup(self.hub.stop)

    def source(self, data=LORA, name="my adapter.safetensors"):
        path = self.root / name
        path.write_bytes(data)
        return path

    def test_offline_import_and_stale_folder_ids(self):
        source = self.source()
        adapter = self.hub.import_image_component(source, "loras")
        decoder = self.hub.import_image_component(self.source(VAE, "decoder.safetensors"), "vae")
        self.assertEqual(source.read_bytes(), LORA)
        inventory = self.hub.image_components()
        self.assertEqual(inventory["loras"], [adapter])
        self.assertEqual(inventory["vae"], [decoder])
        self.assertNotIn(str(self.root), json.dumps(inventory))
        self.assertEqual(adapter["source"], "folder")
        self.assertEqual(len(adapter["id"]), 64)
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.hub.import_image_component(source, "loras")
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.hub.resolve_components(image_options.parse({"vae": adapter["id"]}))
        path = self.hub.root / "loras" / source.name
        path.write_bytes(LORA + b"changed")
        controls = image_options.parse({"loras": [{"id": adapter["id"], "weight": 1}]})
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.hub.resolve_components(controls)

    def test_reject_truncated_mislabeled_or_unsupported_components(self):
        wrong_shape = weights([("x.lora_down.weight", [1, 2]), ("x.lora_up.weight", [2, 3])])
        duplicate = weights([("x.weight", [1, 1])], duplicate=True)
        for category, data in [
            ("vae", LORA),
            ("loras", VAE),
            ("../other", LORA),
            ("loras", b"not a model"),
            ("loras", LORA[0:-1]),
            ("loras", duplicate),
            ("loras", wrong_shape),
            ("loras", (8 * 1024**2 + 1).to_bytes(8, "little") + b"{"),
        ]:
            with self.subTest(category=category), self.assertRaises(ValueError):
                self.hub.import_image_component(self.source(data), category)
        for name in ("adapter.ckpt", "nul.safetensors", "file-1234567890abcdef.safetensors"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.hub.import_image_component(self.root / name, "loras")
        for category in ("loras", "vae"):
            self.assertEqual(list((self.hub.root / category).iterdir()), [])

    def test_interrupted_import_never_publishes_incomplete_weights(self):
        source = self.source()
        folder = self.hub.root / "loras"

        def interrupt(component, staged):
            self.assertEqual(staged.suffix, ".part")
            staged.write_bytes(LORA[:16])
            self.assertFalse((folder / source.name).exists())
            self.assertEqual(self.hub.image_components()["loras"], [])
            raise OSError("interrupted")

        with patch.object(Component, "copy", interrupt), self.assertRaises(ValueError):
            self.hub.import_image_component(source, "loras")
        self.assertEqual(list(folder.iterdir()), [])
        self.hub.import_image_component(source, "loras")
        self.assertEqual((folder / source.name).read_bytes(), LORA)

    def test_file_created_during_import_is_not_replaced(self):
        source = self.source()
        folder = self.hub.root / "loras"
        target = folder / source.name
        original = Component.copy

        def compete(component, staged):
            original(component, staged)
            target.write_bytes(b"keep me")

        with (
            patch.object(Component, "copy", compete),
            self.assertRaisesRegex(ValueError, "already exists"),
        ):
            self.hub.import_image_component(source, "loras")
        self.assertEqual(list(folder.iterdir()), [target])
        self.assertEqual(target.read_bytes(), b"keep me")

    @unittest.skipIf(os.name == "nt", "Link creation needs developer privileges on Windows.")
    def test_links_skipped_by_scanner_and_picker(self):
        source = self.source()
        folder = self.hub.root / "loras"
        linked = folder / "link.safetensors"
        linked.symlink_to(source)
        hard = folder / "hard.safetensors"
        os.link(source, hard)
        self.assertEqual(self.hub.image_components()["loras"], [])
        for file in (linked, hard):
            with self.assertRaises(ValueError):
                self.hub.import_image_component(file, "loras")

    def test_installed_adapter_family_comes_from_weights(self):
        data = weights(
            [
                ("lora_unet_double_blocks_11_img_attn_qkv.lora_down.weight", [2, 3072]),
                ("lora_unet_double_blocks_11_img_attn_qkv.lora_up.weight", [4, 2]),
            ]
        )
        item = models._Artifact(
            "Example/illustration-lora",
            "f" * 40,
            "pytorch_lora_weights.safetensors",
            len(data),
            hashlib.sha256(data).hexdigest(),
            "image",
            "Check model card",
        )
        self.hub._path(item).write_bytes(data)
        self.hub._manifest(item.id).write_text(json.dumps(asdict(item)))
        self.assertEqual(self.hub.inventory()[0]["family"], "flux1")
        self.assertEqual(self.hub.image_components()["loras"][0]["family"], "flux1")

    def test_managed_hash_rechecked_and_damaged_manifest_never_becomes_an_unverified_file(self):
        item = models._Artifact(
            "Example/illustration-lora",
            "f" * 40,
            "drawing.safetensors",
            len(LORA),
            hashlib.sha256(LORA).hexdigest(),
            "image",
            "Check model card",
        )
        path = self.hub._path(item)
        path.write_bytes(LORA)
        self.assertEqual(self.hub.image_components()["loras"], [])
        self.hub._manifest(item.id).write_text(json.dumps(asdict(item)))
        entry = self.hub.image_components()["loras"][0]
        self.assertEqual(entry["source"], "library")
        self.assertEqual(entry["id"], item.id)
        path.write_bytes(LORA[:-1] + b"a")
        controls = image_options.parse({"loras": [{"id": entry["id"], "weight": 1}]})
        asset = self.hub.resolve_components(controls)[item.id]
        output = self.root / "staged.safetensors"
        with self.assertRaisesRegex(ValueError, "checksum"):
            asset.copy(output)
        self.assertFalse(output.exists())
        self.hub._manifest(item.id).write_text("{}")
        self.assertEqual(self.hub.image_components()["loras"], [])

    def test_cancellation_and_change_during_staging(self):
        source = self.source()
        output = self.root / "staged.safetensors"
        component = Component.inspect("loras", source)
        with self.assertRaisesRegex(GenerationError, "stopped"):
            component.copy(output, lambda: True)
        self.assertFalse(output.exists())
        source.write_bytes(LORA + b"more")
        with self.assertRaisesRegex(GenerationError, "changed"):
            component.copy(output)
        self.assertFalse(output.exists())

    def test_render_only_synthetic_lora_tags_reach_the_engine(self):
        files = [self.source(LORA, f"Art {i}.safetensors") for i in range(3)]
        ids = [self.hub.import_image_component(path, "loras")["id"] for path in files]
        decoder = self.hub.import_image_component(self.source(VAE, "separate.safetensors"), "vae")
        options = {
            "loras": [{"id": uid, "weight": w} for uid, w in zip(ids, (1, -0.5, 2))],
            "confirmUnknown": True,
            "vae": decoder["id"],
            "clipSkip": 2,
            "vaeTiling": True,
            "tile": "xy",
            "sampler": "dpmpp_2m",
            "scheduler": "karras",
            "device": "cpu",
            "compute": {"threads": 2, "tileSize": 320, "tileOverlap": 0.25, "loraApply": "forward"},
            "width": 256,
            "height": 256,
            "seed": 19,
        }
        directories = []

        def run(args, work, progress, cancelled):
            directories.append(work)
            for flag, value in (
                ("--backend", "cpu"),
                ("--threads", "2"),
                ("--vae-tile-size", "320"),
                ("--vae-tile-overlap", "0.25"),
                ("--lora-apply-mode", "forward"),
                ("--lora-model-dir", "adapters"),
                ("--vae", "decoder.safetensors"),
                ("--clip-skip", "2"),
                ("--sampling-method", "dpm++2m"),
                ("--scheduler", "karras"),
            ):
                self.assertEqual(args[args.index(flag) + 1], value)
            self.assertIn("--circular", args)
            self.assertIn("--vae-tiling", args)
            self.assertNotIn("landscape", repr(args))
            self.assertNotIn("Art 0", repr(args))
            self.assertEqual((work / "decoder.safetensors").read_bytes(), VAE)
            for i in (1, 2, 3):
                self.assertEqual((work / "adapters" / f"adapter{i}.safetensors").read_bytes(), LORA)
            self.assertEqual(
                (work / "positive.txt").read_text(),
                "landscape <lora:adapter1:1.000000> <lora:adapter2:-0.500000> <lora:adapter3:2.000000>",
            )
            (work / "result.png").write_bytes(sample_png())

        with patch.object(diffusion, "_render", run):
            result = diffusion.generate(
                Path(sys.executable).resolve(),
                self.source(),
                "landscape",
                options,
                Mock(),
                lambda: False,
                resolve=self.hub.resolve_components,
            )
        self.assertEqual(result["data"], sample_png())
        self.assertFalse(directories[0].exists())

    def test_recheck_adapter_family_before_staging_even_with_confirmation(self):
        checkpoint = models._Artifact(
            "Example/image",
            "c" * 40,
            "base.safetensors",
            len(SD15),
            hashlib.sha256(SD15).hexdigest(),
            "image",
            "check license",
        )
        path = self.hub._path(checkpoint)
        path.write_bytes(SD15)
        self.hub._manifest(checkpoint.id).write_text(json.dumps(asdict(checkpoint)))
        adapter = self.hub.import_image_component(self.source(XL_LORA), "loras")
        inventory = self.hub.image_components()
        self.assertEqual(
            inventory["checkpoints"], [{"id": checkpoint.id, "label": path.name, "family": "sd15"}]
        )
        self.assertEqual(adapter["family"], "sdxl")
        self.assertEqual(inventory["loras"][0]["family"], "sdxl")
        unknown = self.hub.import_image_component(
            self.source(LORA, "sd15-style.safetensors"), "loras"
        )
        self.assertEqual(unknown["family"], "unknown")
        with patch.object(diffusion, "_render") as render, patch.object(Component, "copy") as stage:
            for uid, confirm, message in (
                (adapter["id"], False, "Incompatible"),
                (adapter["id"], True, "Incompatible"),
                (unknown["id"], False, "Unknown"),
            ):
                with (
                    self.subTest(uid=uid, confirm=confirm),
                    self.assertRaisesRegex(GenerationError, message),
                ):
                    diffusion.generate(
                        Path(sys.executable).resolve(),
                        path,
                        "landscape",
                        {"loras": [{"id": uid, "weight": 1}], "confirmUnknown": confirm},
                        Mock(),
                        lambda: False,
                        resolve=self.hub.resolve_components,
                    )
            render.assert_not_called()
            stage.assert_not_called()

    def managed_decoder(self, repo):
        item = models._Artifact(
            repo,
            "c" * 40,
            "sdxl.vae.safetensors",
            len(VAE),
            hashlib.sha256(VAE).hexdigest(),
            "image",
            "mit",
        )
        self.hub._path(item).write_bytes(VAE)
        self.hub._manifest(item.id).write_text(json.dumps(asdict(item)))
        return item.id

    def test_mismatched_decoder_stops_before_staging(self):
        # SD and SDXL decoders have identical tensors, so a wrong one never fails to load.
        xl = self.managed_decoder("madebyollin/sdxl-vae-fp16-fix")
        other = self.managed_decoder("Example/sdxl-vae")
        rows = {row["id"]: row["family"] for row in self.hub.image_components()["vae"]}
        self.assertEqual(rows, {xl: "sdxl", other: "unknown"})
        checkpoint = self.source(SD15, "base.safetensors")

        def render(args, work, progress, cancelled):
            (work / "result.png").write_bytes(sample_png())

        def generate(uid):
            return diffusion.generate(
                Path(sys.executable).resolve(),
                checkpoint,
                "landscape",
                {"vae": uid, "width": 256, "height": 256},
                Mock(),
                lambda: False,
                resolve=self.hub.resolve_components,
            )

        with patch.object(diffusion, "_render", side_effect=render) as run:
            with (
                patch.object(Component, "copy") as stage,
                self.assertRaisesRegex(GenerationError, "SDXL decoder with SD 1.x checkpoint"),
            ):
                generate(xl)
            stage.assert_not_called()
            run.assert_not_called()
            self.assertEqual(generate(other)["data"], sample_png())

    def test_on_device_starting_image_is_private_and_metadata_free(self):
        options = {"width": 256, "height": 256, "initImage": "c" * 64, "strength": 0.6}
        files = []

        def run(args, work, progress, cancelled):
            files.append(work / "input.png")
            self.assertEqual(args[args.index("--init-img") + 1], "input.png")
            self.assertEqual(args[args.index("--strength") + 1], "0.6")
            self.assertNotIn(options["initImage"], repr(args))
            self.assertEqual(files[0].read_bytes(), sample_png())
            (work / "result.png").write_bytes(sample_png())

        arguments = (
            Path(sys.executable).resolve(),
            self.source(),
            "landscape",
            options,
            Mock(),
            lambda: False,
        )
        with patch.object(diffusion, "_render", run):
            for resolver in (None, lambda token: b"malformed"):
                with self.assertRaises(GenerationError):
                    diffusion.generate(*arguments, resolve_image=resolver)
            resolver = Mock(return_value=sample_png(extra=chunk(b"tEXt", b"title\\0private")))
            diffusion.generate(*arguments, resolve_image=resolver)
        resolver.assert_called_once_with(options["initImage"])
        self.assertFalse(files[0].exists())

    def test_native_only_import_and_no_remote_scans(self):
        session = Workspace(self.root / "session", offline=True, data_root=self.root / "data")
        self.addCleanup(session.close)
        with patch.object(Call, "send") as network:
            data = session.dispatch("image-components", {"provider": "diffusion"})
            self.assertEqual(data["devices"][0]["id"], "cpu")
            for provider in ("openai", "lmstudio", "https://example.invalid"):
                with self.assertRaises(ValueError):
                    session.dispatch("image-components", {"provider": provider})
            with self.assertRaises(ValueError):
                session.dispatch(
                    "image-import", {"confirm": True, "path": "outside", "category": "vae"}
                )
            network.assert_not_called()


class Validation(unittest.TestCase):
    def test_repository_names_and_paths(self):
        for repo, file, expected in (
            ("Example/sd-vae-ft-mse-original", "model.safetensors", "vae"),
            ("Example/lcm-lora-sdv1-5", "model.safetensors", "loras"),
            ("Example/portrait", "pytorch_lora_weights.safetensors", "loras"),
            ("Example/portrait", "sdxl.vae.safetensors", "vae"),
            ("Example/portrait", "loras/skin.safetensors", "loras"),
            ("Example/portrait", "vae/full.safetensors", "vae"),
            ("Example/portrait", "floral.safetensors", "checkpoints"),
        ):
            with self.subTest(repo=repo, file=file):
                self.assertEqual(models.safetensors_category(repo, file, "image"), expected)

    def test_controls_are_constrained(self):
        adapter = {"id": "0" * 64, "weight": 1}
        for invalid in (
            {"loras": [adapter, adapter]},
            {"loras": [dict(adapter, id=str(i) * 64) for i in range(4)]},
            {"loras": [dict(adapter, id="file.safetensors")]},
            {"loras": [dict(adapter, extra="flag")]},
            {"vae": "file.safetensors"},
            {"clipSkip": 5},
            {"clipSkip": True},
            {"clipSkip": -1},
            {"vaeTiling": 1},
            {"tile": "diagonal"},
            {"sampler": "euler --script"},
            {"scheduler": "/path"},
            {"sampler": {}},
            {"scheduler": False},
            {"initImage": "file:///local.png"},
            {"initImage": "a" * 63},
            {"strength": 0.5},
            {"confirmUnknown": True},
            {"loras": [adapter], "confirmUnknown": 1},
            *({"initImage": "a" * 64, "strength": w} for w in (0, -1, True, 1.01, math.nan, "1")),
            *({"loras": [dict(adapter, weight=w)]} for w in (True, 0, -2.001, 3, math.nan, "1")),
        ):
            with self.subTest(options=invalid), self.assertRaises(GenerationError):
                image_options.parse(invalid)
        with self.assertRaises(GenerationError):
            image_options.parse({"tile": "x"}, comfy=True)


class ComfyStarter(unittest.TestCase):
    def setUp(self):
        self.names = {
            "CheckpointLoaderSimple": ("ckpt_name", ["base.safetensors"]),
            "LoraLoader": (
                "lora_name",
                [
                    "art.safetensors",
                    "texture.safetensors",
                    "../unavailable.safetensors",
                    "invalid.ckpt",
                ],
            ),
            "VAELoader": ("vae_name", ["decoder.safetensors", "pixel_space"]),
        }
        self.graph = None
        self.replaced = set()
        self.metadata = {}
        self.upload = None
        self.subfolder = ""
        self.send = self.enterContext(patch.object(Call, "send", side_effect=self.endpoint))

    def endpoint(self, path, body=None, **kwargs):
        if path.startswith("/api/view_metadata/"):
            filename = parse_qs(urlsplit(path).query)["filename"][0]
            if filename not in self.metadata:
                raise GenerationError("Metadata unavailable")
            return self.metadata[filename]
        if path == "/api/upload/image":
            self.assertIsInstance(body, ComfyImage)
            self.upload = body
            return {"name": body.filename, "type": "input", "subfolder": self.subfolder}
        if path.startswith("/api/object_info/"):
            kind = path.rsplit("/", 1)[-1]
            module = "nodes"
            if kind == "VAEDecodeTiled":
                fields = {
                    k: []
                    for k in (
                        "tile_size",
                        "overlap",
                        "samples",
                        "vae",
                        "temporal_size",
                        "temporal_overlap",
                    )
                }
            elif kind == "CLIPSetLastLayer":
                fields = {"clip": [], "stop_at_clip_layer": []}
            elif kind == "ImageScale":
                fields = {k: [] for k in ("image", "upscale_method", "width", "height", "crop")}
            elif kind == "LoadImage":
                fields = {"image": []}
            elif kind == "VAEEncode":
                fields = {"pixels": [], "vae": []}
            elif kind == "EmptySD3LatentImage":
                module = "comfy_extras.nodes_sd3"
                fields = {"width": [], "height": [], "batch_size": []}
            elif kind == "FluxGuidance":
                module = "comfy_extras.nodes_flux"
                fields = {"conditioning": [], "guidance": []}
            else:
                key, names = self.names[kind]
                fields = {key: ["COMBO", {"options": names}]}
            if kind in self.replaced:
                module = "unapproved"
            return {kind: {"python_module": module, "input": {"required": fields}}}
        if path == "/api/prompt":
            self.graph = body["prompt"]
            return {"prompt_id": "image_job"}
        if path == "/api/history/image_job":
            prefix = self.graph["7"]["inputs"]["filename_prefix"]
            returned = {"filename": prefix + "_00001_.png", "type": "output"}
            return {"image_job": {"outputs": {"7": {"images": [returned]}}}}
        self.assertTrue(path.startswith("/api/view?"))
        return sample_png()

    def request(self, options, **dependencies):
        return generation.generate(
            {
                "provider": "comfy",
                "mode": "image",
                "model": "base.safetensors",
                "prompt": "painted hills",
                "options": options,
            },
            **dependencies,
        )

    def flux_index(self, variant):
        self.metadata["base.safetensors"] = {"modelspec.architecture": f"Flux.1-{variant}"}
        return Mock(
            return_value={
                "checkpoints": [
                    {"label": "base.safetensors", "family": "flux1", "fluxVariant": variant}
                ]
            }
        )

    def test_flux_presets_and_selected_adapters_keep_checkpoint_identity(self):
        for variant, steps in (("schnell", 4), ("dev", 20)):
            index = self.flux_index(variant)
            self.metadata["art.safetensors"] = {"modelspec.architecture": "Flux.1-dev"}
            items = generation.comfy_components(index)
            self.assertEqual(items["checkpoints"][0]["fluxVariant"], variant)
            lora = items["loras"][0]
            selected = generation.comfy_components(index, ("base.safetensors", [lora["id"]]))
            self.assertEqual(selected["checkpoints"][0]["fluxVariant"], variant)
            opts = {"fluxVariant": variant, "loras": [{"id": lora["id"], "weight": 0.75}]}
            self.request(opts, image_index=index)
            self.assertEqual(index.call_args.kwargs["verify_flux"], variant)
            self.assertEqual(self.graph["4"]["class_type"], "EmptySD3LatentImage")
            sampler = self.graph["5"]["inputs"]
            self.assertEqual(sampler["model"], ["8", 0])
            self.assertEqual(sampler["steps"], steps)
            self.assertEqual(sampler["cfg"], 1)
            self.assertEqual(sampler["sampler_name"], "euler")
            self.assertEqual(sampler["scheduler"], "simple")
            if variant == "dev":
                self.assertEqual(self.graph["15"]["class_type"], "FluxGuidance")
                self.assertEqual(
                    self.graph["15"]["inputs"], {"conditioning": ["2", 0], "guidance": 3.5}
                )
                self.assertEqual(sampler["positive"], ["15", 0])
            else:
                self.assertNotIn("15", self.graph)
                self.assertEqual(sampler["positive"], ["2", 0])

    def test_flux_image_variation_uses_checkpoint_vae_and_user_guidance(self):
        opts = {"fluxVariant": "dev", "fluxGuidance": 4.25, "initImage": "a" * 64, "strength": 0.3}
        self.request(
            opts, image_index=self.flux_index("dev"), resolve_image=lambda token: sample_png()
        )
        self.assertEqual(self.graph["15"]["inputs"]["guidance"], 4.25)
        self.assertEqual(self.graph["4"]["class_type"], "VAEEncode")
        self.assertEqual(self.graph["4"]["inputs"]["vae"], ["1", 2])
        self.assertEqual(self.graph["5"]["inputs"]["denoise"], 0.3)

    def test_unverified_stale_or_replaced_flux_inputs_do_not_queue(self):
        index = self.flux_index("dev")
        opts = {"fluxVariant": "dev"}
        with self.assertRaisesRegex(GenerationError, "verified"):
            self.request(opts)
        with self.assertRaisesRegex(GenerationError, "Unsupported checkpoint"):
            self.request({}, image_index=index)
        with self.assertRaisesRegex(GenerationError, "matching verified"):
            self.request({"fluxVariant": "schnell"}, image_index=index)
        for missing in ("EmptySD3LatentImage", "FluxGuidance"):
            self.replaced = {missing}
            with self.assertRaisesRegex(GenerationError, "built-in"):
                self.request(opts, image_index=index)
        self.replaced.clear()
        self.metadata["base.safetensors"] = {"modelspec.architecture": "Flux.1-schnell"}
        with self.assertRaisesRegex(GenerationError, "different FLUX"):
            self.request(opts, image_index=index)
        self.metadata.clear()
        with self.assertRaisesRegex(GenerationError, "Cannot confirm"):
            self.request(opts, image_index=index)
        self.assertIsNone(self.graph)

    def test_flux_values_and_workflow_restricted_before_server_access(self):
        with self.assertRaises(GenerationError):
            image_options.parse({"fluxVariant": "dev"})
        for unsupported in (
            {"fluxGuidance": True},
            {"fluxGuidance": math.nan},
            {"fluxGuidance": 11},
            {"fluxVariant": "schnell", "fluxGuidance": 2},
            {"fluxVariant": "flux2"},
            {"negative": "text"},
            {"cfg": 7},
            {"sampler": "lcm"},
            {"scheduler": "karras"},
            {"vae": "b" * 64},
            {"clipSkip": 2},
            {"width": 520},
        ):
            with self.subTest(options=unsupported), self.assertRaises(GenerationError):
                self.request({"fluxVariant": "dev", **unsupported})
        for forbidden in ("FluxGuidance", "EmptySD3LatentImage"):
            workflow = comfy.templates()["image"]["workflow"]
            workflow["4"]["class_type"] = forbidden
            with self.assertRaisesRegex(GenerationError, "Unsupported"):
                self.request({"workflow": workflow})
        self.send.assert_not_called()

    def test_loader_chain_and_controls(self):
        items = generation.comfy_components()
        self.assertEqual(len(items["loras"]), 2)
        self.assertEqual(len(items["vae"]), 1)
        for item in items["loras"] + items["vae"]:
            self.assertEqual(item["source"], "comfy")
            self.assertNotIn(item["label"], item["id"])
        opts = {
            "loras": [
                {"id": entry["id"], "weight": amount}
                for entry, amount in zip(items["loras"], (1.25, -0.5))
            ],
            "confirmUnknown": True,
            "vae": items["vae"][0]["id"],
            "sampler": "lcm",
            "scheduler": "simple",
            "clipSkip": 2,
            "vaeTiling": True,
            "workflow": comfy.templates()["image"]["workflow"],
        }
        self.assertEqual(self.request(opts)["data"], sample_png())
        graph = self.graph
        self.assertEqual(graph["8"]["class_type"], "LoraLoader")
        self.assertEqual(graph["8"]["inputs"]["model"], ["1", 0])
        self.assertEqual(graph["8"]["inputs"]["clip"], ["1", 1])
        self.assertEqual(graph["8"]["inputs"]["strength_model"], 1.25)
        self.assertEqual(graph["9"]["inputs"]["model"], ["8", 0])
        self.assertEqual(graph["9"]["inputs"]["clip"], ["8", 1])
        self.assertEqual(graph["9"]["inputs"]["strength_clip"], -0.5)
        self.assertEqual(graph["5"]["inputs"]["model"], ["9", 0])
        self.assertEqual(graph["5"]["inputs"]["sampler_name"], "lcm")
        self.assertEqual(graph["5"]["inputs"]["scheduler"], "simple")
        self.assertEqual(graph["11"]["inputs"], {"clip": ["9", 1], "stop_at_clip_layer": -2})
        self.assertEqual(graph["2"]["inputs"]["clip"], ["11", 0])
        self.assertEqual(graph["3"]["inputs"]["clip"], ["11", 0])
        self.assertEqual(graph["6"]["class_type"], "VAEDecodeTiled")
        self.assertEqual(graph["6"]["inputs"]["vae"], ["12", 0])
        self.assertEqual(graph["12"]["inputs"]["vae_name"], "decoder.safetensors")
        self.assertEqual(opts["workflow"], comfy.templates()["image"]["workflow"])

    def test_selected_metadata_is_rechecked_before_upload_and_queue(self):
        self.metadata["base.safetensors"] = {"modelspec.architecture": "stable-diffusion-v1"}
        self.metadata["art.safetensors"] = {"ss_base_model_version": "sd_v1-5"}
        items = generation.comfy_components()
        model, adapter = items["checkpoints"][0], items["loras"][0]
        self.assertEqual(model["family"], "sd15")
        self.assertEqual(adapter["family"], "sd15")
        opts = {
            "loras": [{"id": adapter["id"], "weight": 1}],
            "initImage": "b" * 64,
            "strength": 0.75,
        }
        self.metadata["art.safetensors"] = {"modelspec.architecture": "stable-diffusion-xl-v1-base"}
        with self.assertRaisesRegex(GenerationError, "Incompatible"):
            self.request({**opts, "confirmUnknown": True}, resolve_image=lambda token: sample_png())
        del self.metadata["art.safetensors"]
        with self.assertRaisesRegex(GenerationError, "Unknown"):
            self.request(opts, resolve_image=lambda token: sample_png())
        self.assertIsNone(self.upload)
        self.assertIsNone(self.graph)

    def test_mismatched_decoder_never_reaches_comfyui(self):
        self.metadata["base.safetensors"] = {"modelspec.architecture": "stable-diffusion-v1"}
        uid = generation.comfy_components()["vae"][0]["id"]
        opts = {"vae": uid, "initImage": "b" * 64, "strength": 0.75}
        workflow = comfy.templates()["image"]["workflow"]
        workflow["12"] = {
            "class_type": "VAELoader",
            "inputs": {"vae_name": "decoder.safetensors"},
        }
        workflow["6"]["inputs"]["vae"] = ["12", 0]
        xl = {"modelspec.architecture": "stable-diffusion-xl-v1-base/vae"}
        library = Mock(return_value={"vae": [{"label": "decoder.safetensors", "family": "sdxl"}]})
        for metadata, index in ((xl, None), ({}, library)):
            self.metadata["decoder.safetensors"] = metadata
            for options in (opts, {"workflow": workflow}):
                with (
                    self.subTest(options=options, library=bool(index)),
                    self.assertRaisesRegex(GenerationError, "Incompatible VAE"),
                ):
                    self.request(
                        options, image_index=index, resolve_image=lambda token: sample_png()
                    )
        self.assertIsNone(self.upload)
        self.assertIsNone(self.graph)
        self.metadata["decoder.safetensors"] = {"modelspec.architecture": "stable-diffusion-v1/vae"}
        self.request(opts, resolve_image=lambda token: sample_png())
        self.assertEqual(self.graph["12"]["inputs"]["vae_name"], "decoder.safetensors")

    def test_shared_library_audio_and_video_are_excluded_from_image_picker_and_queue(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        hub = models.ModelHub(root)
        self.addCleanup(hub.stop)
        for kind, file, loader in (
            ("audio", "sound.safetensors", "CheckpointLoaderSimple"),
            ("video", "vae/video.safetensors", "VAELoader"),
        ):
            item = models._Artifact(
                "Example/test",
                "d" * 40,
                file,
                len(VAE),
                hashlib.sha256(VAE).hexdigest(),
                kind,
                "test",
            )
            hub._path(item).write_bytes(VAE)
            hub._manifest(item.id).write_text(json.dumps(asdict(item)))
            self.names[loader][1].append(item.local_name)
        self.assertEqual(hub.image_index(), {"checkpoints": [], "loras": [], "vae": []})
        unfiltered = generation.comfy_components()
        video = next(v for v in unfiltered["vae"] if v["label"].startswith("video-"))
        filtered = generation.comfy_components(hub.image_index)
        self.assertEqual([v["label"] for v in filtered["checkpoints"]], ["base.safetensors"])
        self.assertEqual([v["label"] for v in filtered["vae"]], ["decoder.safetensors"])
        with self.assertRaisesRegex(GenerationError, "image decoder"):
            self.request({"vae": video["id"], "initImage": "a" * 64}, image_index=hub.image_index)
        self.assertIsNone(self.upload)
        self.assertIsNone(self.graph)

    def test_more_precise_flux_version_wins_only_for_compatible_family(self):
        for local, reported, expected in (
            ("flux", "flux.1-dev", "flux1"),
            ("flux2", "flux", "flux2"),
            ("flux2", "flux.1-dev", "conflict"),
        ):
            self.metadata["art.safetensors"] = {"modelspec.architecture": reported}
            with self.subTest(local=local, reported=reported):
                self.assertEqual(
                    comfy._reported_family(Call("comfy"), "loras", "art.safetensors", local),
                    expected,
                )

    def test_large_remote_library_only_reads_bounded_metadata_and_rechecks_selection(self):
        self.names["LoraLoader"][1][:] = [f"art{i:03d}.safetensors" for i in range(100)]
        self.metadata["art099.safetensors"] = {"ss_base_model_version": "sdxl"}
        summary = generation.comfy_components()
        reads = [
            call
            for call in self.send.call_args_list
            if call.args[0].startswith("/api/view_metadata/")
        ]
        self.assertLessEqual(len(reads), 12)
        adapter = summary["loras"][-1]
        self.assertEqual(adapter["family"], "unknown")
        selection = ("base.safetensors", [adapter["id"]])
        selected = generation.comfy_components(selection=selection)
        self.assertEqual(selected["loras"][0]["family"], "sdxl")
        self.assertEqual(len(selected["loras"]), 1)

        def local(names):
            return {"loras": [{"label": adapter["label"], "family": "sd15"}]}

        conflicted = generation.comfy_components(local, selection)
        self.assertEqual(conflicted["loras"][0]["family"], "conflict")
        with self.assertRaisesRegex(GenerationError, "Conflicting"):
            self.request(
                {"loras": [{"id": adapter["id"], "weight": 1}], "confirmUnknown": True},
                image_index=local,
            )
        self.assertIsNone(self.graph)

    def test_only_explicit_local_image_upload_generates_a_fixed_encode_chain(self):
        token = "d" * 64
        resolver = Mock(return_value=sample_png(extra=chunk(b"tEXt", b"private")))
        vae = generation.comfy_components()["vae"][0]["id"]
        opts = {"initImage": token, "strength": 0.4, "width": 384, "height": 448, "vae": vae}
        self.request(opts, resolve_image=resolver)
        resolver.assert_called_once_with(token)
        self.assertEqual(self.upload.png, sample_png())
        self.assertNotIn(token, repr(self.graph))
        self.assertRegex(self.upload.filename, r"^aether_[a-f0-9]{32}\.png$")
        self.assertEqual(self.graph["13"]["inputs"], {"image": self.upload.filename})
        self.assertEqual(self.graph["14"]["inputs"]["width"], 384)
        self.assertEqual(self.graph["14"]["inputs"]["height"], 448)
        self.assertEqual(self.graph["4"]["class_type"], "VAEEncode")
        self.assertEqual(self.graph["4"]["inputs"], {"pixels": ["14", 0], "vae": ["12", 0]})
        self.assertEqual(self.graph["5"]["inputs"]["denoise"], 0.4)

    def test_do_not_upload_if_loader_is_replaced_or_queue_on_unexpected_upload_path(self):
        opts = {"initImage": "a" * 64}
        self.replaced.add("LoadImage")
        with self.assertRaisesRegex(GenerationError, "built-in"):
            self.request(opts, resolve_image=lambda token: sample_png())
        self.assertIsNone(self.upload)
        self.replaced.clear()
        self.subfolder = "unexpected"
        with self.assertRaisesRegex(GenerationError, "input path"):
            self.request(opts, resolve_image=lambda token: sample_png())
        self.assertIsNone(self.graph)

    def test_no_stale_component_or_unconfirmed_loader_submission(self):
        items = generation.comfy_components()
        self.names["LoraLoader"][1].clear()
        with self.assertRaisesRegex(GenerationError, "unavailable"):
            self.request({"loras": [{"id": items["loras"][0]["id"], "weight": 1}]})
        self.replaced.add("VAELoader")
        with self.assertRaisesRegex(GenerationError, "built-in"):
            self.request({"vae": items["vae"][0]["id"]})
        self.replaced.add("LoraLoader")
        with self.assertRaisesRegex(GenerationError, "built-in"):
            generation.comfy_components()
        self.assertIsNone(self.graph)

    def test_custom_graph_never_receives_extra_nodes_or_service_calls(self):
        graph = comfy.templates()["image"]["workflow"]
        graph["5"]["inputs"]["steps"] = 4
        with self.assertRaisesRegex(GenerationError, "starter"):
            self.request({"workflow": graph, "clipSkip": 2})
        with self.assertRaisesRegex(GenerationError, "starter"):
            self.request({"workflow": graph, "initImage": "d" * 64})
        graph["1"]["inputs"]["ckpt_name"] = "not-selected.safetensors"
        with self.assertRaisesRegex(GenerationError, "selected"):
            self.request({"workflow": graph})
        graph["1"]["inputs"]["ckpt_name"] = "base.safetensors"
        graph["4"]["class_type"] = "LoraLoader"
        with self.assertRaisesRegex(GenerationError, "Unsupported"):
            self.request({"workflow": graph})
        with self.assertRaisesRegex(GenerationError, "tiling"):
            self.request({"tile": "x"})
        self.send.assert_not_called()

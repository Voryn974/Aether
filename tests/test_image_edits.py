"""Validate edit plans, built-in node contracts, and privacy before upload."""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aether import comfy, comfy_edits, image_options
from aether.app import Workspace
from aether.genio import Call, ComfyImage, GenerationError
from tests.test_appearance import _png

# The supported built-in API surface only. No third-party node or model is needed.
REQUIRED = {
    "CheckpointLoaderSimple": "ckpt_name",
    "LoraLoader": "model clip lora_name strength_model strength_clip",
    "VAELoader": "vae_name",
    "VAEEncode": "pixels vae",
    "VAEDecode": "samples vae",
    "CLIPSetLastLayer": "clip stop_at_clip_layer",
    "CLIPTextEncode": "clip text",
    "LoadImage": "image",
    "SaveImage": "images filename_prefix",
    "ImageScale": "image upscale_method width height crop",
    "ImageToMask": "image channel",
    "ImagePadForOutpaint": "image top bottom left right feathering",
    "ImageCompositeMasked": "destination source x y resize_source",
    "SetLatentNoiseMask": "samples mask",
    "ImageBlend": "image1 image2 blend_mode blend_factor",
    "ImageSharpen": "image sharpen_radius sigma alpha",
    "ImageBlur": "image blur_radius sigma",
    "ControlNetLoader": "control_net_name",
    "ControlNetApplyAdvanced": "positive negative control_net image strength start_percent end_percent",
    "Canny": "image low_threshold high_threshold",
    "UpscaleModelLoader": "model_name",
    "ImageUpscaleWithModel": "upscale_model image",
    "KSampler": "model positive negative latent_image seed steps cfg denoise sampler_name scheduler",
    "KSamplerAdvanced": (
        "model positive negative latent_image noise_seed steps cfg sampler_name scheduler "
        "add_noise start_at_step end_at_step return_with_leftover_noise"
    ),
}
EXTRA = {
    "ImageToMask": "nodes_mask",
    "ImageCompositeMasked": "nodes_mask",
    "ImageBlend": "nodes_post_processing",
    "ImageSharpen": "nodes_post_processing",
    "ImageBlur": "nodes_post_processing",
    "Canny": "nodes_canny",
    "UpscaleModelLoader": "nodes_upscale_model",
    "ImageUpscaleWithModel": "nodes_upscale_model",
}
CHOICES = {
    "control_net_name": ["pose.safetensors", "old.pth", "nested/guide.safetensors"],
    "model_name": ["up.safetensors", "file://bad.safetensors", "up.pkl"],
    "ckpt_name": ["main.safetensors"],
    "lora_name": ["fine.safetensors", "ink.safetensors"],
    "vae_name": ["colour.safetensors"],
    "channel": ["red"],
    "crop": ["disabled"],
    "upscale_method": ["bicubic", "lanczos"],
    "sampler_name": ["euler"],
    "scheduler": ["normal"],
    "blend_mode": ["normal"],
    "add_noise": ["enable", "disable"],
    "return_with_leftover_noise": ["enable", "disable"],
}
PAD = {"left": 64, "top": 0, "right": 48, "bottom": 0, "feather": 16}
TOKEN = "a" * 64
MASK = "b" * 64


class ImageEdits(unittest.TestCase):
    def setUp(self):
        self.uploads = []
        self.call = Call("comfy")
        self.graph = {}
        self.wrong_family = False
        self.missing = ""
        self.custom = ""
        self.send = self.enterContext(patch.object(Call, "send", side_effect=self.endpoint))
        self.tools = comfy_edits.scan(self.call)
        self.guide = {
            "model": self.tools["controlnet"][0]["id"],
            "image": "c" * 64,
            "kind": "pose",
            "strength": 0.7,
            "start": 0,
            "end": 1,
        }
        self.up = self.tools["upscale_models"][0]["id"]
        self.loras = list(comfy._component_names(self.call, "loras"))
        self.send.reset_mock()

    def endpoint(self, path, body=None, **_kwargs):
        if path.startswith("/api/object_info/"):
            name = path.split("/")[-1]
            module = "comfy_extras." + EXTRA[name] if name in EXTRA else "nodes"
            required = {
                key: (["COMBO", {"options": CHOICES[key]}] if key in CHOICES else [])
                for key in REQUIRED[name].split()
            }
            if self.missing == name:
                required["unexpected"] = []
            return {
                name: {
                    "python_module": "third.party" if name == self.custom else module,
                    "input": {
                        "required": required,
                        "optional": {"mask": []} if name == "ImageCompositeMasked" else {},
                    },
                }
            }
        if path.startswith("/api/view_metadata/"):
            mismatch = self.wrong_family and "/controlnet?" in path
            return {
                "modelspec.architecture": "stable-diffusion-xl-v1-base"
                if mismatch
                else "stable-diffusion-v1"
            }
        if path == "/api/upload/image":
            self.assertIsInstance(body, ComfyImage)
            self.assertEqual(body.png, _png())
            self.uploads.append(body.filename)
            return {"name": body.filename, "type": "input", "subfolder": ""}
        if path == "/api/prompt":
            self.graph = body["prompt"]
            return {"prompt_id": "render"}
        if path == "/api/history/render":
            prefix = self.graph["7"]["inputs"]["filename_prefix"]
            item = {"type": "output", "filename": prefix + "_00001_.png"}
            return {"render": {"outputs": {"7": {"images": [item]}}}}
        self.assertTrue(path.startswith("/api/view?"))
        return _png()

    def render(self, edit, model="main.safetensors", resolve=lambda _: _png(), **opts):
        return comfy.generate(
            self.call,
            "image",
            model,
            "A quiet lake",
            dict(initImage=TOKEN, edit=edit, **opts),
            resolve_image=resolve,
        )

    def nodes(self, kind):
        return [node["inputs"] for node in self.graph.values() if node["class_type"] == kind]

    def test_stacked_guides_and_timed_loras(self):
        self.assertEqual([f["label"] for f in self.tools["controlnet"]], ["pose.safetensors"])
        self.assertEqual([f["label"] for f in self.tools["upscale_models"]], ["up.safetensors"])
        guides = [
            dict(self.guide, image=t * 64, kind=k)
            for t, k in (("c", "map"), ("d", "pose"), ("e", "canny"))
        ]
        timings = [
            {"id": self.loras[0], "first": 2, "last": 4},
            {"id": self.loras[1], "first": 4, "last": 6},
        ]
        self.render(
            {
                "mask": MASK,
                "timings": timings,
                "guides": guides,
                "confirmGuides": True,
                "upscaler": self.up,
                "scale": 1.5,
            },
            loras=[{"id": uid, "weight": 1} for uid in self.loras],
            steps=8,
            seed=88,
            clipSkip=2,
            strength=0.5,
        )
        self.assertEqual(len(set(self.uploads)), 5)
        self.assertNotIn(MASK, str(self.graph))
        self.assertEqual(len(self.nodes("Canny")), 1)
        self.assertEqual(len(self.nodes("ControlNetLoader")), 3)
        self.assertEqual(len(self.nodes("ControlNetApplyAdvanced")), 12)
        self.assertEqual(len(self.nodes("SetLatentNoiseMask")), 1)
        self.assertEqual(len(self.nodes("ImageCompositeMasked")), 1)
        samplers = self.nodes("KSamplerAdvanced")
        self.assertEqual(
            [(s["start_at_step"], s["end_at_step"]) for s in samplers],
            [(8, 9), (9, 11), (11, 12), (12, 14), (14, 16)],
        )
        self.assertEqual([s["add_noise"] for s in samplers], ["enable", *(["disable"] * 4)])
        self.assertEqual(
            [s["return_with_leftover_noise"] for s in samplers], ["enable"] * 4 + ["disable"]
        )
        self.assertEqual([s["noise_seed"] for s in samplers], [88] * 5)
        self.assertEqual(self.nodes("ImageScale")[-1]["width"], 768)
        self.assertEqual(self.nodes("UpscaleModelLoader"), [{"model_name": "up.safetensors"}])
        visited = set()

        def walk(key, parents):
            self.assertNotIn(key, parents)
            if key in visited:
                return
            visited.add(key)
            for value in self.graph[key]["inputs"].values():
                if isinstance(value, list):
                    walk(value[0], parents | {key})

        walk("7", set())
        self.assertEqual(visited, self.graph.keys())

    def test_outpaint_composites_in_the_enlarged_frame(self):
        self.render({"expand": PAD, "scale": 2}, width=320, height=256)
        self.assertEqual(len(self.uploads), 1)
        self.assertEqual(self.nodes("ImagePadForOutpaint")[0]["feathering"], 16)
        composite = self.nodes("ImageCompositeMasked")[0]
        self.assertEqual(composite["destination"][0], composite["mask"][0])
        self.assertEqual(composite["mask"][1], 1)
        self.assertEqual(self.nodes("ImageScale")[-1]["width"], 864)

    def test_finish_uses_no_model_text_or_sampler(self):
        self.render(
            {"finishOnly": True, "scale": 2, "clean": 0.25, "sharp": 0.4}, model="image-finish"
        )
        self.assertEqual(len(self.uploads), 1)
        self.assertEqual(self.nodes("ImageBlur")[0]["sigma"], 1.2)
        self.assertEqual(self.nodes("ImageSharpen")[0]["alpha"], 0.4)
        self.assertFalse(self.nodes("CheckpointLoaderSimple"))
        self.assertFalse(self.nodes("KSampler"))
        self.assertNotIn("quiet lake", str(self.graph))

    def test_unsupported_inputs_do_not_access_the_service(self):
        for invalid in (
            {},
            None,
            {"workflow": {}},
            {"mask": "local.png"},
            {"mask": TOKEN},
            {"mask": MASK, "expand": PAD},
            {"clean": math.nan},
            {"sharp": True},
            {"scale": 4},
            {"upscaler": "thing.safetensors"},
            {"expand": dict(PAD, left=5)},
            {"expand": dict(PAD, left=1024, right=1024)},
            {"timings": [{"id": self.loras[0], "first": 1, "last": 3}]},
            {"finishOnly": 1},
            {"finishOnly": True, "mask": MASK},
            {"guides": [self.guide]},
            {"guides": [self.guide], "confirmGuides": 1},
            {"guides": [dict(self.guide, end=0)], "confirmGuides": True},
            {"guides": [dict(self.guide, kind="plugin")], "confirmGuides": True},
            {"guides": [self.guide] * 4, "confirmGuides": True},
        ):
            with self.subTest(raw=invalid), self.assertRaises(GenerationError):
                self.render(invalid)
        with self.assertRaises(GenerationError):
            image_options.parse({"edit": {"scale": 2}})
        graph = comfy.templates()["image"]["workflow"]
        graph["2"]["inputs"]["text"] = "changed"
        with self.assertRaises(GenerationError):
            self.render({"scale": 2}, workflow=graph)
        self.send.assert_not_called()

    def test_stale_models_incompatible_families_and_changed_nodes_stop_before_upload(self):
        edit = {"guides": [self.guide], "confirmGuides": True}
        self.wrong_family = True
        with self.assertRaisesRegex(GenerationError, "same family"):
            self.render(edit)
        self.wrong_family = False
        with self.assertRaisesRegex(GenerationError, "no longer available"):
            self.render(dict(edit, guides=[dict(self.guide, model="0" * 64)]))
        with self.assertRaisesRegex(GenerationError, "upscaler"):
            self.render({"upscaler": "0" * 64})
        self.missing = "ControlNetApplyAdvanced"
        with self.assertRaisesRegex(GenerationError, "ControlNetApplyAdvanced"):
            self.render(edit)
        self.custom = "ImageCompositeMasked"
        with self.assertRaisesRegex(GenerationError, "ImageCompositeMasked"):
            self.render({"mask": MASK})
        self.custom = ""
        with self.assertRaises(GenerationError):
            self.render({"mask": MASK}, resolve=lambda token: _png() if token == TOKEN else b"")
        self.assertFalse(self.uploads)
        self.assertFalse(self.graph)

    def test_scan_distinguishes_a_failed_connection_from_empty_folders(self):
        with patch.object(comfy_edits, "_component_names") as names:
            names.side_effect = GenerationError("offline")
            with self.assertRaisesRegex(GenerationError, "selected ComfyUI"):
                comfy_edits.scan(self.call)
            names.side_effect = [{}, GenerationError("optional loader absent")]
            self.assertEqual(comfy_edits.scan(self.call), {"controlnet": [], "upscale_models": []})

    def test_scan_is_bound_to_the_explicit_service(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = Workspace(root / "models", data_root=root / "prefs", offline=True)
        self.addCleanup(app.close)
        args = {"provider": "comfy", "comfyDesktop": True}
        with patch.object(comfy_edits, "scan", return_value={}) as scan:
            app.dispatch("image-edit-tools", args)
            self.assertTrue(scan.call_args.args[0].comfy_desktop)
            for bad in (
                dict(args, port=8000),
                dict(args, provider="cloud"),
                dict(args, comfyDesktop="true"),
            ):
                with self.assertRaises(ValueError):
                    app.dispatch("image-edit-tools", bad)
            scan.assert_called_once()

"""Exercise the verified three-file ComfyUI starter without downloading weights."""

import unittest
from unittest.mock import patch

from aether import comfy, generation, image_family, image_options
from aether.genio import Call, GenerationError
from tests.test_diffusion import sample_png

MODEL = "denoiser.safetensors"
ENCODER = "text.safetensors"
VAE = "decoder.safetensors"
ADAPTER = "brush.safetensors"
SD = "base.safetensors"
INITIAL = {"initImage": "a" * 64, "strength": 0.4}


class ZImageGraph(unittest.TestCase):
    def setUp(self):
        self.files = {"diffusion_models": MODEL, "text_encoders": ENCODER, "vae": VAE}
        self.verified = False
        self.metadata = {"base_model": "Tongyi-MAI/Z-Image-Turbo"}
        self.graph = self.upload = None
        self.modules = {
            "EmptySD3LatentImage": "comfy_extras.nodes_sd3",
            "ModelSamplingAuraFlow": "comfy_extras.nodes_model_advanced",
        }
        required = {
            "CheckpointLoaderSimple": "ckpt_name",
            "UNETLoader": "unet_name weight_dtype",
            "CLIPLoader": "clip_name type",
            "VAELoader": "vae_name",
            "CLIPTextEncode": "text clip",
            "ConditioningZeroOut": "conditioning",
            "ModelSamplingAuraFlow": "model shift",
            "EmptySD3LatentImage": "width height batch_size",
            "KSampler": "model seed steps cfg sampler_name scheduler positive negative latent_image denoise",
            "VAEDecode": "samples vae",
            "VAEDecodeTiled": "samples vae tile_size overlap temporal_size temporal_overlap",
            "SaveImage": "images filename_prefix",
            "LoadImage": "image",
            "ImageScale": "image upscale_method width height crop",
            "VAEEncode": "pixels vae",
            "LoraLoader": "lora_name",
            "LoraLoaderModelOnly": "model lora_name strength_model",
        }
        self.nodes = {kind: dict.fromkeys(fields.split()) for kind, fields in required.items()}
        self.nodes["UNETLoader"].update(unet_name=[[MODEL]], weight_dtype=[["default"]])
        self.nodes["CLIPLoader"].update(clip_name=[[ENCODER]], type=[["lumina2"]])
        self.nodes["VAELoader"].update(vae_name=[[VAE]])
        self.nodes["CheckpointLoaderSimple"].update(ckpt_name=[[SD]])
        self.nodes["KSampler"].update(
            sampler_name=["COMBO", {"options": ["res_multistep"]}], scheduler=[["simple"]]
        )
        for node in ("LoraLoader", "LoraLoaderModelOnly"):
            self.nodes[node]["lora_name"] = [[ADAPTER]]
        self.send = self.enterContext(patch.object(Call, "send", side_effect=self.api))

    def index(self, names=None, *, query_zimage=False, verify_zimage=False, cancelled=None):
        if verify_zimage:
            self.assertFalse(cancelled())
            self.verified = True
        if query_zimage or verify_zimage:
            return self.files
        return {
            key: [{"label": filename, "kind": "zimage"}]
            for key, filename in self.files.items()
            if filename in names.get(key, set())
        }

    def api(self, path, body=None, **kwargs):
        if path.startswith("/api/object_info/"):
            kind = path.rsplit("/", 1)[1]
            fields = self.nodes[kind]
            return {
                kind: {
                    "python_module": self.modules.get(kind, "nodes"),
                    "input": {"required": fields},
                }
            }
        if path.startswith("/api/view_metadata/"):
            return self.metadata if path.endswith(ADAPTER) else {}
        if path == "/api/upload/image":
            self.upload = body
            return {"name": body.filename, "type": "input", "subfolder": ""}
        if path == "/api/prompt":
            self.assertTrue(self.verified)
            self.graph = body["prompt"]
            return {"prompt_id": "sample"}
        if path == "/api/history/sample":
            prefix = self.graph["7"]["inputs"]["filename_prefix"]
            result = {"filename": prefix + "_00001_.png", "type": "output"}
            return {"sample": {"outputs": {"7": {"images": [result]}}}}
        self.assertTrue(path.startswith("/api/view?"))
        return sample_png()

    def render(self, model=MODEL, **options):
        if model == MODEL:
            options.setdefault("zImage", True)
        return generation.generate(
            {
                "provider": "comfy",
                "mode": "image",
                "model": model,
                "prompt": "Waterfall",
                "options": options,
            },
            image_index=self.index,
            resolve_image=lambda _: sample_png(),
        )

    def test_show_only_when_managed_and_visible(self):
        items = generation.comfy_components(self.index)
        self.assertEqual(items["vae"], [])
        entry = {
            "id": MODEL,
            "label": MODEL,
            "family": "zimage",
            "zImage": True,
            "files": [MODEL, ENCODER, VAE],
        }
        self.assertEqual(items["checkpoints"][1], entry)
        selection = (MODEL, [items["loras"][0]["id"]])
        self.assertEqual(generation.comfy_components(self.index, selection)["checkpoints"], [entry])
        self.nodes["CLIPLoader"]["clip_name"] = [["other.safetensors"]]
        self.assertEqual(
            [row["id"] for row in generation.comfy_components(self.index)["checkpoints"]], [SD]
        )
        with self.assertRaises(GenerationError):
            generation.comfy_components(self.index, selection)
        self.files.pop("text_encoders")
        self.send.reset_mock()
        self.assertEqual(len(generation.comfy_components(self.index)["checkpoints"]), 1)
        for call in self.send.call_args_list:
            self.assertNotIn(call.args[0].split("/")[-1], {"UNETLoader", "CLIPLoader"})

    def test_text_graph_and_defaults(self):
        self.render(seed=125)
        graph = self.graph
        self.assertEqual(graph["1"]["inputs"], {"unet_name": MODEL, "weight_dtype": "default"})
        self.assertEqual(graph["2"]["inputs"], {"clip": ["11", 0], "text": "Waterfall"})
        self.assertEqual(graph["3"]["class_type"], "ConditioningZeroOut")
        self.assertEqual(graph["3"]["inputs"], {"conditioning": ["2", 0]})
        self.assertEqual(graph["4"]["class_type"], "EmptySD3LatentImage")
        self.assertEqual(graph["6"]["inputs"]["vae"], ["12", 0])
        self.assertEqual(graph["11"]["inputs"], {"clip_name": ENCODER, "type": "lumina2"})
        self.assertEqual(graph["12"]["inputs"], {"vae_name": VAE})
        self.assertEqual(graph["15"]["inputs"], {"model": ["1", 0], "shift": 3.0})
        self.assertEqual(
            graph["5"]["inputs"],
            {
                "model": ["15", 0],
                "seed": 125,
                "steps": 9,
                "cfg": 1,
                "sampler_name": "res_multistep",
                "scheduler": "simple",
                "positive": ["2", 0],
                "negative": ["3", 0],
                "latent_image": ["4", 0],
                "denoise": 1,
            },
        )

    def test_starting_image_and_model_only_adapter(self):
        (adapter,) = generation.comfy_components(self.index)["loras"]
        self.assertEqual(adapter["family"], "zimage")
        selected = [{"id": adapter["id"], "weight": 0.7}]
        self.render(**INITIAL, vaeTiling=True, loras=selected, width=832, height=1024, steps=12)
        graph = self.graph
        self.assertEqual(graph["8"]["class_type"], "LoraLoaderModelOnly")
        self.assertEqual(
            graph["8"]["inputs"],
            {
                "model": ["1", 0],
                "lora_name": ADAPTER,
                "strength_model": 0.7,
            },
        )
        self.assertEqual(graph["15"]["inputs"]["model"], ["8", 0])
        self.assertEqual(graph["4"]["inputs"], {"pixels": ["14", 0], "vae": ["12", 0]})
        self.assertEqual(graph["13"]["inputs"]["image"], self.upload.filename)
        self.assertEqual(graph["14"]["inputs"]["width"], 832)
        self.assertEqual(graph["5"]["inputs"]["steps"], 12)
        self.assertEqual(graph["5"]["inputs"]["denoise"], 0.4)
        self.assertEqual(graph["6"]["class_type"], "VAEDecodeTiled")
        self.assertEqual(graph["6"]["inputs"]["vae"], ["12", 0])

    def test_reject_incompatible_and_confirm_unknown_adapters(self):
        uid = generation.comfy_components(self.index)["loras"][0]["id"]
        adapters = [{"id": uid, "weight": 1}]
        for family in ("sdxl", "Flux.1-dev", "Wan2.1"):
            self.metadata = {"modelspec.architecture": family}
            with self.assertRaisesRegex(GenerationError, "Incompatible"):
                self.render(**INITIAL, loras=adapters, confirmUnknown=True)
        self.metadata = {}
        with self.assertRaisesRegex(GenerationError, "Unknown"):
            self.render(**INITIAL, loras=adapters)
        self.assertIsNone(self.upload)
        self.render(loras=adapters, confirmUnknown=True)
        self.assertEqual(self.graph["8"]["class_type"], "LoraLoaderModelOnly")
        self.assertEqual(image_family.from_metadata({"architecture": "z_image"}), "zimage")

    def test_invalid_combinations_fail_before_loading_or_contact(self):
        custom = comfy.templates()["image"]["workflow"]
        custom["5"]["inputs"]["sampler_name"] = "heun"
        for invalid in (
            {"zImage": 1},
            {"cfg": 2},
            {"negative": "haze"},
            {"clipSkip": 1},
            {"vae": "b" * 64},
            {"scheduler": "karras"},
            {"sampler": "euler"},
            {"width": 520},
            {"fluxVariant": "dev"},
            {"fluxGuidance": 1},
            {"workflow": custom},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(GenerationError):
                self.render(**invalid)
        with self.assertRaises(GenerationError):
            image_options.parse({"zImage": True})
        self.assertFalse(self.verified)
        self.send.assert_not_called()

    def test_missing_or_changed_files_and_wrong_node_prevent_upload(self):
        with self.assertRaises(GenerationError):
            self.render(model=SD, zImage=True)
        with patch.dict(self.files, {}, clear=True), self.assertRaises(GenerationError):
            self.render(**INITIAL)
        self.send.assert_not_called()
        with (
            patch.dict(self.modules, {"ModelSamplingAuraFlow": "other"}),
            self.assertRaises(GenerationError),
        ):
            self.render(**INITIAL)
        for kind, field in (
            ("UNETLoader", "unet_name"),
            ("CLIPLoader", "clip_name"),
            ("VAELoader", "vae_name"),
            ("CLIPLoader", "type"),
            ("KSampler", "sampler_name"),
        ):
            with patch.dict(self.nodes[kind], {field: [[]]}), self.assertRaises(GenerationError):
                self.render(**INITIAL)
        self.assertIsNone(self.upload)
        self.assertIsNone(self.graph)

    def test_separate_decoder_never_used_as_an_sd_override(self):
        decoder = generation.comfy_components()["vae"][0]["id"]
        with self.assertRaisesRegex(GenerationError, "compatible image decoder"):
            self.render(model=SD, vae=decoder)

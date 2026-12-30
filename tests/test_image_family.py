"""Realistic checkpoint and adapter tensor signatures with no model payload."""

import json
import tempfile
import unittest
from pathlib import Path

from aether.genio import GenerationError
from aether.image_family import (
    MAX_HEADER,
    assess,
    assess_decoder,
    checkpoint_family,
    from_metadata,
    inspect_file,
)
from aether.models import _artifacts


class FamilyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "flux-1-dev.safetensors"

    def inspect(self, header):
        data = json.dumps(header).encode()
        self.path.write_bytes(len(data).to_bytes(8, "little") + data + bytes(16))
        return inspect_file(self.path)

    def test_unet_context_widths(self):
        for key in (
            "model.diffusion_model.input_blocks.1.1.transformer_blocks.0.attn2.to_v.weight",
            "lora_unet_down_blocks_0_attentions_0_transformer_blocks_0_attn2_to_k.lora_down.weight",
            "diffusion_model.input_blocks.1.1.transformer_blocks.0.attn2.to_k.lora_down.weight",
            "unet.mid_block.attentions.0.transformer_blocks.0.attn2.to_v.lora_A.default.weight",
            "unet.mid_block.attentions.0.transformer_blocks.0.attn2.to_k.lora.down.weight",
        ):
            for width, expected in [
                (768, "sd15"),
                (1024, "sd2"),
                (1280, "sdxl-refiner"),
                (2048, "sdxl"),
            ]:
                with self.subTest(key=key, width=width):
                    self.assertEqual(self.inspect({key: {"shape": [32, width]}}), expected)
        self.assertEqual(
            self.inspect({"attn2.to_k.lora_up.weight": {"shape": [768, 2048]}}), "unknown"
        )

    def test_flux_streams(self):
        samples = [
            ("double_blocks.18.processor.qkv_lora1.down.weight", 3072, "flux1"),
            ("transformer.single_transformer_blocks.37.attn.to_k.lora_A.weight", 3072, "flux1"),
            ("lora_unet_double_blocks_11_img_attn_qkv.lora_down.weight", 3072, "flux1"),
            ("transformer.single_transformer_blocks.1.attn.to_k.lora_A.weight", 3072, "flux"),
            ("lora_unet_single_blocks_0_linear1.lora_down.weight", 3072, "flux"),
            ("lora_unet_single_blocks_0_linear1.lora_down.weight", 4096, "flux2"),
            ("double_blocks.0.img_attn.qkv.weight", 6144, "flux2"),
            ("transformer.transformer_blocks.0.attn.to_v.lora_A.weight", 3072, "unknown"),
        ]
        for name, width, expected in samples:
            with self.subTest(name=name, width=width):
                self.assertEqual(self.inspect({name: {"shape": [32, width]}}), expected)
        shared = {"double_blocks.0.img_attn.qkv.weight": {"shape": [9216, 3072]}}
        self.assertEqual(self.inspect({**shared, "img_in.weight": {"shape": [3072, 64]}}), "flux1")
        self.assertEqual(self.inspect({**shared, "img_in.weight": {"shape": [3072, 128]}}), "flux2")
        self.assertEqual(
            self.inspect(
                {**shared, "single_stream_modulation.lin.weight": {"shape": [9216, 3072]}}
            ),
            "flux2",
        )

    def test_checkpoint_picker_recognizes_standalone_components(self):
        transformer = {
            "img_in.weight": {"shape": [3072, 64]},
            "double_blocks.0.img_attn.qkv.weight": {"shape": [9216, 3072]},
        }
        decoder = {
            "decoder.conv_in.weight": {"shape": [512, 16, 3, 3]},
            "decoder.conv_out.weight": {"shape": [3, 128, 3, 3]},
        }
        text = {
            "text_encoders.clip_l.transformer.text_model.embeddings.token_embedding.weight": {
                "shape": [49408, 768]
            }
        }
        for partial in (
            transformer,
            decoder,
            transformer | decoder,
            transformer | text,
            {"unet.attn2.to_k.lora_down.weight": {"shape": [8, 768]}},
        ):
            self.inspect(partial)
            self.assertEqual(checkpoint_family(self.path), "split")
        self.inspect(transformer | decoder | text)
        self.assertEqual(checkpoint_family(self.path), "flux1")
        self.inspect({"unfamiliar": {"shape": [3, 44]}})
        self.assertEqual(checkpoint_family(self.path), "unknown")

    def test_metadata_and_conflicts(self):
        for value, expected in (
            ("stable-diffusion-v1/lora", "sd15"),
            ("sd_v1-5", "sd15"),
            ("stable-diffusion-v2-512/lora", "sd2"),
            ("sdxl_base_v1-0", "sdxl"),
            ("stable-diffusion-xl-v1-refiner", "sdxl-refiner"),
            ("sd3", "sd3"),
            ("stabilityai/stable-diffusion-3.5-large", "sd35"),
            ("black-forest-labs/FLUX.1-dev", "flux1"),
            ("flux-2-klein", "flux2"),
            ("wan2.1-t2v", "wan"),
            ("arbitrary-sdxl", "unknown"),
            ([], "unknown"),
        ):
            self.assertEqual(from_metadata({"modelspec.architecture": value}), expected)
        self.assertEqual(from_metadata({"ss_v2": "True"}), "sd2")
        self.assertEqual(
            from_metadata({"ss_base_model_version": "sdxl", "base_model": "sd15"}), "conflict"
        )
        self.assertEqual(from_metadata({"ss_sd_model_name": "sdxl.safetensors"}), "unknown")
        self.assertEqual(
            self.inspect(
                {
                    "__metadata__": {"modelspec.architecture": "flux-1-dev/lora"},
                    "attn2.to_k.lora_down.weight": {"shape": [64, 768]},
                }
            ),
            "conflict",
        )

    def test_malformed_headers_and_links_do_not_confer_a_match(self):
        self.assertEqual(self.inspect({}), "unknown")
        self.assertEqual(self.inspect({"attn2.to_k.weight": {"shape": [True, 768]}}), "unknown")
        for raw in (
            b"{}",
            b"{",
            b'{"__metadata__": {}, "__metadata__": {"ss_v2": true}}',
            b"{}trailing",
        ):
            self.path.write_bytes(len(raw).to_bytes(8, "little") + raw)
            self.assertEqual(inspect_file(self.path), "unknown")
        self.path.write_bytes((MAX_HEADER + 1).to_bytes(8, "little"))
        self.assertEqual(inspect_file(self.path), "unknown")
        self.assertEqual(inspect_file(self.root), "unknown")
        self.assertEqual(inspect_file(self.root / "missing"), "unknown")
        self.inspect({"__metadata__": {"ss_v2": True}})
        link = self.root / "linked"
        try:
            link.symlink_to(self.path)
        except OSError:
            self.skipTest("Symlinks unavailable")
        self.assertEqual(inspect_file(link), "unknown")

    def test_known_mismatches_always_block(self):
        assess("unknown", [])
        assess("sdxl", ["sdxl", "sdxl"])
        for base, adapters in (
            ("sd15", ["sdxl"]),
            ("sdxl", ["flux1"]),
            ("flux2", ["flux1"]),
            ("sdxl", ["flux"]),
            ("unknown", ["sdxl", "flux2"]),
            ("sdxl", ["sdxl-refiner"]),
            ("conflict", ["unknown"]),
            ("sd15", ["conflict"]),
        ):
            with self.subTest(base=base, adapters=adapters), self.assertRaises(GenerationError):
                assess(base, adapters, confirmed=True)
        for base, adapter in (
            ("unknown", "sdxl"),
            ("flux", "flux2"),
            ("sdxl", "other"),
            ("flux", "flux"),
        ):
            with self.assertRaisesRegex(GenerationError, "Unknown"):
                assess(base, [adapter])
            with self.assertRaises(GenerationError):
                assess(base, [adapter], confirmed=1)
            assess(base, [adapter], confirmed=True)


class HubAdapterTests(unittest.TestCase):
    def test_known_decoder_mismatches_block_and_unknown_decoders_stay_usable(self):
        for base, decoder in (
            ("sd15", "sd15"),
            ("sd2", "sd15"),
            ("sdxl", "sdxl"),
            ("sdxl-refiner", "sdxl"),
            ("sd15", "unknown"),
            ("unknown", "sdxl"),
        ):
            with self.subTest(base=base, decoder=decoder):
                assess_decoder(base, decoder)
        for base, decoder in (
            ("sd15", "sdxl"),
            ("sd2", "sdxl"),
            ("sdxl", "sd15"),
            ("sdxl", "flux1"),
            ("sd15", "conflict"),
        ):
            with (
                self.subTest(base=base, decoder=decoder),
                self.assertRaisesRegex(GenerationError, "Incompatible VAE|Conflicting"),
            ):
                assess_decoder(base, decoder)

    def test_single_explicit_adapter_not_mixed_repository(self):
        def item(filename):
            return {"rfilename": filename, "size": 128, "lfs": {"size": 128, "sha256": "a" * 64}}

        data = {
            "id": "publisher/art",
            "sha": "b" * 40,
            "tags": ["lora"],
            "pipeline_tag": "text-to-image",
            "siblings": [item("art.safetensors")],
        }

        def artifacts():
            return list(_artifacts(data["id"], data))

        adapter = artifacts()[0]
        self.assertEqual(adapter.category, "loras")
        self.assertEqual(adapter.describe({"disk": 2**32})["kind"], "image")
        data["siblings"].append(item("other.safetensors"))
        self.assertEqual([i.category for i in artifacts()], ["checkpoints"] * 2)
        data["siblings"] = [item("vae.safetensors")]
        self.assertEqual(artifacts()[0].category, "vae")
        data["tags"] = "lora"
        data["siblings"] = [item("art.safetensors")]
        self.assertEqual(artifacts()[0].category, "checkpoints")
        self.assertNotEqual(adapter.id, artifacts()[0].id)

"""Conservative architecture hints for local image models and LoRAs.

Read only the bounded SafeTensors header. Never unpickle weights, follow links,
decide from a filename, or regard a family match as a runtime guarantee.
"""

from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path

from .genio import GenerationError
from .model_files import UNAVAILABLE_ATTRIBUTES

MAX_HEADER = 8 << 20
_LABELS = {
    "sd15": "SD 1.x",
    "sd2": "SD 2.x",
    "sdxl": "SDXL",
    "sdxl-refiner": "SDXL Refiner",
    "sd3": "SD 3",
    "sd35": "SD 3.5",
    "flux1": "FLUX.1",
    "flux2": "FLUX.2",
    "zimage": "Z-Image",
    "wan": "Wan",
}
_CONTEXT = {768: "sd15", 1024: "sd2", 2048: "sdxl", 1280: "sdxl-refiner"}
# UNet cross-attention input projections, including Kohya and PEFT adapters.
_CROSS = re.compile(
    r"(?:^|[._])attn2[._]to_[kv](?:\.lora_(?:down|a)(?:\.default)?|[._]lora\.down)?\.weight$"
)
# Both FLUX.1 and FLUX.2 Klein 4B have 3072-wide blocks. Partial adapters
# require additional evidence to assign a version, but can still exclude SD.
_FLUX_BLOCK = re.compile(
    r"(?:^|[._])(?:(double)_blocks[._](\d+)[._](?:img_|txt_|processor[._])"
    r"|(single)_(?:transformer_)?blocks[._](\d+)[._](?:linear1|linear2|attn[._]|proj_))"
)
_FLUX_MOD = re.compile(r"(?:^|[._])(?:double|single)_stream_modulation[._]")
_FLUX_PROJECT = re.compile(
    r"(?:(?:img|txt)_attn[._](?:qkv|proj)|[._]attn[._]to_[qkv]|[._]linear1)"
    r"(?:\.lora_(?:down|a)(?:\.default)?)?\.weight$|"
    r"(?:qkv|proj)_lora[12]\.down\.weight$"
)
_FLUX2_IN = {4096, 6144}
_ARCHITECTURE_FIELDS = (
    "modelspec.architecture",
    "ss_base_model_version",
    "base_model_version",
    "base_model",
    "model_architecture",
    "architecture",
    "ss_base_model_name",
)


def _identifier(value) -> str | None:
    if not isinstance(value, str) or not 1 <= len(value) <= 256:
        return None
    name = value.strip().lower()
    if re.fullmatch(
        r"(?:(?:tongyi-mai|comfy-org)/)?z[-_ ]?image(?:[-_ ]turbo)?(?:[-_/ ]lora)?", name
    ):
        return "zimage"
    for prefix in ("black-forest-labs/", "stabilityai/", "runwayml/", "stable-diffusion-v1-5/"):
        name = name.removeprefix(prefix)
    name = re.sub(r"[-_ .]+", "-", name.partition("/")[0])
    if re.match(r"flux-?2(?:-|$)", name):
        return "flux2"
    if re.match(r"flux-?1(?:-|$)", name):
        return "flux1"
    if name in ("flux", "flux-dev", "flux-schnell"):
        return "flux"
    if re.match(r"wan-?2(?:-|$)", name):
        return "wan"
    if re.match(r"(?:sd-?xl|stable-diffusion-xl)(?:-|$)", name):
        return "sdxl-refiner" if "refiner" in name else "sdxl"
    version = re.match(r"(?:sd|stable-diffusion)-?v?([123])(?:-?([015]))?(?:-|$)", name)
    if version:
        major, minor = version.groups()
        if major == "3":
            return "sd35" if minor == "5" else "sd3"
        return "sd2" if major == "2" else "sd15"
    return None


def _decide(families: set[str]) -> str:
    if not families:
        return "unknown"
    if "flux" in families and families.intersection({"flux1", "flux2"}):
        families = families - {"flux"}
    if len(families) > 1:
        return "conflict"
    return next(iter(families))


def from_metadata(meta: dict) -> str:
    """Normalize explicit architecture fields from a header or ComfyUI metadata."""
    if not isinstance(meta, dict):
        return "unknown"
    names = {_identifier(meta.get(key)) for key in _ARCHITECTURE_FIELDS}
    if meta.get("ss_v2") in (True, "True", "true"):
        names.add("sd2")
    return _decide(names - {None})


def _infer(header: dict) -> str:
    families = {from_metadata(header.get("__metadata__"))} - {"unknown"}
    deep_flux_stack = False
    flux_widths = set()
    for key, info in header.items():
        if key == "__metadata__" or not isinstance(info, dict) or len(key) > 1024:
            continue
        shape = info.get("shape")
        if (
            not isinstance(shape, list)
            or not 1 <= len(shape) <= 5
            or any(type(d) is not int or d <= 0 for d in shape)
        ):
            continue
        name = key.lower()
        if len(shape) == 2 and _CROSS.search(name) and shape[1] in _CONTEXT:
            families.add(_CONTEXT[shape[1]])
        if _FLUX_MOD.search(name):
            families.add("flux2")
        block = _FLUX_BLOCK.search(name)
        if block:
            if len(shape) == 2 and _FLUX_PROJECT.search(name):
                flux_widths.add(shape[1])
            # Klein 4B has five double and twenty single blocks. At width
            # 3072, deeper dual streams distinguish the original architecture.
            if block[1] and len(block[2]) <= 3 and int(block[2]) >= 5:
                deep_flux_stack = True
            if block[3] and len(block[4]) <= 3 and int(block[4]) >= 20:
                deep_flux_stack = True
        if name.endswith(("img_in.weight", "x_embedder.weight")) and len(shape) == 2:
            if shape == [3072, 64]:
                families.add("flux1")
            elif shape[0] in _FLUX2_IN | {3072} and shape[1] == 128:
                families.add("flux2")
    if 3072 in flux_widths:
        families.add("flux1" if deep_flux_stack else "flux")
    if _FLUX2_IN.intersection(flux_widths):
        families.add("flux2")
    return _decide(families)


def standalone_sd(header: dict) -> bool:
    """Require the standard latent, VAE and CLIP layout on local checkpoint import.

    Tensor dimensions and byte ranges have already been validated. These checks
    identify supported architectures without executing model-supplied code.
    """
    family = _infer(header)
    encoders = {"sd15": {768}, "sd2": {1024}, "sdxl": {768, 1280}}
    if family not in encoders:
        return False
    expected = {
        "model.diffusion_model.input_blocks.0.0.weight": [320, 4, 3, 3],
        "model.diffusion_model.out.2.weight": [4, 320, 3, 3],
        "first_stage_model.encoder.conv_in.weight": [128, 3, 3, 3],
        "first_stage_model.decoder.conv_in.weight": [512, 4, 3, 3],
        "first_stage_model.decoder.conv_out.weight": [3, 128, 3, 3],
    }
    floats = {
        name: tensor["shape"]
        for name, tensor in header.items()
        if name != "__metadata__" and tensor["dtype"] in ("F16", "BF16", "F32")
    }
    if any(floats.get(name) != shape for name, shape in expected.items()):
        return False
    prefix = "conditioner.embedders." if family == "sdxl" else "cond_stage_model."
    text_widths = {
        shape[1]
        for name, shape in floats.items()
        if name.startswith(prefix) and name.endswith(".token_embedding.weight") and len(shape) == 2
    }
    return text_widths == encoders[family] and any(
        name.startswith("model.diffusion_model.")
        and name.endswith((".attn2.to_k.weight", ".attn2.to_v.weight"))
        and len(shape) == 2
        and _CONTEXT.get(shape[1]) == family
        for name, shape in floats.items()
    )


def _distinct(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Ambiguous header.")
        result[key] = value
    return result


def _read_header(path: Path) -> dict:
    """Inspect a real local file without mapping weights into memory."""
    try:
        before = path.lstat()
        if (
            not stat.S_ISREG(before.st_mode)
            or getattr(before, "st_file_attributes", 0) & UNAVAILABLE_ATTRIBUTES
            or before.st_size <= 8
        ):
            return {}
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(path, flags | getattr(os, "O_NONBLOCK", 0)), "rb") as file:
            current = os.fstat(file.fileno())
            if not stat.S_ISREG(current.st_mode) or not os.path.samestat(before, current):
                return {}
            length = int.from_bytes(file.read(8), "little")
            if length < 2 or length > min(MAX_HEADER, current.st_size - 8):
                return {}
            data = file.read(length)
            if not data.startswith(b"{") or len(data) != length:
                return {}
        header = json.loads(data.decode("utf-8"), object_pairs_hook=_distinct)
        return header if isinstance(header, dict) else {}
    except (OSError, ValueError, RecursionError, OverflowError):
        return {}


def inspect_file(path: Path) -> str:
    return _infer(_read_header(path))


def checkpoint_family(path: Path) -> str:
    """Reject identifiable partial weight sets in a full checkpoint picker.

    Avoid inferring completeness from size or filename. Only known layouts are
    marked split. The engine still has to validate and load the actual model.
    """
    header = _read_header(path)
    family = _infer(header)
    names = {key.lower() for key in header if key != "__metadata__"}
    decoder = any(key.endswith("decoder.conv_in.weight") for key in names)
    text = any(
        key.startswith(("cond_stage_model.", "conditioner.embedders.", "text_encoders."))
        or key.endswith("text_model.embeddings.token_embedding.weight")
        for key in names
    )
    diffusion = any(
        key.endswith(("input_blocks.0.0.weight", "img_in.weight", "x_embedder.proj.weight"))
        or key.startswith(("double_blocks.", "single_blocks.", "joint_blocks.", "down_blocks."))
        or key.startswith("model.diffusion_model.")
        for key in names
    )
    if decoder and text and diffusion:
        return family
    if any(
        key.endswith((".lora_down.weight", ".lora_a.weight", ".lora.down.weight")) for key in names
    ):
        return "split"
    if decoder and any(key.endswith("decoder.conv_out.weight") for key in names) and not diffusion:
        return "split"
    if diffusion and family in _LABELS.keys() | {"flux"}:
        return "split"
    if text and not diffusion and not decoder and len(names) > 16:
        return "split"
    return family


def _decoder_group(family):
    # SD 1.x and 2.x share a latent space. SDXL scales the same tensor layout
    # differently, so a swapped decoder loads without an error and ruins the image.
    return {"sd2": "sd15", "sdxl-refiner": "sdxl"}.get(family, family)


def assess_decoder(checkpoint_family: str, decoder_family: str) -> None:
    """Stop a known mismatch. Most VAE files do not state a family and stay usable."""
    if "conflict" in (checkpoint_family, decoder_family):
        raise GenerationError("Conflicting model family information. Choose another file.")
    pair = [checkpoint_family, decoder_family]
    if any(family not in _LABELS for family in pair):
        return
    if _decoder_group(checkpoint_family) != _decoder_group(decoder_family):
        raise GenerationError(
            f"Incompatible VAE. {_LABELS[decoder_family]} decoder with "
            f"{_LABELS[checkpoint_family]} checkpoint. Choose a matching VAE or use the "
            "checkpoint decoder."
        )


def assess(checkpoint_family: str, lora_families: list[str], confirmed: bool = False) -> None:
    """Fail known mismatches even after confirmation. Unknown pairs need consent."""
    if not lora_families:
        return
    known = set()
    unknown = False
    for family in [checkpoint_family, *lora_families]:
        if family == "conflict":
            raise GenerationError("Conflicting model family information. Choose another file.")
        if family == "flux":
            known.add("FLUX")
            unknown = True
        elif isinstance(family, str) and family in _LABELS:
            known.add(_LABELS[family])
        else:
            unknown = True
    if known.intersection({"FLUX.1", "FLUX.2"}):
        known.discard("FLUX")
    if len(known) > 1:
        raise GenerationError(
            "Incompatible LoRA and checkpoint families (" + ", ".join(sorted(known)) + ")."
            " Choose adapters for the same model family."
        )
    if unknown and confirmed is not True:
        raise GenerationError(
            "Unknown LoRA compatibility. Check the model card and confirm this combination."
        )

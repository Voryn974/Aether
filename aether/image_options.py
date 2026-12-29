"""Shared, typed Studio controls. Never accept a path, tag or command-line fragment."""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import image_edits
from .genio import GenerationError
from .png import clean_png

IMAGE_FIELDS = {
    "loras",
    "vae",
    "sampler",
    "scheduler",
    "clipSkip",
    "vaeTiling",
    "tile",
    "confirmUnknown",
    "initImage",
    "strength",
    "fluxVariant",
    "fluxGuidance",
    "zImage",
    "edit",
}
SD_CHECKPOINTS = ("sd15", "sd2", "sdxl", "unknown")
FLUX_STEPS = {"schnell": 4, "dev": 20}
ZIMAGE_STEPS = 9
ZIMAGE_SAMPLER = "res_multistep"
SAMPLERS = ("euler", "euler_ancestral", "heun", "dpmpp_2m", "dpmpp_2m_sde", "lms", "lcm")
SCHEDULERS = ("normal", "karras", "exponential", "sgm_uniform", "simple", "beta")
_ID = re.compile("[a-f0-9]{64}")


@dataclass(frozen=True)
class ImageOptions:
    loras: tuple[tuple[str, float], ...] = ()
    vae: str = ""
    sampler: str = ""
    scheduler: str = ""
    clip_skip: int = 0
    vae_tiling: bool = False
    tile: str = ""
    confirm_unknown: bool = False
    init_image: str = ""
    strength: float = 0.65
    flux_variant: str = ""
    flux_guidance: float = 3.5
    z_image: bool = False
    edit: image_edits.Edit | None = None

    def initial_png(self, resolve_image) -> bytes:
        """Accept only a bounded session PNG, never a path or image bytes from the page."""
        if not self.init_image or resolve_image is None:
            raise GenerationError("Choose a starting image for this session.")
        raw = resolve_image(self.init_image)
        if not isinstance(raw, bytes):
            raise GenerationError("Choose a valid starting image.")
        try:
            return clean_png(raw, byte_limit=8 << 20, side_limit=1536, pixel_limit=1536**2)
        except ValueError:
            raise GenerationError(
                "Choose a valid starting image up to 1,536 pixels per side."
            ) from None


def parse(options: dict, *, comfy=False) -> ImageOptions:
    """Validate before opening any component files or contacting a local server."""
    if "edit" in options and not comfy:
        raise GenerationError("Image edits require the local ComfyUI image starter.")
    z_image = options.get("zImage", False)
    if "zImage" in options and (not comfy or z_image is not True):
        raise GenerationError("Select the Z-Image Turbo starter in ComfyUI.")
    sampler = options.get("sampler", "")
    allowed = (ZIMAGE_SAMPLER,) if z_image else SAMPLERS
    if not isinstance(sampler, str) or (sampler and sampler not in allowed):
        raise GenerationError("Choose a supported sampler.")
    scheduler = options.get("scheduler", "")
    if not isinstance(scheduler, str) or (scheduler and scheduler not in SCHEDULERS):
        raise GenerationError("Choose a supported scheduler.")
    clip = options.get("clipSkip", 0)
    if type(clip) is not int or not 0 <= clip <= 4:
        raise GenerationError("Use automatic CLIP skip or select a layer from 1 to 4.")
    tiling = options.get("vaeTiling", False)
    tile = options.get("tile", "")
    if type(tiling) is not bool or tile not in ("", "x", "y", "xy") or (comfy and tile):
        raise GenerationError("Choose a supported tiling setting for this engine.")
    vae = options.get("vae", "")
    if not isinstance(vae, str) or (vae and not _ID.fullmatch(vae)):
        raise GenerationError("Choose an available VAE or use the checkpoint decoder.")
    entries = options.get("loras", [])
    if not isinstance(entries, list) or len(entries) > 3:
        raise GenerationError("Choose at most three LoRAs.")
    selected = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"id", "weight"}:
            raise GenerationError("Choose a LoRA and its weight.")
        uid, weight = entry["id"], entry["weight"]
        if not isinstance(uid, str) or not _ID.fullmatch(uid) or uid in selected or uid == vae:
            raise GenerationError("Choose distinct LoRAs from the list.")
        if type(weight) not in (float, int) or not 0.000001 <= abs(weight) <= 2:
            raise GenerationError("Choose nonzero LoRA weights from −2 to 2.")
        selected[uid] = weight
    confirmed = options.get("confirmUnknown", False)
    if type(confirmed) is not bool or (confirmed and not selected):
        raise GenerationError("Confirm unknown compatibility only for selected LoRAs.")
    initial = options.get("initImage", "")
    if not isinstance(initial, str) or ("initImage" in options and not _ID.fullmatch(initial)):
        raise GenerationError("Select a starting image from this session.")
    strength = options.get("strength", 0.65)
    if "strength" in options and (
        not initial or type(strength) not in (int, float) or not 0.01 <= strength <= 1
    ):
        raise GenerationError("Select a starting image and choose strength between 0.01 and 1.")
    variant = options.get("fluxVariant", "")
    guidance = options.get("fluxGuidance", 3.5)
    if z_image and (
        "fluxVariant" in options
        or "fluxGuidance" in options
        or vae
        or clip
        or scheduler not in ("", "simple")
        or options.get("negative", "") != ""
        or options.get("cfg", 1) != 1
    ):
        raise GenerationError(
            "Z-Image Turbo requires the Simple scheduler, CFG 1 and its own decoder. "
            "Remove negative text, CLIP skip and other model presets."
        )
    if "fluxGuidance" in options and (
        variant != "dev" or type(guidance) not in (int, float) or not 0 <= guidance <= 10
    ):
        raise GenerationError("FLUX guidance is available for Dev only, from 0 to 10.")
    if "fluxVariant" in options:
        if not comfy or not isinstance(variant, str) or variant not in FLUX_STEPS:
            raise GenerationError("Select a verified FLUX.1 checkpoint in ComfyUI.")
        if (
            vae
            or clip
            or sampler not in ("", "euler")
            or scheduler not in ("", "simple")
            or options.get("negative", "") != ""
            or options.get("cfg", 1) != 1
        ):
            raise GenerationError(
                "Use the FLUX.1 preset with Euler, Simple, CFG 1 and the built-in VAE."
            )
    return ImageOptions(
        loras=tuple(selected.items()),
        vae=vae,
        sampler=sampler,
        scheduler=scheduler,
        clip_skip=clip,
        vae_tiling=tiling,
        tile=tile,
        confirm_unknown=confirmed,
        init_image=initial,
        strength=strength,
        flux_variant=variant,
        flux_guidance=guidance,
        z_image=z_image,
        edit=image_edits.parse(options, selected) if "edit" in options else None,
    )

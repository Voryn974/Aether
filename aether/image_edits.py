"""Allowlisted image edits for the local ComfyUI starter only."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .genio import GenerationError

_ID = re.compile("[a-f0-9]{64}")
_FIELDS = {
    "mask",
    "expand",
    "guides",
    "confirmGuides",
    "timings",
    "scale",
    "upscaler",
    "clean",
    "sharp",
    "finishOnly",
}


@dataclass(frozen=True)
class Guide:
    model: str
    image: str
    kind: str
    strength: float
    start: float
    end: float


@dataclass(frozen=True)
class Edit:
    mask: str
    expand: tuple[int, ...]
    guides: tuple[Guide, ...]
    timings: tuple[tuple[str, int, int], ...]
    scale: float
    upscaler: str
    clean: float
    sharp: float
    finish_only: bool


def _uid(value):
    return isinstance(value, str) and _ID.fullmatch(value)


def _int(value, low, high):
    return type(value) is int and low <= value <= high


def _number(value, low, high):
    return type(value) in (int, float) and low <= value <= high


def _guide(raw) -> Guide:
    if not isinstance(raw, dict) or set(raw) != {
        "model",
        "image",
        "kind",
        "strength",
        "start",
        "end",
    }:
        raise GenerationError("Choose a ControlNet file, reference image and guidance range.")
    guide = Guide(**raw)
    if (
        not _uid(guide.model)
        or not _uid(guide.image)
        or guide.kind not in ("pose", "canny", "map")
        or not _number(guide.strength, 0.01, 2)
        or not _number(guide.start, 0, 1)
        or not _number(guide.end, 0, 1)
        or guide.start >= guide.end
    ):
        raise GenerationError("Choose a valid guide, strength and increasing ControlNet range.")
    return guide


def _windows(raw, selected, options):
    if not isinstance(raw, list) or len(raw) > 3:
        raise GenerationError("Use at most three LoRA time ranges.")
    if raw and (
        "fluxVariant" in options
        or "zImage" in options
        or options.get("sampler", "") not in ("", "euler")
    ):
        raise GenerationError("Timed LoRAs require the Stable Diffusion starter with Euler.")
    steps = options.get("steps", 24)
    seen = set()
    for window in raw:
        if (
            not isinstance(window, dict)
            or set(window) != {"id", "first", "last"}
            or not _uid(window["id"])
            or window["id"] not in selected
            or window["id"] in seen
            or not _int(steps, 1, 100)
            or not _int(window["first"], 1, steps)
            or not _int(window["last"], window["first"], steps)
        ):
            raise GenerationError("Check each selected LoRA's first and last steps.")
        seen.add(window["id"])
        # The form uses inclusive, one-based steps. Sampler ranges are half open.
        yield window["id"], window["first"] - 1, window["last"]


def parse(options: dict, selected: dict) -> Edit:
    raw = options["edit"]
    if not isinstance(raw, dict) or not raw or raw.keys() - _FIELDS:
        raise GenerationError("Choose supported Studio edit controls.")
    for key in ("mask", "upscaler"):
        if key in raw and not _uid(raw[key]):
            raise GenerationError("Choose a session mask or a listed upscaler.")
    mask = raw.get("mask", "")
    upscaler = raw.get("upscaler", "")
    finish = raw.get("finishOnly", False)
    if type(finish) is not bool or (
        finish
        and (
            options.keys() - {"initImage", "width", "height", "edit"}
            or raw.keys() - {"scale", "clean", "sharp", "upscaler", "finishOnly"}
        )
    ):
        raise GenerationError(
            "Finish only accepts a starting image, size and enhancement settings."
        )
    if (mask or "expand" in raw or finish) and not options.get("initImage"):
        raise GenerationError("Choose a starting image first.")
    width, height = options.get("width", 512), options.get("height", 512)
    step = 16 if "fluxVariant" in options or "zImage" in options else 8
    if not all(_int(x, 256, 1536) and x % step == 0 for x in (width, height)):
        raise GenerationError("Check the render dimensions before editing.")
    expand = ()
    if "expand" in raw:
        sides = raw["expand"]
        if (
            mask
            or not isinstance(sides, dict)
            or set(sides) != {"left", "top", "right", "bottom", "feather"}
            or not all(
                _int(sides[key], 0, 1024) and sides[key] % step == 0
                for key in ("left", "top", "right", "bottom")
            )
            or not _int(sides["feather"], 0, 128)
        ):
            raise GenerationError("Choose either a mask or valid edge extensions and feathering.")
        expand = tuple(sides[name] for name in ("left", "top", "right", "bottom", "feather"))
        left, top, right, bottom, _ = expand
        width += left + right
        height += top + bottom
        if not any(expand[:4]) or max(width, height) > 1536:
            raise GenerationError(
                "Extend at least one edge. Keep the expanded image within 1,536 pixels per side."
            )
    refs = raw.get("guides", [])
    if not isinstance(refs, list) or len(refs) > 3:
        raise GenerationError("Choose up to three ControlNet guide images.")
    guides = tuple(_guide(item) for item in refs)
    if guides and ("fluxVariant" in options or "zImage" in options):
        raise GenerationError("ControlNet guides require a Stable Diffusion starter.")
    if raw.get("confirmGuides", False) is not bool(guides):
        raise GenerationError(
            "Check and confirm the ControlNet files and references before rendering."
        )
    tokens = [t for t in (options.get("initImage"), mask, *(g.image for g in guides)) if t]
    if len(tokens) != len(set(tokens)):
        raise GenerationError("Choose a separate raster for each image input.")
    timings = tuple(_windows(raw.get("timings", []), selected, options))
    scale, clean, sharp = raw.get("scale", 1), raw.get("clean", 0), raw.get("sharp", 0)
    if (
        type(scale) not in (int, float)
        or scale not in (1, 1.5, 2)
        or not _number(clean, 0, 1)
        or not _number(sharp, 0, 2)
    ):
        raise GenerationError("Choose a supported scale, smoothing amount and sharpening amount.")
    if upscaler and width * height > 1024**2:
        raise GenerationError(
            "Limit the pre-upscale image to one megapixel when using a learned upscaler."
        )
    if not (
        mask or expand or guides or timings or scale != 1 or upscaler or clean or sharp or finish
    ):
        raise GenerationError("Select an edit or use the standard image starter.")
    return Edit(mask, expand, guides, timings, scale, upscaler, clean, sharp, finish)

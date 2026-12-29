"""Explicit local generation recipes. Session only unless a protected profile is open."""

from __future__ import annotations

import json
import re
import secrets

from . import image_options
from .genio import GenerationError
from .model_files import weights_name
from .protected import ProtectedProfile
from .settings_store import PrivateSettings

# Never persist approval flags, image handles, graphs, device assignments or
# instructions. A recipe is applied to the editor and must pass a fresh review.
_REQUIRED = {"width", "height", "steps", "cfg", "seed"}
_OPTIONAL = {
    "sampler",
    "scheduler",
    "clipSkip",
    "tile",
    "vae",
    "vaeTiling",
    "loras",
    "fluxVariant",
    "fluxGuidance",
    "zImage",
    "negative",
}
_LIMIT = 16
_ID = re.compile("[0-9a-f]{32}")


def _check(condition):
    if not condition:
        raise ValueError("Invalid local image preset. Save settings from a completed image.")


def _text(value, limit):
    return (
        isinstance(value, str)
        and len(value) <= limit
        and all(c in "\n\t\r" or c.isprintable() for c in value)
    )


def _recipe(entry):
    fields = {"name", "provider", "model", "comfyDesktop", "turboVariant", "settings", "raw"}
    _check(isinstance(entry, dict) and set(entry) == fields)
    name = entry["name"]
    _check(_text(name, 64) and name.isprintable() and name.strip() == name and name)
    model = entry["model"]
    provider = entry["provider"]
    _check(provider in ("diffusion", "comfy") and isinstance(model, str))
    comfy = provider == "comfy"
    _check(weights_name(model) if comfy else re.fullmatch("[0-9a-f]{64}", model))
    _check(type(entry["comfyDesktop"]) is bool and (comfy or not entry["comfyDesktop"]))
    _check(entry["turboVariant"] in ("", "sd", "sdxl"))
    options = entry["settings"]
    _check(isinstance(options, dict) and _REQUIRED <= set(options) <= _REQUIRED | _OPTIONAL)
    prompt = entry["raw"]
    if prompt is not None:
        _check(_text(prompt, 32768 if comfy else 4096) and prompt.strip())
        _check(_text(options.get("negative", ""), 4096))
    else:
        _check("negative" not in options)
    for k in ("width", "height"):
        value = options[k]
        step = 16 if options.get("fluxVariant") or options.get("zImage") else 8
        _check(
            type(value) is int and 256 <= value <= (1536 if comfy else 1024) and value % step == 0
        )
    _check(type(options["steps"]) is int and 1 <= options["steps"] <= 100)
    _check(type(options["cfg"]) in (float, int) and 0 <= options["cfg"] <= 30)
    _check(type(options["seed"]) is int and 0 <= options["seed"] <= 4294967295)
    try:
        image_options.parse(options, comfy=comfy)
    except GenerationError as exc:
        raise ValueError(str(exc)) from None
    return name.casefold()


class StudioPresets(PrivateSettings):
    name = "studio-presets.json"
    max_bytes = 1 << 20
    defaults = {"revision": "", "items": []}

    def __init__(self, profile=None):
        if profile is not None and not isinstance(profile, ProtectedProfile):
            raise ValueError("Choose a protected profile to persist image presets.")
        super().__init__(profile)

    def clear_session(self):
        if self._protected is None:
            self.reset()

    def validate(self, payload):
        _check(isinstance(payload, dict) and set(payload) == {"revision", "items"})
        revision, items = payload["revision"], payload["items"]
        _check(isinstance(revision, str) and (_ID.fullmatch(revision) or payload == self.defaults))
        _check(isinstance(items, list) and len(items) <= _LIMIT)
        if len({_recipe(item) for item in items}) != len(items):
            raise ValueError("Choose a different preset name.")
        if len(json.dumps(payload, separators=(",", ":"), allow_nan=False)) > self.max_bytes:
            raise ValueError("Preset storage is full. Omit the prompt or remove a preset.")
        return payload

    def snapshot(self):
        return {**self.read(), "protected": self._protected is not None}

    def change(self, payload):
        # The workspace serializes changes. Reject stale dialogs even when
        # another editor has deleted and recreated a preset of the same name.
        _check(isinstance(payload, dict) and payload.get("confirm") is True)
        state = self.read()
        if state["revision"] != payload.get("revision"):
            raise ValueError("Presets changed. Open Presets again.")
        common = {"confirm", "revision"}
        if set(payload) == common | {"save"}:
            if len(state["items"]) >= _LIMIT:
                raise ValueError("Remove a preset before saving another. The limit is 16.")
            state["items"].append(payload["save"])
        elif set(payload) == common | {"remove"}:
            index = next(
                (i for i, row in enumerate(state["items"]) if row["name"] == payload["remove"]),
                None,
            )
            if index is None:
                raise ValueError("This preset no longer exists.")
            state["items"].pop(index)
        else:
            raise ValueError("Choose a preset to save or remove.")
        state["revision"] = secrets.token_hex(16)
        self.save(state)
        return self.snapshot()

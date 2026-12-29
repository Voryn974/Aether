"""Local-only appearance choices. Never persist the original filename or image metadata."""

from __future__ import annotations

import base64
import json
import re

from .png import clean_png
from .settings_store import PrivateSettings

DEFAULTS = {
    "mode": "dark",
    "accent": "#a79bff",
    "background": "alpine",
    "opacity": 65,
    "strength": 80,
    "blur": 0,
    "motion": True,
    "image": "",
}
# Empty color overrides follow the current mode. Keep the original eight-key
# document valid so basic preferences can still round-trip without conversion.
_COLORS = (
    "canvasColor",
    "panelColor",
    "sidebarColor",
    "fieldColor",
    "textColor",
    "mutedColor",
    "borderColor",
    "secondAccent",
)
_CHOICES = {
    "font": ("manrope", "system", "serif", "mono"),
    "spacing": ("regular", "compact", "airy"),
    "wallFit": ("cover", "contain", "stretch"),
    "animation": ("none", "drift", "breathe", "pan"),
}
# Numeric controls are integers, including the percentages used by the UI.
_CONTROLS = {
    "fontSize": (14, 12, 18),
    "leading": (155, 125, 200),
    "radius": (16, 0, 28),
    "panelAlpha": (95, 65, 100),
    "sidebarAlpha": (92, 65, 100),
    "wallX": (50, 0, 100),
    "wallY": (50, 0, 100),
    "wallZoom": (100, 100, 180),
    "brightness": (100, 40, 150),
    "saturation": (100, 0, 180),
    "vignette": (0, 0, 85),
    "speed": (100, 25, 200),
}
THEME_DEFAULTS = {
    **dict.fromkeys(_COLORS, ""),
    **{key: options[0] for key, options in _CHOICES.items()},
    **{key: bounds[0] for key, bounds in _CONTROLS.items()},
}
_PORTABLE = (DEFAULTS.keys() - {"image"}) | THEME_DEFAULTS.keys()
_PRESETS = 8
_MAX_THEME = 4096
_MODES = ("dark", "light", "transparent", "semi")
_BACKGROUNDS = ("plain", "alpine", "aurora", "dusk", "silk", "custom")
_MAX_PNG = 10 << 20
_MAX_BASE64 = 4 * ((_MAX_PNG + 2) // 3)
MAX_APPEARANCE_BODY = _MAX_BASE64 + 64 * 1024
_FILENAME = "appearance.json"


def _basic(payload: dict) -> dict:
    invalid = ValueError("Invalid appearance settings.")
    if type(payload) is not dict or payload.keys() != DEFAULTS.keys():
        raise invalid
    result = {key: payload[key] for key in DEFAULTS}
    if (
        result["mode"] not in _MODES
        or result["background"] not in _BACKGROUNDS
        or type(result["accent"]) is not str
        or not re.fullmatch(r"#[a-fA-F0-9]{6}", result["accent"])
        or type(result["motion"]) is not bool
        or type(result["image"]) is not str
    ):
        raise invalid
    for key, low, high in (("opacity", 10, 95), ("strength", 0, 100), ("blur", 0, 24)):
        if type(result[key]) is not int or not low <= result[key] <= high:
            raise invalid
    if result["background"] == "custom":
        try:
            if not 0 < len(result["image"]) <= _MAX_BASE64:
                raise invalid
            raw = base64.b64decode(result["image"], validate=True)
            cleaned = clean_png(raw, byte_limit=_MAX_PNG, side_limit=1920, pixel_limit=2_304_000)
            result["image"] = base64.b64encode(cleaned).decode("ascii")
        except ValueError:
            raise ValueError("Choose a valid, smaller background image.") from None
    elif result["image"]:
        raise invalid
    return result


def _theme(values: dict) -> dict:
    invalid = ValueError("Use the listed theme options and supported ranges.")
    if type(values) is not dict or values.keys() != THEME_DEFAULTS.keys():
        raise invalid
    for key in _COLORS:
        value = values[key]
        if type(value) is not str or (value and not re.fullmatch(r"#[a-fA-F0-9]{6}", value)):
            raise invalid
    for key, choices in _CHOICES.items():
        if values[key] not in choices:
            raise invalid
    for key, (_, low, high) in _CONTROLS.items():
        if type(values[key]) is not int or not low <= values[key] <= high:
            raise invalid
    return values.copy()


def _portable(values: dict) -> dict:
    """A complete theme with no text labels, raster data or nested preferences."""
    if type(values) is not dict or values.keys() != _PORTABLE:
        raise ValueError("Choose an Aether theme without local image data.")
    basic = _basic({key: "" if key == "image" else values[key] for key in DEFAULTS})
    del basic["image"]
    return {**basic, **_theme({key: values[key] for key in THEME_DEFAULTS})}


def _unique(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Duplicate theme field.")
    return values


def portable_theme(request: dict) -> dict:
    """Validate both directions with the same inert, versioned JSON schema."""
    text = request.get("document") if type(request) is dict else None
    try:
        if (
            type(text) is not str
            or set(request) != {"document"}
            or not text.isascii()
            or len(text) > _MAX_THEME
            or text.count("{") != 1
            or "[" in text
        ):
            raise ValueError
        values = json.loads(text, object_pairs_hook=_unique)
        if type(values) is not dict or values.pop("format", "") != "aether-theme-v1":
            raise ValueError
        return _portable(values)
    except (ValueError, RecursionError):
        raise ValueError("Choose an unmodified Aether theme JSON file up to 4 KiB.") from None


def _validate(payload: dict) -> dict:
    if type(payload) is not dict or payload.keys() == DEFAULTS.keys():
        return _basic(payload)
    if payload.keys() != DEFAULTS.keys() | {"theme", "presets"}:
        raise ValueError("Invalid appearance settings.")
    settings = _theme(payload["theme"])
    presets = payload["presets"]
    if type(presets) is not list or len(presets) > _PRESETS:
        raise ValueError("Keep up to eight saved themes.")
    saved = []
    names = set()
    for preset in presets:
        if type(preset) is not dict or set(preset) != {"name", "settings"}:
            raise ValueError("Invalid saved theme.")
        name = preset["name"]
        if (
            type(name) is not str
            or name != name.strip()
            or not re.fullmatch(r"[\w .'()-]{1,32}", name)
            or name.lower() in names
        ):
            raise ValueError("Choose a unique theme name with up to 32 letters or numbers.")
        names.add(name.lower())
        saved.append({"name": name, "settings": _portable(preset["settings"])})
    basic = _basic({key: payload[key] for key in DEFAULTS})
    return {**basic, "theme": settings, "presets": saved}


class AppearanceStore(PrivateSettings):
    name = _FILENAME
    defaults = DEFAULTS
    max_bytes = MAX_APPEARANCE_BODY
    validate = staticmethod(_validate)

    def decode(self, data):
        # Bound allocation even in a large document containing a raster.
        if data.count(b",") > 512 or data.count(b"{") > 2 + 2 * _PRESETS or data.count(b"[") > 1:
            raise ValueError
        return self.validate(json.loads(data.decode("ascii"), object_pairs_hook=_unique))

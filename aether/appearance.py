"""Local-only appearance choices. Never persist the original filename or image metadata."""

from __future__ import annotations

import base64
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
_MODES = ("dark", "light", "transparent", "semi")
_BACKGROUNDS = ("plain", "alpine", "aurora", "dusk", "silk", "custom")
_MAX_PNG = 10 << 20
_MAX_BASE64 = 4 * ((_MAX_PNG + 2) // 3)
MAX_APPEARANCE_BODY = _MAX_BASE64 + 4096
_FILENAME = "appearance.json"


def _validate(payload: dict) -> dict:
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


class AppearanceStore(PrivateSettings):
    name = _FILENAME
    defaults = DEFAULTS
    max_bytes = MAX_APPEARANCE_BODY
    validate = staticmethod(_validate)

    def decode(self, data):
        # A flat object of comma-free scalar fields. Bound allocation before decoding.
        if data.count(b",") != len(DEFAULTS) - 1:
            raise ValueError
        return super().decode(data)

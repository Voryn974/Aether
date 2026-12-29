"""User-written context for AI requests, independent of the chat history."""

from __future__ import annotations

import re

from .settings_store import PrivateSettings


class Instructions(PrivateSettings):
    name = "instructions.json"
    defaults = {"enabled": False, "text": "", "cloud": True, "creative": False}
    max_bytes = 64 << 10

    def validate(self, values):
        error = ValueError("Enter up to 4,000 characters of custom instructions.")
        if type(values) is not dict or values.keys() != self.defaults.keys():
            raise error
        if any(type(values[k]) is not bool for k in ("enabled", "cloud", "creative")):
            raise error
        text = values["text"]
        if (
            not isinstance(text, str)
            or len(text) > 4000
            or re.search(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]", text)
        ):
            raise error
        if values["enabled"] and not text.strip():
            raise ValueError("Add an instruction before enabling it.")
        return {**values, "text": text.strip()}

"""Named Committee selections persist only labels and model identifiers."""

from __future__ import annotations

import re

from .cloud_models import validate_chat_model
from .settings_store import PrivateSettings


class ModelGroups(PrivateSettings):
    name = "committees.json"
    defaults = {"groups": []}
    max_bytes = 256 * 1024

    def __init__(self, root, providers):
        super().__init__(root)
        self._cloud = {
            p["id"] + "/" + model
            for p in providers.values()
            if not p["local"]
            for model in p["modes"].get("chat", [])
        }

    def _valid(self, key):
        if not isinstance(key, str):
            return False
        if key in self._cloud or re.fullmatch(r"[0-9a-f]{64}", key):
            return True
        provider, _, model = key.partition("/")
        try:
            validate_chat_model(provider, model)
            return True
        except ValueError:
            return False

    def validate(self, payload):
        error = ValueError("Use up to 16 named groups of 1–64 chat models.")
        if type(payload) is not dict or set(payload) != {"groups"}:
            raise error
        groups = payload["groups"]
        if not isinstance(groups, list) or len(groups) > 16:
            raise error
        names = set()
        saved = []
        for group in groups:
            if not isinstance(group, dict) or set(group) != {"name", "members"}:
                raise error
            name, keys = group["name"], group["members"]
            if (
                not isinstance(name, str)
                or name != name.strip()
                or not 1 <= len(name) <= 48
                or not name.isprintable()
                or name.casefold() in names
            ):
                raise ValueError("Choose distinct group names of up to 48 characters.")
            if not isinstance(keys, list) or not 1 <= len(keys) <= 64:
                raise error
            if any(not self._valid(k) for k in keys) or len(set(keys)) != len(keys):
                raise error
            names.add(name.casefold())
            saved.append({"name": name, "members": keys.copy()})
        return {"groups": saved}

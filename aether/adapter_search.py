"""One consented public LoRA search. Results never authorize a download."""

from __future__ import annotations

import http.client
import json
import re
from urllib.parse import urlencode

from . import models
from .image_family import from_metadata

_LIMIT = 512 << 10
_MAX_RESULTS = 24


def _display(data) -> list[dict]:
    if not isinstance(data, list):
        raise ValueError("Hugging Face returned an unexpected search response.")
    results = []
    seen = set()
    for card in data[:_MAX_RESULTS]:
        if not isinstance(card, dict):
            continue
        name = card.get("id")
        tags = card.get("tags")
        if (
            not models._repo_ok(name)
            or name.lower() in seen
            or any(card.get(k) for k in ("private", "gated", "disabled"))
            or card.get("pipeline_tag")
            not in ("text-to-image", "image-to-image", "inpainting", None)
            or not isinstance(tags, list)
            or "lora" not in tags
        ):
            continue
        # Use publisher base tags as hints only. Never treat a repo name,
        # popularity score or tag as authority for the compatibility check.
        families = {
            from_metadata({"base_model": tag.removeprefix("base_model:adapter:")})
            for tag in tags[:128]
            if isinstance(tag, str) and tag.startswith("base_model:adapter:")
        }
        family = next(iter(families)) if len(families) == 1 else "unknown"
        results.append({"repo": name, "family": family})
        seen.add(name.lower())
    return results


def search(query, cancelled) -> list[dict]:
    if (
        not isinstance(query, str)
        or not 2 <= len(query) <= 80
        or not query.isprintable()
        or not re.fullmatch(r"[\w .+-]+", query)
    ):
        raise ValueError("Enter 2 to 80 characters using words, spaces, dots, plus or minus signs.")
    params = urlencode(
        {
            "search": query,
            "filter": "lora",
            "sort": "downloads",
            "direction": -1,
            "limit": _MAX_RESULTS,
        }
    )
    with models._open("https://huggingface.co/api/models?" + params, cancelled) as response:
        try:
            raw = response.read(_LIMIT + 1)
            models._cancel(cancelled)
            if len(raw) > _LIMIT:
                raise ValueError("Search response too large. Try a more specific term.")
            return _display(json.loads(raw))
        except (
            OSError,
            http.client.HTTPException,
            UnicodeError,
            json.JSONDecodeError,
            RecursionError,
        ):
            raise RuntimeError("Could not read the list of public LoRAs.") from None

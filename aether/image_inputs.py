"""Bounded, metadata-free in-memory rasters for Studio and its render queue."""

from __future__ import annotations

import base64
import secrets
import threading

from .genio import GenerationError
from .png import clean_png

MAX_SIDE = 1536
_BYTE_LIMIT = 8 << 20
_BASE64_LIMIT = 4 * ((_BYTE_LIMIT + 2) // 3)
MAX_SOURCE_BODY = _BASE64_LIMIT + 512
_SLOTS = ("source", "mask", "guide1", "guide2", "guide3")
_QUEUE_LIMIT = 96 << 20
_MAX_LEASES = 64


class ImageInputs:
    """The renderer gets a short-lived handle, never a path or a URL."""

    def __init__(self):
        self._lock = threading.Lock()
        self._slots: dict[str, str] = {}
        self._images: dict[str, bytes] = {}
        self._leases: dict[str, tuple[str, ...]] = {}

    def choose(self, request: dict) -> dict:
        width, height = request.get("width"), request.get("height")
        data = request.get("pixels")
        slot = request.get("slot", "source")
        if (
            request.keys() - {"confirm", "width", "height", "pixels", "slot"}
            or slot not in _SLOTS
            or request.get("confirm") is not True
            or any(type(d) is not int or not 1 <= d <= MAX_SIDE for d in (width, height))
            or not isinstance(data, str)
            or not 1 <= len(data) <= _BASE64_LIMIT
        ):
            raise ValueError("Choose a local starting image.")
        try:
            # Only a flattened canvas crosses the boundary. PNG checks also strip
            # optional chunks and reject excess decoded pixels or trailing data.
            png = clean_png(
                base64.b64decode(data, validate=True),
                byte_limit=_BYTE_LIMIT,
                side_limit=MAX_SIDE,
                pixel_limit=MAX_SIDE**2,
                dimensions=(width, height),
            )
        except ValueError:
            raise ValueError("Could not prepare the starting image. Try a smaller file.") from None
        with self._lock:
            token = secrets.token_hex(32)
            if slot in self._slots:
                del self._images[self._slots[slot]]
            self._slots[slot] = token
            self._images[token] = png
            return {"token": token, "width": width, "height": height}

    def resolve_image(self, token: str) -> bytes:
        with self._lock:
            if not isinstance(token, str) or token not in self._images:
                raise GenerationError("Choose the starting image again before generating.")
            return self._images[token]

    def discard(self, token: str) -> bool:
        """Ignore delayed removal requests for a previous selection."""
        with self._lock:
            for slot, current in self._slots.items():
                if current == token:
                    del self._slots[slot], self._images[current]
                    return True
            return False

    def lease(self, request: dict) -> dict:
        """One independent lease per approved batch, even for shared source pixels."""
        with self._lock:
            action = request.get("action")
            if action == "pin" and set(request) == {"action", "tokens"}:
                return self._pin(request["tokens"])
            key = request.get("lease")
            if (
                set(request) != {"action", "lease"}
                or not isinstance(key, str)
                or len(key) != 64
                or action not in ("check", "release")
            ):
                raise ValueError("Choose a valid Studio image batch.")
            if action == "check":
                return {"available": key in self._leases}
            pins = self._leases.pop(key, ())
            for pin in pins:
                del self._images[pin]
            return {"released": bool(pins)}

    def _pin(self, tokens) -> dict:
        if (
            not isinstance(tokens, list)
            or not 1 <= len(tokens) <= len(_SLOTS)
            or not all(isinstance(t, str) and t in self._images for t in tokens)
            or len(tokens) != len(set(tokens))
        ):
            raise ValueError("Choose the source, mask or reference images again.")
        # Share immutable bytes. Count distinct allocations once per queue,
        # including when two jobs were approved before changing an image.
        requested = {id(self._images[t]): len(self._images[t]) for t in tokens}
        for pins in self._leases.values():
            for token in pins:
                png = self._images[token]
                requested[id(png)] = len(png)
        if len(self._leases) >= _MAX_LEASES or sum(requested.values()) > _QUEUE_LIMIT:
            raise ValueError("Remove older queued images to free space before adding this batch.")
        key = secrets.token_hex(32)
        pins = tuple(secrets.token_hex(32) for _ in tokens)
        for pin, token in zip(pins, tokens, strict=True):
            self._images[pin] = self._images[token]
        self._leases[key] = pins
        return {"lease": key, "tokens": list(pins)}

    def clear(self):
        with self._lock:
            self._slots.clear()
            self._images.clear()
            self._leases.clear()

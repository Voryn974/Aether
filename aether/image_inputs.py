"""A single metadata-free, in-memory image for local image-to-image renders."""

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


class ImageInputs:
    """The renderer gets a short-lived handle, never a path or a URL."""

    def __init__(self):
        self._lock = threading.Lock()
        self._token = None
        self._png = None

    def choose(self, request: dict) -> dict:
        width, height = request.get("width"), request.get("height")
        data = request.get("pixels")
        if (
            set(request) != {"confirm", "width", "height", "pixels"}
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
            self._token, self._png = secrets.token_hex(32), png
            return {"token": self._token, "width": width, "height": height}

    def resolve_image(self, token: str) -> bytes:
        with self._lock:
            if not isinstance(token, str) or token != self._token or self._png is None:
                raise GenerationError("Choose the starting image again before generating.")
            return self._png

    def discard(self, token: str) -> bool:
        """Ignore delayed removal requests for a previous selection."""
        with self._lock:
            if not isinstance(token, str) or token != self._token:
                return False
            self._token = self._png = None
            return True

    def clear(self):
        with self._lock:
            self._token = self._png = None

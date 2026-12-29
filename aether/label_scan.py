"""Offline recognition of one bounded grayscale raster.

Qt's sandboxed image decoder handles the original file. This module never
opens a path, URL or encoded image from the user. Only a fixed, hash-checked
English language pack is provided to the native OCR library.
"""

from __future__ import annotations

import base64
import hashlib
import threading
from pathlib import Path

from .label_parser import parse_label

MAX_LABEL_BODY = 3_300_000
_MAX_PIXELS = 2_400_000
_ENGINE = threading.BoundedSemaphore(1)
_DATA = Path(__file__).parent / "tessdata"
_ENGLISH = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"


def _raster(p):
    width, height, pixels = p.get("width"), p.get("height"), p.get("pixels")
    invalid = ValueError("Choose a clear label photo or a smaller crop.")
    if (
        set(p) != {"width", "height", "pixels"}
        or type(width) is not int
        or type(height) is not int
        or not 24 <= width <= 3200
        or not 24 <= height <= 3200
        or width * height > _MAX_PIXELS
        or not isinstance(pixels, str)
        or len(pixels) != 4 * ((width * height + 2) // 3)
    ):
        raise invalid
    try:
        plain = base64.b64decode(pixels, validate=True)
    except ValueError:
        raise invalid from None
    if len(plain) != width * height:
        raise invalid
    return plain, width, height


def _recognize(plain, width, height):
    from tesserocr import OEM, PSM, PyTessBaseAPI

    data = _DATA / "eng.traineddata"
    if (
        data.is_symlink()
        or data.stat().st_size > 5_000_000
        or hashlib.sha256(data.read_bytes()).hexdigest() != _ENGLISH
    ):
        raise RuntimeError("The bundled English OCR data failed verification.")
    with PyTessBaseAPI(
        path=str(_DATA), lang="eng", oem=OEM.LSTM_ONLY, psm=PSM.SINGLE_BLOCK
    ) as engine:
        engine.SetImageBytes(plain, width, height, 1, width)
        engine.SetSourceResolution(300)
        if not engine.Recognize(timeout=20000):
            raise RuntimeError("OCR took too long. Crop to the nutrition panel and try again.")
        return engine.GetUTF8Text().strip()[:16_000], int(engine.MeanTextConf())


def scan_label(payload: dict) -> dict:
    plain, width, height = _raster(payload)
    if not _ENGINE.acquire(blocking=False):
        raise ValueError("A label scan is already running.")
    try:
        try:
            text, confidence = _recognize(plain, width, height)
        except (ImportError, OSError):
            raise ValueError(
                "OCR is unavailable. Install the Full build or enter the label text."
            ) from None
        except RuntimeError as exc:
            if str(exc).startswith(("OCR took too long.", "The bundled English OCR data")):
                raise ValueError(str(exc)) from None
            raise ValueError(
                "Could not read this photo. Try another crop or paste label text."
            ) from None
        if not text:
            raise ValueError("No text detected. Try a clearer crop or paste label text.")
        values = parse_label(text)
        if confidence < 75:
            values["warnings"].insert(
                0, "Low OCR confidence. Check every number against the package."
            )
        return {"text": text, "values": values}
    finally:
        _ENGINE.release()

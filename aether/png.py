"""Validate a bounded, static 8-bit RGB(A) PNG and remove ancillary data."""

from __future__ import annotations

import struct
import zlib

SIGNATURE = b"\x89PNG\r\n\x1a\n"


def clean_png(
    raw: bytes,
    *,
    byte_limit: int,
    side_limit: int,
    pixel_limit: int,
    dimensions: tuple[int, int] | None = None,
) -> bytes:
    """Accept only the PNG subset emitted by the local renderer and canvas.

    Validate CRCs and the entire bounded pixel stream. Strip ancillary chunks
    such as EXIF, comments, colour profiles and embedded generation prompts.
    """
    error = ValueError("Invalid or unsupported PNG.")
    if len(raw) > byte_limit or not raw.startswith(SIGNATURE):
        raise error
    view = memoryview(raw)
    result = bytearray(SIGNATURE)
    offset = len(SIGNATURE)
    row_size = 0
    compressed = bytearray()
    data_ended = False
    # Enough for encoders using small IDAT blocks. Bound work on empty chunks.
    for _ in range(8192):
        if offset + 12 > len(raw):
            raise error
        size, tag = struct.unpack_from(">I4s", raw, offset)
        end = offset + size + 12
        if (
            end > len(raw)
            or not tag.isalpha()
            or tag[2] & 0x20
            or zlib.crc32(view[offset + 4 : end - 4]) != struct.unpack_from(">I", raw, end - 4)[0]
        ):
            raise error
        if not row_size:
            if tag != b"IHDR" or size != 13:
                raise error
            w, h, depth, color, compression, filtering, interlace = struct.unpack_from(
                ">IIBBBBB", raw, offset + 8
            )
            if (
                not 1 <= w <= side_limit
                or not 1 <= h <= side_limit
                or w * h > pixel_limit
                or (dimensions is not None and (w, h) != dimensions)
                or depth != 8
                or color not in (2, 6)
                or compression
                or filtering
                or interlace
            ):
                raise error
            row_size = 1 + w * (3 if color == 2 else 4)
        elif tag == b"IDAT" and not data_ended:
            compressed.extend(view[offset + 8 : end - 4])
        elif tag == b"IEND" and not size and compressed and end == len(raw):
            expected = row_size * h
            inflater = zlib.decompressobj()
            try:
                pixels = inflater.decompress(compressed, expected + 1)
            except zlib.error:
                raise error from None
            if (
                len(pixels) != expected
                or not inflater.eof
                or inflater.unused_data
                or any(byte > 4 for byte in pixels[::row_size])
            ):
                raise error
            result.extend(view[offset:end])
            return bytes(result)
        elif tag[0] & 0x20 and tag not in (b"acTL", b"fcTL", b"fdAT"):
            if compressed:
                data_ended = True
            offset = end
            continue
        else:
            raise error
        result.extend(view[offset:end])
        offset = end
    raise error

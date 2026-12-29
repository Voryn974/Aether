"""Read one user-selected Aether Health 1 packet. Do not store or log its key."""

from __future__ import annotations

import base64
import binascii
import csv
import json
import re
from datetime import date

from nacl.bindings import crypto_aead_chacha20poly1305_ietf_decrypt
from nacl.exceptions import CryptoError

from .planner import _day, _entry

_MAX_TEXT = 64 * 1024
_MAX_PACKET = 12 + _MAX_TEXT + 16
_MAX_ENCODED = 4 * ((_MAX_PACKET + 2) // 3)
_AAD = b"Aether Health 1"
_OPEN_ERROR = "Could not open the transfer. Check the file and its separate 43-character key."
_FORMAT_ERROR = "Unsupported transfer. Use an Aether Health 1 export from the phone companion."
_HEADERS = {
    "workouts": "date,name,type,minutes,distance,distance_unit",
    "recovery": "date,sleep_minutes,resting_hr_bpm,hrv_ms,energy,stress",
}
_RECOVERY = ("sleep", "hr", "hrv", "energy", "stress")
_FIELD = r'(?:"(?:[^"]|"")*"|[^",]*)'
_SIX_FIELDS = re.compile(_FIELD + "(?:," + _FIELD + "){5}")
_CONTROLS = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]")


def _decrypt(fields: dict) -> bytes:
    if set(fields) != {"packet", "key"}:
        raise ValueError(_OPEN_ERROR)
    packet, key = fields["packet"], fields["key"]
    if (
        type(packet) is not str
        or not 40 <= len(packet) <= _MAX_ENCODED
        or type(key) is not str
        or not re.fullmatch(r"[A-Za-z0-9_-]{43}", key)
    ):
        raise ValueError(_OPEN_ERROR)
    try:
        raw = base64.b64decode(packet, validate=True)
        secret = base64.b64decode(key + "=", altchars=b"-_", validate=True)
        if (
            not 28 < len(raw) <= _MAX_PACKET
            or base64.b64encode(raw).decode("ascii") != packet
            or base64.urlsafe_b64encode(secret).decode("ascii").rstrip("=") != key
        ):
            raise ValueError
        # The iOS and Android companions write nonce || ciphertext || tag.
        return crypto_aead_chacha20poly1305_ietf_decrypt(raw[12:], _AAD, raw[:12], secret)
    except (CryptoError, binascii.Error, ValueError):
        raise ValueError(_OPEN_ERROR) from None


def _unique_fields(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError(_FORMAT_ERROR)
    return data


def _number(text, *, decimal=False):
    if not text:
        return 0
    pattern = r"[0-9]+(?:\.[0-9]+)?" if decimal else r"[0-9]+"
    if len(text) > 24 or not re.fullmatch(pattern, text):
        raise ValueError
    return float(text) if decimal else int(text)


def _record(kind, line):
    if len(line) > 2048 or _CONTROLS.search(line) or not _SIX_FIELDS.fullmatch(line):
        raise ValueError
    fields = [field.strip() for field in next(csv.reader([line], strict=True))]
    day = fields[0]
    if not date(100, 1, 1) <= _day(day) <= date.today():
        raise ValueError
    if kind == "recovery":
        values = {k: _number(v) for k, v in zip(_RECOVERY, fields[1:], strict=True)}
        if not any(values.values()):
            raise ValueError
        return _entry({"kind": "recovery", "day": day, "note": "", **values})
    _, name, activity, minutes, distance, unit = fields
    if not minutes or not name or name[0] in "=+@-" or "<" in name or ">" in name:
        raise ValueError
    amount = _number(distance, decimal=True)
    if amount and not unit:
        raise ValueError
    return _entry(
        {
            "day": day,
            "kind": "workout",
            "name": name,
            "type": activity,
            "minutes": _number(minutes),
            "distance": amount,
            "distanceUnit": unit or "km",
            "weightUnit": "kg",
            "weight": 0,
            "muscle": "",
            "sets": 0,
            "reps": 0,
            "done": True,
            "note": "",
        }
    )


def _rows(kind, text):
    lines = text.replace("\r\n", "\n").removesuffix("\n").split("\n")
    if not 2 <= len(lines) <= 65 or lines[0] != _HEADERS[kind]:
        raise ValueError(f"Use the companion's {kind} header and 1–64 records.")
    for number, line in enumerate(lines[1:], 2):
        try:
            yield _record(kind, line)
        except (ValueError, csv.Error, StopIteration):
            raise ValueError(
                f"Check {kind} row {number} and the local date on your phone."
            ) from None


def open_packet(fields: dict) -> tuple[str, list[dict]]:
    """Authenticate first. Accept only the two bounded CSVs and exact envelope fields."""
    plaintext = _decrypt(fields)
    try:
        payload = json.loads(plaintext.decode("utf-8"), object_pairs_hook=_unique_fields)
    except (ValueError, RecursionError):
        raise ValueError(_FORMAT_ERROR) from None
    if (
        type(payload) is not dict
        or payload.keys() - {"format", "source"} - _HEADERS.keys()
        or not payload.keys() & _HEADERS.keys()
        or not all(type(value) is str for value in payload.values())
        or payload.get("format") != "aether.health/1"
        or payload.get("source") not in ("ios", "android")
    ):
        raise ValueError(_FORMAT_ERROR)
    records = [item for key in _HEADERS if key in payload for item in _rows(key, payload[key])]
    dates = [_day(item["day"]) for item in records]
    if (max(dates) - min(dates)).days > 369:
        raise ValueError("Choose a transfer spanning at most 370 calendar days.")
    return payload["source"], records

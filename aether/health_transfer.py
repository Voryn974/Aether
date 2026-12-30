"""Temporary, profile-specific review of phone records and explicit local writes."""

from __future__ import annotations

import math
import secrets
import time
import unicodedata
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass

from .health_packet import open_packet
from .planner import _decode, _entry, _write_entry

_LIFETIME = 600
_MATCHES = 12
_READINGS = ("sleep", "hr", "hrv", "energy", "stress")
_INVALID = "Review the selected records before importing."
_EXPIRED = "This transfer review has expired. Choose the file again."


def _group(record):
    if record["kind"] == "recovery":
        return ("recovery", record["day"])
    name = " ".join(unicodedata.normalize("NFC", record["name"]).casefold().split())
    return ("workout", record["day"], name, record["type"])


def _fingerprint(record):
    if record["kind"] == "recovery":
        return (*_group(record), *(record[key] for key in _READINGS))
    # Match the CSV import's kilometre precision and JavaScript's positive rounding.
    km = record["distance"] * (1.609344 if record["distanceUnit"] == "mi" else 1)
    return (*_group(record), record["minutes"], math.floor(km * 100 + 0.5))


def _existing(db, incoming):
    results = defaultdict(list)
    for day in sorted({record["day"] for record in incoming}):
        for row in db.execute(
            "SELECT * FROM entries WHERE day=? AND kind IN ('workout','recovery') ORDER BY rowid",
            (day,),
        ):
            entry = _decode(row)
            results[_group(entry)].append(entry)
    return results


def _lookalikes(incoming, existing, claimed):
    """Find a completed session that was probably renamed or recategorized after an import."""
    if incoming["kind"] == "recovery" or not (incoming["minutes"] or incoming["distance"]):
        return []
    group, key = _group(incoming), _fingerprint(incoming)
    return [
        entry
        for other, entries in existing.items()
        # A renamed session keeps its type, or a recategorized one keeps its name.
        if other[0] == "workout"
        and other != group
        and other[1] == group[1]
        and (other[2] == group[2] or other[3] == group[3])
        for entry in entries
        if entry["done"]
        and _fingerprint(entry)[4:] == key[4:]
        # Another row in this file already accounts for this session.
        and _fingerprint(entry) not in claimed
    ]


def _summary(record):
    # Notes and other private fields do not enter the review or leave the database here.
    keys = ("kind", "day")
    if record["kind"] == "recovery":
        keys += _READINGS
    else:
        keys += ("name", "type", "minutes", "distance", "distanceUnit", "done")
    return {key: record[key] for key in keys}


def _merge(local, incoming, operation):
    if local["kind"] == "recovery":
        # A zero in the companion protocol means "no reading", never a deletion.
        updates = {
            key: incoming[key]
            for key in _READINGS
            if incoming[key] and (operation == "use" or not local[key])
        }
    else:
        updates = {"done": True}
        if incoming["minutes"]:
            updates["minutes"] = incoming["minutes"]
        if incoming["distance"]:
            updates.update(distance=incoming["distance"], distanceUnit=incoming["distanceUnit"])
    return {**local, **updates}


def _actions(incoming, matches, seen, key, unique, similar):
    if key in seen:
        return "repeat", []
    seen.add(key)
    if incoming["kind"] == "recovery":
        if not matches:
            return ("new" if unique else "conflict"), ["add"]
        local = matches[0]
        use = _merge(local, incoming, "use")
        if use == local:
            return "matched", []
        fill = _merge(local, incoming, "fill")
        choices = []
        if fill != local:
            choices.append("fill")
        if fill != use:
            choices.append("use")
        return "conflict", choices
    if any(item["done"] and key == _fingerprint(item) for item in matches):
        return "matched", []
    if len(matches) > _MATCHES:
        return "crowded", []
    choices = ["add"]
    for index, local in enumerate(matches):
        if _merge(local, incoming, "update") != local:
            choices.append(f"update-{index}")
    return ("conflict" if matches or similar or not unique else "new"), choices


def _report(incoming, existing):
    signatures = defaultdict(set)
    for record in incoming:
        signatures[_group(record)].add(_fingerprint(record))
    groups = {group: index for index, group in enumerate(signatures)}
    claimed = {_fingerprint(record) for record in incoming}
    seen = set()
    rows = []
    for item in incoming:
        group = _group(item)
        matches = existing.get(group, [])
        unique = len(signatures[group]) == 1
        # These can only be compared. Updates always target the same name and type.
        similar = _lookalikes(item, existing, claimed)[: max(0, _MATCHES - len(matches))]
        state, choices = _actions(item, matches, seen, _fingerprint(item), unique, similar)
        shown = [*matches, *similar] if state == "conflict" else []
        rows.append(
            {
                "incoming": _summary(item),
                "state": state,
                "choices": choices,
                "multiple": not unique,
                "group": groups[group],
                "matches": [_summary(entry) for entry in shown],
                # Bind the review to the actual local rows even if two have the same display values.
                "targets": [entry["id"] for entry in shown],
            }
        )
    return rows


@dataclass(repr=False)
class HealthReview:
    token: str
    expires: float
    incoming: list[dict]
    rows: list[dict]

    @classmethod
    def open(cls, db, fields):
        source, incoming = open_packet(fields)
        rows = _report(incoming, _existing(db, incoming))
        review = cls(secrets.token_hex(16), time.monotonic() + _LIFETIME, incoming, rows)
        public = [{k: deepcopy(v) for k, v in row.items() if k != "targets"} for row in rows]
        return review, {
            "review": review.token,
            "source": source,
            "rows": public,
            "seconds": _LIFETIME,
        }

    def expired(self):
        return time.monotonic() >= self.expires

    def apply(self, db, fields):
        """Validate the whole review again inside the same transaction as all writes."""
        if (
            set(fields) != {"review", "choices", "confirm"}
            or fields["confirm"] is not True
            or fields["review"] != self.token
            or self.expired()
        ):
            raise ValueError(_EXPIRED)
        choices = fields["choices"]
        if type(choices) is not list or len(choices) != len(self.incoming):
            raise ValueError(_INVALID)
        existing = _existing(db, self.incoming)
        if self.rows != _report(self.incoming, existing):
            raise ValueError("These local records changed. Choose the file again to compare them.")
        targets, days, workouts = set(), set(), set()
        records = []
        for item, row, choice in zip(self.incoming, self.rows, choices, strict=True):
            if choice == "skip":
                continue
            if type(choice) is not str or choice not in row["choices"]:
                raise ValueError(_INVALID)
            record = item
            key = _group(item)
            if choice != "add":
                index = int(choice.split("-")[1]) if choice.startswith("update-") else 0
                local = existing[key][index]
                if local["id"] in targets:
                    raise ValueError("Choose each local entry only once.")
                targets.add(local["id"])
                record = _merge(local, item, choice)
            if record["kind"] == "recovery":
                if record["day"] in days:
                    raise ValueError("Choose at most one recovery entry per day.")
                days.add(record["day"])
            else:
                fingerprint = _fingerprint(record)
                if fingerprint in workouts or any(
                    other["done"]
                    and other["id"] != record.get("id")
                    and _fingerprint(other) == fingerprint
                    for other in existing.get(key, ())
                ):
                    raise ValueError(
                        "These choices would duplicate a completed workout. Review them again."
                    )
                workouts.add(fingerprint)
            records.append(_entry(record))
        if not records:
            raise ValueError("Choose at least one record.")
        # Each of the two independently bounded sections can contribute 64 records.
        # Do not split the write into two independent planner-save operations.
        for record in records:
            update = "id" in record
            if not update:
                record["id"] = secrets.token_hex(16)
            _write_entry(db, record, update=update)
        latest = max(records, key=lambda record: record["day"])
        return {
            "added": len(records) - len(targets),
            "updated": len(targets),
            "day": latest["day"],
            "kind": latest["kind"],
        }

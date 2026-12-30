"""An offline, hypothetical trade journal. No account, exchange or execution API."""

from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal

from .market import SYMBOLS
from .settings_store import PrivateSettings, _location

_FIELDS = {
    "symbol",
    "side",
    "quantity",
    "entry",
    "target",
    "stop",
    "fee",
    "note",
    "source",
    "synthetic",
}


def _number(value, maximum=1e9, *, optional=False):
    if type(value) not in (float, int) or not 0 <= value <= maximum or not math.isfinite(value):
        raise ValueError("Enter a valid USD amount or quantity.")
    if value < 1e-8 and not (optional and value == 0):
        raise ValueError("Prices and quantities must be at least 0.00000001.")
    return value


def _position(values):
    if not isinstance(values, dict) or set(values) != _FIELDS:
        raise ValueError("Complete the paper entry.")
    if values["symbol"] not in SYMBOLS or values["side"] not in ("long", "short"):
        raise ValueError("Check the asset and direction.")
    if type(values["synthetic"]) is not bool:
        raise ValueError("Identify the data source first.")
    for key, limit in (("note", 1000), ("source", 80)):
        text = values[key]
        if (
            not isinstance(text, str)
            or len(text) > limit
            or re.search(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]", text)
        ):
            raise ValueError("Shorten the description and remove control characters.")
    entry = _number(values["entry"])
    if entry * _number(values["quantity"]) > 1e12:
        raise ValueError("Limit simulated position value to one trillion USD.")
    _number(values["fee"], 5, optional=True)
    side = 1 if values["side"] == "long" else -1
    for key, sign in (("target", side), ("stop", -side)):
        price = _number(values[key], optional=True)
        if price and sign * (price - entry) <= 0:
            raise ValueError("Target and stop must be on the correct sides of the entry price.")


def _profit(trade):
    if trade["exit"] is None:
        return None
    price, exit_price, quantity, fee = (
        Decimal(str(trade[k])) for k in ("entry", "exit", "quantity", "fee")
    )
    direction = 1 if trade["side"] == "long" else -1
    return float(((exit_price - price) * direction - (exit_price + price) * fee / 100) * quantity)


def _revision(rows):
    """Identify the exact entries a person reviewed before clearing them."""
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode("ascii")).hexdigest()


def _now():
    return datetime.now(UTC).isoformat()


class PaperJournal(PrivateSettings):
    name = "paper-journal.json"
    defaults = {"entries": []}
    max_bytes = 14 << 20

    def __init__(self, root=None):
        super().__init__(root)
        self._operations = threading.Lock()

    @contextmanager
    def _exclusive(self):
        """Keep another running copy of Aether out between this change's read and save.

        Standard data can be open in two copies at once. Protected profiles already
        allow only one. Qt releases the lock of a copy that crashed.
        """
        if self._root is None:
            yield
            return
        from PySide6.QtCore import QLockFile

        try:
            with _location(self._root, self.name, create=True):
                lock = QLockFile(str(self._root / "paper-journal.lock"))
                locked = lock.tryLock(3000)
        except (OSError, ValueError):
            raise ValueError("Could not update local settings.") from None
        if not locked:
            if lock.error() == QLockFile.LockError.LockFailedError:
                raise ValueError("The paper journal is busy in another Aether window. Try again.")
            # A full disk or a read-only folder also stops Clear, so say what to check.
            raise ValueError(
                "Could not update the paper journal. Nothing was changed. "
                "Check free disk space and folder access, then try again."
            )
        try:
            yield
        finally:
            lock.unlock()

    def validate(self, data):
        error = ValueError("Check the local paper journal.")
        if not isinstance(data, dict) or set(data) != {"entries"}:
            raise error
        rows = data["entries"]
        if not isinstance(rows, list) or len(rows) > 1000:
            raise ValueError("The paper journal stores up to 1,000 entries.")
        ids = set()
        for t in rows:
            if not isinstance(t, dict) or set(t) != _FIELDS | {"id", "opened", "closed", "exit"}:
                raise error
            _position({k: t[k] for k in _FIELDS})
            if (
                not isinstance(t["id"], str)
                or not re.fullmatch(r"[0-9a-f]{32}", t["id"])
                or t["id"] in ids
            ):
                raise error
            ids.add(t["id"])
            for key in ("opened", "closed"):
                if key == "closed" and t["closed"] == "" and t["exit"] is None:
                    continue
                if (
                    not isinstance(t[key], str)
                    or len(t[key]) > 40
                    or not datetime.fromisoformat(t[key]).tzinfo
                ):
                    raise error
            if t["closed"]:
                _number(t["exit"])
        return data

    def handle(self, action, p):
        with self._operations:
            if action == "paper":
                return self._reply(self.read()["entries"])
            with self._exclusive():
                return self._change_entries(action, p)

    @staticmethod
    def _reply(rows, **extra):
        entries = [{**trade, "pnl": _profit(trade)} for trade in rows]
        return {"entries": entries, "revision": _revision(rows), **extra}

    def _change_entries(self, action, p):
        data = self.read()
        rows = data["entries"]
        if action == "paper-open":
            _position(p)
            rows.insert(0, dict(p, id=secrets.token_hex(16), opened=_now(), closed="", exit=None))
        elif action == "paper-clear":
            if p.get("confirm") is not True:
                raise ValueError("Confirm clearing this journal.")
            if not isinstance(p.get("revision"), str):
                raise ValueError("Review the current paper journal before clearing it.")
            if p["revision"] != _revision(rows):
                # Another window saved a change after this review. Keep everything.
                return self._reply(rows, changed=True)
            return self._reply(self.reset()["entries"])
        elif action in ("paper-close", "paper-delete"):
            item = next((t for t in rows if t["id"] == p.get("id")), None)
            if not item:
                raise ValueError("This paper entry is unavailable.")
            if action == "paper-delete":
                if p.get("confirm") is not True:
                    raise ValueError("Confirm removing the paper entry.")
                rows.remove(item)
            else:
                if item["closed"]:
                    raise ValueError("This simulated trade is already closed.")
                item.update(exit=_number(p.get("exit")), closed=_now())
        else:
            raise ValueError("Unknown journal action.")
        self.save(data)
        return self._reply(rows)

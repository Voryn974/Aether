"""An optional encrypted, per-profile transcript of completed Assistant turns."""

from __future__ import annotations

import json
import re
import threading
import time
from contextlib import contextmanager

from .validation import field

MAX_TURN_BODY = 4 << 20
_MAX_SAVED_BYTES = 16 << 20
_FILENAME = "chat-history.json"
_LIMIT = "Saved chat history is full. Delete an old chat or shorten retention in Profiles."


def _id(value):
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{32}", value):
        raise ValueError("Unknown chat identifier.")
    return value


def _project(value):
    if not isinstance(value, str) or not re.fullmatch("(?:[a-f0-9]{32})?", value):
        raise ValueError("Unknown project.")
    return value


def _text(item, key, limit):
    if not isinstance(item, dict):
        raise ValueError("Invalid chat record.")
    field(item, key, limit)
    return item[key]


class ChatHistory:
    def __init__(self, store, providers):
        self.store = store
        self._providers = providers
        self.enabled = False
        self.days = 30
        self._lock = threading.Lock()
        # Stored chats this version cannot show, refreshed by each read under the lock.
        self._unreadable = []

    def configure(self, options, *, persist=False):
        with self._lock:
            days = options["days"]
            if persist:
                # A longer retention period must never bring back expired turns.
                limits = [v for v in (self.days, days) if v]
                rows = self._read(days=min(limits, default=0), prune=False)
                rows += self._unreadable
                self.store.write_many(
                    {
                        "options.json": options,
                        _FILENAME: {"chats": rows} if rows else None,
                    }
                )
            elif self.store:
                self._read(days=days)
            self.days = days
            self.enabled = self.store is not None and options["history"] is True

    def prune(self):
        with self._lock:
            if self.store:
                self._read()

    def _answer(self, answer):
        text = _text(answer, "text", 262144)
        source = answer.get("source")
        if not isinstance(source, dict):
            raise ValueError("Missing chat source.")
        provider = field(source, "provider", 32)
        info = self._providers.get(provider)
        if not info or "chat" not in info["modes"]:
            raise ValueError("Unexpected chat provider.")
        return {
            "text": text,
            # Only a reply cut off by a length limit carries this flag.
            **({"truncated": True} if answer.get("truncated") is True else {}),
            # A cloud review approved the saved question word for word. The flag
            # never says what an edited request contained.
            **({"unedited": True} if answer.get("unedited") is True and not info["local"] else {}),
            "source": {
                "provider": provider,
                "identity": field(source, "identity", 1024),
                "model": field(source, "model", 1024),
                # Runtime properties come from the installed app, never the snapshot.
                "name": info["name"],
                "local": info["local"],
            },
        }

    def _turn(self, item):
        question = _text(item, "question", 32768)
        answers = item.get("answers")
        if not isinstance(answers, list) or not 1 <= len(answers) <= 6:
            raise ValueError("Only completed chat answers can be saved.")
        return {
            "id": _id(item.get("id")),
            "question": question,
            "answers": [self._answer(a) for a in answers],
        }

    def _read(self, *, days=None, prune=True):
        self._unreadable = []
        doc = self.store.read(_FILENAME)
        if doc is None:
            return []
        rows = doc.get("chats")
        if not isinstance(rows, list) or len(rows) > 256:
            raise ValueError("Invalid saved chats.")
        days = self.days if days is None else days
        cutoff = int(time.time()) - days * 86400 if days else 0
        result = []
        expired = False
        for row in rows:
            kept = self._retained(row, cutoff)
            expired = expired or kept is not row
            if kept is None:
                continue
            try:
                result.append(self._chat(kept))
            except ValueError:
                # Another version may have saved this chat. Keep its data for that version.
                self._unreadable.append(kept)
        if expired and prune:
            self._save(result)
        return result

    @staticmethod
    def _retained(row, cutoff):
        """Drop expired turns. A chat without readable dates is left exactly as stored."""
        turns = row.get("turns") if isinstance(row, dict) else None
        if not isinstance(turns, list) or not all(
            isinstance(turn, dict) and type(turn.get("time")) is int for turn in turns
        ):
            return row
        current = [turn for turn in turns if turn["time"] >= cutoff]
        if len(current) == len(turns):
            return row
        return {**row, "turns": current} if current else None

    def _chat(self, row):
        turns = row.get("turns") if isinstance(row, dict) else None
        if not isinstance(turns, list) or not 1 <= len(turns) <= 512:
            raise ValueError("Invalid transcript.")
        if any(not isinstance(t, dict) or type(t.get("time")) is not int for t in turns):
            raise ValueError("Invalid transcript date.")
        return {
            "id": _id(row.get("id")),
            "project": _project(row.get("project", "")),
            "turns": [{**self._turn(turn), "time": turn["time"]} for turn in turns],
        }

    @contextmanager
    def project_rows(self):
        """Freeze retention and concurrent saves while reviewing or committing a project."""
        with self._lock:
            yield self._read(prune=False) if self.enabled else []

    def _document(self, rows):
        if any(len(row["turns"]) > 512 for row in rows):
            raise ValueError(_LIMIT)
        # Every write carries the unreadable chats along, and they count toward the limits.
        rows = [*rows, *self._unreadable]
        if len(rows) > 256:
            raise ValueError(_LIMIT)
        if (
            len(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode())
            > _MAX_SAVED_BYTES
        ):
            raise ValueError(_LIMIT)
        return {"chats": rows} if rows else None

    def _save(self, rows):
        self.store.write(_FILENAME, self._document(rows))

    def save_project(self, name, project, rows):
        """Called inside project_rows. A failed capacity check must leave both documents alone."""
        if not self.enabled:
            raise ValueError("Enable saved chats to import conversations.")
        self.store.write_many({name: project, _FILENAME: self._document(rows)})

    def handle(self, action, payload):
        with self._lock:
            if action == "chat-history":
                records = self._read() if self.store else []
                return {
                    "chats": records if self.enabled and not payload.get("summary") else [],
                    "count": len(records) + len(self._unreadable),
                    "unreadable": len(self._unreadable),
                    "enabled": self.enabled,
                }
            if not self.store or payload.get("confirm") is not True:
                raise ValueError("Unlock a profile and approve the change.")
            if action == "chat-erase":
                self._unreadable = []
                self._save([])
                return {}
            rows = self._read()
            if action == "chat-associate":
                associations = payload.get("projects")
                if not isinstance(associations, dict) or len(associations) > 256:
                    raise ValueError("Invalid project assignments.")
                projects = {_id(k): _project(v) for k, v in associations.items()}
                changed = False
                for row in rows:
                    if row["id"] in projects and row["project"] != projects[row["id"]]:
                        row["project"] = projects[row["id"]]
                        changed = True
                if changed:
                    self._save(rows)
                return {}
            identity = _id(payload.get("id"))
            if action == "chat-forget":
                updated = [row for row in rows if row["id"] != identity]
                if len(updated) != len(rows):
                    self._save(updated)
                return {}
            if action != "chat-record" or not self.enabled:
                raise ValueError("Turn on saved chats in Profiles first.")
            turn = {**self._turn(payload.get("turn")), "time": int(time.time())}
            project = _project(payload.get("project", ""))
            chat = next((row for row in rows if row["id"] == identity), None)
            if chat:
                if any(t["id"] == turn["id"] for t in chat["turns"]):
                    return {}
                rows.remove(chat)
            else:
                chat = {"id": identity, "project": project, "turns": []}
            chat["project"] = project
            chat["turns"].append(turn)
            self._save([chat, *rows])
            return {}

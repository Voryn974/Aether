"""One local, short-lived project review per workspace. Paths come only from Qt."""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path

from . import project_records as records
from . import protected
from .projects import _exact, _find, _title

_MAGIC = b"AETHER-PROJECT-1 "
_FILE_LIMIT = 17 << 20
_REVIEW_SECONDS = 600
_STALE = "The transfer or saved records changed. Start a fresh project review."
_BAD_FILE = "Could not open this project. Check the file and transfer password."


def _unique(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError("Duplicate field.")
    return obj


def _path(chosen):
    if (
        not isinstance(chosen, Path)
        or not chosen.is_absolute()
        or chosen.suffix.lower() != ".aetherproject"
        or str(chosen).startswith(("//", "\\\\"))
        or ":" in chosen.name
    ):
        raise ValueError("Choose a local .aetherproject file in the desktop dialog.")


def _read_project(chosen, password, providers):
    try:
        data = protected._load_file(chosen, backup=True, limit=_FILE_LIMIT)
        *_, docs = protected._unseal(data, password, magic=_MAGIC, object_pairs_hook=_unique)
        _exact(docs, "project.json")
        document = docs["project.json"]
        records.validate(document, providers)
        return document
    except (ValueError, TypeError, OSError, RecursionError):
        raise ValueError(_BAD_FILE) from None


def _history_stamp(rows, project):
    if not project:
        return None
    scoped = [row for row in rows if row["project"] == project]
    return hashlib.sha256(json.dumps(scoped, ensure_ascii=False).encode("utf-8")).digest()


@dataclass(repr=False)
class _Review:
    phase: str
    token: str
    expires: float
    revision: str
    history: bool
    days: int
    scope: str = ""
    stamp: bytes | None = None
    document: dict | None = None
    plans: dict | None = None


class ProjectTransfers:
    def __init__(self, lock, projects, history, providers):
        self.lock = lock
        self.projects = projects
        self.history = history
        self.providers = providers
        self.pending: _Review | None = None
        self.closed = False

    def clear(self, *, close=False):
        with self.lock:
            self.pending = None
            self.closed |= close

    def prune(self):
        with self.lock:
            if self.pending and self.pending.expires <= time.monotonic():
                self.pending = None

    def _review(self, token, phase):
        self.prune()
        review = self.pending
        if review is None or review.token != token or review.phase != phase:
            raise ValueError(_STALE)
        return review

    def _current(self, review, rows):
        self._review(review.token, review.phase)
        state = self.projects.read()
        if (
            self.pending is not review
            or state["revision"] != review.revision
            or self.history.enabled != review.history
            or self.history.days != review.days
            or _history_stamp(rows, review.scope) != review.stamp
        ):
            self.clear()
            raise ValueError(_STALE)
        return state

    def _start(self, payload):
        mode = payload.get("mode")
        if mode == "export":
            _exact(payload, "mode", "revision", "project")
        elif mode == "open":
            _exact(payload, "mode", "revision")
        else:
            raise ValueError("Choose a project transfer action.")
        with self.lock, self.history.project_rows() as rows:
            state = self.projects.read()
            if self.closed or payload["revision"] != state["revision"]:
                raise ValueError(_STALE)
            review = _Review(
                mode,
                secrets.token_hex(16),
                time.monotonic() + _REVIEW_SECONDS,
                state["revision"],
                self.history.enabled,
                self.history.days,
            )
            if mode == "export":
                project = _find(state["projects"], payload["project"])
                review.scope = project["id"]
                review.stamp = _history_stamp(rows, review.scope)
                review.document = records.selected_project(project, state["memories"], rows)
            self.pending = review
            return self._preview(review)

    def _preview(self, review):
        result = {
            "token": review.token,
            "history": review.history,
            "days": review.days,
            "protected": self.projects.protected,
        }
        if review.document:
            result.update(
                title=review.document["title"],
                items=deepcopy(review.document["items"]),
            )
        return result

    def _open(self, payload, chosen):
        _exact(payload, "token", "password", "confirm")
        with self.lock:
            review = self._review(payload["token"], "open")
        # Password derivation and disk reads must not block profile locking.
        document = _read_project(chosen, payload["password"], self.providers)
        with self.lock, self.history.project_rows() as rows:
            self._review(payload["token"], "open")
            state = self._current(review, rows)
            projects = {p["title"].casefold(): p for p in state["projects"]}
            name = document["title"]
            match = projects.get(name.casefold())
            items, omitted = records.retain(document["items"], review.history, review.days)
            document["items"] = items
            plans = {"new": records.destinations(items)}
            if match:
                existing = records.selected_project(match, state["memories"], rows)
                plans["merge"] = records.destinations(items, existing["items"])
                review.scope = match["id"]
                review.stamp = _history_stamp(rows, review.scope)
            review.phase = "import"
            review.document = document
            review.plans = plans
            remaining = 16 - len(state["projects"])
            return {
                **self._preview(review),
                "omitted": omitted,
                "match": {"id": match["id"], "title": match["title"]} if match else None,
                "suggestedTitle": records.copy_title(name, projects),
                "availableProjects": remaining,
                "plans": deepcopy(plans),
            }

    def _save(self, payload, chosen):
        _exact(payload, "token", "password", "operations", "confirm")
        with self.lock:
            review = self._review(payload["token"], "export")
            items = review.document["items"]
            chosen_items = records.choose(
                items, [{"op": "include"}] * len(items), payload["operations"]
            )
            document = {**review.document, "items": chosen_items}
        records.validate(document, self.providers)
        *_, sealed = protected._new_archive(
            "Project transfer", payload["password"], {"project.json": document}, magic=_MAGIC
        )
        if len(sealed) > _FILE_LIMIT:
            raise ValueError("Select fewer project items.")
        with self.lock, self.history.project_rows() as rows:
            self._current(review, rows)
            try:
                protected._save_new(chosen, sealed)
            except FileExistsError:
                raise ValueError(
                    "Choose a new filename. Existing files are never replaced."
                ) from None
            except OSError:
                raise ValueError("Could not save the project. Try another local folder.") from None
            self.clear()
            return {"saved": len(chosen_items)}

    def _apply(self, payload):
        _exact(payload, "token", "destination", "title", "operations", "confirm")
        with self.lock, self.history.project_rows() as rows:
            review = self._review(payload["token"], "import")
            state = self._current(review, rows)
            mode = payload["destination"]
            if not isinstance(mode, str) or mode not in review.plans:
                raise ValueError("Choose a reviewed destination.")
            title = payload["title"]
            _title(title)
            target = None
            if mode == "merge":
                target = _find(state["projects"], review.scope)
                if title != target["title"]:
                    raise ValueError(_STALE)
            items = review.document["items"]
            chosen = records.choose(items, review.plans[mode], payload["operations"])
            _, omitted = records.retain(chosen, review.history, review.days)
            if any(omitted.values()):
                self.clear()
                raise ValueError("Some saved turns expired. Open the transfer again.")
            uid, added = records.incorporate(state, target, title, chosen, self.providers)
            # Validate the complete result first. Related writes share a single encrypted commit.
            self.projects.validate(state)
            if added:
                self.history.save_project(self.projects.name, state, [*added, *rows])
            else:
                self.projects.save(state)
            self.clear()
            return {
                "id": uid,
                "data": {**state, "protected": self.projects.protected},
                "chats": added,
                "added": len(chosen),
            }

    def handle(self, action, payload, chosen=None):
        if action == "project-transfer-start":
            return self._start(payload)
        if action == "project-transfer-cancel":
            _exact(payload, "token")
            with self.lock:
                if self.pending and payload["token"] == self.pending.token:
                    self.clear()
                return {}
        if payload.get("confirm") is not True:
            raise ValueError("Review and confirm the project transfer.")
        if action == "project-transfer-apply":
            return self._apply(payload)
        _path(chosen)
        if action == "project-transfer-open":
            return self._open(payload, chosen)
        if action == "project-transfer-save":
            return self._save(payload, chosen)
        raise ValueError("Unknown project transfer action.")

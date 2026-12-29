"""User-curated project snapshots and approved memories. No file access or model calls."""

from __future__ import annotations

import json
import os
import re
import secrets

from .cloud_models import effort_levels, validate_chat_model
from .generation import _local_id
from .settings_store import PrivateSettings

_IDENTIFIER = re.compile("[0-9a-f]{32}")
_UNSAFE_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
_CHANGES = {
    "save-project": ("title", "brief", "model"),
    "delete-project": (),
    "save-source": ("project", "kind", "title", "text"),
    "delete-source": ("project",),
    "approve-memory": ("project", "text"),
    "forget-memory": (),
}


def _exact(record, *keys):
    if type(record) is not dict or set(record) != set(keys):
        raise ValueError("Unexpected project fields.")


def _identifier(value):
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError("Invalid project record ID.")
    return value


def _title(value):
    if not (
        isinstance(value, str)
        and 1 <= len(value) <= 64
        and value.strip() == value
        and value.isprintable()
    ):
        raise ValueError("Use a title of 1–64 printable characters.")


def _text(text, limit, *, optional=False):
    if (
        not isinstance(text, str)
        or len(text) > limit
        or _UNSAFE_TEXT.search(text)
        or (not optional and not text.strip())
    ):
        raise ValueError(f"Use plain text up to {limit:,} characters, without control codes.")
    try:
        text.encode("utf-8")
    except UnicodeError:
        raise ValueError("Use UTF-8 text.") from None


def _model(target):
    if target is None:
        return
    _exact(target, "provider", "model", "effort")
    provider, model = target["provider"], target["model"]
    if provider == "llama":
        if not isinstance(model, str) or not re.fullmatch("[0-9a-f]{64}", model):
            raise ValueError("Choose a downloaded chat model.")
    elif provider in ("ollama", "lmstudio"):
        if not _local_id(model):
            raise ValueError("Choose a local chat model.")
    else:
        validate_chat_model(provider, model)
    if target["effort"] not in ("default", *effort_levels(provider, model)):
        raise ValueError("Choose a supported reasoning effort for this model.")


def _source(record):
    _exact(record, "id", "kind", "title", "text")
    _title(record["title"])
    _text(record["text"], 32768)
    if len(record["text"].encode("utf-8")) > 32768:
        raise ValueError("Each snapshot can hold up to 32 KiB of UTF-8 text.")
    if record["kind"] == "file":
        if not re.fullmatch(r"[^/\\:]+\.(?:txt|md|markdown)", record["title"], re.I):
            raise ValueError("Use a text or Markdown filename without a path.")
    elif record["kind"] != "note":
        raise ValueError("Choose a project note or text snapshot.")


def _find(items, uid):
    for row in items:
        if row["id"] == uid:
            return row
    raise ValueError("That project record no longer exists.")


class Projects(PrivateSettings):
    """Only a protected profile can persist these records. All changes are explicit."""

    name = "projects.json"
    defaults = {"revision": "", "projects": [], "memories": []}
    max_bytes = 2 << 20

    def __init__(self, root=None):
        if isinstance(root, (str, bytes, os.PathLike)):
            raise ValueError("Projects need a protected profile or an in-memory session.")
        super().__init__(root)
        self.protected = root is not None

    def clear_session(self):
        if not self.protected:
            self.reset()

    def validate(self, payload):
        _exact(payload, "revision", "projects", "memories")
        projects, memories = payload["projects"], payload["memories"]
        if payload["revision"] != "":
            _identifier(payload["revision"])
        elif payload != self.defaults:
            raise ValueError("Missing project revision.")
        if not isinstance(projects, list) or len(projects) > 16:
            raise ValueError("Keep at most 16 projects.")
        if not isinstance(memories, list) or len(memories) > 64:
            raise ValueError("Keep at most 64 approved memories.")
        ids, project_ids, titles = set(), set(), {"general"}

        def unique(record):
            uid = _identifier(record["id"])
            if uid in ids:
                raise ValueError("Duplicate project record ID.")
            ids.add(uid)
            return uid

        for project in projects:
            _exact(project, "id", "title", "brief", "model", "sources")
            project_ids.add(unique(project))
            _title(project["title"])
            name = project["title"].casefold()
            if name in titles:
                raise ValueError("Choose a distinct project name. General is reserved.")
            titles.add(name)
            _text(project["brief"], 2400, optional=True)
            _model(project["model"])
            sources = project["sources"]
            if not isinstance(sources, list) or len(sources) > 24:
                raise ValueError("Keep at most 24 notes or files per project.")
            for source in sources:
                _source(source)
                unique(source)
        for memory in memories:
            _exact(memory, "id", "project", "text")
            unique(memory)
            _text(memory["text"], 800)
            if memory["project"] != "" and _identifier(memory["project"]) not in project_ids:
                raise ValueError("Choose an existing project or general memory.")
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(encoded) > 256 * 1024:
            raise ValueError("Projects and memory share 256 KiB. Shorten or remove a record.")
        return payload

    def snapshot(self):
        # Keep personal text out of the general Workspace state.
        return {**self.read(), "protected": self.protected}

    def change(self, request):
        """Apply one editor action under Workspace.lock, rejecting stale dialogs."""
        op = request.get("op") if isinstance(request, dict) else None
        if not isinstance(op, str) or op not in _CHANGES:
            raise ValueError("Choose a project or memory action.")
        fields = _CHANGES[op]
        _exact(request, "op", "id", "revision", "confirm", *fields)
        if request["confirm"] is not True:
            raise ValueError("Review and confirm this change.")
        state = self.read()
        if request["revision"] != state["revision"]:
            raise ValueError("Projects changed. Reopen Projects and review the latest version.")
        if op.endswith("-project"):
            items = state["projects"]
        elif op.endswith("-source"):
            items = _find(state["projects"], request["project"])["sources"]
        else:
            items = state["memories"]

        uid = request["id"]
        if op in ("delete-project", "delete-source", "forget-memory"):
            items.remove(_find(items, uid))
            if op == "delete-project":
                state["memories"] = [m for m in state["memories"] if m["project"] != uid]
        else:
            if uid == "":
                uid = secrets.token_hex(16)
                item = {"id": uid}
                if op == "save-project":
                    item["sources"] = []
                items.append(item)
            else:
                item = _find(items, uid)
                if op == "save-source" and request["kind"] != item["kind"]:
                    raise ValueError("Keep the original note or file type.")
            for key in fields:
                if key != "project" or op != "save-source":
                    item[key] = request[key]
        state["revision"] = secrets.token_hex(16)
        result = self.save(state)
        return {"id": uid, "data": {**result, "protected": self.protected}}

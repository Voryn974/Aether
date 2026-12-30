"""A project transfer is a list of plain records, never a profile document tree."""

from __future__ import annotations

import secrets
import time

from .projects import _exact, _source, _text, _title

FORMAT = "aether.project/1"
# Released versions reject unknown fields. Carry the length limit flag as visible
# text so they can still open the file, and turn it back into a flag on import.
CUT_OFF = "\n\n[This reply was cut off at the length limit and is incomplete.]"
_MAX_ANSWER = 262144


def _id():
    return secrets.token_hex(16)


def _marked(answer):
    text = answer["text"]
    if answer.get("truncated") is True and len(text) + len(CUT_OFF) <= _MAX_ANSWER:
        return text + CUT_OFF
    return text


def _unmarked(text):
    reply = text.removesuffix(CUT_OFF)
    if reply == text or not reply.strip():
        return {"text": text}
    return {"text": reply, "truncated": True}


def _chat(row):
    """Keep the attribution shown in Assistant, excluding runtime and machine identifiers."""
    turns = []
    for turn in row["turns"]:
        answers = [
            {
                "text": _marked(answer),
                "provider": answer["source"]["provider"],
                "model": answer["source"]["model"],
            }
            for answer in turn["answers"]
        ]
        turns.append({"time": turn["time"], "question": turn["question"], "answers": answers})
    return {"kind": "chat", "turns": turns}


def selected_project(project, memories, chats):
    items = []
    if project["brief"].strip():
        items.append({"kind": "brief", "text": project["brief"]})
    for source in project["sources"]:
        items.append({key: source[key] for key in ("kind", "title", "text")})
    items.extend(
        {"kind": "memory", "text": row["text"]}
        for row in memories
        if row["project"] == project["id"]
    )
    items.extend(_chat(row) for row in chats if row["project"] == project["id"])
    return {"format": FORMAT, "title": project["title"], "items": items}


def _check_transcript(item, providers, now):
    _exact(item, "kind", "turns")
    turns = item["turns"]
    if not isinstance(turns, list) or not 1 <= len(turns) <= 512:
        raise ValueError("Invalid number of saved turns.")
    for turn in turns:
        _exact(turn, "time", "question", "answers")
        if type(turn["time"]) is not int or not 0 < turn["time"] <= now:
            raise ValueError("Check the chat dates and your computer clock.")
        _text(turn["question"], 32768)
        answers = turn["answers"]
        if not isinstance(answers, list) or not 1 <= len(answers) <= 6:
            raise ValueError("Only completed answers are supported.")
        for answer in answers:
            _exact(answer, "text", "provider", "model")
            _text(answer["text"], _MAX_ANSWER)
            _text(answer["provider"], 32)
            _text(answer["model"], 1024)
            info = providers.get(answer["provider"])
            if (
                not info
                or "chat" not in info["modes"]
                or not answer["model"].isprintable()
                or answer["model"].strip() != answer["model"]
            ):
                raise ValueError("Unsupported chat model label.")


def validate(document, providers):
    _exact(document, "format", "title", "items")
    _title(document["title"])
    items = document["items"]
    if (
        document["format"] != FORMAT
        or document["title"].casefold() == "general"
        or not isinstance(items, list)
        or not 1 <= len(items) <= 345
    ):
        raise ValueError("Choose a project with at least one item.")
    limits = {"brief": 1, "memory": 64, "source": 24, "chat": 256}
    now = int(time.time())
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Invalid project item.")
        kind = item.get("kind")
        if kind in ("note", "file"):
            _exact(item, "kind", "title", "text")
            _source({**item, "id": _id()})
            category = "source"
        elif kind in ("brief", "memory"):
            _exact(item, "kind", "text")
            _text(item["text"], 2400 if kind == "brief" else 800)
            category = kind
        elif kind == "chat":
            _check_transcript(item, providers, now)
            category = kind
        else:
            raise ValueError("Unknown project item.")
        limits[category] -= 1
        if limits[category] < 0:
            raise ValueError("Too many project records in this transfer.")


def retain(items, enabled, days):
    """Apply the destination retention setting before presenting the actual import."""
    cutoff = int(time.time()) - days * 86400 if days else 0
    kept = []
    omitted = {"chats": 0, "expiredTurns": 0}
    for item in items:
        if item["kind"] != "chat":
            kept.append(item)
        elif not enabled:
            omitted["chats"] += 1
        else:
            turns = [turn for turn in item["turns"] if turn["time"] >= cutoff]
            omitted["expiredTurns"] += len(item["turns"]) - len(turns)
            if turns:
                kept.append({"kind": "chat", "turns": turns})
    return kept, omitted


def _titles(title, filename):
    """Preserve a snapshot's extension even if its name fills the entire field."""
    yield title
    prefix, extension = title, ""
    if filename:
        prefix, extension = title.rsplit(".", 1)
        extension = "." + extension
    number = 1
    while True:
        suffix = (" (copy)" if number == 1 else f" (copy {number})") + extension
        yield prefix[: 64 - len(suffix)].rstrip() + suffix
        number += 1


def copy_title(title, used, *, filename=False):
    return next(name for name in _titles(title, filename) if name.casefold() not in used)


def _already_copied(existing, item):
    # The previous copy may have been renamed automatically to keep the original.
    # Recognize only our exact copy names, never arbitrary notes with the same text.
    kind = "file" if item["kind"] == "file" else "note"
    matches = {
        row["title"] for row in existing if row["kind"] == kind and row["text"] == item["text"]
    }
    if not matches:
        return False
    candidates = _titles(item.get("title", "Imported brief"), kind == "file")
    # At most 24 sources can coexist. A copy may survive deletion of earlier copies.
    return any(next(candidates) in matches for _ in range(24))


def _chat_name(record):
    return record["turns"][0]["question"][:65].strip().casefold()


def destinations(items, existing=None):
    """Describe allowed per-record actions before approval. Never overwrite a local value."""
    existing = existing or []
    brief = next((item["text"] for item in existing if item["kind"] == "brief"), "")
    titles = {item["title"].casefold() for item in existing if "title" in item}
    chat_titles = {_chat_name(item) for item in existing if item["kind"] == "chat"}
    plans = []
    for index, item in enumerate(items):
        kind = item["kind"]
        plan = {"op": "add", "status": "new"}
        source = kind in ("note", "file") or (kind == "brief" and bool(brief))
        duplicate = item in existing or (source and _already_copied(existing, item))
        if duplicate or item in items[:index]:
            plan = {
                "op": "skip",
                "status": "duplicate",
                "reason": "Already in this project" if duplicate else "Repeated in this file",
            }
        elif source:
            name = item.get("title", "Imported brief")
            title = copy_title(name, titles, filename=kind == "file")
            if kind == "brief" or title != name:
                plan = {"op": "copy", "status": "conflict", "title": title}
            titles.add(title.casefold())
        elif kind == "memory":
            plan["op"] = "approve"
        elif kind == "chat":
            name = _chat_name(item)
            if name in chat_titles:
                plan = {"op": "copy", "status": "conflict"}
            chat_titles.add(name)
        plans.append(plan)
    return plans


def choose(items, plans, operations):
    if not isinstance(operations, list) or len(operations) != len(items):
        raise ValueError("Review every item before continuing.")
    selected = []
    for item, plan, op in zip(items, plans, operations, strict=True):
        if op == "skip":
            continue
        if op != plan["op"]:
            raise ValueError("Choose one of the reviewed actions for each item.")
        if op == "copy" and item["kind"] != "chat":
            item = {
                "kind": "file" if item["kind"] == "file" else "note",
                "title": plan["title"],
                "text": item["text"],
            }
        selected.append(item)
    if not selected:
        raise ValueError("Select at least one item.")
    return selected


def _restore_chat(item, project_id, providers):
    # Imported attributions cannot match an active model for automatic local context.
    identities = {}
    turns = []
    for turn in item["turns"]:
        answers = []
        for answer in turn["answers"]:
            provider, model = answer["provider"], answer["model"]
            info = providers[provider]
            key = (provider, model)
            if key not in identities:
                identities[key] = "Imported · " + _id()
            source = {
                "provider": provider,
                "name": info["name"],
                "model": model,
                "local": info["local"],
                "identity": identities[key],
            }
            answers.append({**_unmarked(answer["text"]), "source": source})
        turns.append({**turn, "id": _id(), "answers": answers})
    return {"id": _id(), "project": project_id, "turns": turns}


def incorporate(state, target, title, items, providers):
    if target is None:
        target = {"id": _id(), "title": title, "brief": "", "model": None, "sources": []}
        state["projects"].append(target)
    added_chats = []
    for item in items:
        kind = item["kind"]
        if kind == "brief":
            if target["brief"].strip():
                raise ValueError("A project brief already exists.")
            target["brief"] = item["text"]
        elif kind in ("note", "file"):
            target["sources"].append({"id": _id(), **item})
        elif kind == "memory":
            state["memories"].append({"id": _id(), "project": target["id"], "text": item["text"]})
        elif kind == "chat":
            added_chats.append(_restore_chat(item, target["id"], providers))
    state["revision"] = _id()
    return target["id"], added_chats

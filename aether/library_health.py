"""Local-only model references, resource estimates and duplicate verification."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from . import chat_limits, committee, models
from .genio import COMMITTEE_LIMIT


def _references(workspace):
    """Count active-profile dependencies without exposing names or private material."""
    groups = Counter()
    projects = Counter()
    for group in workspace.groups.read()["groups"]:
        groups.update(uid for uid in group["members"] if models._SHA.fullmatch(uid))
    store = getattr(workspace, "projects", None)
    if store is not None:
        for project in store.read()["projects"]:
            target = project.get("model")
            if target and target["provider"] == "llama":
                projects[target["model"]] += 1
    return groups, projects


def overview(workspace, catalog, installed):
    """Use the same budget and worker limits as an actual Committee round."""
    from .chat_check import MAX_TOKENS, PROMPT

    available, budget = committee.budget()
    cores = models.cpu_capacity()
    groups, projects = _references(workspace)
    for row in (*catalog, *installed):
        if row.get("category") == "gguf" and type(row.get("size")) is int:
            limits = row.get("limits") or chat_limits.describe(row["size"])
            row["chatBytes"] = limits["bytes"]
    for row in installed:
        if row.get("path"):
            try:
                row.update(workspace.hub.file_state(row["id"], Path(row["path"])))
            except (OSError, ValueError):
                # The file may have moved since enumeration. Do not offer removal.
                row["stamp"] = ""
    return {
        "available": available,
        "revision": models.inventory_revision(
            (row["id"], row.get("stamp", "")) for row in installed
        ),
        "budget": budget,
        "cores": cores,
        "slots": min(cores, COMMITTEE_LIMIT),
        "threads": min(8, cores),
        "reserve": models._HEADROOM,
        "references": {
            uid: {"committees": groups[uid], "projects": projects[uid]}
            for uid in (row["id"] for row in installed)
            if groups[uid] or projects[uid]
        },
        "check": {"prompt": PROMPT, "tokens": MAX_TOKENS},
    }


def remove(workspace, uid, request):
    """The caller holds the workspace lock through the final unlink."""
    if (
        set(request) != {"id", "confirm", "stamp", "revision"}
        or request["id"] != uid
        or request["confirm"] != uid
        or not isinstance(request["stamp"], str)
        or not models._SHA.fullmatch(request["stamp"])
        or not isinstance(request["revision"], str)
        or not models._SHA.fullmatch(request["revision"])
    ):
        raise ValueError("Review the current installed file before removing it.")
    if any(
        workspace.jobs.active(channel)
        for channel in ("download", "runtime", "media", "committee", "chat")
    ):
        raise ValueError("Wait for the current model, media or download job to finish.")
    groups, projects = _references(workspace)
    if groups[uid] or projects[uid]:
        raise ValueError("Remove this model from saved committees and project defaults first.")
    return workspace.hub.remove(uid, stamp=request["stamp"], revision=request["revision"])


def submit_duplicates(hub, jobs, payload):
    """Rehash only the reviewed candidate group. Never modify either copy."""
    ids = payload.get("ids")
    digest = payload.get("confirm")
    if (
        set(payload) != {"ids", "confirm"}
        or not isinstance(ids, list)
        or not 2 <= len(ids) <= 64
        or any(not isinstance(uid, str) or not models._SHA.fullmatch(uid) for uid in ids)
        or len(set(ids)) != len(ids)
        or not isinstance(digest, str)
        or not models._SHA.fullmatch(digest)
    ):
        raise ValueError("Review a group of 2–64 matching managed files first.")
    if any(jobs.active(name) for name in ("runtime", "download", "media", "committee", "chat")):
        raise ValueError("Finish the active transfer or model job first.")

    def run(report, cancelled):
        stamps = {}
        with hub._writing():
            for index, uid in enumerate(ids):
                models._cancel(cancelled)
                item, path = hub._installed(uid)
                state = hub.file_state(uid, path)
                if item.sha256 != digest or state["shared"]:
                    raise ValueError("Files changed or share a link. Refresh the library.")
                message = f"Checking copy {index + 1} of {len(ids)}"

                def verified(percent, part=index, label=message):
                    report((part + percent / 100) / len(ids), f"{label} · {percent}%")

                hub._verify(item, path, cancelled, verified)
                models._cancel(cancelled)
                if hub.file_state(uid, path) != state:
                    raise ValueError("A file changed during verification. Refresh the library.")
                stamps[uid] = state["stamp"]
        return {"verified": stamps}

    return jobs.submit("runtime", "", run)

"""One fresh Aether process per upgrade, edit, export or recovery step."""

from __future__ import annotations

import json
import socket
import sys
from pathlib import Path

# The runner stages the selected revision in the worker's current directory.
STAGE = Path.cwd().parent
ROOT = STAGE.parent
HOME = Path.home()


def offline(event, _):
    if event in {"socket.connect", "socket.sendto", "socket.getaddrinfo", "socket.gethostbyname"}:
        raise AssertionError(f"Unexpected network operation: {event}")


def rejected(action):
    try:
        action()
    except ValueError:
        return
    raise AssertionError("Accepted an invalid backup or password")


def transfer(app, request):
    outgoing = request["operation"] == "export"
    origin = FULL if outgoing else not FULL
    path = ROOT / ("full.aetherproject" if origin else "base.aetherproject")

    def start(mode, **extra):
        revision = app.dispatch("projects", {})["revision"]
        return app.dispatch("project-transfer-start", {"revision": revision, "mode": mode, **extra})

    def file_action(action, ticket, **extra):
        data = {
            "token": ticket["token"],
            "confirm": True,
            "password": request["file_password"],
            **extra,
        }
        return app.project_transfers.handle("project-transfer-" + action, data, path)

    if outgoing:
        projects = app.dispatch("projects", {})["projects"]
        uid = next(project["id"] for project in projects if project["title"] == PROJECT)
        ticket = start("export", project=uid)
        items = ticket["items"]
        assert [item["kind"] for item in items] == ["brief", "note", "file", "memory", "chat"]
        file_action("save", ticket, operations=["include"] * len(items))
        return items

    recipient = snapshot(app, protected=False)
    plan = file_action("open", start("open"))
    app.dispatch(
        "project-transfer-apply",
        {
            "token": plan["token"],
            "destination": "new",
            "title": plan["suggestedTitle"],
            "confirm": True,
            "operations": [row["op"] for row in plan["plans"]["new"]],
        },
    )
    received = snapshot(app, protected=True)
    compare(snapshot(app, protected=False), recipient)
    (project,) = received["projects"]["projects"]
    (memory,) = received["projects"]["memories"]
    (chat,) = received["chats"]
    assert project["id"] == memory["project"] == chat["project"]
    assert project["model"] is None and "presets" not in received
    assert not received["instructions"]["text"] and not received["committee-groups"]["groups"]
    assert not received["paper"]["entries"]
    assert not FULL or not received["planner"]["entries"]
    assert start("export", project=project["id"])["items"] == request["items"]
    return {}


def check_backup(session, submit, backup, damaged, request):
    """Exercise the locked picker without making older revisions implement the new action."""
    from aether import __version__
    from aether.profile_session import PICKER_ACTIONS

    if "profile-check-backup" not in PICKER_ACTIONS:
        if __version__.startswith("1."):
            raise AssertionError("Missing Check backup action in the 1.x picker")
        return False

    before = session.status()
    generation = session.generation
    if "rotated_password" in request:
        rejected(lambda: submit("check-backup", backup, password=request["rotated_password"]))
    rejected(lambda: submit("check-backup", damaged, password=request["password"]))
    result = submit("check-backup", backup, password=request["password"])
    assert result == {"verified": True}
    assert session.status() == before and session.generation == generation
    return True


def profile(session, request):
    def submit(action, chosen=None, **fields):
        return session.submit("profile-" + action, {"confirm": True, **fields}, chosen)

    action = request["operation"]
    password = request["password"]
    expected = request.get("expected", {})
    backup = None
    if "backup" in request:
        name = request["backup"]
        assert Path(name).name == name and name.endswith(".aether")
        backup = ROOT / name
    if action in ("create", "import", "restore") and not session.locked:
        session.lock()
    assert session.locked
    if action in ("create", "import"):
        submit("create", password=password, label=Path.cwd().name, copyStandard=action == "create")
        app = session.app
        assert not app.history.enabled
        if action == "create":
            compare(snapshot(app, protected=False), expected)
        submit("options", options=OPTIONS)
        if action == "import":
            return transfer(app, request)
        populate(app)
    elif action == "restore":
        before = session.folder.choices()
        if "rotated_password" in request:
            rejected(
                lambda: submit(
                    "restore", backup, label="Wrong", password=request["rotated_password"]
                )
            )
        damaged = HOME / "truncated.aether"
        damaged.write_bytes(backup.read_bytes()[:-9])
        checked = check_backup(session, submit, backup, damaged, request)
        rejected(lambda: submit("restore", damaged, label="Incomplete", password=password))
        assert session.folder.choices() == before
        submit("restore", backup, label="Recovered", password=password)
        assert session.app.profile_id != request["uid"]
        assert len(session.folder.choices()) == len(before) + 1
    else:
        uid = request["uid"]
        previous = request.get("previous", password)
        if previous != password:
            rejected(lambda: submit("unlock", id=uid, password=previous))
        submit("unlock", id=uid, password=password)
        assert session.app.profile_id == uid

    app = session.app
    assert session.options == OPTIONS
    if action != "create":
        actual = snapshot(app, protected=True)
        compare(actual, expected)
    if action == "edit":
        change = {**actual["instructions"], "text": "Edit from " + Path.cwd().name}
        app.dispatch("instructions-save", change)
        return {"uid": app.profile_id, "expected": {**expected, "instructions": change}}
    if action == "export":
        return transfer(app, request)
    if action == "advance":
        advance(app, STAGE.name, actual)
        if password != request["next_password"]:
            submit("password", old=password, password=request["next_password"])
    if backup and action != "restore":
        submit("backup", backup)
        rejected(lambda: submit("backup", backup))
    result = {"uid": app.profile_id, "expected": snapshot(app, protected=True)}
    if action == "restore":
        result["checked"] = checked
    return result


def main(request):
    from aether.app import Workspace

    assert FULL == (Path.cwd().name == "Full")
    assert FULL == Path("aether/planner.py").exists()
    if not FULL:
        assert not Path("aether/health_packet.py").exists()
        assert not Path("aether/health_transfer.py").exists()
    root = HOME / ".aether"
    app = Workspace(root / "models", data_root=root, isolated=True, offline=True)
    if request["operation"] in ("seed", "standard"):
        try:
            if request["operation"] == "seed":
                seed(app)
            data = snapshot(app, protected=False)
            if "expected" in request:
                compare(data, request["expected"])
            return data
        finally:
            app.close()

    from aether.profile_session import ProfileSession

    session = ProfileSession(app)
    try:
        return profile(session, request)
    finally:
        session.close()


if __name__ == "__main__":
    if (
        not ROOT.name.startswith("aether-upgrade-")
        or HOME.parent != ROOT / "homes"
        or [name for _, name in socket.if_nameindex()] != ["lo"]
    ):
        raise RuntimeError("Use run.py to set up an isolated temporary workspace.")
    sys.addaudithook(offline)
    sys.path[:0] = [str(Path.cwd()), str(Path(__file__).resolve().parent)]
    from records import FULL, OPTIONS, PROJECT, advance, compare, populate, seed, snapshot

    print(json.dumps(main(json.load(sys.stdin))))

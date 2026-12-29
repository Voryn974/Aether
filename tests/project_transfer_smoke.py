"""Drive both desktop export/import paths with disposable data and native-picker substitutes."""

import argparse
import json
import secrets
import time
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog

from aether import generation
from aether.app import Workspace
from tests.appearance_smoke import assistant
from tests.desktop_case import desktop_case

TITLE = "Blue hour"
DRAFT = "Unsent work stays in this chat"
ANSWER = "A longer exposure captures movement in the surf."


def prepare(ui, password):
    store = ui.window.handler.session.folder.create("Photography", password)
    app = Workspace(ui.root / "models", profile_store=store, offline=True)
    try:
        app.history.configure({"minutes": 15, "history": True, "days": 30}, persist=True)

        def change(op, **fields):
            return app.dispatch(
                "project-change",
                {
                    "op": op,
                    "revision": app.projects.read()["revision"],
                    "id": "",
                    "confirm": True,
                    **fields,
                },
            )["id"]

        project = change("save-project", title=TITLE, brief="Study the coast at dusk.", model=None)
        change("save-source", project=project, title="Exposure", text="Use a tripod.", kind="note")
        change(
            "save-source",
            project=project,
            title="Locations.md",
            text="<img src=a> is plain text.",
            kind="file",
        )
        change("approve-memory", project=project, text="Use black and white for contact sheets.")
        change("approve-memory", project="", text="This stays in General.")
        app.dispatch(
            "chat-record",
            {
                "confirm": True,
                "id": secrets.token_hex(16),
                "project": project,
                "turn": {
                    "id": secrets.token_hex(16),
                    "question": "How can I show the waves?",
                    "answers": [
                        {
                            "text": ANSWER,
                            "source": {
                                "provider": "ollama",
                                "model": "Studio 3B",
                                "identity": "private-runtime",
                            },
                        }
                    ],
                },
            },
        )
    finally:
        app.close()


def run(ui):
    handler = ui.window.handler
    profile = secrets.token_urlsafe(18)
    password = secrets.token_urlsafe(18)
    exported = ui.root / "transfer.aetherproject"
    ready = 'document.documentElement.dataset.ready==="yes"'
    picker = 'document.getElementById("profile-picker")?.open'
    closed = '!document.getElementById("dialog").open'

    def wait_clear():
        end = time.monotonic() + 5
        while handler.app.project_transfers.pending is not None and time.monotonic() < end:
            time.sleep(0.015)
            QTest.qWait(25)
        assert handler.app.project_transfers.pending is None

    def check():
        ui.check_size()
        assert not ui.js(
            "[...document.querySelectorAll('#dialog,#dialogbody,.pt-body,.pt-item')].some(e=>e.scrollWidth>e.clientWidth+2)"
        )

    def submit(label):
        ui.by_text(label)
        ui.wait(closed, 20)
        if label == "Add selected items":
            ui.wait("document.activeElement.matches('.project-link[aria-pressed=true]')")

    def open_file():
        ui.by_text("Open transfer")
        ui.wait("document.querySelector('#pt-password')")
        ui.write("#pt-password", password)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(exported), "")):
            ui.by_text("Choose file")
            ui.wait("document.querySelector('#pt-title')", 20)

    def menu(selector, value):
        ui.js(
            "{"
            + f"const e=document.querySelector({json.dumps(selector)});e.value={json.dumps(value)};e.dispatchEvent(new Event('change'))"
            + "}"
        )

    assistant(ui)
    ui.click("#profiles")
    ui.by_text("Go to Projects")
    ui.by_text("Open transfer")
    ui.wait("document.querySelector('#pt-password')")
    assert "session only" in ui.js("document.getElementById('dialogbody').textContent")
    submit("Cancel")
    wait_clear()

    prepare(ui, profile)
    ui.click("#profiles")
    ui.by_text("Create, restore or switch")
    ui.by_text("Close & switch")
    ui.wait(picker, 20)
    ui.wait("document.getElementById('profile-choice')")
    ui.write("#profile-secret", profile)
    ui.click("#profile-submit")
    ui.wait(ready, 20)
    assistant(ui)
    ui.write("#prompt", DRAFT)
    ui.click("#profiles")
    ui.by_text("Go to Projects")
    ui.by_text(TITLE)
    ui.by_text("Export project")
    ui.wait("document.querySelectorAll('.pt-item').length===5")
    assert not ui.js("document.querySelector('.pt-body input:checked')")
    ui.click(".pt-item[data-kind=file] summary")
    ui.wait("document.querySelector('.pt-content')?.innerText.includes('<img src=a>')")
    assert not ui.js("!!document.querySelector('.pt-content img')")
    ui.click(".pt-item[data-kind=chat] summary")
    ui.wait(f"document.querySelector('.pt-body').innerText.includes({json.dumps(ANSWER)})")
    text = ui.js("document.querySelector('.pt-body').innerText")
    assert (
        "Studio 3B" in text
        and "private-runtime" not in text
        and DRAFT not in text
        and "General." not in text
    )
    ui.by_text("Select references")
    ui.click(".pt-item[data-kind=note] input")
    ui.click(".pt-item[data-kind=chat] input")
    ui.click(".pt-item[data-kind=memory] input")
    check()
    ui.capture("project-selection")
    ui.by_text("Review selection")
    ui.wait("document.getElementById('pt-repeat')")
    assert "1 item skipped" in ui.js("document.querySelector('.pt-body').innerText")
    ui.capture("project-export")
    ui.write("#pt-password", password * 12)
    ui.write("#pt-repeat", password * 12)
    ui.by_text("Save encrypted file")
    ui.wait("document.querySelector('.pt-error')?.innerText.includes('256')")
    assert not ui.js("document.getElementById('pt-repeat').value")
    ui.write("#pt-password", password)
    ui.write("#pt-repeat", password + "x")
    ui.by_text("Save encrypted file")
    ui.wait("document.querySelector('.pt-error')?.innerText.includes('match')")
    assert not ui.js("document.getElementById('pt-password').value")
    ui.write("#pt-password", password)
    ui.write("#pt-repeat", password)
    with patch.object(QFileDialog, "getSaveFileName", return_value=("", "")):
        ui.by_text("Save encrypted file")
        ui.wait("!document.getElementById('pt-password').disabled")
    assert not ui.js("document.getElementById('pt-password').value") and not exported.exists()
    ui.write("#pt-password", password)
    ui.write("#pt-repeat", password)
    with patch.object(QFileDialog, "getSaveFileName", return_value=(str(exported), "")):
        submit("Save encrypted file")
    assert TITLE.encode() not in exported.read_bytes()
    wait_clear()

    ui.click('button[title="Edit project"]')
    ui.wait("document.querySelector('#dialogbody textarea')")
    ui.write("#dialogbody textarea", "Keep this local brief.")
    submit("Save changes")
    open_file()
    assert ui.js("document.querySelector('#pt-title').value") == TITLE + " (copy)"
    assert not ui.js("document.querySelector('.pt-body input:checked')")
    menu("#pt-destination", "merge")
    ui.wait("document.querySelectorAll('.pt-item[data-status=duplicate]').length===3")
    assert ui.js("document.querySelector('#dialogactions .primary').disabled")
    ui.click(".pt-item[data-kind=brief] summary")
    ui.wait("document.querySelectorAll('.pt-item .pt-content').length===2")
    assert "Keep this local brief." in ui.js("document.querySelector('.pt-body').innerText")
    menu(".pt-item[data-kind=brief] select", "copy")
    check()
    ui.capture("project-conflicts")
    ui.window.resize(720, 580)
    QTest.qWait(180)
    check()
    ui.capture("project-conflicts-small")
    ui.by_text("Review selection")
    check()
    submit("Add selected items")
    ui.window.resize(1380, 900)
    state = handler.app.projects.read()
    assert len(state["projects"]) == 1
    assert state["projects"][0]["brief"] == "Keep this local brief."
    assert state["projects"][0]["sources"][-1]["title"] == "Imported brief"

    open_file()
    menu("#pt-destination", "merge")
    ui.wait("document.querySelectorAll('.pt-item[data-status=duplicate]').length===4")
    assert ui.js("document.querySelector('#dialogactions .primary').disabled")
    menu("#pt-destination", "new")
    ui.by_text("Select references")
    ui.click(".pt-item[data-kind=chat] input")
    ui.click(".pt-item[data-kind=memory] input")
    ui.by_text("Review selection")
    ui.by_text("Back")
    assert ui.js("document.querySelectorAll('.pt-item input:checked').length") == 4
    ui.by_text("Review selection")
    submit("Add selected items")
    ui.wait("document.querySelectorAll('#sessions .chat-project').length===2")
    assert ui.js("document.querySelector('#prompt').value") == DRAFT
    assert len(handler.app.projects.read()["projects"]) == 2
    assert len(handler.app.dispatch("chat-history", {})["chats"]) == 2
    ui.capture("project-copy")
    open_file()
    old = handler.app
    ui.js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'l',ctrlKey:true}))")
    ui.wait(picker, 20)
    assert old.closed and old.project_transfers.pending is None
    assert not ui.js("document.querySelector('.pt-body')")
    ui.click("#profile-standard")
    ui.wait(ready, 20)
    assistant(ui)
    ui.click("#sidebar [data-screen=projects]")
    open_file()
    assert not ui.js("document.querySelector('.pt-item[data-kind=chat]')")
    ui.by_text("Select references")
    ui.by_text("Review selection")
    submit("Add selected items")
    assert not handler.app.projects.protected
    assert len(handler.app.projects.read()["projects"]) == 1
    assert not handler.app.dispatch("chat-history", {})["chats"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", type=Path)
    with (
        desktop_case(capture_dir=parser.parse_args().capture, isolated=True) as ui,
        patch.object(
            generation, "generate", side_effect=AssertionError("Unexpected AI call")
        ) as generate,
    ):
        run(ui)
        generate.assert_not_called()
    print("Project export, review, selected conflicts, session-only import and lock checks passed.")

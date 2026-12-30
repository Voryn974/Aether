"""Verify the real lock, storage and backup flow. All conversation data is synthetic."""

import argparse
import json
import secrets
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog

from aether import generation
from tests.appearance_smoke import assistant, open_appearance, save, verify_window
from tests.desktop_case import desktop_case
from tests.instructions_smoke import choose


def blocked(ui):
    draft = "document.getElementById('prompt')"
    ui.wait("document.querySelector('#project-context [role=status]')")
    ui.js(draft + ".dispatchEvent(new KeyboardEvent('keydown',{key:'Enter'}))")
    ui.click("#send")
    assert ui.js(draft + ".value") == "Unsent first draft"
    assert ui.js("document.activeElement.id") == "prompt"
    assert ui.js("document.querySelectorAll('#messages .turn').length") == 1


def create_and_move(ui, app):
    """Reserve the same chat through both writes, even after the editor closes."""
    started = {"project-change": threading.Event(), "chat-associate": threading.Event()}
    release = {action: threading.Event() for action in started}
    dispatch = app.dispatch

    def delayed(action, payload):
        if action in started:
            started[action].set()
            assert release[action].wait(30)
        return dispatch(action, payload)

    with patch.object(app, "dispatch", side_effect=delayed):
        try:
            ui.by_text("Create & move")
            ui.wait_event(started["project-change"], 10)
            assert ui.js("!!document.querySelector('#project-context [role=status]')")
            release["project-change"].set()
            ui.wait_event(started["chat-associate"], 10)
            ui.wait("!document.querySelector('#dialog').open")
            blocked(ui)
        finally:
            for event in release.values():
                event.set()
        ui.wait("!document.querySelector('#project-context [role=status]')", 10)
    assert ui.js("document.activeElement.id") == "prompt"


def check_delayed_move(ui, app, uid, model):
    """A pending move must not let a turn record the old project or steal a newer editor."""
    pending = threading.Event()
    release = threading.Event()
    handle = app.history.handle
    original = app.dispatch("chat-history", {})["chats"][0]

    def saved():
        return next(
            c for c in app.dispatch("chat-history", {})["chats"] if c["id"] == original["id"]
        )

    def sidebar_move():
        ui.click("#sessions .current .session-move")
        choose(ui, "#dialogbody select", "")

    @contextmanager
    def move_to_general(*, fail=False):
        def delayed(action, payload):
            if action == "chat-associate":
                pending.set()
                assert release.wait(45)
                if fail:
                    raise ValueError("Synthetic failure")
            return handle(action, payload)

        pending.clear()
        release.clear()
        with patch.object(app.history, "handle", side_effect=delayed):
            try:
                ui.by_text("Move chat")
                ui.wait_event(pending, 10)
                yield
            finally:
                release.set()
            ui.wait("!document.querySelector('#project-context [role=status]')", 10)
        if fail:
            assert saved()["project"] == uid
            return
        assert saved()["project"] == ""
        assert not ui.js("!!document.querySelector('#sessions .current .chat-project')")
        assert ui.js("document.body.dataset.page==='projects'")
        assert (
            ui.js("document.querySelector('.project-link[aria-pressed=true]').textContent")
            == "Trail map"
        )

    def move_back():
        # A fresh, uninterrupted move should still reopen the right conversation.
        ui.by_text("Move current chat here")
        ui.by_text("Move chat")
        ui.wait("document.body.dataset.page==='chat'")
        assert saved()["project"] == uid
        assert ui.js("document.getElementById('prompt').value") == "Unsent first draft"

    # A rejected write keeps the chat's draft and one-use reference intact.
    ui.click("#project-picker")
    ui.click(".reference-choice input")
    ui.by_text("Apply once")
    references = ui.js("document.querySelector('#project-context').textContent")
    assert "1 item" in references
    sidebar_move()
    with move_to_general(fail=True):
        assert ui.js("document.querySelector('#dialogbody select').disabled")
        assert ui.js("document.querySelector('#dialogactions button:first-child').disabled")
        ui.click("#close")
        blocked(ui)
    assert ui.js("document.querySelector('#project-context').textContent") == references
    assert ui.js("document.activeElement.id") == "prompt"

    ui.click("#sidebar [data-screen=projects]")
    ui.by_text("General")
    ui.by_text("Move current chat here")
    with move_to_general():
        ui.click("#sidebar [data-screen=chat]")
        blocked(ui)
        ui.click("#sidebar [data-screen=projects]")
        ui.click(".project-link[aria-current=true]")
        ui.click('button[title="Edit project"]')
        ui.write("#dialogbody input", "Keep this edit")
    assert (
        ui.js("document.querySelector('#dialog[open] #dialogbody input').value") == "Keep this edit"
    )
    ui.click("#close")
    assert "1 item" not in ui.js("document.querySelector('#project-context').textContent")
    move_back()

    # The lock follows only this chat, including when it is reopened. Another
    # conversation can generate while its recorder waits in the history queue.
    sidebar_move()
    with move_to_general():
        ui.click("#close")
        blocked(ui)
        ui.click("#new")
        ui.write("#prompt", "Independent conversation")
        ui.click("#send")
        ui.wait("document.querySelector('#messages .prose')", 10)
        ui.wait("document.querySelector('#send').title!=='Stop replies'")
        ui.click("#sessions .session-entry:not(.current) .session-open")
        blocked(ui)
        ui.write("#prompt", "")
        ui.click("#assistant-voice")
        choose(ui, "#voice-mode", "chat")
        assert ui.js("document.querySelector('#voice-enable').disabled")
        assert "finish moving" in ui.js("document.querySelector('.voice-panel .bad').textContent")
        ui.click("#close")
        ui.write("#prompt", "Unsent first draft")
        ui.click("#sidebar [data-screen=projects]")
        ui.click(".project-link[aria-current=true]")

    assert model.call_count == 2
    assert len(saved()["turns"]) == 1
    ui.click("#sidebar [data-screen=chat]")
    ui.click("#sessions .session-entry:not(.current) .delete")
    ui.click("#dialogactions .danger")
    ui.wait("document.querySelectorAll('#sessions .session-entry').length===1")
    assert ui.js("document.getElementById('prompt').value") == "Unsent first draft"
    # Only an explicit retry may add a second turn, now under General on disk.
    written = threading.Event()

    def observe(action, payload):
        result = handle(action, payload)
        if action == "chat-record":
            written.set()
        return result

    with patch.object(app.history, "handle", side_effect=observe):
        ui.write("#prompt", "After moving")
        ui.click("#send")
        ui.wait_event(written, 10)
    result = saved()
    assert result["project"] == "" and len(result["turns"]) == 2
    assert result["turns"][-1]["question"] == "After moving"
    assert "Private map reference" not in model.call_args.args[0]["prompt"]
    ui.write("#prompt", "Unsent first draft")
    ui.click("#sidebar [data-screen=projects]")
    ui.by_text("Trail map")
    move_back()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", type=Path)
    secret = secrets.token_urlsafe(24)
    password = secrets.token_urlsafe(24)
    question = "Which path follows the stream?"
    response = "The shaded trail follows the water."
    with (
        desktop_case(capture_dir=parser.parse_args().capture) as ui,
        patch.object(generation, "generate", return_value={"text": response, "truncated": True}) as model,
        patch.object(generation, "discover", return_value=["sample-chat"]),
    ):
        handler = ui.window.handler
        picked = "document.getElementById('profile-picker')?.open"
        ready = "document.documentElement.dataset.ready==='yes'"

        def unlock(code):
            ui.write("#profile-secret", code)
            ui.click("#profile-submit")

        def lock():
            ui.js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'l',ctrlKey:true}))")
            ui.wait(picked, 15)
            assert handler.session.locked
            ui.wait("!document.body.textContent.includes(" + json.dumps(question) + ")")
            assert not ui.js("!!document.querySelector('#sessions .session-entry')")

        def saved_count(expected):
            ui.click("#profiles")
            ui.wait(
                f"document.querySelector('#profile-count')?.textContent.startsWith('{expected} saved')"
            )
            ui.click("#close")

        assistant(ui)
        ui.click("#profiles")
        ui.by_text("Create, restore or switch")
        ui.by_text("Close & switch")
        ui.wait(picked, 15)
        ui.wait("document.querySelector('#profile-label')")
        description = ui.js("document.querySelector('#profile-picker').textContent")
        if ui.js("!!document.querySelector('#rail')"):
            assert "along with planner records" in description
        else:
            assert "create the profile in Full" in description
        ui.write("#profile-label", "Field notes")
        ui.capture("profile-create")
        ui.write("#profile-repeat", "does not match")
        unlock(password)
        ui.wait("document.getElementById('profile-problem').innerText.includes('match')")
        ui.write("#profile-repeat", password)
        unlock(password)
        ui.wait(ready, 20)
        assert not handler.app.history.enabled
        assert not handler.app.cloud
        assistant(ui)
        if ui.js("!!document.querySelector('#rail')"):
            ui.click("#privacy")
            ui.wait("document.querySelector('#privacyPage .switch')")
            note = ui.js("document.querySelector('#privacyPage').innerText")
            assert "its own encrypted planner" in note
            ui.by_text("Erase planner")
            ui.wait("document.querySelector('#dialog[open] #dialogactions .danger')")
            detail = ui.js("document.querySelector('#dialogbody').innerText")
            assert "protected profile only" in detail and "Standard workspace stays unchanged" in detail
            ui.click("#dialogactions .secondary")
            ui.click("#sidebar [data-screen=chat]")
        ui.click("#profiles")
        ui.click("#profile-history")
        ui.write("#profile-minutes", "1")
        ui.capture("profile-controls")
        ui.by_text("Apply settings")
        ui.wait(
            "document.getElementById('chat-list-label').innerText.toLowerCase().includes('saving on')"
        )
        ui.click("#topmodel")
        ui.click("dialog .choice button")
        ui.wait("document.querySelector('dialog input[aria-label=Ollama]').checked")
        ui.by_text("Use model")
        ui.write("#prompt", question)
        ui.js("""{
          const f=document.getElementById("textfile");
          const list=new DataTransfer();
          list.items.add(new File(["private file contents"],"private-file.txt",{type:"text/plain"}));
          f.files=list.files;
          f.dispatchEvent(new Event("change"));
        }""")
        ui.wait("!document.querySelector('#attached').hidden")
        ui.click("#send")
        ui.wait("document.querySelector('#sessions .model-stack')", 10)
        saved_count(1)
        saved = handler.app.dispatch("chat-history", {})
        assert saved["chats"][0]["turns"][0]["question"] == question
        assert "private" not in json.dumps(saved)
        assert "private file contents" in model.call_args.args[0]["prompt"]
        ui.write("#prompt", "Unsent first draft")
        ui.click("#sessions .session-move")
        ui.click("#dialogactions button:first-child")
        ui.write("#dialogbody input", "Trail map")
        ui.write("#dialogbody textarea", "Private map reference")
        create_and_move(ui, handler.app)
        ui.wait("document.querySelector('#sessions .chat-project')?.textContent==='Trail map'")
        uid = handler.app.dispatch("projects", {})["projects"][0]["id"]
        assert handler.app.dispatch("chat-history", {})["chats"][0]["project"] == uid
        assert ui.js("document.getElementById('prompt').value") == "Unsent first draft"
        check_delayed_move(ui, handler.app, uid, model)
        backup = ui.root / "copy.aether"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(backup), "")):
            ui.click("#profiles")
            ui.wait("document.querySelector('.profile-manage')")
            disclosure = ui.js("document.querySelector('.profile-manage').innerText")
            assert (
                "saved Studio prompts" in disclosure and "planner records from Full" in disclosure
            )
            ui.by_text("Save backup")
            ui.wait("document.querySelector('#dialog-status').textContent.includes('backup saved')")
            ui.click("#close")
        for p in [backup, *handler.session.folder.root.glob("*.aether")]:
            data = p.read_bytes()
            assert all(t.encode() not in data for t in [question, response, password])
        lock()
        ui.capture("profile-locked")
        unlock(secret)
        ui.wait("!document.getElementById('profile-problem').hidden")
        assert handler.session.locked
        unlock(password)
        ui.wait(ready, 20)
        assistant(ui)
        ui.wait("document.querySelector('#sessions .chat-project')?.textContent==='Trail map'")
        ui.click("#sessions .session-open")
        ui.wait("document.querySelector('#messages .prose')")
        assert response in ui.js("document.querySelector('#messages').innerText")
        # A reply cut off by its length limit is still flagged after a lock and reopen.
        replies, notices = (
            ui.js(f"document.querySelectorAll('#messages {name}').length")
            for name in (".prose", ".notice.truncated")
        )
        assert replies == notices > 0, (replies, notices)
        assert ui.js("document.getElementById('prompt').value") == ""
        assert model.call_count == 3
        ui.click("#quick-open")
        ui.write("#quick-find", "Trail map")
        ui.wait("document.querySelector('#quick-results')?.textContent.includes('Trail map')")
        ui.write("#quick-find", "private file contents")
        ui.wait("!document.querySelector('.quick-footer').innerText.includes('Searching locally')")
        assert "private file contents" not in ui.js(
            "document.getElementById('quick-results').textContent"
        )
        ui.js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))")
        ui.wait("!document.getElementById('quick-palette').open")
        ui.click("#sessions .delete")
        ui.click("#dialogactions .danger")
        ui.wait("!document.querySelector('#sessions .session-entry')")
        saved_count(0)
        ui.click("#quick-toggle")
        ui.wait("document.body.classList.contains('quick-mini') && innerWidth<500")
        # Automatic lock must use the same native boundary as the keyboard action.
        handler.last_activity = time.monotonic() - 65
        handler.maintain()
        ui.wait(picked, 15)
        ui.wait("window.innerWidth>=720")
        ui.window.resize(720, 580)
        ui.wait("window.innerWidth<=720")
        ui.capture("profile-compact")
        ui.by_text("Restore")
        check = "document.getElementById('profile-verification').textContent"
        empty = "document.getElementById('profile-secret').value === ''"
        before = handler.session.status()
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(backup), "")):
            ui.write("#profile-secret", secret)
            ui.click("#profile-check")
            ui.wait("!document.getElementById('profile-problem').hidden", 15)
            assert ui.js(empty)
            ui.write("#profile-secret", password)
            ui.click("#profile-check")
            ui.wait(check + ".includes('archive verified')", 15)
            assert ui.js(empty)
            assert ui.js("document.getElementById('profile-label').value === ''")
            assert ui.js("document.activeElement.id === 'profile-secret'")
            assert question not in ui.js("document.getElementById('profile-picker').innerText")
            ui.capture("backup-checked")
        with patch.object(QFileDialog, "getOpenFileName", return_value=("", "")):
            ui.write("#profile-secret", password)
            ui.click("#profile-check")
            ui.wait(empty, 15)
            assert not ui.js(check + ".includes('archive verified')")
        assert handler.session.status() == before
        ui.write("#profile-label", "Recovery")
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(backup), "")):
            unlock(password)
            ui.wait(ready, 20)
        ui.window.resize(1380, 900)
        assistant(ui)
        if ui.js("document.body.classList.contains('collapsed')"):
            ui.click("#expand")
        ui.wait("document.getElementById('sidebar').offsetWidth>150")
        assert handler.app.profile_label == "Recovery"
        assert handler.app.dispatch("chat-history", {})["chats"][0]["project"] == uid
        ui.wait("document.querySelector('#sessions .chat-project')?.textContent==='Trail map'")
        saved_count(1)
        open_appearance(ui)
        ui.click("#modes [data-mode=transparent]")
        save(ui)
        verify_window(ui, "transparent", 0)
        lock()
        ui.click("#profile-standard")
        ui.wait(ready, 20)
        assert handler.app.profile_store is None
        assert not ui.js("!!document.querySelector('#sessions .session-entry')")
        assert model.call_count == 3
        QTest.qWait(60)
        ui.check_size()
    print(
        "Profile creation, opt-in transcript, lock, recovery, backup and workspace isolation passed."
    )


if __name__ == "__main__":
    main()

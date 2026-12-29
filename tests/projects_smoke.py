"""Real desktop project, memory and consent flows. All data and model replies are synthetic."""

import json
import sys
import threading
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest

from aether import generation

from .desktop_case import desktop_case

PROJECT = "Field journal"
BRIEF = "Draw a wetland at sunrise with soft, muted colors."
NOTE = "Focus on the footbridge."
SNAPSHOT = "Include an egret.\n\n<img src=x> is plain text."
REPLY = "Use three panels. Reserve the center for the heron."


def run(ui):
    sent = []

    def respond(request, **_):
        sent.append(request)
        return {"text": REPLY}

    def projects():
        ui.click("#sidebar [data-screen=projects]")
        ui.wait("document.querySelector('.project-overview')")

    def records():
        return ui.app.dispatch("projects", {})

    def choose_default(part):
        ui.js(
            """{
              const menu=document.querySelector('#dialogbody select');
              menu.value=[...menu.options].find(o=>o.textContent.includes("""
            + json.dumps(part)
            + """)).value;
              menu.dispatchEvent(new Event("change"));
            }"""
        )

    def submit(action):
        ui.by_text(action)
        ui.wait("!document.querySelector('#dialog').open")

    def select_first_two():
        ui.click("#project-picker")
        ui.click(".reference-choice:nth-child(1) input")
        ui.click(".reference-choice:nth-child(2) input")
        assert not ui.js("document.querySelector('#dialogbody .row input').checked")

    def wait_count(total):
        ui.wait(f"document.querySelectorAll('#messages .prose').length==={total}")
        ui.wait("document.querySelector('#send').title !== 'Stop replies'")

    if ui.js("!!document.querySelector('#rail')"):
        ui.click("#rail [data-screen=chat]")
    ui.app.dispatch("privacy", {"cloud": True})
    ui.app.dispatch("key", {"provider": "openai", "key": "synthetic"})
    ui.click("#privacy")
    ui.click("#new")
    with (
        patch.object(generation, "discover", return_value=["offline"]) as discover,
        patch.object(generation, "generate", side_effect=respond),
    ):
        ui.click("#topmodel")
        ui.click("#dialog .choice button")
        ui.wait("document.querySelector('dialog input[aria-label=Ollama]').checked")
        submit("Use model")
        projects()
        ui.by_text("New project")
        ui.write("#dialogbody input", PROJECT)
        ui.write("#dialogbody textarea", BRIEF)
        choose_default("offline")
        submit("Create project")
        first = records()["projects"][0]
        assert first["model"]["provider"] == "ollama"
        assert discover.call_count == 1
        ui.by_text("Add note")
        ui.write("#dialogbody input", "Composition")
        ui.write("#dialogbody textarea", NOTE)
        submit("Save note")

        def pick_snapshot():
            ui.js(
                """{
                  const el=document.querySelector('#projects input[type=file]');
                  const items=new DataTransfer();
                  items.items.add(new File(["""
                + json.dumps(SNAPSHOT)
                + """],"Checklist.md",{type:"text/markdown"}));
                  el.files=items.files; el.dispatchEvent(new Event("change"));
                }"""
            )
            ui.wait("document.querySelector('#dialog[open] textarea')")

        pick_snapshot()
        assert ui.js("document.querySelector('#dialogbody textarea').value") == SNAPSHOT
        submit("Cancel")
        assert len(records()["projects"][0]["sources"]) == 1
        pick_snapshot()
        submit("Save snapshot")
        assert records()["projects"][0]["sources"][1]["text"] == SNAPSHOT
        ui.by_text("Add memory")
        ui.write("#dialogbody textarea", "Prefer ink line art.")
        submit("Approve & save")
        assert records()["memories"][0]["project"] == first["id"]
        ui.click('button[title="Edit memory"]')
        ui.write("#dialogbody textarea", "Prefer charcoal line art.")
        submit("Approve & save")
        assert records()["memories"][0]["text"] == "Prefer charcoal line art."
        ui.check_size()
        ui.capture("projects-workspace")
        ui.window.resize(720, 580)
        QTest.qWait(150)
        ui.check_size()
        ui.capture("projects-compact")
        ui.window.resize(1380, 900)
        ui.by_text("Use in Studio")
        assert ui.js("document.querySelector('#dialogbody textarea').value") == BRIEF
        submit("Open image draft")
        ui.wait("document.querySelector('.studioform textarea')", 30)
        assert ui.js("document.querySelector('.studioform textarea').value") == BRIEF
        assert not sent
        projects()
        ui.by_text("Use in Studio")
        ui.wait("document.getElementById('linked-mode')?.value==='append'")
        assert (
            ui.js("document.getElementById('linked-output').textContent") == BRIEF + "\n\n" + BRIEF
        )
        submit("Cancel")
        ui.click('button[title="Review for a new chat"]')
        ui.wait("document.querySelector('#dialog[open] .reference-choice input:checked')")
        assert NOTE in ui.js("document.querySelector('.reference-text').textContent")
        submit("Cancel")
        assert "No references" in ui.js("document.querySelector('#project-context').textContent")
        projects()
        ui.by_text("New project chat")
        ui.wait("document.querySelector('#modelname').textContent==='offline'")
        ui.write("#prompt", "Propose an illustration layout.")
        select_first_two()
        ui.click(".reference-choice:nth-child(3) input")
        assert not ui.js("!!document.querySelector('.reference-list img')")
        ui.click(".reference-details summary")
        ui.capture("projects-references")
        submit("Apply once")
        assert "3 items" in ui.js("document.querySelector('#project-context').textContent")
        # Only typed messages may consume one-turn project references.
        ui.write("#prompt", "")
        ui.click("#assistant-voice")
        ui.js("""{
            const menu=document.querySelector('#voice-mode');
            menu.value="chat";
            menu.dispatchEvent(new Event("change"));
        }""")
        ui.wait("document.querySelector('#voice-enable').disabled")
        assert "project references" in ui.js(
            "document.querySelector('.voice-panel .bad').textContent"
        )
        ui.click("#close")
        assert not sent
        assert "3 items" in ui.js("document.querySelector('#project-context').textContent")
        ui.write("#prompt", "Propose an illustration layout.")
        ui.click("#send")
        wait_count(1)
        assert all(word in sent[0]["prompt"] for word in (BRIEF, NOTE, "Include an egret"))
        assert all(word not in sent[0]["prompt"] for word in (PROJECT, "Checklist.md", "charcoal"))
        assert BRIEF not in ui.js("document.querySelector('#messages').textContent")
        assert "No references" in ui.js("document.querySelector('#project-context').textContent")

        # Highlight just the first sentence. The editor must not save the whole answer.
        ui.js(
            """{
              const selection=window.getSelection();
              const text=document.createTreeWalker(document.querySelector('.prose'),NodeFilter.SHOW_TEXT).nextNode();
              selection.setBaseAndExtent(text,0,text,text.textContent.indexOf('.')+1);
            }"""
        )
        ui.click('button[title="Save excerpt to memory"]')
        assert ui.js("document.querySelector('#dialogbody textarea').value") == "Use three panels."
        assert len(records()["memories"]) == 1
        submit("Approve & save")
        assert records()["memories"][1]["project"] == first["id"]
        ui.write("#prompt", "One more idea")
        ui.click("#send")
        wait_count(2)
        assert sent[1]["prompt"] == "One more idea"
        assert BRIEF not in json.dumps(sent[1].get("history"))
        assert "Propose an illustration" in json.dumps(sent[1].get("history"))

        # Saving a cloud default never starts a request. One-message choices also need cloud review.
        ui.write("#prompt", "A draft to preserve")
        select_first_two()
        submit("Apply once")
        projects()
        ui.click(".project-chat")
        ui.wait("document.querySelector('#modelname').textContent==='offline'")
        context = ui.js("document.querySelector('#project-context').textContent")
        assert "2 items" in context and "Local only" in context
        assert len(sent) == 2
        projects()
        ui.click('button[title="Edit project"]')
        choose_default("OpenAI")
        ui.write("#dialogbody .effort-slider", "2")
        submit("Save changes")
        assert records()["projects"][0]["model"]["effort"] == "medium"
        ui.click(".project-chat")
        ui.wait("document.querySelector('#modelname').textContent.startsWith('gpt-')")
        assert ui.js("document.querySelector('#prompt').value") == "A draft to preserve"
        ui.write("#prompt", "")
        projects()
        ui.by_text("New project chat")
        ui.write("#prompt", "Outline an image prompt")
        select_first_two()
        submit("Apply once")
        ui.click("#send")
        ui.wait("document.querySelector('#dialog[open] .reference-choice')")
        assert len(sent) == 2
        ui.click("#dialogbody .row input")
        ui.click(".reference-choice:nth-child(2) input")
        assert not ui.js("document.querySelector('#dialogbody .row input').checked")
        ui.click("#dialogbody .row input")
        submit("Apply once")
        ui.click("#send")
        ui.wait("document.querySelector('#dialog[open] pre')")
        assert BRIEF in ui.js("document.querySelector('#dialogbody').textContent")
        assert len(sent) == 2
        submit("Cancel")
        assert ui.js("document.querySelector('#prompt').value") == "Outline an image prompt"
        assert "Cloud review" in ui.js("document.querySelector('#project-context').textContent")
        ui.click("#send")
        submit("Send once")
        wait_count(1)
        cloud = sent[2]
        assert cloud["provider"] == "openai" and cloud["options"]["effort"] == "medium"
        assert BRIEF in cloud["prompt"] and NOTE not in cloud["prompt"]
        assert not cloud.get("history")

        # Organize a different conversation without disturbing the active draft or choices.
        ui.write("#prompt", "Keep the active draft")
        select_first_two()
        submit("Apply once")
        other = "#sessions .session-entry:not(.current)"
        ui.js(f'document.querySelector("{other} .session-move").focus()')
        ui.wait(f'getComputedStyle(document.querySelector("{other} .session-move")).opacity==="1"')
        ui.click(other + " .session-move")
        ui.click("#dialogactions button:first-child")
        ui.write("#dialogbody input", "Storyboards")
        submit("Create & move")
        ui.wait(f'document.querySelector("{other} .chat-project")?.textContent==="Storyboards"')
        assert ui.js("document.querySelector('#prompt').value") == "Keep the active draft"
        assert "2 items" in ui.js("document.querySelector('#project-context').textContent")
        assert (
            ui.js("document.querySelector('#sessions .current .chat-project').textContent")
            == PROJECT
        )
        assert ui.js("document.querySelectorAll('#sessions .model-stack').length") == 2
        ui.window.resize(720, 580)
        QTest.qWait(160)
        ui.check_size()
        assert ui.js(
            "Array.from(document.querySelectorAll('.session-entry,.chat-actions'))"
            ".every(e=>e.scrollWidth<=e.clientWidth+1)"
        )
        ui.capture("projects-sidebar")
        ui.window.resize(1380, 900)
        ui.click(other + " .session-move")
        choose_default("no project")
        submit("Move chat")
        ui.wait(f'!document.querySelector("{other} .chat-project")')
        ui.click(other + " .session-move")
        choose_default(PROJECT)
        submit("Move chat")
        ui.wait(f'document.querySelector("{other} .chat-project")?.textContent==="Field journal"')
        ui.click("#new-project-chat")
        choose_default("Storyboards")
        submit("Start chat")
        assert "Storyboards" in ui.js("document.querySelector('#project-context').textContent")
        ui.click("#sessions .session-open")
        assert ui.js("document.querySelector('#prompt').value") == "Keep the active draft"
        ui.write("#prompt", "")
        projects()
        ui.by_text("Storyboards")
        ui.click('button[title="Delete project"]')

        # After confirmation the project store can finish asynchronously.
        # A newer selection must keep its own conversations visible.
        deleting = threading.Event()
        finish_delete = threading.Event()
        apply_change = ui.app.projects.change

        def delayed_delete(request):
            deleting.set()
            assert finish_delete.wait(15)
            return apply_change(request)

        with patch.object(ui.app.projects, "change", side_effect=delayed_delete):
            try:
                submit("Delete")
                ui.wait_event(deleting)
                ui.by_text(PROJECT)
            finally:
                finish_delete.set()
            ui.wait("!document.querySelector('.project-nav').innerText.includes('Storyboards')", 12)
        assert ui.js("document.activeElement.matches('.project-link[aria-pressed=true]')")

        ui.wait("document.querySelectorAll('.project-chats .model-stack').length === 2")
        ui.click(".project-conversation:nth-child(2) .model-stack")
        ui.wait("document.querySelector('#dialogtitle').textContent==='Models used'")
        submit("Done")
        ui.click(".project-conversation:nth-child(2) .session-move")
        ui.wait("document.querySelector('#dialogtitle').textContent==='Move to project'")
        submit("Cancel")
        ui.click(".project-conversation:nth-child(2) .project-chat")
        wait_count(2)
        projects()
        ui.by_text("New project")
        ui.write("#dialogbody input", "Other sketches")
        submit("Create project")
        ui.by_text("Move current chat here")
        submit("Move chat")
        assert "Other sketches" in ui.js("document.querySelector('#project-context').textContent")
        ui.click("#project-picker")
        assert not ui.js("!!document.querySelector('.reference-choice')")
        submit("Cancel")
        projects()
        ui.click('button[title="Delete project"]')
        submit("Delete")
        ui.wait("document.querySelector('.project-chat')")
        assert len(records()["projects"]) == 1
        ui.by_text(PROJECT)
        ui.click('button[title="Forget memory"]')
        submit("Forget")
        ui.wait("document.querySelectorAll('#projects .memory-text').length === 1")
        assert len(records()["memories"]) == 1
        ui.click('button[title="Delete project"]')
        submit("Delete")
        assert not records()["memories"] and not records()["projects"]
        ui.wait("document.querySelectorAll('.project-chat').length === 2")
        assert discover.call_count == 1 and len(sent) == 3

        # If a user closes Create & start before disk I/O completes, only
        # finish the approved save. Do not replace a later editor or draft.
        ui.click("#new")
        ui.write("#prompt", "Keep this draft here")
        ui.click("#new-project-chat")
        ui.write("#dialogbody input", "Late save")
        saving = threading.Event()
        release = threading.Event()
        saved = threading.Event()
        original = ui.app.projects.change

        def delayed(request):
            saving.set()
            assert release.wait(20)
            result = original(request)
            saved.set()
            return result

        with patch.object(ui.app.projects, "change", side_effect=delayed):
            try:
                ui.by_text("Create & start")
                ui.wait_event(saving)
                ui.click("#close")
                ui.click("#topmodel")
                ui.wait("document.querySelector('#dialogtitle').innerText==='Select model'")
                ui.js("document.querySelector('#sessions .session-open').dataset.beforeSave='yes'")
            finally:
                release.set()
            # The sidebar button is usable before the storage worker returns.
            ui.wait_event(saved, 12)
            assert records()["projects"][0]["title"] == "Late save"
            ui.wait(
                "document.querySelector('#sessions .session-open') && "
                "!document.querySelector('#sessions [data-before-save]')",
                12,
            )
        assert ui.js("document.querySelector('dialog#dialog').open")
        assert ui.js("document.querySelector('#dialogtitle').textContent") == "Select model"
        assert ui.js("document.querySelector('#prompt').value") == "Keep this draft here"
        ui.click("#close")

        # Deleting the open conversation must not show General's chats
        # underneath the project we are still browsing.
        ui.click("#sessions .session-open")
        ui.click("#sessions .current .session-move")
        choose_default("Late save")
        submit("Move chat")
        projects()
        ui.wait("document.querySelectorAll('.project-chat').length===1")
        ui.click("#sessions .current .delete")
        ui.wait("document.querySelector('#dialog[open] .danger')")
        ui.click("#dialogactions .danger")
        ui.wait("!document.querySelector('.project-chat')")
        assert (
            ui.js("document.querySelector('.project-link[aria-pressed=true]').textContent")
            == "Late save"
        )
        assert (
            ui.js("document.querySelector('.project-link[aria-current=true]').textContent")
            == "General"
        )
        assert ui.js("document.querySelector('.project-overview h3').textContent") == "Late save"

        # Closing a saving editor leaves navigation under the user's control.
        ui.by_text("New project")
        ui.write("#dialogbody input", "Another project")
        saving.clear()
        release.clear()
        saved.clear()
        with patch.object(ui.app.projects, "change", side_effect=delayed):
            try:
                ui.by_text("Create project")
                ui.wait_event(saving)
                ui.click("#close")
                ui.by_text("General")
            finally:
                release.set()
            ui.wait("document.querySelector('.project-nav').innerText.includes('Another project')")
        assert ui.js("document.activeElement.matches('.project-link[aria-pressed=true]')")
        assert (
            ui.js("document.querySelector('.project-link[aria-pressed=true]').textContent")
            == "General"
        )
        ui.wait("document.querySelector('.project-chat')")

        # A rejected clear keeps a draft in its original project.
        ui.by_text("Another project")
        ui.by_text("New project chat")
        ui.wait("document.querySelector('#project-context').innerText.includes('Another project')")
        ui.write("#prompt", "A new unsent draft")
        ui.click("#privacy")
        ui.by_text("Clear session")
        dispatch = ui.app.dispatch

        def reject_clear(action, payload):
            if action == "clear":
                raise ValueError("Rejected clear")
            return dispatch(action, payload)

        with patch.object(ui.app, "dispatch", side_effect=reject_clear):
            ui.click("#dialogactions .danger")
            ui.wait(
                "document.querySelector('#toast:not([hidden])')?.textContent.includes('Rejected clear')"
            )
        ui.click("#sidebar [data-screen=chat]")
        assert ui.js("document.querySelector('#prompt').value") == "A new unsent draft"
        assert "Another project" in ui.js("document.querySelector('#project-context').innerText")

        # The service may fail to stop a runtime after clearing Standard projects.
        # A retry must reflect the current storage and permission state.
        assert records()["projects"]
        ui.click("#privacy")
        with patch.object(ui.app.hub, "stop", side_effect=ValueError("Test stop failure")):
            ui.by_text("Clear session")
            ui.click("#dialogactions .danger")
            ui.wait("document.getElementById('toast').textContent.includes('Test stop failure')")
        assert not records()["projects"] and not ui.app.keys
        assert not ui.js("!!document.querySelector('#privacyPage .switch.enabled')")
        assert ui.js("document.activeElement.textContent.trim() === 'Clear session'")
        projects()
        assert "Another project" not in ui.js("document.querySelector('.project-nav').innerText")


if __name__ == "__main__":
    with desktop_case(capture_dir=Path(sys.argv[1]) if len(sys.argv) > 1 else None) as case:
        run(case)
    print("Projects and memory passed")

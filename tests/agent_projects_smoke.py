"""Save only approved text from Agents in session and protected projects in either edition."""

import secrets
from threading import Event
from unittest.mock import patch

from PySide6.QtCore import Qt

from aether import generation

from .accessibility_smoke import focus, focused, key
from .agents_smoke import select_provider
from .appearance_smoke import assistant
from .desktop_case import desktop_case
from .instructions_smoke import choose

AGENTS = "#sidebar [data-screen=agents]"
TASK = "Plan a neighborhood exhibition."
EXCERPT = "Book the hall."
REPLY = "First step: " + EXCERPT + " Then invite local artists."
MENU = "#ag-project-destination"
EDITOR = (
    "document.querySelector('#dialog[open]') && "
    "document.querySelector('#dialogtitle').textContent==='New note'"
)


def check_pending_save(ui, action):
    """Keep the reviewed text in place during a delayed write, then allow retry."""
    started, release = Event(), Event()

    def reject(_request):
        started.set()
        assert release.wait(45)
        raise ValueError("Synthetic save failure")

    focus(ui, "#dialogbody textarea")
    before = ui.js("document.querySelector('#dialogbody textarea').value")
    other = (
        "Array.from(document.querySelectorAll('#dialogbody select,#dialogbody input[type=range]'))"
    )
    states = ui.js(other + ".map(el=>el.disabled).join(',')")
    with patch.object(ui.window.handler.app.projects, "change", side_effect=reject):
        try:
            ui.by_text(action)
            ui.wait_event(started)
            focused(ui, "#dialogbody textarea")
            assert ui.js("document.querySelector('#dialogbody input').readOnly")
            assert ui.js("document.querySelector('#dialogbody textarea').readOnly")
            assert ui.js(other + ".every(el=>el.disabled)")
            assert not ui.js("document.querySelector('#dialogactions button:first-child').disabled")
            # Exercise the same keystroke a user can deliver through the native window.
            key(ui, Qt.Key_X)
            assert ui.js("document.querySelector('#dialogbody textarea').readOnly")
            assert ui.js("document.querySelector('#dialogbody textarea').value") == before
        finally:
            release.set()
        ui.wait("!document.querySelector('#dialogactions .primary').disabled")
    focused(ui, "#dialogbody textarea")
    assert not ui.js("document.querySelector('#dialogbody input').readOnly")
    assert not ui.js("document.querySelector('#dialogbody textarea').readOnly")
    assert ui.js(other + ".map(el=>el.disabled).join(',')") == states


def check_close_notice(ui, *, protected):
    ui.click("#privacy")
    ui.by_text("Clear session")
    ui.wait(
        "document.querySelector('#dialog[open] #dialogtitle')?.textContent==='Clear this session?'"
    )
    text = ui.js("document.querySelector('#dialogbody').textContent")
    if protected:
        assert "remain in your protected profile" in text
        assert "Standard will lose" not in text
        assert "Erase saved chats in Profiles" in text
    else:
        assert "Standard will lose its projects" in text and "Studio presets" in text
        assert "Erase saved chats in Profiles" not in text
        assert "Save chat text and General memories separately" in text
    ui.by_text("Cancel")
    ui.wait("!document.querySelector('#dialog').open")


def exercise(ui):
    def records():
        return ui.window.handler.app.dispatch("projects", {})["projects"]

    def submit(label):
        ui.by_text(label)
        ui.wait("!document.querySelector('#dialog').open")

    def review(expected):
        ui.wait("document.querySelector('#ag-project-destination')")
        assert ui.js("document.querySelector('#dialogactions .primary').disabled")
        assert ui.js("document.querySelector('#ag-project-destination').value") == ""
        choose(ui, MENU, destination)
        ui.by_text("Review note")
        ui.wait(EDITOR)
        assert ui.js("document.querySelector('#dialogbody textarea').value") == expected
        assert not ui.js("document.querySelector('#dialogbody input').value")

    def create(title, expected=TASK, *, delayed=False):
        ui.click("#ag-project-task")
        if ui.js("!!document.querySelector('#ag-project-destination')"):
            ui.click("#dialogactions button:first-child")
        ui.wait("document.querySelector('#dialogtitle').textContent==='New project'")
        assert not ui.js("document.querySelector('#dialogbody textarea').value")
        ui.write("#dialogbody input", title)
        if delayed:
            check_pending_save(ui, "Create & review")
        ui.by_text("Create & review")
        ui.wait(EDITOR)
        assert ui.js("document.querySelector('#dialogbody textarea').value") == expected
        assert not records()[-1]["sources"]

    assistant(ui)
    ui.click(AGENTS)
    ui.click(".ag-orb.ag-c0")
    assert ui.js("document.querySelector('#ag-project-task').disabled")
    # The limit is bytes, even for a task within the character limit.
    ui.write("#ag-task", "é" * 16385)
    ui.click("#ag-project-task")
    assert not ui.js("document.querySelector('#dialog').open")
    assert not records()
    ui.js("document.querySelector('#ag-task').setSelectionRange(1,16385)")
    create("Sketches", "é" * 16384)
    assert "Standard · Session only" in ui.js("document.querySelector('#dialogbody').textContent")
    submit("Cancel")
    assert not records()[0]["sources"]
    destination = records()[0]["id"]
    ui.write("#ag-task", TASK)

    # Leave a draft and one-turn references in a different project's Assistant chat.
    ui.click("#new-project-chat")
    ui.click("#dialogactions button:first-child")
    ui.write("#dialogbody input", "Working chat")
    ui.write("#dialogbody textarea", "Private project brief")
    submit("Create & start")
    ui.write("#prompt", "Unsent message")
    ui.click("#project-picker")
    ui.click(".reference-choice input")
    submit("Apply once")
    context = ui.js("document.querySelector('#project-context').textContent")
    assert "Working chat" in context and "No references" not in context

    ui.click(AGENTS)
    ui.click("#ag-activity")
    ui.click(".act-role[data-role='1'] .act-note")
    ui.write("#act-note", "Private Activity note")
    ui.click("#act-note-save")
    ui.click(".act-role[data-role='1'] button")
    ui.click("#ag-project-task")
    review(TASK)
    ui.write("#dialogbody input", "Assignment")
    check_pending_save(ui, "Save note")
    assert not records()[0]["sources"]
    ui.write("#dialogbody textarea", "Edited for the project")
    submit("Save note")
    assert ui.js("document.querySelector('#ag-task').value") == TASK

    select_provider(ui, "ollama")
    ui.by_text("Scan local models")
    ui.wait("document.querySelector('#dialogbody .effort-slider')?.disabled")
    ui.click("#dialogactions .primary")
    ui.click("#ag-generate")
    ui.wait("document.querySelector('#ag-reply')")
    assignment = ui.js("document.querySelector('#ag-choose').textContent")
    ui.click("#ag-project-draft")
    review(REPLY)
    submit("Cancel")
    assert len(records()[0]["sources"]) == 1

    ui.window.resize(720, 580)
    ui.wait("innerWidth<=720")
    focus(ui, "#ag-reply")
    start = REPLY.index(EXCERPT)
    ui.js(f"document.querySelector('#ag-reply').setSelectionRange({start},{start + len(EXCERPT)})")
    key(ui, Qt.Key_Backtab, Qt.ShiftModifier)
    key(ui, Qt.Key_Backtab, Qt.ShiftModifier)
    focused(ui, "#ag-project-draft")
    key(ui, Qt.Key_Return)
    review(EXCERPT)
    ui.check_size()
    ui.write("#dialogbody input", "Milestone")
    submit("Save note")
    focused(ui, "#ag-project-draft")
    create("Another destination", delayed=True)
    submit("Cancel")
    assert ui.js("document.querySelector('#ag-reply').value") == REPLY
    assert ui.js("document.querySelector('#ag-choose').textContent") == assignment
    assert ui.js("document.querySelector('#project-context').textContent") == context
    assert ui.js("document.querySelector('#prompt').value") == "Unsent message"
    ui.check_size()
    assert ui.js(
        "Array.from(document.querySelectorAll('.ag-content')).every(e=>e.scrollWidth<=e.clientWidth+1)"
    )
    ui.click('button[title="Clear task and draft"]')
    submit("Clear text")
    first, active, other = records()
    assert not active["sources"] and not other["sources"]
    assert not first["model"] and not first["brief"] and not other["model"]
    assert [(s["title"], s["text"]) for s in first["sources"]] == [
        ("Assignment", "Edited for the project"),
        ("Milestone", EXCERPT),
    ]
    for source in first["sources"]:
        assert source["kind"] == "note" and set(source) == {"id", "kind", "title", "text"}

    # A protected profile stores the approved copy across lock, never the original task.
    ui.window.resize(1380, 900)
    check_close_notice(ui, protected=False)
    assert records()[0] == first
    ui.click("#profiles")
    ui.by_text("Create, restore or switch")
    ui.wait(
        "document.querySelector('#dialogbody')?.textContent.includes('Export each project first')"
    )
    ui.by_text("Close & switch")
    ui.wait("document.querySelector('#profile-label')", 15)
    ui.write("#profile-label", "Journal")
    code = secrets.token_urlsafe(24)
    ui.write("#profile-secret", code)
    ui.write("#profile-repeat", code)
    ui.click("#profile-submit")
    ready = "document.documentElement.dataset.ready==='yes'"
    ui.wait(ready, 20)
    assistant(ui)
    assert not records()
    ui.click(AGENTS)
    ui.click(".ag-orb.ag-c0")
    ui.write("#ag-task", TASK)
    create("Festival")
    assert "encrypted profile" in ui.js("document.querySelector('#dialogbody').textContent")
    ui.write("#dialogbody input", "Opening")
    submit("Save note")
    ui.js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'l',ctrlKey:true}))")
    ui.wait("document.getElementById('profile-picker')?.open", 15)
    ui.write("#profile-secret", code)
    ui.click("#profile-submit")
    ui.wait(ready, 20)
    assert records()[0]["sources"][0]["text"] == TASK
    assistant(ui)
    check_close_notice(ui, protected=True)
    ui.click(AGENTS)
    ui.click(".ag-orb.ag-c0")
    assert not ui.js("document.querySelector('#ag-task').value")


if __name__ == "__main__":
    with (
        desktop_case() as ui,
        patch.object(generation, "generate", return_value={"text": REPLY}) as model,
        patch.object(generation, "discover", return_value=["synthetic"]) as discover,
    ):
        exercise(ui)
        model.assert_called_once()
        discover.assert_called_once()
    print("Approved Agent excerpts and project notes passed.")

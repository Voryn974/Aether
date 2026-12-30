"""Drive the real Qt window and confirm the native accessibility service sees it."""

import os
import subprocess
import time
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from aether import generation
from tests.accessibility_smoke import enter, focus, focused, key
from tests.agent_projects_smoke import AGENTS, EDITOR
from tests.agents_smoke import select_provider
from tests.appearance_smoke import assistant
from tests.desktop_case import desktop_case, hold_reply
from tests.instructions_smoke import choose


def verify(focused, *controls):
    # The D-Bus client must be in another process. Qt needs to keep handling
    # events while the client requests labels and focus from the live window.
    QTest.qWait(400)
    probe = Path(__file__).with_name("probe.py")
    with subprocess.Popen(
        ["/usr/bin/python3", "-I", probe, str(os.getpid()), focused, *controls]
    ) as client:
        deadline = time.monotonic() + 60
        while client.poll() is None:
            if time.monotonic() >= deadline:
                client.kill()
                raise TimeoutError(f"Native accessibility did not respond at {focused}.")
            QTest.qWait(5)
        if client.returncode:
            raise AssertionError(f"Native accessibility check failed at {focused}.")
        print(f"Verified native focus on {focused}.", flush=True)


def agent_note(ui):
    assistant(ui)
    ui.click(AGENTS)
    ui.click(".ag-orb.ag-c0")
    focus(ui, "#ag-task")
    ui.write("#ag-task", "Plan a family photo walk.")
    verify("Task", "Save to project · task", "Activity")
    ui.click("#ag-project-task")
    ui.wait("document.querySelector('#dialogtitle').textContent==='New project'")
    ui.write("#dialogbody input", "Riverside")
    verify("Project name", "Create & review")
    ui.by_text("Create & review")
    ui.wait(EDITOR)
    ui.write("#dialogbody input", "Walking route")
    verify("Note title", "Save note")
    ui.by_text("Save note")
    ui.wait("!document.querySelector('#dialog').open")
    ui.click("#ag-activity")
    ui.wait("""document.querySelector('.act-role[data-role="1"] .act-note')""")
    verify("Activity", "Add note for Planner")
    ui.click(".act-role[data-role='1'] .act-note")
    verify("Personal note", "Save note")
    ui.write("#act-note", "Bring a camera.")
    ui.click("#act-note-save")


def finish_agent_draft(ui):
    planner = "button[aria-label='Open Planner in My workspace']"
    ui.click(planner)
    select_provider(ui, "ollama")
    ui.by_text("Scan local models")
    ui.wait("document.querySelector('#dialogbody .effort-slider')?.disabled")
    ui.click("#dialogactions .primary")
    # Reopen this role while the renderer still sees the task as running.
    with hold_reply(ui, "status") as pending:
        ui.click("#ag-generate")
        ui.wait_event(pending)
        ui.click("#ag-activity")
        ui.click(planner)
        focused(ui, "#ag-task")
    ui.wait("document.querySelector('#ag-reply')")
    verify("Task", "Read draft", "Save to project · draft")
    focus(ui, "#ag-generate")
    key(ui, Qt.Key_Backtab, Qt.ShiftModifier)
    verify("Read draft")


def move(ui):
    ui.click("#sidebar [data-screen=projects]")
    ui.by_text("Riverside")
    ui.wait("document.querySelectorAll('.project-record').length===1")
    verify("Riverside", "New project chat")
    ui.by_text("New project chat")
    ui.wait("document.querySelector('#project-context').textContent.includes('Riverside')")
    # Switching conversations parks the unsent draft in the sidebar.
    ui.write("#prompt", "An unsent message")
    ui.click("#new")
    ui.click("#sessions .session-open")
    ui.wait("document.querySelector('#prompt').value==='An unsent message'")
    folder = "#sessions .current .session-move"
    focus(ui, folder)
    label = "Move to project · Draft · An unsent message"
    verify(label)
    ui.click(folder)
    ui.wait("document.querySelector('#dialogtitle').textContent==='Move to project'")
    choose(ui, "#dialogbody select", "")
    verify("Destination", "Move chat")
    ui.by_text("Move chat")
    ui.wait("!document.querySelector('#dialog').open")
    verify(label)
    assert ui.js("document.querySelector('#prompt').value") == "An unsent message"


def chat_panes(ui):
    ui.click("#new")
    ui.click("#topmodel")
    enter(ui, "[data-picker=ollama-scan]")
    focused(ui, "[data-picker=ollama-model]")
    ui.click("#dialogactions .primary")
    ui.write("#prompt", "Suggest a route.")
    ui.click("#send")
    ui.wait("document.querySelector('#reply-status').textContent === 'Reply ready.'")
    focus(ui, "#prompt")
    key(ui, Qt.Key_F6, Qt.ShiftModifier)
    verify("Conversation", "Copy response")
    key(ui, Qt.Key_F6)
    verify("Message Aether")


def main():
    private_home = os.environ.get("AETHER_PRIVATE_TEST_HOME")
    if (
        not private_home
        or private_home != os.environ.get("HOME")
        or not os.environ.get("DBUS_SESSION_BUS_ADDRESS")
    ):
        raise SystemExit("Run this through python -m tests.linux_accessibility.")
    for option in ("IsEnabled", "ScreenReaderEnabled"):
        subprocess.run(
            [
                "gdbus",
                "call",
                "--session",
                "--dest",
                "org.a11y.Bus",
                "--object-path",
                "/org/a11y/bus",
                "--method",
                "org.freedesktop.DBus.Properties.Set",
                "org.a11y.Status",
                option,
                "<true>",
            ],
            check=True,
        )
    with (
        patch.object(generation, "discover", return_value=["synthetic"]),
        patch.object(generation, "generate", return_value={"text": "Follow the river."}),
        desktop_case(isolated=True) as ui,
    ):
        ui.window.activateWindow()
        ui.window.setFocus()
        agent_note(ui)
        finish_agent_draft(ui)
        move(ui)
        chat_panes(ui)
        assert not ui.app.dispatch("request-monitor", {})["requests"]


if __name__ == "__main__":
    main()

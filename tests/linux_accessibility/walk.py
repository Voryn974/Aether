"""Drive the real Qt window and confirm the native accessibility service sees it."""

import os
import subprocess
import time
from pathlib import Path

from PySide6.QtTest import QTest

from tests.accessibility_smoke import focus
from tests.agent_projects_smoke import AGENTS, EDITOR
from tests.appearance_smoke import assistant
from tests.desktop_case import desktop_case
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


def move(ui):
    ui.click("#sidebar [data-screen=projects]")
    ui.by_text("Riverside")
    ui.wait("document.querySelectorAll('.project-record').length===1")
    verify("Riverside", "New project chat")
    ui.by_text("New project chat")
    ui.wait("document.querySelector('#project-context').textContent.includes('Riverside')")
    # Switching conversations parks the unsent draft in the sidebar.
    # No model or provider is required for this walkthrough.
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
    with desktop_case(isolated=True) as ui:
        agent_note(ui)
        move(ui)


if __name__ == "__main__":
    main()

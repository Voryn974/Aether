"""Follow two real UI tasks across pages with controlled, local-only model replies."""

import argparse
from pathlib import Path
from threading import Event
from unittest.mock import patch

from aether import generation
from tests.agents_smoke import select_provider
from tests.appearance_smoke import assistant, open_appearance, save
from tests.desktop_case import desktop_case
from tests.instructions_smoke import choose

NAV = "#sidebar [data-screen=agents]"
NOTE = "Ask about exhibit lighting before opening night."
TASK = "Plan a neighborhood photography exhibition."
OTHER = "Compare two possible locations for the show."


def start(ui, index, text):
    ui.click(f".ag-orb.ag-c{index}")
    ui.write("#ag-task", text)
    select_provider(ui, "ollama")
    if index == 0:
        ui.by_text("Scan local models")
    ui.wait("document.querySelector('#dialogbody .effort-slider')?.disabled")
    ui.click("#dialogactions .primary")
    ui.click("#ag-generate")
    ui.wait("document.querySelector('#ag-partial')")


def exercise(ui, screenshots=False):
    def capture(name):
        if screenshots:
            from PySide6.QtTest import QTest

            # Give the offscreen compositor time to catch up when running
            # an optional screenshot pass alongside other platform checks.
            QTest.qWait(1800)
            ui.capture(name)

    requests = []
    started = [Event(), Event()]
    finish = [Event(), Event()]

    def generate(request, *, cancelled, **kwargs):
        requests.append(request)
        index = len(requests) - 1
        if index < 2:
            started[index].set()
            assert finish[index].wait(90)
        return {"text": "A plan for opening night."}

    with patch.object(generation, "generate", side_effect=generate):
        assistant(ui)
        ui.window.resize(1380, 900)
        ui.click(NAV)
        ui.wait("document.querySelectorAll('.ag-orb').length===5")
        try:
            start(ui, 0, TASK)
            ui.wait_event(started[0])
            start(ui, 1, OTHER)
            ui.wait_event(started[1])
            ui.click("#ag-activity")
            ui.wait("document.querySelectorAll('.act-role[data-kind=active]').length===2")
            ui.wait("document.getElementById('activity-count').textContent==='2'")
            ui.click(".act-role[data-role='1'] .act-note")
            ui.write("#act-note", NOTE)
            ui.click("#act-note-save")
            ui.wait("document.querySelector('.act-memo')")
            ui.write("#act-search", "PRESERVE THE SUPPLIED FACTS")
            assert ui.js("document.querySelectorAll('.act-role').length") == 1
            assert "Writer" in ui.js("document.querySelector('.act-role').innerText")
            ui.write("#act-search", "lighting")
            assert ui.js("document.querySelectorAll('.act-role').length") == 1
            ui.write("#act-search", "")
            choose(ui, "#act-filter", "active")
            assert ui.js("document.querySelectorAll('.act-role').length") == 2
            choose(ui, "#act-filter", "")
            ui.check_size()
            capture("agents-live")
            ui.click("#sidebar [data-screen=chat]")
            ui.click("#activity-toggle")
            ui.wait("document.querySelectorAll('#activity-summary .act-line').length===2")
            peek = ui.js("document.querySelector('#activity-summary').textContent")
            for secret in [TASK, OTHER, NOTE, "sample-model", "Planner", "Analyst"]:
                assert secret not in peek
            ui.click("#activity-names")
            assert "Planner" in ui.js("document.querySelector('#activity-summary').textContent")
            assert NOTE not in ui.js("document.querySelector('#activity-summary').textContent")
            capture("activity-popover")
            finish[0].set()
            ui.wait(
                "document.querySelector('#activity-summary').textContent.includes('Completed')", 15
            )
            assert ui.js("document.body.dataset.page==='chat'")
            ui.click("#close")
            ui.click("#activity-toggle")
            assert "Planner" not in ui.js("document.querySelector('#activity-summary').textContent")
            ui.click("#close")
            ui.click(NAV)
            ui.wait("document.querySelectorAll('.act-role[data-kind=done]').length===1")
            ui.wait("document.getElementById('activity-count').textContent==='1'")
            capture("agents-progress")
            open_appearance(ui)
            ui.click("#modes [data-mode=light]")
            save(ui)
            ui.wait("document.documentElement.dataset.mode==='light'")
            capture("agents-light")
            ui.window.resize(720, 580)
            ui.wait("innerWidth<=720")
            ui.check_size()
            capture("agents-small")
            ui.click(".act-role .danger")
            ui.wait(
                "document.querySelector('.act-role[data-kind=review] .act-phase')?.textContent==='Stopped'"
            )
            finish[1].set()
            ui.wait("document.querySelector('#activity-count').hidden")
            ui.click("#act-forget")
            ui.wait("!document.querySelector('.act-archive .act-line')")
            assert NOTE in ui.js("document.querySelector('.act-memo').textContent")
            ui.click(".act-role[data-role='1'] button")
            ui.wait("document.querySelector('#ag-reply')?.value.includes('opening night')")
            ui.click("#ag-generate")
            ui.wait("document.querySelector('#ag-reply')?.value.includes('opening night')")
            assert len(requests) == 3 and NOTE not in str(requests)
            ui.click("#ag-activity")
            ui.click("#privacy")
            ui.by_text("Clear session")
            ui.click("#dialogactions .danger")
            ui.wait(
                "document.querySelector('#activity-count').hidden && !document.querySelector('#dialog').open"
            )
            ui.wait("!document.querySelector('.act-memo')")
            ui.click(NAV)
            ui.click("#ag-activity")
            ui.wait("document.querySelectorAll('.act-role[data-kind=idle]').length===5")
            assert not ui.js("document.querySelector('.act-archive .act-line')")
            assert NOTE not in ui.js("document.body.innerText")
        finally:
            for gate in finish:
                gate.set()


def watch_review(ui, stop):
    """Watching an approved job is safe even before the native grant arrives."""
    entered, resume, revoked = Event(), Event(), Event()
    dispatch = ui.app.dispatch
    edited = "Prepare an outline without venue details."

    def delayed(action, args):
        if action == "cloud-approve":
            entered.set()
            assert resume.wait(15)
        result = dispatch(action, args)
        if action == "cloud-release":
            revoked.set()
        return result

    if not stop:
        dispatch("privacy", {"cloud": True})
        dispatch("key", {"provider": "openai", "key": "synthetic-session-value"})
        ui.click("#privacy")
        ui.wait("document.querySelector('#privacyPage .keyrow')")
        ui.click(NAV)
        ui.click("#ag-map")
        ui.click(".ag-orb.ag-c0")
        ui.write("#ag-task", TASK)
        select_provider(ui, "openai")
        ui.click("#dialogactions .primary")
    else:
        ui.click(".act-role[data-role] button")
    ui.click("#ag-generate")
    ui.by_text("Edit text")
    ui.write(".shared-text textarea", edited)
    ui.by_text("Review edits")
    with (
        patch.object(ui.app, "dispatch", side_effect=delayed),
        patch.object(generation, "generate", return_value={"text": "Outline"}) as model,
    ):
        try:
            ui.click("#dialogactions .primary")
            ui.wait_event(entered)
            ui.click("#ag-activity")
            ui.wait("document.querySelector('.act-role[data-kind=active]')")
            ui.write("#act-search", "Planner")
            if stop:
                ui.click(".act-role .danger")
        finally:
            resume.set()
        if stop:
            ui.wait_event(revoked, 10)
            model.assert_not_called()
            ui.wait(
                "document.querySelector('.act-role[data-kind=review] .act-phase')?.textContent==='Stopped'"
            )
        else:
            ui.wait("document.querySelector('.act-role[data-kind=done]')", 12)
            model.assert_called_once()
            assert model.call_args.args[0]["prompt"] == edited
        assert not ui.app.reviews._grants
        assert ui.js("document.querySelector('#act-search').value") == "Planner"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    with (
        patch.object(generation, "discover", return_value=["sample-model"]),
        desktop_case(capture_dir=args.capture) as ui,
    ):
        exercise(ui, bool(args.capture))
        watch_review(ui, False)
        watch_review(ui, True)
    print("Activity, navigation, private notes and cancellation passed.")


if __name__ == "__main__":
    main()

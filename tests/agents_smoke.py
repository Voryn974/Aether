"""Exercise the real Agents UI in either edition. No local or cloud model is contacted."""

import argparse
import json
import time
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from aether import generation, models

from .desktop_case import desktop_case, hold_reply


def select_provider(ui, provider):
    ui.click("#ag-choose")
    ui.js(
        "{const p=document.querySelector('#ag-provider');"
        f"p.value={json.dumps(provider)};p.dispatchEvent(new Event('change'))}}"
    )


def select_model(ui, model):
    ui.wait("document.querySelector('#ag-model')")
    ui.js(
        "{const p=document.querySelector('#ag-model');"
        f"p.value={json.dumps(model)};p.dispatchEvent(new Event('change'))}}"
    )
    assert ui.js("document.querySelector('#ag-model').value") == model


def drag(ui, selector, delta, *, send_move=True):
    location = ui.js(
        f"(()=>{{const r=document.querySelector({json.dumps(selector)}).getBoundingClientRect();"
        "return JSON.stringify([r.x+r.width/2,r.y+r.height/2])})()"
    )
    point = QPoint(*(int(n) for n in json.loads(location)))
    widget = ui.window.childAt(point) or ui.window
    start = widget.mapFrom(ui.window, point)
    QTest.mousePress(widget, Qt.LeftButton, Qt.NoModifier, start)
    if send_move:
        QTest.mouseMove(widget, start + delta, 45)
    QTest.mouseRelease(widget, Qt.LeftButton, Qt.NoModifier, start + delta)


def check_managed_limit(ui, nav):
    # Simulate a running downloaded model without starting an inference server.
    with patch.object(ui.app.hub, "running", return_value={"id": "test", "status": "tested"}):
        ui.click("#privacy")
        ui.wait("document.querySelector('#privacyPage .keyrow')")
        ui.click(nav)
        select_provider(ui, "llama")
        ui.click("#dialogactions .primary")
        ui.write("#ag-task", "A" * 5900)
        assert ui.js("document.querySelector('.ag-prompt pre').textContent.length > 6000")
        assert ui.js("document.querySelector('#ag-generate').disabled")
        ui.write("#ag-task", "Plan a short walk.")
        assert not ui.js("document.querySelector('#ag-generate').disabled")


def check_draft_focus(ui):
    """A draft can finish while a user is reading the task or working elsewhere."""
    planner = ".ag-orb.ag-c0"
    for area in ("task", "toolbar", "other", "activity"):
        ready, release = Event(), Event()

        def delayed(*_args, **_kwargs):
            ready.set()
            assert release.wait(20)
            return {"text": "Planner draft for the test."}

        ui.click(planner)
        with patch.object(generation, "generate", side_effect=delayed):
            ui.js("document.querySelector('#ag-generate').focus()")
            ui.click("#ag-generate")
            try:
                ui.wait_event(ready)
                ui.wait("document.activeElement.id === 'ag-generate'")
                assert ui.js("document.activeElement.textContent === 'Stop'")
                assert ui.js("document.querySelector('#ag-read').hidden")
                if area in ("task", "activity"):
                    ui.click("#ag-activity")
                    if area == "activity":
                        ui.js("document.querySelector('#act-search').focus()")
                    else:
                        ui.click("button[aria-label='Open Planner in My workspace']")
                        ui.wait("document.activeElement.id === 'ag-task'")
                        ui.js("""{
                            document.activeElement.setSelectionRange(1, 6);
                            document.querySelector('.ag-prompt').open = true;
                            const body = document.querySelector('.ag-content');
                            body.scrollTop = 20;
                            window.taskOffset = body.scrollTop;
                        }""")
                elif area == "toolbar":
                    ui.js("document.querySelector('#ag-space').focus()")
                else:
                    ui.click(".ag-orb.ag-c1")
                    ui.wait("document.activeElement.id === 'ag-choose'")
                ui.js("window.draftFocus = document.activeElement")
            finally:
                release.set()
            if area == "activity":
                ui.wait("document.querySelector('.act-total').textContent.startsWith('0 active')")
            else:
                ui.wait(
                    f"document.querySelector('{planner} .ag-status').textContent === 'Draft ready'"
                )
            assert ui.js("document.activeElement === window.draftFocus")
            ui.js("delete window.draftFocus")
            if area == "task":
                assert ui.js("!document.activeElement.readOnly")
                assert ui.js("document.activeElement.selectionStart === 1")
                assert ui.js("document.activeElement.selectionEnd === 6")
                assert ui.js("document.querySelector('.ag-prompt').open")
                assert ui.js(
                    "document.querySelector('.ag-content').scrollTop === window.taskOffset"
                )
                ui.js("delete window.taskOffset")
            if area == "other":
                assert ui.js(
                    "document.querySelector('.ag-topline').textContent.includes('Analyst')"
                )
                assert ui.js("!document.querySelector('#ag-reply').value.includes('Planner draft')")
    ui.click("button[aria-label='Open Planner in My workspace']")


def check_draft_actions(ui, nav):
    # Selected passages can be handed off. Reopening a role restores the whole draft.
    reply = ui.js("document.querySelector('#ag-reply').value")
    assert ui.js("!!document.querySelector('#ag-note')")
    ui.js("document.querySelector('#ag-reply').setSelectionRange(0,4)")
    ui.click("#ag-chat-draft")
    ui.wait(
        "document.body.dataset.page==='chat' && document.querySelector('#prompt').value==='Walk'"
    )
    ui.click(nav)
    ui.click("#ag-email-draft")
    ui.wait("document.body.dataset.page==='inbox' && document.querySelector('#in-draft')")
    assert ui.js("document.querySelector('#in-draft').value") == reply
    assert ui.js("document.querySelector('#prompt').value") == "Walk"
    ui.click(nav)
    ui.wait("document.querySelector('#ag-reply')")


def check_draft_identity(ui):
    """The current assignment owns the Canvas. Only its matching draft can replace it."""
    preview = "document.querySelector('.ag-card.ag-c0 .ag-card-text').textContent"
    title = "document.querySelector('#ag-draft-title').textContent"
    draft = ui.js("document.querySelector('#ag-reply').value")
    assert ui.js(preview) == draft
    ui.write("#ag-task", "Find a different route.")
    assert ui.js(preview) == "Find a different route."
    assert ui.js(title) == "Earlier draft"
    ui.write("#ag-task", " ")
    assert ui.js(preview) == ui.js("document.querySelector('.ag-brief').textContent")
    ui.write("#ag-task", "Plan a short walk.")
    assert ui.js(preview) == draft and ui.js(title) == "Last draft"
    # Switching models with the same task must not attribute the old reply to the new one.
    ui.click("#ag-choose")
    select_model(ui, "sample-two")
    ui.click("#dialogactions .primary")
    assert (
        ui.js("document.querySelector('.ag-card.ag-c0 .ag-card-base').textContent") == "sample-two"
    )
    assert ui.js(preview) == "Plan a short walk."
    assert ui.js(title) == "Earlier draft"
    assert "sample-model" in ui.js("document.querySelector('#ag-draft-source').textContent")
    assert ui.js("document.querySelector('#ag-reply').value") == draft


def check_downloads(ui):
    """Different roles retain different GGUFs even when the active model changes."""
    ui.by_text("Done")
    first, second = "a" * 64, "b" * 64
    files = {
        uid: {
            "id": uid,
            "file": label + ".gguf",
            "size": 600 << 20,
            "kind": "chat",
            "category": "gguf",
            "repo": "Local library",
        }
        for uid, label in [(first, "Summit"), (second, "Brook")]
    }
    nav = "#sidebar [data-screen=agents]"

    def review():
        ui.click("#ag-generate")
        ui.wait(
            "document.querySelector('#dialog[open] #dialogtitle')?.textContent==='Run local models?'"
        )
        return ui.js("document.querySelector('#dialogbody pre').textContent")

    def delayed(ids, strategy, release, prompt, report, cancelled):
        report(0.2, "Loading test model")
        until = time.monotonic() + 6
        while not cancelled() and time.monotonic() < until:
            time.sleep(0.02)
        return {"answers": [{"id": ids[0], "text": "Late reply"}]}

    with (
        patch.object(
            ui.app.hub, "running", return_value={"id": first, "status": "tested"}
        ) as active,
        patch.object(ui.app.hub, "local_key", return_value="synthetic"),
        patch.object(ui.app.hub, "hardware", return_value={"llama_server": True}),
        patch.object(ui.app.hub, "catalog", return_value=[]),
        patch.object(ui.app.hub, "inventory", side_effect=lambda: list(files.values())),
        patch.object(
            ui.app.hub, "_installed", side_effect=lambda uid: (SimpleNamespace(**files[uid]), None)
        ),
        patch.object(models, "_memory", return_value=(8 << 30, 6 << 30)),
        patch.object(generation, "generate", return_value={"text": "Active reply"}) as direct,
        patch.object(
            ui.app.committee,
            "run",
            return_value={"answers": [{"id": first, "text": "Temporary reply", "truncated": True}]},
        ) as temporary,
    ):
        select_provider(ui, "llama")
        select_model(ui, first)
        assert ui.js("document.querySelectorAll('#ag-model option').length") == 2
        assert ui.js(
            "document.querySelector('#ag-model').selectedOptions[0].textContent.includes('Active')"
        )
        assert ui.js(
            "document.querySelector('.ag-model-info').textContent.includes('Local library')"
        )
        ui.click("#dialogactions .primary")
        ui.write("#ag-task", "Plan a hike.")
        assert not direct.called and not temporary.called
        ui.js("document.querySelector('#ag-generate').focus()")
        ui.click("#ag-generate")
        ui.wait("document.querySelector('#ag-reply')?.value==='Active reply'")
        assert ui.js("document.activeElement.id === 'ag-generate'")
        assert direct.call_count == 1 and direct.call_args.args[0]["provider"] == "llama"
        assert not temporary.called

        ui.click(".ag-orb.ag-c1")
        select_provider(ui, "llama")
        select_model(ui, second)
        ui.click("#dialogactions .primary")
        ui.write("#ag-task", "Review the map.")
        assert "Review the map." in review()
        assert ui.js(
            "document.querySelector('#dialogbody').textContent.includes('stop your current')"
        )
        ui.click("#dialogactions .secondary")
        assert not temporary.called
        assert ui.js("document.querySelector('#ag-task').value") == "Review the map."

        # The first assignment still points at Summit when Brook is active.
        active.return_value = {"id": second, "status": "tested"}
        ui.click("#privacy")
        ui.wait("document.querySelector('#privacyPage .keyrow')")
        ui.click(nav)
        ui.click(".ag-orb.ag-c0")
        assert ui.js("document.querySelector('#ag-choose').textContent.includes('Summit.gguf')")
        expected = ui.js("document.querySelector('.ag-prompt pre').textContent")
        assert review() == expected
        assert expected.count("Prefer routes with benches.") == 1
        assert "Plan a hike." in expected and "Review the map." not in expected
        assert not temporary.called
        ui.click("#dialogactions .primary")
        ui.wait("document.querySelector('#ag-reply')?.value==='Temporary reply'")
        assert temporary.call_args.args[:4] == ([first], "parallel", second, expected)
        assert temporary.call_count == direct.call_count == 1

        active.return_value = None
        temporary.side_effect = delayed
        assert review() == expected
        ui.click("#dialogactions .primary")
        ui.wait("document.querySelector('#ag-progress')?.textContent==='Loading test model'")
        ui.click("#ag-generate")
        ui.wait("document.querySelector('.ag-topline').textContent.includes('Stopped')")
        assert ui.js("document.querySelector('#ag-reply').value") == "Temporary reply"
        ui.click("#sidebar [data-screen=usage]")
        ui.wait("document.querySelectorAll('.us-event').length===3")
        assert ui.js("document.querySelector('#usage').textContent.includes('Cancelled')")
        assert ui.js("document.querySelector('#usage').textContent.includes('Summit.gguf')")

        ui.click(nav)
        ui.click(".ag-orb.ag-c1")
        with patch.dict(files[second], size=20 << 30):
            ui.click("#ag-generate")
            ui.wait(
                "document.querySelector('#dialog[open] #dialogtitle')?.textContent.includes('exceed')"
            )
            ui.click("#dialogactions .primary")
        assert ui.js("document.querySelector('#ag-task').value") == "Review the map."
        assert ui.js("document.querySelector('#ag-choose').textContent.includes('Brook.gguf')")
        assert temporary.call_count == 2 and direct.call_count == 1

        # If a selected file disappears, show the old assignment and require an explicit replacement.
        files.pop(second)
        ui.click("#ag-generate")
        ui.wait("document.querySelector('#ag-choose').textContent.includes('Unavailable')")
        assert ui.js("document.querySelector('#ag-generate').disabled")
        ui.click("#ag-choose")
        ui.wait("document.querySelector('#ag-model')")
        assert ui.js("document.querySelector('#ag-model').value") == ""
        assert ui.js("document.querySelector('#dialogactions .primary').disabled")
        select_model(ui, first)
        ui.click("#dialogactions .primary")
        assert ui.js("document.querySelector('#ag-task').value") == "Review the map."
        assert temporary.call_count == 2 and direct.call_count == 1


def exercise(ui, generate):
    if ui.js("!!document.querySelector('#rail [data-screen=chat]')"):
        ui.click("#rail [data-screen=chat]")
    nav = "#sidebar [data-screen=agents]"
    ui.click(nav)
    ui.wait("document.querySelectorAll('.ag-orb').length===5")
    ui.check_size()
    ui.capture("agents-map")
    ui.click("#ag-canvas")
    ui.wait("document.querySelectorAll('.ag-card').length===5")
    first_x = "document.querySelector('.ag-card').style.getPropertyValue('--ag-x')"
    previous = ui.js(first_x)
    # The release coordinates still matter when there was no move frame.
    for send_move in (True, False):
        drag(ui, ".ag-card", QPoint(52, 29), send_move=send_move)
        ui.wait(f"{first_x} !== {json.dumps(previous)}")
        assert not ui.js("!!document.querySelector('.ag-inspector')")
        ui.click("#ag-arrange")
        assert ui.js(first_x) == previous
    ui.js(
        "document.querySelector('.ag-card').dispatchEvent("
        "new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}))"
    )
    assert ui.js(first_x) != previous
    transform = "document.querySelector('.ag-plane').style.transform"
    before = ui.js(transform)
    ui.js(
        "document.querySelector('.ag-stage').dispatchEvent("
        "new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true}))"
    )
    assert ui.js(transform) != before
    ui.click("#ag-percent")
    assert ui.js("document.querySelector('#ag-percent').textContent") == "100%"
    ui.click("#ag-plus")
    assert ui.js("document.querySelector('#ag-percent').textContent") == "120%"
    ui.click("#ag-fit")
    ui.click(".ag-card")
    ui.write("#ag-task", "Plan a short walk.")
    assert ui.js("document.querySelector('#ag-generate').disabled")
    ui.click("#sidebar [data-screen=instructions]")
    ui.wait("document.querySelector('#instructions-text')")
    ui.write("#instructions-text", "Prefer routes with benches.")
    assert ui.js("document.querySelector('#instructions-cloud').checked")
    ui.click("#instructions-cloud")
    ui.click("#instructions-save")
    ui.wait("document.querySelector('#instructions .chip')?.textContent==='Local only'")
    assert ui.js("document.querySelector('#instructions-enabled').checked")
    ui.click(nav)
    ui.wait("document.querySelector('#ag-choose')")
    check_managed_limit(ui, nav)
    select_provider(ui, "openai")
    assert ui.js("document.querySelector('#dialogactions .primary').disabled")
    ui.click("#dialogactions .secondary")
    select_provider(ui, "ollama")
    ui.by_text("Scan local models")
    ui.wait("document.querySelector('#dialogbody .effort-slider')?.disabled")
    ui.click("#dialogactions .primary")
    local_preview = ui.js("document.querySelector('.ag-prompt pre').textContent")
    ui.click("#ag-generate")
    ui.wait("document.querySelector('#ag-reply')?.value.startsWith('Walk')")
    assert generate.call_count == 1
    request = generate.call_args.args[0]
    assert request["provider"] == "ollama" and request["model"] == "sample-model"
    assert request["prompt"] == local_preview
    assert request["prompt"].count("Prefer routes with benches.") == 1
    assert "Role: Planner\n" in request["prompt"]
    assert request["prompt"].endswith("\nTask:\nPlan a short walk.")
    assert not ui.js("!!document.querySelector('#agents b')")
    ui.window.activateWindow()
    ui.window.setFocus()
    ui.js("document.querySelector('#ag-generate').focus()")
    QTest.keyClick(ui.window.focusProxy(), Qt.Key_Backtab, Qt.ShiftModifier)
    ui.wait("document.activeElement.id === 'ag-read'")
    QTest.keyClick(ui.window.focusProxy(), Qt.Key_Return)
    ui.wait("document.activeElement.id === 'ag-reply'")
    ui.capture("agents-profile")
    check_draft_actions(ui, nav)
    check_draft_identity(ui)
    assert generate.call_count == 1
    ui.js("document.querySelector('#ag-reply').setSelectionRange(0,4)")
    ui.click("#ag-handoff")
    assert ui.js("document.querySelector('#ag-handoff-text').value") == "Walk"
    ui.write("#ag-handoff-text", "Walk to the park.")
    ui.click("#dialogactions .primary")
    assert ui.js("document.querySelector('#ag-task').value") == "Walk to the park."
    assert generate.call_count == 1
    assert ui.js("document.querySelectorAll('.ag-links path').length") == 2
    ui.click("button[aria-label='Close profile']")
    ui.capture("agents-canvas")
    ui.click("#ag-map")
    ui.capture("agents-linked")
    ui.click(".ag-orb.ag-c1")
    ui.click("button[aria-label='Edit connections']")
    ui.click("#dialogbody input[type=checkbox]")
    ui.click("#dialogactions .primary")
    assert ui.js("document.querySelectorAll('.ag-links path').length") == 4
    assert generate.call_count == 1

    # Changing privacy never sends the waiting prompt. The exact handoff must be reviewed first.
    ui.app.dispatch("privacy", {"cloud": True})
    ui.app.dispatch("key", {"provider": "openai", "key": "synthetic-session-value"})
    ui.app.dispatch("cloud-model-add", {"provider": "openai", "model": "gpt-4-sample"})
    ui.click("#privacy")
    ui.wait("document.querySelector('#privacyPage .keyrow')")
    ui.click(nav)
    select_provider(ui, "openai")
    select_model(ui, "gpt-4-sample")
    assert ui.js("document.querySelector('#dialogbody .effort-slider').disabled")
    select_model(ui, "gpt-5-mini")
    assert not ui.js("document.querySelector('#dialogbody .effort-slider').disabled")
    ui.write("#dialogbody .effort-slider", "3")
    assert ui.js("document.querySelector('#dialogbody .effort-current').textContent") == "High"
    assert ui.js("document.querySelector('#dialogbody').textContent.includes('Manage models')")
    ui.capture("agents-model")
    ui.click("#dialogactions .primary")
    ui.click("#ag-choose")
    assert ui.js("document.querySelector('#dialogbody .effort-current').textContent") == "High"
    ui.click("#dialogactions .secondary")
    ui.js("document.querySelector('#ag-generate').focus()")
    ui.click("#ag-generate")
    ui.wait("document.querySelector('#dialogtitle').textContent==='Send to cloud?'")
    review = ui.js("document.querySelector('#dialogbody pre').textContent")
    assert ui.js("document.querySelector('#dialogbody').textContent.includes('high effort')")
    assert ui.js("document.querySelector('.ag-prompt pre').textContent") == review
    assert "benches" not in review
    assert review.startswith("Role: Analyst\n") and review.endswith("\nTask:\nWalk to the park.")
    assert "short walk" not in review and "river" not in review
    ui.click("#dialogactions .secondary")
    ui.wait("document.activeElement.id === 'ag-generate' && !document.querySelector('#ag-partial')")
    assert generate.call_count == 1
    generate.return_value = {"text": "Review the <b>weather</b> first."}
    ui.click("#sidebar [data-screen=instructions]")
    ui.wait("document.querySelector('#instructions-cloud')")
    ui.click("#instructions-cloud")
    ui.click("#instructions-save")
    ui.wait("document.querySelector('#instructions .chip')?.textContent==='All models'")
    ui.click(nav)
    ui.wait("document.querySelector('#ag-choose')")
    ui.click("#ag-generate")
    review = ui.js("document.querySelector('#dialogbody pre').textContent")
    assert review.count("Prefer routes with benches.") == 1
    assert ui.js("document.querySelector('.ag-prompt pre').textContent") == review
    ui.click("#dialogactions .primary")
    ui.wait("document.querySelector('#ag-reply')")
    assert generate.call_count == 2
    assert ui.js("document.querySelector('#ag-reply').value.includes('<b>weather</b>')")
    assert not ui.js("!!document.querySelector('#agents .notice.truncated')")
    assert not ui.js("!!document.querySelector('#agents b')")
    request = generate.call_args.args[0]
    assert request["provider"] == "openai"
    assert request["model"] == "gpt-5-mini"
    assert request["options"]["effort"] == "high"
    assert generate.call_args.kwargs["api_key"] == "synthetic-session-value"
    assert request["prompt"] == review and not request.get("history")
    ui.click("#ag-generate")
    ui.wait("document.querySelector('#dialog')?.open")
    ui.click("#dialogactions .secondary")
    assert generate.call_count == 2

    # A local generation can be cancelled. A stale result must not replace a prior draft.
    def delayed(*args, cancelled, **kwargs):
        end = time.monotonic() + 4
        while not cancelled() and time.monotonic() < end:
            time.sleep(0.02)
        return {"text": "Late result"}

    generate.side_effect = delayed
    ui.click(".ag-orb.ag-c0")
    ui.js("document.querySelector('#ag-generate').focus()")
    ui.click("#ag-generate")
    ui.wait("document.querySelector('#ag-partial')")
    ui.click("#ag-generate")
    ui.wait("document.querySelector('.ag-topline').textContent.includes('Stopped')")
    assert ui.js("document.querySelector('#ag-reply').value.startsWith('Walk')")
    assert ui.js("document.activeElement.id === 'ag-generate'")
    generate.side_effect = None
    generate.return_value = {"text": ""}
    ui.click("#ag-generate")
    ui.wait("document.querySelector('.ag-error')")
    ui.write("#ag-task", "Plan the return walk.")
    ui.wait("document.querySelector('.ag-topline').textContent.includes('Task ready')")
    assert not ui.js("!!document.querySelector('.ag-error')")
    assert ui.js("document.querySelector('#ag-reply').value.startsWith('Walk')")
    check_draft_focus(ui)
    ui.click("#ag-space")
    ui.by_text("New workspace")
    ui.write("#dialogbody input[type=text]", "Weekend")
    ui.click("#dialogactions .primary")
    ui.wait("document.querySelector('.ag-empty')")
    ui.click("#ag-add")
    ui.write("#dialogbody input[type=text]", "Editor")
    ui.write("#dialogbody textarea", "Check spelling.")
    ui.click(".ag-swatch.ag-c3")
    ui.click("#dialogactions .primary")
    ui.wait("document.querySelector('.ag-orb.ag-c3')")
    ui.click("button[aria-label='Edit agent']")
    ui.write("#dialogbody input[type=text]", "Copy editor")
    ui.click("#dialogactions .primary")
    ui.wait("document.querySelector('.ag-topline').textContent.includes('Copy editor')")
    ui.click("button[aria-label='Edit agent']")
    ui.click("button[aria-label='Delete agent']")
    ui.click("#dialogactions .danger")
    ui.wait("document.querySelector('.ag-empty')")
    ui.click("#ag-space")
    ui.click(".ag-pick")
    ui.wait("document.querySelectorAll('.ag-orb').length===5")
    ui.window.resize(720, 580)
    QTest.qWait(200)
    ui.check_size()
    ui.capture("agents-small")
    ui.click(".ag-orb")
    ui.check_size()
    ui.capture("agents-small-profile")
    ui.click("#privacy")
    ui.by_text("Clear session")
    ui.click("#dialogactions .danger")
    ui.wait("document.querySelector('#privacy').textContent.includes('Local only')")
    ui.click(nav)
    ui.click(".ag-orb")
    assert ui.js("document.querySelector('#ag-task').value") == ""
    assert not ui.js("!!document.querySelector('#ag-reply')")
    ui.click("#ag-space")
    assert ui.js("document.querySelectorAll('.ag-pick').length") == 1
    assert not ui.app.keys


def check_stale_library(ui):
    """A pre-clear inventory must not revive the stopped model in Assistant."""
    running = {"id": "d" * 64, "model": "aether-local", "port": 12346, "status": "tested"}

    def check_stopped():
        ui.click("#topmodel")
        ui.wait("document.querySelector('#dialog[open] input[data-picker=llama]')")
        assert ui.js("document.querySelector('#dialog input[data-picker=llama]').disabled"), (
            "A stale library response reactivated the stopped model"
        )
        ui.click("#close")

    with hold_reply(ui, "library") as pending:
        with patch.object(ui.app.hub, "running", return_value=running):
            # Observe the original navigation promise even after leaving the library.
            ui.js("""{
                window.libraryDone = false;
                document.querySelector('#sidebar [data-screen=library]').onclick()
                    .finally(() => window.libraryDone = true);
            }""")
            ui.wait_event(pending)
        ui.click("#privacy")
        ui.by_text("Clear session")
        ui.js("window.previousPrivacy = document.querySelector('#privacyPage .switch')")
        ui.click("#dialogactions .danger")
        ui.wait(
            "!window.previousPrivacy.isConnected && document.querySelector('#privacyPage .switch')"
        )
        ui.click("#sidebar [data-screen=chat]")
        check_stopped()

    ui.wait("window.libraryDone")
    check_stopped()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    with (
        patch.object(generation, "discover", return_value=["sample-model", "sample-two"]),
        patch.object(
            generation,
            "generate",
            return_value={
                "text": "Walk along the river to the park. Allow ten minutes for the return trip."
            },
        ) as gen,
        desktop_case(capture_dir=args.capture) as ui,
    ):
        exercise(ui, gen)
        check_downloads(ui)
        check_stale_library(ui)
    print("Agents desktop checks passed.")


if __name__ == "__main__":
    main()

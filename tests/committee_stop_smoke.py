"""Cancel a synthetic cloud round with more participants than worker slots."""

from threading import Event
from unittest.mock import patch

from aether import generation
from tests.desktop_case import desktop_case
from tests.market_smoke import dialog


def exercise(ui):
    ui.app.dispatch("privacy", {"cloud": True})
    for provider in ("openai", "anthropic", "gemini"):
        ui.app.dispatch("key", {"provider": provider, "key": "synthetic"})
    if ui.js("!!document.querySelector('#rail')"):
        ui.click("#rail [data-screen=chat]")
    ui.click("#privacy")
    ui.wait("document.querySelector('.switch.enabled')", 12)
    ui.click("#sidebar [data-screen=committee]")
    ui.wait("document.querySelectorAll('.cm-chip').length===3", 20)
    ui.click("#cm-select")
    ui.by_text("Select all")
    ui.by_text("Done")
    ui.wait("document.querySelectorAll('.cm-chip').length > 4", 12)
    members = ui.js("document.querySelectorAll('.cm-chip').length")
    ui.write("#cm-prompt", "Compare the proposed routes.")
    ui.click("#cm-start")
    dialog(ui, "Send to cloud?")

    active, finish = Event(), Event()
    dispatch = ui.app.dispatch
    started = []
    releases = []

    def hold(*args, **kwargs):
        started.append(True)
        if len(started) == 4:
            active.set()
        assert finish.wait(45)
        return {"text": "Late response"}

    def count(action, payload):
        result = dispatch(action, payload)
        if action == "cloud-release":
            releases.append(len(payload["approvals"]))
        return result

    with (
        patch.object(generation, "generate", side_effect=hold),
        patch.object(ui.app, "dispatch", side_effect=count),
    ):
        try:
            ui.click("#dialogactions .primary")
            ui.wait_event(active, 25)
            assert len(ui.app.reviews._grants) == members - 4
            ui.click("#cm-stop")
            ui.wait("document.querySelector('#cm-stop')?.disabled")
        finally:
            finish.set()
        ui.wait("!document.querySelector('#cm-budget').disabled", 20)
    assert len(started) == 4
    assert not ui.app.reviews._grants
    assert releases.count(members) == 1


if __name__ == "__main__":
    with (
        desktop_case() as session,
        patch.object(generation, "generate", side_effect=AssertionError("Unexpected model call")),
    ):
        exercise(session)
    print("Stopping a Committee batch released queued approvals exactly once.")

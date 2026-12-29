"""A delayed planner approval must still belong to its original view before use."""

from threading import Event
from unittest.mock import patch

from aether import generation
from tests.desktop_case import desktop_case
from tests.instructions_smoke import choose


def interrupted(ui, scenario):
    ui.click("#sidebar [data-screen=today]")
    ui.click("#rail [data-screen=meals]")
    ui.by_text("Plan with AI")
    choose(ui, "#draft-provider", "openai")
    ui.click("#draft-go")
    ui.wait("document.querySelector('.sharing-review')")
    issued, resume, released = Event(), Event(), Event()
    original = ui.app.dispatch

    def dispatch(action, data):
        if scenario == "submit_error" and action == "generate":
            raise ValueError("Synthetic submission failure")
        result = original(action, data)
        if action == "cloud-approve":
            issued.set()
            assert resume.wait(20)
        if action == "cloud-release":
            released.set()
        return result

    with patch.object(ui.app, "dispatch", side_effect=dispatch):
        try:
            ui.by_text("Send once")
            ui.wait_event(issued)
            assert len(ui.app.reviews._grants) == 1
            if scenario != "submit_error":
                ui.click("#sidebar [data-screen=chat]")
                ui.wait("document.body.dataset.page==='chat'")
                if scenario == "new_dialog":
                    ui.click("#topmodel")
                    ui.wait("document.querySelector('#dialog[open] .choice')")
                else:
                    ui.click("#sidebar [data-screen=today]")
                    ui.click("#rail [data-screen=meals]")
                    ui.wait(
                        "document.body.dataset.page==='meals' && document.querySelector('.meal-week')"
                    )
        finally:
            resume.set()
        ui.wait_event(released)
        assert not ui.app.reviews._grants
        if scenario == "new_dialog":
            assert ui.js("document.querySelector('#dialogtitle').textContent") == "Select model"
        elif scenario == "submit_error":
            ui.wait(
                "document.querySelector('#dialog-status').textContent.includes('Synthetic submission failure')"
            )
        else:
            assert not ui.js("document.querySelector('#dialog').open")
        if scenario != "return_to_meals":
            ui.click("#close")


def main():
    with desktop_case() as ui, patch.object(generation, "generate") as send:
        ui.app.dispatch("privacy", {"cloud": True})
        ui.app.dispatch("key", {"provider": "openai", "key": "synthetic"})
        ui.click("#privacy")
        ui.wait("document.querySelector('#privacyPage .keyrow')")
        for scenario in ("new_dialog", "return_to_meals", "submit_error"):
            interrupted(ui, scenario)
            send.assert_not_called()
        assert not ui.app.planner.snapshot()["entries"]
    print("Planner drops stale and unused approvals without sending or replacing a later view.")


if __name__ == "__main__":
    main()

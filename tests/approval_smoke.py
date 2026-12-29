"""Desktop permission lifetime checks, with no external data or provider calls."""

from threading import Event
from unittest.mock import patch

from aether import generation, headlines, market
from tests.committee_rounds_smoke import save_budget
from tests.desktop_case import desktop_case
from tests.market_smoke import NAV, dialog, select


def connect_test_provider(ui):
    ui.app.dispatch("privacy", {"cloud": True})
    ui.app.dispatch("key", {"provider": "openai", "key": "synthetic"})
    if ui.js("!!document.querySelector('#rail')"):
        ui.click("#rail [data-screen=chat]")
    ui.click("#privacy")
    ui.wait("document.querySelector('.switch.enabled')", 12)


def market_stop(ui):
    model = ui.app.providers["openai"]["modes"]["chat"][0]
    ui.click(NAV)
    ui.wait("document.querySelector('#mr-assign')", 15)
    ui.click("#mr-assign")
    dialog(ui, "Assign desk models")
    select(ui, ".desk-model", "openai/" + model)
    ui.click("#dialogactions .primary")
    select(ui, "#mr-audience", "Chief")
    ui.write("#mr-question", "Practice BTC")
    ui.click("#mr-review")
    dialog(ui, "Review research plan")
    select(ui, "#mr-source", "demo")
    if not ui.js("document.querySelector('#mr-each').checked"):
        ui.click("#mr-each")
    ui.click("#mr-approve")
    dialog(ui, "Send to cloud?")

    def stop():
        ui.click("#mr-stop")
        ui.wait("document.querySelector('#mr-stop').hidden")

    interrupt_approval(ui, stop)


def interrupt_approval(ui, stop):
    issued, resume, released = Event(), Event(), Event()
    dispatch = ui.app.dispatch

    def delayed(action, payload):
        result = dispatch(action, payload)
        if action == "cloud-approve":
            issued.set()
            assert resume.wait(20)
        elif action == "cloud-release":
            released.set()
        return result

    with patch.object(ui.app, "dispatch", side_effect=delayed):
        try:
            ui.click("#dialogactions .primary")
            ui.wait_event(issued, 12)
            assert len(ui.app.reviews._grants) == 1
            stop()
        finally:
            resume.set()
        ui.wait_event(released, 12)
    assert not ui.app.reviews._grants


def committee_stop(ui):
    ui.click("#sidebar [data-screen=committee]")
    ui.wait("document.querySelector('#cm-budget')", 15)
    save_budget(ui, "1.00", "1")
    ui.write("#cm-prompt", "Review text")
    ui.click("#cm-start")
    dialog(ui, "Review round budget")
    ui.click("#dialogactions .primary")
    dialog(ui, "Send to cloud?")

    def stop():
        assert ui.js("document.querySelector('#cm-budget').disabled")
        ui.by_text("Stop")
        ui.wait(
            "document.querySelector('#cm-start') && !document.querySelector('#cm-budget').disabled"
        )

    interrupt_approval(ui, stop)


def failed_submission(ui):
    ui.click("#sidebar [data-screen=chat]")
    ui.click("#new")
    ui.click("#topmodel")
    ui.click('#dialog input[aria-label="OpenAI"]')
    ui.click("#dialogactions .primary")
    ui.write("#prompt", "Synthetic text")
    ui.click("#send")
    dialog(ui, "Send to cloud?")
    dispatch = ui.app.dispatch

    def failed(action, payload):
        if action == "generate":
            raise ValueError("Simulated submission failure")
        return dispatch(action, payload)

    with patch.object(ui.app, "dispatch", side_effect=failed):
        ui.click("#dialogactions .primary")
        ui.wait(
            "document.querySelector('#messages .bad')?.innerText.includes('Simulated submission failure')",
            12,
        )
    assert not ui.app.reviews._grants


def chat_context_changed(ui):
    """Moving away and back cannot reauthorize a discarded one-turn reference."""
    ui.click("#sessions .current .session-move")
    ui.click("#dialogactions button:first-child")
    ui.write("#dialogbody input", "Trail map")
    ui.write("#dialogbody textarea", "Synthetic local map reference")
    ui.by_text("Create & move")
    assigned = "document.querySelector('#sessions .current .chat-project')"
    ui.wait(assigned + "?.textContent==='Trail map'")
    project = ui.app.dispatch("projects", {})["projects"][0]["id"]

    def move_back():
        for destination in ("", project):
            ui.click("#sessions .current .session-move")
            select(ui, "#dialogbody select", destination)
            ui.by_text("Move chat")
            ui.wait("!document.querySelector('#dialog').open")
            ui.wait(assigned + "?.textContent==='Trail map'" if destination else "!" + assigned)

    def remove_reference():
        ui.click('#project-context button[title="Remove references"]')

    for change in (move_back, remove_reference):
        ui.write("#prompt", "Keep this message unsent")
        ui.click("#project-picker")
        ui.click(".reference-choice input")
        ui.click("#dialogbody .row input")
        ui.by_text("Apply once")
        ui.click("#send")
        dialog(ui, "Send to cloud?")
        assert "Synthetic local map reference" in ui.js(
            "document.querySelector('#dialogbody').textContent"
        )
        interrupt_approval(ui, change)
        ui.wait("!document.querySelector('#send').disabled")
        assert ui.js("document.querySelector('#prompt').value") == "Keep this message unsent"
        assert "No references" in ui.js("document.querySelector('#project-context').textContent")
        assert ui.js("document.querySelectorAll('#messages .turn').length") == 1


def main():
    with (
        desktop_case() as ui,
        patch.object(market, "fetch", side_effect=AssertionError("unexpected feed")) as feed,
        patch.object(
            headlines, "read_headlines", side_effect=AssertionError("unexpected news")
        ) as news,
        patch.object(generation, "generate", return_value={"text": "Test answer"}) as model,
    ):
        connect_test_provider(ui)
        market_stop(ui)
        committee_stop(ui)
        failed_submission(ui)
        chat_context_changed(ui)
        assert not feed.called and not news.called and not model.called
    print("Market, Committee and Chat released unused approvals after cancellation or changes.")


if __name__ == "__main__":
    main()

"""Edits to exact role prompts and chart discussions persist. Fictional data only."""

import time
from unittest.mock import patch

from aether import generation, headlines, market
from tests.desktop_case import desktop_case
from tests.market_smoke import NAV, dialog, select

ADDRESS = "sample.person@example.test"
OTHER = "second.person@example.test"
START = "Start six-role discussion?"
SEND = "Send to cloud?"


def exercise(ui):
    click, wait, js, write = ui.click, ui.wait, ui.js, ui.write
    requests = []

    def reply(request, **kwargs):
        requests.append(request)
        return {"text": "Synthetic reply."}

    def body():
        return js("document.querySelector('#dialogbody').textContent")

    def hidden(*addresses):
        text = body()
        assert "[Email]" in text
        assert not any(address in text for address in addresses), text

    def redact():
        ui.by_text("Check sensitive data")
        assert js("document.querySelector('#dialogactions .primary').disabled")
        ui.by_text("Apply redactions")

    def accept():
        click("#dialogactions .primary")

    def assign(button, model):
        click(button)
        dialog(ui, "Assign desk models")
        select(ui, ".desk-model", model)
        accept()

    def sent(count):
        deadline = time.monotonic() + 10
        while len(requests) < count and time.monotonic() < deadline:
            js("1")
            time.sleep(0.02)
        assert len(requests) == count

    with (
        patch.object(ui.app.hub, "inventory", return_value=[]),
        patch.object(ui.app.hub, "hardware", return_value={"llama_server": False}),
        patch.object(ui.app.hub, "catalog", return_value=[]),
        patch.object(generation, "discover", return_value=["Local-test"]),
        patch.object(generation, "generate", side_effect=reply),
        patch.object(market, "fetch") as feed,
        patch.object(headlines, "read_headlines") as news,
        patch.dict(ui.app.keys, {}),
    ):
        ui.app.dispatch("privacy", {"cloud": True})
        ui.app.keys.update(openai="simulated", anthropic="simulated")
        first = "openai/" + ui.app.providers["openai"]["modes"]["chat"][0]
        second = "anthropic/" + ui.app.providers["anthropic"]["modes"]["chat"][0]

        # Research team, reviewing the exact prompt before each cloud call.
        click(NAV)
        wait("document.querySelector('#mr-question')")
        write("#mr-question", f"Run a practice check of SOL. Contact {ADDRESS}.")
        assign("#mr-assign", first)
        click("#mr-review")
        dialog(ui, "Review research plan")
        click("#mr-each")
        click("#mr-approve")
        dialog(ui, SEND)
        assert ADDRESS in body()
        redact()
        accept()
        sent(1)
        dialog(ui, SEND)
        assert "You are the News" in body()
        hidden(ADDRESS)
        click("#close")
        wait("document.querySelector('#mr-stop').hidden")
        assert ADDRESS not in js("document.querySelector('#mr-question').value")
        assign("#mr-assign", second)
        click("#mr-review")
        dialog(ui, "Review research plan")
        hidden(ADDRESS)
        assert not js("document.querySelector('#mr-share').checked")
        click("#close")
        assert len(requests) == 1 and ADDRESS not in requests[0]["prompt"]

        # Chart discussion. The question and the pasted notes both hold an address.
        click("#mk-explore")
        wait("document.querySelector('.mk-extra summary')")
        click(".mk-extra summary")
        wait("document.querySelectorAll('.mk-candle').length===90")
        write("#mk-headlines", f"Fictional note from {OTHER}")
        write("#desk-question", f"Should {ADDRESS} wait?")
        click("#desk-start")
        dialog(ui, START)
        assert ADDRESS in body() and OTHER in body()
        # Redact in the exact preview instead, then cancel to change the team.
        accept()
        dialog(ui, SEND)
        redact()
        hidden(ADDRESS, OTHER)
        click("#close")
        wait("!document.querySelector('#desk-start').disabled")
        assert len(requests) == 1
        assign("#desk-assign", second)
        click("#desk-start")
        dialog(ui, START)
        hidden(ADDRESS, OTHER)
        accept()
        # Every role needs its own approval and starts from the redacted text.
        for count, role in enumerate(("Scout", "News"), 1):
            dialog(ui, SEND)
            wait(
                f"document.querySelector('#dialogbody').textContent.includes('You are the {role}')"
            )
            hidden(ADDRESS, OTHER)
            assert len(requests) == count
            accept()
            sent(count + 1)
        dialog(ui, SEND)
        click("#close")
        wait("!document.querySelector('#desk-start').disabled")
        assert len(requests) == 3
        assert all(r["provider"] == "anthropic" for r in requests[1:])
        assert all(ADDRESS not in r["prompt"] and OTHER not in r["prompt"] for r in requests)

        # Restoring the originals in the start review is still possible.
        click("#desk-start")
        dialog(ui, START)
        ui.by_text("Restore original")
        assert ADDRESS in body() and OTHER not in body()
        click("#close")

        # Clear session forgets the edits together with the drafts.
        click("#privacy")
        ui.by_text("Clear session")
        click("#dialogactions .danger")
        wait("!document.querySelector('#dialog').open")
        feed.assert_not_called()
        news.assert_not_called()


if __name__ == "__main__":
    with desktop_case() as ui:
        exercise(ui)
    print("Exact prompt and chart discussion redactions passed.")

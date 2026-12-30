"""Send earlier turns to cloud models only after an opt-in and an exact review."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest

from aether import generation
from tests.desktop_case import desktop_case

BUTTON = "document.querySelector('#cloud-context')"
# Qt does not return JavaScript arrays, so read them as JSON.
EARLIER = "JSON.stringify([...document.querySelectorAll('.shared-earlier')].map(x=>x.textContent))"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", type=Path)
    capture = parser.parse_args().capture
    replies, same = {}, []

    def generate(request, **_):
        name = request["provider"]
        replies[name] = replies.get(name, 0) + 1
        return {"text": same[0] if same else f"{name} answer {replies[name]}"}

    with (
        desktop_case(capture_dir=capture) as ui,
        patch.object(generation, "generate", side_effect=generate) as calls,
        patch.object(generation, "discover", return_value=["example-local"]),
    ):
        click, js, wait = ui.click, ui.js, ui.wait
        ui.app.dispatch("privacy", {"cloud": True})
        for provider in ("openai", "gemini"):
            ui.app.dispatch("key", {"provider": provider, "key": "example"})
        if js("!!document.querySelector('#rail')"):
            click("#rail [data-screen=chat]")
        click("#privacy")
        click("#new")
        assert js(BUTTON + ".hidden")
        click("#topmodel")
        click("dialog input[aria-label=OpenAI]")
        ui.by_text("Use model")

        def earlier():
            return json.loads(js(EARLIER))

        def review(text):
            ui.write("#prompt", text)
            click("#send")
            wait("document.querySelector('.sharing-review')")

        def finish(count):
            """Approve, then return the requests made for this message by provider."""
            before = calls.call_count
            ui.by_text("Send once")
            wait(f"document.querySelectorAll('#messages .prose').length === {count}", 10)
            wait("document.querySelector('#send').title !== 'Stop replies'")
            return {c.args[0]["provider"]: c.args[0] for c in calls.call_args_list[before:]}

        # Off by default. The user removes a private detail during the review.
        assert js(BUTTON + ".getAttribute('aria-pressed')") == "false"
        assert js("document.querySelector('#context').hidden")
        review("Plan a walk with Sam")
        assert not js("!!document.querySelector('.shared-history')")
        ui.by_text("Edit text")
        ui.write(".shared-text textarea", "Plan a walk with a friend")
        ui.by_text("Review edits")
        assert "earlier" not in finish(1)["openai"]
        review("How long should it take?")
        assert earlier() == []
        assert "Your chat history stays here" in js(
            "document.querySelector('.sharing-review').textContent"
        )
        assert "earlier" not in finish(2)["openai"]

        # Opt in. Each earlier message is visible before approval and cancel sends nothing.
        click("#cloud-context")
        assert js(BUTTON + ".getAttribute('aria-pressed')") == "true"
        assert "earlier message" in js("document.querySelector('#note').textContent")
        expected = [
            "Plan a walk with a friend",
            "openai answer 1",
            "How long should it take?",
            "openai answer 2",
        ]
        review("What should we pack?")
        assert earlier() == expected
        assert "Sam" not in js("document.querySelector('.sharing-review').textContent")
        ui.capture("cloud-context-review")
        count = calls.call_count
        ui.by_text("Cancel")
        wait("!document.querySelector('#dialog').open")
        assert calls.call_count == count and not ui.app.reviews._grants
        click("#send")
        wait("document.querySelector('.sharing-review')")
        shown = earlier()
        sent = finish(3)["openai"]
        assert [row["content"] for row in sent["earlier"]] == shown == expected
        assert [row["role"] for row in sent["earlier"]] == ["user", "assistant"] * 2
        assert sent["prompt"] == "What should we pack?"

        # A comparison never passes one model's replies to another.
        click("#compare")
        click("dialog .choice button")
        wait("document.querySelector('dialog input[aria-label=Ollama]').checked")
        click("dialog input[aria-label=Gemini]")
        click("#dialogactions .primary")
        assert not js("document.querySelector('#context').hidden")
        ui.window.resize(720, 580)
        QTest.qWait(170)
        ui.check_size()
        js("document.querySelector('#toast').style.visibility = 'hidden'")
        ui.capture("cloud-context-narrow")
        js("document.querySelector('#toast').style.visibility = ''")
        ui.window.resize(1380, 900)
        review("Any other ideas?")
        assert js("document.querySelectorAll('.sharing-review .shared-exact').length") == 2
        assert "No earlier messages" in js("document.querySelector('.sharing-review').textContent")
        assert earlier() == [*expected, "What should we pack?", "openai answer 3"]
        sent = finish(6)
        assert len(sent["openai"]["earlier"]) == 6
        assert "earlier" not in sent["gemini"]
        assert not sent["ollama"]["history"]

        # Identical earlier turns are still attributed to the model that wrote them.
        click("#new")
        click("#cloud-context")
        same.append("Yes")
        review("Is it warm?")
        finish(3)
        review("Is it dry?")
        groups = "[...document.querySelectorAll('.shared-history')].map(x=>x.innerText)"
        openai, gemini = json.loads(js(f"JSON.stringify({groups})"))
        assert "gpt-" in openai and "gemini-" not in openai
        assert "gemini-" in gemini and "gpt-" not in gemini
        finish(6)

        # The smallest floating width fits both context controls and Send.
        click("#quick-toggle")
        wait("document.body.classList.contains('quick-mini')")
        ui.window.resize(352, 380)
        wait("innerWidth === 352")
        ui.capture("cloud-context-mini")
        fits = "document.querySelector('.controls').scrollWidth<=document.querySelector('.controls').clientWidth"
        assert js(fits) and js("document.querySelector('#send').offsetWidth >= 38")
        ui.check_size()
        click("#quick-toggle")
        wait("!document.body.classList.contains('quick-mini') && innerWidth >= 720")
        ui.window.resize(1380, 900)

        # Off again, then off after changing chats or withdrawing cloud access.
        click("#cloud-context")
        review("One more")
        assert earlier() == []
        assert all(
            "earlier" not in request
            for provider, request in finish(9).items()
            if provider != "ollama"
        )
        for leave in ("#new", "#sessions .session-open"):
            click("#cloud-context")
            assert js(BUTTON + ".getAttribute('aria-pressed')") == "true"
            click(leave)
            wait(BUTTON + ".getAttribute('aria-pressed') === 'false'")
        click("#cloud-context")
        ui.app.reset_permissions()
        js("window.dispatchEvent(new Event('aether-expired'))")
        wait(BUTTON + ".hidden")
        assert js(BUTTON + ".getAttribute('aria-pressed')") == "false"


if __name__ == "__main__":
    main()
    print("Cloud context opt-in, exact review and default passed.")

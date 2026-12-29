"""Exercise stored answer attribution through the real Assistant with synthetic replies."""

import argparse
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest

from aether import generation
from tests.appearance_smoke import open_appearance, save
from tests.desktop_case import desktop_case


def reply(request, **_):
    if "unavailable" in request["prompt"]:
        raise generation.GenerationError("Unavailable for this test.")
    return {
        "text": {
            "ollama": "Check the trail distance, elevation gain and how much daylight you have. Set a turnaround time before you start.",
            "openai": "Pack a light rain layer, water, snacks and a map you can read offline.",
            "anthropic": "Look at the forecast for the summit as well as the trailhead. Plan a route back if conditions change.",
            "gemini": "Choose a trailhead with more than one route back. Check for closures before setting out.",
        }[request["provider"]]
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", type=Path)
    capture = parser.parse_args().capture
    with (
        desktop_case(capture_dir=capture) as ui,
        patch.object(generation, "generate", side_effect=reply),
        patch.object(generation, "discover", return_value=["qwen2.5:1.5b"]),
    ):
        ui.app.dispatch("privacy", {"cloud": True})
        for provider in ("openai", "anthropic", "gemini"):
            ui.app.dispatch("key", {"provider": provider, "key": "example"})
        if ui.js("!!document.querySelector('#rail')"):
            ui.click("#rail [data-screen=chat]")
        ui.click("#privacy")
        ui.click("#new")
        ui.write("#prompt", "Unsent first note")
        ui.click("#new")
        assert not ui.js("!!document.querySelector('#sessions .model-stack')")

        def send(text, count):
            ui.write("#prompt", text)
            ui.click("#send")
            ui.by_text("Send once")
            ui.wait(f"document.querySelectorAll('#messages .prose').length === {count}", 10)
            ui.wait("document.querySelector('#send').title !== 'Stop replies'")

        ui.click("#topmodel")
        ui.click("dialog input[aria-label=Gemini]")
        ui.by_text("Use model")
        send("Garden layout", 1)
        ui.wait("document.querySelector('#sessions .current .blue')")
        send("How much sun?", 2)
        assert ui.js("document.querySelectorAll('#sessions .current .model-mark').length") == 1
        ui.click("#sessions .current .model-stack")
        ui.wait("document.querySelector('#dialogbody').innerText.includes('2 replies')")
        ui.by_text("Done")

        ui.click("#new")
        ui.click("#compare")
        ui.click("dialog input[aria-label=Gemini]")
        ui.click("dialog .choice button")
        ui.wait("document.querySelector('dialog input[aria-label=Ollama]').checked")
        ui.click("dialog input[aria-label=Claude]")
        ui.click("dialog input[aria-label=OpenAI]")
        ui.by_text("Compare models")
        send("Plan a weekend hike", 3)
        ui.wait("document.querySelectorAll('#sessions .current .model-mark').length===3")
        assert ui.js("document.querySelectorAll('#sessions .model-mark').length") == 4
        ui.check_size()
        if capture:
            QTest.qWait(900)
            ui.capture("compare-stack")
        ui.click("#sessions .current .model-stack")
        ui.wait("document.querySelectorAll('#dialogbody .model-detail').length===3")
        names = ui.js("document.querySelector('#dialogbody').textContent")
        for word in ("OpenAI", "Claude", "Local", "Cloud", "qwen2.5:1.5b", "gpt-", "claude-"):
            assert word in names, names
        ui.by_text("Done")

        ui.click("#topmodel")
        ui.click("dialog input[aria-label=Gemini]")
        ui.by_text("Use model")
        ui.write("#prompt", "unavailable")
        ui.click("#send")
        ui.by_text("Send once")
        ui.wait("document.querySelector('#messages .bad')")
        assert ui.js("document.querySelectorAll('#sessions .current .model-mark').length") == 3
        assert not ui.js("!!document.querySelector('#sessions .current .blue')")
        send("What else?", 4)
        ui.wait("document.querySelector('#sessions .current .more')?.textContent==='+2'")
        ui.click("#sessions .current .model-stack")
        ui.wait("document.querySelectorAll('#dialogbody .model-detail').length===4")
        ui.by_text("Done")
        for width in (790, 1080, 1380):
            ui.window.resize(width, 700)
            QTest.qWait(140)
            ui.check_size()
            assert ui.js(
                "Array.from(document.querySelectorAll('.session-entry')).every(e => e.scrollWidth <= e.clientWidth + 1)"
            )
        ui.click("#sessions .current .delete")
        ui.click("#dialogactions .danger")
        ui.wait("document.querySelectorAll('#sessions .model-mark').length===1")

        ui.window.resize(1380, 960)
        # Default chat with a model switch should send only one request per message.
        ui.click("#new")
        ui.click("#topmodel")
        ui.click("dialog input[aria-label=Ollama]")
        ui.by_text("Use model")
        ui.write("#prompt", "Plan a weekend hike")
        ui.click("#send")
        ui.wait("document.querySelector('#sessions .current .violet')")
        ui.click("#topmodel")
        ui.click("dialog input[aria-label=Claude]")
        ui.by_text("Use model")
        send("How should I check the weather for a mountain hike?", 2)
        ui.click("#topmodel")
        ui.click("dialog input[aria-label=OpenAI]")
        ui.by_text("Use model")
        send("What should I bring on a short hike?", 3)
        ui.wait("document.querySelectorAll('#sessions .current .model-mark').length===3")
        assert ui.js("document.querySelectorAll('#messages .turn').length") == 3
        assert not ui.js("!!document.querySelector('#messages .multi')")
        assert ui.js(
            "document.querySelector('#sessions .current .model-stack').getAttribute('aria-label').includes('qwen2.5')"
        )
        if capture:
            QTest.qWait(1100)
            ui.capture("stacked-chat")
        ui.click("#sessions .current .model-stack")
        ui.wait("document.querySelectorAll('#dialogbody .model-detail').length===3")
        if capture:
            QTest.qWait(1100)
            ui.capture("chat-models")
        ui.by_text("Done")
        open_appearance(ui)
        ui.click("#modes [data-mode=light]")
        save(ui)
        ui.check_size()
        if capture:
            ui.wait("document.querySelector('#toast').hidden", 10)
            ui.capture("stacked-light")


if __name__ == "__main__":
    main()

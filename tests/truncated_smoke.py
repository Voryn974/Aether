"""Show the length limit notice in the real Assistant for every chat provider."""

import argparse
import io
import json
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest

from aether import generation, genio
from tests.desktop_case import desktop_case

TEXT = "Start at the lower trailhead and follow the stream until"
NOTICE = "#messages .turn:last-child .notice.truncated"
LOCAL = "sample-chat"


def envelope(call, limited):
    """The provider's own response for a complete reply or one that hit its limit."""
    if call.provider == "openai":
        return {
            "incomplete_details": {"reason": "max_output_tokens"} if limited else None,
            "output": [{"type": "message", "content": [{"type": "output_text", "text": TEXT}]}],
        }
    if call.provider == "anthropic":
        return {
            "stop_reason": "max_tokens" if limited else "end_turn",
            "content": [{"type": "text", "text": TEXT}],
        }
    if call.provider == "gemini":
        reason = "MAX_TOKENS" if limited else "STOP"
        return {"candidates": [{"finishReason": reason, "content": {"parts": [{"text": TEXT}]}}]}
    reason = "length" if limited else "stop"
    if call.provider == "ollama":
        events = [{"message": {"content": TEXT}, "done": True, "done_reason": reason}]
        raw = b"\n".join(json.dumps(e).encode() for e in events)
    else:
        events = [
            {"choices": [{"delta": {"content": TEXT}, "finish_reason": None}]},
            {"choices": [{"delta": {}, "finish_reason": reason}]},
        ]
        raw = b"".join(b"data: " + json.dumps(e).encode() + b"\n\n" for e in events)
        raw += b"data: [DONE]\n"
    return genio.read_chat(io.BytesIO(raw), 65536, call)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", type=Path)
    capture = parser.parse_args().capture

    def send(call, path, body=None, **_):
        if path == "/api/show":
            return {"model_info": {"general.architecture": "sample"}}
        return envelope(call, "cut off" in json.dumps(body))

    with (
        desktop_case(capture_dir=capture) as ui,
        patch.object(generation, "discover", return_value=[LOCAL]),
        patch.object(generation, "_list_chat", return_value=[LOCAL]),
        patch.object(generation, "_ollama_local", return_value=True),
        patch.object(genio.Call, "send", send),
        patch.object(ui.app.hub, "running", return_value={"id": LOCAL, "status": "tested"}),
        patch.object(ui.app.hub, "local_key", return_value="simulated"),
    ):
        ui.app.dispatch("privacy", {"cloud": True})
        cloud = {"openai": "OpenAI", "anthropic": "Claude", "gemini": "Gemini"}
        for provider in cloud:
            ui.app.dispatch("key", {"provider": provider, "key": "example"})
        if ui.js("!!document.querySelector('#rail')"):
            ui.click("#rail [data-screen=chat]")
        ui.click("#privacy")

        def ask(text, review, answers=1):
            count = ui.js("document.querySelectorAll('#messages .turn').length") or 0
            ui.write("#prompt", text)
            ui.click("#send")
            if review:
                ui.by_text("Send once")
            ui.wait(f"document.querySelectorAll('#messages .turn').length === {count + 1}", 10)
            ui.wait(
                "document.querySelector('#send').title !== 'Stop replies' && "
                f"document.querySelectorAll('#messages .turn:last-child .prose').length === {answers}",
                10,
            )

        names = {**cloud, "llama": "llama.cpp", "ollama": "Ollama", "lmstudio": "LM Studio"}
        for provider, name in names.items():
            ui.click("#new")
            ui.click("#topmodel")
            if provider in ("ollama", "lmstudio"):
                ui.click(f"dialog button[aria-label='Scan {name}']")
                ui.wait(f"document.querySelector('dialog input[aria-label=\"{name}\"]').checked")
            else:
                ui.click(f"dialog input[aria-label='{name}']")
            ui.by_text("Use model")
            ask("Plan a hike", provider in cloud)
            assert not ui.js(f"!!document.querySelector('{NOTICE}')"), name
            ask("Get cut off", provider in cloud)
            text = ui.js(f"document.querySelector('{NOTICE}').innerText")
            assert "incomplete" in text, name
            # Only downloaded models have an adjustable answer length.
            assert ("Context and answer length" in text) == (provider == "llama"), name
            status = ui.js("document.querySelector('#reply-status').textContent")
            assert status == "Reply cut off at the length limit.", (name, status)
            if capture:
                ui.wait("document.querySelector('#toast').hidden", 10)
                ui.capture("truncated-" + provider)

        ui.click("#new")
        ui.click("#compare")
        # LM Studio is still selected from the last round.
        for name in ("OpenAI", "Claude"):
            ui.click(f"dialog input[aria-label={name}]")
        ui.by_text("Compare models")
        ask("All cut off", True, answers=3)
        assert ui.js(f"document.querySelectorAll('{NOTICE}').length") == 3
        status = ui.js("document.querySelector('#reply-status').textContent")
        assert status == "3 of 3 replies ready. 3 cut off at the length limit.", status
        for width in (790, 1380):
            ui.window.resize(width, 800)
            QTest.qWait(140)
            ui.check_size()
        if capture:
            ui.capture("truncated-compare")


if __name__ == "__main__":
    main()

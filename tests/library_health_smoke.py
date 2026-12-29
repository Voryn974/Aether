"""Real Qt device controls with synthetic managed files and local timing calls."""

import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest

from aether import chat_check, models
from aether.genio import Call

from .desktop_case import desktop_case
from .instructions_smoke import choose
from .test_library_health import install, timing_reply
from .test_models import GIB


def main():
    loaded = None
    started = threading.Event()
    stopped = threading.Event()
    delayed = False

    def launch(uid, cancelled, progress):
        nonlocal loaded
        assert not loaded and not cancelled()
        progress(100)
        loaded = {"id": uid, "model": "aether-local", "status": "tested"}
        return loaded

    def unload():
        nonlocal loaded
        loaded = None

    def reply(call, path, body, **kwargs):
        assert call.provider == "llama"
        assert path == "/v1/chat/completions" and loaded is not None
        assert body["messages"] == [{"role": "user", "content": chat_check.PROMPT}]
        assert body["max_tokens"] == chat_check.MAX_TOKENS
        if delayed:
            started.set()
            until = time.monotonic() + 10
            while not call.cancelled() and time.monotonic() < until:
                time.sleep(0.02)
            if call.cancelled():
                stopped.set()
                call.check()
        time.sleep(0.04)
        return timing_reply()

    with (
        patch.object(models, "_memory", return_value=(16 * GIB, 10 * GIB)),
        patch.object(models, "cpu_capacity", return_value=2),
        patch.object(models, "_open", side_effect=AssertionError("No Hub calls")) as hub_call,
        patch.object(Call, "send", autospec=True, side_effect=reply) as local_call,
        desktop_case(
            capture_dir=Path(sys.argv[1]) if len(sys.argv) > 1 else None, isolated=True
        ) as ui,
    ):
        hub = ui.app.hub
        hardware = {**hub.hardware(), "llama_server": True}
        one = install(hub, "Example-1")
        two = install(hub, "Example-2")
        with (
            patch.object(hub, "hardware", return_value=hardware),
            patch.object(hub, "running", side_effect=lambda: loaded),
            patch.object(hub, "local_key", return_value="synthetic"),
            patch.object(hub, "start", side_effect=launch),
            patch.object(hub, "stop", side_effect=unload),
        ):
            if ui.js("!!document.querySelector('#rail')"):
                ui.click("#rail [data-screen=chat]")
            ui.click("#models")
            ui.wait("document.querySelector('#library').innerText.includes('Installed (2)')")
            ui.by_text("Hardware")
            ui.wait("document.querySelector('.resource-suggestions')")
            assert "8 GiB" in ui.js("document.querySelector('.library-summary').innerText")
            ui.check_size()
            if len(sys.argv) > 1:
                QTest.qWait(1600)
            ui.capture("devices")
            ui.window.resize(720, 580)
            QTest.qWait(120)
            ui.check_size()
            ui.capture("devices-compact")
            ui.window.resize(1380, 900)
            ui.by_text("Plan a committee")
            ui.wait("document.querySelector('#dialogbody').innerText.includes('simultaneous')")
            with patch.object(models, "cpu_capacity", return_value=1):
                ui.by_text("Check fit")
                ui.wait("document.querySelector('#dialogbody').innerText.includes('consecutive')")
            with patch.object(models, "_memory", return_value=(GIB, GIB)):
                ui.by_text("Check fit")
                ui.wait("document.querySelector('#dialogbody').innerText.includes('even one')")
            ui.by_text("Done")
            ui.by_text("Check chat speed")
            ui.wait("document.querySelector('[name=chatCheck]')")
            assert chat_check.PROMPT in ui.js("document.querySelector('#dialogbody').innerText")
            local_call.assert_not_called()
            ui.by_text("Cancel")
            assert loaded is None
            ui.by_text("Check chat speed")
            ui.by_text("Run chat check")
            ui.wait("document.querySelector('#dialog[open] .library-history')", 15)
            assert "tokens/s" in ui.js("document.querySelector('#dialogbody').textContent")
            assert "Private sample" not in ui.js("document.body.innerText")
            assert loaded is None
            ui.by_text("Check another")
            choose(ui, "[name=chatCheck]", two.id)
            ui.by_text("Run chat check")
            ui.wait("document.querySelectorAll('.library-history').length===2", 15)
            assert local_call.call_count == 2 and loaded is None
            if len(sys.argv) > 1:
                QTest.qWait(1500)
            ui.capture("chat-speed")
            ui.by_text("Done")
            delayed = True
            ui.by_text("Check chat speed")
            ui.by_text("Run chat check")
            ui.wait_event(started)
            ui.by_text("Hide")
            ui.by_text("View progress")
            ui.by_text("Cancel check")
            ui.wait_event(stopped)
            ui.wait("!document.querySelector('dialog[open]')", 15)
            assert loaded is None
            delayed = False
            launch(one.id, lambda: False, lambda _: None)
            ui.click("[title='Refresh hardware']")
            ui.wait("document.querySelector('.library-summary').innerText.includes('Unload model')")
            ui.by_text("Check chat speed")
            ui.by_text("Run chat check")
            ui.wait(
                "document.querySelector('#dialogbody').innerText.includes('Already loaded')", 15
            )
            ui.by_text("Done")
            assert loaded["id"] == one.id
            ui.by_text("Unload model")
            ui.by_text("Unload")
            ui.wait(
                "!document.querySelector('.library-summary').innerText.includes('Unload model')"
            )
            assert loaded is None
            ui.by_text("Installed (2)")
            ui.by_text("Review storage")
            ui.wait("document.querySelector('#dialogbody').innerText.includes('Unverified')")
            ui.by_text("Verify copies")
            ui.wait("document.querySelector('#dialogbody .chip.good')", 15)
            if len(sys.argv) > 1:
                QTest.qWait(1500)
            ui.capture("storage")
            ui.by_text("Show file")
            ui.wait("document.activeElement.matches('.card[data-model]')")
            assert hub._path(one).is_file() and hub._path(two).is_file()
            ui.click("[aria-label='Remove file']")
            ui.wait(
                "document.querySelector('#dialog[open] #dialogbody')?.innerText.includes('verified copies')"
            )
            ui.by_text("Cancel")
            assert hub._path(one).is_file()
            ui.click("[aria-label='Remove file']")
            ui.wait(
                "document.querySelector('#dialog[open] #dialogbody')?.innerText.includes('verified copies')"
            )
            peer = hub._path(two)
            moved = peer.rename(peer.with_suffix(".moved"))
            ui.by_text("Remove")
            ui.wait("document.querySelector('#toast').textContent.includes('Library changed')")
            assert hub._path(one).is_file() and not peer.exists()
            moved.rename(peer)
            ui.click("[aria-label='Remove file']")
            ui.wait(
                "document.querySelector('#dialog[open] #dialogtitle')?.innerText.includes('Remove model file')"
            )
            ui.by_text("Remove")
            ui.wait("document.querySelector('#library').innerText.includes('Installed (1)')")
            assert not hub._path(one).exists() and hub._path(two).is_file()
            hub_call.assert_not_called()


if __name__ == "__main__":
    main()
    print("Library health passed")

"""Choose a longer context and answer in the real desktop with a simulated runtime."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest

from aether import chat_limits, models
from aether.genio import Call

from .desktop_case import desktop_case, hold_reply
from .instructions_smoke import choose
from .test_chat_limits import TOKEN_BYTES, gguf
from .test_library_health import install
from .test_models import GIB


def main():
    loaded = None
    requests = []

    def reply(call, path, body, **kwargs):
        requests.append((body, kwargs))
        text = "x" * 33000 if len(requests) == 2 else "A longer reply."
        return {"choices": [{"message": {"content": text}}]}

    with (
        patch.object(models, "_memory", return_value=(16 * GIB, 10 * GIB)) as memory,
        patch.object(Call, "send", autospec=True, side_effect=reply),
        desktop_case(
            capture_dir=Path(sys.argv[1]) if len(sys.argv) > 1 else None, isolated=True
        ) as ui,
    ):
        hub = ui.app.hub
        item = install(hub, "Example-chat", gguf())
        plain = install(hub, "Plain-chat")
        hardware = {**hub.hardware(), "llama_server": True}

        def measure():
            ram, available = memory.return_value
            return {**hardware, "ram": ram, "available": available}

        def launch(uid, cancelled, progress):
            nonlocal loaded
            progress(100)
            entry, path = hub._installed(uid)
            limits = hub.chat_limits(entry, path)
            loaded = {"id": uid, "model": "aether-local", "status": "tested", "limits": limits}
            return loaded

        def card(uid):
            return f'document.querySelector("[data-model=\\"{uid}\\"]")'

        def press(uid, label):
            ui.js(
                f"[...{card(uid)}.querySelectorAll('button')]"
                f".find(b => b.textContent.trim() === {json.dumps(label)}"
                f" || b.title === {json.dumps(label)}).click()"
            )

        def estimate(context):
            need = chat_limits.memory(item.size, context, TOKEN_BYTES) / GIB
            return f"Estimated RAM {round(need, 1):g} GiB"

        dialog = "document.querySelector('#dialog[open] #dialogbody')"
        with (
            patch.object(hub, "hardware", side_effect=measure),
            patch.object(hub, "running", side_effect=lambda: loaded),
            patch.object(hub, "local_key", return_value="synthetic"),
            patch.object(hub, "start", side_effect=launch),
        ):
            if ui.js("!!document.querySelector('#rail')"):
                ui.click("#rail [data-screen=chat]")
            ui.click("#models")
            ui.by_text("Installed (2)")
            ui.wait(card(item.id) + "?.innerText.includes('2,048 context · 512 answer tokens')")

            # A file without readable metadata offers only the default.
            press(plain.id, "Context and answer length")
            ui.wait(dialog + "?.innerText.includes('does not list support')")
            assert ui.js("document.querySelector('[name=chatContext]').options.length") == 1
            ui.by_text("Cancel")

            press(item.id, "Context and answer length")
            ui.wait(dialog + f"?.innerText.includes({json.dumps(estimate(2048))})")
            assert ui.js("document.querySelector('[name=chatAnswer]').options.length") == 1
            choose(ui, "[name=chatContext]", "32768")
            ui.wait(dialog + f".innerText.includes({json.dumps(estimate(32768))})")
            choose(ui, "[name=chatAnswer]", "4096")
            choose(ui, "[name=chatContext]", "4096")
            assert ui.js("document.querySelector('[name=chatAnswer]').value") == "1024"
            choose(ui, "[name=chatContext]", "16384")
            assert ui.js("document.querySelector('[name=chatAnswer]').value") == "4096"
            ui.check_size()
            ui.capture("chat-limits")
            ui.by_text("Save")
            ui.wait(card(item.id) + ".innerText.includes('16,384 context · 4,096 answer tokens')")
            assert "16,384-token" in ui.js(card(item.id) + ".innerText")

            # A slow save leaves a newer dialog open.
            press(item.id, "Context and answer length")
            choose(ui, "[name=chatContext]", "8192")
            with hold_reply(ui, "chat-limits") as saved:
                ui.by_text("Save")
                ui.wait_event(saved)
                ui.click("#close")
                press(plain.id, "Context and answer length")
            ui.wait(card(item.id) + ".innerText.includes('8,192 context')")
            assert ui.js(dialog + "?.innerText.includes('Plain-chat')")
            ui.by_text("Cancel")

            # Ending the session while the limits are saved never starts the model.
            press(item.id, "Start & test")
            choose(ui, "[name=chatContext]", "16384")
            choose(ui, "[name=chatAnswer]", "4096")
            with hold_reply(ui, "chat-limits") as saved:
                ui.click("#dialogactions .primary")
                ui.wait_event(saved)
                ui.js("document.querySelector('#privacy').click()")
                ui.by_text("Clear session")
                ui.click("#dialogactions .danger")
                ui.wait("!document.querySelector('#dialog').open")
            QTest.qWait(500)
            assert loaded is None
            ui.click("#models")
            ui.by_text("Installed (2)")
            ui.wait(card(item.id) + "?.innerText.includes('16,384 context')")

            # Low memory is visible before starting. The dialog opens on the saved choice.
            memory.return_value = (16 * GIB, GIB)
            ui.click("[title='Refresh hardware']")
            ui.wait(card(item.id) + ".innerText.includes('1.0 free')")
            press(item.id, "Start & test")
            ui.wait(dialog + "?.innerText.includes('free memory first')")
            assert ui.js("document.querySelector('[name=chatContext]').value") == "16384"
            ui.by_text("Cancel")
            assert loaded is None
            memory.return_value = (16 * GIB, 10 * GIB)
            ui.click("[title='Refresh hardware']")
            ui.wait(card(item.id) + ".innerText.includes('10.0 free')")

            # Changing the limits while starting saves them first.
            press(item.id, "Start & test")
            choose(ui, "[name=chatContext]", "32768")
            ui.click("#dialogactions .primary")
            ui.wait("!document.querySelector('#chat').hidden", 15)
            assert loaded["limits"]["context"] == 32768

            ui.write("#prompt", "Long text " * 2000)
            ui.click("#send")
            ui.wait("document.querySelector('#chat').innerText.includes('A longer reply.')", 15)
            ui.write("#prompt", "Follow up")
            ui.click("#send")
            ui.wait("document.querySelectorAll('.turn .prose').length === 2", 15)
            (first, _), (second, options) = requests
            assert first["max_tokens"] == second["max_tokens"] == 4096
            assert len(first["messages"][0]["content"]) > 19000
            # The earlier turn is far beyond the previous 3,800-character history.
            assert len(second["messages"]) == 3
            assert options["timeout"] > 600
            # An answer beyond the per-message limit is left out of later requests.
            ui.write("#prompt", "Still working?")
            ui.click("#send")
            ui.wait("document.querySelectorAll('.turn .prose').length === 3", 15)
            assert len(requests[2][0]["messages"]) == 1


if __name__ == "__main__":
    main()
    print("Chat limits passed")

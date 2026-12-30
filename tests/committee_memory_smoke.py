"""Lose free memory after a parallel round was approved, then choose how to continue."""

import argparse
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aether import generation, models
from tests.desktop_case import desktop_case
from tests.market_smoke import dialog

GIB = 1 << 30
IDS = ["a" * 64, "b" * 64]
NAMES = dict(zip(IDS, ["Summit 1B", "Brook 1B"], strict=True))
QUESTION = "Which fictional garden plan should we try first?"
ROOM, TIGHT = (16 * GIB, 8 * GIB), (16 * GIB, 3 * GIB)


class Worker:
    """Count simultaneous temporary workers without starting a native process."""

    lock = threading.Lock()
    live, peak, started = 0, 0, []

    def __init__(self, root, worker, threads):
        self.running = False

    def start(self, uid, cancelled):
        with Worker.lock:
            self.running = True
            Worker.live += 1
            Worker.peak = max(Worker.peak, Worker.live)
            Worker.started.append(uid)
        time.sleep(0.1)

    def stop(self):
        with Worker.lock:
            Worker.live -= self.running
            self.running = False

    def local_key(self):
        return "in-memory"


def approve(ui, memory):
    """Free memory drops while the approval for a parallel run is still open."""
    memory.return_value = ROOM
    ui.click("#cm-start")
    dialog(ui, "Run local models?")
    memory.return_value = TIGHT
    ui.click("#dialogactions .primary")


def choice(ui):
    ui.wait("document.querySelector('#cm-queue')", 12)
    text = ui.js("document.querySelector('.cm-low').textContent")
    assert "free memory" in text and "one at a time" in text, text
    assert ui.js("document.querySelector('.cm-low').getAttribute('role')") == "alert"
    assert ui.js("document.querySelector('#cm-prompt').value") == QUESTION


def reopen(ui):
    """Wait for the redraw that follows the asynchronous member lookup."""
    ui.js("document.querySelector('#cm-select').dataset.old='yes'")
    ui.click("#sidebar [data-screen=chat]")
    ui.click("#sidebar [data-screen=committee]")
    ui.wait("document.querySelector('#cm-select:not([data-old])')", 12)


def finished(ui):
    ui.wait(
        "document.querySelector('#cm-start') && !document.querySelector('#cm-prompt').disabled", 12
    )
    assert not ui.js("!!document.querySelector('.cm-low')")
    assert ui.js("document.querySelector('#cm-prompt').value") == QUESTION


def answered(ui):
    ui.wait("document.querySelectorAll('.cm-card .cm-answer').length===2", 12)
    finished(ui)
    assert Worker.started == IDS and Worker.peak == 1 and not Worker.live, vars(Worker)
    Worker.started.clear()


def exercise(ui, memory):
    ui.click("#sidebar [data-screen=committee]")
    ui.wait("document.querySelectorAll('.cm-chip').length===2", 15)
    ui.write("#cm-prompt", QUESTION)

    # Declining starts nothing and keeps the question and selection.
    approve(ui, memory)
    choice(ui)
    ui.capture("committee-low-memory")
    ui.window.resize(720, 580)
    ui.wait("window.innerWidth<800")
    ui.check_size()
    ui.window.resize(1380, 900)
    ui.click("#cm-queue-skip")
    finished(ui)
    assert ui.js("document.querySelectorAll('.cm-card .bad').length") == 2
    assert ui.js("document.querySelectorAll('.cm-chip').length") == 2

    # Stop also settles the choice. The next round starts normally.
    approve(ui, memory)
    choice(ui)
    ui.click("#cm-stop")
    finished(ui)
    assert not Worker.started

    # The choice waits while another page is open.
    approve(ui, memory)
    choice(ui)
    ui.click("#sidebar [data-screen=chat]")
    ui.click("#sidebar [data-screen=committee]")
    choice(ui)
    ui.click("#cm-queue")
    answered(ui)

    # Memory can also drop after the request was accepted, inside the worker.
    memory.return_value = ROOM
    validate = ui.app.committee.validate
    checks = []

    def drop(*args):
        plan = validate(*args)
        checks.append(args[1])
        memory.return_value = TIGHT
        return plan

    with patch.object(ui.app.committee, "validate", side_effect=drop):
        ui.click("#cm-start")
        dialog(ui, "Run local models?")
        ui.click("#dialogactions .primary")
        choice(ui)
        assert checks == ["parallel"] and not Worker.started
        ui.click("#cm-queue")
        answered(ui)

    # A cloud reply arrives during the choice and stays after a skip.
    ui.app.dispatch("privacy", {"cloud": True})
    ui.app.dispatch("key", {"provider": "openai", "key": "simulated"})
    reopen(ui)
    ui.click("#cm-select")
    ui.wait("document.querySelectorAll('.cm-choice').length>2", 12)
    ui.js(
        "[...document.querySelectorAll('.cm-choice')]"
        ".find(x=>x.textContent.includes('OpenAI')).querySelector('input').click()"
    )
    ui.by_text("Done")
    ui.wait("document.querySelectorAll('.cm-chip').length===3")
    approve(ui, memory)
    dialog(ui, "Send to cloud?")
    ui.by_text("Send once")
    choice(ui)
    ui.wait("document.querySelector('.cm-grid').textContent.includes('Cloud plan')", 12)
    ui.click("#cm-queue-skip")
    finished(ui)
    assert ui.js("document.querySelector('.cm-card .cm-answer').textContent") == "Cloud plan"
    assert ui.js("document.querySelectorAll('.cm-card .bad').length") == 2
    assert not Worker.started
    ui.app.dispatch("privacy", {"cloud": False})
    reopen(ui)
    ui.wait("document.querySelectorAll('.cm-chip').length===2", 12)

    # Clearing the session forgets a waiting choice.
    approve(ui, memory)
    choice(ui)
    ui.click("#privacy")
    ui.by_text("Clear session")
    ui.click("#dialogactions .danger")
    ui.wait("!document.querySelector('#committee').childElementCount")
    assert not Worker.started


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    library = [
        dict(
            id=uid,
            file=name + ".gguf",
            size=GIB,
            kind="chat",
            category="gguf",
            repo="Local library",
            installed=True,
        )
        for uid, name in NAMES.items()
    ]
    items = {item["id"]: SimpleNamespace(**item) for item in library}
    with (
        desktop_case(capture_dir=parser.parse_args().capture) as ui,
        patch.object(ui.app.hub, "inventory", return_value=library),
        patch.object(ui.app.hub, "_installed", side_effect=lambda uid: (items[uid], None)),
        patch.object(ui.app.hub, "hardware", return_value={"llama_server": True}),
        patch.object(ui.app.hub, "catalog", return_value=[]),
        patch.object(models, "cpu_capacity", return_value=8),
        patch.object(models, "_memory", return_value=ROOM) as memory,
        patch.object(models, "ModelHub", Worker),
        patch.object(generation, "_local_chat", return_value={"text": "Start with the herbs."}),
        patch.object(generation, "generate", return_value={"text": "Cloud plan"}),
    ):
        exercise(ui, memory)
    print("Committee low memory checks passed.")


if __name__ == "__main__":
    main()

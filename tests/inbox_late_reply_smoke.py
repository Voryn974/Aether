"""Keep typing and refresh Inbox while a slow reply is on its way. No network."""

import argparse
import threading
from pathlib import Path
from unittest.mock import patch

from aether import generation, inbox_remote
from tests.desktop_case import desktop_case
from tests.inbox_smoke import request, select, start_connection, wait_connected

DRAFT = "I can bring the seedlings on Friday."
CARET = 5


def message(key, day, subject, text):
    return {
        "source": "Gmail",
        "id": key,
        "sender": "Garden team",
        "subject": subject,
        "text": text,
        "date": f"2025-05-{day:02}T14:00:00+00:00",
    }


WORKSHOP = message("a1", 13, "Workshop", "The workshop starts at 2 pm.")
MOVED = message("a1", 13, "Workshop", "The workshop now starts at 3 pm.")
DELIVERY = message("a2", 12, "Delivery", "Planters arrive tomorrow.")


def refresh(ui, reads):
    before = len(reads)
    with ui.app.lock:
        for source in ui.app.inbox._connections.values():
            source.next_poll = 0
    ui.click("button[aria-label='Refresh sources']")
    ui.wait("document.querySelector('.in-status').innerText.includes('Checked')", 12)
    ui.wait("!document.querySelector(\"button[aria-label='Refresh sources']\").disabled", 12)
    assert len(reads) == before + 1


def open_message(ui, subject):
    ui.js(
        "[...document.querySelectorAll('.in-items .in-message')]"
        f".find(x=>x.textContent.includes('{subject}')).click()"
    )
    ui.wait(f"document.querySelector('.in-original h3').textContent==='{subject}'")


def start_reply(ui, hold):
    hold["started"].clear()
    hold["finish"].clear()
    request(ui, "generate")
    select(ui, "#write-model", "ollama/sample-local")
    ui.click("#write-go")
    ui.wait("document.querySelector('.in-compose button.danger')", 12)
    ui.wait_event(hold["started"])


def type_draft(ui, text):
    ui.write("#in-draft", text)
    ui.js(
        "{const el=document.querySelector('#in-draft');el.focus();"
        f"el.setSelectionRange({CARET},{CARET});window.typing=el}}"
    )


def still_typing(ui, text):
    assert ui.js("document.querySelector('#in-draft').value") == text
    assert ui.js("document.activeElement?.id") == "in-draft", ui.js(
        "document.activeElement?.tagName"
    )
    assert ui.js("document.querySelector('#in-draft').selectionStart") == CARET
    # Replacing the field would also cancel an input method in progress.
    assert ui.js("window.typing===document.querySelector('#in-draft')")


def exercise(ui, reads, mail, hold):
    ui.app.dispatch("privacy", {"inbox": True})
    if ui.js("!!document.getElementById('rail')"):
        ui.click("#rail [data-screen=chat]")
    ui.click("#privacy")
    ui.click("#sidebar [data-screen=inbox]")
    start_connection(ui, "gmail", "Garden")
    wait_connected(ui, "Garden")
    ui.wait("document.querySelectorAll('.in-items .in-message').length===2", 12)
    request(ui, "generate")
    ui.by_text("Scan Ollama")
    ui.wait("document.querySelector('#write-model option[value^=\"ollama/\"]')", 15)
    ui.by_text("Cancel")

    # A refresh and a late reply both arrive while the person is typing.
    open_message(ui, "Workshop")
    start_reply(ui, hold)
    type_draft(ui, DRAFT)
    mail[:] = [MOVED, DELIVERY]
    refresh(ui, reads)
    ui.wait("document.querySelector('.in-original .in-body').textContent.includes('3 pm')")
    type_draft(ui, DRAFT)
    hold["finish"].set()
    ui.wait("document.querySelector('.in-suggestion .in-body')", 12)
    still_typing(ui, DRAFT)
    assert not ui.js("document.querySelector('#in-refine').disabled")
    ui.capture("inbox-late-reply")
    # Using the reply stays a separate, reversible step.
    ui.by_text("Use suggestion")
    ui.click("button[aria-label='Undo replacement']")
    assert ui.js("document.querySelector('#in-draft').value") == DRAFT

    # The answered message leaves the refresh window while another is open.
    open_message(ui, "Delivery")
    start_reply(ui, hold)
    open_message(ui, "Workshop")
    mail[:] = [MOVED]
    refresh(ui, reads)
    type_draft(ui, DRAFT)
    hold["finish"].set()
    ui.wait("!document.querySelector('.in-compose button.danger')", 12)
    still_typing(ui, DRAFT)
    assert not ui.js("!!document.querySelector('.in-suggestion')")
    ui.wait("document.querySelectorAll('.in-items .in-message').length===2")
    open_message(ui, "Delivery")
    assert ui.js("document.querySelector('.in-suggestion .in-body').textContent") == "Late reply 2"
    assert ui.js("document.querySelector('#in-draft').value") == ""

    # A failed reply keeps the text, and the next attempt works.
    open_message(ui, "Workshop")
    start_reply(ui, hold)
    type_draft(ui, DRAFT)
    hold["fail"] = True
    hold["finish"].set()
    ui.wait("!document.querySelector('.in-compose button.danger')", 12)
    still_typing(ui, DRAFT)
    hold["fail"] = False
    start_reply(ui, hold)
    hold["finish"].set()
    ui.wait("document.querySelector('.in-suggestion .in-body')?.textContent==='Late reply 4'", 12)
    assert ui.js("document.querySelector('#in-draft').value") == DRAFT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    reads, writes = [], []
    mail = [WORKSHOP, DELIVERY]
    hold = {"started": threading.Event(), "finish": threading.Event(), "fail": False}

    def read(service, token, channel, limit, cancelled):
        reads.append(service)
        return {"messages": list(mail), "warnings": []}

    def write(request, *, cancelled, **kwargs):
        writes.append(request)
        number = len(writes)
        hold["started"].set()
        assert hold["finish"].wait(30)
        if hold["fail"]:
            raise ValueError("The local model stopped.")
        return {"text": f"Late reply {number}"}

    with (
        patch.object(inbox_remote, "fetch_messages", side_effect=read),
        patch.object(generation, "discover", return_value=["sample-local"]),
        patch.object(generation, "generate", side_effect=write),
        desktop_case(capture_dir=parser.parse_args().capture) as ui,
        patch.object(ui.app.hub, "hardware", return_value={"llama_server": False}),
        patch.object(ui.app.hub, "inventory", return_value=[]),
        patch.object(ui.app.hub, "catalog", return_value=[]),
    ):
        try:
            exercise(ui, reads, mail, hold)
        finally:
            hold["finish"].set()
    print("Inbox late reply checks passed.")


if __name__ == "__main__":
    main()

"""Check that a running focus timer survives the automatic lock without weakening it."""

import json
import secrets
import time
from datetime import date

from tests.desktop_case import desktop_case

PICKER = "document.getElementById('profile-picker')?.open"
READY = "document.documentElement.dataset.ready==='yes'"
TIMER = "document.querySelector('.focus-block .live-timer')"


def exercise(ui):
    handler = ui.window.handler
    password = secrets.token_urlsafe(24)
    today = date.today().isoformat()

    def focus():
        entries = handler.app.planner.read(today, today, today)["entries"]
        return [entry["minutes"] for entry in entries if entry["kind"] == "focus"]

    def idle_lock():
        # The default is 15 minutes, shorter than every preset timer.
        handler.last_activity = time.monotonic() - 15 * 60 - 1
        handler.maintain()
        assert handler.session.locked and handler.app.closed
        ui.wait(PICKER, 15)
        assert not ui.js("!!document.querySelector('.live-timer')")
        ui.wait("document.querySelector('#profile-secret')")

    def reply(action, payload):
        ui.js(
            "window.reply=null;fetch('/api/"
            + action
            + "',{method:'POST',body:"
            + json.dumps(json.dumps(payload))
            + "}).then(r=>r.text()).then(r=>window.reply=r)"
        )
        ui.wait("window.reply")
        return json.loads(ui.js("window.reply"))

    def wait_for_timer(kind):
        """The page hands over its timer in the background after each change."""
        end = time.monotonic() + 10
        while time.monotonic() < end:
            timer = reply("focus-timer", {})["timer"]
            if (timer is None) if kind is None else (timer and kind in timer):
                return
        raise AssertionError(f"The desktop still holds {timer}")

    def unlock():
        ui.write("#profile-secret", password)
        ui.click("#profile-submit")
        ui.wait(READY, 20)
        ui.wait("document.querySelector('.focus-block')")

    ui.click("#rail-profiles")
    ui.by_text("Create, restore or switch")
    ui.by_text("Close & switch")
    ui.wait(PICKER, 15)
    ui.wait("document.querySelector('#profile-label')")
    ui.write("#profile-label", "Deep work")
    ui.write("#profile-repeat", password)
    unlock()
    assert handler.session.options["minutes"] == 15

    ui.click(".focus-start")
    ui.wait(TIMER)
    idle_lock()
    # The lock screen neither shows the timer nor lets the page ask for it.
    assert reply("focus-timer", {}) == {"error": "The workspace is locked."}
    unlock()
    ui.wait(TIMER + "?.textContent.startsWith('24:')")
    # The restored timer still runs, pauses, and stays paused across another lock.
    ui.click(".focus-block [aria-label=Pause]")
    remaining = ui.js(TIMER + ".textContent")
    wait_for_timer("left")
    idle_lock()
    unlock()
    ui.wait("document.querySelector('.focus-block [aria-label=Resume]')")
    assert ui.js(TIMER + ".textContent") == remaining
    ui.click(".focus-block [aria-label=Resume]")
    wait_for_timer("until")
    # A timer that ends behind the lock is logged once, after the password.
    idle_lock()
    store = handler.session._focus[handler.session.app.profile_store.uid]
    store["until"] = int(time.time() * 1000) - 1
    unlock()
    ui.wait("document.querySelector('.focus-start')")
    wait_for_timer(None)
    assert focus() == [25]
    idle_lock()
    unlock()
    ui.wait("document.querySelector('.focus-start')")
    assert focus() == [25]
    # Another workspace never sees the timer, and cancelling forgets it.
    ui.click(".focus-start")
    wait_for_timer("until")
    idle_lock()
    ui.click("#profile-standard")
    ui.wait(READY, 20)
    ui.wait("document.querySelector('.focus-start')")
    assert reply("focus-timer", {}) == {"timer": None}
    ui.click("#rail-profiles")
    ui.by_text("Create, restore or switch")
    ui.by_text("Close & switch")
    ui.wait(PICKER, 15)
    ui.by_text("Unlock")
    unlock()
    ui.wait(TIMER)
    ui.click(".focus-block [aria-label='Cancel timer']")
    wait_for_timer(None)
    idle_lock()
    unlock()
    ui.wait("document.querySelector('.focus-start')")
    assert focus() == [25]


if __name__ == "__main__":
    with desktop_case() as window:
        exercise(window)
    print("The focus timer survived an automatic lock and the lock stayed in place.")

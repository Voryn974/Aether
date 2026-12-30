"""Set, receive, snooze and dismiss reminders in Qt, including behind a profile lock."""

import argparse
import json
import secrets
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from aether import reminder_alerts, reminders
from tests.desktop_case import desktop_case

PICKER = "document.getElementById('profile-picker')?.open"
READY = "document.documentElement.dataset.ready==='yes'"
OPEN = "document.querySelector('#reminder-alerts:popover-open')"


class Clock(datetime):
    ahead = timedelta()

    @classmethod
    def now(cls, tz=None):
        return datetime.now(tz) + cls.ahead


def exercise(ui):
    from PySide6.QtTest import QTest

    alerts = ui.window.reminders
    handler = ui.window.handler
    sent = []
    alerts.notify = lambda title, body: sent.append((title, body))
    alerts.timer.setInterval(100)

    def forward(**values):
        Clock.ahead += timedelta(**values)

    def dialog(title):
        ui.wait(
            f"document.querySelector('#dialog[open] #dialogtitle')?.textContent==={json.dumps(title)}"
        )

    def quick(text):
        ui.wait("document.querySelector('#day-entry') && !document.querySelector('#dialog').open")
        ui.write("#day-entry", text)
        ui.click("#day-submit")
        dialog("Review event")

    def save():
        ui.click("#dialogactions .primary")
        ui.wait("!document.querySelector('#dialog').open")

    def wait_sent(count):
        for _ in range(100):
            if len(sent) >= count:
                break
            ui.js("1")
            QTest.qWait(40)
        assert len(sent) == count, sent

    # A request to be reminded fills in the time and the reminder for review.
    quick("Remind me in 20 minutes to check the oven")
    assert ui.js("document.querySelector('[data-reminder]').value") == "0"
    assert ui.js("document.querySelector('#dialog input[type=time]').value")
    ui.capture("reminder-review")
    save()
    assert not ui.js("!!" + OPEN) and not sent

    # An untimed reminder is held in the form until it has a start time.
    quick("Remind me to pay rent")
    ui.click("#dialogactions .primary")
    ui.wait("document.querySelector('#dialog-status').textContent.includes('start time')")
    ui.click("#close")
    ui.wait("!document.querySelector('#dialog').open")
    ui.write("#day-entry", "")

    # The alert appears once, names the event only in the window, and stays for an answer.
    forward(minutes=21)
    ui.wait(OPEN, 10)
    ui.wait(OPEN + ".querySelector('[role=alert]').textContent==='Reminder: check the oven'")
    wait_sent(1)
    assert "oven" not in " ".join(sent[0]), sent
    ui.check_size()
    ui.capture("reminder-due")
    QTest.qWait(500)
    assert len(sent) == 1
    ui.click("#reminder-alerts [aria-label^='Snooze']")
    ui.wait("!" + OPEN)
    forward(minutes=9)
    QTest.qWait(400)
    assert len(sent) == 1
    forward(minutes=2)
    ui.wait(OPEN, 10)
    wait_sent(2)

    # It stays visible above an open form and leaves that draft alone.
    ui.click("#sidebar [data-screen=calendar], #rail [data-screen=calendar]")
    ui.wait("document.querySelector('.calendar-layout')")
    ui.by_text("Reminders")
    dialog("Reminders")
    ui.capture("reminder-settings")
    ui.click("#reminder-titles")
    ui.wait("!document.querySelector('#reminder-titles').disabled")
    assert ui.app.planner.reminders.store.read()["titles"] is True
    assert ui.js("!!" + OPEN)
    ui.click("#close")
    ui.wait("!document.querySelector('#dialog').open")
    ui.js("document.querySelector('#reminder-alerts [aria-label^=Dismiss]').focus()")
    ui.click("#reminder-alerts [aria-label^='Dismiss']")
    ui.wait("!" + OPEN)

    # A protected profile that is locked only says that something is due.
    password = secrets.token_urlsafe(24)
    ui.click("#rail-profiles")
    ui.by_text("Create, restore or switch")
    ui.by_text("Close & switch")
    ui.wait(PICKER, 15)
    ui.wait("document.querySelector('#profile-label')")
    ui.write("#profile-label", "Private")
    ui.write("#profile-repeat", password)
    ui.write("#profile-secret", password)
    ui.click("#profile-submit")
    ui.wait(READY, 20)
    start = datetime.now() + timedelta(hours=2)
    Clock.ahead = timedelta()
    # Use the page's own request, as saving a form would.
    entry = {
        "kind": "event",
        "name": "Meet the lawyer",
        "day": start.date().isoformat(),
        "time": start.strftime("%H:%M"),
        "end": "",
        "note": "",
        "done": False,
    }
    result = handler.app.dispatch("planner-save", {"entries": [entry], "remind": [0]})
    assert "reminderProblem" not in result
    handler.app.dispatch("planner-reminder-titles", {"show": True})
    QTest.qWait(300)
    count = len(sent)
    assert handler.session.lock()
    handler.profile_locked.emit()
    ui.wait(PICKER, 15)
    forward(hours=3)
    wait_sent(count + 1)
    assert "lawyer" not in " ".join(sent[-1]) and "Unlock" in sent[-1][1], sent[-1]
    assert not ui.js("document.body.innerText.includes('lawyer')")
    ui.wait("document.querySelector('#profile-secret')")
    ui.write("#profile-secret", password)
    ui.click("#profile-submit")
    ui.wait(READY, 20)
    ui.wait(OPEN + "?.innerText.includes('Meet the lawyer')")
    # Move the page's clock to match, then redraw.
    ui.js(
        "{const Real=Date;window.Date=class extends Real{constructor(...a)"
        "{a.length?super(...a):super(Real.now()+3*3600000)}}}"
        "window.dispatchEvent(new Event('aether-reminders'))"
    )
    ui.wait(OPEN + ".innerText.includes('Was due')")
    # Already announced behind the lock. The window lists it without another notification.
    QTest.qWait(400)
    assert len(sent) == count + 1
    ui.window.resize(720, 580)
    QTest.qWait(200)
    ui.check_size()
    ui.capture("reminder-late-small")
    ui.click("#reminder-alerts [aria-label^='Open day']")
    ui.wait("document.querySelector('.calendar-layout')")
    ui.click("#reminder-alerts [aria-label^='Dismiss']")
    ui.wait("!" + OPEN)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    with (
        patch.object(reminders, "datetime", Clock),
        patch.object(reminder_alerts, "datetime", Clock),
        desktop_case(capture_dir=args.capture) as window,
    ):
        exercise(window)
    print("Reminders alerted, snoozed and stayed private behind a lock.")

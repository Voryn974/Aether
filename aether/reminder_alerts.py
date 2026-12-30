"""Deliver due calendar reminders while Aether is running.

Everything here lives on the Qt thread, apart from reading the planner. The timer
compares wall-clock times, so reminders missed during sleep appear after waking.
"""

from __future__ import annotations

import json
import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QSystemTrayIcon
from shiboken6 import isValid

from .reminders import local_now

_TICK = 5000
# Also notice changes made by another copy of Aether using Standard.
_REFRESH = 60
_EVENT = "window.dispatchEvent(new Event('aether-reminders'))"


def message(rows, titles):
    """Return a notification's title and body. Event names are private by default.

    Linux desktops may read markup in a body, so an event name is only ever a title.
    """
    if len(rows) > 1:
        return "Aether reminders", f"{len(rows)} reminders are due. Open Aether to see them."
    if titles:
        row = rows[0]
        name = row["name"] if len(row["name"]) <= 80 else row["name"][:79] + "…"
        return name, f"Aether reminder · {row['day']} {row['time']}"
    return "Aether reminder", "A reminder is due. Open Aether to see it."


def locked_message(count):
    if count > 1:
        return "Aether reminders", f"{count} reminders are due. Unlock your profile to see them."
    return "Aether reminder", "A reminder is due. Unlock your profile to see it."


class ReminderAlerts(QObject):
    scanned = Signal(int, object)

    def __init__(self, view, session, icon):
        super().__init__(view)
        self.view, self.session = view, session
        self.icon_path = icon
        self.tray = None
        self._generation = None
        self._until = None
        self._forget()
        self.scanned.connect(self._deliver)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(_TICK)

    def _forget(self):
        self._announced = set()
        self._first = True
        self._reading = False
        self._read_at = None
        self._version = None

    @staticmethod
    def available():
        return QSystemTrayIcon.isSystemTrayAvailable() and QSystemTrayIcon.supportsMessages()

    def notify(self, title, body):
        """Ask the desktop for a notification, and mark the window in the taskbar."""
        frame = self.view.window()
        QApplication.alert(frame)
        if not self.available():
            return
        if self.tray is None:
            self.tray = QSystemTrayIcon(QIcon(str(self.icon_path)), self)
            self.tray.setToolTip("Aether reminder")
            self.tray.activated.connect(lambda _reason: self.open_window())
            self.tray.messageClicked.connect(self.open_window)
        self.tray.show()
        self.tray.showMessage(title, body, self.tray.icon())

    def dismiss(self):
        """Remove the tray icon once no reminder is waiting."""
        if self.tray is not None:
            self.tray.hide()

    def open_window(self):
        frame = self.view.window()
        frame.setWindowState(frame.windowState() & ~Qt.WindowState.WindowMinimized)
        frame.show()
        frame.raise_()
        frame.activateWindow()

    @Slot()
    def tick(self):
        session = self.session
        if session.generation != self._generation:
            self._generation = session.generation
            self._forget()
            if not session.locked:
                self._until = None
                self.dismiss()
        now = local_now()
        # Times up to here were handled. Follow a clock that was set back.
        until = self._until = min(self._until or now, now)
        if session.locked:
            self._until = now
            due = [at for at in session.alarms if until < at <= now]
            if due:
                self.notify(*locked_message(len(due)))
            return
        reminders = session.app.planner.reminders
        if self._reading or not (
            self._read_at is None
            or reminders.version != self._version
            or time.monotonic() - self._read_at >= _REFRESH
            or any(until < at <= now for at in reminders.alarms)
        ):
            return
        self._reading = True
        self._read_at = time.monotonic()
        self._version = reminders.version
        generation = session.generation

        def read():
            try:
                result = reminders.scan()
            except Exception:
                result = None  # The page reports storage problems when it opens.
            if isValid(self):
                self.scanned.emit(generation, (now, result))

        threading.Thread(target=read, name="aether-reminders", daemon=True).start()

    @Slot(int, object)
    def _deliver(self, generation, reply):
        if generation != self.session.generation or generation != self._generation:
            return
        self._reading = False
        started, result = reply
        if result is None:
            return
        self._until = started
        keys = {(row["id"], row["at"]) for row in result["due"]}
        fresh = [row for row in result["due"] if (row["id"], row["at"]) not in self._announced]
        changed = keys != self._announced
        first, self._first = self._first, False
        self._announced = keys
        if changed:
            self.view.page().runJavaScript(_EVENT)
        # Reminders missed before this workspace opened are listed in the window.
        if fresh and not first:
            self.notify(*message(fresh, result["titles"]))
        elif not keys:
            self.dismiss()

    def reply(self, body: bytes) -> bytes:
        try:
            payload = json.loads(body.decode("utf-8")) if len(body) <= 64 else None
        except (ValueError, RecursionError):
            payload = None
        if payload not in ({"action": "status"}, {"action": "test"}):
            return b'{"error":"Unsupported reminder request."}'
        if payload["action"] == "test":
            self.notify("Aether reminder", "This is a test. Your reminders will look like this.")
        return json.dumps({"available": self.available()}).encode()

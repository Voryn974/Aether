"""Calendar reminders, kept beside the planner so older versions can still read it.

Only event IDs, lead times and handled due times are stored here. Event text stays
in the planner. All times are local wall-clock times, like the calendar itself.
"""

from __future__ import annotations

import re
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta

from .settings_store import PrivateSettings, _load, _location

LEADS = (0, 5, 10, 15, 30, 60, 120, 1440)
SNOOZE = timedelta(minutes=10)
# A reminder missed for longer than this is no longer useful.
_MISSED = timedelta(days=7)
_KEEP = timedelta(days=30)
_LIMIT = 1000
_ID = re.compile("[0-9a-f]{32}")
_UNREADABLE = "Saved reminders are unreadable. Your calendar is unchanged. Back up and remove reminders.json from Aether’s data folder."


def local_now() -> datetime:
    """Read the wall clock in the current time zone, which can change while Aether runs."""
    if hasattr(time, "tzset"):
        time.tzset()
    return datetime.now()


def _stamp(value: datetime) -> str:
    return value.isoformat(timespec="minutes")


def _parse(value):
    if type(value) is not str or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}", value
    ):
        raise ValueError("Check the saved reminders.")
    return datetime.fromisoformat(value)


def _due(event, lead):
    """Return when an event's reminder is due, or None if it cannot have one."""
    if not event or event["kind"] != "event" or not event["time"]:
        return None
    try:
        return datetime.fromisoformat(event["day"] + "T" + event["time"]) - timedelta(minutes=lead)
    except OverflowError:
        return None


def _next(event, item):
    """Return the time of the next alert. Moving an event makes its reminder due again."""
    due = _due(event, item["lead"])
    if due is None or event["done"]:
        return None
    if item["done"] == _stamp(due):
        return _parse(item["again"]) if item["again"] else None
    return due


class ReminderStore(PrivateSettings):
    name = "reminders.json"
    defaults = {"titles": False, "items": {}}
    max_bytes = 256 << 10

    def validate(self, data):
        error = ValueError("Check the saved reminders.")
        if (
            not isinstance(data, dict)
            or set(data) != {"titles", "items"}
            or type(data["titles"]) is not bool
            or not isinstance(data["items"], dict)
            or len(data["items"]) > _LIMIT
        ):
            raise error
        for uid, item in data["items"].items():
            if (
                not _ID.fullmatch(uid)
                or not isinstance(item, dict)
                or set(item) != {"lead", "done", "again"}
                or type(item["lead"]) is not int
                or item["lead"] not in LEADS
                or (item["again"] and not item["done"])
            ):
                raise error
            for key in ("done", "again"):
                if item[key] != "":
                    _parse(item[key])
        return {
            "titles": data["titles"],
            "items": {uid: item.copy() for uid, item in data["items"].items()},
        }

    def read(self):
        """Report a damaged file. Showing no reminders would look like none were set."""
        try:
            if self._root is None:
                return super().read()
            with self._lock, _location(self._root, self.name, create=False) as (path, folder):
                found = _load(path, folder, self.max_bytes, self.decode)
        except FileNotFoundError:
            found = None
        except (OSError, ValueError, RecursionError):
            raise ValueError(_UNREADABLE) from None
        return found or {"titles": False, "items": {}}

    @contextmanager
    def exclusive(self):
        """Standard data can be open in two copies of Aether. Protected profiles allow one."""
        if self._root is None:
            yield
            return
        from PySide6.QtCore import QLockFile

        try:
            with _location(self._root, self.name, create=True):
                lock = QLockFile(str(self._root / "reminders.lock"))
                locked = lock.tryLock(3000)
        except (OSError, ValueError):
            raise ValueError("Could not update reminders. Check folder access.") from None
        if not locked:
            raise ValueError("Could not update reminders. Check free space and try again.")
        try:
            yield
        finally:
            lock.unlock()


class Reminders:
    """Join saved lead times with the current calendar. The planner owns one instance."""

    def __init__(self, planner, root=None):
        self._planner = planner
        self.store = ReminderStore(root)
        self._operations = threading.Lock()
        # Every unanswered time, due ones included. The page also reads reminders, so
        # the desktop itself tracks which times it has handled. Replaced, never edited.
        self.alarms: tuple[datetime, ...] = ()
        self.version = 0

    def _events(self, items):
        return self._planner.pick(list(items)) if items else {}

    def _update(self, data, events=None):
        """Refresh the times the desktop waits for, without any event text."""
        items = data["items"]
        events = self._events(items) if events is None else events
        now = local_now()
        due, upcoming = [], []
        for uid, item in items.items():
            event = events.get(uid)
            at = _next(event, item) if event else None
            if at is None or at < now - _MISSED:
                continue
            row = {key: event[key] for key in ("id", "name", "day", "time")}
            row.update(at=_stamp(at), lead=item["lead"])
            (due if at <= now else upcoming).append((at, row))
        due.sort(key=lambda pair: pair[0])
        upcoming.sort(key=lambda pair: pair[0])
        self.alarms = tuple(at for at, _ in due + upcoming)
        return {
            "titles": data["titles"],
            "due": [row for _, row in due],
            "upcoming": [row for _, row in upcoming[:20]],
            "total": len(upcoming),
        }

    def scan(self) -> dict:
        with self._operations:
            return self._update(self.store.read())

    def leads(self, ids) -> dict:
        items = self.store.read()["items"]
        return {uid: items[uid]["lead"] for uid in ids if uid in items}

    def _write(self, change):
        with self._operations, self.store.exclusive():
            data = self.store.read()
            change(data)
            events = self._events(data["items"])
            cutoff = local_now() - _KEEP
            for uid, item in list(data["items"].items()):
                due = _due(events.get(uid), item["lead"])
                again = _parse(item["again"]) if item["again"] else due
                if due is None or max(due, again) < cutoff:
                    del data["items"][uid]
            if len(data["items"]) > _LIMIT:
                raise ValueError(f"You can keep up to {_LIMIT} reminders.")
            self.store.save(data)
            result = self._update(data, events)
        self.version += 1
        return result

    def touch(self):
        """Follow a calendar change that did not set a reminder."""
        try:
            self.scan()
        except ValueError:
            pass  # The page asks for reminders itself and shows this error.
        self.version += 1

    def save(self, entries, leads, *, previous=None) -> dict:
        """Save events first. A reminder problem must not lose or duplicate the event."""
        if leads is None:
            result = {"entries": self._planner.save(entries, previous=previous)}
            if any(item["kind"] == "event" for item in result["entries"]):
                self.touch()
            return result
        if type(leads) is not list or type(entries) is not list or len(leads) != len(entries):
            raise ValueError("Choose a reminder for each event.")
        for entry, lead in zip(entries, leads, strict=True):
            if lead is None:
                continue
            if type(lead) is not int or lead not in LEADS:
                raise ValueError("Choose a listed reminder time.")
            if not isinstance(entry, dict) or entry.get("kind") != "event" or not entry.get("time"):
                raise ValueError("Add a start time for the reminder, or choose No reminder.")
        ids = [e["id"] for e in entries if isinstance(e, dict) and isinstance(e.get("id"), str)]
        before = self._planner.pick(ids) if ids else {}
        saved = self._planner.save(entries, previous=previous)

        def assign(data):
            now = local_now()
            for event, lead in zip(saved, leads, strict=True):
                uid = event["id"]
                item = data["items"].pop(uid, None)
                if lead is None:
                    continue
                due = _due(event, lead)
                if due is None:
                    raise ValueError("This date is too early for a reminder.")
                if item is None or item["lead"] != lead or _due(before.get(uid), lead) != due:
                    # A time that has already passed was a choice, not a missed alert.
                    item = {"lead": lead, "done": _stamp(due) if due <= now else "", "again": ""}
                data["items"][uid] = item

        try:
            if any(lead is not None for lead in leads) or ids:
                self._write(assign)
        except ValueError as exc:
            return {"entries": saved, "reminderProblem": str(exc)}
        return {"entries": saved}

    def answer(self, rows, snooze) -> dict:
        """Dismiss or snooze the alerts a person saw. Ignore any that changed since."""
        if type(snooze) is not bool or type(rows) is not list or not 1 <= len(rows) <= _LIMIT:
            raise ValueError("Choose a reminder to dismiss.")
        for row in rows:
            if not isinstance(row, dict) or set(row) != {"id", "at"} or type(row["id"]) is not str:
                raise ValueError("Choose a reminder to dismiss.")
            _parse(row["at"])
        events = self._planner.pick([row["id"] for row in rows])

        def change(data):
            # Round up, so a ten minute snooze never ends early.
            again = local_now() + SNOOZE + timedelta(seconds=59)
            for row in rows:
                item, event = data["items"].get(row["id"]), events.get(row["id"])
                at = _next(event, item) if item and event else None
                if at is not None and _stamp(at) == row["at"]:
                    item["done"] = _stamp(_due(event, item["lead"]))
                    item["again"] = _stamp(again) if snooze else ""

        return self._write(change)

    def titles(self, show) -> dict:
        if type(show) is not bool:
            raise ValueError("Choose whether notifications show event titles.")
        return self._write(lambda data: data.update(titles=show))

    def clear(self):
        try:
            with self._operations, self.store.exclusive():
                self.store.reset()
        except ValueError:
            raise ValueError(
                "The planner was erased, but its reminder times could not be removed. "
                "Delete reminders.json from Aether’s data folder."
            ) from None
        finally:
            self.alarms = ()
            self.version += 1

"""Reminder timing, storage and privacy, using temporary planners and invented events."""

import json
import os
import secrets
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from aether import reminders
from aether.app import Workspace
from aether.planner import Planner
from aether.planner_api import handle
from aether.profile_session import ProfileSession
from aether.reminder_alerts import locked_message, message

NOW = datetime(2027, 3, 1, 9, 0)


class Clock(datetime):
    current = NOW

    @classmethod
    def now(cls, tz=None):
        return cls.current


def event(at=NOW + timedelta(hours=1), **values):
    return {
        "kind": "event",
        "name": "Call the dentist",
        "day": at.date().isoformat(),
        "time": at.strftime("%H:%M"),
        "end": "",
        "note": "Private detail",
        "done": False,
        **values,
    }


class ReminderTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "data"
        Clock.current = NOW
        self.enterContext(patch.object(reminders, "datetime", Clock))
        self.planner = Planner(self.root)
        self.addCleanup(self.planner.close)

    def save(self, *entries, remind, planner=None):
        result = handle(
            planner or self.planner, "planner-save", {"entries": list(entries), "remind": remind}
        )
        self.assertNotIn("reminderProblem", result)
        return result["entries"]

    def due(self, planner=None):
        return handle(planner or self.planner, "planner-reminders", {})["due"]

    def answer(self, rows, snooze=False):
        rows = [{"id": row["id"], "at": row["at"]} for row in rows]
        return handle(self.planner, "planner-reminder-answer", {"items": rows, "snooze": snooze})

    def test_alert_snooze_and_dismiss(self):
        (saved,) = self.save(event(), remind=[10])
        self.assertEqual(self.due(), [])
        self.assertEqual(self.planner.reminders.alarms, (NOW + timedelta(minutes=50),))
        Clock.current = NOW + timedelta(minutes=50)
        (row,) = self.due()
        self.assertEqual((row["id"], row["at"], row["lead"]), (saved["id"], "2027-03-01T09:50", 10))
        # An unanswered alert survives a restart.
        self.assertEqual(self.due(Planner(self.root)), [row])
        self.assertEqual(self.answer([row], snooze=True)["due"], [])
        Clock.current += timedelta(minutes=9)
        self.assertEqual(self.due(), [])
        Clock.current += timedelta(minutes=1, seconds=59)
        (again,) = self.due()
        # An answer to an alert that has since changed does nothing.
        self.assertEqual(self.answer([row])["due"], [again])
        self.assertEqual(self.answer([again])["due"], [])
        self.assertEqual(self.due(Planner(self.root)), [])

    def test_only_ids_and_times_are_stored(self):
        self.save(event(), remind=[0])
        data = json.loads((self.root / "reminders.json").read_text())
        ((uid, item),) = data["items"].items()
        self.assertRegex(uid, "^[0-9a-f]{32}$")
        self.assertEqual(item, {"lead": 0, "done": "", "again": ""})
        self.assertFalse(data["titles"])

    def test_the_planner_file_stays_readable_by_earlier_versions(self):
        (saved,) = self.save(event(), remind=[0])
        self.assertEqual(set(saved), {"id", *event()})
        self.assertEqual(self.planner.snapshot()["entries"], [saved])

    def test_moving_completing_and_deleting(self):
        (saved,) = self.save(event(), remind=[0])
        Clock.current = NOW + timedelta(hours=1)
        self.answer(self.due())
        # Saving other details does not repeat an answered alert.
        self.save({**saved, "note": "Edited"}, remind=[0])
        self.assertEqual(self.due(), [])
        moved = {**saved, "time": "10:30"}
        self.save(moved, remind=[0])
        Clock.current = NOW + timedelta(minutes=90)
        self.assertEqual(len(self.due()), 1)
        # Checking off an event elsewhere sends no reminder choice and keeps it.
        handle(self.planner, "planner-save", {"entries": [{**moved, "done": True}]})
        self.assertEqual(self.due(), [])
        handle(self.planner, "planner-save", {"entries": [moved]})
        self.assertEqual(len(self.due()), 1)
        handle(self.planner, "planner-delete", {"ids": [saved["id"]]})
        self.assertEqual(self.due(), [])
        self.save(event(Clock.current + timedelta(hours=1)), remind=[None])
        self.save(event(Clock.current + timedelta(hours=1)), remind=[0])
        self.assertNotIn(saved["id"], self.planner.reminders.store.read()["items"])

    def test_removing_and_changing_a_lead(self):
        (saved,) = self.save(event(), remind=[0])
        self.save(saved, remind=[30])
        self.assertEqual(self.planner.reminders.alarms, (NOW + timedelta(minutes=30),))
        window = {"start": "2027-03-01", "end": "2027-03-02", "anchor": "2027-03-01"}
        self.assertEqual(handle(self.planner, "planner", window)["reminders"], {saved["id"]: 30})
        self.save(saved, remind=[None])
        self.assertEqual(self.planner.reminders.alarms, ())
        self.assertEqual(handle(self.planner, "planner", window)["reminders"], {})

    @unittest.skipUnless(hasattr(time, "tzset"), "This system has no tzset")
    def test_a_time_zone_change_is_followed_without_a_restart(self):
        self.addCleanup(time.tzset)
        clock = patch.object(reminders, "datetime", datetime)
        with patch.dict(os.environ, {"TZ": "UTC0"}), clock:
            first = reminders.local_now()
            os.environ["TZ"] = "JST-9"
            moved = reminders.local_now() - first
        self.assertAlmostEqual(moved.total_seconds(), 9 * 3600, delta=30)

    def test_missed_reminders_are_listed_for_a_week(self):
        self.save(event(), event(NOW + timedelta(days=5)), remind=[0, 0])
        Clock.current = NOW + timedelta(days=6)
        self.assertEqual(len(self.due()), 2)
        Clock.current = NOW + timedelta(days=9)
        self.assertEqual(len(self.due()), 1)
        Clock.current = NOW + timedelta(days=30)
        self.assertEqual(self.due(), [])

    def test_a_time_that_already_passed_is_not_a_missed_alert(self):
        old = event(NOW - timedelta(days=1))
        self.save(old, event(NOW + timedelta(days=1)), remind=[0, 0])
        self.assertEqual(self.due(), [])
        self.assertEqual(len(self.planner.reminders.alarms), 1)

    def test_invalid_choices_save_nothing(self):
        for entries, remind in (
            ([event(time="")], [0]),
            ([event()], [7]),
            ([event()], [True]),
            ([event()], [0, 0]),
            ([{"kind": "focus", "day": "2027-03-01", "minutes": 5}], [0]),
        ):
            with self.assertRaises(ValueError):
                handle(self.planner, "planner-save", {"entries": entries, "remind": remind})
        self.assertEqual(self.planner.snapshot()["entries"], [])

    def test_a_storage_problem_keeps_the_event_and_says_so(self):
        with patch.object(reminders.ReminderStore, "save", side_effect=ValueError("No space")):
            result = handle(self.planner, "planner-save", {"entries": [event()], "remind": [0]})
        self.assertEqual(result["reminderProblem"], "No space")
        self.assertEqual(self.planner.snapshot()["entries"], result["entries"])

    def test_a_damaged_file_is_reported_and_kept(self):
        self.save(event(), remind=[0])
        path = self.root / "reminders.json"
        path.write_bytes(b"{damaged")
        with self.assertRaisesRegex(ValueError, "unreadable"):
            self.due()
        result = handle(self.planner, "planner-save", {"entries": [event()], "remind": [0]})
        self.assertIn("unreadable", result["reminderProblem"])
        self.assertEqual(path.read_bytes(), b"{damaged")
        window = {"start": "2027-03-01", "end": "2027-03-02", "anchor": "2027-03-01"}
        self.assertEqual(len(handle(self.planner, "planner", window)["entries"]), 2)

    def test_two_copies_of_standard_keep_each_others_reminders(self):
        other = Planner(self.root)
        self.addCleanup(other.close)
        self.save(event(), remind=[0])
        self.save(event(), remind=[5], planner=other)
        self.assertEqual(len(self.planner.reminders.store.read()["items"]), 2)

    def test_erasing_the_planner_removes_reminders(self):
        self.save(event(), remind=[0])
        handle(self.planner, "planner-reminder-titles", {"show": True})
        handle(self.planner, "planner-clear", {"confirm": True})
        self.assertFalse((self.root / "reminders.json").exists())
        self.assertEqual(self.planner.reminders.alarms, ())

    def test_notifications_hide_event_names_by_default(self):
        self.save(event(), remind=[0])
        Clock.current = NOW + timedelta(hours=1)
        rows = self.due()
        self.assertNotIn("dentist", " ".join(message(rows, False)))
        name, body = message([{**rows[0], "name": "<b>Call</b>"}], True)
        # A notification body can be read as markup. A title cannot.
        self.assertEqual(name, "<b>Call</b>")
        self.assertNotIn("Call", body)
        self.assertNotIn("Private detail", name + body)
        self.assertNotIn("dentist", " ".join(message(rows * 2, True)))

    def test_locked_profiles_keep_times_only(self):
        app = Workspace(self.root / "models", data_root=self.root, offline=True)
        session = ProfileSession(app)
        self.addCleanup(session.close)
        self.save(event(), remind=[0], planner=session.app.planner)
        session.lock()
        password = secrets.token_urlsafe(18)
        fields = {"confirm": True, "password": password, "copyStandard": True, "label": "Private"}
        session.submit("profile-create", fields)
        uid = session.app.profile_store.uid
        # Copy from Standard brings the reminder with its event.
        self.assertEqual(self.due(session.app.planner), [])
        self.assertEqual(session.app.planner.reminders.alarms, (NOW + timedelta(hours=1),))
        session.lock()
        self.assertEqual(session.alarms, (NOW + timedelta(hours=1),))
        self.assertTrue(all(type(at) in (datetime, Clock) for at in session.alarms))
        self.assertNotIn("dentist", " ".join(locked_message(1) + locked_message(2)))
        # Opening another workspace forgets them.
        session.submit("profile-standard", {"confirm": True})
        self.assertEqual(session.alarms, ())
        session.lock()
        Clock.current = NOW + timedelta(hours=2)
        session.submit("profile-unlock", {"confirm": True, "id": uid, "password": password})
        self.assertEqual(len(self.due(session.app.planner)), 1)


if __name__ == "__main__":
    unittest.main()

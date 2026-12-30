"""Profile lifecycle regressions using temporary local data and actual workspace handlers."""

import secrets
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from aether.app import Workspace
from aether.edition import FULL
from aether.profile_session import ProfileSession

START = 1_800_000_000
DAY = 86_400


def at(seconds):
    return patch("aether.chat_history.time.time", return_value=START + seconds)


class ProfileReview(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = Workspace(self.root / "models", data_root=self.root / "standard", offline=True)
        self.session = ProfileSession(app)
        self.addCleanup(self.session.close)
        self.password = secrets.token_urlsafe(18)
        self.session.lock()

    def action(self, name, chosen=None, **payload):
        return self.session.submit("profile-" + name, {"confirm": True, **payload}, chosen)

    def create(self, label="Reading", **settings):
        self.action("create", label=label, password=self.password, **settings)
        return self.session.app.profile_id

    def open(self, uid):
        self.session.lock()
        self.action("unlock", id=uid, password=self.password)

    def retention(self, days):
        options = {"minutes": 5, "history": True, "days": days}
        self.action("options", options=options)

    def record(self, n):
        source = {"provider": "ollama", "model": "sample", "identity": "sample"}
        turn = {
            "id": f"{n:032x}",
            "question": f"Sample question {n}",
            "answers": [{"source": source, "text": f"Answer {n}"}],
        }
        self.session.app.dispatch("chat-record", {"confirm": True, "id": "a" * 32, "turn": turn})

    def expire_first_turn(self):
        # The session is reopened seconds before the first turn expires.
        uid = self.create()
        with at(0):
            self.retention(1)
            self.record(1)
        with at(DAY - 5):
            self.open(uid)
            self.record(2)
        return uid

    def test_a_focus_timer_waits_only_for_its_own_unlocked_profile(self):
        uid = self.create()
        first = self.session.app
        timer = {"minutes": 25, "until": int(time.time() * 1000) + 25 * 60000}
        self.assertEqual(self.session.focus(first, {"timer": timer}), {})
        self.session.lock()
        # The locked app and any late request from it stay shut out.
        for payload in ({}, {"timer": None}):
            with self.assertRaisesRegex(ValueError, "locked"):
                self.session.focus(first, payload)
        self.assertNotIn("until", str(self.session.status()))
        self.action("standard")
        self.assertEqual(self.session.focus(self.session.app, {}), {"timer": None})
        with self.assertRaisesRegex(ValueError, "locked"):
            self.session.focus(first, {})
        self.open(uid)
        app = self.session.app
        self.assertEqual(self.session.focus(app, {}), {"timer": timer})
        self.session.focus(app, {"timer": None})
        self.assertEqual(self.session.focus(app, {}), {"timer": None})

    @unittest.skipUnless(FULL, "The planner is in Full")
    def test_a_finished_focus_timer_is_logged_once_despite_a_lock(self):
        uid = self.create()
        app = self.session.app
        today = date.today().isoformat()
        log = {"log": {"day": today, "minutes": 25}}
        self.session.focus(app, {"timer": {"minutes": 25, "left": 1}})
        with self.assertRaises(ValueError):
            self.session.focus(app, {"log": {"day": "never", "minutes": 25}})
        self.assertIsNotNone(self.session.focus(app, {})["timer"])
        dispatch = app.dispatch

        def locked_after_saving(action, payload):
            result = dispatch(action, payload)
            self.session.lock()
            return result

        with patch.object(app, "dispatch", side_effect=locked_after_saving):
            self.session.focus(app, log)
        self.open(uid)
        app = self.session.app
        self.assertEqual(self.session.focus(app, {}), {"timer": None})
        entries = app.planner.read(today, today)["entries"]
        self.assertEqual([e["minutes"] for e in entries if e["kind"] == "focus"], [25])

    def test_focus_timers_hold_only_checked_numbers(self):
        self.create()
        app = self.session.app
        now = int(time.time() * 1000)
        for timer in (
            {},
            [],
            {"minutes": 25},
            {"minutes": 0, "left": 0},
            {"minutes": 1441, "left": 1},
            {"minutes": 25, "left": 25 * 60000 + 1},
            {"minutes": 25, "left": -1},
            {"minutes": 25, "left": True},
            {"minutes": 25, "left": 1.5},
            {"minutes": 25, "until": now + 60 * 60000},
            {"minutes": 25, "until": 0},
            {"minutes": 25, "left": 1, "until": now},
            {"minutes": 25, "left": 1, "note": "private"},
        ):
            with self.subTest(timer=timer), self.assertRaises(ValueError):
                self.session.focus(app, {"timer": timer})
        with self.assertRaises(ValueError):
            self.session.focus(app, {"timer": None, "profile": ""})
        self.assertEqual(self.session.focus(app, {}), {"timer": None})

    def test_backup_omits_expired_turns_before_a_chat_refresh(self):
        self.expire_first_turn()
        with at(DAY + 5):
            backup = self.root / "copy.aether"
            self.action("backup", chosen=backup)
            # Read the stored backup before opening it in a workspace, where
            # the ordinary on-open retention pass would mask the bug.
            restored = self.session.folder.restore(backup, "Restored", self.password)
            self.addCleanup(restored.close)
            rows = restored.read("chat-history.json")["chats"]
            self.assertEqual([t["question"] for t in rows[0]["turns"]], ["Sample question 2"])

    def test_longer_retention_does_not_recover_expired_questions(self):
        uid = self.expire_first_turn()
        with at(DAY + 5):
            self.retention(0)
            self.open(uid)
            result = self.session.app.dispatch("chat-history", {})
            self.assertEqual(result["count"], 1)
            turns = result["chats"][0]["turns"]
            self.assertEqual([t["question"] for t in turns], ["Sample question 2"])

    def test_history_and_retention_roll_back_together_if_saving_fails(self):
        uid = self.create()
        with at(0):
            self.retention(30)
            self.record(1)
        with at(2 * DAY):
            with (
                patch("aether.protected._write", side_effect=OSError),
                self.assertRaises(ValueError),
            ):
                self.retention(1)
            for reopen in (False, True):
                if reopen:
                    self.open(uid)
                self.assertEqual(self.session.status()["options"]["days"], 30)
                self.assertEqual(self.session.app.dispatch("chat-history", {})["count"], 1)

    def add_unreadable(self):
        """Store one chat from a provider this version lacks, plus one damaged record."""
        store = self.session.app.profile_store
        source = {"provider": "retired", "model": "m", "identity": "m", "extra": "kept"}
        turns = [
            {
                "id": f"{n:032x}",
                "question": f"Older question {n}",
                "answers": [{"source": source, "text": "Older answer"}],
                "time": START + seconds,
            }
            for n, seconds in ((8, 0), (9, 5 * DAY))
        ]
        unknown = {"id": "c" * 32, "project": "", "turns": turns, "future": {"field": 1}}
        damaged = {"id": "d" * 32, "turns": "unexpected"}
        chats = store.read("chat-history.json")["chats"]
        store.write("chat-history.json", {"chats": [unknown, *chats, damaged]})
        return unknown, damaged

    def stored(self):
        document = self.session.app.profile_store.read("chat-history.json")
        return {row["id"]: row for row in document["chats"]} if document else {}

    def test_unreadable_chats_stay_intact_and_never_block_the_profile(self):
        uid = self.create()
        with at(5 * DAY):
            self.retention(30)
            self.record(1)
            unknown, damaged = self.add_unreadable()
            before = self.stored()
            self.open(uid)
            result = self.session.app.dispatch("chat-history", {})
            self.assertEqual([chat["id"] for chat in result["chats"]], ["a" * 32])
            self.assertEqual((result["count"], result["unreadable"]), (3, 2))
            self.assertEqual(self.stored(), before)

            # Every operation that rewrites the history carries them along.
            chat = "a" * 32
            self.record(2)
            self.session.app.dispatch(
                "chat-associate", {"confirm": True, "projects": {chat: "e" * 32}}
            )
            self.retention(90)
            history = self.session.app.history
            with history.project_rows() as rows:
                history.save_project("sample.json", {}, rows)
            self.session.app.dispatch("chat-forget", {"confirm": True, "id": chat})
            self.assertEqual(self.stored(), {"c" * 32: unknown, "d" * 32: damaged})

            backup = self.root / "copy.aether"
            self.action("backup", chosen=backup)
            self.session.lock()
            self.action("restore", chosen=backup, label="Restored", password=self.password)
            self.assertEqual(self.stored(), {"c" * 32: unknown, "d" * 32: damaged})

            # A version that knows the provider shows the chat again.
            app = self.session.app
            app.providers["retired"] = {**app.providers["ollama"], "name": "Retired"}
            result = app.dispatch("chat-history", {})
            self.assertEqual([chat["id"] for chat in result["chats"]], ["c" * 32])
            self.assertEqual(len(result["chats"][0]["turns"]), 2)
            self.assertEqual(result["unreadable"], 1)

    def test_retention_limits_and_erase_include_unreadable_chats(self):
        uid = self.create()
        with at(5 * DAY):
            self.retention(30)
            self.record(1)
            unknown, damaged = self.add_unreadable()
            with patch("aether.chat_history._MAX_SAVED_BYTES", 600), self.assertRaises(ValueError):
                self.record(2)
            self.retention(1)
            self.open(uid)
            kept = {**unknown, "turns": unknown["turns"][1:]}
            self.assertEqual(self.stored()["c" * 32], kept)
        with at(7 * DAY):
            self.open(uid)
            # Only the record without readable dates outlives its retention.
            self.assertEqual(self.stored(), {"d" * 32: damaged})
            self.session.app.dispatch("chat-erase", {"confirm": True})
            self.assertEqual(self.stored(), {})
            self.assertEqual(self.session.app.dispatch("chat-history", {})["count"], 0)

    def test_standard_name_is_reserved_for_the_unprotected_workspace(self):
        with self.assertRaises(ValueError):
            self.create("  StAnDaRd ")
        self.assertEqual(self.session.status()["choices"], [])
        self.assertFalse(self.action("standard")["protected"])

    def test_retry_create_and_backup_after_save_failure(self):
        with patch("aether.protected.os.fsync", side_effect=OSError), self.assertRaises(ValueError):
            self.create()
        self.assertEqual(self.session.status()["choices"], [])
        self.create()
        backup = self.root / "copy.aether"
        with patch("aether.protected.os.fsync", side_effect=OSError), self.assertRaises(ValueError):
            self.action("backup", chosen=backup)
        self.assertFalse(backup.exists())
        self.action("backup", chosen=backup)
        saved = backup.read_bytes()
        with self.assertRaises(ValueError):
            self.action("backup", chosen=backup)
        self.assertEqual(backup.read_bytes(), saved)

    def test_profile_switch_does_not_inherit_history_or_unlock_the_offline_policy(self):
        first = self.create()
        self.retention(7)
        self.record(1)
        previous = self.session.app
        self.session.lock()
        self.create("Planning")
        with self.assertRaises(ValueError):
            previous.dispatch("chat-history", {})
        self.assertTrue(self.session.app.locked)
        self.assertEqual(self.session.app.dispatch("chat-history", {})["count"], 0)
        self.open(first)
        self.assertTrue(self.session.app.locked)
        self.assertEqual(self.session.app.dispatch("chat-history", {})["count"], 1)

    @unittest.skipUnless(FULL, "Planner is only included in Full.")
    def test_erase_only_affects_the_open_planner(self):
        self.action("standard")
        water = {"kind": "water", "day": "2025-01-02", "ml": 240}
        (entry,) = self.session.app.planner.save([water])

        def entries():
            return self.session.app.planner.snapshot()["entries"]

        self.session.lock()
        original = self.create(copyStandard=True)
        self.assertEqual(entries(), [entry])
        backup = self.root / "before-erase.aether"
        self.action("backup", chosen=backup)
        saved = backup.read_bytes()
        with self.assertRaises(ValueError):
            self.session.app.dispatch("planner-clear", {"confirm": False})
        self.assertEqual(entries(), [entry])
        self.session.app.dispatch("planner-clear", {"confirm": True})
        self.open(original)
        self.assertEqual(entries(), [])

        self.session.lock()
        self.action("standard")
        self.assertEqual(entries(), [entry])
        self.session.lock()
        self.action("restore", chosen=backup, label="Recovered", password=self.password)
        recovered = self.session.app.profile_id
        self.assertEqual(entries(), [entry])

        self.session.lock()
        self.action("standard")
        self.session.app.dispatch("planner-clear", {"confirm": True})
        self.open(recovered)
        self.assertEqual(entries(), [entry])
        self.open(original)
        self.assertEqual(entries(), [])
        self.assertEqual(backup.read_bytes(), saved)

    @unittest.skipUnless(FULL, "Planner is only included in Full.")
    def test_reassigned_habit_check_survives_reopen(self):
        uid = self.create()
        planner = self.session.app.planner
        habit = {"kind": "habit", "name": "Read", "start": "2025-01-01"}
        (first,) = planner.save([habit])
        (check,) = planner.save([{"kind": "check", "day": "2025-01-02", "habit": first["id"]}])
        (second,) = planner.save([{**habit, "name": "Walk"}])
        (moved,) = planner.save([{**check, "habit": second["id"]}])
        self.open(uid)
        entries = self.session.app.planner.snapshot()["entries"]
        self.assertCountEqual(entries, [first, second, moved])


class BasePreservesFullRecords(unittest.TestCase):
    """Run as Base in both editions, against records shaped like Full's."""

    PLANNER = {
        "goals": {"water": 1893, "kcal": 2000, "unit": "oz", "protein": 0, "carbs": 0, "fat": 0},
        "entries": [
            {"id": "1" * 32, "kind": "food", "day": "2025-01-02", "name": "Rice bowl"}
            | {"slot": "lunch", "kcal": 200, "protein": 10, "carbs": 25, "fat": 5}
            | {
                "serving": "0.5 servings",
                "source": "Meal plan",
                "note": "Planned meal " + "2" * 32,
            },
            {"id": "3" * 32, "kind": "future", "field": ["kept", 1]},
        ],
    }

    def setUp(self):
        for module in ("app", "profile_session"):
            self.enterContext(patch(f"aether.{module}.FULL", False))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.password = secrets.token_urlsafe(18)

    def session(self):
        app = Workspace(self.root / "models", data_root=self.root / "data", offline=True)
        self.assertFalse(hasattr(app, "planner"))
        session = ProfileSession(app)
        self.addCleanup(session.close)
        return session

    def test_protected_records_survive_changes_backup_and_restore(self):
        from aether.protected import ProfileFolder

        documents = {"planner.json": self.PLANNER}
        store = ProfileFolder(self.root / "data").create("Full", self.password, documents)
        uid = store.uid
        store.close()
        session = self.session()

        def act(name, chosen=None, **payload):
            session.submit("profile-" + name, {"confirm": True, **payload}, chosen)

        def check():
            self.assertEqual(session.app.profile_store.read("planner.json"), self.PLANNER)

        act("unlock", id=uid, password=self.password)
        rules = dict(enabled=True, text="Use short paragraphs", cloud=False, creative=False)
        session.app.instructions.save(rules)
        act("options", options={"minutes": 5, "history": True, "days": 7})
        session.app.dispatch("chat-erase", {"confirm": True})
        with patch("aether.protected._write", side_effect=OSError), self.assertRaises(ValueError):
            session.app.instructions.save({**rules, "text": "Interrupted"})
        check()
        changed = secrets.token_urlsafe(18)
        act("password", old=self.password, password=changed)
        session.app.dispatch("clear", {})
        backup = self.root / "base.aether"
        act("backup", chosen=backup)
        session.lock()
        act("unlock", id=uid, password=changed)
        check()
        self.assertEqual(session.app.instructions.read(), rules)
        session.lock()
        act("restore", chosen=backup, label="Restored", password=changed)
        check()

    def test_standard_planner_database_is_untouched(self):
        folder = self.root / "data"
        folder.mkdir(mode=0o700)
        database = folder / "planner.sqlite3"
        database.write_bytes(b"synthetic planner database")
        database.chmod(0o600)
        session = self.session()
        session.app.instructions.reset()
        session.app.dispatch("clear", {})
        for action in ("planner", "planner-clear", "planner-save"):
            with self.assertRaises(ValueError):
                session.app.dispatch(action, {"confirm": True})
        session.lock()
        password = self.password
        create = {"confirm": True, "copyStandard": True, "label": "Copy", "password": password}
        session.submit("profile-create", create)
        # Base leaves these records in Standard instead of copying them partially.
        self.assertIsNone(session.app.profile_store.read("planner.json"))
        self.assertEqual(database.read_bytes(), b"synthetic planner database")


class DesktopProfileReview(unittest.TestCase):
    def test_desktop_activity_does_not_wait_for_project_or_planner_writes(self):
        import time
        from concurrent.futures import ThreadPoolExecutor

        from aether.desktop import Protocol

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = Workspace(root / "models", data_root=root / "workspace", offline=True)
        self.addCleanup(app.close)
        handler = SimpleNamespace(
            app=app, session=SimpleNamespace(locked=False), last_activity=time.monotonic()
        )
        locks = [app.lock]
        if FULL:
            locks.append(app.planner._lock)
        # Model a slow storage operation. An activity message uses the Qt
        # thread and must return even before the worker finishes its write.
        with ThreadPoolExecutor(max_workers=1) as timer:
            for lock in locks:
                with self.subTest(lock=lock), lock:
                    timer.submit(Protocol.maintain, handler).result(timeout=2)
        with patch.object(app.jobs, "prune", wraps=app.jobs.prune) as prune:
            Protocol.maintain(handler)
            prune.assert_called_once_with()

    def test_lock_picker_and_idle_activity_are_independent_of_busy_api_workers(self):
        from PySide6.QtCore import QBuffer, QUrl

        from aether import desktop

        session = SimpleNamespace(locked=False, generation=7, lock=Mock(return_value=True))
        handler = SimpleNamespace(
            session=session,
            app=Mock(),
            reply=Mock(),
            slots=Mock(),
            last_activity=0,
            maintain=Mock(),
            profile_locked=Mock(),
            picker_ready=Mock(),
        )
        handler.slots.acquire.return_value = False

        def send(action, data=b"{}"):
            request = Mock()
            request.requestUrl.return_value = QUrl("aether://app/api/" + action)
            request.requestMethod.return_value = b"POST"
            request.initiator.return_value = QUrl("aether://app")
            device = QBuffer()
            device.setData(data)
            request.requestBody.return_value = device
            handler.reply.reset_mock()
            desktop.Protocol.requestStarted(handler, request)
            handler.reply.assert_called_once_with(request, "application/json", b"{}")

        send("activity")
        handler.maintain.assert_called_once()
        self.assertGreater(handler.last_activity, 0)
        send("profile-lock", b'{"confirm": true}')
        session.lock.assert_called_once()
        handler.profile_locked.emit.assert_called_once()
        session.locked = True
        send("profile-ready")
        handler.picker_ready.emit.assert_called_once()
        handler.slots.acquire.assert_not_called()
        handler.slots.release.assert_not_called()

    def test_lock_or_switch_during_export_discards_the_previous_profile_output(self):
        from aether import desktop

        session = SimpleNamespace(locked=False, generation=1)
        view = SimpleNamespace(handler=SimpleNamespace(session=session))
        for locked in (True, False):
            with self.subTest(locked=locked):
                session.locked = False
                request = Mock()
                request.mimeType.return_value = "text/plain"
                request.url.return_value.toString.return_value = "blob:aether://app/test"

                def choose(*args, **kwargs):
                    # Native file pickers can run a nested event loop.
                    session.generation += 1
                    session.locked = locked
                    return "synthetic-export.txt", ""

                with (
                    patch.object(
                        desktop.QFileDialog, "getSaveFileName", side_effect=choose
                    ) as picker,
                    patch.object(desktop, "isValid", return_value=True),
                ):
                    desktop.Window.save_media(view, request)
                picker.assert_called_once()
                request.accept.assert_not_called()
                request.cancel.assert_called_once()

    def test_queued_desktop_result_only_reaches_its_own_profile(self):
        from aether import desktop

        handler = SimpleNamespace(session=SimpleNamespace(generation=9), reply=Mock())
        request = object()
        desktop.Protocol._deliver(handler, request, "application/json", b"{}", 8)
        handler.reply.assert_not_called()
        desktop.Protocol._deliver(handler, request, "application/json", b"{}", 9)
        handler.reply.assert_called_once_with(request, "application/json", b"{}")

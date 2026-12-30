"""Profile storage and history behavior with only temporary, synthetic local records."""

import json
import os
import secrets
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from aether.app import Workspace
from aether.edition import FULL
from aether.profile_session import ProfileSession
from aether.protected import ProfileFolder


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.folder = ProfileFolder(self.path)
        self.password = secrets.token_urlsafe(24)

    def test_portable_backup_and_password_change(self):
        profile = self.folder.create("Design", self.password)
        self.addCleanup(profile.close)
        detail = {"title": "private field notes"}
        profile.write("sample.json", detail)
        profile.read("sample.json").clear()
        backup = self.path / "save.aether"
        profile.backup(backup)
        raw = backup.read_bytes()
        self.assertNotIn(self.password.encode(), raw)
        self.assertNotIn(detail["title"].encode(), raw)
        self.assertNotIn(b"sample.json", raw)
        updated = secrets.token_urlsafe(24)
        with self.assertRaises(ValueError):
            profile.change_password(updated, self.password)
        profile.change_password(self.password, updated)
        profile.close()
        with self.assertRaises(ValueError):
            profile.read("sample.json")
        with self.assertRaises(ValueError):
            self.folder.unlock(profile.uid, self.password)
        reopened = self.folder.unlock(profile.uid, updated)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.read("sample.json"), detail)
        other = self.folder.restore(backup, "Archive", self.password)
        self.addCleanup(other.close)
        self.assertNotEqual(other.uid, profile.uid)
        self.assertEqual(other.read("sample.json"), detail)
        self.assertEqual(backup.read_bytes(), raw)
        other.write("sample.json", None)
        self.assertIsNone(other.read("sample.json"))
        self.assertEqual(reopened.read("sample.json"), detail)

    def test_rejects_damaged_or_unrelated_files(self):
        profile = self.folder.create("One", self.password)
        self.addCleanup(profile.close)
        damaged = self.path / "damaged.aether"
        damaged.write_bytes(b"A different file")
        with self.assertRaises(ValueError):
            self.folder.restore(damaged, "Two", self.password)
        damaged.write_bytes((self.folder.root / (profile.uid + ".aether")).read_bytes()[:-1])
        with self.assertRaises(ValueError):
            self.folder.restore(damaged, "Two", self.password)
        self.assertEqual(len(self.folder.choices()), 1)
        with self.assertRaises(ValueError):
            profile.backup(self.path / "stray.txt")
        with self.assertRaises(ValueError):
            profile.write("elsewhere/file.json", {"title": "invalid"})

    def test_unlocked_workspace_rejects_backup_pickers_before_reading_input(self):
        from PySide6.QtCore import QUrl

        from aether import desktop

        for action in ("profile-check-backup", "profile-restore"):
            with (
                self.subTest(action=action),
                patch.object(desktop.QFileDialog, "getOpenFileName") as picker,
            ):
                handler = Mock()
                handler.session.locked = False
                request = Mock()
                request.requestUrl.return_value = QUrl("aether://app/api/" + action)
                request.requestMethod.return_value = b"POST"
                request.initiator.return_value = QUrl("aether://app")
                desktop.Protocol.requestStarted(handler, request)
                handler.reply.assert_called_once_with(
                    request,
                    "application/json",
                    b'{"error":"Lock the current workspace first."}',
                )
                request.requestBody.assert_not_called()
                handler.slots.acquire.assert_not_called()
                picker.assert_not_called()

    def test_check_backup_leaves_picker_locked_and_rechecks_file_on_restore(self):
        profile = self.folder.create("Original", self.password, {"notes.json": {"text": "Private"}})
        self.addCleanup(profile.close)
        backup = self.path / "portable.aether"
        profile.backup(backup)
        original = backup.read_bytes()
        profile.close()
        session = ProfileSession(Workspace(self.path / "models", data_root=self.path / "new"))
        self.addCleanup(session.close)
        check = "profile-check-backup"
        payload = {"confirm": True, "password": self.password}
        with self.assertRaisesRegex(ValueError, "Lock"):
            session.submit(check, payload, backup)
        session.lock()
        state = session.status()
        generation = session.generation
        with (
            patch.object(ProfileFolder, "create", side_effect=AssertionError),
            patch("aether.protected._save_new", side_effect=AssertionError),
        ):
            self.assertEqual(session.submit(check, payload, backup), {"verified": True})
            for args, chosen in (
                (payload, None),
                (dict(payload, confirm=False), backup),
                (dict(payload, path=str(backup)), backup),
                (dict(payload, password=secrets.token_urlsafe(20)), backup),
                (payload, self.path / "other.txt"),
            ):
                with self.subTest(chosen=chosen), self.assertRaises(ValueError):
                    session.submit(check, args, chosen)
        self.assertEqual(backup.read_bytes(), original)
        self.assertFalse(session.folder.root.exists())
        backup.write_bytes(original[:-1])
        with self.assertRaises(ValueError):
            session.submit(check, payload, backup)
        with self.assertRaises(ValueError):
            session.submit("profile-restore", dict(payload, label="Copy"), backup)
        self.assertEqual(session.status(), state)
        self.assertEqual(session.generation, generation)
        self.assertFalse(session.folder.root.exists())

    def test_incompatible_settings_never_create_a_restored_profile(self):
        profile = self.folder.create("Original", self.password, {"options.json": {"days": -1}})
        self.addCleanup(profile.close)
        backup = self.path / "unsupported.aether"
        profile.backup(backup)
        profile.close()
        session = ProfileSession(Workspace(self.path / "models", data_root=self.path))
        self.addCleanup(session.close)
        before = session.status()
        payload = {"confirm": True, "password": self.password}
        with self.assertRaisesRegex(ValueError, "unsupported profile settings"):
            session.submit("profile-check-backup", payload, backup)
        with self.assertRaisesRegex(ValueError, "unsupported profile settings"):
            session.submit("profile-restore", dict(payload, label="Copy"), backup)
        self.assertEqual(session.status(), before)
        self.assertEqual(len(self.folder.choices()), 1)

    def test_failed_backup_preserves_earlier_copy_and_allows_retry(self):
        profile = self.folder.create("Original", self.password)
        self.addCleanup(profile.close)
        earlier = self.path / "earlier.aether"
        profile.backup(earlier)
        original = earlier.read_bytes()
        profile.write("notes.json", {"revision": 2})
        destination = self.path / "later.aether"
        with (
            patch("aether.protected.os.fsync", side_effect=OSError("No space left")),
            self.assertRaisesRegex(ValueError, "Could not write the backup"),
        ):
            profile.backup(destination)
        self.assertFalse(destination.exists())
        profile.close()
        reopened = self.folder.unlock(profile.uid, self.password)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.read("notes.json"), {"revision": 2})
        reopened.backup(destination)
        self.folder.check_backup(destination, self.password)
        self.assertEqual(earlier.read_bytes(), original)

    @unittest.skipUnless(os.name == "posix", "Uses a POSIX file size limit.")
    def test_interrupted_restore_and_backup_leave_no_broken_profile(self):
        profile = self.folder.create("Original", self.password, {"notes.json": {"text": "x" * 900}})
        good = self.path / "good.aether"
        profile.backup(good)
        profile.close()
        later = self.path / "later.aether"
        # The kernel stops each write halfway: SIG_IGN reports an error, SIG_DFL ends the process.
        script = """
import resource, signal, sys
from pathlib import Path
from aether.protected import ProfileFolder
root, action, ending, uid = sys.argv[1:]
root, password = Path(root), sys.stdin.read()
folder = ProfileFolder(root)
profile = folder.unlock(uid, password) if action == "backup" else None
size = (root / "good.aether").stat().st_size // 2
signal.signal(signal.SIGXFSZ, getattr(signal, ending))
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
resource.setrlimit(resource.RLIMIT_FSIZE, (size, size))
try:
    if profile:
        profile.backup(root / "later.aether")
    else:
        folder.restore(root / "good.aether", "Recovered", password)
except (OSError, ValueError):
    sys.exit(7)
"""
        for ending in ("SIG_IGN", "SIG_DFL"):
            for action in ("restore", "backup"):
                with self.subTest(ending=ending, action=action):
                    result = subprocess.run(
                        [
                            sys.executable,
                            "-B",
                            "-c",
                            script,
                            self.path,
                            action,
                            ending,
                            profile.uid,
                        ],
                        input=self.password,
                        text=True,
                        capture_output=True,
                        timeout=60,
                    )
                    code = 7 if ending == "SIG_IGN" else -signal.SIGXFSZ
                    self.assertEqual(result.returncode, code, result.stderr)
                    self.assertEqual([p["label"] for p in self.folder.choices()], ["Original"])
                    if ending == "SIG_IGN":
                        self.assertFalse(later.exists())
        # A killed backup can leave a partial file. Check backup must reject it.
        with self.assertRaises(ValueError):
            self.folder.check_backup(later, self.password)
        recovered = self.folder.restore(good, "Recovered", self.password)
        self.addCleanup(recovered.close)
        self.assertEqual(recovered.read("notes.json"), {"text": "x" * 900})

    def test_full_disk_is_not_reported_as_another_window(self):
        from PySide6.QtCore import QLockFile

        profile = self.folder.create("Original", self.password)
        profile.close()
        with (
            patch.object(QLockFile, "tryLock", return_value=False),
            self.assertRaisesRegex(ValueError, "Check free space"),
        ):
            self.folder.unlock(profile.uid, self.password)

    def test_single_writer_and_conflict(self):
        profile = self.folder.create("Device", self.password)
        self.addCleanup(profile.close)
        with self.assertRaises(ValueError):
            self.folder.unlock(profile.uid, self.password)
        path = self.folder.root / (profile.uid + ".aether")
        path.write_bytes(b"edited externally")
        with self.assertRaises(ValueError):
            profile.write("settings.json", {"enabled": True})
        self.assertEqual(path.read_bytes(), b"edited externally")
        self.assertIsNone(profile.read("settings.json"))

    def test_profile_options_only_accept_supported_types(self):
        app = Workspace(self.path / "models", data_root=self.path)
        session = ProfileSession(app)
        self.addCleanup(session.close)
        self.assertFalse(session.locked)
        self.assertTrue(session.lock())
        with self.assertRaises(ValueError):
            session.submit(
                "profile-create",
                {"confirm": True, "label": "New", "password": self.password, "copyStandard": 1},
            )
        session.submit(
            "profile-create", {"confirm": True, "label": "New", "password": self.password}
        )
        self.assertFalse(session.app.history.enabled)
        before = session.status()
        for value in (
            None,
            {},
            {"minutes": True, "history": True, "days": 30},
            {"minutes": 5, "history": 1, "days": 1},
            {"minutes": 30, "history": True, "days": -1},
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                session.submit("profile-options", {"confirm": True, "options": value})
        self.assertEqual(session.status(), before)
        with self.assertRaises(ValueError):
            session.submit("profile-standard", {"confirm": True})
        session.close()
        locked = ProfileSession(Workspace(self.path / "models", data_root=self.path))
        self.addCleanup(locked.close)
        self.assertTrue(locked.locked)

    def test_unavailable_directory_opens_picker_instead_of_standard(self):
        with patch.object(ProfileFolder, "choices", side_effect=OSError):
            app = Workspace(self.path / "models", data_root=self.path)
            session = ProfileSession(app)
            self.addCleanup(session.close)
            self.assertTrue(session.locked)
            self.assertFalse(session.status()["choices"][0]["available"])
            self.assertFalse(session.submit("profile-standard", {"confirm": True})["protected"])

    def test_copy_standard_is_opt_in_and_settings_are_independent(self):
        app = Workspace(self.path / "models", data_root=self.path)
        session = ProfileSession(app)
        self.addCleanup(session.close)
        rules = dict(enabled=True, text="Use short paragraphs", cloud=False, creative=False)
        app.instructions.save(rules)
        if FULL:
            app.planner.save([{"kind": "water", "day": "2026-01-02", "ml": 250}])
        menu = {"assistant": {"order": ["studio", "chat"], "hidden": ["studio"]}}
        app.menu.save(menu)
        session.lock()
        session.submit(
            "profile-create",
            dict(confirm=True, copyStandard=True, label="Copy", password=self.password),
        )
        self.assertEqual(session.app.instructions.read(), rules)
        self.assertEqual(session.app.menu.read(), menu)
        session.app.menu.reset()
        self.assertEqual(session.app.menu.read(), {})
        session.app.instructions.reset()
        self.assertFalse(session.app.instructions.read()["enabled"])
        if FULL:
            saved = session.app.planner.snapshot()
            self.assertEqual(saved["entries"][0]["ml"], 250)
            with (
                patch("aether.protected._write", side_effect=OSError),
                self.assertRaises(ValueError),
            ):
                session.app.planner.save([{"kind": "water", "day": "2026-01-02", "ml": 500}])
            self.assertEqual(session.app.planner.snapshot(), saved)
        session.lock()
        session.submit("profile-create", dict(confirm=True, label="Empty", password=self.password))
        self.assertFalse(session.app.instructions.read()["enabled"])
        if FULL:
            self.assertFalse(session.app.planner.snapshot()["entries"])
        session.lock()
        session.submit("profile-standard", {"confirm": True})
        self.assertEqual(session.app.instructions.read(), rules)


class TranscriptTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        store = ProfileFolder(root).create("Research", secrets.token_urlsafe(24))
        self.app = Workspace(root / "models", data_root=root, profile_store=store)
        self.addCleanup(self.app.close)
        self.history = self.app.history
        self.turn = {
            "id": "b" * 32,
            "question": "Typed question",
            "prompt": "expanded prompt",
            "answers": [
                {
                    "text": "Reply",
                    "source": {
                        "provider": "ollama",
                        "identity": "one",
                        "model": "first",
                        "name": "Incorrect",
                        "local": False,
                    },
                    "private": "unused",
                }
            ],
        }
        self.uid = "a" * 32
        self.data = dict(confirm=True, id=self.uid, turn=self.turn)

    def test_no_default_history_and_no_hidden_payloads(self):
        with self.assertRaises(ValueError):
            self.app.dispatch("chat-record", self.data)
        self.history.configure({"days": 30, "history": True})
        for _ in range(2):
            self.app.dispatch("chat-record", self.data)
        chats = self.app.dispatch("chat-history", {})["chats"]
        self.assertEqual(len(chats), 1)
        self.assertEqual(len(chats[0]["turns"]), 1)
        source = chats[0]["turns"][0]["answers"][0]["source"]
        self.assertEqual(source["name"], "Ollama")
        self.assertTrue(source["local"])
        encoded = json.dumps(chats)
        self.assertNotIn("expanded prompt", encoded)
        self.assertNotIn("unused", encoded)
        self.assertFalse(self.app.dispatch("chat-history", {"summary": True})["chats"])
        self.history.configure({"days": 30, "history": False})
        self.assertEqual(
            self.app.dispatch("chat-history", {}),
            {"count": 1, "unreadable": 0, "enabled": False, "chats": []},
        )
        self.app.dispatch("chat-erase", {"confirm": True})
        self.assertEqual(self.app.dispatch("chat-history", {})["count"], 0)

    def test_only_a_length_limit_flag_is_saved_with_an_answer(self):
        self.history.configure({"days": 30, "history": True})
        for value, saved in ((True, True), (False, None), ("yes", None)):
            with self.subTest(value=value):
                self.turn["answers"][0]["truncated"] = value
                self.app.dispatch("chat-record", self.data)
                answer = self.app.dispatch("chat-history", {})["chats"][0]["turns"][0]["answers"][0]
                self.assertIs(answer.get("truncated"), saved)
                self.app.dispatch("chat-erase", {"confirm": True})

    def test_only_an_exact_cloud_approval_flag_is_kept(self):
        self.history.configure({"days": 30, "history": True})
        text = "Approved copy that must not be stored"
        rows = []
        for provider, flag in (
            ("openai", True),
            ("openai", 1),
            ("openai", None),
            ("ollama", True),
        ):
            source = {"provider": provider, "identity": "one", "model": "one"}
            rows.append({"text": "Reply", "source": source, "unedited": flag, "approved": text})
        self.app.dispatch("chat-record", {**self.data, "turn": {**self.turn, "answers": rows}})
        chats = self.app.dispatch("chat-history", {})["chats"]
        answers = chats[0]["turns"][0]["answers"]
        self.assertEqual([row.get("unedited") for row in answers], [True, None, None, None])
        self.assertNotIn(text, json.dumps(chats))

    def test_project_association_and_deletion(self):
        self.history.configure({"days": 30, "history": True})
        self.app.dispatch("chat-record", self.data)

        def move(destination):
            self.app.dispatch(
                "chat-associate", {"confirm": True, "projects": {self.uid: destination}}
            )

        move("9" * 32)
        with self.assertRaises(ValueError):
            move("not a project")
        self.assertEqual(self.app.dispatch("chat-history", {})["chats"][0]["project"], "9" * 32)
        move("")
        self.assertEqual(self.app.dispatch("chat-history", {})["chats"][0]["project"], "")
        self.app.dispatch("chat-forget", {"confirm": True, "id": self.uid})
        self.assertEqual(self.app.dispatch("chat-history", {})["count"], 0)

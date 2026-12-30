"""Local project transfer checks with private temporary workspaces and synthetic chats."""

import json
import os
import secrets
import tempfile
import time
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from aether import project_records as records
from aether import project_transfer as transfer
from aether import protected
from aether.app import Workspace


class ProjectTransferTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.root / "example.aetherproject"
        self.password = secrets.token_urlsafe(18)
        self.folder = protected.ProfileFolder(self.root)
        self.left = self.workspace("Writing")
        self.right = self.workspace("Review")
        project = self.project(self.left)
        self.uid = project
        self.change(
            self.left, "save-source", project=project, title="Idea", kind="note", text="Step back"
        )
        self.change(
            self.left, "save-source", project=project, title="Birds.md", kind="file", text="Egret"
        )
        self.change(self.left, "approve-memory", project=project, text="Use caption credits")
        self.change(self.left, "approve-memory", project="", text="Personal detail")
        self.chat = self.record(self.left, project)
        self.record(self.left, "", question="Other conversation")

    def workspace(self, label=None):
        store = self.folder.create(label, secrets.token_urlsafe(20)) if label else None
        app = Workspace(
            self.root / "models", profile_store=store, data_root=self.root, offline=True
        )
        if store:
            self.retention(app)
        self.addCleanup(app.close)
        return app

    def retention(self, app, days=30, enabled=True):
        app.history.configure({"history": enabled, "days": days, "minutes": 15}, persist=True)

    def change(self, app, op, **fields):
        return app.dispatch(
            "project-change",
            {
                "id": "",
                "op": op,
                "revision": app.projects.read()["revision"],
                "confirm": True,
                **fields,
            },
        )["id"]

    def project(self, app, title="Waterbirds", brief="Check the light"):
        return self.change(
            app,
            "save-project",
            title=title,
            brief=brief,
            model={"provider": "ollama", "model": "sample", "effort": "default"},
        )

    def record(self, app, project, question="Which angle?", uid=None):
        uid = uid or secrets.token_hex(16)
        turn = {
            "id": secrets.token_hex(16),
            "question": question,
            "answers": [
                {
                    "text": "Try the river bank",
                    "source": {
                        "provider": "ollama",
                        "model": "Waterline 1B",
                        "identity": "machine-mapping",
                    },
                }
            ],
        }
        app.dispatch("chat-record", {"id": uid, "project": project, "turn": turn, "confirm": True})
        return uid

    def start(self, app, project=None):
        payload = {"mode": "open", "revision": app.projects.read()["revision"]}
        if project:
            payload.update(mode="export", project=project)
        return app.dispatch("project-transfer-start", payload)

    def save(self, offer=None, *, operations=None, dest=None, app=None):
        app = app or self.left
        offer = offer or self.start(app, self.uid)
        return app.project_transfers.handle(
            "project-transfer-save",
            {
                "confirm": True,
                "token": offer["token"],
                "operations": operations
                if operations is not None
                else ["include"] * len(offer["items"]),
                "password": self.password,
            },
            dest or self.file,
        )

    def open(self, app=None, *, password=None, path=None):
        app = app or self.right
        return app.project_transfers.handle(
            "project-transfer-open",
            {
                "confirm": True,
                "token": self.start(app)["token"],
                "password": password or self.password,
            },
            path or self.file,
        )

    def apply(self, review, *, app=None, mode="new", title=None, operations=None, confirm=True):
        if title is None:
            title = review["match"]["title"] if mode == "merge" else review["suggestedTitle"]
        if operations is None:
            operations = [r["op"] for r in review["plans"][mode]]
        return (app or self.right).dispatch(
            "project-transfer-apply",
            {
                "token": review["token"],
                "destination": mode,
                "title": title,
                "operations": operations,
                "confirm": confirm,
            },
        )

    def test_one_project_exact_selection_and_independent_backup(self):
        private = self.project(self.left, "Private", "Unrelated brief")
        self.record(self.left, private, question="Keep this private")
        self.left.profile_store.write("instructions.json", {"detail": "Local settings"})
        offered = self.start(self.left, self.uid)
        summary = repr(self.left.project_transfers.pending)
        self.assertNotIn(offered["token"], summary)
        self.assertNotIn(offered["title"], summary)
        self.assertEqual(
            [i["kind"] for i in offered["items"]], ["brief", "note", "file", "memory", "chat"]
        )
        self.assertEqual(
            self.save(offered, operations=["skip", "include", "skip", "include", "include"]),
            {"saved": 3},
        )
        raw = self.file.read_bytes()
        self.assertNotIn(self.password.encode(), raw)
        for field in ("Waterbirds", "Use caption credits", "Writing", "Waterline 1B", self.uid):
            self.assertNotIn(field.encode(), raw)
        if os.name != "nt":
            self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        data = transfer._read_project(self.file, self.password, self.left.providers)
        for field in (
            "Check the light",
            "Birds.md",
            "Egret",
            "Unrelated brief",
            "Other conversation",
            self.uid,
            self.chat,
            "Personal detail",
            "machine-mapping",
            "Local settings",
            "Keep this private",
        ):
            self.assertNotIn(field, json.dumps(data))
        self.assertEqual(set(data), {"format", "title", "items"})
        with self.assertRaises(ValueError):
            self.save(offered, dest=self.root / "repeat.aetherproject")
        with self.assertRaisesRegex(ValueError, "password"):
            self.open(password=secrets.token_urlsafe(17))
        # Distinct authenticated types even after a user changes the suffix.
        backup = self.root / "relabel.aether"
        backup.write_bytes(raw)
        with self.assertRaises(ValueError):
            self.folder.restore(backup, "Wrong format", self.password)
        forged = self.root / "profile.aetherproject"
        self.folder.create("Separate", self.password).close()
        profile = self.folder.choices()
        identity = next(p["id"] for p in profile if p["label"] == "Separate")
        forged.write_bytes((self.folder.root / (identity + ".aether")).read_bytes())
        with self.assertRaises(ValueError):
            self.open(path=forged)

    def test_selection_and_atomic_application(self):
        self.save()
        snapshot = self.right.projects.read()
        review = self.open()
        self.assertEqual(self.right.projects.read(), snapshot)
        with self.assertRaises(ValueError):
            self.apply(review, confirm=1)
        for operations in ([], ["skip"] * 5, ["add"] * 5, ["add"] * 4 + [True]):
            with self.assertRaises(ValueError):
                self.apply(review, operations=operations)
        result = self.apply(review)
        self.assertNotEqual(result["id"], self.uid)
        imported = result["data"]["projects"][0]
        self.assertIsNone(imported["model"])
        self.assertEqual(imported["brief"], "Check the light")
        self.assertEqual(imported["sources"][1]["title"], "Birds.md")
        self.assertEqual(result["data"]["memories"][0]["project"], result["id"])
        self.assertEqual(len(result["data"]["memories"]), 1)
        row = self.right.dispatch("chat-history", {})["chats"][0]
        self.assertEqual(result["chats"], [row])
        self.assertEqual(row["project"], result["id"])
        self.assertNotEqual(row["id"], self.chat)
        answer = row["turns"][0]["answers"][0]
        self.assertEqual(answer["source"]["model"], "Waterline 1B")
        self.assertNotEqual(answer["source"]["identity"], "machine-mapping")
        with self.assertRaises(ValueError):
            self.apply(review)
        repeat = self.open()
        self.assertTrue(all(p["status"] == "duplicate" for p in repeat["plans"]["merge"]))
        self.assertEqual(repeat["suggestedTitle"], "Waterbirds (copy)")
        copy = self.apply(repeat)
        self.assertEqual(len(copy["data"]["projects"]), 2)
        self.assertEqual(len(self.right.dispatch("chat-history", {})["chats"]), 2)

    def test_matching_project_conflicts_are_explicit_and_non_destructive(self):
        self.save()
        uid = self.project(self.right, "WATERBIRDS", "Original brief")
        with patch("aether.chat_history.time.time", return_value=time.time() - 3600):
            self.record(self.right, uid, question="Which angle?")
        self.change(
            self.right, "save-source", project=uid, title="Idea", kind="note", text="Step back"
        )
        self.change(
            self.right, "save-source", project=uid, title="Birds.md", kind="file", text="Heron"
        )
        self.change(self.right, "approve-memory", project=uid, text="Use caption credits")
        review = self.open()
        self.assertEqual(
            [p["status"] for p in review["plans"]["merge"]],
            ["conflict", "duplicate", "conflict", "duplicate", "conflict"],
        )
        bad = ["add", "skip", "copy", "skip", "skip"]
        with self.assertRaises(ValueError):
            self.apply(review, mode="merge", operations=bad)
        with self.assertRaises(ValueError):
            self.apply(review, title="waterbirds")
        result = self.apply(review, mode="merge")
        project = result["data"]["projects"][0]
        self.assertEqual(project["id"], uid)
        self.assertEqual(project["model"]["model"], "sample")
        self.assertEqual(project["brief"], "Original brief")
        self.assertEqual(
            [r["title"] for r in project["sources"]],
            ["Idea", "Birds.md", "Imported brief", "Birds (copy).md"],
        )
        self.assertEqual(project["sources"][1]["text"], "Heron")
        self.assertEqual(project["sources"][-1]["text"], "Egret")
        self.assertEqual(len(result["data"]["memories"]), 1)
        self.assertEqual(len(self.right.dispatch("chat-history", {})["chats"]), 2)
        repeat = self.open()
        self.assertTrue(all(p["status"] == "duplicate" for p in repeat["plans"]["merge"]))

    def test_long_snapshot_name_and_deleted_prior_copies(self):
        title = "A" * 55 + ".markdown"
        file = {"kind": "file", "title": title, "text": "Egret"}
        first = {**file, "text": "Another bird"}
        second = {**first, "title": records.copy_title(title, {title.casefold()}, filename=True)}
        choice = records.destinations([file], [first, second])
        self.assertEqual(choice[0]["title"], "A" * 46 + " (copy 2).markdown")
        copy = records.choose([file], choice, ["copy"])
        self.assertEqual(records.destinations([file], copy)[0]["status"], "duplicate")
        different = {**file, "title": "Unrelated.markdown"}
        self.assertEqual(records.destinations([different], copy)[0]["op"], "add")

    def test_project_capacity_leaves_standard_session_unchanged(self):
        self.save()
        app = self.workspace()
        for number in range(16):
            self.project(app, title=f"Sample {number}")
        before = app.projects.read()
        review = self.open(app)
        self.assertEqual(review["availableProjects"], 0)
        with self.assertRaisesRegex(ValueError, "16 projects"):
            self.apply(review, app=app)
        self.assertEqual(before, app.projects.read())

    def test_standard_and_disabled_history_leave_conversations_out(self):
        self.save()
        standard = self.workspace()
        for app in (standard, self.right):
            if app.profile_store:
                self.retention(app, enabled=False)
            review = self.open(app)
            self.assertEqual(review["omitted"], {"chats": 1, "expiredTurns": 0})
            self.assertFalse(any(i["kind"] == "chat" for i in review["items"]))
            result = self.apply(review, app=app)
            self.assertEqual(result["chats"], [])
            self.assertFalse(app.history.enabled)
            second = self.start(app, result["id"])
            self.assertFalse(second["history"])
            self.assertNotIn("Which angle?", json.dumps(second))
            if app is standard:
                self.save(second, app=app, dest=self.root / "session.aetherproject")
        standard.dispatch("clear", {})
        self.assertEqual(standard.projects.read()["projects"], [])
        self.assertFalse((self.root / "projects.json").exists())

    def test_stale_selection_and_token_cancellation(self):
        offer = self.start(self.left, self.uid)
        self.record(self.left, self.uid, "One more", self.chat)
        with self.assertRaisesRegex(ValueError, "changed"):
            self.save(offer)
        self.assertFalse(self.file.exists())
        self.save()
        for reason in ("cancel", "clear", "timer", "history", "revision"):
            review = self.open()
            if reason == "cancel":
                self.right.dispatch("project-transfer-cancel", {"token": review["token"]})
            elif reason == "clear":
                self.right.dispatch("clear", {})
            elif reason == "timer":
                with patch(
                    "aether.project_transfer.time.monotonic", return_value=time.monotonic() + 601
                ):
                    self.right.expire()
            elif reason == "history":
                self.retention(self.right, days=7)
            else:
                self.project(self.right, "Later")
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, "changed"):
                self.apply(review)
            self.assertFalse(self.right.dispatch("chat-history", {})["chats"])

    def test_retention_and_capacity_checked_before_any_write(self):
        self.retention(self.right, days=1)
        now = int(time.time())
        with patch("aether.chat_history.time.time", return_value=now + 86401):
            self.record(self.left, self.uid, "More recent", self.chat)
            self.save()
            preview = self.open()
            self.assertEqual(preview["omitted"]["expiredTurns"], 1)
            self.assertEqual(preview["items"][-1]["turns"][0]["question"], "More recent")
            with (
                patch("aether.chat_history._MAX_SAVED_BYTES", 20),
                self.assertRaisesRegex(ValueError, "full"),
            ):
                self.apply(preview)
            self.assertEqual(self.right.projects.read()["projects"], [])
        with patch("aether.chat_history.time.time", return_value=now + 2 * 86401):
            with self.assertRaisesRegex(ValueError, "expired"):
                self.apply(preview)
        self.assertIsNone(self.right.profile_store.read("chat-history.json"))

    def test_cancel_during_key_derivation_cannot_publish(self):
        offer = self.start(self.left, self.uid)
        derive = protected._new_archive

        def interrupted(*args, **kwargs):
            self.left.dispatch("project-transfer-cancel", {"token": offer["token"]})
            return derive(*args, **kwargs)

        with (
            patch("aether.protected._new_archive", side_effect=interrupted),
            self.assertRaises(ValueError),
        ):
            self.save(offer)
        self.assertFalse(self.file.exists())

    def test_superseded_file_read_leaves_newer_review_intact(self):
        self.save()
        read = transfer._read_project
        current = {}

        def interrupted(*args):
            current.update(self.start(self.right))
            return read(*args)

        with (
            patch("aether.project_transfer._read_project", side_effect=interrupted),
            self.assertRaisesRegex(ValueError, "changed"),
        ):
            self.open()
        self.assertEqual(self.right.project_transfers.pending.token, current["token"])
        self.assertIsNone(self.right.project_transfers.pending.document)
        self.assertEqual(self.right.projects.read()["projects"], [])

    def test_native_path_and_format_controls(self):
        with self.assertRaises(ValueError):
            self.save(dest=self.root / "project.txt")
        self.save()
        raw = self.file.read_bytes()
        with self.assertRaisesRegex(ValueError, "never"):
            self.save()
        self.assertEqual(raw, self.file.read_bytes())
        if os.name != "nt":
            alias = self.root / "other.aetherproject"
            alias.symlink_to(self.file)
            with self.assertRaises(ValueError):
                self.open(path=alias)
        self.file.write_bytes(raw[:-1])
        with self.assertRaises(ValueError):
            self.open()

    def test_length_limit_flag_travels_as_text_released_versions_accept(self):
        turn = {
            "id": secrets.token_hex(16),
            "question": "Which lens?",
            "answers": [
                {
                    "text": text,
                    "source": {"provider": "ollama", "model": "Waterline 1B", "identity": "local"},
                    **flag,
                }
                for text, flag in (("Start with a", {"truncated": True}), ("A long lens.", {}))
            ],
        }
        self.left.dispatch(
            "chat-record",
            {"id": secrets.token_hex(16), "project": self.uid, "turn": turn, "confirm": True},
        )
        self.save()
        data = transfer._read_project(self.file, self.password, self.left.providers)
        (sent,) = [
            t["answers"]
            for item in data["items"]
            if item["kind"] == "chat"
            for t in item["turns"]
            if t["question"] == "Which lens?"
        ]
        # Released importers accept exactly these three fields.
        self.assertTrue(all(set(a) == {"text", "provider", "model"} for a in sent))
        self.assertEqual(sent[0]["text"], "Start with a" + records.CUT_OFF)
        self.assertEqual(sent[1]["text"], "A long lens.")
        self.apply(self.open())
        (answers,) = [
            t["answers"]
            for chat in self.right.dispatch("chat-history", {})["chats"]
            for t in chat["turns"]
            if t["question"] == "Which lens?"
        ]
        self.assertEqual([a["text"] for a in answers], ["Start with a", "A long lens."])
        self.assertEqual([a.get("truncated") for a in answers], [True, None])
        # Importing the same file again still recognizes the chat.
        review = self.open()
        self.assertEqual({p["op"] for p in review["plans"]["merge"]}, {"skip"})

    def test_unexpected_documents_paths_and_chat_fields_are_rejected(self):
        offer = self.start(self.left, self.uid)
        original = {"format": records.FORMAT, "title": offer["title"], "items": offer["items"]}
        for index, extra in (
            (0, {"key": "wrong"}),
            (2, {"title": "../file.md"}),
            (4, {"draft": "x"}),
        ):
            doc = deepcopy(original)
            doc["items"][index].update(extra)
            with self.assertRaises(ValueError):
                records.validate(doc, self.left.providers)
        for changes in (
            {"identity": "machine"},
            {"text": ""},
            {"provider": "unknown"},
            {"model": "a\nb"},
        ):
            doc = deepcopy(original)
            doc["items"][-1]["turns"][0]["answers"][0].update(changes)
            with self.assertRaises(ValueError):
                records.validate(doc, self.left.providers)
        *_, sealed = protected._new_archive(
            "Transfer",
            self.password,
            {"project.json": original, "instructions.json": {"enabled": True}},
            magic=transfer._MAGIC,
        )
        self.file.write_bytes(sealed)
        with self.assertRaises(ValueError):
            self.open()

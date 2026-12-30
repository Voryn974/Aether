"""Resource checks, local timings, dependency review and guarded removal."""

import hashlib
import json
import os
import tempfile
import threading
import time
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from aether import chat_check, chat_limits, models
from aether.app import Workspace
from aether.genio import Call
from tests.test_models import GGUF, GIB, hardware


def install(hub, label="sample", source=GGUF, revision="a"):
    item = models._Artifact(
        "Example/Local",
        revision * 40,
        label + ".gguf",
        len(source),
        hashlib.sha256(source).hexdigest(),
        "chat",
        "mit",
    )
    hub._manifest(item.id).write_text(json.dumps(asdict(item)), encoding="utf-8")
    hub._path(item).write_bytes(source)
    return item


def timing_reply(tokens=48):
    return {
        "usage": {"completion_tokens": tokens},
        "choices": [{"message": {"content": "Private sample output"}}],
    }


def chat_check_request(uid, reuse=False):
    return {"id": uid, "reuse": reuse, "confirm": uid + (":running" if reuse else ":temporary")}


class LibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.app = Workspace(Path(tmp) / "library", isolated=True)
        self.addCleanup(self.app.close)
        self.api = self.app.dispatch
        self.hub = self.app.hub
        self.enterContext(
            patch.object(self.hub, "hardware", return_value=hardware(llama_server=True))
        )
        self.enterContext(patch.object(models, "_memory", return_value=(16 * GIB, 10 * GIB)))
        self.enterContext(patch.object(models, "cpu_capacity", return_value=3))
        self.first = install(self.hub)
        self.uid = self.first.id
        self.path = self.hub._path(self.first)

    def removal(self):
        state = self.api("library", {})
        record = next(row for row in state["inventory"] if row["id"] == self.uid)
        return {
            "id": self.uid,
            "confirm": self.uid,
            "stamp": record["stamp"],
            "revision": state["resources"]["revision"],
        }

    def wait(self, job):
        end = time.monotonic() + 8
        while time.monotonic() < end:
            result = self.api("status", job)
            if result["status"] != "running":
                return result
            time.sleep(0.01)
        self.fail("Local operation timed out")

    def test_references_rechecked_without_private_text(self):
        request = self.removal()
        self.api(
            "committee-groups-save", {"groups": [{"name": "Secret title", "members": [self.uid]}]}
        )
        project = {
            "title": "Project title",
            "brief": "Private details",
            "model": {"provider": "llama", "model": self.uid},
        }
        with patch.object(self.app, "projects", create=True) as projects:
            projects.read.return_value = {"projects": [project]}
            listing = self.api("library", {})
            resources = listing["resources"]
            self.assertEqual(resources["references"][self.uid], {"committees": 1, "projects": 1})
            self.assertNotIn("Secret title", json.dumps(listing))
            self.assertNotIn("Private details", json.dumps(listing))
            self.assertEqual(resources["budget"], 8 * GIB)
            self.assertEqual(resources["slots"], 3)
            self.assertEqual(listing["inventory"][0]["chatBytes"], chat_limits.memory(len(GGUF)))
            self.api("committee-groups-save", {"groups": []})
            with self.assertRaisesRegex(ValueError, "project defaults"):
                self.api("remove", request)
        self.assertTrue(self.path.exists())
        self.assertTrue(self.api("remove", request)["removed"])
        self.assertFalse(self.path.exists())
        self.assertFalse(self.hub._manifest(self.uid).exists())

    def test_changed_file_and_missing_or_forged_review_refused(self):
        request = self.removal()
        for candidate in (
            {"id": self.uid, "confirm": self.uid},
            {**request, "stamp": "0" * 64},
            {**request, "revision": "0" * 64},
            {key: value for key, value in request.items() if key != "revision"},
            {**request, "path": "anything"},
            {**request, "confirm": True},
        ):
            with self.assertRaises(ValueError):
                self.api("remove", candidate)
        replacement = self.path.with_suffix(".replacement")
        replacement.write_bytes(GGUF)
        os.replace(replacement, self.path)
        with self.assertRaisesRegex(ValueError, "changed"):
            self.api("remove", request)
        self.assertTrue(self.path.exists())

    def test_removed_verified_peer_invalidates_inflight_confirmation(self):
        second = install(self.hub, label="sample-peer", revision="b")
        verification = self.wait(
            self.api(
                "check-copies",
                {
                    "ids": [self.uid, second.id],
                    "confirm": self.first.sha256,
                },
            )
        )
        self.assertEqual(verification["status"], "done")
        request = self.removal()
        peer = self.hub._path(second)
        peer.rename(peer.with_suffix(".moved"))
        with self.assertRaisesRegex(ValueError, "Library changed"):
            self.api("remove", request)
        self.assertTrue(self.path.exists())
        self.assertTrue(self.hub._manifest(self.uid).exists())
        self.assertNotEqual(self.removal()["revision"], request["revision"])
        self.assertEqual(self.removal()["stamp"], request["stamp"])

    def test_other_file_metadata_changes_invalidate_reviewed_dependencies(self):
        other = install(self.hub, "other", GGUF + b"data")
        request = self.removal()
        manifest = self.hub._manifest(other.id)
        replacement = manifest.with_suffix(".replacement")
        replacement.write_bytes(manifest.read_bytes())
        os.replace(replacement, manifest)
        with self.assertRaisesRegex(ValueError, "Library changed"):
            self.api("remove", request)
        self.assertTrue(self.path.exists())

    def test_shared_hardlink_is_never_removed(self):
        for target in (self.path, self.hub._manifest(self.uid)):
            other = target.with_suffix(".link")
            try:
                os.link(target, other)
            except OSError:
                self.skipTest("Hard links unavailable")
            self.assertTrue(self.api("library", {})["inventory"][0]["shared"])
            with self.assertRaisesRegex(ValueError, "Shared"):
                self.api("remove", self.removal())
            self.assertEqual(other.read_bytes(), target.read_bytes())
            other.unlink()

    def test_model_operations_serialize(self):
        release = threading.Event()
        self.addCleanup(release.set)
        with self.app.lock:
            self.app.jobs.submit("media", "", lambda *_: release.wait(4))
        for action, request in (
            ("remove", self.removal()),
            ("chat-check", chat_check_request(self.uid)),
            ("check-copies", {"ids": [self.uid, "a" * 64], "confirm": self.first.sha256}),
        ):
            with self.assertRaises(ValueError):
                self.api(action, request)
        self.assertTrue(self.path.exists())

    def test_duplicate_verification_reads_actual_bytes(self):
        second = install(self.hub, "second")
        request = {"ids": [self.uid, second.id], "confirm": self.first.sha256}
        with patch.object(models, "_open", side_effect=AssertionError("No network")):
            response = self.wait(self.api("check-copies", request))
            self.assertEqual(response["status"], "done")
            self.assertEqual(response["result"]["verified"][self.uid], self.removal()["stamp"])
            self.hub._path(second).write_bytes(b"x" * len(GGUF))
            response = self.wait(self.api("check-copies", request))
            self.assertEqual(response["status"], "error")
            self.assertNotIn("result", response)
            self.assertTrue(self.path.exists())
            self.assertTrue(self.hub._path(second).exists())
        for fields in (
            {"ids": [self.uid, self.uid]},
            {"ids": [self.uid]},
            {"confirm": False},
            {"url": "ignored"},
            {"ids": [self.uid, {}]},
        ):
            with self.assertRaises(ValueError):
                self.api("check-copies", {**request, **fields})

    def runtime(self, running=False):
        current = {"id": self.uid, "status": "tested", "model": "aether-local"} if running else None

        def start(uid, cancelled, progress):
            nonlocal current
            self.assertEqual(uid, self.uid)
            self.assertFalse(cancelled())
            self.assertIsNone(current)
            current = {"id": uid, "status": "tested", "model": "aether-local"}
            progress(100)

        def stop():
            nonlocal current
            current = None

        self.enterContext(patch.object(self.hub, "running", side_effect=lambda: current))
        self.enterContext(patch.object(self.hub, "local_key", return_value="synthetic-local"))
        self.enterContext(patch.object(self.hub, "start", side_effect=start))
        self.enterContext(patch.object(self.hub, "stop", side_effect=stop))

    def test_fixed_benchmark_only_returns_measurements(self):
        self.runtime()
        with (
            patch.object(Call, "send", autospec=True, return_value=timing_reply()) as send,
            patch.object(chat_check.time, "perf_counter", side_effect=[1.0, 3.0, 7.0]),
        ):
            response = self.wait(self.api("chat-check", chat_check_request(self.uid)))
        self.assertEqual(response["status"], "done")
        self.assertEqual(
            response["result"],
            {
                "id": self.uid,
                "reused": False,
                "tokens": 48,
                "requestSeconds": 4,
                "loadSeconds": 2,
                "tokensPerSecond": 12,
            },
        )
        self.assertIsNone(self.hub.running())
        call, path, body = send.call_args.args
        self.assertEqual(call.provider, "llama")
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(body["messages"], [{"role": "user", "content": chat_check.PROMPT}])
        self.assertEqual(body["max_tokens"], 48)
        self.assertFalse(body["stream"])
        self.assertNotIn("Private sample", json.dumps(response))

    def test_explicit_running_reuse_and_expected_unload(self):
        self.runtime(True)
        with self.assertRaisesRegex(ValueError, "Unload"):
            self.api("chat-check", chat_check_request(self.uid))
        with patch.object(Call, "send", return_value=timing_reply(12)):
            result = self.wait(self.api("chat-check", chat_check_request(self.uid, True)))["result"]
        self.assertEqual(result["loadSeconds"], 0)
        self.assertTrue(result["reused"])
        self.assertTrue(self.hub.running())
        with self.assertRaisesRegex(ValueError, "changed"):
            self.api("stop", {"expected": "a" * 64})
        self.api("stop", {"expected": self.uid})
        self.assertIsNone(self.hub.running())
        with self.assertRaisesRegex(ValueError, "changed"):
            self.api("chat-check", chat_check_request(self.uid, True))

    def test_malformed_timing_or_cancellation_always_unloads_temporary_model(self):
        self.runtime()
        for response in (
            timing_reply(True),
            timing_reply(0),
            timing_reply(49),
            {},
            {"choices": []},
            timing_reply(None),
        ):
            with patch.object(Call, "send", return_value=response):
                task = self.api("chat-check", chat_check_request(self.uid))
                self.assertEqual(self.wait(task)["status"], "error")
                self.assertIsNone(self.hub.running())
        started = threading.Event()

        def delayed(call, *_, **__):
            started.set()
            deadline = time.monotonic() + 4
            while not call.cancelled() and time.monotonic() < deadline:
                time.sleep(0.01)
            call.check()
            return timing_reply()

        with patch.object(Call, "send", autospec=True, side_effect=delayed):
            task = self.api("chat-check", chat_check_request(self.uid))
            self.assertTrue(started.wait(2))
            with self.assertRaises(ValueError):
                self.api("remove", self.removal())
            self.api("cancel", task)
            self.assertEqual(self.wait(task)["status"], "error")
            self.assertIsNone(self.hub.running())

    def test_payload_and_resource_limits(self):
        request = chat_check_request(self.uid)
        for changes in (
            {"reuse": 1},
            {"confirm": self.uid},
            {"id": {}},
            {"prompt": "private"},
            {"tokens": 4096},
        ):
            with self.assertRaises(ValueError):
                self.api("chat-check", {**request, **changes})
        with patch.object(models, "_memory", return_value=(GIB, GIB)):
            with self.assertRaisesRegex(ValueError, "RAM"):
                self.api("chat-check", request)

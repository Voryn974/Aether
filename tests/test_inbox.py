"""Read-only Inbox lifecycle tests. All providers are simulated in a temporary profile."""

import json
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from aether import generation, inbox_remote, inbox_twilio
from aether.app import Workspace


class InboxSessionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = self.workspace()
        self.api = self.app.dispatch

        # Stand-ins are generated solely for these local checks and have no external account.
        self.marker = uuid4().hex
        self.channel = "C" + uuid4().hex[:10].upper()
        self.response = {
            "messages": [
                {
                    "source": "Gmail",
                    "id": "message-" + uuid4().hex,
                    "subject": "Test workshop",
                    "sender": "Test sender",
                    "text": "Test message " + uuid4().hex,
                    "date": "2025-07-07T00:00:00+00:00",
                }
            ],
            "warnings": [],
        }
        self.read = self.enterContext(
            patch.object(inbox_remote, "fetch_messages", return_value=self.response)
        )
        self.twilio = self.enterContext(
            patch.object(inbox_twilio, "fetch_twilio", return_value=self.response)
        )
        ai = self.enterContext(patch.object(generation, "generate"))
        self.addCleanup(ai.assert_not_called)

    def workspace(self, suffix="session", **kwargs):
        root = self.root / suffix
        app = Workspace(root / "models", data_root=root / "data", **kwargs)
        self.addCleanup(lambda: None if app.closed else app.close())
        return app

    def request(self, service="gmail", **edits):
        return {
            "service": service,
            "confirm": service,
            "token": self.marker,
            "interval": 0,
            "channel": self.channel if service == "slack" else "",
            "limit": 10,
            **edits,
        }

    def enable(self):
        return self.api("privacy", {"inbox": True})

    def connect(self, service="gmail", **edits):
        return self.api("inbox-connect", self.request(service, **edits))["connection"]

    def poll(self, connection, manual=True):
        return self.api("inbox-poll", {"connection": connection, "manual": manual})

    def wait_for_result(self, ticket):
        with self.app.lock:
            job = self.app.jobs.get(ticket["id"])
        job.thread.join(3)
        self.assertFalse(job.thread.is_alive(), "Simulated inbox worker did not finish")
        return job

    def collect(self, connection, ticket):
        self.wait_for_result(ticket)
        return self.api("inbox-status", {"connection": connection, **ticket})

    def test_external_permissions_are_independent_and_default_off(self):
        self.assertFalse(self.api("state", {})["inbox"])
        with self.assertRaises(ValueError):
            self.api("privacy", {"inbox": 1})
        self.api("privacy", {"cloud": True, "downloads": True, "markets": True})
        with self.assertRaises(ValueError):
            self.connect()
        self.assertFalse(
            self.api("privacy", {"cloud": False, "downloads": False, "markets": False})["inbox"]
        )
        state = self.enable()
        self.assertTrue(state["inbox"])
        self.assertFalse(state["cloud"] or state["downloads"] or state["markets"] or state["keys"])
        uid = self.connect()
        self.read.assert_not_called()
        self.api("privacy", {"cloud": True})
        self.api("privacy", {"cloud": False})
        self.assertEqual(self.collect(uid, self.poll(uid))["result"], self.response)
        self.assertEqual(self.read.call_count, 1)

    def test_consent_and_connection_options_are_checked_before_registration(self):
        self.enable()
        for change in (
            {"confirm": None},
            {"confirm": True},
            {"confirm": "outlook"},
            {"token": ""},
            {"token": None},
            {"channel": "mailbox"},
            {"limit": True},
            {"limit": 0},
            {"limit": 31},
            {"interval": False},
            {"interval": 15},
            {"interval": "60"},
            {"service": "other", "confirm": "other"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.api("inbox-connect", {**self.request(), **change})
        self.assertFalse(self.app.inbox._connections)
        self.read.assert_not_called()
        self.twilio.assert_not_called()

    def test_opaque_handles_are_local_to_a_session_and_absent_from_files(self):
        self.enable()
        info = self.api("inbox-connect", self.request("slack"))
        self.assertEqual(set(info), {"connection", "service", "interval", "limit"})
        uid = info["connection"]
        self.assertRegex(uid, r"^[A-Za-z0-9_-]{20,}$")
        connection = self.app.inbox._connections[uid]
        for private in (self.marker, self.channel):
            self.assertNotIn(private, json.dumps(info) + repr(connection))
        ticket = self.poll(uid)
        self.assertEqual(set(ticket), {"id"})
        self.assertNotEqual(ticket["id"], uid)
        self.assertEqual(self.collect(uid, ticket)["result"], self.response)
        state = json.dumps(self.api("state", {}))
        self.app.close()
        files = b"".join(file.read_bytes() for file in self.root.rglob("*") if file.is_file())
        for value in (
            self.marker,
            self.channel,
            uid,
            ticket["id"],
            self.response["messages"][0]["text"],
        ):
            self.assertNotIn(value, state)
            self.assertNotIn(value.encode(), files)
        self.assertEqual((connection.token, connection.channel), ("", ""))
        restarted = self.workspace()
        self.assertFalse(restarted.dispatch("state", {})["inbox"])
        restarted.dispatch("privacy", {"inbox": True})
        with self.assertRaises(ValueError):
            restarted.dispatch("inbox-poll", {"connection": uid, "manual": True})

    def test_result_belongs_to_one_connection_and_is_collected_once(self):
        self.enable()
        first, other = self.connect(), self.connect("outlook")
        ticket = self.poll(first)
        self.wait_for_result(ticket)
        with self.assertRaises(ValueError):
            self.api("status", ticket)
        with self.assertRaises(ValueError):
            self.api("market-status", ticket)
        with self.assertRaises(ValueError):
            self.api("inbox-status", {"connection": other, **ticket})
        with self.assertRaises(ValueError):
            self.api("inbox-status", {"connection": first, "id": uuid4().hex})
        body = {"connection": first, **ticket}
        self.assertEqual(
            self.api("inbox-status", body), {"status": "done", "result": self.response}
        )
        with self.assertRaises(ValueError):
            self.api("inbox-status", body)
        self.assertNotIn(ticket["id"], self.app.jobs.tasks)

    def test_account_limits_and_duplicate_registration(self):
        self.enable()
        first = self.connect()
        with self.assertRaises(ValueError):
            self.connect(limit=5, interval=60)
        for _ in range(7):
            self.connect(token=uuid4().hex)
        self.assertEqual(len(self.app.inbox._connections), 8)
        with self.assertRaises(ValueError):
            self.connect(token=uuid4().hex)
        self.api("inbox-disconnect", {"connection": first})
        self.assertNotEqual(first, self.connect())
        self.read.assert_not_called()

    def test_manual_consent_and_service_cooldowns(self):
        self.enable()
        # Only the connection clock moves. Worker threads and expiry use real time.
        clock = Mock(return_value=1000.0)
        with patch("aether.inbox.time", SimpleNamespace(monotonic=clock)):
            for service, interval, seconds in [
                ("gmail", 0, 10),
                ("slack", 0, 60),
                ("gmail", 60, 60),
                ("outlook", 120, 120),
                ("gmail", 300, 300),
                ("slack", 600, 600),
            ]:
                with self.subTest(service=service, interval=interval):
                    uid = self.connect(service, interval=interval, token=uuid4().hex)
                    if interval == 0:
                        for manual in (False, 1, None):
                            with self.assertRaises(ValueError):
                                self.poll(uid, manual)
                    self.collect(uid, self.poll(uid, manual=not interval))
                    count = self.read.call_count
                    self.assertEqual(self.poll(uid), {"after": seconds})
                    clock.return_value += seconds - 1
                    self.assertEqual(self.poll(uid), {"after": 1})
                    self.assertEqual(count, self.read.call_count)
                    clock.return_value += 1
                    self.collect(uid, self.poll(uid))
                    self.assertEqual(count + 1, self.read.call_count)

    def test_twilio_routes_to_its_read_only_adapter(self):
        self.enable()
        # The provider-specific validator and credential grammar have separate unit tests.
        with patch.object(inbox_twilio, "validate_twilio") as validate:
            uid = self.connect("whatsapp", channel="simulated-account")
        validate.assert_called_once_with("whatsapp", self.marker, "simulated-account", 10)
        self.collect(uid, self.poll(uid))
        self.assertEqual(
            self.twilio.call_args.args[:4], ("whatsapp", self.marker, "simulated-account", 10)
        )
        self.read.assert_not_called()

    def test_offline_launch_isolation_and_session_lock(self):
        for mode in ("isolated", "offline"):
            with self.subTest(mode=mode):
                app = self.workspace(mode, **{mode: True})
                self.assertTrue(app.dispatch("state", {})["locked"])
                with self.assertRaises(ValueError):
                    app.dispatch("privacy", {"inbox": True})
                with self.assertRaises(ValueError):
                    app.dispatch("inbox-connect", self.request())
        self.enable()
        self.connect()
        with self.assertRaises(ValueError):
            self.api("lock", {"confirm": False})
        self.assertTrue(self.app.inbox._connections)
        locked = self.api("lock", {"confirm": True})
        self.assertTrue(locked["locked"])
        self.assertFalse(locked["inbox"] or self.app.inbox._connections)
        self.api("clear", {})
        with self.assertRaises(ValueError):
            self.enable()
        self.read.assert_not_called()

    def test_uncollected_response_is_removed_on_disconnect(self):
        self.enable()
        first, other = self.connect(), self.connect("outlook")
        ticket = self.poll(first)
        self.wait_for_result(ticket)
        self.api("inbox-disconnect", {"connection": first})
        self.assertNotIn(ticket["id"], self.app.jobs.tasks)
        with self.assertRaises(ValueError):
            self.api("inbox-status", {"connection": first, **ticket})
        self.assertEqual(self.collect(other, self.poll(other))["result"], self.response)

    def test_expired_response_does_not_block_a_later_poll(self):
        self.enable()
        for maintenance_tick in (False, True):
            with self.subTest(maintenance_tick=maintenance_tick):
                uid = self.connect(token=uuid4().hex)
                old = self.poll(uid)
                job = self.wait_for_result(old)
                with self.app.lock:
                    job.done = time.monotonic() - 301
                    self.app.inbox._connections[uid].next_poll = 0
                if maintenance_tick:
                    self.app.expire()
                new = self.poll(uid)
                self.assertNotIn(old["id"], self.app.jobs.tasks)
                with self.assertRaises(ValueError):
                    self.api("inbox-status", {"connection": uid, **old})
                self.assertEqual(self.collect(uid, new)["result"], self.response)

    def test_permission_revocation_between_result_expiry_and_housekeeping(self):
        self.enable()
        uid, other = self.connect(), self.connect("outlook")
        connections = [self.app.inbox._connections[key] for key in (uid, other)]
        ticket = self.poll(uid)
        job = self.wait_for_result(ticket)
        # A user can disable Inbox before the next desktop maintenance tick.
        with self.app.lock:
            job.done = time.monotonic() - 301
        state = self.api("privacy", {"inbox": False})
        self.assertFalse(state["inbox"])
        self.assertFalse(self.app.inbox._connections)
        self.assertFalse(any(item.token for item in connections))
        self.assertNotIn(ticket["id"], self.app.jobs.tasks)

    def test_failed_refresh_hides_transport_details_and_permits_manual_retry(self):
        self.enable()
        uid = self.connect()
        self.read.side_effect = [OSError(self.marker), self.response]
        clock = Mock(return_value=1000)
        with patch("aether.inbox.time", SimpleNamespace(monotonic=clock)):
            result = self.collect(uid, self.poll(uid))
            self.assertEqual(result["status"], "error")
            self.assertNotIn(self.marker, json.dumps(result))
            self.assertEqual(self.poll(uid), {"after": 10})
            clock.return_value += 10
            self.assertEqual(self.collect(uid, self.poll(uid))["result"], self.response)
            self.assertEqual(self.read.call_count, 2)

    def test_idle_expiry_resets_permissions_and_drops_connections(self):
        self.enable()
        uid = self.connect()
        connection = self.app.inbox._connections[uid]
        self.assertTrue(self.app.reset_permissions())
        self.assertFalse(self.app.reset_permissions())
        self.assertFalse(self.api("state", {})["inbox"])
        self.assertFalse(connection.token)
        self.enable()
        with self.assertRaises(ValueError):
            self.poll(uid)
        self.read.assert_not_called()

    def test_desktop_idle_timer_clears_the_session_connection(self):
        try:
            from aether.desktop import Protocol
        except ModuleNotFoundError as exc:
            if not (exc.name or "").startswith("PySide6"):
                raise
            self.skipTest("Desktop protocol requires Qt.")
        self.enable()
        self.connect()
        handler = SimpleNamespace(
            app=self.app,
            session=SimpleNamespace(locked=False),
            voice=Mock(),
            expired=Mock(),
            last_activity=time.monotonic() - 1200,
        )
        Protocol.maintain(handler)
        handler.expired.emit.assert_not_called()
        self.assertTrue(self.app.inbox._connections)
        handler.last_activity = time.monotonic() - 1801
        Protocol.maintain(handler)
        handler.expired.emit.assert_called_once_with()
        self.assertFalse(self.app.inbox._connections)
        self.assertFalse(self.api("state", {})["inbox"])

    def test_only_one_poll_is_admitted_when_timer_and_manual_refresh_overlap(self):
        self.enable()
        uid = self.connect(interval=60)
        start = threading.Barrier(2)

        def submit(manual):
            start.wait(timeout=3)
            try:
                return self.poll(uid, manual)
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, [True, False]))
        self.assertEqual(results.count(None), 1)
        ticket = next(result for result in results if result)
        self.assertEqual(self.collect(uid, ticket)["result"], self.response)
        self.read.assert_called_once()

    def test_revoke_during_read_discards_a_late_result(self):
        for action in ("disconnect", "disable", "expire", "clear", "lock"):
            with self.subTest(action=action):
                self.enable()
                uid = self.connect("slack")
                connection = self.app.inbox._connections[uid]
                started = threading.Event()
                release = threading.Event()

                def delayed(*args):
                    started.set()
                    release.wait(3)
                    return self.response

                self.read.side_effect = delayed
                ticket = self.poll(uid)
                try:
                    self.assertTrue(started.wait(2))
                    with self.app.lock:
                        job = self.app.jobs.get(ticket["id"])
                    pending = self.api("inbox-status", {"connection": uid, **ticket})
                    self.assertEqual(pending["status"], "running")
                    self.assertNotIn(self.marker, json.dumps(pending))
                    with self.assertRaises(ValueError):
                        self.api("status", ticket)
                    if action == "disconnect":
                        self.api("inbox-disconnect", {"connection": uid})
                    elif action == "disable":
                        self.api("privacy", {"inbox": False})
                    elif action == "expire":
                        self.app.reset_permissions()
                    elif action == "clear":
                        self.api("clear", {})
                    else:
                        self.api("lock", {"confirm": True})
                    self.assertTrue(job.stop.is_set())
                    self.assertEqual((connection.token, connection.channel), ("", ""))
                    self.assertNotIn(uid, self.app.inbox._connections)
                finally:
                    release.set()
                job.thread.join(3)
                self.assertFalse(job.thread.is_alive())
                self.assertIsNone(job.result)
                with self.assertRaises(ValueError):
                    self.api("inbox-status", {"connection": uid, **ticket})


if __name__ == "__main__":
    unittest.main()

"""Only simulated recipients, synthetic text and in-memory keys in temporary profiles."""

import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

from aether import generation, headlines, inbox_remote, market, models
from aether.app import Workspace
from aether.genio import CLOUD_HOSTS
from aether.network_monitor import RequestMonitor, destination
from tests.privacy_support import reviewed
from tests.test_cloud_models import REPLIES, reply


class CloudTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.app = Workspace(root / "models", data_root=root / "profile")
        self.addCleanup(self.app.close)
        self.api = self.app.dispatch
        self.api("privacy", {"cloud": True})
        self.api("key", {"provider": "openai", "key": "synthetic-session-value"})
        self.prompt = {
            "provider": "openai",
            "confirm": "openai",
            "mode": "chat",
            "model": self.app.providers["openai"]["modes"]["chat"][0],
            "prompt": "Synthetic local detail for review.",
        }
        self.send = self.enterContext(
            patch.object(generation, "generate", return_value={"text": "ok"})
        )

    def wait(self, ticket):
        self.app.jobs.get(ticket["id"]).thread.join(timeout=4)
        return self.api("status", ticket)

    def allow(self, feature, value):
        return self.api("cloud-feature", {"feature": feature, "allow": value, "confirm": True})

    def test_local_handoffs_do_not_offer_an_independent_cloud_permission(self):
        self.assertNotIn("linked", {row["id"] for row in self.api("state", {})["features"]})
        with self.assertRaisesRegex(ValueError, "supported cloud feature"):
            reviewed(self.api, self.prompt, "linked")
        self.send.assert_not_called()

    def test_approval_required_once_bound_to_exact_feature_and_text(self):
        with self.assertRaises(ValueError):
            self.api("generate", self.prompt)
        for edits in ({"prompt": "Changed."}, {"feature": "agents"}, {"role": "Skeptic"}):
            approved = reviewed(self.api, self.prompt)
            with self.assertRaises(ValueError):
                self.api("generate", {**approved, **edits})
            with self.assertRaises(ValueError):
                self.api("generate", approved)
        self.send.assert_not_called()
        approved = reviewed(self.api, self.prompt)
        self.assertEqual(self.wait(self.api("generate", approved))["status"], "done")
        with self.assertRaises(ValueError):
            self.api("generate", approved)
        self.send.assert_called_once()
        self.assertEqual(self.send.call_args.args[0]["prompt"], self.prompt["prompt"])
        self.assertNotIn("feature", self.send.call_args.args[0])
        self.assertNotIn("approval", self.send.call_args.args[0])

    def test_earlier_messages_need_their_own_exact_approval(self):
        turns = [
            {"role": "user", "content": "First question \n"},
            {"role": "assistant", "content": "  First answer"},
        ]
        # Unreviewed turns stop the request. They are never dropped or sent.
        for changed in (
            turns,
            [turns[0], {**turns[1], "content": "Changed"}],
            turns * 2,
            [],
        ):
            approved = reviewed(
                self.api, self.prompt if changed is turns else {**self.prompt, "earlier": turns}
            )
            with self.assertRaisesRegex(ValueError, "Review this request again"):
                self.api("generate", {**approved, "earlier": changed})
            with self.assertRaises(ValueError):
                self.api("generate", approved)
        self.send.assert_not_called()
        approved = reviewed(self.api, {**self.prompt, "earlier": turns})
        self.wait(self.api("generate", approved))
        self.assertEqual(self.send.call_args.args[0]["earlier"], turns)
        with self.assertRaises(ValueError):
            self.api("generate", approved)
        # An empty list means the same as no earlier messages and is absent from the call.
        self.wait(self.api("generate", {**reviewed(self.api, self.prompt), "earlier": []}))
        self.assertNotIn("earlier", self.send.call_args.args[0])
        self.assertEqual(self.send.call_count, 2)

    def test_earlier_messages_are_bounded_and_limited_to_assistant(self):
        user = {"role": "user", "content": "Question"}
        answer = {"role": "assistant", "content": "Answer"}
        for rows in (
            "Question",
            [user],
            [answer, user],
            [user, user],
            [{**user, "role": "system"}, answer],
            [{**user, "note": "hidden"}, answer],
            [user, {**answer, "content": " "}],
            [user, {**answer, "content": 1}],
            [user, answer] * 7,
            [user, {**answer, "content": "x" * 40000}],
        ):
            with self.subTest(rows=str(rows)[:60]), self.assertRaises(ValueError):
                reviewed(self.api, {**self.prompt, "earlier": rows})
        for feature in ("agents", "committee", "inbox"):
            with self.assertRaises(ValueError):
                reviewed(self.api, {**self.prompt, "earlier": [user, answer]}, feature)
        self.assertFalse(self.app.reviews._grants)
        self.send.assert_not_called()

    def test_features_match_operation_and_cancel_only_matching_work(self):
        blocked = reviewed(self.api, self.prompt, "vault")
        normal = reviewed(self.api, self.prompt, "chat")
        self.allow("vault", False)
        with self.assertRaisesRegex(ValueError, "Obsidian"):
            self.api("generate", blocked)
        with self.assertRaisesRegex(ValueError, "Obsidian"):
            reviewed(self.api, self.prompt, "vault")
        with self.assertRaises(ValueError):
            reviewed(self.api, self.prompt, "studio-image")
        self.allow("vault", True)
        with self.assertRaises(ValueError):
            self.api("generate", blocked)
        self.wait(self.api("generate", normal))
        self.send.assert_called_once()
        self.allow("provider-models", False)
        with self.assertRaisesRegex(ValueError, "blocked"):
            self.api("cloud-model-list", {"provider": "openai", "confirm": "openai"})

    def test_feature_revocation_interrupts_only_its_workers(self):
        release = threading.Event()
        self.addCleanup(release.set)
        self.send.side_effect = lambda *args, **kwargs: release.wait(2) and {"text": "done"}
        blocked = self.api("generate", reviewed(self.api, self.prompt, "committee"))
        survivor = self.api("generate", reviewed(self.api, self.prompt, "agents"))
        self.allow("committee", False)
        self.assertTrue(self.app.jobs.get(blocked["id"]).stop.is_set())
        self.assertFalse(self.app.jobs.get(survivor["id"]).stop.is_set())
        release.set()
        self.assertEqual(self.wait(blocked)["status"], "error")
        self.assertEqual(self.wait(survivor)["status"], "done")

    def test_media_feature_and_voice_must_match(self):
        info = self.app.providers["openai"]
        for mode in ("image", "speech"):
            request = {**self.prompt, "mode": mode, "model": info["modes"][mode][0]}
            if mode == "speech":
                request["options"] = {"voice": info["voices"][0]}
                granted = reviewed(self.api, request, "studio-speech")
                with self.assertRaises(ValueError):
                    self.api("generate", {**granted, "options": {"voice": info["voices"][1]}})
            self.allow("studio-" + mode, False)
            for feature in ("chat", "studio-" + mode):
                with self.assertRaises(ValueError):
                    reviewed(self.api, request, feature)
        self.send.assert_not_called()

    def test_approval_invalidated_on_clear_expiry_or_key_replacement(self):
        for change in ("clear", "expire", "remove", "release", "timeout"):
            req = reviewed(self.api, self.prompt, "inbox")
            if change == "clear":
                self.api("clear", {})
            elif change == "expire":
                self.app.reset_permissions()
            elif change == "remove":
                self.api("key", {"provider": "openai", "key": ""})
            elif change == "release":
                self.api("cloud-release", {"approvals": [req["approval"]]})
            elif change == "timeout":
                with patch("aether.privacy.time.monotonic", return_value=float("inf")):
                    self.app.reviews.prune()
            if not self.app.keys:
                self.api("privacy", {"cloud": True})
                self.api("key", {"provider": "openai", "key": "synthetic-session-value"})
            with self.assertRaises(ValueError):
                self.api("generate", req)
        self.send.assert_not_called()

    def test_market_grants_validate_order_role_and_approved_prompt_prefix(self):
        def row(role):
            return {
                "provider": "openai",
                "model": self.prompt["model"],
                "mode": "chat",
                "role": role,
                "effort": "default",
                "voice": "",
                "prefix": f"You are the {role} on a market research team.\n\nReviewed question",
            }

        def approve(*roles, feature="market", confirm=True):
            return self.api(
                "cloud-approve",
                {
                    "feature": feature,
                    "round": True,
                    "confirm": confirm,
                    "recipients": [row(role) for role in roles],
                },
            )["approvals"]

        for roles in ((), ("Chief", "Scout"), ("Scout", "Scout"), ("Unknown",), ("Chief",) * 7):
            with self.assertRaises(ValueError):
                approve(*roles)
        with self.assertRaises(ValueError):
            approve("Scout", feature="agents")
        with self.assertRaises(ValueError):
            approve("Scout", confirm=1)
        scout, news, chief = approve("Scout", "News", "Chief")

        def send(role, token, question=None):
            prefix = row(role)["prefix"] if question is None else question
            return self.api(
                "generate",
                {
                    **self.prompt,
                    "role": role,
                    "feature": "market",
                    "approval": token,
                    "prompt": prefix + "\n\nSample public observations",
                },
            )

        self.wait(send("Scout", scout))
        with self.assertRaises(ValueError):
            send("Scout", scout)
        with self.assertRaises(ValueError):
            send("News", news, "Different feedback")
        with self.assertRaises(ValueError):
            send("Charts", chief)
        self.send.assert_called_once()

    def test_monitor_no_payload_and_transport_attempts_only(self):
        # A synthetic function in place of a transport never becomes a network event.
        self.wait(self.api("generate", reviewed(self.api, self.prompt)))
        self.assertFalse(self.api("request-monitor", {})["requests"])
        self.allow("chat", False)
        with self.assertRaises(ValueError):
            reviewed(self.api, self.prompt)
        self.assertFalse(self.api("request-monitor", {})["requests"])
        with patch("http.client.HTTPSConnection") as https:
            reply(https, REPLIES["openai"])
            with self.app.jobs.monitor.tracking("chat", "Assistant", lambda: False):
                generation.Call("openai", "synthetic-session-value").send(
                    "/v1/responses?synthetic-path", {"prompt": self.prompt["prompt"]}
                )
        events = self.api("request-monitor", {})["requests"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["host"], CLOUD_HOSTS["openai"])
        self.assertEqual(events[0]["feature"], "Assistant")
        self.assertEqual(events[0]["route"], "Direct")
        for sensitive in ("synthetic-path", "synthetic-session-value", self.prompt["prompt"]):
            self.assertNotIn(sensitive, json.dumps(events))
        with self.assertRaises(ValueError):
            self.api("request-monitor-clear", {})
        self.api("request-monitor-clear", {"confirm": True})
        self.assertFalse(self.api("request-monitor", {})["requests"])

    def test_monitor_tracks_real_worker_scopes_for_each_cloud_provider(self):
        for provider, host in CLOUD_HOSTS.items():
            self.api("key", {"provider": provider, "key": "synthetic"})
            with patch("http.client.HTTPSConnection") as https:
                reply(https, {"data": [], "models": []})
                self.wait(self.api("cloud-model-list", {"provider": provider, "confirm": provider}))
                self.assertTrue(https.called)
            event = self.api("request-monitor", {})["requests"][0]
            self.assertEqual((event["host"], event["feature"]), (host, "Provider model lists"))
        self.api("clear", {})
        self.assertFalse(self.api("request-monitor", {})["requests"])


class MonitorTests(unittest.TestCase):
    def test_local_history_bound_and_cleared_before_late_workers(self):
        monitor = RequestMonitor()
        with monitor.tracking("inbox", "", lambda: False):
            for _ in range(120):
                destination("gmail.googleapis.com")
            destination("https://example.org/secret?part=message")
            self.assertEqual(len(monitor.rows()), 100)
            self.assertEqual(monitor.rows()[0]["host"], "gmail.googleapis.com")
            monitor.clear()
            destination("gmail.googleapis.com")
            self.assertEqual(len(monitor.rows()), 1)
            monitor.clear(session=True)
            destination("gmail.googleapis.com")
        destination("gmail.googleapis.com")
        self.assertEqual(monitor.rows(), [])

    def test_approved_http_routes_are_recorded_without_provider_fields(self):
        monitor = RequestMonitor()
        with (
            monitor.tracking("inbox", "", lambda: False),
            patch.object(inbox_remote, "_DirectHTTPS") as transport,
        ):
            transport.return_value.connect.side_effect = TimeoutError()
            with self.assertRaises(ValueError):
                inbox_remote._get(
                    "gmail.googleapis.com",
                    inbox_remote._GMAIL_LIST + "10",
                    "Bearer synthetic",
                    lambda: False,
                )
        with (
            monitor.tracking("markets", "", lambda: False),
            patch.object(market, "MarketProxyHTTPS") as transport,
        ):
            transport.return_value.connect.side_effect = TimeoutError()
            with self.assertRaises(ValueError):
                market._public_json(
                    market._SENTIMENT, market._INDEX_PATH, lambda: False, proxy=True
                )
        with (
            monitor.tracking("headlines", "", lambda: False),
            patch.object(headlines, "DirectHTTPS") as transport,
        ):
            transport.return_value.connect.side_effect = TimeoutError()
            with self.assertRaises(ValueError):
                headlines.read_headlines(lambda: False)
        with (
            monitor.tracking("download", "", lambda: False),
            patch.object(urllib.request.HTTPSHandler, "https_open"),
        ):
            tls = models._ModelTLS()
            for host in sorted(models._HOSTS):
                tls.https_open(urllib.request.Request("https://" + host + "/sensitive"))
            with self.assertRaises(RuntimeError):
                tls.https_open(urllib.request.Request("https://invalid.example/sensitive"))
        events = monitor.rows()
        self.assertEqual(
            {e["host"] for e in events},
            {"gmail.googleapis.com", "api.alternative.me", "www.coindesk.com", *models._HOSTS},
        )
        self.assertEqual(
            [e["host"] for e in events if e["route"] == "Proxy"], ["api.alternative.me"]
        )
        self.assertNotIn("sensitive", json.dumps(events))

"""Cross-module privacy and lifecycle checks using simulated providers."""

import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from aether import generation
from aether.app import Workspace
from tests.privacy_support import reviewed


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name) / "models"
        self.app = Workspace(self.root)
        self.addCleanup(self.app.close)
        self.api = self.app.dispatch
        self.cloud = {
            "mode": "chat",
            "provider": "openai",
            "model": self.app.providers["openai"]["modes"]["chat"][0],
            "prompt": "Session-only prompt",
            "confirm": "openai",
        }

    def enable(self, cloud=True, downloads=False):
        return self.api("privacy", {"cloud": cloud, "downloads": downloads})

    def key(self, value="example-session-key"):
        return self.api("key", {"provider": "openai", "key": value})

    def outcome(self, ticket):
        end = time.monotonic() + 3
        while time.monotonic() < end:
            result = self.api("status", ticket)
            if result["status"] != "running":
                return result
            time.sleep(0.005)
        self.fail("Worker did not finish")

    def test_local_initial_state(self):
        state = self.api("state", {})
        self.assertFalse(state["cloud"] or state["downloads"] or state["keys"])
        with (
            patch.object(generation, "generate") as send,
            patch.object(self.app.hub, "lookup") as fetch,
        ):
            with self.assertRaisesRegex(ValueError, "Cloud access is off"):
                self.api("generate", self.cloud)
            with self.assertRaisesRegex(ValueError, "downloads are off"):
                self.api("lookup", {"repo": "owner/model"})
            send.assert_not_called()
            fetch.assert_not_called()

    def test_external_permissions_independent(self):
        self.enable(False, True)
        with self.assertRaisesRegex(ValueError, "Enable cloud"):
            self.key()
        with self.assertRaisesRegex(ValueError, "Cloud access is off"):
            self.api("generate", self.cloud)
        self.enable(True, False)
        with self.assertRaisesRegex(ValueError, "downloads are off"):
            self.api("lookup", {"repo": "owner/model"})

    def test_offline_and_isolated_are_locked(self):
        for mode in ("offline", "isolated"):
            session = Workspace(self.root, **{mode: True})
            try:
                self.assertTrue(session.dispatch("state", {})["locked"])
                for cloud, download in [(True, False), (False, True)]:
                    with self.assertRaisesRegex(ValueError, "locked"):
                        session.dispatch("privacy", {"cloud": cloud, "downloads": download})
            finally:
                session.close()

    def test_permission_types_and_discovery(self):
        with self.assertRaises(ValueError):
            self.api("privacy", {"cloud": "true", "downloads": False})
        with self.assertRaises(ValueError):
            self.api("discover", {"provider": "openai"})
        self.assertEqual(self.api("discover", {"provider": "llama"}), {"models": []})
        self.assertEqual(self.api("discover", {"provider": "diffusion"}), {"models": []})

    def test_key_and_prompt_never_in_state_or_library(self):
        self.enable()
        self.key()
        with patch.object(generation, "generate", return_value={"text": "Answer"}) as provider:
            msg = {
                **self.cloud,
                "history": [{"role": "user", "content": "earlier text"}],
                "options": {"workflow": "private workflow", "negative": "local text"},
            }
            ticket = self.api("generate", reviewed(self.api, msg))
            self.assertEqual(self.outcome(ticket)["result"], {"text": "Answer"})
            self.assertEqual(provider.call_args.kwargs["api_key"], "example-session-key")
            body = provider.call_args.args[0]
            self.assertNotIn("history", body)
            self.assertEqual(body["options"], {})
        state = json.dumps(self.api("state", {}))
        files = "".join(p.read_text() for p in self.root.rglob("*") if p.is_file())
        for text in ["earlier text", "Session-only prompt", "example-session-key", "Answer"]:
            self.assertNotIn(text, state + files)
        self.assertEqual(self.enable(False, True)["keys"], [])

    def test_cloud_consent_and_key_required(self):
        self.enable()
        for request in (
            self.cloud,
            {**self.cloud, "confirm": "anthropic"},
            {**self.cloud, "model": "absent"},
        ):
            with self.assertRaises(ValueError):
                self.api("generate", request)
        self.key()
        with self.assertRaisesRegex(ValueError, "Confirm"):
            self.api("generate", {**self.cloud, "confirm": False})
        with self.assertRaises(ValueError):
            self.key("abc\ninvalid")
        self.key("")
        self.assertFalse(self.app.keys)

    def test_cloud_images_never_receive_local_controls_or_component_ids(self):
        self.enable()
        self.key()
        payload = {
            **self.cloud,
            "mode": "image",
            "model": self.app.providers["openai"]["modes"]["image"][0],
            "options": {
                "loras": [{"id": "f" * 64, "weight": 1}],
                "vae": "a" * 64,
                "device": "cpu",
                "compute": {"threads": 2},
                "initImage": "d" * 64,
                "strength": 0.75,
                "confirmUnknown": True,
                "negative": "private",
                "workflow": {},
            },
        }
        with patch.object(
            generation, "generate", return_value={"mime": "image/png", "data": b"image"}
        ) as send:
            ticket = self.api("generate", reviewed(self.api, payload, "studio-image"))
            self.assertEqual(self.outcome(ticket)["status"], "media")
            self.assertEqual(send.call_args.args[0]["options"], {})
            self.assertEqual(self.api("media", ticket), ("image/png", b"image"))

    def test_comfyui_requires_explicit_confirmation_before_sending_a_starting_image(self):
        request = {
            "provider": "comfy",
            "mode": "image",
            "model": "model.safetensors",
            "prompt": "landscape",
            "options": {"initImage": "a" * 64, "strength": 0.65},
        }
        with patch.object(generation, "generate") as send:
            for approval in ({}, {"confirm": "diffusion"}, {"confirm": True}):
                with self.assertRaisesRegex(ValueError, "Confirm"):
                    self.api("generate", {**request, **approval})
            send.assert_not_called()
            send.return_value = {"mime": "image/png", "data": b"image"}
            ticket = self.api("generate", {**request, "confirm": "comfy"})
            self.assertEqual(self.outcome(ticket)["status"], "media")
            self.assertEqual(
                send.call_args.kwargs["resolve_image"], self.app.image_inputs.resolve_image
            )
            self.assertEqual(send.call_args.kwargs["image_index"], self.app.hub.image_index)

    def test_comfyui_choice_applies_to_scans_and_requires_matching_media_consent(self):
        route = {"provider": "comfy", "comfyDesktop": True}
        pair = {"model": "model.safetensors", "loras": []}
        with (
            patch("aether.comfy.components", return_value={}) as components,
            patch("aether.comfy.checkpoints", return_value=[]) as checkpoints,
            patch(
                "aether.comfy.generate", return_value={"mime": "video/webm", "data": b"v"}
            ) as run,
        ):
            self.api("discover", route)
            self.assertTrue(checkpoints.call_args.args[0].comfy_desktop)
            self.api("image-components", route)
            self.api("image-compatibility", {**route, **pair})
            self.assertEqual(
                [c.args[0].comfy_desktop for c in components.call_args_list], [True, True]
            )
            request = {**route, "mode": "video", "model": "workflow", "prompt": "landscape"}
            for extra in (
                {"confirm": "comfy"},
                {"comfyDesktop": False, "confirm": "comfy-desktop"},
                {"confirm": "comfy-desktop", "host": "localhost"},
            ):
                with self.assertRaises(ValueError):
                    self.api("generate", {**request, **extra})
            run.assert_not_called()
            ticket = self.api("generate", {**request, "confirm": "comfy-desktop"})
            self.assertEqual(self.outcome(ticket)["status"], "media")
            self.assertTrue(run.call_args.args[0].comfy_desktop)
            self.assertFalse(run.call_args.args[0].key)
            self.api("image-components", {"provider": "comfy"})
            self.assertFalse(components.call_args.args[0].comfy_desktop)

    def test_comfyui_switch_is_strict_and_disabled_for_managed_isolation(self):
        route = {"provider": "comfy", "comfyDesktop": True}
        with patch("aether.genio.Call.send") as send:
            for invalid in (None, 0, 1, 8000, "true"):
                with self.assertRaises(ValueError):
                    self.api("discover", {**route, "comfyDesktop": invalid})
            for extra in ({"provider": "ollama"}, {"port": 8188}, {"proxy": True}):
                with self.assertRaises(ValueError):
                    self.api("discover", {**route, **extra})
            isolated = Workspace(self.root, isolated=True)
            self.addCleanup(isolated.close)
            with self.assertRaisesRegex(ValueError, "8188"):
                isolated.dispatch("image-components", route)
            with self.assertRaisesRegex(ValueError, "8188"):
                isolated.dispatch(
                    "training-scan", {"confirm": "comfy-desktop", "comfyDesktop": True}
                )
            send.assert_not_called()

    def test_local_context_and_no_credentials(self):
        self.enable()
        self.key()
        history = [{"role": "user", "content": "hello"}]
        with patch.object(generation, "generate", return_value={"text": "Hi!"}) as send:
            ref = self.api(
                "generate",
                {
                    "mode": "chat",
                    "provider": "ollama",
                    "model": "test",
                    "history": history,
                    "prompt": "reply",
                },
            )
            self.assertEqual(self.outcome(ref)["status"], "done")
            self.assertEqual(send.call_args.kwargs["api_key"], "")
            self.assertEqual(send.call_args.args[0]["history"], history)
            with self.assertRaises(ValueError):
                self.api("status", ref)

    def test_revocation_cancels_external_work(self):
        self.enable()
        self.key()
        ready = threading.Event()

        def wait(request, api_key, progress, cancelled):
            ready.set()
            end = time.monotonic() + 2
            while not cancelled() and time.monotonic() < end:
                time.sleep(0.01)
            return {"text": "uncollected"}

        with patch.object(generation, "generate", side_effect=wait):
            ticket = self.api("generate", reviewed(self.api, self.cloud))
            self.assertTrue(ready.wait(2))
            self.enable(False, False)
            self.assertEqual(self.outcome(ticket)["status"], "error")
            self.assertFalse(self.app.keys)

    def test_media_is_consumed_once(self):
        with patch.object(
            generation, "generate", return_value={"mime": "audio/wav", "data": b"sound"}
        ):
            ticket = self.api(
                "generate",
                {"mode": "speech", "provider": "system", "model": "voice", "prompt": "Check"},
            )
            self.assertEqual(self.outcome(ticket)["status"], "media")
            self.assertEqual(self.api("media", ticket), ("audio/wav", b"sound"))
            with self.assertRaises(ValueError):
                self.api("media", ticket)

    def test_download_confirmation_and_progress(self):
        self.enable(False, True)

        def download(model, progress, cancelled):
            progress(8, 10)
            return {"id": model, "installed": True}

        with patch.object(self.app.hub, "download", side_effect=download) as transfer:
            with self.assertRaises(ValueError):
                self.api("download", {"id": "abc"})
            transfer.assert_not_called()
            ticket = self.api("download", {"id": "abc", "confirm": "abc"})
            self.assertTrue(self.outcome(ticket)["result"]["installed"])

    def test_unhandled_worker_errors_are_redacted(self):
        with patch.object(generation, "generate", side_effect=OSError("private fault")):
            ticket = self.api(
                "generate",
                {"mode": "chat", "provider": "ollama", "model": "test", "prompt": "test"},
            )
            result = self.outcome(ticket)
            self.assertEqual(result["status"], "error")
            self.assertNotIn("private fault", result["message"])

    def test_no_implicit_model_start_or_deletion(self):
        for action in ("start", "remove"):
            with self.assertRaisesRegex(ValueError, "Review"):
                self.api(action, {"id": "example"})
        with self.assertRaisesRegex(ValueError, "Confirm"):
            self.api(
                "generate",
                {"mode": "image", "provider": "diffusion", "model": "example", "prompt": "test"},
            )

    def test_clear_resets_permissions_and_drops_jobs(self):
        self.enable(True, True)
        self.key()
        with patch.object(self.app.hub, "stop") as stop:
            state = self.api("clear", {})
        stop.assert_called_once_with()
        self.assertFalse(state["cloud"] or state["downloads"] or state["events"] or state["keys"])

    def test_manual_lock_survives_clear(self):
        self.enable(True, True)
        self.key()
        with self.assertRaises(ValueError):
            self.api("lock", {})
        state = self.api("lock", {"confirm": True})
        self.assertTrue(state["locked"])
        self.assertFalse(state["downloads"] or state["cloud"] or state["keys"])
        self.api("clear", {})
        with self.assertRaises(ValueError):
            self.enable(True, True)

    def test_expire_and_partial_permission_updates(self):
        self.enable(True, True)
        self.key()
        self.assertTrue(self.app.reset_permissions())
        state = self.api("privacy", {"downloads": True})
        self.assertFalse(state["cloud"] or state["keys"])
        self.assertTrue(state["downloads"])

    def test_after_close_rejects_requests(self):
        self.app.close()
        with self.assertRaisesRegex(ValueError, "ended"):
            self.api("state", {})

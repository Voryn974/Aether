"""Simulated HTTPS only. No provider registration, real keys or billable calls."""

import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from aether import generation
from aether.app import Workspace
from aether.genio import MIB, Call, GenerationError
from tests.privacy_support import reviewed


def chat(provider, model, effort="default"):
    return {
        "provider": provider,
        "mode": "chat",
        "prompt": "Hello",
        "model": model,
        "options": {"effort": effort},
    }


REPLIES = {
    "openai": {"output": [{"type": "message", "content": [{"type": "output_text", "text": "ok"}]}]},
    "anthropic": {"content": [{"type": "text", "text": "ok"}]},
    "gemini": {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]},
}


def reply(https, data, status=200):
    result = https.return_value.getresponse.return_value.__enter__.return_value
    result.status = status
    encoded = json.dumps(data).encode()
    result.getheader.return_value = str(len(encoded))
    result.read.side_effect = io.BytesIO(encoded).read
    return result


class EarlierMessages(unittest.TestCase):
    def test_each_provider_receives_approved_turns_in_order(self):
        earlier = [
            {"role": "user", "content": "First question"},
            {"role": "assistant", "content": "First answer"},
        ]
        messages = [*earlier, {"role": "user", "content": "Hello"}]
        cases = {
            "openai": ("gpt-5-mini", "input", messages, "Hello"),
            "anthropic": ("claude-sonnet-5-6", "messages", messages, messages[2:]),
            "gemini": (
                "gemini-3.8-flash",
                "contents",
                [
                    {"role": "user", "parts": [{"text": "First question"}]},
                    {"role": "model", "parts": [{"text": "First answer"}]},
                    {"role": "user", "parts": [{"text": "Hello"}]},
                ],
                [{"role": "user", "parts": [{"text": "Hello"}]}],
            ),
        }
        for provider, (model, name, with_turns, alone) in cases.items():
            for extra, expected in (({"earlier": earlier}, with_turns), ({}, alone)):
                with (
                    self.subTest(provider=provider, extra=bool(extra)),
                    patch("http.client.HTTPSConnection") as https,
                ):
                    reply(https, REPLIES[provider])
                    generation.generate({**chat(provider, model), **extra}, "simulated")
                    https.return_value.request.assert_called_once()
                    body = json.loads(https.return_value.request.call_args.args[2])
                    self.assertEqual(body[name], expected)


class Catalog(unittest.TestCase):
    def test_one_get_per_lookup_key_only_in_its_own_provider_header(self):
        cases = [
            ("openai", "api.openai.com", "/v1/models", "Authorization", "Bearer simulated"),
            ("anthropic", "api.anthropic.com", "/v1/models?limit=1000", "x-api-key", "simulated"),
            (
                "gemini",
                "generativelanguage.googleapis.com",
                "/v1beta/models?pageSize=1000",
                "x-goog-api-key",
                "simulated",
            ),
        ]
        for provider, host, path, header, value in cases:
            with self.subTest(provider=provider), patch("http.client.HTTPSConnection") as https:
                reply(https, {"data": [], "models": []})
                self.assertEqual(generation.cloud_models(provider, "simulated"), [])
                https.assert_called_once()
                self.assertEqual(https.call_args.args, (host,))
                conn = https.return_value
                conn.request.assert_called_once()
                method, route, body, headers = conn.request.call_args.args
                self.assertEqual((method, route, body), ("GET", path, None))
                self.assertEqual(headers[header], value)
                self.assertEqual(sum("simulated" in v for v in headers.values()), 1)
                conn.close.assert_called_once()

    def test_only_unique_chat_ids_in_list_order(self):
        cases = [
            (
                "openai",
                {
                    "data": [
                        {"id": "gpt-5.4-mini", "owned_by": "system"},
                        {"id": "gpt-5-mini", "owned_by": "openai"},
                        {"id": "gpt-5.4-mini"},
                        {"id": "gpt-image-2.6-flare"},
                        {"id": "gpt-audio-1.5"},
                        {"id": "gpt-4o", "owned_by": "custom"},
                        {"id": "gpt-realtime"},
                        {"id": "gpt-4o-mini-transcribe"},
                        {"id": "gpt-4o-mini-tts"},
                        {"id": "o3-deep-research"},
                        {"id": "o3"},
                        {"id": "other"},
                        {"id": ["gpt-5-mini"]},
                        None,
                    ],
                    "has_more": True,
                    "last_id": "ignored",
                },
                ["gpt-5.4-mini", "gpt-5-mini", "o3"],
            ),
            (
                "anthropic",
                {
                    "data": [
                        {"id": "claude-sonnet-5-6", "display_name": "ignored"},
                        {"id": "claude-sonnet-4-6", "lifecycle": "retired"},
                        {"id": "claude-haiku-4-5"},
                        {"id": "gemini-3.8-flash"},
                        {"id": "claude-model/more"},
                    ]
                },
                ["claude-sonnet-5-6", "claude-haiku-4-5"],
            ),
            (
                "gemini",
                {
                    "models": [
                        {
                            "name": "models/" + model,
                            "supportedGenerationMethods": ["generateContent"],
                        }
                        for model in [
                            "gemini-3.8-flash",
                            "gemini-3.1-flash-image",
                            "gemini-3.8-flash-tts",
                            "gemini-omni-1.2-flash",
                            "gemini-nano-banana-3",
                            "gemini-3.8-flash:generateContent",
                            "gemini-3.8-flash",
                        ]
                    ]
                    + [
                        {"name": "models/gemini-3.5-flash-lite"},
                        {
                            "name": "models/gemini-2.5-flash",
                            "supportedGenerationMethods": ["countTokens"],
                        },
                    ],
                    "nextPageToken": "ignored",
                },
                ["gemini-3.8-flash"],
            ),
        ]
        for provider, page, want in cases:
            with (
                self.subTest(provider=provider),
                patch.object(Call, "send", return_value=page) as send,
            ):
                self.assertEqual(generation.cloud_models(provider, "simulated"), want)
                send.assert_called_once()

    def test_catalog_is_bounded_and_invalid_pages_are_reported(self):
        rows = [{"id": f"gpt-test-{index}"} for index in range(610)]
        with patch.object(Call, "send", return_value={"data": rows}):
            self.assertEqual(len(generation.cloud_models("openai", "simulated")), 512)
        for bad in ([], {}, {"data": "not a list"}):
            with patch.object(Call, "send", return_value=bad), self.assertRaises(GenerationError):
                generation.cloud_models("openai", "simulated")
        with patch("http.client.HTTPSConnection") as https:
            response = reply(https, {})
            response.getheader.return_value = str(4 * MIB + 1)
            with self.assertRaisesRegex(GenerationError, "size limit"):
                generation.cloud_models("openai", "simulated")
            response.read.assert_not_called()

    def test_no_discovery_on_local_invalid_or_cancelled_requests(self):
        with (
            patch("http.client.HTTPSConnection") as https,
            patch("http.client.HTTPConnection") as http,
        ):
            for provider in ("ollama", "comfy", "", "other", None, []):
                with self.assertRaises(GenerationError):
                    generation.cloud_models(provider, "simulated")
            with self.assertRaises(GenerationError):
                generation.cloud_models("gemini", "")
            with self.assertRaisesRegex(GenerationError, "stopped"):
                generation.cloud_models("anthropic", "simulated", lambda: True)
            http.assert_not_called()
            https.assert_not_called()

    def test_redirects_are_never_followed(self):
        with patch("http.client.HTTPSConnection") as https:
            response = reply(https, {"info": "ignored"}, 302)
            with self.assertRaisesRegex(GenerationError, "redirect"):
                generation.cloud_models("gemini", "simulated")
            https.return_value.request.assert_called_once()
            response.read.assert_not_called()

    def test_ids_use_one_safe_provider_segment(self):
        for info in generation.providers():
            if not info["local"]:
                for model in info["modes"]["chat"]:
                    self.assertIsNone(generation.validate_chat_model(info["id"], model))
        for provider, prefix in [
            ("openai", "gpt-"),
            ("anthropic", "claude-"),
            ("gemini", "gemini-"),
        ]:
            with self.subTest(provider=provider):
                # Generated identifiers test syntax only, never availability.
                generation.validate_chat_model(provider, prefix + "test-99.7")
                for suffix in (
                    "",
                    "a/b",
                    "..",
                    "a?b",
                    "a%2Fb",
                    "a:b",
                    "a\n",
                    "a#b",
                    "ß",
                    "a" * 129,
                ):
                    with self.assertRaises(GenerationError):
                        generation.validate_chat_model(provider, prefix + suffix)
                for bad in (["test"], None, "models/" + prefix + "test"):
                    with self.assertRaises(GenerationError):
                        generation.validate_chat_model(provider, bad)


class Effort(unittest.TestCase):
    def test_restrictions_and_future_model_candidates(self):
        for provider, model, expected in [
            ("openai", "gpt-4o", []),
            ("openai", "gpt-5-pro", ["high"]),
            ("openai", "gpt-5.4-pro", ["medium", "high"]),
            ("openai", "gpt-5-mini", ["low", "medium", "high"]),
            ("anthropic", "claude-haiku-4-5", []),
            ("anthropic", "claude-sonnet-4-20250514", []),
            ("anthropic", "claude-sonnet-4-6", ["low", "medium", "high"]),
            ("anthropic", "claude-test-99", ["low", "medium", "high"]),
            ("gemini", "gemini-2.5-flash", []),
            ("gemini", "gemini-3-pro-preview", ["low", "high"]),
            ("gemini", "gemini-3.8-flash", ["low", "medium", "high"]),
            ("ollama", "gpt-5-mini", []),
        ]:
            with self.subTest(model=model):
                self.assertEqual(generation.effort_levels(provider, model), expected)

    def test_default_and_explicit_request_fields(self):
        for provider, model in [
            ("openai", "gpt-5-mini"),
            ("openai", "gpt-6.3-astra"),
            ("anthropic", "claude-sonnet-4-6"),
            ("anthropic", "claude-opus-4-5-20251101"),
            ("gemini", "gemini-3.8-flash"),
        ]:
            for level in ("default", "low", "medium", "high"):
                with (
                    self.subTest(model=model, level=level),
                    patch.object(Call, "send", return_value=REPLIES[provider]) as send,
                ):
                    request = chat(provider, model, level)
                    request["options"].update(
                        {
                            "thinking": "ignored",
                            "reasoning": "ignored",
                            "max_tokens": 999999,
                        }
                    )
                    self.assertEqual(generation.generate(request, "simulated"), {"text": "ok"})
                    send.assert_called_once()
                    path, body = send.call_args.args
                    if provider == "openai":
                        self.assertEqual(path, "/v1/responses")
                        want = {
                            "model": model,
                            "input": "Hello",
                            "store": False,
                            "max_output_tokens": 4096,
                        }
                        if level != "default":
                            want["reasoning"] = {"effort": level}
                    elif provider == "anthropic":
                        self.assertEqual(path, "/v1/messages")
                        want = {
                            "model": model,
                            "max_tokens": 4096,
                            "messages": [{"role": "user", "content": "Hello"}],
                        }
                        if level != "default":
                            want["output_config"] = {"effort": level}
                            if "opus-4-5" not in model:
                                want["thinking"] = {"type": "adaptive"}
                    else:
                        self.assertEqual(path, f"/v1beta/models/{model}:generateContent")
                        want = {
                            "contents": [{"role": "user", "parts": [{"text": "Hello"}]}],
                            "generationConfig": {"maxOutputTokens": 4096},
                        }
                        if level != "default":
                            want["generationConfig"]["thinkingConfig"] = {
                                "thinkingLevel": level.upper()
                            }
                    self.assertEqual(body, want)

    def test_media_and_local_isolation_and_invalid_levels(self):
        invalid = [
            chat("gemini", "gemini-3-pro-preview", "medium"),
            chat("anthropic", "claude-haiku-4-5", "low"),
            chat("llama", "aether-local", "high"),
            chat("openai", "gpt-5-mini", {"level": "low"}),
            chat("openai", "gpt-5-mini", "xhigh"),
            chat("openai", "gpt-image-2.6-flare"),
            {**chat("openai", "gpt-image-2.6-flare", "high"), "mode": "image"},
            {**chat("openai", "gpt-5-mini"), "mode": "image"},
            {**chat("gemini", "gemini-3.8-flash"), "mode": "speech"},
        ]
        with patch.object(Call, "send") as send:
            for request in invalid:
                with self.subTest(model=request["model"]), self.assertRaises(GenerationError):
                    generation.generate(request, "simulated")
            send.assert_not_called()

    def test_provider_rejections_never_retry(self):
        for status, message in [
            (400, "Choose Default"),
            (422, "Choose Default"),
            (401, "Access denied"),
        ]:
            with self.subTest(status=status), patch("http.client.HTTPSConnection") as https:
                response = reply(https, {"error": "ignored"}, status)
                with self.assertRaisesRegex(GenerationError, message):
                    generation.generate(chat("openai", "gpt-5-mini", "high"), "simulated")
                https.return_value.request.assert_called_once()
                response.read.assert_not_called()


class SessionCatalog(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.app = Workspace(Path(temporary.name) / "models")
        self.addCleanup(self.app.close)
        self.api = self.app.dispatch
        self.provider = {"provider": "openai"}
        self.confirm = {**self.provider, "confirm": "openai"}
        self.original = self.models().copy()
        # No live network even if the implementation changes its transport.
        guard = patch(
            "http.client.HTTPSConnection", side_effect=AssertionError("Unexpected request")
        )
        guard.start()
        self.addCleanup(guard.stop)

    def models(self):
        return self.app.providers["openai"]["modes"]["chat"]

    def enable(self):
        self.api("privacy", {"cloud": True})
        self.api("key", {**self.provider, "key": "simulated-key"})

    def finish(self, ticket):
        with self.app.lock:
            worker = self.app.jobs.get(ticket["id"]).thread
        worker.join(timeout=2)
        self.assertFalse(worker.is_alive())
        return self.api("status", ticket)

    def test_lookup_needs_consent_and_registered_model_can_generate(self):
        page = {"data": [{"id": "gpt-test-listed"}]}
        manual = "gpt-test-manual"
        with patch.object(Call, "send", side_effect=[page, REPLIES["openai"]]) as send:
            with self.assertRaises(ValueError):
                self.api("cloud-model-list", self.confirm)
            self.enable()
            with self.assertRaises(ValueError):
                self.api("cloud-model-list", self.provider)
            with self.assertRaises(ValueError):
                self.api("cloud-model-add", {**self.provider, "model": "gemini-test"})
            request = {**chat("openai", manual, "low"), **self.confirm}
            with self.assertRaises(ValueError):
                self.api("generate", request)
            self.api("cloud-model-add", {**self.provider, "model": manual})
            send.assert_not_called()
            result = self.finish(self.api("cloud-model-list", self.confirm))
            self.assertEqual(result["result"], {"found": 1})
            self.assertIn("gpt-test-listed", self.models())
            self.assertIn("low", self.app.providers["openai"]["effort"][manual])
            result = self.finish(self.api("generate", reviewed(self.api, request)))
            self.assertEqual(result["result"], {"text": "ok"})
            self.assertEqual(send.call_count, 2)
            path, body = send.call_args.args
            self.assertEqual(path, "/v1/responses")
            self.assertEqual(body["model"], manual)
            self.assertEqual(body["reasoning"], {"effort": "low"})
        self.assertNotIn("simulated-key", json.dumps(self.api("state", {})))
        self.api("cloud-model-reset", self.provider)
        self.assertEqual(self.models(), self.original)
        with self.assertRaises(ValueError):
            self.api("generate", request)

    def test_late_results_cannot_replace_reset_list_after_permission_change(self):
        arrived = threading.Event()
        release = threading.Event()

        def paused(*args, **kwargs):
            arrived.set()
            release.wait(2)
            return {"data": [{"id": "gpt-test-stale"}]}

        self.enable()
        with patch.object(Call, "send", side_effect=paused):
            self.api("cloud-model-add", {**self.provider, "model": "gpt-test-manual"})
            ticket = self.api("cloud-model-list", self.confirm)
            try:
                self.assertTrue(arrived.wait(2))
                self.api("privacy", {"cloud": False})
            finally:
                release.set()
            self.assertEqual(self.finish(ticket)["status"], "error")
        self.assertEqual(self.models(), self.original)
        self.assertEqual(self.api("state", {})["keys"], [])

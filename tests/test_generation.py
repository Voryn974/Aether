"""Deterministic contract tests. No credentials, public network, model downloads or GPU."""

from __future__ import annotations

import base64
import copy
import io
import json
import os
import threading
import unittest
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from aether import comfy, generation, genio, speech
from aether.genio import Call, GenerationError

PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 80
WAV = generation._pcm_to_wav(b"\x00\x00" * 64)
WEBP = b"RIFF\x0c\x00\x00\x00WEBPVP8X" + b"\x00" * 16
FLAC = b"fLaC" + b"\x00" * 100


def b64(data):
    return base64.b64encode(data).decode()


def request(provider, mode="chat", model=None, **options):
    info = next(p for p in generation.providers() if p["id"] == provider)
    if model is None:
        model = info["modes"][mode][0]
    return {
        "mode": mode,
        "provider": provider,
        "model": model,
        "prompt": "A mountain lake",
        "history": [{"role": "user", "content": "private history"}],
        "options": options,
    }


class Cloud(unittest.TestCase):
    def test_registry_is_static_and_not_mutable(self):
        with patch.object(Call, "send") as send:
            originals = generation.providers()
            originals[-1]["modes"]["chat"].clear()
            self.assertTrue(generation.providers()[-1]["modes"]["chat"])
            json.dumps(generation.providers())
            json.dumps(generation.templates())
            for provider in genio.CLOUD_HOSTS:
                with self.assertRaises(GenerationError):
                    generation.discover(provider)
            send.assert_not_called()

    def test_chat_uses_only_prompt(self):
        for provider, path, response in [
            (
                "openai",
                "/v1/responses",
                {
                    "output": [
                        {"type": "reasoning", "content": [{"text": "hidden"}]},
                        {"type": "message", "content": [{"type": "output_text", "text": "answer"}]},
                    ]
                },
            ),
            (
                "anthropic",
                "/v1/messages",
                {
                    "content": [
                        {"type": "thinking", "text": "hidden"},
                        {"type": "text", "text": "answer"},
                    ]
                },
            ),
            (
                "gemini",
                ":generateContent",
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [{"thought": True, "text": "hidden"}, {"text": "answer"}]
                            }
                        }
                    ]
                },
            ),
        ]:
            with (
                self.subTest(provider=provider),
                patch.object(Call, "send", return_value=response) as send,
            ):
                data = request(provider, workflow={"private": "local graph"})
                self.assertEqual(generation.generate(data, "key"), {"text": "answer"})
                endpoint, payload = send.call_args.args
                self.assertTrue(endpoint.endswith(path))
                self.assertIn(data["prompt"], json.dumps(payload))
                self.assertNotIn("private", json.dumps(payload))
                if provider == "openai":
                    self.assertIs(payload["store"], False)

    def test_allowlist_and_voice_checked_before_network(self):
        cases = [
            request("gemini", model="gpt-5-mini"),
            request("anthropic", model="../v1"),
            request("openai", model="unlisted"),
            request("openai", "speech", voice="unknown"),
            {**request("openai"), "prompt": " "},
            {**request("openai"), "provider": "https://example.invalid"},
            {**request("openai"), "mode": []},
            {**request("gemini", "speech"), "prompt": "a" * 4001},
        ]
        with patch.object(Call, "send") as send:
            for invalid in cases:
                with self.subTest(case=invalid["model"]), self.assertRaises(GenerationError):
                    generation.generate(invalid, "key")
            send.assert_not_called()

    def test_missing_and_malformed_keys_do_not_connect(self):
        with patch("http.client.HTTPSConnection") as connection:
            for key in ("", "foo bar", "a\nb", "a" * 2049, "☁"):
                with self.assertRaises(GenerationError):
                    generation.generate(request("openai"), key)
            connection.assert_not_called()

    def test_cloud_key_header_scope(self):
        for provider, key, expected in [
            ("openai", "Authorization", "Bearer abc"),
            ("anthropic", "x-api-key", "abc"),
            ("gemini", "x-goog-api-key", "abc"),
            ("llama", "Authorization", "Bearer abc"),
        ]:
            self.assertEqual(Call(provider, "abc")._headers()[key], expected)
        for provider in ("ollama", "comfy", "lmstudio"):
            self.assertNotIn("abc", str(Call(provider, "abc")._headers()))
        self.assertNotIn("key-needed", repr(Call("openai", "key-needed")))

    def test_gemini_image_and_speech(self):
        for mode, data, mime, expected in [
            ("image", PNG, "image/png", "image/png"),
            ("speech", WAV, "audio/wav", "audio/wav"),
            ("speech", b"\x00\x00" * 64, "audio/L16;codec=pcm;rate=24000", "audio/wav"),
        ]:
            response = {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "note"},
                                {"inlineData": {"data": b64(data), "mimeType": mime}},
                            ]
                        }
                    }
                ]
            }
            with patch.object(Call, "send", return_value=response) as send:
                result = generation.generate(request("gemini", mode), "key")
                self.assertEqual(result["mime"], expected)
                if mode == "speech":
                    with wave.open(io.BytesIO(result["data"]), "rb") as stream:
                        self.assertEqual((stream.getnchannels(), stream.getframerate()), (1, 24000))
                    self.assertIn("Kore", str(send.call_args))

    def test_openai_image_and_speech(self):
        with patch.object(Call, "send", return_value={"data": [{"b64_json": b64(PNG)}]}) as send:
            image = generation.generate(request("openai", "image"), "key")
            self.assertEqual(image["data"], PNG)
            self.assertEqual(send.call_args.args[0], "/v1/images/generations")
        response = {"choices": [{"message": {"audio": {"data": b64(WAV)}}}]}
        with patch.object(Call, "send", return_value=response) as send:
            audio = generation.generate(request("openai", "speech", voice="echo"), "key")
            self.assertEqual(audio["data"], WAV)
            self.assertEqual(send.call_args.args[1]["audio"], {"format": "wav", "voice": "echo"})

    def test_gemini_video_caps_and_inline_only(self):
        mp4 = b"\x00\x00\x00\x20ftypisom\x00\x00\x02\x00"
        entry = {"type": "video", "mime_type": "video/mp4", "data": b64(mp4)}
        response = {
            "status": "completed",
            "steps": [
                {"type": "thought", "content": []},
                {"type": "model_output", "content": [entry]},
            ],
        }
        data = request("gemini", "video", duration="15s", resolution="4k")
        with patch.object(Call, "send", return_value=response) as send:
            result = generation.generate(data, "key")
            self.assertEqual(result, {"data": mp4, "mime": "video/mp4"})
            send.assert_called_once()
            path, payload = send.call_args.args
            self.assertEqual(path, "/v1beta/interactions")
            self.assertIs(payload["store"], False)
            self.assertIs(payload["background"], False)
            self.assertEqual(
                payload["response_format"],
                {"type": "video", "resolution": "360p", "duration": "3s", "aspect_ratio": "16:9"},
            )
            self.assertNotIn("private history", json.dumps(payload))
        entry.pop("data")
        entry["uri"] = "https://example.invalid/clip"
        with (
            patch.object(Call, "send", return_value=response) as send,
            self.assertRaises(GenerationError),
        ):
            generation.generate(data, "key")
        send.assert_called_once()
        with patch.object(Call, "send") as send, self.assertRaises(GenerationError):
            generation.generate({**data, "prompt": "a" * 4001}, "key")
        send.assert_not_called()

    def test_never_fetch_remote_media_or_trust_mime(self):
        for response in [
            {"data": [{"url": "https://cdn.example.invalid/image.png"}]},
            {"data": [{"b64_json": "!"}]},
            {"data": [{"b64_json": b64(b"<html>not media</html>")}]},
            {"data": [{"b64_json": b64(WAV)}]},
            {"error": {"message": "private provider data"}},
        ]:
            with patch.object(Call, "send", return_value=response) as send:
                with self.assertRaises(GenerationError) as raised:
                    generation.generate(request("openai", "image"), "key")
                self.assertNotIn("private", str(raised.exception))
                send.assert_called_once()


class Local(unittest.TestCase):
    def setUp(self):
        self.local = {"name": "llama:latest", "size": 12345678, "details": {"format": "gguf"}}
        self.tags = {"models": [self.local]}
        self.show = {
            "details": self.local["details"],
            "model_info": {"general.architecture": "llama"},
        }

    def test_comfy_selection_has_no_automatic_probe_or_fallback(self):
        with patch("http.client.HTTPConnection", side_effect=ConnectionRefusedError) as connect:
            standard = Call("comfy")
            desktop = Call("comfy", comfy_desktop=True)
            for provider, invalid in (("comfy", 1), ("comfy", "8000"), ("ollama", True)):
                with self.assertRaises(GenerationError):
                    Call(provider, comfy_desktop=invalid)
            connect.assert_not_called()
            for service, port in ((desktop, 8000), (standard, 8188), (desktop, 8000)):
                with self.assertRaisesRegex(GenerationError, f"port {port}"):
                    service.send("/api/object_info/CheckpointLoaderSimple")
                connect.assert_called_once_with("127.0.0.1", port, timeout=6)
                connect.reset_mock()

    def test_ollama_discovery_removes_cloud_aliases_and_unconfirmed_formats(self):
        bad = [
            {"name": x}
            for x in ("abc-cloud", "abc:cloud", "https://remote", "../weights", "x/y:cloud")
        ]
        bad += [
            {"remote_host": "host"},
            {"size": 512},
            {"remote_model": "alias"},
            {"details": {"format": "unknown"}},
            {"details": {"format": "gguf", "cloud": True}},
        ]
        models = [self.local] + [{**self.local, **change} for change in bad]
        with patch.object(Call, "send", return_value={"models": models}):
            self.assertEqual(generation.discover("ollama"), ["llama:latest"])

    def test_ollama_preflight_blocks_uncertain_model_before_prompt(self):
        for detail in [
            {},
            {**self.show, "remote_host": "ollama.com"},
            {**self.show, "model_info": {}},
        ]:
            with patch.object(Call, "send", side_effect=[self.tags, detail]) as send:
                with self.assertRaises(GenerationError):
                    generation.generate(request("ollama", model=self.local["name"]))
                self.assertEqual(
                    [c.args[0] for c in send.call_args_list], ["/api/tags", "/api/show"]
                )
                self.assertNotIn("lake", str(send.call_args_list))

    def test_ollama_local_history(self):
        replies = [self.tags, self.show, {"message": {"content": "hello"}}]
        with patch.object(Call, "send", side_effect=replies) as send:
            result = generation.generate(request("ollama", model=self.local["name"]))
            self.assertEqual(result, {"text": "hello"})
            path, payload = send.call_args.args
            self.assertEqual(path, "/api/chat")
            self.assertIn("private history", str(payload["messages"]))
            self.assertIs(payload["stream"], True)

    def test_lm_studio_only_loaded(self):
        models = {
            "models": [
                {"type": "llm", "loaded_instances": [{"id": "loaded"}, {"id": "remote:cloud"}]},
                {"type": "llm", "key": "not-loaded", "loaded_instances": []},
                {"type": "embedding", "loaded_instances": [{"id": "embedding"}]},
            ]
        }
        with patch.object(Call, "send", return_value=models):
            self.assertEqual(generation.discover("lmstudio"), ["loaded"])
            with self.assertRaises(GenerationError):
                generation.generate(request("lmstudio", model="not-loaded"))
        with patch.object(
            Call, "send", side_effect=[models, {"choices": [{"message": {"content": "yes"}}]}]
        ):
            self.assertEqual(
                generation.generate(request("lmstudio", model="loaded")), {"text": "yes"}
            )

    def test_local_alias_requires_private_server_key(self):
        with patch("http.client.HTTPConnection") as connection:
            with self.assertRaises(GenerationError):
                generation.generate(request("llama"))
            with self.assertRaises(GenerationError):
                generation.generate(request("llama", model="other"), "key")
            connection.assert_not_called()
        with patch.object(
            Call, "send", return_value={"choices": [{"message": {"content": "yes"}}]}
        ) as send:
            self.assertEqual(generation.generate(request("llama"), "key"), {"text": "yes"})
            self.assertEqual(send.call_args.args[0], "/v1/chat/completions")

    def test_local_stream_ignores_reasoning(self):
        stream = io.BytesIO(
            b'data: {"choices":[{"delta":{"reasoning_content":"private"}}]}\n\n'
            b'data: {"choices":[{"delta":{"content":"Hello"}}]}\n\n'
            b"data: [DONE]\n"
        )
        visible = []
        call = Call("llama", progress=lambda _, token: visible.append(token))
        answer = genio.read_chat(stream, 4096, call)
        self.assertEqual(visible, ["Hello"])
        self.assertEqual(answer["choices"][0]["message"]["content"], "Hello")

    def test_local_stream_ollama_and_bounds(self):
        raw = b'{"message":{"content":"Hi"},"done":true}\n'
        self.assertEqual(
            genio.read_chat(io.BytesIO(raw), 100, Call("ollama"))["message"]["content"], "Hi"
        )
        for partial, limit in ((raw, 5), (b"", 100)):
            with self.assertRaises(GenerationError):
                genio.read_chat(io.BytesIO(partial), limit, Call("ollama"))

    def test_local_rejects_unsupported_history_roles(self):
        data = request("llama")
        data["history"] = [{"role": "tool", "content": "ignore"}]
        with patch.object(Call, "send") as send:
            with self.assertRaises(GenerationError):
                generation.generate(data, "key")
            send.assert_not_called()

    def test_speech_uses_stdin_not_arguments(self):
        with (
            patch.object(speech, "MAC", False),
            patch.object(speech, "VOICES", ["en-us"]),
            patch.object(speech, "executable", return_value=Path("/usr/bin/espeak-ng")),
            patch.object(speech, "_run", return_value=WAV) as run,
        ):
            prompt = "-f /tmp/private"
            output = speech.synthesize(Call("system"), prompt, "en-us")
            self.assertEqual(output["data"], WAV)
            self.assertNotIn(prompt, run.call_args.args[1])
            self.assertIn("--stdin", run.call_args.args[1])
            self.assertEqual(run.call_args.args[2], prompt)
            with self.assertRaises(GenerationError):
                speech.synthesize(Call("system"), "[[commands]]", "en-us")

    def test_cancelled_before_call(self):
        with patch.object(Call, "send") as send:
            with self.assertRaisesRegex(GenerationError, "stopped"):
                generation.generate(request("llama"), "key", cancelled=lambda: True)
            send.assert_not_called()


class LengthLimit(unittest.TestCase):
    """Every chat provider reports a reply that stopped at a length limit."""

    def ask(self, provider, response):
        name = "gemma3:4b" if provider in ("ollama", "lmstudio") else None
        with (
            patch.object(generation, "_list_chat", return_value=[name]),
            patch.object(generation, "_ollama_local", return_value=True),
            patch.object(Call, "send") as send,
        ):
            details = {"model_info": {"general.architecture": "gemma3"}}
            send.side_effect = [details, response] if provider == "ollama" else [response]
            return generation.generate(request(provider, model=name), "key")

    def check(self, provider, envelope, limits, complete):
        for reason in limits:
            with self.subTest(provider=provider, reason=reason):
                self.assertEqual(
                    self.ask(provider, envelope("Partial", reason)),
                    {"text": "Partial", "truncated": True},
                )
                with self.assertRaisesRegex(GenerationError, "length limit before writing"):
                    self.ask(provider, envelope("", reason))
        for reason in complete:
            with self.subTest(provider=provider, reason=reason):
                self.assertEqual(self.ask(provider, envelope("Done", reason)), {"text": "Done"})
                with self.assertRaisesRegex(GenerationError, "No usable text"):
                    self.ask(provider, envelope("", reason))

    def test_openai(self):
        def envelope(text, reason):
            return {
                "status": "incomplete" if reason else "completed",
                "incomplete_details": {"reason": reason} if reason else None,
                "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}],
            }

        self.check("openai", envelope, ["max_output_tokens"], [None, "content_filter"])

    def test_anthropic(self):
        def envelope(text, reason):
            return {"stop_reason": reason, "content": [{"type": "text", "text": text}]}

        self.check(
            "anthropic",
            envelope,
            ["max_tokens", "model_context_window_exceeded"],
            ["end_turn", "refusal"],
        )

    def test_gemini(self):
        def envelope(text, reason):
            return {
                "candidates": [{"finishReason": reason, "content": {"parts": [{"text": text}]}}]
            }

        self.check("gemini", envelope, ["MAX_TOKENS"], ["STOP", "SAFETY"])
        # Reasoning can use the whole allowance, leaving no parts or no content at all.
        for candidate in ({"content": {"role": "model"}}, {}):
            response = {"candidates": [{**candidate, "finishReason": "MAX_TOKENS"}]}
            with (
                self.subTest(candidate=candidate),
                self.assertRaisesRegex(GenerationError, "length limit before writing"),
            ):
                self.ask("gemini", response)

    def stream(self, provider, *events):
        lines = [json.dumps(event).encode() for event in events]
        if provider != "ollama":
            lines = [b"data: " + line + b"\n" for line in [*lines, b"[DONE]"]]
        return genio.read_chat(io.BytesIO(b"\n".join(lines) + b"\n"), 4096, Call(provider))

    def test_ollama(self):
        def envelope(text, reason):
            return self.stream(
                "ollama",
                {"message": {"content": text}, "done": False},
                {"message": {"content": ""}, "done": True, "done_reason": reason},
            )

        self.check("ollama", envelope, ["length"], ["stop", None])

    def test_llama_and_lm_studio(self):
        def envelope(text, reason):
            # The usage event that follows has no choices and must not clear the reason.
            return self.stream(
                "llama",
                {"choices": [{"delta": {"content": text}, "finish_reason": None}]},
                {"choices": [{"delta": {}, "finish_reason": reason}]},
                {"choices": []},
            )

        for provider in ("llama", "lmstudio"):
            self.check(provider, envelope, ["length"], ["stop", None])


class Graphs(unittest.TestCase):
    def test_template_inventory_matches_exact_trusted_repo_and_file(self):
        inventory = [
            {
                "repo": "google-t5/t5-base",
                "file": "model.safetensors",
                "local_name": "model-abc.safetensors",
            },
            {
                "repo": "unknown/t5-base",
                "file": "model.safetensors",
                "local_name": "other.safetensors",
            },
            {
                "repo": "Comfy-Org/Wan-2.1",
                "file": "split_files/vae/wan_2.1_vae.safetensors",
                "local_name": "wan-abc.safetensors",
            },
            {
                "repo": "Comfy-Org/Wan-2.1",
                "file": "split_files/vae/wan_2.1_vae.safetensors",
                "local_name": "../invalid.safetensors",
            },
        ]
        rendered = generation.templates(inventory)
        self.assertEqual(
            rendered["audio"]["workflow"]["8"]["inputs"]["clip_name"], "model-abc.safetensors"
        )
        self.assertEqual(
            rendered["video"]["workflow"]["9"]["inputs"]["vae_name"], "wan-abc.safetensors"
        )

    def test_templates_are_json_safe_and_valid(self):
        examples = json.loads(json.dumps(generation.templates()))
        self.assertSetEqual(set(examples), {"image", "video", "audio"})
        for mode, example in examples.items():
            with self.subTest(mode=mode):
                raw = example["workflow"]
                untouched = copy.deepcopy(raw)
                graph, output, prefix = comfy.validate(
                    mode, "model.safetensors", "rain", {"workflow": raw, "seed": 751}
                )
                self.assertEqual(raw, untouched)
                self.assertEqual(graph["2"]["inputs"]["text"], "rain")
                self.assertEqual(graph["5"]["inputs"]["seed"], 751)
                self.assertEqual(graph[output]["inputs"]["filename_prefix"], prefix)
                self.assertNotIn("{{", json.dumps(graph))

    def test_settings_and_model_paths(self):
        with patch.object(Call, "send") as send:
            for model in (
                "../model.safetensors",
                "C:\\users\\test.safetensors",
                "model.ckpt",
                "data/one.safetensors",
                "NUL.safetensors",
                "folder%2fmodel.safetensors",
            ):
                with self.assertRaises(GenerationError):
                    generation.generate(request("comfy", "image", model=model))
            for bad in (
                {"width": 4000},
                {"height": 513},
                {"seed": -2},
                {"steps": 0},
                {"cfg": float("nan")},
                {"cfg": True},
                {"negative": "embedding:model"},
                {"negative": "ｌｏｒａ：model"},
                {"negative": "https://example.invalid/model"},
            ):
                with self.assertRaises(GenerationError):
                    generation.generate(request("comfy", "image", model="m.safetensors", **bad))
            send.assert_not_called()

    def test_rejects_unknown_nodes_extra_inputs_bad_edges_and_disconnected_nodes(self):
        for key, change in [
            ("1", {"class_type": "ExtensionNode"}),
            ("1", {"inputs": {"ckpt_name": "model.safetensors", "extra": 1}}),
            ("2", {"inputs": {"clip": ["1", 1], "text": "prefix {{prompt}}"}}),
            ("2", {"inputs": {"clip": ["5", 0], "text": "{{prompt}}"}}),
            ("2", {"inputs": {"clip": ["1", True], "text": "{{prompt}}"}}),
            ("3", {"inputs": {"clip": ["1", 1], "text": "{{prompt}}"}}),
            ("6", {"inputs": {"samples": ["6", 0], "vae": ["1", 2]}}),
            ("7", {"inputs": {"images": ["6", 0], "filename_prefix": "../path"}}),
            ("8", {"class_type": "VAELoader", "inputs": {"vae_name": "model.safetensors"}}),
        ]:
            raw = generation.templates()["image"]["workflow"]
            raw.setdefault(key, {}).update(change)
            with self.subTest(key=key, change=change), self.assertRaises(GenerationError):
                comfy.validate("image", "m.safetensors", "rain", {"workflow": raw})

    def test_missing_workflows_never_submit(self):
        for mode in ("audio", "video"):
            with patch.object(Call, "send") as send, self.assertRaises(GenerationError):
                generation.generate(request("comfy", mode))
            send.assert_not_called()

    def test_checkpoints_and_new_combo_format(self):
        names = ["m-abc.safetensors", "m.ckpt", "other/thing.safetensors", "model.pkl"]
        for spec in ([names], ["COMBO", {"options": names}]):
            response = {
                "CheckpointLoaderSimple": {
                    "python_module": "nodes",
                    "input": {"required": {"ckpt_name": spec}},
                }
            }
            with patch.object(Call, "send", return_value=response):
                self.assertEqual(generation.discover("comfy"), ["m-abc.safetensors"])

    def test_comfyui_roundtrip(self):
        for mode, field, ext, data, mime in [
            ("image", "images", "png", PNG, "image/png"),
            ("audio", "audio", "flac", FLAC, "audio/flac"),
            ("video", "images", "webp", WEBP, "image/webp"),
        ]:
            for desktop in (False, True):
                self._roundtrip(mode, field, ext, data, mime, desktop)

    def _roundtrip(self, mode, field, ext, data, mime, desktop):
        graph = generation.templates()[mode]["workflow"]
        filename = ""
        seen = []

        def fake_send(call, path, body=None, **kw):
            nonlocal filename
            self.assertIs(call.comfy_desktop, desktop)
            seen.append(path)
            if path.startswith("/api/view_metadata/"):
                return {}
            if path.startswith("/api/object_info/"):
                kind = path.rsplit("/", 1)[1]
                key = comfy._FILES[kind]
                name = next(
                    node["inputs"][key] for node in graph.values() if node["class_type"] == kind
                )
                if name == "{{model}}":
                    name = "m.safetensors"
                return {kind: {"python_module": "nodes", "input": {"required": {key: [[name]]}}}}
            if path == "/api/prompt":
                prefix = body["prompt"]["7"]["inputs"]["filename_prefix"]
                filename = prefix + "_00001_." + ext
                self.assertNotIn("history", json.dumps(body))
                return {"prompt_id": "job-1"}
            if path == "/api/history/job-1":
                record = {"type": "output", "filename": filename, "subfolder": ""}
                return {"job-1": {"outputs": {"7": {field: [record]}}}}
            self.assertTrue(kw["binary"])
            self.assertEqual(parse_qs(urlsplit(path).query)["filename"], [filename])
            return data

        with self.subTest(mode=mode, desktop=desktop), patch.object(Call, "send", fake_send):
            model = "m.safetensors" if mode == "image" else "workflow"
            payload = request("comfy", mode, model=model, workflow=graph)
            if desktop:
                payload["comfyDesktop"] = True
            result = generation.generate(payload)
            self.assertEqual(result, {"data": data, "mime": mime})
            self.assertTrue(seen[-1].startswith("/api/view?"))

    def test_comfy_output_restricted_to_own_session_prefix(self):
        for change in [
            {"type": "input"},
            {"filename": "other_00001_.png"},
            {"subfolder": "unsafe"},
            {"filename": "aether_01.png?evil"},
        ]:
            record = {"filename": "aether_01.png", "type": "output", **change}
            with patch.object(Call, "send") as send, self.assertRaises(GenerationError):
                comfy._output(Call("comfy"), {"images": [record]}, "image", "aether")
            send.assert_not_called()


class Loopback(unittest.TestCase):
    """Exercise the real HTTP client against a temporary loopback-only endpoint."""

    def setUp(self):
        self.requests = []
        self.started = threading.Event()
        self.release = threading.Event()
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                parent.requests.append((self.path, self.headers))
                parent.payload = self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def do_GET(self):
                parent.requests.append((self.path, self.headers))
                if self.path == "/slow":
                    parent.started.set()
                    parent.release.wait(3)
                    return
                status = {"/redirect": 307, "/error": 503}.get(self.path, 200)
                data = b'{"field":"reply"}' if self.path == "/ok" else b"sensitive provider body"
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                if status == 307:
                    self.send_header("Location", "/ok")
                self.end_headers()
                self.wfile.write(data)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(server.shutdown)
        self.addCleanup(self.release.set)
        self.enterContext(
            patch.dict(
                genio.LOCAL_PORTS, {"ollama": server.server_port, "comfy": server.server_port}
            )
        )

    def test_comfy_multipart_is_only_allowed_for_the_fixed_local_image_route(self):
        from tests.test_diffusion import sample_png

        upload = genio.ComfyImage(sample_png())
        for provider, endpoint in (
            ("openai", "/api/upload/image"),
            ("ollama", "/api/upload/image"),
            ("comfy", "/api/prompt"),
        ):
            with self.subTest(provider=provider), self.assertRaises(GenerationError):
                Call(provider, "unused").send(endpoint, upload)
        self.assertFalse(self.requests)
        self.assertEqual(Call("comfy", "unused").send("/api/upload/image", upload), {})
        self.assertEqual(len(self.requests), 1)
        path, headers = self.requests[0]
        self.assertEqual(path, "/api/upload/image")
        self.assertNotIn("Authorization", headers)
        self.assertEqual(headers.get_content_type(), "multipart/form-data")
        boundary = headers.get_boundary().encode()
        self.assertTrue(self.payload.startswith(b"--" + boundary + b"\r\n"))
        self.assertTrue(self.payload.endswith(b"\r\n--" + boundary + b"--\r\n"))
        self.assertIn(b"Content-Type: image/png\r\n\r\n" + sample_png(), self.payload)
        self.assertIn(('name="image"; filename="' + upload.filename + '"').encode(), self.payload)

    def test_proxy_environment_is_not_used_for_loopback(self):
        with patch.dict(os.environ, {"http_proxy": "http://127.0.0.1:1", "no_proxy": ""}):
            self.assertEqual(Call("ollama", "not-forwarded").send("/ok"), {"field": "reply"})
        self.assertNotIn("Authorization", self.requests[0][1])

    def test_comfy_desktop_bypasses_proxy_and_rejects_redirects(self):
        with (
            patch.object(genio, "COMFY_DESKTOP_PORT", genio.LOCAL_PORTS["comfy"]),
            patch.dict(os.environ, {"http_proxy": "http://127.0.0.1:1", "no_proxy": ""}),
            self.assertRaisesRegex(GenerationError, "redirect"),
        ):
            Call("comfy", "not-forwarded", comfy_desktop=True).send("/redirect")
        self.assertEqual([path for path, _ in self.requests], ["/redirect"])
        self.assertNotIn("Authorization", self.requests[0][1])

    def test_redirect_never_followed(self):
        with self.assertRaisesRegex(GenerationError, "redirect"):
            Call("ollama").send("/redirect")
        self.assertEqual([p for p, _ in self.requests], ["/redirect"])

    def test_response_cap_and_redaction(self):
        for path, limit in (("/error", 128), ("/body", 5), ("/body", 128)):
            with self.assertRaises(GenerationError) as raised:
                Call("ollama").send(path, limit=limit)
            self.assertNotIn("sensitive", str(raised.exception))

    def test_cancel_interrupts_blocked_read(self):
        stop = threading.Event()
        errors = []

        def run():
            try:
                Call("ollama", cancelled=stop.is_set).send("/slow")
            except GenerationError as exc:
                errors.append(str(exc))

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        self.assertTrue(self.started.wait(2))
        stop.set()
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, ["Generation stopped."])


if __name__ == "__main__":
    unittest.main()

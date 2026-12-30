"""Adjustable context and answer lengths for downloaded chat models."""

import json
import struct
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from aether import chat_limits, generation, models
from aether.app import Workspace
from aether.genio import Call
from tests.test_library_health import chat_check_request, install
from tests.test_models import GGUF, GIB, hardware

SHAPE = {
    "general.architecture": "sample",
    "sample.context_length": 32768,
    "sample.block_count": 24,
    "sample.embedding_length": 896,
    "sample.attention.head_count": 14,
    "sample.attention.head_count_kv": 2,
}
# 24 layers × 2 heads × (64 key + 64 value) × 2 bytes
TOKEN_BYTES = 12288


def gguf(changes=None, *, version=3, tail=b""):
    """A header-only GGUF with the fields llama.cpp writes for a chat model."""

    def text(value):
        return struct.pack("<Q", len(value)) + value.encode()

    def value(item):
        if isinstance(item, str):
            return struct.pack("<I", 8) + text(item)
        if isinstance(item, list):
            return struct.pack("<IIQ", 9, 4, len(item)) + struct.pack(f"<{len(item)}I", *item)
        return struct.pack("<II", 4, item)

    fields = {k: v for k, v in {**SHAPE, **(changes or {})}.items() if v is not None}
    body = b"".join(text(name) + value(item) for name, item in fields.items())
    return b"GGUF" + struct.pack("<IQQ", version, 0, len(fields)) + body + tail


class HeaderTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def read(self, data):
        path = self.folder / "model.gguf"
        path.unlink(missing_ok=True)
        path.write_bytes(data)
        chat_limits._cached.cache_clear()
        return chat_limits.header(path)

    def test_supported_context_and_cache_size(self):
        self.assertEqual(self.read(gguf()), (32768, TOKEN_BYTES))
        self.assertEqual(self.read(gguf(version=2)), (32768, TOKEN_BYTES))
        wide = {"sample.attention.key_length": 128, "sample.attention.value_length": 128}
        self.assertEqual(self.read(gguf(wide)).token_bytes, TOKEN_BYTES * 2)
        # Without a separate count, every attention head has its own key and value.
        single = self.read(gguf({"sample.attention.head_count_kv": None}))
        self.assertEqual(single.token_bytes, TOKEN_BYTES * 7)
        mixed = self.read(gguf({"sample.attention.head_count_kv": [2, 0] * 12}))
        self.assertEqual(mixed.token_bytes, TOKEN_BYTES // 2)

    def test_vocabulary_is_never_read(self):
        # A declared count larger than the file would fail if the reader continued.
        data = bytearray(gguf(tail=struct.pack("<Q", 20) + b"tokenizer.ggml.token"))
        data[16:24] = struct.pack("<Q", len(SHAPE) + 5)
        self.assertEqual(self.read(bytes(data)).trained, 32768)

    def test_unreadable_metadata_keeps_the_defaults(self):
        samples = [
            b"",
            GGUF,
            b"GGML" + gguf()[4:],
            gguf()[:-3],
            gguf(version=1),
            gguf({"sample.context_length": None}),
            gguf({"sample.context_length": "long"}),
            gguf({"sample.block_count": 0}),
            gguf({"sample.attention.head_count": 0}),
            gguf({"sample.attention.head_count_kv": [2, 2]}),
            gguf({"sample.block_count": 2**32 - 1}),
            gguf({"general.architecture": None}),
            gguf({"general.name": "x" * (chat_limits._HEADER_LIMIT + 1)}),
        ]
        for data in samples:
            with self.subTest(data=data[:40]):
                info = self.read(data)
                self.assertEqual(info, chat_limits.Header())
                limits = chat_limits.describe(
                    4 * GIB, info, saved={"context": 32768, "answer": 4096}
                )
                self.assertEqual((limits["context"], limits["answer"]), (2048, 512))
                self.assertEqual(len(limits["choices"]), 1)
        self.assertEqual(chat_limits.header(self.folder / "absent.gguf"), chat_limits.Header())


class EstimateTests(unittest.TestCase):
    def test_defaults_match_the_previous_fixed_limits(self):
        limits = chat_limits.DEFAULT
        self.assertEqual((limits["context"], limits["answer"]), (2048, 512))
        self.assertEqual((limits["prompt"], limits["characters"]), (6000, 6000))
        self.assertEqual(chat_limits.memory(2 * GIB), 3 * GIB)
        self.assertEqual(chat_limits.memory(8 * GIB), 10 * GIB)

    def test_memory_covers_the_extra_cache(self):
        for context in chat_limits.CONTEXTS:
            extra = chat_limits.memory(GIB, context, TOKEN_BYTES) - chat_limits.memory(GIB)
            self.assertGreaterEqual(extra, (context - 2048) * TOKEN_BYTES)
        larger = [chat_limits.memory(GIB, n, TOKEN_BYTES) for n in chat_limits.CONTEXTS]
        self.assertEqual(larger, sorted(set(larger)))

    def test_every_choice_leaves_room_for_the_default_prompt(self):
        info = chat_limits.Header(131072, TOKEN_BYTES)
        for choice in chat_limits.describe(GIB, info)["choices"]:
            for answer in choice["answers"]:
                saved = {"context": choice["context"], "answer": answer}
                limits = chat_limits.describe(GIB, info, saved)
                self.assertEqual((limits["context"], limits["answer"]), tuple(saved.values()))
                self.assertGreaterEqual(limits["prompt"], 6000)
                self.assertLessEqual(limits["prompt"], chat_limits.PROMPT)

    def test_choices_stop_at_the_trained_context(self):
        choices = chat_limits.describe(GIB, chat_limits.Header(8192, 1))["choices"]
        self.assertEqual([c["context"] for c in choices], [2048, 4096, 8192])
        short = chat_limits.describe(GIB, chat_limits.Header(1024, 1))["choices"]
        self.assertEqual([c["context"] for c in short], [2048])


class WorkspaceLimitTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = folder / "library"
        self.app = Workspace(self.root, isolated=True)
        self.addCleanup(self.app.close)
        self.api, self.hub = self.app.dispatch, self.app.hub
        self.enterContext(
            patch.object(self.hub, "hardware", return_value=hardware(llama_server=True))
        )
        self.memory = self.enterContext(
            patch.object(models, "_memory", return_value=(16 * GIB, 10 * GIB))
        )
        self.item = install(self.hub, source=gguf())
        self.uid = self.item.id

    def choose(self, context, answer, uid=None):
        return self.api(
            "chat-limits", {"id": uid or self.uid, "context": context, "answer": answer}
        )

    def row(self):
        return next(r for r in self.api("library", {})["inventory"] if r["id"] == self.uid)

    def wait(self, ticket):
        end = time.monotonic() + 5
        while time.monotonic() < end:
            status = self.api("status", ticket)
            if status["status"] != "running":
                return status
            time.sleep(0.01)
        self.fail("Job did not finish")

    def start(self):
        """Start the real runner path with a simulated llama-server process."""
        exe = self.root.parent / "trusted" / "llama-server"
        with (
            patch.object(models, "_tool", return_value=exe),
            patch.object(models.socket, "socket"),
            patch.object(models, "_smoke_test"),
            patch.object(models.subprocess, "Popen") as spawn,
        ):
            spawn.return_value.poll.return_value = None
            self.hub.start(self.uid)
        self.addCleanup(self.hub.stop)
        # The server's own prompt cache would grow past the reviewed estimate.
        self.assertEqual(spawn.call_args.kwargs["env"]["LLAMA_ARG_CACHE_RAM"], "0")
        args = spawn.call_args.args[0]
        return int(args[args.index("--ctx-size") + 1])

    def test_saved_choice_updates_every_estimate(self):
        before = self.row()
        self.assertEqual(before["limits"]["context"], 2048)
        self.assertIn("2,048-token", before["fit"]["reason"])
        self.choose(32768, 4096)
        after = self.row()
        need = chat_limits.memory(self.item.size, 32768, TOKEN_BYTES)
        self.assertGreater(need, before["chatBytes"])
        self.assertEqual(after["chatBytes"], need)
        self.assertEqual(after["limits"]["bytes"], need)
        self.assertIn("32,768-token", after["fit"]["reason"])
        plan = self.api("committee-plan", {"ids": [self.uid]})
        self.assertEqual(plan["needs"], {self.uid: need})
        self.assertEqual(plan["limits"][self.uid]["answer"], 4096)
        # Another session sharing this library uses the same choice.
        other = models.ModelHub(self.root, worker=1)
        item, path = other._installed(self.uid)
        self.assertEqual(other.chat_limits(item, path)["context"], 32768)

    def test_budget_refuses_a_context_that_no_longer_fits(self):
        base = chat_limits.memory(self.item.size)
        self.memory.return_value = (16 * GIB, base + (612 << 20))
        self.assertTrue(self.api("committee-plan", {"ids": [self.uid]})["sequential"])
        self.choose(32768, 512)
        self.assertEqual(self.api("committee-plan", {"ids": [self.uid]})["tooLarge"], [self.uid])
        with self.assertRaisesRegex(ValueError, "available RAM"):
            self.api("chat-check", chat_check_request(self.uid))

    def test_unsupported_choices_leave_the_saved_limits(self):
        self.choose(4096, 1024)
        short = install(self.hub, "short", gguf({"sample.context_length": 4096}))
        for context, answer in (
            (4096, 2048),
            (65536, 512),
            (3000, 512),
            (4096, 0),
            (4096, True),
            ("4096", 512),
            (4096.0, 512),
            ([], 512),
            (None, None),
        ):
            with self.subTest(context=context, answer=answer), self.assertRaises(ValueError):
                self.choose(context, answer)
        with self.assertRaisesRegex(ValueError, "listed"):
            self.choose(8192, 512, short.id)
        with self.assertRaises(ValueError):
            self.api("chat-limits", {"id": self.uid, "context": 4096, "answer": 512, "path": "x"})
        with self.assertRaises(ValueError):
            self.choose(4096, 512, "0" * 64)
        self.assertEqual(self.row()["limits"]["answer"], 1024)

    def test_damaged_settings_fall_back_and_removal_forgets_them(self):
        saved = self.hub._limits_file
        other = install(self.hub, "other", gguf())
        for content in ("{", "[]", json.dumps({self.uid: 4}), "[" * 100000):
            saved.write_text(content)
            self.assertEqual(self.row()["limits"]["context"], 2048)
        self.choose(8192, 2048)
        self.choose(4096, 512, other.id)
        self.assertEqual(set(json.loads(saved.read_text())), {self.uid, other.id})
        self.hub.remove(self.uid)
        self.assertEqual(set(json.loads(saved.read_text())), {other.id})

    def test_running_model_keeps_its_starting_limits(self):
        self.choose(16384, 4096)
        self.assertEqual(self.start(), 16384)
        self.assertEqual(self.api("state", {})["running"]["limits"]["answer"], 4096)
        with self.assertRaisesRegex(RuntimeError, "Stop the model"):
            self.choose(2048, 512)
        self.hub.stop()
        self.assertIsNone(self.hub.running())
        self.choose(2048, 512)
        self.assertEqual(self.start(), 2048)

    def test_limits_wait_for_model_jobs(self):
        with patch.object(self.app.jobs, "active", side_effect=lambda name: name == "committee"):
            with self.assertRaisesRegex(ValueError, "Wait"):
                self.choose(4096, 512)

    def test_chat_uses_the_longer_context_and_answer(self):
        self.choose(16384, 4096)
        self.start()
        request = {
            "provider": "llama",
            "mode": "chat",
            "model": "aether-local",
            "history": [
                {"role": "user", "content": "Earlier " * 2000},
                {"role": "assistant", "content": "Reply"},
            ],
            # A caller cannot raise the limits of the running model.
            "limits": {"context": 32768, "answer": 32768},
        }
        reply = {"choices": [{"message": {"content": "Long answer"}}]}
        with patch.object(Call, "send", return_value=reply) as send:
            result = self.wait(self.api("generate", {**request, "prompt": "x" * 32768}))
            self.assertEqual(result["result"], {"text": "Long answer"})
            with self.assertRaisesRegex(ValueError, "prompt"):
                self.api("generate", {**request, "prompt": "x" * 32769})
        body = send.call_args.args[1]
        self.assertEqual(body["max_tokens"], 4096)
        self.assertEqual(len(body["messages"]), 3)
        self.assertGreater(send.call_args.kwargs["timeout"], 600)

    def test_default_chat_request_is_unchanged(self):
        self.start()
        request = {"provider": "llama", "mode": "chat", "model": "aether-local"}
        reply = {"choices": [{"message": {"content": "Yes"}}]}
        with patch.object(Call, "send", return_value=reply) as send:
            self.wait(self.api("generate", {**request, "prompt": "x" * 6000}))
            with self.assertRaisesRegex(ValueError, "prompt"):
                self.api("generate", {**request, "prompt": "x" * 6001})
        self.assertEqual(send.call_args.args[1]["max_tokens"], 512)
        self.assertEqual(send.call_args.kwargs["timeout"], 600)

    def test_structured_drafts_keep_their_minimum(self):
        reply = {"choices": [{"message": {"content": "{}"}}]}
        call = Call("llama", "local")
        for answer, expected in ((512, 850), (4096, 4096)):
            limits = {"context": 16384, "answer": answer}
            with patch.object(Call, "send", return_value=reply) as send:
                generation._local_chat(call, "m", "Plan", [], structured=True, limits=limits)
            self.assertEqual(send.call_args.args[1]["max_tokens"], expected)

    def test_committee_applies_each_members_limits(self):
        second = install(self.hub, "second", gguf({"sample.context_length": 4096}))
        self.choose(16384, 2048)
        ids = [self.uid, second.id]
        request = {"ids": ids, "confirm": ids, "strategy": "sequential", "release": ""}
        with self.assertRaisesRegex(ValueError, "prompt"):
            self.api("committee-run", {**request, "prompt": "x" * 6001})
        prompts = {self.uid: "x" * 20000, second.id: "x" * 6001}
        with self.assertRaisesRegex(ValueError, "Invalid"):
            self.api("committee-run", {**request, "prompt": "x" * 20000, "memberPrompts": prompts})
        prompts[second.id] = "Short"
        with (
            patch.object(models.ModelHub, "start"),
            patch.object(models.ModelHub, "local_key", return_value="local"),
            patch.object(generation, "_local_chat", return_value={"text": "Yes"}) as chat,
        ):
            ticket = self.api(
                "committee-run", {**request, "prompt": "x" * 20000, "memberPrompts": prompts}
            )
            answers = self.wait(ticket)["result"]["answers"]
        self.assertEqual([a["text"] for a in answers], ["Yes", "Yes"])
        used = [call.kwargs["limits"]["answer"] for call in chat.call_args_list]
        self.assertEqual(used, [2048, 512])


if __name__ == "__main__":
    unittest.main()

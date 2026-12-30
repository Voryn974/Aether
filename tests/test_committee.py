"""Hardware rechecks and lifecycle for managed local Committee members."""

import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from aether import committee, generation, models
from aether.app import Workspace

GIB = 1 << 30
IDS = ["a" * 64, "b" * 64]
REQUEST = {"prompt": "Question", "ids": IDS, "confirm": IDS, "strategy": "parallel", "release": ""}


class CommitteeTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.session = Workspace(Path(root.name) / "models", offline=True)
        self.addCleanup(self.session.close)
        self.api = self.session.dispatch
        self.panel = self.session.committee
        self.item = SimpleNamespace(id=IDS[0], kind="chat", category="gguf", size=GIB)
        self.enterContext(
            patch.object(self.session.hub, "_installed", return_value=(self.item, None))
        )
        self.capacity = self.enterContext(patch.object(models, "cpu_capacity", return_value=8))
        self.memory = self.enterContext(
            patch.object(models, "_memory", return_value=(16 * GIB, 8 * GIB))
        )

    def test_cpu_workers_and_safe_budget(self):
        plan = self.api("committee-plan", {"ids": IDS})
        self.assertEqual(plan["limit"], 6)
        self.assertEqual(plan["needed"], 4 * GIB)
        self.assertTrue(plan["parallel"])
        self.capacity.return_value = 1
        self.assertFalse(self.panel.plan(IDS)["parallel"])
        self.capacity.return_value = 8
        self.memory.return_value = 8 * GIB, 4 * GIB
        self.assertFalse(self.panel.plan(IDS)["parallel"])
        self.assertTrue(self.panel.plan(IDS)["sequential"])
        self.memory.return_value = 8 * GIB, GIB
        self.assertEqual(committee.budget()[1], GIB // 2)
        self.assertEqual(self.panel.plan(IDS)["tooLarge"], IDS)
        with self.assertRaisesRegex(ValueError, "available RAM"):
            self.panel.validate(IDS, "sequential", "")

    def test_only_unique_downloaded_chat_models(self):
        for ids in (None, [], IDS[:1] * 2, ["local"], [{}], IDS * 257):
            with self.subTest(ids=str(ids)[:20]), self.assertRaises(ValueError):
                self.panel.plan(ids)
        self.item.kind = "image"
        with self.assertRaisesRegex(ValueError, "chat models"):
            self.panel.plan(IDS)

    def test_confirmation_and_recheck(self):
        for changes in (
            {"confirm": IDS[::-1]},
            {"confirm": True},
            {"strategy": "other"},
            {"structured": True},
            {"structured": {"path": "unrecognized"}},
            {"release": "a"},
        ):
            with self.assertRaises(ValueError):
                self.api("committee-run", {**REQUEST, **changes})
        self.assertTrue(self.panel.plan(IDS)["parallel"])
        self.memory.return_value = 16 * GIB, 4 * GIB
        with self.assertRaisesRegex(ValueError, "consecutive"):
            self.api("committee-run", REQUEST)
        self.assertFalse(self.session.jobs.tasks)

    def test_running_model_reused_or_explicitly_released(self):
        status = {"status": "tested", "id": IDS[0]}
        with (
            patch.object(self.session.hub, "running", return_value=status),
            patch.object(self.session.hub, "local_key", return_value="in-memory"),
            patch.object(generation, "_local_chat", return_value={"text": "Yes"}),
            patch.object(self.session.hub, "stop") as stop,
        ):
            self.assertEqual(self.panel.plan(IDS)["release"], IDS[0])
            with self.assertRaisesRegex(ValueError, "active model changed"):
                self.api("committee-run", REQUEST)
            self.memory.return_value = GIB, 0
            self.assertTrue(self.panel.plan(IDS[:1])["reuse"])
            result = self.panel.run(IDS[:1], "parallel", "", "x", lambda *_: None, lambda: False)
            self.assertEqual(result, {"answers": [{"id": IDS[0], "text": "Yes"}]})
            stop.assert_not_called()

    def test_worker_cleanup_even_if_one_fails(self):
        events = []

        def create(root, worker, threads):
            runtime = MagicMock()

            def start(uid, cancelled):
                events.append(("load", uid))
                if uid == IDS[0]:
                    raise ValueError("Cannot load model.")

            runtime.start.side_effect = start
            runtime.stop.side_effect = lambda: events.append(("stop", worker))
            runtime.local_key.return_value = "in-memory"
            return runtime

        with (
            patch.object(models, "ModelHub", side_effect=create),
            patch.object(generation, "_local_chat", return_value={"text": "Answer"}),
        ):
            answers = self.panel.run(
                IDS, "sequential", "", "Question", lambda *_: None, lambda: False
            )["answers"]
        self.assertEqual(events, [("load", IDS[0]), ("stop", 1), ("load", IDS[1]), ("stop", 1)])
        self.assertIn("error", answers[0])
        self.assertEqual(answers[1]["text"], "Answer")
        self.assertFalse(self.panel._workers)

    def test_cancel_parallel_workers_and_guard_other_actions(self):
        barrier = threading.Barrier(3)
        workers = []

        def create(root, worker, threads):
            runtime = MagicMock()
            workers.append(runtime)

            def start(uid, cancelled):
                barrier.wait(timeout=4)
                end = time.monotonic() + 4
                while not cancelled() and time.monotonic() < end:
                    time.sleep(0.005)
                models._cancel(cancelled)

            runtime.start.side_effect = start
            return runtime

        with patch.object(models, "ModelHub", side_effect=create):
            ticket = self.api("committee-run", REQUEST)
            barrier.wait(timeout=4)
            with self.assertRaises(ValueError):
                self.api("committee-run", REQUEST)
            for action in ("start", "stop", "remove", "download"):
                with self.assertRaisesRegex(ValueError, "committee"):
                    self.api(action, {})
            task = self.session.jobs.tasks[ticket["id"]]
            self.api("cancel", ticket)
            task.thread.join(5)
            self.assertEqual(self.api("status", ticket)["status"], "error")
            self.assertFalse(self.panel._workers)
            self.assertEqual(len(workers), 2)
            for worker in workers:
                worker.stop.assert_called_once()

    def test_token_counts_and_no_provider_envelope(self):
        for data in (
            {"usage": {"input_tokens": 9, "output_tokens": 8}},
            {"usage": {"prompt_tokens": 9, "completion_tokens": 8}},
            {"usageMetadata": {"promptTokenCount": 9, "totalTokenCount": 17}},
        ):
            self.assertEqual(
                generation._text("Answer", data),
                {"text": "Answer", "usage": {"input": 9, "output": 8}},
            )
        self.assertEqual(
            generation._text("Fine", {"usage": {"input_tokens": False, "output_tokens": 5}}),
            {"text": "Fine"},
        )


if __name__ == "__main__":
    unittest.main()

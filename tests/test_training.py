"""LoRA training contract and privacy checks without models or a running trainer."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aether import training
from aether.app import Workspace
from aether.genio import Call, GenerationError


def settings():
    return {
        "name": "SkyStudy",
        "checkpoint": "landscapes.safetensors",
        "folder": "Spring",
        "caption": "Sky-study, watercolor clouds",
        "resolution": 384,
        "steps": 50,
        "rank": 4,
        "rate": 0.00005,
        "precision": "bf16",
        "seed": 76,
    }


class Trainer:
    """Minimal local trainer interface with a controllable terminal state."""

    def __init__(self):
        self.nodes = {
            "CheckpointLoaderSimple": (
                "nodes",
                {
                    "ckpt_name": [["landscapes.safetensors", "unsafe.ckpt", "../x.safetensors"]],
                },
            ),
            "LoadImageDataSetFromFolder": (
                "comfy_extras.nodes_dataset",
                {
                    "folder": [
                        "COMBO",
                        {"options": ["Spring", "../other", "C:/input", "NUL", "bad."]},
                    ],
                },
            ),
            "ImageScale": ("nodes", {}),
            "MakeTrainingDataset": ("comfy_extras.nodes_dataset", {}),
            "TrainLoraNode": (
                "comfy_extras.nodes_train",
                {
                    "algorithm": ["COMBO", {"options": ["LoRA", "LoKr"]}],
                    "existing_lora": [["[None]"]],
                    "training_dtype": [["bf16", "fp32", "none"]],
                    "lora_dtype": [["bf16", "fp32"]],
                },
            ),
            "SaveLoRA": ("comfy_extras.nodes_train", {"prefix": ["STRING"]}),
        }
        self.jobs = []
        self.status = {"status_str": "success", "completed": True}
        self.deleted = []

    def send(self, path, body=None, **kwargs):
        if path.startswith("/api/object_info/"):
            key = path.rsplit("/", 1)[1]
            module, required = self.nodes[key]
            optional = {"texts": ["STRING"]} if key == "MakeTrainingDataset" else {}
            return {
                key: {
                    "python_module": module,
                    "input": {"required": required, "optional": optional},
                }
            }
        if path == "/api/prompt":
            self.jobs.append(body["prompt"])
            return {"prompt_id": "my-job"}
        if path == "/api/history/my-job":
            return {"my-job": {"status": self.status}} if self.status else {}
        if path == "/api/queue":
            self.deleted.append(body)
            return b""
        raise AssertionError(path)


class TrainingTests(unittest.TestCase):
    def setUp(self):
        self.trainer = Trainer()
        self.call = Call("comfy")
        self.send = self.enterContext(patch.object(Call, "send", side_effect=self.trainer.send))

    def test_training_scan_filters_input_names_without_submitting(self):
        self.assertEqual(
            training.scan(self.call),
            {
                "checkpoints": ["landscapes.safetensors"],
                "folders": ["Spring"],
            },
        )
        self.assertEqual(len(self.send.call_args_list), 6)
        self.assertEqual(self.trainer.jobs, [])

    def test_offline_session_still_requires_explicit_local_consent(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = Workspace(root / "models", offline=True, data_root=root / "profile")
        self.addCleanup(app.close)
        for action, payload in (
            ("training-scan", {}),
            ("training-scan", {"confirm": 1}),
            ("training-run", {"settings": settings()}),
            ("training-run", {"settings": settings(), "confirm": "yes"}),
            ("training-run", {"settings": settings(), "confirm": True, "workflow": {}}),
        ):
            with self.subTest(action=action), self.assertRaises(ValueError):
                app.dispatch(action, payload)
        self.send.assert_not_called()
        ticket = app.dispatch("training-run", {"settings": settings(), "confirm": True})
        app.jobs.get(ticket["id"]).thread.join(5)
        self.assertEqual(app.dispatch("status", ticket)["status"], "done")
        self.assertEqual(len(self.trainer.jobs), 1)
        self.assertNotIn(settings()["caption"], json.dumps(app.dispatch("state", {})))

    def test_only_a_fixed_graph_and_no_checkpoint_changes(self):
        result = training.run(self.call, settings())
        self.assertRegex(result["prefix"], "^Aether_SkyStudy_[0-9a-f]{12}$")
        (graph,) = self.trainer.jobs
        self.assertEqual({node["class_type"] for node in graph.values()}, self.trainer.nodes.keys())
        self.assertEqual(graph["1"]["inputs"], {"ckpt_name": "landscapes.safetensors"})
        self.assertEqual(graph["2"]["inputs"], {"folder": "Spring"})
        self.assertEqual(graph["3"]["inputs"]["width"], 384)
        self.assertEqual(graph["4"]["inputs"]["texts"], settings()["caption"])
        job = graph["5"]["inputs"]
        self.assertEqual((job["rank"], job["steps"], job["seed"]), (4, 50, 76))
        self.assertEqual((job["algorithm"], job["existing_lora"]), ("LoRA", "[None]"))
        self.assertEqual((job["training_dtype"], job["lora_dtype"]), ("bf16", "bf16"))
        self.assertEqual(
            graph["6"]["inputs"],
            {
                "lora": ["5", 0],
                "prefix": result["prefix"],
                "steps": ["5", 2],
            },
        )

    def test_invalid_settings_do_not_connect(self):
        for key, value in (
            ("name", "../overwrite"),
            ("checkpoint", "x.ckpt"),
            ("folder", "A/B"),
            ("folder", "aux"),
            ("folder", "x..y"),
            ("caption", "embedding:style"),
            ("caption", "a：b"),
            ("caption", "<lora:other:1>"),
            ("caption", "x" * 501),
            ("resolution", 100000),
            ("rank", True),
            ("rank", 128),
            ("steps", 0),
            ("steps", 5001),
            ("steps", False),
            ("seed", 2**32),
            ("rate", float("nan")),
            ("rate", 1),
            ("precision", "fp16"),
            ("nodes", {}),
            ("host", "example.com"),
        ):
            with self.subTest(key=key, value=value), self.assertRaises(GenerationError):
                training.run(self.call, {**settings(), key: value})
        self.send.assert_not_called()

    def test_post_review_changes_and_custom_nodes_are_rejected(self):
        for key, value in (("folder", "Winter"), ("checkpoint", "new.safetensors")):
            with self.assertRaisesRegex(GenerationError, "changed"):
                training.run(self.call, {**settings(), key: value})
        self.trainer.nodes["SaveLoRA"] = ("custom_nodes.save", {"prefix": ["STRING"]})
        with self.assertRaisesRegex(GenerationError, "built-in"):
            training.run(self.call, settings())
        self.assertEqual(self.trainer.jobs, [])

    def test_failed_or_incomplete_job_never_reports_success_or_retries(self):
        self.trainer.status = {
            "completed": False,
            "status_str": "error",
            "message": "private inputs",
        }
        with self.assertRaises(GenerationError) as error:
            training.run(self.call, settings())
        self.assertNotIn("private", str(error.exception))
        self.assertEqual(len(self.trainer.jobs), 1)

    def test_cancellation_is_limited_to_our_pending_job(self):
        self.call.cancelled = lambda: bool(self.trainer.jobs)
        self.trainer.status = None
        with self.assertRaisesRegex(GenerationError, "stopped"):
            training.run(self.call, settings())
        self.assertEqual(self.trainer.deleted, [{"delete": ["my-job"]}])
        self.assertNotIn("interrupt", str(self.send.call_args_list))

    def test_desktop_scan_run_and_pending_job_cleanup_stay_on_approved_service(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = Workspace(root / "models", offline=True, data_root=root / "profile")
        self.addCleanup(app.close)
        desktop = {"comfyDesktop": True, "confirm": "comfy-desktop"}
        for action, params in (("training-scan", {}), ("training-run", {"settings": settings()})):
            for wrong in ({"confirm": True}, {"comfyDesktop": False}, {"comfyDesktop": 1}):
                with self.assertRaises(ValueError):
                    app.dispatch(action, {**params, **desktop, **wrong})
        self.send.assert_not_called()
        requests = []

        def send(call, path, body=None, **kwargs):
            requests.append((path, call.comfy_desktop))
            if path == "/api/prompt":
                call.cancelled = lambda: True
            return self.trainer.send(path, body, **kwargs)

        with patch.object(Call, "send", send):
            scan = app.dispatch("training-scan", desktop)
            app.jobs.get(scan["id"]).thread.join(5)
            self.assertEqual(app.dispatch("status", scan)["status"], "done")
            run = app.dispatch("training-run", {**desktop, "settings": settings()})
            app.jobs.get(run["id"]).thread.join(5)
            self.assertEqual(app.dispatch("status", run)["status"], "error")
        self.assertEqual(requests[-1], ("/api/queue", True))
        self.assertTrue(all(selected for _, selected in requests))
        self.assertEqual(self.trainer.deleted, [{"delete": ["my-job"]}])

    def test_unsafe_job_identifier_never_becomes_a_request_path(self):
        send = self.trainer.send
        self.send.side_effect = lambda path, *a, **kw: (
            {"prompt_id": "../private"} if path == "/api/prompt" else send(path, *a, **kw)
        )
        with self.assertRaises(GenerationError):
            training.run(self.call, settings())
        self.assertNotIn("../private", str(self.send.call_args_list))

    def test_no_cloud_or_credentialed_transport(self):
        for provider in (Call("openai"), Call("comfy", key="unneeded"), Call("comfy", worker=1)):
            with self.assertRaises(GenerationError):
                training.run(provider, settings())
        self.send.assert_not_called()

    def test_scan_rejects_missing_capabilities(self):
        trainer = self.trainer.nodes["TrainLoraNode"][1]
        trainer["algorithm"] = [[]]
        with self.assertRaisesRegex(GenerationError, "compatible"):
            training.scan(self.call)

    def test_wait_is_bounded_and_never_interrupts_running_work(self):
        self.trainer.status = None
        with (
            patch.object(training, "_MAX_SECONDS", 0),
            self.assertRaisesRegex(GenerationError, "hours"),
        ):
            training.run(self.call, settings())
        self.assertEqual(self.trainer.deleted, [])


if __name__ == "__main__":
    unittest.main()

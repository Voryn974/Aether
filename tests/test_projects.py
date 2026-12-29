"""Project records are inert user choices, isolated from ordinary settings."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from aether.app import Workspace
from aether.projects import Projects


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.store = Projects()

    def change(self, op, uid="", **fields):
        return self.store.change(
            {
                "op": op,
                "id": uid,
                "revision": self.store.read()["revision"],
                "confirm": True,
                **fields,
            }
        )["id"]

    def project(self, title="Sketches", model=None):
        return self.change("save-project", title=title, brief="Draft", model=model)

    def test_review_and_revision_required(self):
        request = {
            "op": "approve-memory",
            "id": "",
            "revision": "",
            "confirm": True,
            "project": "",
            "text": "Use metric measurements",
        }
        for field in request:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.store.change({k: v for k, v in request.items() if k != field})
        for change in (
            {"path": "private.md"},
            {"confirm": 1},
            {"confirm": "true"},
            {"confirm": False},
            {"project": "a" * 32},
            {"project": []},
            {"id": "invented"},
            {"op": "automatic-memory"},
            {"op": ["approve-memory"]},
            {"text": {"prompt": "ignored"}},
            {"text": " "},
            {"text": "a" * 801},
            {"text": "a\0b"},
            {"text": "\ud800"},
            {"text": "display\u202ehidden"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.store.change({**request, **change})
        self.assertEqual(self.store.read(), self.store.defaults)
        result = self.store.change(request)
        with self.assertRaisesRegex(ValueError, "changed"):
            self.store.change(request)
        result["data"]["memories"][0]["text"] = "Changed"
        self.assertEqual(self.store.read()["memories"][0]["text"], request["text"])

    def test_projects_are_independent(self):
        a = self.project()
        b = self.project("Recipes")
        self.assertRegex(a, r"^[0-9a-f]{32}$")
        note = self.change("save-source", project=a, kind="note", title="Style", text="Muted")
        self.change("save-source", project=b, kind="file", title="List.md", text="- Flour")
        self.change("approve-memory", project=a, text="Pastels")
        keep = self.change("approve-memory", project=b, text="Sourdough")
        general = self.change("approve-memory", project="", text="Oats")
        self.change("approve-memory", general, project="", text="Oat milk")
        with self.assertRaises(ValueError):
            self.change("delete-source", note, project=b)
        self.change("save-source", note, project=a, kind="note", title="Style", text="Updated")
        self.change("save-project", a, title="Paint", brief="", model=None)
        self.assertEqual(self.store.read()["projects"][0]["sources"][0]["text"], "Updated")
        self.change("delete-project", a)
        records = self.store.snapshot()
        self.assertFalse(records["protected"])
        self.assertEqual([record["id"] for record in records["projects"]], [b])
        self.assertEqual([m["id"] for m in records["memories"]], [keep, general])
        self.assertEqual(records["memories"][-1]["text"], "Oat milk")
        self.change("forget-memory", general)
        self.assertNotIn("Oat milk", json.dumps(self.store.snapshot()))

    def test_limit_enforcement_is_atomic(self):
        a = self.project()
        size = "x" * 32768
        for index in range(7):
            self.change("save-source", project=a, kind="file", title=f"{index}.txt", text=size)
        previous = self.store.read()
        with self.assertRaisesRegex(ValueError, "256 KiB"):
            self.change("save-source", project=a, kind="file", title="8.txt", text=size)
        self.assertEqual(self.store.read(), previous)
        self.store.clear_session()
        a = self.project()
        for n in range(24):
            self.change("save-source", project=a, kind="note", title=f"{n}", text="Small")
        with self.assertRaisesRegex(ValueError, "24 notes"):
            self.change("save-source", project=a, kind="note", title="Next", text="Small")
        for n in range(15):
            self.project(f"Project {n}")
        with self.assertRaisesRegex(ValueError, "16 projects"):
            self.project("Next project")
        for n in range(64):
            self.change("approve-memory", project="", text=f"Example {n}")
        with self.assertRaisesRegex(ValueError, "64 approved"):
            self.change("approve-memory", project="", text="Over limit")

    def test_model_selection_is_strict(self):
        for provider, model, effort in (
            ("openai", "gpt-5", "medium"),
            ("anthropic", "claude-sonnet-4-6", "high"),
            ("gemini", "gemini-3-flash-preview", "low"),
            ("llama", "1" * 64, "default"),
            ("ollama", "sample:5b", "default"),
            ("lmstudio", "vendor/model", "default"),
        ):
            self.project(provider, {"provider": provider, "model": model, "effort": effort})
        for target in (
            {"provider": "openai", "model": "gpt-5", "effort": "high", "key": "x"},
            {"provider": "openai", "model": "claude-demo", "effort": "high"},
            {"provider": "llama", "model": "aether-local", "effort": "default"},
            {"provider": "ollama", "model": "example:cloud", "effort": "default"},
            {"provider": "lmstudio", "model": "offline", "effort": "high"},
            {"provider": "local", "model": "anything", "effort": "default"},
            {"provider": [], "model": {}, "effort": "default"},
            "default",
        ):
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.project("Invalid", target)

    def test_files_are_reviewed_plain_text_only(self):
        a = self.project()
        reference = {"project": a, "kind": "file", "title": "note.markdown", "text": "Notes"}
        for title in ("../one.txt", "C:\\one.md", "a:b.md", "a.exe", "link.md.js", "x\n.md"):
            with self.assertRaises(ValueError):
                self.change("save-source", **{**reference, "title": title})
        for other in (
            {"kind": "shell"},
            {"url": "https://example.invalid"},
            {"text": "é" * 16385},
            {"text": b"data"},
            {"text": "\x7f"},
        ):
            with self.assertRaises(ValueError):
                self.change("save-source", **{**reference, **other})
        uid = self.change("save-source", **reference)
        with self.assertRaises(ValueError):
            self.change("save-source", uid, **{**reference, "kind": "note"})
        self.change("delete-source", uid, project=a)
        self.assertEqual(self.store.read()["projects"][0]["sources"], [])

    def test_recheck_schema_on_decode(self):
        self.project()
        good = self.store.read()
        self.assertEqual(self.store.decode(json.dumps(good).encode()), good)
        first = good["projects"][0]
        for record in (
            {**good, "protected": False},
            {**good, "revision": ""},
            {**good, "projects": [{**first, "handler": {}}]},
            {**good, "projects": [{**first, "title": " "}]},
            {**good, "projects": [{**first, "brief": "x" * 2401}]},
            {**good, "projects": [{**first, "sources": [{}]}]},
            {**good, "projects": [first, {**first, "title": "Duplicate ID"}]},
            {**good, "memories": [{"id": first["id"], "project": "", "text": "Duplicate"}]},
        ):
            with self.assertRaises(ValueError):
                self.store.decode(json.dumps(record).encode())
        with self.assertRaisesRegex(ValueError, "distinct"):
            self.project("sketches")
        with self.assertRaisesRegex(ValueError, "reserved"):
            self.project("General")

    def test_workspace_never_persists_in_a_plain_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, "protected"):
                Projects(root)
            app = Workspace(root / "models", data_root=root / "preferences")
            try:
                request = {
                    "op": "approve-memory",
                    "id": "",
                    "revision": app.dispatch("projects", {})["revision"],
                    "confirm": True,
                    "project": "",
                    "text": "Synthetic private note",
                }
                app.dispatch("project-change", deepcopy(request))
                with self.assertRaises(ValueError):
                    app.dispatch("projects", {"path": "other.json"})
                self.assertNotIn(request["text"], json.dumps(app.dispatch("state", {})))
                self.assertFalse(list(root.rglob("projects.json")))
                app.dispatch("clear", {})
                self.assertFalse(app.dispatch("projects", {})["memories"])
            finally:
                app.close()
            with self.assertRaisesRegex(ValueError, "Session ended"):
                app.dispatch("project-change", request)

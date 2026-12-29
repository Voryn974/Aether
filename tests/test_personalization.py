"""Saved preferences must not carry session state into a new conversation."""

import json
import os
import tempfile
import unittest
from pathlib import Path

from aether.app import Workspace
from aether.groups import ModelGroups
from aether.instructions import Instructions


class PersonalizationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.settings = self.root / "private"
        self.app = Workspace(self.root / "models", data_root=self.settings)
        self.addCleanup(self.app.close)

    def test_defaults_and_saved_rules_survive_session_clear(self):
        initial = self.app.dispatch("instructions", {})
        self.assertFalse(initial["enabled"])
        self.assertTrue(initial["cloud"])
        self.assertFalse(initial["creative"])
        self.assertFalse(self.settings.joinpath("instructions.json").exists())
        flags = {**initial, "enabled": True, "text": "  Use professional language.\nNo emojis.  "}
        saved = self.app.dispatch("instructions-save", flags)
        self.assertEqual(saved["text"], flags["text"].strip())
        self.app.dispatch("clear", {})
        self.assertEqual(self.app.dispatch("instructions", {}), saved)
        self.assertFalse(self.app.dispatch("state", {})["cloud"])
        self.assertNotIn("professional", json.dumps(self.app.dispatch("state", {})))
        self.assertEqual(Instructions(self.settings).read(), saved)
        if os.name == "posix":
            self.assertEqual((self.settings / "instructions.json").stat().st_mode & 0o777, 0o600)
        paused = {**saved, "enabled": False}
        self.assertEqual(self.app.dispatch("instructions-save", paused), paused)
        self.assertEqual(self.app.dispatch("instructions-reset", {"confirm": True}), initial)
        self.assertFalse((self.settings / "instructions.json").exists())

    def test_invalid_changes_leave_existing_rules_alone(self):
        valid = self.app.dispatch(
            "instructions-save",
            dict(Instructions.defaults, enabled=True, text="Use plain language."),
        )
        for change in (
            {"text": ""},
            {"text": "  "},
            {"cloud": 1},
            {"creative": "on"},
            {"enabled": 0},
            {"text": "\0"},
            {"text": "a" * 4001},
            {"text": "\ud800"},
            {"extra": "private"},
        ):
            with self.subTest(keys=list(change)), self.assertRaises(ValueError):
                self.app.dispatch("instructions-save", {**valid, **change})
        with self.assertRaises(ValueError):
            self.app.dispatch("instructions-reset", {"confirm": 1})
        self.assertEqual(self.app.dispatch("instructions", {}), valid)

    def test_unicode_boundary_and_corrupt_file(self):
        rules = Instructions(self.settings)
        data = {**Instructions.defaults, "enabled": True, "text": "\U0001d504" * 4000}
        rules.save(data)
        self.assertEqual(rules.read(), data)
        path = self.settings / "instructions.json"
        path.write_bytes(b"broken")
        self.assertEqual(rules.read(), Instructions.defaults)
        with self.assertRaises(ValueError):
            rules.save(data)
        with self.assertRaises(ValueError):
            rules.reset()
        self.assertEqual(path.read_bytes(), b"broken")

    def test_group_manual_provider_ids_and_downloaded_model(self):
        group = {
            "name": "Writing",
            "members": [
                "openai/gpt-example",
                "anthropic/claude-example",
                "gemini/gemini-example",
                "a" * 64,
            ],
        }
        payload = {"groups": [group]}
        self.assertEqual(self.app.dispatch("committee-groups-save", payload), payload)
        self.app.dispatch("clear", {})
        self.assertEqual(ModelGroups(self.settings, self.app.providers).read(), payload)
        for changed in (
            {**group, "name": "Writing\n"},
            {**group, "members": ["other/model"]},
            {**group, "members": ["openai/gpt-image-1"]},
            {**group, "members": ["openai/gpt-example"] * 2},
            {**group, "members": []},
            {**group, "prompt": "Unwanted"},
        ):
            with self.assertRaises(ValueError):
                self.app.dispatch("committee-groups-save", {"groups": [changed]})
        with self.assertRaises(ValueError):
            self.app.dispatch(
                "committee-groups-save", {"groups": [group, {**group, "name": "WRITING"}]}
            )
        self.assertEqual(self.app.dispatch("committee-groups", {}), payload)
        self.app.dispatch("committee-groups-save", {"groups": []})
        self.assertEqual(self.app.dispatch("committee-groups", {}), {"groups": []})

    def test_memory_only_rules_and_groups_are_detached(self):
        rules = Instructions()
        payload = dict(Instructions.defaults, text="Friendly", enabled=True)
        saved = rules.save(payload)
        saved["text"] = "mutated"
        self.assertEqual(rules.read()["text"], "Friendly")
        copy = rules.read()
        copy["text"] = "edited"
        self.assertEqual(rules.read()["text"], "Friendly")
        self.assertEqual(rules.reset(), Instructions.defaults)


if __name__ == "__main__":
    unittest.main()

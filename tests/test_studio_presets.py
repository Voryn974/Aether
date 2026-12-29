"""No device access, cloud grants or original media in named image settings."""

import secrets
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from aether.app import Workspace
from aether.protected import ProfileFolder
from aether.studio_presets import StudioPresets


def recipe(**values):
    return {
        "provider": "comfy",
        "comfyDesktop": False,
        "model": "alpine.safetensors",
        "name": "Ink study",
        "raw": None,
        "turboVariant": "",
        "settings": {
            "width": 768,
            "height": 512,
            "steps": 22,
            "cfg": 7,
            "seed": 7,
            "loras": [{"id": "b" * 64, "weight": 0.75}],
        },
        **values,
    }


def add(store, row):
    return store.change({"revision": store.read()["revision"], "confirm": True, "save": row})


class PresetTests(unittest.TestCase):
    def setUp(self):
        self.store = StudioPresets()

    def test_standard_workspace_discards_presets_without_touching_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                StudioPresets(Path(folder))
            app = Workspace(Path(folder) / "models", offline=True, data_root=Path(folder))
            self.addCleanup(app.close)
            result = app.dispatch(
                "image-preset-change", {"confirm": True, "revision": "", "save": recipe()}
            )
            self.assertFalse(result["protected"])
            self.assertEqual(result["items"], [recipe()])
            result["items"].clear()
            self.assertEqual(len(app.dispatch("image-presets", {})["items"]), 1)
            self.assertFalse(list(Path(folder).rglob("studio-presets.json")))
            app.dispatch("clear", {})
            self.assertFalse(app.dispatch("image-presets", {})["items"])

    def test_protected_profile_reopens_with_explicit_prompt_and_no_plaintext(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        folder = ProfileFolder(path)
        password = secrets.token_urlsafe(24)
        profile = folder.create("Studio", password)
        store = StudioPresets(profile)
        item = recipe(raw="Private sketch at noon")
        item["settings"]["negative"] = "No people"
        self.assertTrue(add(store, item)["protected"])
        store.clear_session()
        profile.close()
        for file in path.rglob("*"):
            if file.is_file():
                self.assertNotIn(item["raw"].encode(), file.read_bytes())
        unlocked = folder.unlock(profile.uid, password)
        self.addCleanup(unlocked.close)
        self.assertEqual(StudioPresets(unlocked).read()["items"], [item])

    def test_rejects_unknown_or_transient_control_data(self):
        for key, value in {
            "initImage": "0" * 64,
            "edit": {"mask": "0" * 64},
            "workflow": {},
            "compute": {},
            "approval": "once",
            "confirmUnknown": True,
            "negative": "No opt-in",
            "device": "vulkan0",
            "width": True,
            "cfg": float("nan"),
            "seed": -1,
            "steps": 99999,
            "loras": [{"id": "c" * 64, "weight": 1, "extra": "text"}],
        }.items():
            row = recipe()
            row["settings"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                add(self.store, row)
        for row in (
            recipe(name=""),
            recipe(model="../file.safetensors"),
            recipe(provider="openai"),
            recipe(comfyDesktop=1),
            recipe(raw="\0"),
            recipe(approval="once"),
            recipe(provider="diffusion"),
        ):
            with self.assertRaises(ValueError):
                add(self.store, row)
        self.assertFalse(self.store.read()["items"])

    def test_each_edit_requires_current_review(self):
        one = add(self.store, recipe())
        with self.assertRaisesRegex(ValueError, "different preset name"):
            add(self.store, recipe(name="INK study"))
        delete = {"revision": one["revision"], "remove": recipe()["name"], "confirm": True}
        with self.assertRaises(ValueError):
            self.store.change({**delete, "confirm": False})
        second = recipe(name="Second", provider="diffusion", model="f" * 64)
        add(self.store, deepcopy(second))
        with self.assertRaisesRegex(ValueError, "changed"):
            self.store.change(delete)
        self.assertEqual(
            self.store.change({**delete, "revision": self.store.read()["revision"]})["items"],
            [second],
        )

    def test_capped_list_and_no_implicit_overwrite(self):
        for number in range(16):
            add(self.store, recipe(name="Take " + str(number)))
        with self.assertRaisesRegex(ValueError, "16"):
            add(self.store, recipe())
        self.assertEqual(len(self.store.snapshot()["items"]), 16)

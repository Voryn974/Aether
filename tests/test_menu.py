"""Menu preferences hold page names only, in one private file."""

import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from aether.app import Workspace
from aether.menu import MenuStore
from aether.profile_session import _standard_copy

MENU = {"assistant": {"order": ["studio", "chat", "inbox"], "hidden": ["inbox"]}}
CHANGE = {"group": "assistant", "menu": MENU["assistant"]}
DAILY = {"order": ["calendar", "today"], "hidden": []}


class MenuTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.settings = self.root / "private"
        self.file = self.settings / "menu.json"
        self.app = Workspace(self.root / "models", data_root=self.settings)
        self.addCleanup(self.app.close)

    def test_saved_menu_survives_clear_and_reopening(self):
        self.assertEqual(self.app.dispatch("menu", {}), {})
        self.assertFalse(self.file.exists())
        self.assertEqual(self.app.dispatch("menu-save", CHANGE), MENU)
        if os.name == "posix":
            self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.app.dispatch("clear", {})
        self.assertEqual(self.app.dispatch("menu", {}), MENU)
        self.assertEqual(MenuStore(self.settings).read(), MENU)
        self.assertEqual(_standard_copy(self.app)["menu.json"], MENU)
        self.assertEqual(self.app.dispatch("menu-save", {"group": "assistant", "menu": None}), {})
        self.assertFalse(self.file.exists())

    def test_names_from_another_edition_or_version_are_kept(self):
        saved = {**MENU, "future": {"order": ["new-page"], "hidden": []}}
        self.app.menu.save(saved)
        changed = self.app.dispatch("menu-save", {"group": "daily", "menu": DAILY})
        self.assertEqual(changed, {**saved, "daily": DAILY})
        self.assertEqual(MenuStore(self.settings).read(), changed)

    def test_two_windows_keep_each_others_menus(self):
        other = MenuStore(self.settings)
        self.app.dispatch("menu-save", CHANGE)
        other.change({"group": "daily", "menu": DAILY})
        self.app.dispatch("menu-save", {"group": "assistant", "menu": None})
        self.assertEqual(self.app.menu.read(), {"daily": DAILY})
        self.app.dispatch("menu-save", CHANGE)
        self.assertEqual(other.read(), {**MENU, "daily": DAILY})

        # Many saves at once, each from its own store, must all survive.
        def save(n):
            MenuStore(self.settings).change({"group": f"menu{n}", "menu": DAILY})

        with ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(save, range(5)))
        self.assertEqual(len(other.read()), 7)

    def test_a_menu_locked_by_another_window_is_unchanged(self):
        self.app.dispatch("menu-save", CHANGE)
        with (
            patch("PySide6.QtCore.QLockFile.tryLock", return_value=False),
            self.assertRaises(ValueError),
        ):
            self.app.dispatch("menu-save", {"group": "assistant", "menu": None})
        self.assertEqual(self.app.menu.read(), MENU)

    def test_invalid_menus_leave_the_saved_one_alone(self):
        self.app.dispatch("menu-save", CHANGE)
        for menu in (
            [],
            {"Assistant": MENU["assistant"]},
            {"assistant": ["chat"]},
            {"assistant": {"order": ["chat"]}},
            {"assistant": {"order": ["chat"], "hidden": [], "note": "x"}},
            {"assistant": {"order": ["chat", "chat"], "hidden": []}},
            {"assistant": {"order": ["chat"], "hidden": ["inbox"]}},
            {"assistant": {"order": ["<b>"], "hidden": []}},
            {"assistant": {"order": [["chat"]], "hidden": []}},
            {"assistant": {"order": [f"page{n}" for n in range(65)], "hidden": []}},
            {f"menu{n}": MENU["assistant"] for n in range(9)},
        ):
            with self.subTest(menu=menu), self.assertRaises(ValueError):
                self.app.menu.save(menu)
        for change in ({}, MENU, {**CHANGE, "extra": 1}, {"group": 1, "menu": None}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.app.dispatch("menu-save", change)
        self.assertEqual(self.app.menu.read(), MENU)

    def test_a_damaged_file_opens_the_standard_menu_and_is_not_replaced(self):
        self.app.dispatch("menu-save", CHANGE)
        damaged = json.dumps({"assistant": "chat"})
        self.file.write_text(damaged, encoding="ascii")
        self.assertEqual(self.app.dispatch("menu", {}), {})
        with self.assertRaises(ValueError):
            self.app.dispatch("menu-save", CHANGE)
        self.assertEqual(self.file.read_text(encoding="ascii"), damaged)

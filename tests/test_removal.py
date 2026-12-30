"""The uninstaller deletes only reviewed files that Aether wrote. All data here is fictional."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aether import credential_store, removal
from aether.__main__ import parse_args

UID = "a" * 32
HASH = "b" * 64


class Store:
    name = "Test store"

    def __init__(self, keys=()):
        self.keys = set(keys)
        self.asked = None

    def saved(self, profiles):
        self.asked = profiles
        return sorted(self.keys)

    def perform(self, action, profile, provider):
        assert action == "delete"
        self.keys.remove((profile, provider))


class RemovalTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.home / ".aether"

    def write(self, name, size=10):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
        return path

    def names(self):
        return {p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file()}

    def group(self, plan, key):
        return {i.path.relative_to(self.root).as_posix() for i in plan.group(key).items}

    def record(self, uid, repo):
        self.write(f"models/.index/{uid}.json").write_text(json.dumps({"repo": repo}))

    def fill(self):
        for name in (
            "appearance.json",
            "instructions.json",
            "committees.json",
            "updates.json",
            "cloud-keys.json",
            "menu.json",
            ".appearance-" + "0" * 24 + ".tmp",
            "paper-journal.json",
            "reminders.json",
            "paper-journal.lock",
            "planner.sqlite3",
            "planner.sqlite3-wal",
            ".planner-abc12_xy.tmp",
            f"profiles/{UID}.aether",
            f"profiles/{UID}.lock",
            f"profiles/.{UID}-{'0' * 24}.tmp",
            f"updates/{removal.EDITION}/Aether-{removal.EDITION}-1.0.0-Windows-x64-Setup.exe",
            f"updates/{removal.EDITION}/{HASH}.part",
            f"updates/{removal.EDITION}/setup.log",
            "models/aether_paths.yaml",
            "models/chat-limits.json",
            f"models/.downloads/{HASH}.part",
            "models/.downloads/publish.lock",
            f"models/gguf/Chat-{HASH[:16]}.gguf",
            "models/.checkpoint-abc123_x/weights.part",
            "models/loras/style.safetensors",
        ):
            self.write(name)
        self.record(HASH, "owner/chat")
        for name in ("clip_vision", "controlnet"):
            (self.root / "models" / name).mkdir()

    def test_every_known_file_has_a_group_and_everything_can_go(self):
        self.fill()
        plan = removal.scan(self.root)
        self.assertEqual(plan.kept, [])
        self.assertEqual(self.group(plan, "added"), {"models/loras/style.safetensors"})
        self.assertEqual(len(self.group(plan, "profiles")), 3)
        found = [i.path for g in plan.groups for i in g.items]
        self.assertEqual(len(found), len(set(found)))
        self.assertEqual(len(found), len(self.names()))
        outcome = removal.remove(plan, {g.key for g in plan.groups})
        self.assertEqual(outcome.failed, [])
        self.assertFalse(self.root.exists())

    def test_a_new_settings_file_must_be_added_to_the_uninstaller(self):
        from aether import app  # noqa: F401  Loads every settings class.
        from aether.settings_store import PrivateSettings

        def kinds(cls):
            for kind in cls.__subclasses__():
                yield kind
                yield from kinds(kind)

        # Standard never writes these two. They exist only inside protected profiles.
        names = {k.name for k in kinds(PrivateSettings) if k.__module__.startswith("aether.")}
        for name in names - {"projects.json", "studio-presets.json"}:
            with self.subTest(name=name):
                self.assertTrue(any(known.fullmatch(name) for known in removal._ROOT.values()))

    def test_each_choice_leaves_the_others_untouched(self):
        self.fill()
        keys = [g.key for g in removal.scan(self.root).groups if g.items]
        for key in keys:
            with self.subTest(key=key):
                plan = removal.scan(self.root)
                expected = self.names() - self.group(plan, key)
                removal.remove(plan, {key})
                self.assertEqual(self.names(), expected)

    def test_scanning_and_an_empty_choice_change_nothing(self):
        self.fill()
        before = self.names()
        self.assertEqual(removal.remove(removal.scan(self.root), set()).removed, 0)
        self.assertEqual(self.names(), before)

    def test_unknown_files_survive_a_full_removal(self):
        self.fill()
        mine = {
            "notes.txt",
            "appearance.json.bak",
            "profiles/My backup.aether",
            f"profiles/{UID}/letter.txt",
            "models/readme.md",
            f"updates/{removal.OTHER}/Aether-{removal.OTHER}-1.0.0-Windows-x64-Setup.exe",
        }
        for name in mine:
            self.write(name)
        plan = removal.scan(self.root)
        removal.remove(plan, {g.key for g in plan.groups})
        self.assertEqual(self.names(), mine)

    @unittest.skipIf(os.name == "nt", "Links need a privilege on Windows")
    def test_never_follows_links(self):
        outside = self.home / "vault"
        outside.mkdir()
        (outside / "note.md").write_text("mine")
        (outside / f"{UID}.aether").write_text("mine")
        self.write("models/gguf/Chat-0123456789abcdef.gguf")
        (self.root / "profiles").symlink_to(outside)
        (self.root / "models" / "loras").symlink_to(outside)
        (self.root / "models" / "gguf" / "more").symlink_to(outside)
        (self.root / "appearance.json").symlink_to(outside / "note.md")
        plan = removal.scan(self.root)
        self.assertEqual(len(plan.kept), 4)
        removal.remove(plan, {g.key for g in plan.groups})
        self.assertEqual(len(list(outside.iterdir())), 2)
        self.assertTrue((self.root / "profiles").is_symlink())

    @unittest.skipIf(os.name == "nt", "Links need a privilege on Windows")
    def test_leaves_a_linked_data_folder_alone(self):
        real = self.home / "elsewhere"
        real.mkdir()
        (real / "appearance.json").write_text("{}")
        self.root.symlink_to(real)
        plan = removal.scan(self.root)
        self.assertTrue(plan.blocked)
        self.assertFalse(any(g.items for g in plan.groups))
        removal.remove(plan, {g.key for g in plan.groups})
        self.assertTrue((real / "appearance.json").exists())

    @unittest.skipIf(os.name == "nt", "Links need a privilege on Windows")
    def test_a_folder_swapped_for_a_link_after_review_is_kept(self):
        self.write(f"profiles/{UID}.aether")
        plan = removal.scan(self.root)
        outside = self.home / "outside"
        (self.root / "profiles").rename(outside)
        (self.root / "profiles").symlink_to(outside)
        outcome = removal.remove(plan, {"profiles"})
        self.assertEqual(len(outcome.failed), 1)
        self.assertTrue((outside / f"{UID}.aether").exists())

    def test_a_file_replaced_after_review_is_kept(self):
        path = self.write("planner.sqlite3")
        plan = removal.scan(self.root)
        # Keep the first file so its identity cannot be reused.
        path.rename(self.root / "old")
        path.write_text("newer")
        outcome = removal.remove(plan, {"records"})
        self.assertEqual([name for name, _ in outcome.failed], [str(path)])
        self.assertEqual(path.read_text(), "newer")

    def test_work_saved_in_place_after_the_review_is_kept(self):
        path = self.write("planner.sqlite3")
        plan = removal.scan(self.root)
        with path.open("ab") as stream:
            stream.write(b"a new entry")
        self.assertEqual(len(removal.remove(plan, {"records"}).failed), 1)
        self.assertTrue(path.exists())
        # The same size counts too. A new file can also reuse the old inode number.
        plan = removal.scan(self.root)
        info = path.stat()
        path.write_bytes(b"y" * info.st_size)
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns + 1_000_000_000))
        self.assertEqual(len(removal.remove(plan, {"records"}).failed), 1)
        self.assertTrue(path.exists())

    def test_imported_checkpoints_count_as_added(self):
        imported = "c" * 64
        self.record(HASH, "owner/model")
        self.record(imported, "local")
        self.write(f"models/checkpoints/hub-{HASH[:16]}.safetensors")
        self.write(f"models/checkpoints/mine-{imported[:16]}.safetensors")
        self.write("models/checkpoints/lost-0123456789abcdef.safetensors")
        plan = removal.scan(self.root)
        self.assertEqual(
            self.group(plan, "added"),
            {
                f"models/.index/{imported}.json",
                f"models/checkpoints/mine-{imported[:16]}.safetensors",
                "models/checkpoints/lost-0123456789abcdef.safetensors",
            },
        )
        removal.remove(plan, {"models"})
        self.assertEqual(self.names(), self.group(plan, "added"))

    def test_a_folder_named_like_staging_is_kept(self):
        mine = {
            "models/.checkpoint-backup/family.jpg",
            "models/.checkpoint-mybackup/family.jpg",
            "models/loras/.aether-import-pictures/family.jpg",
        }
        for name in mine:
            self.write(name)
        plan = removal.scan(self.root)
        self.assertEqual(self.group(plan, "models"), set())
        removal.remove(plan, {"models"})
        self.assertEqual(self.names(), mine)

    def test_another_attempt_covers_only_what_failed(self):
        store = Store({("default", "openai"), (UID, "gemini")})
        self.write(f"profiles/{UID}.aether")
        plan = removal.scan(self.root, store)
        with patch.object(store, "perform", side_effect=RuntimeError("locked")):
            outcome = removal.remove(plan, {"keys", "profiles"}, store)
        self.assertEqual(len(outcome.failed), 2)
        plan.groups = outcome.remaining
        store.keys.add(("default", "anthropic"))  # Saved after the review.
        outcome = removal.remove(plan, {"keys", "profiles"}, store)
        self.assertEqual(outcome.failed, [])
        self.assertEqual(store.keys, {("default", "anthropic")})

    def test_only_a_folder_with_nothing_else_in_it_moves_to_the_trash(self):
        folder = self.home / "Aether-Full-1.0.0-Linux-x86_64"
        for name in ("Aether", "docs", "notices"):
            (folder / name).mkdir(parents=True)
        (folder / "Aether-Isolated").touch()
        self.assertTrue(removal.only_package(folder))
        with patch.object(Path, "home", return_value=folder):
            self.assertFalse(removal.only_package(folder))
        (folder / "thesis.docx").touch()
        self.assertFalse(removal.only_package(folder))

    def test_a_failure_is_reported_and_the_rest_continues(self):
        busy = self.write("appearance.json")
        self.write("instructions.json")
        plan = removal.scan(self.root)
        unlink = Path.unlink

        def refuse(path, *args, **kwargs):
            if path == busy:
                raise PermissionError(13, "denied")
            return unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", refuse):
            outcome = removal.remove(plan, {"settings"})
        self.assertEqual(outcome.removed, 1)
        self.assertEqual(outcome.failed[0][0], str(busy))
        self.assertEqual(self.names(), {"appearance.json"})

    def test_keys_follow_only_their_own_choice(self):
        store = Store({("default", "openai"), (UID, "gemini")})
        self.write(f"profiles/{UID}.aether")
        plan = removal.scan(self.root, store)
        self.assertEqual(store.asked, ["default", UID])
        removal.remove(plan, {"profiles"}, store)
        self.assertEqual(len(store.keys), 2)
        removal.remove(plan, {"keys"}, store)
        self.assertEqual(store.keys, set())

    def test_the_keep_keys_choice_stays_as_long_as_a_key_does(self):
        def names(group):
            return {item.path.name for item in group.items}

        self.write("appearance.json")
        choice = self.write("cloud-keys.json")
        store = Store({("default", "openai")})
        plan = removal.scan(self.root, store)
        self.assertEqual(names(plan.group("settings")), {"appearance.json"})
        self.assertEqual(names(plan.group("keys")), {"cloud-keys.json"})
        removal.remove(plan, {"settings"}, store)
        self.assertEqual(self.names(), {"cloud-keys.json"})

        # A key that could not be deleted keeps its choice, and a retry covers both.
        with patch.object(store, "perform", side_effect=RuntimeError("locked")):
            outcome = removal.remove(plan, {"keys"}, store)
        self.assertEqual(self.names(), {"cloud-keys.json"})
        self.assertEqual(names(outcome.remaining[0]), {"cloud-keys.json"})
        plan.groups = outcome.remaining
        self.assertEqual(removal.remove(plan, {"keys"}, store).failed, [])
        self.assertEqual((self.names(), store.keys), (set(), set()))

        # With no saved key it is an ordinary setting. Unlisted keys may still exist.
        self.write("cloud-keys.json")
        self.assertEqual(names(removal.scan(self.root, store).group("settings")), {choice.name})
        with patch.object(store, "saved", side_effect=RuntimeError("locked")):
            plan = removal.scan(self.root, store)
        self.assertEqual(plan.kept, [choice])
        self.assertFalse(plan.group("settings").found or plan.group("keys").found)

    def test_keys_are_found_without_a_data_folder(self):
        plan = removal.scan(self.root, Store({("default", "openai")}))
        self.assertTrue(plan.group("keys").found)

    def test_a_locked_key_store_does_not_stop_the_scan(self):
        self.write("appearance.json")
        store = Store()
        with patch.object(store, "saved", side_effect=RuntimeError("locked")):
            plan = removal.scan(self.root, store)
        self.assertEqual(plan.unread, "locked")
        self.assertTrue(plan.group("settings").found)

    def test_only_saved_work_needs_a_second_confirmation_to_be_skipped(self):
        plan = removal.scan(self.root)
        self.assertEqual([g.key for g in plan.groups if not g.saved], ["updates"])

    def test_uninstalling_is_a_separate_mode(self):
        self.assertFalse(parse_args([]).uninstall)
        self.assertTrue(parse_args(["--uninstall"]).uninstall)


class SavedKeyTests(unittest.TestCase):
    def store(self, call):
        store = credential_store.CredentialStore()
        store.name, store._call = "Test", call
        return store

    def test_windows_lists_only_well_formed_aether_names(self):
        prefix = "Aether/cloud/v1/"
        names = [prefix + "default/openai", prefix + UID + "/gemini", prefix + "x/openai", prefix]
        names.append(prefix + "default/unknown")
        store = self.store(lambda action, account, secret: names)
        with patch.object(sys, "platform", "win32"):
            self.assertEqual(store.saved([]), [(UID, "gemini"), ("default", "openai")])

    def test_other_systems_probe_known_profiles_without_loading(self):
        calls = []

        def call(action, account, secret):
            calls.append(action)
            if account != f"Aether/cloud/v1/{UID}/openai":
                raise credential_store.KeyNotSaved()

        with patch.object(sys, "platform", "linux"):
            self.assertEqual(self.store(call).saved(["default", UID]), [(UID, "openai")])
        self.assertEqual(set(calls), {"exists"})

    def test_a_native_failure_is_not_mistaken_for_no_keys(self):
        def call(*_):
            raise OSError("private detail")

        for system in ("win32", "linux"):
            with (
                self.subTest(system=system),
                patch.object(sys, "platform", system),
                self.assertRaisesRegex(RuntimeError, "did not complete"),
            ):
                self.store(call).saved(["default"])


if __name__ == "__main__":
    unittest.main()

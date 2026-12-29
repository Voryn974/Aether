"""Exercise the Vault against disposable, synthetic Markdown folders only."""

import os
import stat
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aether import vault
from aether.vault import Vault, write_note


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.sandbox = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.sandbox / "Notes"
        self.root.mkdir()
        self.library = Vault()
        self.addCleanup(self.library.close)

    def add(self, name, body="Example text"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body if isinstance(body, bytes) else body.encode("utf-8"))
        return path

    def index(self):
        return self.library.connect(self.root)

    def pair_ids(self):
        first, second = self.index()["notes"]
        return first["id"], second["id"]

    def backups(self):
        return list(self.root.rglob(".aether-*.bak"))

    def test_detached_index_and_opaque_ids(self):
        path = self.add("Topics/Note.MD", "\ufeffText #Topic\n")
        index = self.index()
        self.assertTrue(index["connected"])
        self.assertEqual(index["name"], self.root.name)
        self.assertEqual(index["warnings"], [])
        (row,) = index["notes"]
        self.assertNotIn("text", row)
        self.assertNotIn(str(self.sandbox), str(index))
        self.assertRegex(row["id"], r"^[a-f0-9]{32}$")
        self.assertEqual((row["title"], row["folder"]), ("Note", "Topics"))
        self.assertEqual(row["size"], path.stat().st_size)
        self.assertAlmostEqual(row["modified"], path.stat().st_mtime, places=4)
        self.assertEqual(
            self.library.read(row["id"]),
            {
                "id": row["id"],
                "title": "Note",
                "text": "Text #Topic\n",
                "modified": row["modified"],
            },
        )
        row["tags"].append("changed")
        self.assertEqual(self.library.sync()["notes"][0]["tags"], ["topic"])
        for key in ("Note", str(path), "Topics/Note.MD", None, {}):
            with self.assertRaises(ValueError):
                self.library.read(key)

    def test_wiki_alias_markdown_backlinks_and_tags(self):
        self.add(
            "Start.md",
            "[[Reports/Next Item#Summary|Read]] and [[The plan]] plus [Next](Reports/Next%20Item.md).\n[[Start]]",
        )
        self.add(
            "Reports/Next Item.md",
            "---\nalias: The plan\ntags: [Food, 'RECIPES']\n---\n"
            "# Heading\n[back](../Start.md#x) #food #Kitchen/Prep #été #123\n"
            "[[Weekly|status]]",
        )
        self.add(
            "Reports/Log.md",
            "---\naliases:\n  - Weekly\ntags:\n  - test\n---\n[plan](<Next Item.md>)",
        )
        docs = {n["title"]: n for n in self.index()["notes"]}
        start, nxt, log = [docs[name] for name in ("Start", "Next Item", "Log")]
        self.assertEqual(start["links"], [nxt["id"]])
        self.assertCountEqual(nxt["links"], [start["id"], log["id"]])
        self.assertCountEqual(nxt["backlinks"], [start["id"], log["id"]])
        self.assertEqual(nxt["tags"], ["food", "recipes", "kitchen/prep", "été"])
        self.assertEqual(log["tags"], ["test"])
        self.assertEqual(self.library.search("#ÉTÉ")["ids"], [nxt["id"]])
        self.assertEqual(self.library.search("reports/log")["ids"], [log["id"]])
        self.assertEqual(self.library.search("weekly|STATUS")["ids"], [nxt["id"]])
        self.assertEqual(len(self.library.search("")["ids"]), 3)
        with self.assertRaises(ValueError):
            self.library.search("s" * 257)

    def test_references_resolve_only_to_indexed_notes(self):
        self.add("Report.md", "[[Inbox]]")
        self.add("One/Inbox.md", "[[Report.md]]")
        self.add("Two/Inbox.md", "[[Inbox]]")
        self.add("Two/Task.md", "[[Inbox|this folder]]")
        self.add(
            "Outside.md",
            "[out](../../Report.md) [[/Report]] [web](https://example.invalid/#tag)\n"
            "[[file:///Report]] ![image](Report.md) https://example.invalid/path#private\n"
            "\x60[[Report]] #inline\x60\n\x60\x60\x60text\n[[Report]] #ignore\n\x60\x60\x60\n"
            "~~~\n#code\n~~~",
        )
        docs = self.index()["notes"]

        def get(name, folder=""):
            return next(d for d in docs if d["title"] == name and d["folder"] == folder)

        self.assertEqual(get("Report")["links"], [])  # two ambiguous names
        self.assertEqual(get("Inbox", "One")["links"], [get("Report")["id"]])
        self.assertEqual(get("Task", "Two")["links"], [get("Inbox", "Two")["id"]])
        self.assertEqual(get("Outside")["links"], [])
        self.assertEqual(get("Outside")["tags"], [])

    def test_inline_reference_ranges_match_graph_and_utf16_reader(self):
        text = (
            "---\r\ntags: [example]\r\n---\r\n"
            "A \U0001f30c [[Alias#h|Route]] and [Map](Next.md).\r\n"
            "[[Missing]] and [Outside](https://example.invalid)\r\n"
            "\x60[[Next]]\x60\r\n~~~\r\n[[Next]]\r\n~~~\r\n"
            "![[Next]]"
        )
        self.add("Here.md", text)
        next_path = self.add("Next.md", "---\nalias: Alias\n---\n")
        first, second = self.index()["notes"]
        self.assertEqual(first["links"], [second["id"]])
        read = self.library.read(first["id"], inline=True)
        encoded = text.encode("utf-16-le")
        spans = read["spans"]
        self.assertEqual(
            [encoded[2 * s["start"] : 2 * s["end"]].decode("utf-16-le") for s in spans],
            ["[[Alias#h|Route]]", "[Map](Next.md)", "![[Next]]"],
        )
        self.assertTrue(all(s["id"] == second["id"] for s in spans))
        next_path.unlink()
        self.library.sync()
        self.assertEqual(self.library.read(first["id"], inline=True)["spans"], [])

    def test_hidden_links_are_not_clickable_or_mistaken_for_visible_links(self):
        self.add(
            "Alpha.md",
            (
                "\U0001f30c %% [[Hidden]] #private %% [[Actual]]\r\n"
                "Some \x60\x60 [[Hidden]] \x60 example \x60\x60 and #seen\r\n"
                "<!-- [[Hidden]] #private\r\n~~~\r\n--> [[Actual|Visible]]\r\n"
                "$$ [[Hidden]] $$\r\n%%\r\n[[Hidden]]\r\n%%"
            ),
        )
        self.add("Hidden.md")
        self.add("Actual.md")
        actual, alpha, hidden = self.index()["notes"]
        self.assertEqual(alpha["links"], [actual["id"]])
        self.assertEqual(alpha["tags"], ["seen"])
        note = self.library.read(alpha["id"], inline=True)
        data = note["text"].encode("utf-16-le")
        self.assertEqual(
            [data[2 * s["start"] : 2 * s["end"]].decode("utf-16-le") for s in note["spans"]],
            ["[[Actual]]", "[[Actual|Visible]]"],
        )
        preview = self.library.link_preview(alpha["id"], hidden["id"])
        self.assertFalse(preview["alreadyLinked"])
        self.library.add_link(alpha["id"], hidden["id"], preview["version"])
        self.assertTrue(self.library.link_preview(alpha["id"], hidden["id"])["alreadyLinked"])

    def test_inline_repeated_links_are_bounded(self):
        self.add("First.md", "[[Next]] " * 2000)
        self.add("Next.md")
        first, second = self.index()["notes"]
        spans = self.library.read(first["id"], inline=True)["spans"]
        self.assertEqual(len(spans), 256)
        self.assertEqual(first["links"], [second["id"]])

    def test_refresh_reads_changed_files_only_and_rebuilds_links(self):
        old = self.add("Old.md", "[[New]]")
        item = self.add("Edited.md", "Before")
        first = {r["title"]: r for r in self.index()["notes"]}
        with patch.object(vault, "_read_text", wraps=vault._read_text) as read:
            self.library.sync()
            read.assert_not_called()
            item.write_bytes(b"After editing")
            self.add("New.md", "[[Edited]]")
            now = {r["title"]: r for r in self.library.sync()["notes"]}
            self.assertCountEqual(
                [call.args[1] for call in read.call_args_list], ["Edited.md", "New.md"]
            )
            self.assertEqual(now["Old"]["links"], [now["New"]["id"]])
            self.assertEqual(now["Edited"]["id"], first["Edited"]["id"])
            self.assertEqual(self.library.read(now["Edited"]["id"])["text"], "After editing")
            old.unlink()
            refreshed = self.library.sync()
            self.assertEqual(read.call_count, 2)
            self.assertFalse(any(r["title"] == "Old" for r in refreshed["notes"]))
            with self.assertRaises(ValueError):
                self.library.read(first["Old"]["id"])

    def test_disconnect_reconnect_and_replaced_root(self):
        self.add("First.md")
        self.assertFalse(self.library.sync()["connected"])
        old = self.index()["notes"][0]
        self.assertFalse(self.library.close()["connected"])
        self.assertFalse(self.library.sync()["notes"])
        with self.assertRaises(ValueError):
            self.library.search("First")
        new = self.index()["notes"][0]
        self.assertNotEqual(new["id"], old["id"])
        with self.assertRaises(ValueError):
            self.library.read(old["id"])
        self.root.rename(self.sandbox / "Old folder")
        self.add("Replacement.md")
        result = self.library.sync()
        self.assertFalse(result["connected"])
        self.assertTrue(result["warnings"])
        with self.assertRaises(ValueError):
            self.library.read(new["id"])

    def test_invalid_paths_never_reach_enumeration(self):
        home = self.sandbox / "Fake home"
        with (
            patch.object(Path, "home", return_value=home),
            patch.object(vault.os, "scandir") as scan,
        ):
            for root in [
                self.root.anchor,
                Path(self.root.anchor),
                home,
                self.sandbox,
                Path("relative"),
                Path("//host/share"),
                Path(r"\\host\share"),
                self.root / "..",
                self.root / ".hidden",
            ]:
                with self.subTest(path=root), self.assertRaises(ValueError):
                    self.library.connect(root)
            scan.assert_not_called()

    def test_ignore_non_notes_metadata_and_unreadable_data(self):
        self.add("Shown.md")
        for name in (
            ".obsidian/options.md",
            ".trash/Deleted.md",
            ".private.md",
            "Ignored.txt",
            "image.png",
        ):
            self.add(name)
        self.add("Bad encoding.md", b"\xff\xfe")
        self.add("Binary.md", b"abcd\x00")
        self.add("Enormous.md", b"n" * (vault._MAX_FILE + 1))
        result = self.index()
        self.assertEqual([d["title"] for d in result["notes"]], ["Shown"])
        self.assertTrue(result["warnings"])
        self.assertNotIn("Enormous", str(result["warnings"]))

    def test_hard_links_and_special_files_are_ignored(self):
        path = self.add("Original.md")
        os.link(path, self.root / "Another.md")
        if hasattr(os, "mkfifo"):
            os.mkfifo(self.root / "Pipe.md")
        self.assertEqual(self.index()["notes"], [])

    @unittest.skipUnless(
        os.name == "posix", "Symlink creation may require administrator rights on Windows."
    )
    def test_no_link_traversal_or_writes_through_linked_folders(self):
        outside = self.sandbox / "Adjacent"
        outside.mkdir()
        source = outside / "Original.md"
        source.write_bytes(b"Original")
        link = self.root / "Linked"
        link.symlink_to(outside, target_is_directory=True)
        nested = self.root / "Nested.md"
        nested.symlink_to(source)
        self.assertEqual(self.index()["notes"], [])
        with self.assertRaises(ValueError):
            self.library.connect(link)
        for name in [link / "New.md", nested]:
            with self.assertRaises(ValueError):
                write_note(name, "Text")
        self.assertEqual(list(outside.iterdir()), [source])
        self.assertEqual(source.read_bytes(), b"Original")

    def test_reparse_points_and_cloud_placeholders_are_skipped(self):
        for flag in (
            stat.FILE_ATTRIBUTE_REPARSE_POINT,
            stat.FILE_ATTRIBUTE_OFFLINE,
            stat.FILE_ATTRIBUTE_HIDDEN,
        ):
            info = SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=flag)
            self.assertTrue(vault._blocked(info))

    def test_limits_apply_to_fresh_and_cached_files(self):
        self.add("One.md", "A" * 8)
        self.add("Two.md", "B" * 8)
        self.add("Tree/Sub/Third.md", "C" * 8)
        for setting, value, maximum in [
            ("_MAX_NOTES", 1, 1),
            ("_MAX_BYTES", 15, 1),
            ("_MAX_DEPTH", 0, 2),
            ("_MAX_ENTRIES", 1, 1),
        ]:
            with self.subTest(limit=setting), patch.object(vault, setting, value):
                for index in (self.index(), self.library.sync()):
                    self.assertLessEqual(len(index["notes"]), maximum)
                    self.assertTrue(index["warnings"])

    def test_reference_limits_are_stable_on_refresh(self):
        self.add("Example.md", "#a #b #c")
        with patch.object(vault, "_MAX_TAGS", 2):
            index = self.index()
            self.assertEqual(index["notes"][0]["tags"], ["a", "b"])
            self.assertTrue(index["warnings"])
            self.assertEqual(index, self.library.sync())

    def test_reject_unusable_names_and_oversized_output(self):
        for name in (
            "file.txt",
            "A.md.",
            "A.md ",
            "A.md:note.md",
            "A?.md",
            "NUL.md",
            "cOn.md",
            "PRN.zip.md",
            "AUX.md",
            "COM1.md",
            "COM².md",
            "Lpt9.md",
            ".private.md",
            "Folder/../File.md",
            "a\\b.md",
            "bad\nname.md",
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                write_note(self.root / name, "Contents")
        for content in ("", None, "  ", "note\x00", "é" * (vault._MAX_FILE // 2 + 1), "\ud800"):
            with self.assertRaises(ValueError):
                write_note(self.root / "Note.md", content)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_create_new_markdown_file_only_once(self):
        target = self.root / "New note.md"

        def save(n):
            try:
                write_note(target, "Draft " + str(n))
            except ValueError:
                return None
            return n

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(save, range(16)))
        (winner,) = [n for n in results if n is not None]
        self.assertEqual(target.read_text("utf-8"), "Draft " + str(winner))
        with self.assertRaises(ValueError):
            write_note(target, "Replacement")
        self.assertEqual(target.read_text("utf-8"), "Draft " + str(winner))
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
        self.assertEqual(list(self.root.iterdir()), [target])

    def test_link_preview_append_and_backup_preserve_exact_source(self):
        original = b"\xef\xbb\xbf---\r\ntags: [map]\r\n---\r\nBefore  \r\n"
        source = self.add("Drafts/Alpha.md", original)
        target = self.add("Road map/Bêta.MD", "Target text")
        if os.name == "posix":
            source.chmod(0o640)
        before = source.stat()
        ids = self.pair_ids()
        preview = self.library.link_preview(*ids)
        self.assertFalse(preview["alreadyLinked"])
        self.assertEqual((preview["source"], preview["target"]), ids)
        self.assertEqual((preview["sourceTitle"], preview["targetTitle"]), ("Alpha", "Bêta"))
        self.assertEqual(preview["markup"], "[[Road map/Bêta]]")
        self.assertNotIn(str(self.sandbox), str(preview))
        self.assertRegex(preview["backup"], r"^\.aether-[0-9a-f]+\.bak$")
        backup = source.parent / preview["backup"]
        self.assertFalse(backup.exists())
        self.assertEqual(source.read_bytes(), original)
        self.library.sync()  # A background refresh alone must not expire a preview.
        preview["markup"] = "[[A different destination]]"
        preview["backup"] = "Other.md"
        result = self.library.add_link(*ids, preview["version"])
        expected = original + "\r\n[[Road map/Bêta]]\r\n".encode()
        self.assertEqual(source.read_bytes(), expected)
        self.assertEqual(target.read_bytes(), b"Target text")
        self.assertEqual(source.stat().st_ino, before.st_ino)
        self.assertEqual(source.stat().st_mode, before.st_mode)
        self.assertEqual(self.backups(), [backup])
        self.assertEqual(backup.read_bytes(), original)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
        self.assertEqual(result["warnings"], [])
        first, second = result["notes"]
        self.assertEqual(first["links"], [ids[1]])
        self.assertEqual(second["backlinks"], [ids[0]])
        self.assertEqual(self.library.read(ids[0])["text"], expected.decode("utf-8-sig"))
        self.assertEqual(result, self.library.sync())
        with self.assertRaises(ValueError):
            self.library.add_link(*ids, preview["version"])
        self.assertTrue(self.library.link_preview(*ids)["alreadyLinked"])
        self.assertEqual(source.read_bytes(), expected)

    def test_append_handles_lf_empty_and_missing_final_line_break(self):
        self.add("Beta.md")
        for original, gap in [(b"", b""), (b"Hi", b"\n\n"), (b"Hi\n", b"\n"), (b"Hi\n\n", b"")]:
            with self.subTest(text=original):
                source = self.add("Alpha.md", original)
                ids = self.pair_ids()
                preview = self.library.link_preview(*ids)
                self.library.add_link(*ids, preview["version"])
                self.assertEqual(source.read_bytes(), original + gap + b"[[Beta]]\n")
                self.assertEqual((self.root / preview["backup"]).read_bytes(), original)
        self.assertEqual(len(self.backups()), 4)

    def test_existing_relative_link_or_alias_never_appends(self):
        self.add("Beta.md", "---\nalias: Nearby\n---\n")
        for text in ("[jump](../Beta.md#x)", "[[Nearby]]", "[[Beta#Heading|label]]"):
            source = self.add("Folder/Alpha.md", text)
            ids = self.pair_ids()
            preview = self.library.link_preview(*ids)
            self.assertTrue(preview["alreadyLinked"])
            self.assertEqual(preview["backup"], "")
            with self.assertRaises(ValueError):
                self.library.add_link(*ids, preview["version"])
            self.assertEqual(source.read_bytes(), text.encode())
        self.assertEqual(self.backups(), [])

    def test_only_latest_preview_and_matching_pair_are_accepted(self):
        source = self.add("Alpha.md", "Original")
        self.add("Beta.md")
        first, second = self.pair_ids()
        for bad in [first, "Beta.md", None, {}, str(source)]:
            with self.assertRaises(ValueError):
                self.library.link_preview(first, bad)
        for a, b, token in [
            (second, first, None),
            (first, str(source), None),
            (first, second, "forged"),
            (first, second, "[[Other]]"),
        ]:
            preview = self.library.link_preview(first, second)
            with self.assertRaises(ValueError):
                self.library.add_link(a, b, token or preview["version"])
        expired = self.library.link_preview(first, second)
        self.library.link_preview(first, second)
        with self.assertRaises(ValueError):
            self.library.add_link(first, second, expired["version"])
        preview = self.library.link_preview(first, second)
        self.library.close()
        self.index()
        with self.assertRaises(ValueError):
            self.library.add_link(first, second, preview["version"])
        self.assertEqual(source.read_bytes(), b"Original")
        self.assertEqual(self.backups(), [])

    def test_saved_edits_to_either_note_require_a_new_preview(self):
        source = self.add("Alpha.md")
        target = self.add("Beta.md")
        for edited in (source, target):
            ids = self.pair_ids()
            preview = self.library.link_preview(*ids)
            edited.write_bytes(b"A new edit")
            before = source.read_bytes()
            if edited == source:
                self.library.sync()
            with self.assertRaisesRegex(ValueError, "preview"):
                self.library.add_link(*ids, preview["version"])
            self.assertEqual(source.read_bytes(), before)
            self.assertEqual(edited.read_bytes(), b"A new edit")
        self.assertEqual(self.backups(), [])

    def test_same_size_edit_on_a_filesystem_with_coarse_timestamps(self):
        source = self.add("Alpha.md", "Before")
        self.add("Beta.md")
        ids = self.pair_ids()
        preview = self.library.link_preview(*ids)
        real_stamp = vault._stamp
        old = real_stamp(source.stat())
        source.write_bytes(b"Edited")

        def coarse_stamp(info):
            return old if vault._identity(info) == old.identity else real_stamp(info)

        with (
            patch.object(vault, "_stamp", side_effect=coarse_stamp),
            self.assertRaisesRegex(ValueError, "preview"),
        ):
            self.library.add_link(*ids, preview["version"])
        self.assertEqual(source.read_bytes(), b"Edited")
        self.assertEqual(self.backups(), [])

    def test_ambiguous_target_and_unsafe_wiki_names(self):
        self.add("Alpha.md")
        for name in ("Beta#Section", "Beta]]", "Beta%2F", "Beta^block", "Beta.md", "Beta "):
            with self.subTest(target=name):
                target = self.add(name + ".md")
                with self.assertRaises(ValueError):
                    self.library.link_preview(*self.pair_ids())
                target.unlink()
        self.add("Beta.md")
        ids = self.pair_ids()
        preview = self.library.link_preview(*ids)
        self.add("Another/Beta.md")
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.library.add_link(*ids, preview["version"])
        self.assertEqual(self.backups(), [])

    def test_uncertain_markdown_line_endings_and_size_limits(self):
        self.add("Beta.md")
        for text in (
            "~~~\nopen fence",
            "---\nalias: open",
            "<!-- unfinished",
            "%% unfinished",
            "A\r\nB\n",
            "A\rB",
            "x" * vault._MAX_FILE,
            "\n".join(f"[[{i}]]" for i in range(vault._MAX_LINKS)),
        ):
            with self.subTest(prefix=text[:12]):
                self.add("Alpha.md", text)
                with self.assertRaises(ValueError):
                    self.library.link_preview(*self.pair_ids())
        self.assertEqual(self.backups(), [])

    def test_read_only_source_and_total_vault_limit(self):
        source = self.add("Alpha.md", "A")
        self.add("Beta.md", "B")
        ids = self.pair_ids()
        with patch.object(vault, "_MAX_BYTES", 2), self.assertRaisesRegex(ValueError, "size"):
            self.library.link_preview(*ids)
        try:
            source.chmod(0o444)
            with self.assertRaisesRegex(ValueError, "writable"):
                self.library.link_preview(*self.pair_ids())
        finally:
            source.chmod(0o600)
        self.assertEqual(self.backups(), [])

    def test_collision_or_failed_backup_leaves_source_untouched(self):
        source = self.add("Alpha.md", "Original")
        self.add("Beta.md")
        ids = self.pair_ids()
        preview = self.library.link_preview(*ids)
        previous = self.add(preview["backup"], "Existing backup")
        with self.assertRaisesRegex(ValueError, "backup"):
            self.library.add_link(*ids, preview["version"])
        self.assertEqual(previous.read_bytes(), b"Existing backup")
        self.assertEqual(source.read_bytes(), b"Original")
        preview = self.library.link_preview(*ids)
        with (
            patch.object(vault.os, "fsync", side_effect=OSError),
            self.assertRaisesRegex(ValueError, "backup"),
        ):
            self.library.add_link(*ids, preview["version"])
        self.assertEqual(source.read_bytes(), b"Original")

    def test_error_flushing_append_flags_uncertainty_without_a_blind_retry(self):
        source = self.add("Alpha.md", "Original")
        self.add("Beta.md")
        ids = self.pair_ids()
        preview = self.library.link_preview(*ids)
        inode = source.stat().st_ino
        sync = os.fsync

        def fail_source_flush(fd):
            if os.fstat(fd).st_ino == inode:
                raise OSError
            sync(fd)

        with (
            patch.object(vault.os, "fsync", side_effect=fail_source_flush),
            self.assertRaisesRegex(ValueError, "verify the link"),
        ):
            self.library.add_link(*ids, preview["version"])
        with self.assertRaises(ValueError):
            self.library.add_link(*ids, preview["version"])
        self.assertEqual(source.read_bytes(), b"Original\n\n[[Beta]]\n")
        self.assertEqual((self.root / preview["backup"]).read_bytes(), b"Original")
        self.library.sync()
        self.assertTrue(self.library.link_preview(*ids)["alreadyLinked"])

    def test_hardlinked_note_after_preview_is_refused(self):
        source = self.add("Alpha.md", "Original")
        target = self.add("Beta.md")
        for path in (source, target):
            ids = self.pair_ids()
            preview = self.library.link_preview(*ids)
            alias = self.sandbox / "Hardlinked.md"
            os.link(path, alias)
            with self.assertRaises(ValueError):
                self.library.add_link(*ids, preview["version"])
            alias.unlink()
        self.assertEqual(source.read_bytes(), b"Original")
        self.assertEqual(self.backups(), [])

    @unittest.skipUnless(os.name == "posix", "Requires POSIX symbolic links")
    def test_replaced_source_directory_is_refused(self):
        self.add("Folder/Alpha.md", "Original")
        self.add("Beta.md")
        ids = self.pair_ids()
        preview = self.library.link_preview(*ids)
        folder = self.root / "Folder"
        moved = self.sandbox / "Moved"
        folder.rename(moved)
        folder.symlink_to(moved, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.library.add_link(*ids, preview["version"])
        self.assertEqual((moved / "Alpha.md").read_bytes(), b"Original")
        self.assertFalse((moved / preview["backup"]).exists())

    @unittest.skipUnless(os.name == "posix", "Moving a directory with open files requires POSIX")
    def test_directory_moved_mid_backup_is_not_edited(self):
        self.add("Folder/Alpha.md", "Original")
        self.add("Beta.md")
        ids = self.pair_ids()
        preview = self.library.link_preview(*ids)
        backup = vault._backup
        moved = self.sandbox / "Moved"

        def move_during_backup(*args):
            backup(*args)
            (self.root / "Folder").rename(moved)
            self.add("Folder/Alpha.md", "Replacement")

        with (
            patch.object(vault, "_backup", side_effect=move_during_backup),
            self.assertRaises(ValueError),
        ):
            self.library.add_link(*ids, preview["version"])
        self.assertEqual((moved / "Alpha.md").read_bytes(), b"Original")
        self.assertEqual((self.root / "Folder/Alpha.md").read_bytes(), b"Replacement")

    @unittest.skipUnless(os.name == "posix", "Requires POSIX advisory locks")
    def test_held_locks_and_changes_during_backup(self):
        import fcntl

        source = self.add("Alpha.md", "Original")
        target = self.add("Beta.md")
        ids = self.pair_ids()
        for held in (source, target):
            preview = self.library.link_preview(*ids)
            with held.open("rb") as editor:
                fcntl.flock(editor.fileno(), fcntl.LOCK_EX)
                with self.assertRaisesRegex(ValueError, "lock"):
                    self.library.add_link(*ids, preview["version"])
        self.assertEqual(self.backups(), [])
        backup = vault._backup

        def editor_during_backup(*args):
            backup(*args)
            source.write_bytes(b"A new version")

        preview = self.library.link_preview(*ids)
        with (
            patch.object(vault, "_backup", side_effect=editor_during_backup),
            self.assertRaises(ValueError),
        ):
            self.library.add_link(*ids, preview["version"])
        self.assertEqual(source.read_bytes(), b"A new version")
        self.assertEqual((self.root / preview["backup"]).read_bytes(), b"Original")

    def test_concurrent_sync_search_and_read(self):
        self.add("Morning.md", "Breakfast")
        uid = self.index()["notes"][0]["id"]

        def check(_):
            self.assertEqual(self.library.sync()["notes"][0]["id"], uid)
            self.assertEqual(self.library.search("BREAKFAST")["ids"], [uid])
            self.assertEqual(self.library.read(uid)["text"], "Breakfast")

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(check, range(12)))


if __name__ == "__main__":
    unittest.main()

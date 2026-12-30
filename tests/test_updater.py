"""Update checks with a fixture release server and a throwaway key. No network."""

import contextlib
import errno
import hashlib
import io
import json
import os
import sys
import tarfile
import threading
import time
import unittest
from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from nacl.signing import SigningKey

from aether import __main__, update_keys, updater
from aether.app import Workspace
from aether.model_download import OperationCancelled
from aether.update_manifest import (
    PACKAGES,
    UpdateError,
    manifest_name,
    open_manifest,
    package_names,
    parse_version,
    seal,
)
from aether.updater import EDITION, Target, Updater

KEY = SigningKey(bytes(range(32)))
# Incompressible, so the archive has a realistic minimum size.
PROGRAM = os.urandom(4096)
PUBLIC = KEY.verify_key.encode().hex()
OTHER = "Base" if EDITION == "Full" else "Full"


class Reply(io.BytesIO):
    def __init__(self, data, status=200, headers=(), drop=None):
        super().__init__(data if drop is None else data[:drop])
        self.status = status
        self.headers = Message()
        for name, value in headers:
            self.headers[name] = value


class Server:
    """Answers the exact addresses a shipped build uses."""

    def __init__(self, label="1.0.1", *, key=KEY, content=b"package" * 5000):
        self.content = content
        self.requests = []
        self.drop = None
        self.ignore_range = False
        self.files = {}
        self.releases = []
        self.add(label, key=key)

    def add(self, label, *, key=KEY, manifest_label=None, only=("Base", "Full")):
        names = [n for e in only for kind in PACKAGES for n in package_names(e, label, kind)[:1]]
        digest = hashlib.sha256(self.content).hexdigest()
        manifest = {
            "format": 1,
            "version": manifest_label or label,
            "files": [{"name": n, "size": len(self.content), "sha256": digest} for n in names],
            "notes": {EDITION: [{"label": "Added", "items": ["A fixture."]}]},
            "future": {"ignored": True},
        }
        assets = [{"name": n} for n in names]
        if key:
            name = manifest_name(label)
            assets.append({"name": name})
            self.files[name] = seal(
                json.dumps(manifest).encode(), lambda data: key.sign(data).signature
            )
        for name in names:
            self.files[name] = self.content
        self.releases.append(
            {
                "tag_name": "v" + label,
                "draft": False,
                "prerelease": "-rc." in label,
                "assets": assets,
            }
        )

    def __call__(self, url, offset=0, cancelled=None):
        self.requests.append((url, offset))
        if url == f"https://api.github.com/repos/{update_keys.REPOSITORY}/releases?per_page=20":
            return Reply(json.dumps(self.releases).encode())
        base = f"https://github.com/{update_keys.REPOSITORY}/releases/download/v"
        assert url.startswith(base), url
        data = self.files[url.rpartition("/")[2]]
        if offset and not self.ignore_range:
            span = f"bytes {offset}-{len(data) - 1}/{len(data)}"
            return Reply(data[offset:], 206, [("Content-Range", span)], self.drop)
        return Reply(data, drop=self.drop)


class UpdaterCase(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.root.chmod(0o700)
        self.addCleanup(updater._approved.clear)
        self.addCleanup(updater._unpacked.clear)

    def make(self, server, kind="deb", version="1.0.0", keys=(PUBLIC,), root=None):
        return Updater(
            self.root / "data",
            keys=keys,
            opener=server,
            target=Target(kind, root or self.root),
            version=version,
        )

    def check(self, item, stopped=False):
        return item.check(lambda *a: None, lambda: stopped)

    def download(self, item, cancelled=lambda: False):
        package = item.package(item.found.label)
        return item.download(package, lambda *a: None, cancelled)

    def prepare(self, item):
        package = item.package(item.found.label)
        return item.prepare(package, lambda *a: None, lambda: False)


class DiscoveryTests(UpdaterCase):
    def test_versions_order_candidates_before_stable(self):
        labels = ["0.9.9", "1.0.0-rc.2", "1.0.0-rc.10", "1.0.0", "1.0.1-rc.1", "1.0.1", "1.10.0"]
        self.assertEqual(sorted(labels, key=parse_version), labels)
        for bad in (
            "1.0",
            "v1.0.0",
            "1.0.0-beta",
            "01.0.0",
            "1.0.0-rc.0",
            "1.0.0\n",
            None,
            "١.0.0",
        ):
            self.assertIsNone(parse_version(bad), bad)

    def test_an_older_or_equal_release_is_never_offered(self):
        for label in ("0.7.0", "1.0.0", "1.0.0-rc.9"):
            item = self.make(Server(label))
            self.assertEqual(self.check(item), {"available": False})
            self.assertIsNone(item.state()["found"])

    def test_candidates_are_offered_only_to_candidate_builds(self):
        server = Server("1.1.0-rc.1")
        self.assertFalse(self.check(self.make(server))["available"])
        item = self.make(server, version="1.0.0-rc.2")
        self.assertTrue(self.check(item)["available"])
        server.add("1.1.0")
        self.check(item)
        self.assertEqual(item.found.label, "1.1.0")

    def test_drafts_and_mislabelled_prereleases_are_skipped(self):
        server = Server("1.0.1")
        server.releases[0]["draft"] = True
        self.assertFalse(self.check(self.make(server))["available"])
        server.releases[0].update(draft=False, prerelease=True)
        self.assertFalse(self.check(self.make(server))["available"])

    def test_every_installation_sends_the_same_check(self):
        server = Server()
        self.check(self.make(server, keys=()))
        self.assertEqual(len(server.requests), 1)
        self.assertNotIn(EDITION, server.requests[0][0])
        self.assertNotIn("1.0.0", server.requests[0][0])

    def test_unreadable_answers_fail_without_an_offer(self):
        for body in (b"{}", b"<html>", b"[" * 100000):
            item = self.make(lambda *args, body=body: Reply(body))
            with self.assertRaises(UpdateError):
                self.check(item)
            self.assertIsNone(item.found)


class TrustTests(UpdaterCase):
    def test_without_a_pinned_key_nothing_can_be_downloaded(self):
        item = self.make(Server(), keys=())
        self.check(item)
        self.assertFalse(item.state()["found"]["signed"])
        with self.assertRaises(UpdateError):
            item.package("1.0.1")

    def test_an_unsigned_release_can_be_seen_but_not_downloaded(self):
        item = self.make(Server(key=None))
        self.check(item)
        self.assertFalse(item.state()["found"]["signed"])
        with self.assertRaises(UpdateError):
            item.package("1.0.1")

    def test_another_key_or_an_altered_manifest_is_rejected(self):
        item = self.make(Server(key=SigningKey.generate()))
        with self.assertRaisesRegex(UpdateError, "signature"):
            self.check(item)
        envelope = json.loads(Server().files[manifest_name("1.0.1")])
        good = json.dumps(envelope).encode()
        open_manifest(good, [PUBLIC], "1.0.1")
        payload = envelope["payload"]
        for change in (
            {"payload": payload[:40] + ("A" if payload[40] != "A" else "B") + payload[41:]},
            {"signature": ""},
            {"signature": None},
            {"extra": 1},
        ):
            with self.assertRaises(UpdateError):
                open_manifest(json.dumps({**envelope, **change}).encode(), [PUBLIC], "1.0.1")
        with self.assertRaises(UpdateError):
            open_manifest(good, [], "1.0.1")

    def test_a_signed_older_manifest_cannot_be_replayed_under_a_new_tag(self):
        server = Server("0.9.0")
        server.releases.clear()
        server.add("1.0.1", manifest_label="0.9.0")
        with self.assertRaisesRegex(UpdateError, "does not match"):
            self.check(self.make(server))

    def test_the_other_edition_is_never_used(self):
        server = Server()
        server.releases.clear()
        server.add("1.0.1", only=(OTHER,))
        with self.assertRaisesRegex(UpdateError, "your edition"):
            self.check(self.make(server))
        server = Server()
        for kind in PACKAGES:
            item = self.make(server, kind)
            self.check(item)
            self.assertIn(f"-{EDITION}-", item.found.package["name"])

    def test_only_github_addresses_over_https_are_opened(self):
        for url in (
            "http://github.com/x",
            "https://github.com.example.org/x",
            "https://github.com@example.org/x",
            "https://github.com:8443/x",
            "https://example.org/x",
        ):
            with self.assertRaises(UpdateError):
                updater._check_url(url)
        updater._check_url("https://release-assets.githubusercontent.com/file?token=1")

    def test_a_shipped_build_has_no_way_to_change_its_source_or_keys(self):
        with mock.patch.dict(os.environ, {"AETHER_UPDATE_URL": "https://example.org"}):
            item = Updater(None)
        self.assertIs(item.opener, updater.fetch)
        self.assertIs(item.keys, update_keys.PUBLIC_KEYS)
        for key in update_keys.PUBLIC_KEYS:
            self.assertRegex(key, r"\A[0-9a-f]{64}\Z")
            self.assertNotEqual(key, PUBLIC)


class DownloadTests(UpdaterCase):
    def test_interrupted_download_resumes_from_the_saved_bytes(self):
        server = Server()
        item = self.make(server)
        self.check(item)
        server.drop = 9000
        with self.assertRaisesRegex(UpdateError, "interrupted"):
            self.download(item)
        self.assertEqual(item.state()["found"]["received"], 9000)
        server.drop = None
        # A restart of the app finds the same saved bytes.
        item = self.make(server)
        self.check(item)
        self.download(item)
        self.assertEqual(server.requests[-1][1], 9000)
        self.assertTrue(item.state()["found"]["ready"])
        self.assertEqual((item.folder / item.found.package["name"]).read_bytes(), server.content)

    def test_stop_keeps_a_resumable_part(self):
        server = Server(content=os.urandom(3 << 20))
        item = self.make(server)
        self.check(item)
        # Before the request, before the first block, then after it.
        calls = iter([False, False, True])
        with self.assertRaises(OperationCancelled):
            self.download(item, lambda: next(calls, True))
        self.assertEqual(item.state()["found"]["received"], 1 << 20)

    def test_corrupted_download_is_discarded(self):
        server = Server()
        item = self.make(server)
        self.check(item)
        name = item.found.package["name"]
        server.files[name] = b"X" + server.content[1:]
        with self.assertRaisesRegex(UpdateError, "does not match the signed release"):
            self.download(item)
        self.assertEqual(list(item.folder.iterdir()), [])
        server.files[name] = server.content + b"more"
        with self.assertRaises(UpdateError):
            self.download(item)
        self.assertFalse(item.state()["found"]["ready"])

    def test_a_server_that_ignores_the_range_keeps_the_part(self):
        server = Server()
        item = self.make(server)
        self.check(item)
        server.drop = 9000
        with self.assertRaises(UpdateError):
            self.download(item)
        server.drop, server.ignore_range = None, True
        with self.assertRaisesRegex(UpdateError, "Discard"):
            self.download(item)
        self.assertEqual(item.state()["found"]["received"], 9000)
        item.discard()
        self.download(item)

    def test_full_disk_is_explained_before_and_during_a_download(self):
        server = Server()
        item = self.make(server, "windows")
        self.check(item)
        with mock.patch.object(updater.shutil, "disk_usage", return_value=mock.Mock(free=10)):
            with self.assertRaisesRegex(UpdateError, "Not enough free space"):
                self.download(item)
        full = OSError(errno.ENOSPC, "full")
        with mock.patch.object(Updater, "_receive", side_effect=full):
            with self.assertRaisesRegex(UpdateError, "disk is full"):
                self.download(item)

    @unittest.skipIf(os.name == "nt", "Creating links needs extra rights on Windows")
    def test_a_linked_data_folder_is_explained(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "real/.aether").mkdir(parents=True)
            (root / "home").symlink_to(root / "real", target_is_directory=True)
            item = Updater(
                root / "home/.aether",
                keys=(PUBLIC,),
                opener=Server(),
                target=Target("windows"),
                version="1.0.0",
            )
            self.check(item)
            with self.assertRaisesRegex(UpdateError, "behind a linked folder"):
                self.download(item)
            self.assertEqual(item._files(), [])

    def test_a_newer_check_retires_the_old_download(self):
        server = Server()
        item = self.make(server)
        self.check(item)
        self.download(item)
        server.add("1.0.2")
        self.check(item)
        self.assertEqual(list(item.folder.iterdir()), [])
        with self.assertRaises(UpdateError):
            item.package("1.0.1")

    def test_the_installer_is_removed_once_its_version_runs(self):
        server = Server()
        item = self.make(server)
        self.check(item)
        self.download(item)
        other = item.folder.parent / OTHER
        other.mkdir()
        (other / "Aether-other").touch()
        self.make(server)
        self.assertEqual(len(list(item.folder.iterdir())), 1)
        self.make(server, version="1.0.1")
        self.assertEqual(list(item.folder.iterdir()), [])
        self.assertTrue((other / "Aether-other").exists())


class InstallTests(UpdaterCase):
    def ready(self, kind, **options):
        server = Server(**options)
        item = self.make(server, kind)
        self.check(item)
        self.download(item)
        return item

    def test_a_changed_file_is_not_installed(self):
        item = self.ready("windows")
        path = item.folder / item.found.package["name"]
        path.write_bytes(b"Y" * path.stat().st_size)
        with self.assertRaisesRegex(UpdateError, "changed"):
            self.prepare(item)
        self.assertFalse(path.exists())
        with self.assertRaises(UpdateError):
            item.commit()

    def test_windows_setup_starts_only_after_commit_and_a_second_check(self):
        item = self.ready("windows")
        with mock.patch.object(updater, "_other_copies", return_value=0):
            self.assertTrue(self.prepare(item)["quit"])
        with mock.patch.object(updater.subprocess, "Popen") as start:
            updater.finish()
            start.assert_not_called()
            item.commit()
            updater.finish()
            command = start.call_args[0][0]
            self.assertIn(f"/AETHERPID={os.getpid()}", command)
            self.assertIn(f"/DIR={self.root}", command)
            self.assertIn("/NORESTART", command)
            updater.finish()
            start.assert_called_once()
            start.reset_mock()
            with mock.patch.object(updater, "_other_copies", return_value=0):
                self.prepare(item)
            item.commit()
            Path(command[0]).write_bytes(b"swapped")
            with self.assertRaisesRegex(RuntimeError, "not installed"):
                updater.finish()
            start.assert_not_called()

    def test_another_open_window_blocks_an_in_place_install(self):
        item = self.ready("windows")
        with mock.patch.object(updater, "_other_copies", return_value=1):
            with self.assertRaisesRegex(UpdateError, "other Aether windows"):
                self.prepare(item)

    def test_macos_opens_a_quarantined_image(self):
        item = self.ready("macos")
        with (
            mock.patch.object(updater, "_other_copies", return_value=0),
            mock.patch.object(updater.subprocess, "run") as run,
        ):
            self.prepare(item)
        self.assertIn("com.apple.quarantine", run.call_args[0][0])
        self.assertEqual(item.handoff.command[0], "/usr/bin/open")

    def test_debian_never_asks_for_root(self):
        item = self.ready("deb")
        result = self.prepare(item)
        self.assertFalse(result["quit"])
        self.assertTrue(result["command"].startswith("sudo apt install "))
        self.assertIsNone(item.handoff)

    def archive(self, folder, *, link=None):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w:xz") as archive:
            info = tarfile.TarInfo(f"{folder}/Aether/Aether")
            info.mode, info.size = 0o755, 4096
            archive.addfile(info, io.BytesIO(PROGRAM))
            if link:
                info = tarfile.TarInfo(f"{folder}/link")
                info.type, info.linkname = tarfile.SYMTYPE, link
                archive.addfile(info)
        return data.getvalue()

    @unittest.skipUnless(sys.platform == "linux", "Linux portable archive")
    def test_portable_unpacks_beside_the_untouched_copy(self):
        running = self.root / "apps" / "old"
        running.mkdir(parents=True)
        (running / "keep").touch()
        content = self.archive(f"Aether-{EDITION}-1.0.1-Linux-x86_64")
        server = Server(content=content)
        item = self.make(server, "portable", root=running)
        self.check(item)
        self.download(item)
        result = self.prepare(item)
        new = running.parent / f"Aether-{EDITION}-1.0.1-Linux-x86_64"
        self.assertEqual(result["folder"], new.name)
        self.assertEqual((new / "Aether/Aether").read_bytes(), PROGRAM)
        self.assertTrue((running / "keep").exists())
        self.assertEqual({p.name for p in running.parent.iterdir()}, {"old", new.name})
        # A refused quit or a new workspace can still finish this install.
        self.assertTrue(self.prepare(item)["quit"])
        updater._unpacked.clear()
        with self.assertRaisesRegex(UpdateError, "already unpacked"):
            self.prepare(item)

    @unittest.skipUnless(sys.platform == "linux", "Linux portable archive")
    def test_stop_after_unpacking_can_still_be_installed(self):
        running = self.root / "apps" / "old"
        running.mkdir(parents=True)
        content = self.archive(f"Aether-{EDITION}-1.0.1-Linux-x86_64")
        item = self.make(Server(content=content), "portable", root=running)
        self.check(item)
        self.download(item)
        package = item.package("1.0.1")
        new = running.parent / f"Aether-{EDITION}-1.0.1-Linux-x86_64"
        with self.assertRaises(OperationCancelled):
            item.prepare(package, lambda *a: None, new.exists)
        with self.assertRaises(UpdateError):
            item.commit()
        self.assertTrue(self.prepare(item)["quit"])
        item.commit()

    @unittest.skipUnless(sys.platform == "linux", "Linux portable archive")
    def test_portable_rejects_other_layouts_and_escaping_links(self):
        running = self.root / "apps" / "old"
        running.mkdir(parents=True)
        for content in (
            self.archive(f"Aether-{OTHER}-1.0.1-Linux-x86_64"),
            self.archive(f"Aether-{EDITION}-1.0.1-Linux-x86_64", link="../../../etc"),
        ):
            item = self.make(Server(content=content), "portable", root=running)
            self.check(item)
            self.download(item)
            with self.assertRaises(UpdateError):
                self.prepare(item)
            self.assertEqual([p.name for p in running.parent.iterdir()], ["old"])

    def test_installation_types(self):
        root = self.root / f"Aether-{EDITION}-1.0.0-Linux-x86_64"
        program = root / "Aether" / "Aether"
        program.parent.mkdir(parents=True)
        program.touch()
        linux = {"frozen": True, "system": "linux", "machine": "x86_64"}
        self.assertEqual(updater.detect(executable=program, frozen=False).kind, "")
        self.assertEqual(updater.detect(executable=program, **linux).kind, "")
        (root / "Aether-Isolated").touch()
        self.assertEqual(updater.detect(executable=program, **linux).kind, "portable")
        self.assertEqual(updater.detect(executable=program, frozen=True, system="win32").kind, "")
        (root / "unins000.exe").touch()
        found = updater.detect(executable=program, frozen=True, system="win32")
        self.assertEqual((found.kind, found.root), ("windows", root.resolve()))
        package = f"aether-{EDITION.lower()}"
        with mock.patch.object(Path, "resolve", lambda self: self):
            path = Path("/opt") / package / "Aether/Aether"
            self.assertEqual(updater.detect(executable=path, dpkg=self.root, **linux).kind, "")
            (self.root / f"{package}.list").touch()
            self.assertEqual(updater.detect(executable=path, dpkg=self.root, **linux).kind, "deb")


class WorkspaceTests(UpdaterCase):
    def setUp(self):
        super().setUp()
        self.app = Workspace(self.root / "models", data_root=self.root / "data")
        self.addCleanup(self.app.close)
        self.server = Server()
        self.app.updater = self.make(self.server, "windows")

    def finish(self, ticket):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            reply = self.app.dispatch("status", ticket)
            if reply["status"] != "running":
                return reply
            time.sleep(0.01)
        self.fail("The update job did not finish.")

    def test_nothing_is_requested_without_a_click_or_the_saved_choice(self):
        self.app.dispatch("update-state", {})
        with self.assertRaises(ValueError):
            self.app.dispatch("update-check", {})
        with self.assertRaisesRegex(ValueError, "No update check is due"):
            self.app.dispatch("update-check", {"scheduled": True})
        self.assertEqual(self.server.requests, [])
        self.app.dispatch("update-auto", {"enabled": True, "confirm": True})
        self.finish(self.app.dispatch("update-check", {"scheduled": True}))
        self.assertEqual(self.app.dispatch("update-state", {})["found"]["version"], "1.0.1")
        with self.assertRaises(ValueError):
            self.app.dispatch("update-check", {"scheduled": True})

    def test_a_failing_answer_still_counts_toward_the_daily_limit(self):
        self.app.dispatch("update-auto", {"enabled": True, "confirm": True})
        calls = []

        def limited(*args):
            calls.append(args)
            raise UpdateError("GitHub is limiting requests.")

        self.app.updater.opener = limited
        reply = self.finish(self.app.dispatch("update-check", {"scheduled": True}))
        self.assertEqual(reply["status"], "error")
        for _ in range(2):
            opened = self.make(limited)
            self.assertFalse(opened.due())
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.app.dispatch("update-state", {})["checked"], 0)

    def test_a_lock_between_requests_stops_the_next_one(self):
        item = self.app.updater
        locked = []
        original = self.server.__call__

        def lock_after_listing(url, offset=0, cancelled=None):
            reply = original(url, offset, cancelled)
            locked.append(True)
            return reply

        item.opener = lock_after_listing
        with self.assertRaises(OperationCancelled):
            item.check(lambda *a: None, lambda: bool(locked))
        self.assertEqual(len(self.server.requests), 1)
        item.opener = self.server
        self.check(item)
        count = len(self.server.requests)
        locked.clear()
        usage = mock.Mock(free=1 << 40)
        with mock.patch.object(
            updater.shutil, "disk_usage", side_effect=lambda path: locked.append(True) or usage
        ):
            with self.assertRaises(OperationCancelled):
                self.download(item, lambda: bool(locked))
        self.assertEqual(len(self.server.requests), count)
        handler = updater._TLS(lambda: True)
        with self.assertRaises(OperationCancelled):
            handler.https_open(mock.Mock(full_url="https://github.com/x"))

    def test_locked_sessions_never_contact_github(self):
        self.app.dispatch("update-auto", {"enabled": True, "confirm": True})
        self.app.dispatch("lock", {"confirm": True})
        self.assertFalse(self.app.dispatch("update-state", {})["due"])
        for body in ({"confirm": True}, {"scheduled": True}):
            with self.assertRaisesRegex(ValueError, "locked"):
                self.app.dispatch("update-check", body)
        self.assertEqual(self.server.requests, [])

    def test_the_choice_is_not_stored_in_a_profile_document(self):
        self.app.dispatch("update-auto", {"enabled": True, "confirm": True})
        saved = json.loads((self.root / "data/updates.json").read_text())
        self.assertEqual(set(saved), {"auto", "checked", "tried"})

    def test_running_work_blocks_the_install(self):
        self.finish(self.app.dispatch("update-check", {"confirm": True}))
        review = {"version": "1.0.1", "confirm": True}
        self.assertEqual(
            self.finish(self.app.dispatch("update-download", review))["status"], "done"
        )
        hold = threading.Event()
        self.addCleanup(hold.set)
        with self.app.lock:
            busy = self.app.jobs.submit("download", "", lambda *a: hold.wait(5) and {})
        with self.assertRaisesRegex(ValueError, "Finish or stop"):
            self.app.dispatch("update-prepare", review)
        hold.set()
        self.finish({"id": busy})
        with mock.patch.object(updater, "_other_copies", return_value=0):
            reply = self.finish(self.app.dispatch("update-prepare", review))
        self.assertTrue(reply["result"]["quit"])
        self.assertEqual(updater._approved, [])
        self.app.commit_update()
        self.assertEqual(len(updater._approved), 1)

    def test_main_installs_after_the_workspace_has_closed(self):
        order = []
        with (
            mock.patch.object(__main__, "_session", lambda argv: order.append("closed") or 0),
            mock.patch.object(updater, "finish", lambda: order.append("install")),
        ):
            self.assertEqual(__main__.main([]), 0)
        self.assertEqual(order, ["closed", "install"])
        with (
            mock.patch.object(__main__, "_session", return_value=0),
            mock.patch.object(updater, "finish", side_effect=RuntimeError("changed")),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(__main__.main([]), 1)


if __name__ == "__main__":
    unittest.main()

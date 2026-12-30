"""Offline transfer checks. All public responses and payloads are synthetic."""

import hashlib
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from dataclasses import asdict
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch

from aether import models
from aether.app import Workspace
from aether.model_download import Partial
from tests.test_models import GGUF, REPO, REV, SAFE, Response, hardware, sibling, snapshot

BLOCK = 1024**2
BODY = GGUF + bytes(BLOCK * 2)
NAME = "small.gguf"


def metadata(body=BODY, revision=REV, **extra):
    info = snapshot(sibling(NAME, body), sha=revision, **extra)
    return Response(json.dumps(info).encode())


def suffix(offset=BLOCK, body=BODY):
    response = Response(
        body[offset:],
        **{
            "Content-Range": f"bytes {offset}-{len(body) - 1}/{len(body)}",
            "Content-Length": str(len(body) - offset),
        },
    )
    response.status = 206
    return response


class Interrupted(Response):
    def read(self, size):
        if self.tell():
            raise TimeoutError("private transport details")
        return super().read(size)


class PartialTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "library"
        self.hw = self.enterContext(
            patch.object(models.ModelHub, "hardware", return_value=hardware())
        )
        self.request = self.enterContext(patch.object(models, "_open", return_value=metadata()))
        self.hub = models.ModelHub(self.root)
        self.uid = self.hub.lookup(REPO)[0]["id"]
        self.part = self.root / ".downloads" / (self.uid + ".part")
        self.record = self.part.with_suffix(".json")
        self.request.reset_mock()

    def test_browsing_does_not_create_download_storage(self):
        self.assertEqual(self.hub.partials(), [])
        self.assertFalse(self.part.parent.exists())
        self.part.parent.write_text("unrelated")
        self.assertEqual(self.hub.partials(), [])
        self.assertEqual(self.part.parent.read_text(), "unrelated")
        self.request.assert_not_called()

    def pause(self):
        self.request.return_value = Response(BODY)
        seen = []
        with self.assertRaisesRegex(RuntimeError, "cancelled"):
            self.hub.download(
                self.uid,
                lambda n, total: seen.append(n),
                lambda: BLOCK in seen,
            )
        self.assertEqual(self.part.read_bytes(), BODY[:BLOCK])
        self.assertEqual(self.hub.inventory(), [])
        self.assertEqual(self.hub.partials()[0]["received"], BLOCK)
        self.request.reset_mock()

    def test_resume_after_restart_requires_live_original_revision_and_explicit_offset(self):
        self.pause()
        hub = models.ModelHub(self.root)
        (row,) = hub.partials()
        self.assertEqual(row["revision"], REV)
        self.assertEqual(row["sha256"], hashlib.sha256(BODY).hexdigest())
        self.assertNotIn("https://", self.record.read_text())
        if os.name == "posix":
            self.assertEqual(self.part.stat().st_mode & 0o077, 0)
            self.assertEqual(self.record.stat().st_mode & 0o077, 0)
        with self.assertRaisesRegex(ValueError, "Refresh"):
            hub.download(self.uid, Mock(), lambda: False, resume=BLOCK)
        self.request.assert_not_called()
        self.request.return_value = metadata()
        (offer,) = hub.lookup(REPO, partial=self.uid)
        self.assertEqual(offer["received"], BLOCK)
        self.assertEqual(
            self.request.call_args.args[0],
            f"https://huggingface.co/api/models/{REPO}/revision/{REV}?blobs=true",
        )
        self.request.reset_mock()
        for count in [0, True, BLOCK - 1, 123.0, -2, len(BODY) + 1]:
            with self.subTest(count=count), self.assertRaises(ValueError):
                hub.download(self.uid, Mock(), lambda: False, resume=count)
        self.request.assert_not_called()
        self.request.return_value = suffix()
        progress = Mock()
        result = hub.download(self.uid, progress, lambda: False, resume=BLOCK)
        self.assertEqual(self.request.call_args.kwargs, {"offset": BLOCK})
        self.assertIn(f"/resolve/{REV}/", self.request.call_args.args[0])
        self.assertEqual(progress.call_args_list[0].args, (BLOCK, len(BODY)))
        self.assertEqual(progress.call_args_list[-1].args, (len(BODY), len(BODY)))
        self.assertEqual(Path(result["path"]).read_bytes(), BODY)
        self.assertEqual(hub.partials(), [])
        self.assertEqual(hub.inventory(), [result])

    def test_truncated_transport_timeout_and_more_than_one_resume(self):
        self.request.return_value = Response(BODY[:BLOCK], **{"Content-Length": str(len(BODY))})
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            self.hub.download(self.uid, Mock(), lambda: False)
        response = suffix()
        interrupted = Interrupted(response.getvalue(), **response.headers)
        interrupted.status = 206
        self.request.return_value = interrupted
        with self.assertRaises(RuntimeError) as caught:
            self.hub.download(self.uid, Mock(), lambda: False, resume=BLOCK)
        self.assertNotIn("private transport details", str(caught.exception))
        self.assertEqual(self.hub.partials()[0]["received"], BLOCK * 2)
        self.request.return_value = suffix(BLOCK * 2)
        saved = self.hub.download(self.uid, Mock(), lambda: False, resume=BLOCK * 2)
        self.assertEqual(Path(saved["path"]).read_bytes(), BODY)

    def test_immutable_identity_includes_size_revision_repository_and_hash(self):
        self.pause()
        self.request.return_value = metadata(revision="b" * 40)
        (next_offer,) = self.hub.lookup(REPO)
        self.assertNotEqual(next_offer["id"], self.uid)
        self.assertNotIn("received", next_offer)
        for result in [
            metadata(revision="c" * 40),
            metadata(BODY + b"0"),
            metadata(BODY[:-1] + b"x"),
        ]:
            self.request.return_value = result
            with self.assertRaisesRegex(ValueError, "no longer matches"):
                self.hub.lookup(REPO, partial=self.uid)
        self.request.reset_mock()
        with self.assertRaisesRegex(ValueError, "repository"):
            self.hub.lookup("Other/Repository", partial=self.uid)
        self.request.assert_not_called()
        self.assertEqual(self.part.read_bytes(), BODY[:BLOCK])

    def test_changed_prefix_or_suffix_fails_complete_disk_hash(self):
        self.pause()
        with self.part.open("r+b") as output:
            output.seek(128)
            output.write(b"changed")
        self.request.return_value = suffix()
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.hub.download(self.uid, Mock(), lambda: False, resume=BLOCK)
        self.assertFalse(self.part.exists())
        self.assertFalse(self.record.exists())
        self.assertEqual(self.hub.inventory(), [])
        self.pause()
        self.request.return_value = suffix(body=BODY[:-1] + b"x")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.hub.download(self.uid, Mock(), lambda: False, resume=BLOCK)
        self.assertEqual(self.hub.partials(), [])

    def test_wrong_prefix_magic_or_descriptor_is_never_sent_or_loaded(self):
        self.pause()
        with self.part.open("r+b") as output:
            output.write(b"bad!")
        with self.assertRaisesRegex(ValueError, "format"):
            self.hub.download(self.uid, Mock(), lambda: False, resume=BLOCK)
        self.record.write_text(
            json.dumps({**json.loads(self.record.read_text()), "file": "new.gguf"})
        )
        self.assertTrue(self.hub.partials()[0]["damaged"])
        with self.assertRaisesRegex(ValueError, "Invalid"):
            self.hub.lookup(REPO, partial=self.uid)
        self.request.assert_not_called()
        self.hub.discard_download(self.uid, BLOCK)
        self.assertFalse(self.part.exists())
        self.assertFalse(self.record.exists())

    def test_bad_ranges_and_ignored_requests_never_replace_or_extend_a_prefix(self):
        self.pause()
        for status, replacement in [
            (200, {}),
            (206, {"Content-Range": f"bytes 0-{len(BODY) - 1}/{len(BODY)}"}),
            (206, {"Content-Range": f"bytes {BLOCK}-{len(BODY) - 2}/{len(BODY)}"}),
            (206, {"Content-Range": f"bytes {BLOCK}-{len(BODY) - 1}/{len(BODY) + 1}"}),
            (206, {"Content-Range": "bytes */*"}),
            (206, {"Content-Range": ""}),
            (206, {"Content-Length": str(len(BODY))}),
            (206, {"Content-Encoding": "gzip"}),
        ]:
            response = suffix()
            response.status = status
            response.headers.update(replacement)
            self.request.return_value = response
            with self.subTest(status=status, headers=replacement), self.assertRaises(ValueError):
                self.hub.download(self.uid, Mock(), lambda: False, resume=BLOCK)
            self.assertEqual(self.part.read_bytes(), BODY[:BLOCK])
        response = suffix()
        headers = Message()
        for key, value in response.headers.items():
            headers[key] = value
        headers["Content-Range"] = "bytes 1-2/3"
        response.headers = headers
        self.request.return_value = response
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.hub.download(self.uid, Mock(), lambda: False, resume=BLOCK)
        self.assertEqual(self.part.stat().st_size, BLOCK)
        self.hub.discard_download(self.uid, BLOCK)
        self.request.return_value = Response(BODY)
        self.hub.download(self.uid, Mock(), lambda: False)
        self.assertNotIn("offset", self.request.call_args.kwargs)

    def test_remaining_bytes_determine_disk_headroom_and_fit(self):
        self.pause()
        needed = len(BODY) - BLOCK + 256 * BLOCK
        self.hw.return_value = hardware(disk=needed - 1)
        with self.assertRaisesRegex(ValueError, "disk"):
            self.hub.download(self.uid, Mock(), lambda: False, resume=BLOCK)
        self.request.assert_not_called()
        self.hw.return_value = hardware(disk=needed)
        self.request.return_value = metadata()
        self.assertEqual(self.hub.lookup(REPO)[0]["fit"]["level"], "likely")
        self.request.return_value = suffix()
        self.hub.download(self.uid, Mock(), lambda: False, resume=BLOCK)

    def test_stop_at_final_progress_keeps_every_byte_for_a_fresh_verification(self):
        self.request.return_value = Response(BODY)
        complete = False

        def progress(received, total):
            nonlocal complete
            complete = received == total

        with self.assertRaises(models.OperationCancelled):
            self.hub.download(self.uid, progress, lambda: complete)
        self.assertEqual(self.part.read_bytes(), BODY)
        self.assertEqual(self.hub.inventory(), [])
        self.assertEqual(self.hub.partials()[0]["received"], len(BODY))
        self.request.return_value = metadata()
        hub = models.ModelHub(self.root)
        hub.lookup(REPO, partial=self.uid)
        self.request.reset_mock()
        saved = hub.download(self.uid, Mock(), lambda: False, resume=len(BODY))
        self.request.assert_not_called()
        self.assertEqual(Path(saved["path"]).read_bytes(), BODY)
        self.assertEqual(hub.partials(), [])

    def test_stop_during_or_just_after_hashing_keeps_file_but_a_bad_hash_discards_it(self):
        self.pause()
        self.part.write_bytes(BODY)
        original = models.Partial.verify
        for phase in ("during", "after"):
            stopped = False

            def interrupt(stage, stream, size, expected, cancelled):
                nonlocal stopped
                stopped = phase == "during"
                checked = original(stage, stream, size, expected, cancelled)
                stopped = True
                return checked

            with (
                self.subTest(phase=phase),
                patch.object(models.Partial, "verify", interrupt),
                self.assertRaises(models.OperationCancelled),
            ):
                self.hub.download(self.uid, Mock(), lambda: stopped, resume=len(BODY))
            self.assertEqual(self.hub.inventory(), [])
            self.assertEqual(self.part.read_bytes(), BODY)
            self.assertTrue(self.record.exists())
        self.part.write_bytes(BODY[:-1] + b"Z")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.hub.download(self.uid, Mock(), lambda: False, resume=len(BODY))
        self.request.assert_not_called()
        self.assertFalse(self.part.exists())
        self.assertFalse(self.record.exists())

    def test_complete_staged_file_after_exit_only_needs_a_fresh_offer_and_verification(self):
        self.pause()
        self.part.write_bytes(BODY)
        hub = models.ModelHub(self.root)
        self.request.return_value = metadata()
        (row,) = hub.lookup(REPO, partial=self.uid)
        self.request.reset_mock()
        result = hub.download(self.uid, Mock(), lambda: False, resume=row["received"])
        self.request.assert_not_called()
        self.assertEqual(Path(result["path"]).read_bytes(), BODY)
        self.assertEqual(hub.partials(), [])

    def stage_complete(self):
        """Every byte saved, plus the path where the finished model belongs."""
        self.pause()
        self.part.write_bytes(BODY)
        return self.hub._path(self.hub._saved_download(self.uid)[0])

    def resume_saved(self, hub):
        self.request.return_value = metadata()
        (row,) = hub.lookup(REPO, partial=self.uid)
        self.request.reset_mock()
        result = hub.download(self.uid, Mock(), lambda: False, resume=row["received"])
        self.request.assert_not_called()
        self.assertEqual(Path(result["path"]).read_bytes(), BODY)
        self.assertEqual(len(hub.inventory()), 1)
        self.assertEqual(hub.partials(), [])

    def test_forced_exit_while_publishing_returns_the_file_to_staging(self):
        for linked in (True, False):
            with self.subTest(both_names=linked):
                target = self.stage_complete()
                if linked:
                    # POSIX publishes with a second name, then removes the first.
                    os.link(self.part, target)
                else:
                    os.rename(self.part, target)
                hub = models.ModelHub(self.root)
                self.assertEqual([r["received"] for r in hub.partials()], [len(BODY)])
                self.assertFalse(target.exists())
                self.assertEqual(hub.inventory(), [])
                self.resume_saved(hub)
                hub.remove(self.uid)

    def test_file_changed_after_a_forced_exit_fails_the_full_check(self):
        target = self.stage_complete()
        os.rename(self.part, target)
        target.write_bytes(BODY[:-1] + b"x")
        hub = models.ModelHub(self.root)
        (row,) = hub.partials()
        self.request.return_value = metadata()
        hub.lookup(REPO, partial=self.uid)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            hub.download(self.uid, Mock(), lambda: False, resume=row["received"])
        self.assertFalse(target.exists())
        self.assertEqual(hub.inventory(), [])

    def test_forced_exit_after_publishing_only_clears_the_leftover_record(self):
        target = self.stage_complete()
        os.rename(self.part, target)
        manifest = self.hub._manifest(self.uid)
        manifest.write_bytes(self.record.read_bytes())
        hub = models.ModelHub(self.root)
        self.assertEqual(hub.partials(), [])
        self.assertFalse(self.record.exists())
        self.assertEqual(target.read_bytes(), BODY)
        self.assertEqual(len(hub.inventory()), 1)

    def test_recovery_leaves_other_files_and_active_publications_alone(self):
        target = self.stage_complete()
        target.write_bytes(BODY)
        other = models.ModelHub(self.root)
        other.partials()
        # A separate file with the same name was not published from this download.
        self.assertTrue(target.exists() and self.part.exists())
        self.part.unlink()
        with Partial(self.part.parent, self.uid).publishing():
            other.partials()
            self.assertTrue(target.exists())
        target.write_bytes(BODY[:-1])
        other.partials()
        self.assertTrue(target.exists())

    def test_finished_download_waits_for_another_app_listing_the_library(self):
        self.stage_complete()
        held = Partial(self.part.parent, self.uid).publishing()
        held.__enter__()
        timer = threading.Timer(0.3, held.__exit__, (None, None, None))
        timer.start()
        self.addCleanup(timer.join)
        self.resume_saved(models.ModelHub(self.root))

    def test_every_interrupted_publication_is_restored_in_one_listing(self):
        name, body = "second.gguf", GGUF + bytes(4096)
        target = self.stage_complete()
        os.rename(self.part, target)
        self.request.return_value = Response(
            json.dumps(snapshot(sibling(name, body), id="Example/Second")).encode()
        )
        (row,) = self.hub.lookup("Example/Second")
        item = self.hub._offers[row["id"]]
        self.part.with_name(item.id + ".json").write_text(json.dumps(asdict(item)))
        self.hub._path(item).write_bytes(body)
        self.assertEqual(
            {r["id"]: r["received"] for r in models.ModelHub(self.root).partials()},
            {self.uid: len(BODY), item.id: len(body)},
        )

    def test_safetensors_and_small_read_boundaries(self):
        data = SAFE + bytes(8192)
        self.request.return_value = Response(
            json.dumps(
                snapshot(sibling("adapter.safetensors", data), pipeline_tag="text-to-image")
            ).encode()
        )
        (entry,) = self.hub.lookup(REPO)

        class ShortReads(Response):
            def read(self, size):
                return super().read(min(5, size))

        self.request.return_value = ShortReads(data)
        stop = []
        with self.assertRaisesRegex(RuntimeError, "cancelled"):
            self.hub.download(entry["id"], lambda n, _: stop.append(n), lambda: 10 in stop)
        self.request.return_value = suffix(10, data)
        result = self.hub.download(entry["id"], Mock(), lambda: False, resume=10)
        self.assertEqual(Path(result["path"]).read_bytes(), data)

    def test_unsafe_files_and_changed_sizes_are_never_followed(self):
        self.pause()
        for uid, value in [(self.uid, BLOCK - 1), ("../outside", BLOCK), (None, BLOCK)]:
            with self.assertRaises(ValueError):
                self.hub.discard_download(uid, value)
        outside = self.root.parent / "outside"
        self.part.rename(outside)
        try:
            os.link(outside, self.part)
        except OSError:
            self.skipTest("Hard links unavailable")
        for operation in (
            lambda: self.hub.discard_download(self.uid, BLOCK),
            lambda: self.hub.download(self.uid, Mock(), lambda: False, resume=BLOCK),
        ):
            with self.assertRaises(ValueError):
                operation()
        self.part.unlink()
        try:
            self.part.symlink_to(outside)
        except OSError:
            self.skipTest("Symbolic links unavailable")
        with self.assertRaises(ValueError):
            self.hub.discard_download(self.uid, BLOCK)
        with self.assertRaises(ValueError):
            self.hub.download(self.uid, Mock(), lambda: False, resume=BLOCK)
        self.assertEqual(outside.read_bytes(), BODY[:BLOCK])
        self.request.assert_not_called()

    def test_discard_requires_confirmation_but_no_network_permission(self):
        self.pause()
        app = Workspace(self.root, offline=True, data_root=self.root.parent / "profile")
        self.addCleanup(app.close)
        (row,) = app.dispatch("library", {})["partials"]
        data = {"id": row["id"], "confirm": row["id"], "received": row["received"]}
        with self.assertRaisesRegex(ValueError, "Confirm"):
            app.dispatch("discard-download", {**data, "confirm": True})
        with self.assertRaisesRegex(ValueError, "off"):
            app.dispatch("download", {**data, "resume": BLOCK})
        app.dispatch("discard-download", data)
        self.assertFalse(app.dispatch("library", {})["partials"])
        self.request.assert_not_called()

    def test_api_requires_explicit_saved_revision_and_download_confirmation(self):
        self.pause()
        app = Workspace(self.root, data_root=self.root.parent / "profile")
        self.addCleanup(app.close)
        app.dispatch("privacy", {"downloads": True})
        with self.assertRaisesRegex(ValueError, "Confirm"):
            app.dispatch("lookup", {"repo": REPO, "partial": self.uid})
        with self.assertRaisesRegex(ValueError, "Review"):
            app.dispatch("download", {"id": self.uid, "resume": BLOCK})
        with self.assertRaisesRegex(ValueError, "Review"):
            app.dispatch("download", {"id": self.uid, "confirm": self.uid, "resume": True})
        self.request.assert_not_called()


class RangeTransportTests(unittest.TestCase):
    url = f"https://huggingface.co/{REPO}/resolve/{REV}/{NAME}"

    def test_range_is_retained_on_approved_redirects_only(self):
        with patch.object(urllib.request, "build_opener") as opener:
            opener.return_value.open.return_value = suffix()
            with models._open(self.url, offset=BLOCK) as response:
                self.assertEqual(response.status, 206)
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.get_header("Range"), f"bytes={BLOCK}-")
            redirect = models._Redirect(lambda: False)
            allowed = redirect.redirect_request(
                request, None, 302, "", {}, "https://cdn-lfs.hf.co/a"
            )
            self.assertEqual(allowed.get_header("Range"), f"bytes={BLOCK}-")
            with self.assertRaisesRegex(RuntimeError, "approved"):
                redirect.redirect_request(request, None, 302, "", {}, "https://other.invalid/a")

    def test_no_implicit_full_fallback_or_signed_url_disclosure(self):
        for status in (200, 416):
            with (
                self.subTest(status=status),
                patch.object(urllib.request, "build_opener") as opener,
            ):
                request = opener.return_value.open
                if status == 416:
                    request.side_effect = urllib.error.HTTPError(
                        self.url + "?signature=PRIVATE", status, "PRIVATE", {}, None
                    )
                else:
                    request.return_value = Response(BODY)
                with self.assertRaisesRegex(RuntimeError, "Discard|discard") as error:
                    models._open(self.url, offset=BLOCK)
                self.assertNotIn("PRIVATE", str(error.exception))
                request.assert_called_once()
                if status == 200:
                    self.assertTrue(request.return_value.closed)

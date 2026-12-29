"""Packaging checks use tiny, inert fixtures. No network access or native build is needed."""

import hashlib
import http.client
import io
import re
import socket
import ssl
import subprocess
import tarfile
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import call, patch

from scripts import build


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.inside = self.root / "runtime"

    def test_offline_archive_must_match_pinned_checksum(self):
        filename = self.root / "example.zip"
        filename.write_bytes(b"verified fixture")
        url = "https://example.invalid/example.zip"
        digest = hashlib.sha256(filename.read_bytes()).hexdigest()
        with patch.object(build.urllib.request, "urlopen") as download:
            self.assertEqual(build._archive(self.root, url, digest, False), filename)
            filename.write_bytes(b"other file")
            with self.assertRaisesRegex(ValueError, "mismatch"):
                build._archive(self.root, url, digest, False)
            download.assert_not_called()

    def test_unexpected_engine_download_is_discarded(self):
        data = io.BytesIO(b"different")
        data.geturl = lambda: "https://example.invalid/example.zip"
        with patch.object(build.urllib.request, "urlopen", return_value=data):
            with self.assertRaisesRegex(ValueError, "Unexpected download"):
                build._archive(self.root, data.geturl(), "0" * 64, True)
        self.assertFalse(list(self.root.iterdir()))

    def test_engine_download_recovers_only_from_transient_network_errors(self):
        url = "https://example.invalid/example.zip"
        digest = hashlib.sha256(b"verified").hexdigest()
        data = io.BytesIO(b"verified")
        data.geturl = lambda: url
        failures = [
            urllib.error.URLError(socket.gaierror(8, "temporary lookup failure")),
            urllib.error.HTTPError(url, 503, "busy", {}, None),
            data,
        ]
        with (
            patch.object(build.urllib.request, "urlopen", side_effect=failures) as fetch,
            patch.object(build.time, "sleep") as delay,
        ):
            path = build._archive(self.root, url, digest, True)
            self.assertEqual(path.read_bytes(), b"verified")
            self.assertEqual(fetch.call_count, 3)
            self.assertEqual(delay.call_args_list, [call(2), call(5)])

    def test_retry_interrupted_stream_without_accepting_partial_bytes(self):
        url = "https://example.invalid/example.zip"
        digest = hashlib.sha256(b"verified").hexdigest()

        def response(body):
            raw = io.BytesIO(b"HTTP/1.1 200 OK\r\nContent-Length: 8\r\n\r\n" + body)
            source = http.client.HTTPResponse(SimpleNamespace(makefile=lambda _: raw))
            source.begin()
            source.url = url
            return source

        with (
            patch.object(
                build.urllib.request,
                "urlopen",
                side_effect=[response(b"ver"), response(b"verified")],
            ) as fetch,
            patch.object(build.time, "sleep") as delay,
        ):
            path = build._archive(self.root, url, digest, True)
            self.assertEqual(path.read_bytes(), b"verified")
            self.assertEqual(fetch.call_count, 2)
            delay.assert_called_once_with(2)

    def test_engine_download_has_a_retry_limit_and_no_partial_cache(self):
        url = "https://example.invalid/example.zip"
        for error, attempts in [
            (TimeoutError(), 3),
            (ConnectionResetError(), 3),
            (urllib.error.HTTPError(url, 429, "busy", {}, None), 3),
            (urllib.error.HTTPError(url, 404, "missing", {}, None), 1),
            (urllib.error.URLError(ssl.SSLCertVerificationError()), 1),
            (PermissionError(), 1),
        ]:
            with (
                self.subTest(error=error),
                patch.object(build.urllib.request, "urlopen", side_effect=error) as fetch,
                patch.object(build.time, "sleep") as delay,
                self.assertRaises(type(error)),
            ):
                build._archive(self.root, url, "0" * 64, True)
            self.assertEqual(fetch.call_count, attempts)
            self.assertEqual(delay.call_count, attempts - 1)
            self.assertFalse(list(self.root.iterdir()))

    def test_engine_download_requires_https_before_and_after_redirects(self):
        unsafe = "http://example.invalid/example.zip"
        data = io.BytesIO(b"unexpected")
        data.geturl = lambda: unsafe
        with patch.object(build.urllib.request, "urlopen", return_value=data) as fetch:
            for url in (unsafe, "https://example.invalid/example.zip"):
                with self.assertRaisesRegex(ValueError, "secure runtime"):
                    build._archive(self.root, url, "0" * 64, True)
            fetch.assert_called_once()
        self.assertFalse(list(self.root.iterdir()))

    def test_engine_installation_preserves_notices_and_limits_executables(self):
        filename = self.root / "windows.zip"
        with zipfile.ZipFile(filename, "w") as bundle:
            for name in (
                "llama-server.exe",
                "llama-cli.exe",
                "license/ggml.txt",
                "llama-server-impl.dll",
                "llama-bench-impl.dll",
                "ggml-rpc.dll",
                "ggml-cpu.dll",
                "LICENSE",
            ):
                bundle.writestr("folder/" + name, b"inert fixture")
        build._unpack(filename, self.inside, "llama-server")
        self.assertEqual(
            {f.name for f in self.inside.iterdir()},
            {"llama-server.exe", "ggml.txt", "llama-server-impl.dll", "ggml-cpu.dll", "LICENSE"},
        )

    def test_posix_library_alias_is_materialized(self):
        filename = self.root / "unix.tar.gz"
        with tarfile.open(filename, "w:gz") as package:
            for name in ("llama-server", "libllama.so.1.0"):
                file = tarfile.TarInfo("release/" + name)
                file.size = 4
                package.addfile(file, io.BytesIO(b"test"))
            alias = tarfile.TarInfo("release/libllama.so")
            alias.type = tarfile.SYMTYPE
            alias.linkname = "libllama.so.1.0"
            package.addfile(alias)
        build._unpack(filename, self.inside, "llama-server")
        self.assertEqual((self.inside / "libllama.so").read_bytes(), b"test")
        self.assertFalse((self.inside / "libllama.so").is_symlink())

    def test_never_overwrites_a_previous_build(self):
        marker = self.root / "existing"
        marker.write_bytes(b"keep")
        args = SimpleNamespace(output=self.root)
        for command in (build.build, build.bootstrap):
            with self.assertRaisesRegex(SystemExit, "preserved"):
                command(args)
            self.assertEqual(marker.read_bytes(), b"keep")

    def test_mac_ocr_wheel_requires_macos_15_before_downloading(self):
        with (
            patch.object(build.platform, "system", return_value="Darwin"),
            patch.object(
                build.platform, "mac_ver", return_value=("14.7.1", (), "arm64")
            ) as release,
            patch.object(build.urllib.request, "urlopen") as download,
            patch.object(build, "OCR", True),
        ):
            for command in (build.bootstrap, build.build):
                with self.assertRaisesRegex(SystemExit, "macOS 15"):
                    command(SimpleNamespace(output=self.root / "new"))
            download.assert_not_called()
            with patch.object(build, "OCR", False):
                build._check_ocr_target()
            release.return_value = ("15.0", (), "arm64")
            build._check_ocr_target()

    def test_target_archives_are_explicitly_versioned(self):
        self.assertEqual(
            set(build.ARCHIVES), {("Linux", "x86_64"), ("Windows", "amd64"), ("Darwin", "arm64")}
        )
        for target in build.ARCHIVES.values():
            self.assertEqual(len(target), 2)
            for name, digest in target:
                self.assertNotIn("latest", name)
                self.assertIsNotNone(re.fullmatch("[a-f0-9]{64}", digest))
                self.assertEqual(name, Path(name).name)


class StagedBuildTests(unittest.TestCase):
    def test_native_profile_modules_must_both_ship(self):
        import os

        from scripts.desktop_build import verify_profile_modules

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            suffix = ".pyd" if os.name == "nt" else ".so"
            sodium = root / ("_sodium.abi3" + suffix)
            sodium.touch()
            with self.assertRaisesRegex(ValueError, "_cffi_backend"):
                verify_profile_modules(root)
            (root / ("_cffi_backend.cp312" + suffix)).touch()
            verify_profile_modules(root)
            sodium.unlink()
            with self.assertRaisesRegex(ValueError, "_sodium"):
                verify_profile_modules(root)

    def test_build_includes_published_guides_only(self):
        # Both the full checkout and edition archives have an offline guide.
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        docs = build.ROOT / "docs"
        output = root / "public"
        build._copy_guides(docs, output)
        if (build.ROOT / ".git").exists():
            # Ignore developers' untracked notes and operating system metadata.
            names = subprocess.check_output(
                ["git", "ls-files", "-z", "--", "docs"], cwd=build.ROOT
            ).decode("utf-8")
            expected = {Path(name).relative_to("docs") for name in names.split("\0") if name}
        else:
            # The clean export checks run outside a Git checkout.
            expected = {p.relative_to(docs) for p in docs.rglob("*") if p.is_file()}
        self.assertEqual(
            {p.relative_to(output) for p in output.rglob("*") if p.is_file()}, expected
        )
        source = root / "local"
        (source / "screenshots").mkdir(parents=True)
        for name in ("agents.md", "draft.md", "private.aetherhealth", "screenshots/personal.png"):
            (source / name).write_text("Example", encoding="utf-8")
        build._copy_guides(source, root / "selected")
        self.assertEqual([p.name for p in (root / "selected").rglob("*")], ["agents.md"])
        self.assertEqual((root / "selected/agents.md").read_text(encoding="utf-8"), "Example")

        # The same rule applies when a local link points to an outside note.
        private = root / "outside.md"
        private.write_text("Do not copy", encoding="utf-8")
        try:
            (source / "projects.md").symlink_to(private)
        except (NotImplementedError, OSError):
            return  # Windows may disallow creating links for ordinary users.
        with self.assertRaisesRegex(ValueError, "regular documentation file"):
            build._copy_guides(source, root / "links")
        self.assertFalse((root / "links/projects.md").exists())

    def test_native_check_rejects_private_and_development_files(self):
        from pathlib import PurePosixPath

        from scripts.desktop_build import check_path

        for name in (
            "app/.aether/notes",
            "cache/weights.gguf",
            "docs/tests/sample.py",
            "app/appearance.json",
            "docs/backup.aether",
            "docs/personal.aetherproject",
            "docs/day.AETHERHEALTH",
            "app/studio-presets.json",
            "app/Options.json",
            "app/planner.sqlite3-wal",
            "app/planner.sqlite3-shm",
            "app/planner.sqlite3-journal",
            "app/chat-history.json",
            "app/projects.json",
            "app/planner.json",
            "private.env.key",
            "nested/.env",
            "models/adapter.safetensors",
        ):
            with self.assertRaisesRegex(ValueError, "Unexpected file"):
                check_path(PurePosixPath(name))
        check_path(PurePosixPath("Aether/_internal/aether/ui/app.js"))

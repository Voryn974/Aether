"""Native installers must preserve the reviewed edition and avoid user state."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import installers
from tests import native_upgrade


class InstallerTests(unittest.TestCase):
    def test_native_upgrade_requires_manual_hosted_runner_before_download(self):
        expected = {
            "BUILD_RUNNER": "github-hosted",
            "GITHUB_ACTIONS": "true",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_REPOSITORY": "example/Aether",
        }
        for key in expected:
            with (
                self.subTest(key=key),
                patch.dict(os.environ, expected | {key: ""}, clear=True),
                patch.object(native_upgrade, "_run") as run,
                self.assertRaisesRegex(RuntimeError, "disposable"),
            ):
                native_upgrade.main("Full")
            run.assert_not_called()

    def test_unexpected_native_upgrade_download_stops_the_check(self):
        def download(*args, **kwargs):
            self.assertIn("--fail", args)
            self.assertIn("--proto-redir", args)
            self.assertTrue(args[-1].startswith("https://github.com/example/Aether/releases/"))
            args[args.index("--output") + 1].write_bytes(b"Unexpected download")

        for version, editions in native_upgrade.PREVIOUS.items():
            for edition, systems in editions.items():
                for system in systems:
                    with (
                        self.subTest(version=version, edition=edition, system=system),
                        patch.object(native_upgrade.sys, "platform", system),
                        patch.object(native_upgrade, "_run", side_effect=download),
                        self.assertRaisesRegex(ValueError, "reviewed digest"),
                    ):
                        native_upgrade._previous(self.root, "example/Aether", version, edition)

    def test_debian_upgrade_order(self):
        with patch.object(installers, "RELEASE_CANDIDATE", 1):
            candidate = installers._debian_version("1.0.0")
            self.assertEqual(candidate, "1.0.0~rc.1")
        with patch.object(installers, "RELEASE_CANDIDATE", None):
            stable = installers._debian_version("1.0.0")
            self.assertEqual(stable, "1.0.0")
        if shutil.which("dpkg"):
            for earlier, later in (("0.7.0", candidate), (candidate, stable)):
                subprocess.run(["dpkg", "--compare-versions", earlier, "lt", later], check=True)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source, self.target = self.root / "source", self.root / "target"
        for folder in (self.source, self.target):
            folder.mkdir()
            (folder / "application").write_bytes(b"version one")

    def test_an_inserted_file_or_modified_byte_is_rejected(self):
        (self.target / "unins000.dat").write_bytes(b"records")
        with self.assertRaises(ValueError):
            installers._match(self.source, self.target)
        installers._match(self.source, self.target, allow_uninstaller=True)
        (self.target / "application").write_bytes(b"version two")
        with self.assertRaises(ValueError):
            installers._match(self.source, self.target, allow_uninstaller=True)

    @unittest.skipIf(os.name == "nt", "Requires symbolic link creation.")
    def test_symbolic_links_are_compared_by_target(self):
        (self.source / "alias").symlink_to("application")
        (self.target / "alias").symlink_to("../source/application")
        with self.assertRaises(ValueError):
            installers._match(self.source, self.target)

    @unittest.skipIf(os.name == "nt", "POSIX execute permissions only.")
    def test_detect_lost_launcher_permissions(self):
        (self.source / "application").chmod(0o755)
        (self.target / "application").chmod(0o644)
        with self.assertRaisesRegex(ValueError, "application"):
            installers._match(self.source, self.target)
        (self.target / "application").chmod(0o700)
        installers._match(self.source, self.target)

    def test_only_expected_complete_packages_leave_staging(self):
        for system, base, suffixes in (
            ("darwin", "macOS-universal2", (".dmg",)),
            ("win32", "Windows-x64", ("-Setup.exe",)),
            ("linux", "Linux-x86_64", (".deb", ".tar.xz")),
        ):
            with self.subTest(system=system), patch.object(installers.sys, "platform", system):
                name = "Aether-Full-1.0.0-" + base
                staging = self.root / system
                staging.mkdir()
                for suffix in suffixes:
                    (staging / (name + suffix)).write_bytes(b"verified")
                installers._finish_packages(staging, self.target, name)
                self.assertFalse(list(staging.iterdir()))
                for suffix in suffixes:
                    self.assertEqual((self.target / (name + suffix)).read_bytes(), b"verified")

    def test_incomplete_empty_or_conflicting_package_is_never_published(self):
        staging = self.root / "packages"
        staging.mkdir()
        name = "Aether-Base-1.0.0-Linux-x86_64"
        deb, portable = (staging / (name + suffix) for suffix in (".deb", ".tar.xz"))
        deb.write_bytes(b"verified")
        with patch.object(installers.sys, "platform", "linux"):
            with self.assertRaisesRegex(ValueError, "complete set"):
                installers._finish_packages(staging, self.target, name)
            portable.touch()
            with self.assertRaisesRegex(ValueError, "nonempty"):
                installers._finish_packages(staging, self.target, name)
            portable.write_bytes(b"verified")
            existing = self.target / portable.name
            existing.write_bytes(b"keep")
            with self.assertRaises(FileExistsError):
                installers._finish_packages(staging, self.target, name)
            self.assertEqual(existing.read_bytes(), b"keep")
            self.assertFalse((self.target / deb.name).exists())

    def test_failure_after_first_linux_package_cleans_staging(self):
        def make_deb(root, output, *_args):
            (output / (root.name + ".deb")).write_bytes(b"temporary")

        args = ["installers", "--edition", "Base", "--output", str(self.target)]
        with (
            patch.object(installers.sys, "argv", args),
            patch.object(installers.sys, "platform", "linux"),
            patch.object(installers.platform, "system", return_value="Linux"),
            patch.object(installers.platform, "machine", return_value="x86_64"),
            patch.object(installers, "validate"),
            patch.object(installers, "_check_linux_libraries"),
            patch.object(installers, "_debian", side_effect=make_deb),
            patch.object(installers, "_portable", side_effect=ValueError("failed startup")),
            self.assertRaisesRegex(ValueError, "failed startup"),
        ):
            installers.main()
        self.assertEqual(list(self.target.iterdir()), [self.target / "application"])

    @unittest.skipUnless(
        sys.platform == "linux" and shutil.which("dpkg-deb"), "Requires Linux packaging tools."
    )
    def test_linux_packages_round_trip_executable_and_symlink(self):
        root = self.root / "Aether-Base-1.0.0-Linux-x86_64"
        launcher = root / "Aether/Aether"
        launcher.parent.mkdir(parents=True)
        launcher.write_bytes(b"placeholder")
        launcher.chmod(0o755)
        (root / "aether.png").write_bytes(b"icon")
        (root / "Aether/alias").symlink_to("Aether")
        staging = self.root / "packages"
        staging.mkdir()
        with (
            patch.object(installers, "validate"),
            patch.object(installers, "check_launch") as launch,
        ):
            installers._debian(root, staging, "Base", "1.0.0", self.root)
            installers._portable(root, staging, "Base", self.root)
            self.assertEqual(launch.call_count, 2)
        installers._finish_packages(staging, self.target, root.name)
        package = self.target / (root.name + ".deb")
        depends = subprocess.check_output(["dpkg-deb", "-f", package, "Depends"], text=True)
        required = {"libpulse0", "libva2", "libva-drm2"}
        self.assertTrue(required.issubset(depends.strip().split(", ")))
        workflow = Path(__file__).resolve().parents[1] / ".github/workflows/desktop.yml"
        if workflow.is_file():
            self.assertTrue(required.issubset(workflow.read_text(encoding="utf-8").split()))
        for suffix in (".deb", ".tar.xz"):
            self.assertTrue((self.target / (root.name + suffix)).is_file())
        self.assertFalse(list(staging.iterdir()))

    def test_install_checks_never_start_setup_on_a_developer_desktop(self):
        for actions, runner in (
            ("false", ""),
            ("false", "github-hosted"),
            ("true", ""),
            ("true", "self-hosted"),
        ):
            with (
                self.subTest(actions=actions, runner=runner),
                patch.dict(os.environ, {"GITHUB_ACTIONS": actions, "BUILD_RUNNER": runner}),
                patch.object(installers, "_run") as run,
            ):
                with self.assertRaisesRegex(ValueError, "disposable"):
                    installers._windows(
                        self.source,
                        self.root,
                        "Base",
                        "1.0.0",
                        self.root,
                        self.source / "application",
                        True,
                    )
                run.assert_called_once()
                self.assertEqual(run.call_args.args[0], self.source / "application")

    def test_reinstall_checks_both_copies_and_always_runs_the_uninstaller(self):
        compiler = self.source / "application"
        installation = self.root / "Aether Base"
        uninstall = installation / "unins000.exe"
        installation.mkdir()
        uninstall.touch()
        # Simulate a failure on the second launch. No native process runs.
        with (
            patch.dict(os.environ, {"GITHUB_ACTIONS": "true", "BUILD_RUNNER": "github-hosted"}),
            patch.object(installers, "_run") as run,
            patch.object(installers, "validate") as inspect,
            patch.object(installers, "_match") as compare,
            patch.object(
                installers, "check_launch", side_effect=[None, RuntimeError("second launch")]
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "second launch"):
                installers._windows(
                    self.source, self.root, "Base", "1.0.0", self.root, compiler, True
                )
        self.assertEqual(inspect.call_count, 2)
        self.assertEqual(compare.call_count, 2)
        compile_call, install, reinstall, remove = run.call_args_list
        self.assertEqual(compile_call.args[0], compiler)
        self.assertIn(f"/DDisplayVersion={installers.RELEASE_VERSION}", compile_call.args)
        self.assertEqual(reinstall, install)
        self.assertIn(f"/DIR={installation}", reinstall.args)
        self.assertEqual(remove.args[0], uninstall)

    def test_each_edition_has_its_own_launcher(self):
        for edition in ("Base", "Full"):
            app = f"/opt/aether-{edition.lower()}/Aether/Aether"
            entry = installers._desktop_entry(edition)
            self.assertIn("Name=Aether " + edition, entry)
            self.assertIn("Categories=Utility;\n", entry)
            self.assertIn(f"Exec={app}\n", entry)
            self.assertIn(f"Exec={app} --offline\n", entry)

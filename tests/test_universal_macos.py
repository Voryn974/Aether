"""Exercise the Intel-hosted Mac build on any platform with inert fixtures."""

import tempfile
import unittest
import zipfile
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import build, desktop_build
from scripts import universal_macos as mac


class MacBuildTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_arm_wheels_match_requirements_locks(self):
        for name, (url, digest) in mac.ARM_WHEELS.items():
            lockfile = "requirements-ocr.txt" if name == "tesserocr" else "build-requirements.txt"
            if name == "tesserocr" and not build.OCR:
                continue
            lock = (build.ROOT / lockfile).read_text("utf-8")
            self.assertTrue(url.startswith("https://files.pythonhosted.org/packages/"))
            self.assertTrue(url.endswith("_arm64.whl"))
            self.assertIn(f"{name}=={url.split('/')[-1].split('-')[1]}", lock)
            self.assertIn("--hash=sha256:" + digest, lock)

    def test_intel_only_python_fails_before_bootstrap(self):
        with patch.object(mac.subprocess, "run") as run:
            run.return_value.stdout = "x86_64"
            with self.assertRaisesRegex(ValueError, "Universal2"):
                mac.check_interpreter(Path(__file__))

    def test_offline_bootstrap_uses_only_edition_specific_wheels(self):
        args = SimpleNamespace(
            output=self.root / "app", wheels=self.root, archives=self.root, ui_only=False
        )
        for full, packages in [(False, ["psutil"]), (True, ["psutil", "tesserocr"])]:
            with (
                self.subTest(full=full),
                patch.object(build, "OCR", full),
                patch.object(build.platform, "system", return_value="Darwin"),
                patch.object(build.platform, "machine", return_value="x86_64"),
                patch.object(build.platform, "mac_ver", return_value=("15.0", (), "x86_64")),
                patch.object(build.sys, "version_info", (3, 12)),
                patch.object(build.venv, "EnvBuilder"),
                patch.object(build.subprocess, "run") as run,
                patch.object(build, "_archive") as archive,
                patch.object(mac, "check_interpreter") as check,
                patch.object(mac, "merge_wheel") as merge,
            ):
                build.bootstrap(args)
                check.assert_called_once()
                pip = run.call_args_list[0].args[0]
                self.assertIn("--require-hashes", pip)
                self.assertIn("--no-index", pip)
                self.assertEqual([call.args[1] for call in merge.call_args_list], packages)
                self.assertEqual(
                    [call.args for call in archive.call_args_list],
                    [(self.root, *mac.ARM_WHEELS[name], False) for name in packages],
                )

    def test_merge_only_matching_libraries_and_reject_mismatched_layouts(self):
        (self.root / "pyvenv.cfg").touch()
        site = self.root / "lib/python3.12/site-packages"
        wheel = self.root / "ocr.whl"
        libraries = ["tesserocr/ocr.so", "tesserocr/.dylibs/libocr.dylib"]
        with zipfile.ZipFile(wheel, "w") as archive:
            for name in libraries:
                (site / name).parent.mkdir(parents=True, exist_ok=True)
                (site / name).touch()
                archive.writestr(name, b"arm")
            archive.writestr("tesserocr/__init__.py", b"ignore")
        with patch.object(mac, "_merge_binary") as merge:
            mac.merge_wheel(self.root, "tesserocr", wheel)
            self.assertCountEqual(
                [call.args for call in merge.call_args_list],
                [(site / name, b"arm") for name in libraries],
            )
            self.assertFalse((site / "tesserocr/__init__.py").exists())
            merge.reset_mock()
            with zipfile.ZipFile(wheel, "a") as archive:
                archive.writestr("other.so", b"mismatch")
            with self.assertRaisesRegex(ValueError, "layouts"):
                mac.merge_wheel(self.root, "tesserocr", wheel)
            merge.assert_not_called()

    def test_intel_checks_arm_engines_without_running_them(self):
        contents = self.root / "Aether.app/Contents"
        libs = contents / "Frameworks"
        engines = [
            libs / "runtime/llama-server",
            libs / "runtime/libllama.dylib",
            libs / "diffusion/sd-cli",
        ]
        app = contents / "MacOS/Aether"
        helper = libs / "QtWebEngineProcess.app/Contents/MacOS/QtWebEngineProcess"
        desktop = [
            app,
            helper,
            libs / "QtCore.framework/Versions/A/QtCore",
            libs / "QtWebEngineCore.framework/Versions/A/QtWebEngineCore",
            libs / "psutil/psutil.so",
        ]
        for path in desktop + engines:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        with (
            patch.object(desktop_build.sys, "platform", "darwin"),
            patch.object(desktop_build, "os", SimpleNamespace(name="posix", environ={})),
            patch.object(desktop_build.platform, "machine", return_value="x86_64"),
            patch.object(mac, "_require_arches") as check,
            patch.object(mac.subprocess, "run") as run,
            patch.object(mac.subprocess, "Popen") as opened,
        ):
            opened.return_value.__enter__.return_value.wait.return_value = 0
            desktop_build.check_launch(self.root)
            self.assertEqual(
                dict(call.args for call in check.call_args_list),
                {**dict.fromkeys(desktop, mac.BOTH), **dict.fromkeys(engines, {"arm64"})},
            )
            commands = [call.args[0] for call in run.call_args_list]
            self.assertIn("--all-architectures", commands[0])
            self.assertEqual(opened.call_args.args[0], [str(app), "--offline", "--check"])
            self.assertFalse(any("--version" in cmd for cmd in commands))
            for engine in engines:
                self.assertIn(["/usr/bin/codesign", "--verify", "--strict", str(engine)], commands)
            helper.unlink()
            with self.assertRaisesRegex(ValueError, "QtWebEngineProcess"):
                mac.verify_application(contents, universal=True)

    @contextmanager
    def stalled_launch(self, report="", *, error=None, status=None):
        def sample(command, **kwargs):
            if command[0] != "/usr/bin/sample":
                return
            self.assertEqual(command[1:-1], ["314", "1", "50", "-file"])
            self.assertEqual(kwargs["timeout"], 90)
            if report:
                Path(command[-1]).write_text(report, "utf-8")
            if error:
                raise error

        with (
            tempfile.TemporaryDirectory(dir=self.root) as tmp,
            patch.object(desktop_build.sys, "platform", "darwin"),
            patch.object(mac.subprocess, "Popen") as opened,
            patch.object(mac.subprocess, "run", side_effect=sample) as run,
        ):
            desktop = opened.return_value.__enter__.return_value
            timeout = mac.subprocess.TimeoutExpired("Aether", 75)
            desktop.pid = 314
            desktop.wait.side_effect = [timeout, -9]
            desktop.poll.return_value = status
            yield SimpleNamespace(tmp=tmp, desktop=desktop, run=run, timeout=timeout)
            self.assertNotIn("AETHER_CHECK_INACTIVE", opened.call_args.kwargs["env"])

    def test_macos_only_retries_an_iconservices_focus_timeout(self):
        for symbol, wait, error in (
            ("ISIconManager sharedInstance", "xpc_connection_send_message_with_reply_sync", None),
            (
                "ISConcreteIcon generateImageWithDescriptor:",
                "__NSXPCCONNECTION_IS_WAITING_FOR_A_SYNCHRONOUS_REPLY__",
                mac.subprocess.TimeoutExpired("sample", 90),
            ),
        ):
            report = (
                "Call graph:\n20 Thread_123 com.apple.main-thread\n"
                "+ -[NSWindow becomeKeyWindow]  (in AppKit)\n"
                f"+ -[{symbol}]  (in IconServices)\n+ {wait}"
            )
            with self.subTest(symbol=symbol), self.stalled_launch(report, error=error) as test:
                env = {"AETHER_CHECK_INACTIVE": "1"}
                desktop_build._launch_desktop(self.root / "program", env, test.tmp)
                test.desktop.kill.assert_called_once_with()
                self.assertEqual(test.run.call_count, 2)
                retry = test.run.call_args
                self.assertEqual(
                    retry.args[0], [str(self.root / "program"), "--offline", "--check"]
                )
                self.assertTrue(retry.kwargs["check"])
                self.assertEqual(retry.kwargs["env"]["AETHER_CHECK_INACTIVE"], "1")

    def test_macos_preserves_launch_timeout_if_diagnostics_fail(self):
        for error in (OSError("sample unavailable"), mac.subprocess.TimeoutExpired("sample", 90)):
            with self.subTest(error=error), self.stalled_launch(error=error) as test:
                with self.assertRaises(mac.subprocess.TimeoutExpired) as caught:
                    desktop_build._launch_desktop(self.root / "program", {}, test.tmp)
                self.assertIs(caught.exception, test.timeout)
                test.desktop.kill.assert_called_once_with()
                test.run.assert_called_once()

    def test_macos_never_retries_an_unrelated_hang(self):
        main = "Thread_1 com.apple.main-thread\n"
        focus = "-[NSWindow becomeKeyWindow]\n"
        icons = "+[ISIconManager sharedInstance]  (in IconServices)\n"
        wait = "xpc_connection_send_message_with_reply_sync"
        for trace in (
            "SomeOtherError",
            main + focus + icons,
            main + icons + wait,
            main + focus + wait,
            main + icons + focus + wait,
            main + focus + "Binary Images: " + icons + wait,
            main + focus + "Thread_2\n" + icons + wait,
            main + focus + icons + "Thread_2\n" + wait,
            "Thread_2 background\n" + focus + icons + wait,
        ):
            with self.subTest(trace=trace), self.stalled_launch("Call graph: " + trace) as test:
                with self.assertRaises(mac.subprocess.TimeoutExpired) as caught:
                    desktop_build._launch_desktop(self.root / "program", {}, test.tmp)
                self.assertIs(caught.exception, test.timeout)
                test.desktop.kill.assert_called_once_with()
                test.run.assert_called_once()

    def test_macos_uses_real_exit_status_when_app_finishes_during_sampling(self):
        report = (
            "Call graph:\nThread_1 com.apple.main-thread\n-[NSWindow becomeKeyWindow]\n"
            "+[ISIconManager sharedInstance]  (in IconServices)\nxpc_connection_send_message_with_reply_sync"
        )
        for status in (0, 2):
            with self.subTest(status=status), self.stalled_launch(report, status=status) as test:
                if status == 0:
                    desktop_build._launch_desktop(self.root / "program", {}, test.tmp)
                else:
                    with self.assertRaises(mac.subprocess.CalledProcessError) as caught:
                        desktop_build._launch_desktop(self.root / "program", {}, test.tmp)
                    self.assertEqual(caught.exception.returncode, status)
                test.desktop.kill.assert_not_called()
                test.run.assert_called_once()

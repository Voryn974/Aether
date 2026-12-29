"""Windows runtime discovery, installer prompts and optional guest prerequisites."""

import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path, PureWindowsPath
from unittest.mock import patch

from aether import models
from aether import windows_runtime as runtime
from scripts import windows_sandbox as guest


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.system = self.root / "System32"
        self.system.mkdir()
        self.enterContext(patch.object(runtime, "_system_folder", return_value=self.system))
        self.enterContext(patch.object(sys, "platform", "win32"))

    def test_chat_does_not_need_image_specific_dlls(self):
        chat, image = self.root / "llama-server.exe", self.root / "sd-cli.exe"
        self.assertFalse(runtime.available(chat))
        for name in runtime.CHAT_DLLS:
            (self.system / name).touch()
        self.assertTrue(runtime.available(chat))
        self.assertFalse(runtime.available(image))
        for name in set(runtime.IMAGE_DLLS) - set(runtime.CHAT_DLLS):
            (self.root / name).touch()
        self.assertTrue(runtime.available(image))

    def test_missing_runtime_limits_only_the_dependent_bundled_engine(self):
        for folder, name in (("runtime", "llama-server"), ("diffusion", "sd-cli")):
            parent = self.root / folder
            parent.mkdir()
            binary = parent / (name + (".exe" if os.name == "nt" else ""))
            binary.touch()
            binary.chmod(0o700)
        for name in runtime.CHAT_DLLS:
            (self.system / name).touch()
        with (
            patch.object(sys, "frozen", True, create=True),
            patch.object(sys, "_MEIPASS", self.root, create=True),
            patch.object(models, "_tool_dirs", return_value=[]),
        ):
            missing = []
            self.assertIsNone(models._tool("sd-cli", missing_runtime=missing))
            self.assertIsNotNone(models._tool("llama-server", missing_runtime=missing))
            self.assertEqual(missing, ["sd-cli"])

    def test_non_windows_checks_do_not_touch_system_directory(self):
        with patch.object(sys, "platform", "linux"):
            self.assertTrue(runtime.available(self.root / "sd-cli"))
            runtime._system_folder.assert_not_called()

    def test_setup_warns_interactively_with_no_automatic_installer(self):
        script = (Path(__file__).resolve().parents[1] / "scripts" / "windows.iss").read_text()
        # Inno's preprocessor reads a line starting with a numeric Pascal
        # character literal as a directive, even inside [Code].
        self.assertFalse(
            any(
                line.lstrip().startswith("#13")
                for line in (Path(__file__).parents[1] / "scripts/windows.iss")
                .read_text("utf-8")
                .splitlines()
            )
        )
        for name in runtime.IMAGE_DLLS:
            self.assertIn("{sys}\\" + name, script)
        self.assertIn("if WizardSilent then Exit", script)
        self.assertIn("MB_DEFBUTTON2, IDNO", script)
        self.assertIn(
            "https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist", script
        )
        self.assertNotIn('Filename: "https://', script)


class SandboxRuntimeTests(unittest.TestCase):
    def test_dedicated_local_folder_only(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with self.assertRaises(ValueError):
            guest._redist_folder(folder)
        package = folder / "vc_redist.x64.exe"
        package.write_bytes(b"MZ")
        with self.assertRaises(ValueError):
            guest._redist_folder(folder)
        with package.open("r+b") as source:
            source.truncate(1 << 20)
        guest._redist_folder(folder)
        with package.open("r+b") as source:
            source.write(b"no")
        with self.assertRaises(ValueError):
            guest._redist_folder(folder)
        with package.open("r+b") as source:
            source.write(b"MZ")
        (folder / "private.txt").touch()
        with self.assertRaises(ValueError):
            guest._redist_folder(folder)

    def test_read_only_mapping_and_manual_setup_in_guest(self):
        app = PureWindowsPath("C:/Local tools/Aether")
        redist = PureWindowsPath("D:/R&D/prerequisite")
        models = PureWindowsPath("C:/Model library")
        for library, workload in [(None, "chat"), (models, "chat"), (models, "both")]:
            xml = guest._profile(app, library, 8192, workload, redist=redist)
            root = ET.fromstring(xml)
            self.assertEqual(root.findtext("Networking"), "Disable")
            last = root.findall("MappedFolders/MappedFolder")[-1]
            self.assertEqual(last.findtext("HostFolder"), str(redist))
            self.assertEqual(last.findtext("SandboxFolder"), r"C:\AetherRedist")
            self.assertEqual(last.findtext("ReadOnly"), "true")
            command = root.findtext("LogonCommand/Command")
            self.assertNotIn(str(redist), command)
            self.assertEqual(command.count("cmd.exe"), 1)
            self.assertIn("pause && ", command)
            self.assertIn(r"echo Run vc_redist.x64.exe", command)
            self.assertNotIn(r"C:\AetherRedist\vc_redist.x64.exe", command)
            self.assertTrue(command.endswith(guest._LAUNCH))
            self.assertEqual(
                command.count("copy "), {"both": 3, "chat": 2 if library else 0}[workload]
            )

"""The generator only writes XML. No test opens a Windows Sandbox window."""

import hashlib
import json
import os
import stat
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
from unittest.mock import patch

from scripts import windows_sandbox as wsb


class WindowsProfileTests(unittest.TestCase):
    def test_rejects_cloud_placeholders_without_reading_them(self):
        for attribute in (stat.FILE_ATTRIBUTE_OFFLINE, 0x40000, 0x400000):
            info = SimpleNamespace(st_mode=stat.S_IFREG, st_nlink=1, st_file_attributes=attribute)
            with (
                self.subTest(attribute=attribute),
                patch.object(Path, "lstat", return_value=info),
                self.assertRaises(ValueError),
            ):
                wsb._plain(Path("adapter.safetensors"))

    def test_profile_only_maps_distribution(self):
        app = PureWindowsPath("C:/Local tools/Aether")
        root = ET.fromstring(wsb._profile(app, None, 4096))
        self.assertEqual(root.tag, "Configuration")
        self.assertEqual(root.findtext("MemoryInMB"), "4096")
        for feature in (
            "Networking",
            "VGpu",
            "AudioInput",
            "VideoInput",
            "PrinterRedirection",
            "ClipboardRedirection",
        ):
            self.assertEqual(root.findtext(feature), "Disable")
        mappings = root.findall("MappedFolders/MappedFolder")
        self.assertEqual(len(mappings), 1)
        self.assertEqual(mappings[0].findtext("ReadOnly"), "true")
        self.assertEqual(mappings[0].findtext("HostFolder"), str(app))
        self.assertEqual(root.findtext("LogonCommand/Command"), wsb._LAUNCH)
        self.assertIn("--offline", wsb._LAUNCH)

    def test_command_is_independent_of_user_paths(self):
        app = PureWindowsPath("D:/R&D/Aether")
        library = PureWindowsPath("E:/Archive & sample/模型")
        root = ET.fromstring(wsb._profile(app, library, 8192))
        mappings = root.findall("MappedFolders/MappedFolder")
        self.assertEqual(
            [node.findtext("HostFolder") for node in mappings],
            [str(app), str(library / ".index"), str(library / "gguf")],
        )
        self.assertEqual(
            [node.findtext("SandboxFolder") for node in mappings],
            [r"C:\AetherApp", r"C:\AetherIndex", r"C:\AetherGGUF"],
        )
        self.assertTrue(all(node.findtext("ReadOnly") == "true" for node in mappings))
        command = root.findtext("LogonCommand/Command")
        self.assertEqual(command, wsb._COPY_AND_LAUNCH)
        self.assertTrue(command.endswith(wsb._LAUNCH))
        self.assertNotIn("R&D", command)
        self.assertNotIn("sample", command)
        self.assertIn(r"C:\AetherData\.index", command)
        self.assertIn(r"C:\AetherData\gguf", command)

    def test_rejects_host_aliases_and_broad_paths(self):
        for value in (
            "C:/",
            "relative/path",
            "C:relative",
            "//host/share/Aether",
            "//?/C:/Aether",
            "D:/%USERPROFILE%/Aether",
            "D:/safe/../Aether",
            "E:/file:stream",
            "D:/line\nfeed/Aether",
            "D:/trailing./Aether",
            "D:/nul.txt",
        ):
            with self.subTest(path=value), self.assertRaises(ValueError):
                wsb._windows_path(PureWindowsPath(value))

    def test_image_profiles_only_expose_selected_folders(self):
        app = PureWindowsPath("C:/Apps/Aether")
        models = PureWindowsPath("E:/Private models")
        for workload in ("image", "both"):
            tree = ET.fromstring(wsb._profile(app, models, 12288, workload))
            folders = tree.findall("MappedFolders/MappedFolder")
            actual = [f.findtext("HostFolder") for f in folders]
            self.assertIn(str(models / "checkpoints"), actual)
            self.assertIn(str(models / ".index"), actual)
            self.assertEqual(str(models / "gguf") in actual, workload == "both")
            self.assertTrue(all(f.findtext("ReadOnly") == "true" for f in folders))
            command = tree.findtext("LogonCommand/Command")
            self.assertNotIn(str(models), command)
            self.assertIn(r"C:\AetherImages\*.safetensors", command)
            self.assertTrue(command.endswith(wsb._LAUNCH))
            self.assertEqual(tree.findtext("Networking"), "Disable")
        with self.assertRaises(ValueError):
            wsb._profile(app, None, 8192, "image")
        with self.assertRaises(ValueError):
            wsb._profile(app, models, 8192, "unknown")

    def test_rejects_invalid_memory(self):
        for value in (0, 1500, 2**32, "8192", True):
            with self.subTest(memory=value), self.assertRaises(ValueError):
                wsb._profile(PureWindowsPath("C:/Aether"), None, value)

    def test_extra_mappings_are_explicit_read_only_and_commands_use_fixed_guest_paths(self):
        app = PureWindowsPath("C:/Apps/Aether")
        library = PureWindowsPath("D:/R&D/private models")
        for extras in ((), ("loras",), ("vae",), ("loras", "vae")):
            xml = ET.fromstring(wsb._profile(app, library, 12288, "image", extras))
            command = xml.findtext("LogonCommand/Command")
            self.assertNotIn("R&D", command)
            self.assertTrue(command.endswith(wsb._LAUNCH))
            mapped = xml.findall("MappedFolders/MappedFolder")
            self.assertTrue(all(entry.findtext("ReadOnly") == "true" for entry in mapped))
            hosts = [entry.findtext("HostFolder") for entry in mapped]
            for name, (guest, _) in wsb._EXTRAS.items():
                self.assertEqual(str(library / name) in hosts, name in extras)
                self.assertEqual(guest in command, name in extras)
        with self.assertRaises(ValueError):
            wsb._profile(app, library, 12288, "chat", ("vae",))
        with self.assertRaises(ValueError):
            wsb._profile(app, library, 12288, "both", ("outside",))


class WindowsInputsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = self.root / "Aether"
        self.runtime = self.app / "_internal" / "runtime"
        self.runtime.mkdir(parents=True)
        (self.app / "Aether.exe").write_bytes(b"MZ-app-fixture")
        (self.runtime / "llama-server.exe").write_bytes(b"MZ-runtime-fixture")
        self.library = self.root / "models"
        (self.library / ".index").mkdir(parents=True)
        (self.library / "gguf").mkdir()
        model = b"GGUF" + bytes(96)
        manifest = {
            "repo": "test/demo",
            "revision": "a" * 40,
            "file": "sample.gguf",
            "size": len(model),
            "sha256": hashlib.sha256(model).hexdigest(),
            "kind": "chat",
        }
        identifier = hashlib.sha256(json.dumps(list(manifest.values())).encode()).hexdigest()
        self.metadata = self.library / ".index" / f"{identifier}.json"
        self.metadata.write_text(json.dumps({**manifest, "license": "test"}), encoding="utf-8")
        self.model = self.library / "gguf" / f"sample-{identifier[:16]}.gguf"
        self.model.write_bytes(model)

    def test_expected_layout(self):
        wsb._application(self.app)
        self.assertEqual(wsb._library(self.library), (100, 100))

    def test_image_library_requires_consistent_manifests_and_weights(self):
        folder = self.library / "checkpoints"
        folder.mkdir()
        data = (2).to_bytes(8, "little") + b"{}" + bytes(24)
        item = {
            "repo": "test/image",
            "revision": "b" * 40,
            "file": "checkpoint.safetensors",
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "kind": "image",
        }
        identifier = hashlib.sha256(json.dumps(list(item.values())).encode()).hexdigest()
        index = self.library / ".index" / f"{identifier}.json"
        index.write_text(json.dumps({**item, "license": "test"}), encoding="utf-8")
        weight = folder / f"checkpoint-{identifier[:16]}.safetensors"
        weight.write_bytes(data)
        self.assertEqual(wsb._library(self.library, "image"), (len(data), len(data)))
        self.assertEqual(wsb._library(self.library, "both"), (100 + len(data), 100))
        weight.write_bytes(bytes(len(data)))
        self.assertEqual(wsb._library(self.library, "chat"), (100, 100))
        with self.assertRaises(ValueError):
            wsb._library(self.library, "both")
        weight.unlink()
        with self.assertRaises(ValueError):
            wsb._library(self.library, "image")

    def test_image_runtime_presence(self):
        with self.assertRaises(FileNotFoundError):
            wsb._application(self.app, "image")
        engine = self.app / "_internal" / "diffusion"
        engine.mkdir()
        (engine / "sd-cli.exe").write_bytes(b"MZ-sd-fixture")
        wsb._application(self.app, "both")

    def test_only_dedicated_checked_component_folders_are_mapped(self):
        adapter = self.library / "loras"
        decoder = self.library / "vae"
        adapter.mkdir()
        decoder.mkdir()
        with self.assertRaises(ValueError):
            wsb._image_extras(self.library)
        data = (2).to_bytes(8, "little") + b"{}" + bytes(32)
        (adapter / "drawing.safetensors").write_bytes(data)
        self.assertEqual(wsb._image_extras(self.library), {"loras": (len(data), len(data))})
        for name, value in [
            ("private.txt", data),
            ("vae-0123456789abcdef.safetensors", data),
            ("broken.safetensors", bytes(48)),
        ]:
            path = decoder / name
            path.write_bytes(value)
            with self.subTest(name=name), self.assertRaises(ValueError):
                wsb._image_extras(self.library)
            path.unlink()
        item = {
            "repo": "Example/vae",
            "revision": "a" * 40,
            "file": "decoder.safetensors",
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "kind": "image",
        }
        uid = hashlib.sha256(json.dumps(list(item.values())).encode()).hexdigest()
        metadata = self.library / ".index" / f"{uid}.json"
        metadata.write_text(json.dumps({**item, "license": "test"}), encoding="utf-8")
        with self.assertRaises(ValueError):
            wsb._image_extras(self.library)
        (decoder / f"decoder-{uid[:16]}.safetensors").write_bytes(data)
        self.assertEqual(
            wsb._image_extras(self.library),
            {"loras": (len(data), len(data)), "vae": (len(data), len(data))},
        )

    def test_explicit_hub_lora_tag_can_identify_an_adapter_with_a_nonstandard_name(self):
        folder = self.library / "loras"
        folder.mkdir()
        (self.library / "vae").mkdir()
        data = (2).to_bytes(8, "little") + b"{}" + bytes(32)
        item = {
            "repo": "Example/paint",
            "revision": "f" * 40,
            "file": "brush.safetensors",
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "kind": "lora",
        }
        uid = hashlib.sha256(json.dumps(list(item.values())).encode()).hexdigest()
        metadata = self.library / ".index" / f"{uid}.json"
        metadata.write_text(json.dumps({**item, "license": "test"}), encoding="utf-8")
        (folder / f"brush-{uid[:16]}.safetensors").write_bytes(data)
        self.assertEqual(wsb._image_extras(self.library), {"loras": (len(data), len(data))})

    def test_unrelated_files_refused(self):
        for directory, check, root in (
            (self.app, wsb._application, self.app),
            (self.model.parent, wsb._library, self.library),
            (self.metadata.parent, wsb._library, self.library),
        ):
            unrelated = directory / "private.txt"
            unrelated.touch()
            with self.subTest(path=directory), self.assertRaises(ValueError):
                check(root)
            unrelated.unlink()

    def test_runtime_required(self):
        (self.runtime / "llama-server.exe").write_bytes(b"invalid")
        with self.assertRaises(ValueError):
            wsb._application(self.app)

    def test_missing_and_damaged_gguf(self):
        for operation in (lambda: self.model.write_bytes(bytes(100)), self.model.unlink):
            operation()
            with self.assertRaises(ValueError):
                wsb._library(self.library)

    def test_invalid_library_manifest(self):
        original = json.loads(self.metadata.read_text(encoding="utf-8"))
        for change in ({"size": 41}, {"token": "unrelated"}, {"sha256": "bad"}):
            self.metadata.write_text(json.dumps({**original, **change}), encoding="utf-8")
            with self.subTest(change=change), self.assertRaises(ValueError):
                wsb._library(self.library)

    def test_refuses_reparse_points(self):
        with patch.object(Path, "lstat") as info, self.assertRaises(ValueError):
            info.return_value.st_file_attributes = stat.FILE_ATTRIBUTE_REPARSE_POINT
            wsb._plain(self.app)

    @unittest.skipUnless(os.name == "nt", "Windows drive checks")
    def test_generates_once_without_overwriting(self):
        profile = self.root / "Aether.wsb"
        wsb.generate(self.app, self.library, 4096, profile)
        self.assertEqual(ET.parse(profile).findtext("Networking"), "Disable")
        with self.assertRaises(FileExistsError):
            wsb.generate(self.app, self.library, 4096, profile)
        with self.assertRaises(ValueError):
            wsb.generate(self.app, self.library, 4096, self.app / "profile.wsb")

    @unittest.skipIf(os.name == "nt", "Use native test on Windows")
    def test_refuses_non_windows_generation(self):
        profile = self.root / "Aether.wsb"
        with self.assertRaisesRegex(ValueError, "Windows PC"):
            wsb.generate(self.app, self.library, 4096, profile)
        self.assertFalse(profile.exists())


if __name__ == "__main__":
    unittest.main()

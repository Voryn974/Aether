"""Exercise mocked native bindings. No real credentials, store access or user prompts."""

import ctypes as c
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from aether import credential_store as store
from aether.app import Workspace


class Credentials(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = Workspace(self.root / "models", data_root=self.root / "data")
        self.addCleanup(self.app.close)
        self.api = self.app.dispatch
        self.store = self.app.credentials
        self.values = {}

        def synthetic(action, account, secret):
            if action == "save":
                self.received = secret
                self.values[account] = secret.value
            if action == "load":
                return self.values.get(account)
            if action == "delete":
                self.values.pop(account, None)

        self.store._call = Mock(side_effect=synthetic)
        self.store.name = "Synthetic credentials"
        self.provider = "openai"
        self.value = "synthetic-store-value"
        self.enable()

    def enable(self):
        self.api("privacy", {"cloud": True})
        self.api("key", {"provider": self.provider, "key": self.value})

    def credential(self, action, provider="openai", **extra):
        return self.api(
            "credential",
            {
                "provider": provider,
                "confirm": action + ":" + provider,
                "operation": action,
                **extra,
            },
        )

    def test_storage_requires_separate_approval_for_each_operation(self):
        self.store._call.assert_not_called()
        for operation in ("save", "load", "delete"):
            for options in (
                {"confirm": False},
                {"confirm": "gemini"},
                {"profile": "other"},
                {"key": "value"},
            ):
                with self.assertRaises(ValueError):
                    self.credential(operation, **options)
            with self.assertRaises(ValueError):
                self.credential(operation, provider="ollama")
        self.store._call.assert_not_called()
        state = self.credential("save")
        self.assertNotIn(self.value, json.dumps(state))
        self.assertEqual(self.received.raw, bytes(len(self.value) + 1))
        self.assertEqual(list(self.values.values()), [self.value.encode()])
        self.api("clear", {})
        self.assertFalse(self.app.keys)
        with self.assertRaises(ValueError):
            self.credential("load")
        self.api("privacy", {"cloud": True})
        self.api("request-monitor", {})
        self.api("state", {})
        self.store._call.assert_called_once()
        self.assertFalse(self.app.keys)
        result = self.credential("load")
        self.assertEqual(result["keys"], ["openai"])
        self.assertEqual(self.app.keys[self.provider], self.value)
        self.assertNotIn(self.value, json.dumps(result))
        self.assertFalse(self.credential("delete")["keys"])
        self.assertFalse(self.values)
        for path in self.root.rglob("*"):
            if path.is_file():
                self.assertNotIn(self.value.encode(), path.read_bytes())

    def test_account_scoped_to_provider_and_profile(self):
        self.credential("save")
        self.api("key", {"provider": "openai", "key": ""})
        with self.assertRaises(RuntimeError):
            self.credential("load", provider="gemini")
        self.app.profile_id = "a" * 32
        with self.assertRaises(RuntimeError):
            self.credential("load")
        self.assertFalse(self.app.keys)
        self.app.profile_id = "default"
        self.credential("load")
        self.assertEqual(self.app.keys[self.provider], self.value)
        for forbidden in ("", None, "other", "A" * 32, "/user/thing"):
            with self.assertRaises(RuntimeError):
                self.store.perform("load", forbidden, "openai")

    def test_load_does_not_survive_session_lock(self):
        arrived, released = threading.Event(), threading.Event()
        errors = []

        def wait(*args):
            arrived.set()
            released.wait(3)
            return b"late-synthetic-value"

        def load():
            try:
                self.credential("load")
            except ValueError as exc:
                errors.append(str(exc))

        self.store._call.side_effect = wait
        thread = threading.Thread(target=load)
        thread.start()
        try:
            self.assertTrue(arrived.wait(2))
            self.api("lock", {"confirm": True})
            self.assertFalse(self.app.keys)
        finally:
            released.set()
            thread.join(4)
        self.assertFalse(thread.is_alive())
        self.assertIn("Session changed", errors[0])
        self.assertFalse(self.app.keys)
        with self.assertRaises(ValueError):
            self.credential("load")
        self.store._call.assert_called_once()

    def test_no_plaintext_fallback_or_backend_errors_in_ui(self):
        self.store._call.side_effect = OSError(self.value)
        with self.assertRaises(RuntimeError) as error:
            self.credential("save")
        self.assertNotIn(self.value, str(error.exception))
        self.store._call.side_effect = None
        for value in (None, b"\n", b"contains space", b"a" * 2049, bytes([255])):
            self.store._call.return_value = value
            with self.assertRaises(RuntimeError):
                self.credential("load")
        self.store._call = None
        with self.assertRaisesRegex(RuntimeError, "session key"):
            self.credential("save")
        self.assertEqual(self.app.keys["openai"], self.value)
        self.assertFalse(self.values)


class NativeBindings(unittest.TestCase):
    def test_windows_uses_only_generic_local_account_and_frees_buffer(self):
        api = Mock()
        blob = c.create_string_buffer(b"synthetic")
        received = []

        def read(account, kind, flags, pointer):
            item = pointer._obj._type_()
            item.CredentialBlobSize = len(blob.value)
            item.CredentialBlob = c.addressof(blob)
            received.append(item)
            c.cast(pointer, c.POINTER(type(pointer._obj)))[0] = c.pointer(item)
            return True

        api.CredReadW.side_effect = read
        with patch.object(c, "WinDLL", create=True, return_value=api) as load:
            store._windows("save", "example", blob)
            load.assert_called_once_with("advapi32.dll", winmode=0x800, use_last_error=True)
            item = api.CredWriteW.call_args.args[0]._obj
            self.assertEqual((item.Type, item.Persist, item.CredentialBlobSize), (1, 2, 9))
            self.assertEqual(store._windows("load", "example", None), blob.value)
            api.CredFree.assert_called_once()
            store._windows("delete", "example", None)
            api.CredDeleteW.assert_called_once_with("example", 1, 0)

    def test_keychain_finds_bytes_only_for_loading(self):
        security, core = Mock(), Mock()
        blob = c.create_string_buffer(b"synthetic")

        def find(*args):
            size, data, item = args[-3:]
            item._obj.value = 1
            if size is not None:
                size._obj.value = len(blob.value)
                data._obj.value = c.addressof(blob)
            return 0

        security.SecKeychainFindGenericPassword.side_effect = find
        security.SecKeychainItemModifyAttributesAndData.return_value = 0
        security.SecKeychainItemDelete.return_value = 0
        with patch.object(
            c, "CDLL", side_effect=lambda name: security if name.endswith("/Security") else core
        ):
            store._mac("save", "example", blob)
            self.assertIsNone(security.SecKeychainFindGenericPassword.call_args.args[-2])
            security.SecKeychainItemModifyAttributesAndData.assert_called_once()
            self.assertEqual(store._mac("load", "example", None), blob.value)
            security.SecKeychainItemFreeContent.assert_called_once()
            store._mac("delete", "example", None)
            security.SecKeychainItemDelete.assert_called_once()
            self.assertEqual(core.CFRelease.call_count, 3)
            security.SecKeychainFindGenericPassword.side_effect = None
            security.SecKeychainFindGenericPassword.return_value = -25300
            security.SecKeychainAddGenericPassword.return_value = 0
            store._mac("save", "example", blob)
            security.SecKeychainAddGenericPassword.assert_called_once()

    def test_secret_service_checks_schema_and_releases_secret(self):
        self.enterContext(
            patch.dict(store.os.environ, {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/example"})
        )
        api = Mock()
        blob = c.create_string_buffer(b"synthetic-value")
        api.secret_password_lookup_sync.return_value = c.addressof(blob)
        with (
            patch.object(c, "CDLL", return_value=api),
            patch.object(store, "_libsecret", return_value="simulated"),
        ):
            store._linux("save", "example", blob)
            self.assertEqual(api.secret_password_store_sync.call_args.args[-2].value, b"example")
            self.assertEqual(store._linux("load", "example", None), blob.value)
            api.secret_password_free.assert_called_once_with(c.addressof(blob))
            store._linux("delete", "example", None)
            api.secret_password_clear_sync.assert_called_once()
            self.assertEqual(api.secret_schema_unref.call_count, 3)
        with patch.object(c, "CDLL") as load, patch.object(store, "_libsecret", return_value=""):
            with self.assertRaises(RuntimeError):
                store._linux("load", "example", None)
            load.assert_not_called()

    def test_other_bus_routes_disable_linux_credentials(self):
        addresses = ("", "tcp:host=example", "unix:path=/example;tcp:host=example", "autolaunch:")
        for value in addresses:
            with (
                patch.dict(store.os.environ, {"DBUS_SESSION_BUS_ADDRESS": value}),
                patch.object(c, "CDLL") as load,
            ):
                with self.assertRaises(RuntimeError):
                    store._linux("load", "example", None)
                load.assert_not_called()

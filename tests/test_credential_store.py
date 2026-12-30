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


class CredentialCase(unittest.TestCase):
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


class Credentials(CredentialCase):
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


class KeptKeys(CredentialCase):
    """Keys the user keeps return after consent, and only for their own profile."""

    def setUp(self):
        super().setUp()
        call = self.store._call.side_effect

        def synthetic(action, account, secret):
            if action != "save" and account not in self.values:
                raise store.KeyNotSaved()
            return call(action, account, secret)

        self.store._call.side_effect = synthetic

    def connect(self):
        self.api("privacy", {"cloud": True})
        return self.api("credential-connect", {})

    def reopen(self, **options):
        app = Workspace(self.root / "models", data_root=self.root / "data", **options)
        self.addCleanup(app.close)
        app.credentials._call, app.credentials.name = self.store._call, self.store.name
        return app

    def test_kept_keys_return_after_every_reset_and_restart(self):
        self.credential("save")
        for reset in (
            lambda: self.api("clear", {}),
            lambda: self.api("privacy", {"cloud": False}),
            self.app.reset_permissions,
        ):
            reset()
            self.assertFalse(self.app.keys)
            with self.assertRaises(ValueError):
                self.api("credential-connect", {})
            result = self.connect()
            self.assertEqual(result, {"connected": ["OpenAI"], "failed": []})
            self.assertEqual(self.app.keys, {"openai": self.value})
        self.app.close()
        self.store._call.reset_mock()
        app = self.reopen()
        app.dispatch("state", {})
        self.store._call.assert_not_called()
        app.dispatch("privacy", {"cloud": True})
        self.store._call.assert_not_called()
        self.assertNotIn(self.value, json.dumps(app.dispatch("credential-connect", {})))
        self.assertEqual(app.keys, {"openai": self.value})

    def test_other_profiles_and_closed_sessions_get_nothing(self):
        self.credential("save")
        self.app.profile_id = "b" * 32
        self.api("clear", {})
        self.assertEqual(self.connect(), {"connected": [], "failed": []})
        for options in ({"offline": True}, {"isolated": True}):
            app = self.reopen(**options)
            self.store._call.reset_mock()
            with self.assertRaises(ValueError):
                app.dispatch("credential-connect", {})
            self.store._call.assert_not_called()

    def test_choice_is_device_wide_and_holds_no_key(self):
        self.credential("save")
        for value in ({}, {"keep": 1}, {"keep": True, "key": "x"}):
            with self.assertRaises(ValueError):
                self.api("key-keep", value)
        self.assertTrue(self.api("state", {})["keepKeys"])
        self.assertFalse(self.api("key-keep", {"keep": False})["keepKeys"])
        saved = self.root / "data" / "cloud-keys.json"
        self.assertEqual(json.loads(saved.read_text()), {"keep": False})
        self.api("clear", {})
        self.store._call.reset_mock()
        self.assertEqual(self.connect()["connected"], [])
        self.store._call.assert_not_called()
        self.assertFalse(self.reopen().dispatch("state", {})["keepKeys"])
        # An explicit load still works, and the saved copy was never removed.
        self.credential("load")
        self.assertEqual(self.app.keys["openai"], self.value)

    def test_one_refused_key_does_not_hide_the_others(self):
        self.credential("save")
        self.api("key", {"provider": "gemini", "key": "second-value"})
        self.credential("save", provider="gemini")
        self.api("clear", {})
        call = self.store._call.side_effect

        def refuse(action, account, secret):
            if account.endswith("/openai"):
                raise OSError(self.value)
            return call(action, account, secret)

        self.store._call.side_effect = refuse
        result = self.connect()
        self.assertEqual(result["failed"], ["OpenAI"])
        self.assertEqual(self.app.keys, {"gemini": "second-value"})
        self.assertNotIn(self.value, json.dumps(result))

    def test_late_store_reply_cannot_cross_a_reset_or_replace_a_new_key(self):
        self.credential("save")
        call = self.store._call.side_effect

        def lock():
            self.api("lock", {"confirm": True})

        def off_and_on():
            self.api("privacy", {"cloud": False})
            self.api("privacy", {"cloud": True})

        def newer():
            self.api("key", {"provider": "openai", "key": "newer-value"})

        for interrupt, expected in (
            (off_and_on, {}),
            (lambda: self.api("key-keep", {"keep": False}), {}),
            (newer, {"openai": "newer-value"}),
            (lock, {}),
        ):
            self.api("privacy", {"cloud": False})
            self.api("key-keep", {"keep": True})

            def interrupted(action, account, secret, interrupt=interrupt):
                if account.endswith("/openai"):
                    interrupt()
                return call(action, account, secret)

            self.store._call.side_effect = interrupted
            self.assertEqual(self.connect()["connected"], [])
            self.assertEqual(self.app.keys, expected)
            self.assertFalse(self.app._credential_busy)

    def test_unreadable_choice_counts_as_an_opt_out(self):
        self.credential("save")
        saved = self.root / "data" / "cloud-keys.json"
        self.api("key-keep", {"keep": False})
        for data in (b"", b'{"keep": fal', b'{"keep": true, "more": 1}', b"[]", b"\xff" * 80):
            saved.write_bytes(data)
            state = self.api("state", {})
            self.assertEqual((state["keepKeys"], state["keepKeysUnreadable"]), (False, True))
            self.api("clear", {})
            self.store._call.reset_mock()
            self.assertEqual(self.connect()["connected"], [])
            self.enable()
            with self.assertRaisesRegex(ValueError, "is off"):
                self.credential("keep")
            self.store._call.assert_not_called()
        if store.os.name == "posix":
            saved.write_text('{"keep":true}')
            saved.chmod(0o644)
            self.assertFalse(self.api("state", {})["keepKeys"])
        saved.unlink()
        state = self.api("state", {})
        self.assertEqual((state["keepKeys"], state["keepKeysUnreadable"]), (True, False))

    def test_opting_out_in_another_window_applies_here(self):
        self.credential("keep")
        self.assertTrue(self.values)
        self.reopen().dispatch("key-keep", {"keep": False})
        self.store._call.reset_mock()
        with self.assertRaisesRegex(ValueError, "is off"):
            self.credential("keep")
        self.api("clear", {})
        self.assertEqual(self.connect()["connected"], [])
        self.store._call.assert_not_called()
        self.enable()
        self.credential("save")  # A reviewed copy stays available.
        self.store._call.assert_called_once()

    def test_delete_during_a_store_request_disconnects_and_stays_deleted(self):
        self.credential("save")
        call = self.store._call.side_effect

        def interrupted(action, account, secret):
            if action == "load" and account.endswith("/openai"):
                with self.assertRaisesRegex(ValueError, "open credential request"):
                    self.credential("delete")
            return call(action, account, secret)

        def busy(action, account, secret):
            with self.assertRaisesRegex(ValueError, "open credential request"):
                self.credential("delete")
            self.assertFalse(self.app.keys)
            return call(action, account, secret)

        self.store._call.side_effect = busy
        with self.assertRaisesRegex(ValueError, "Session changed"):
            self.credential("save")
        self.assertFalse(self.app.keys)
        self.store._call.side_effect = interrupted
        self.assertEqual(self.connect()["connected"], [])
        self.assertFalse(self.app.keys)

    def test_delete_always_disconnects_the_key(self):
        # Never saved: nothing to delete, but the connected key must go.
        self.assertFalse(self.credential("delete")["keys"])
        self.assertFalse(self.credential("delete")["keys"])
        self.enable()
        self.store._call.side_effect = OSError(self.value)
        with self.assertRaises(RuntimeError):
            self.credential("delete")
        self.assertFalse(self.app.keys)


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
            api.CredReadW.side_effect = None
            api.CredReadW.return_value = api.CredDeleteW.return_value = False
            for code, expected in ((1168, store.KeyNotSaved), (5, RuntimeError)):
                with patch.object(c, "get_last_error", create=True, return_value=code):
                    for action in ("load", "delete"):
                        with self.assertRaises(RuntimeError) as error:
                            store._windows(action, "example", None)
                        self.assertEqual(
                            isinstance(error.exception, store.KeyNotSaved), code == 1168
                        )
                        self.assertIsInstance(error.exception, expected)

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
            for action in ("load", "delete"):
                with self.assertRaises(store.KeyNotSaved):
                    store._mac(action, "example", None)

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

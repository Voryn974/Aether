"""Cloud API key storage in the current OS account's credential service.

No subprocess, environment key, file or third-party keyring provider. Resolve
native functions only after the user has added, loaded or deleted a key, or has
turned on Cloud APIs with saved keys enabled.
"""

from __future__ import annotations

import ctypes as c
import os
import re
import sys
from pathlib import Path

from .genio import CLOUD_HOSTS
from .privacy import key_value
from .settings_store import PrivateSettings, _load, _location

_UNAVAILABLE = "The OS credential store is unavailable or locked. Use a session key instead."
_ABSENT = "No saved API key was found for this provider and profile."
_ERROR = "The OS credential store did not complete this operation."
_PROFILES = re.compile(r"(?:default|[0-9a-f]{32})")
_ACCOUNT = "Aether/cloud/v1/"
_PTR = c.c_void_p
_OUT = c.POINTER(_PTR)


class _StoreError(RuntimeError):
    """Only fixed explanations can reach the desktop."""


class KeyNotSaved(_StoreError):
    """The store answered and holds no key for this provider and profile."""

    def __init__(self):
        super().__init__(_ABSENT)


class KeySettings(PrivateSettings):
    """One device-wide choice, shared by both editions and every profile. Never a key."""

    name = "cloud-keys.json"
    defaults = {"keep": True}
    max_bytes = 64

    def validate(self, payload):
        if (
            not isinstance(payload, dict)
            or set(payload) != {"keep"}
            or type(payload["keep"]) is not bool
        ):
            raise ValueError("Choose whether to keep keys on this device.")
        return payload.copy()

    def choice(self):
        """The current choice, or None when a saved choice exists but cannot be read.

        read() would answer with the default and could undo an opt-out.
        """
        with self._lock:
            if self._root is None:
                return self._memory["keep"]
            try:
                with _location(self._root, self.name, create=False) as (path, folder):
                    saved = _load(path, folder, self.max_bytes, self.decode)
            except FileNotFoundError:
                saved = None
            except (OSError, ValueError, RecursionError):
                return None
            return self.defaults["keep"] if saved is None else saved["keep"]


def _function(library, name, result, *arguments):
    fn = getattr(library, name)
    fn.argtypes = list(arguments)
    fn.restype = result
    return fn


def _windows(action, account, secret):
    """Returns the secret for "load" and account names, never secrets, for "list"."""
    from ctypes import wintypes as w

    class Credential(c.Structure):
        _fields_ = [
            ("Flags", w.DWORD),
            ("Type", w.DWORD),
            ("TargetName", w.LPWSTR),
            ("Comment", w.LPWSTR),
            ("LastWritten", w.FILETIME),
            ("CredentialBlobSize", w.DWORD),
            ("CredentialBlob", _PTR),
            ("Persist", w.DWORD),
            ("AttributeCount", w.DWORD),
            ("Attributes", _PTR),
            ("TargetAlias", w.LPWSTR),
            ("UserName", w.LPWSTR),
        ]

    # LOAD_LIBRARY_SEARCH_SYSTEM32. Generic credentials stay in the local user account.
    dll = c.WinDLL("advapi32.dll", winmode=0x800, use_last_error=True)
    generic = 1
    ref = c.POINTER(Credential)
    if action == "save":
        write = _function(dll, "CredWriteW", w.BOOL, ref, w.DWORD)
        item = Credential(Type=generic, TargetName=account, UserName="Aether", Persist=2)
        item.CredentialBlob = c.addressof(secret)
        item.CredentialBlobSize = c.sizeof(secret) - 1
        ok = write(c.byref(item), 0)
    elif action == "delete":
        delete = _function(dll, "CredDeleteW", w.BOOL, w.LPCWSTR, w.DWORD, w.DWORD)
        ok = delete(account, generic, 0)
    elif action == "list":
        enumerate_ = _function(
            dll, "CredEnumerateW", w.BOOL, w.LPCWSTR, w.DWORD, w.LPDWORD, c.POINTER(c.POINTER(ref))
        )
        free = _function(dll, "CredFree", None, _PTR)
        count, rows = w.DWORD(), c.POINTER(ref)()
        ok = enumerate_(account + "*", 0, c.byref(count), c.byref(rows))
        if ok:
            try:
                found = (rows[index].contents for index in range(count.value))
                return [item.TargetName for item in found if item.Type == generic]
            finally:
                free(rows)
        if c.get_last_error() == 1168:
            return []
    else:
        read = _function(dll, "CredReadW", w.BOOL, w.LPCWSTR, w.DWORD, w.DWORD, c.POINTER(ref))
        free = _function(dll, "CredFree", None, _PTR)
        result = ref()
        ok = read(account, generic, 0, c.byref(result))
        if ok:
            try:
                item = result.contents
                if not item.CredentialBlob or not 1 <= item.CredentialBlobSize <= 2048:
                    raise _StoreError(_ERROR)
                return c.string_at(item.CredentialBlob, item.CredentialBlobSize)
            finally:
                free(result)
    if not ok:
        if c.get_last_error() == 1168:  # ERROR_NOT_FOUND
            raise KeyNotSaved()
        raise _StoreError(_ERROR)


def _mac(action, account, secret):
    root = "/System/Library/Frameworks/"
    api = c.CDLL(root + "Security.framework/Security")
    cf = c.CDLL(root + "CoreFoundation.framework/CoreFoundation")
    release = _function(cf, "CFRelease", None, _PTR)
    free = _function(api, "SecKeychainItemFreeContent", c.c_int, _PTR, _PTR)
    u = c.c_uint32
    base = (_PTR, u, c.c_char_p, u, c.c_char_p)
    find = _function(
        api, "SecKeychainFindGenericPassword", c.c_int, *base, c.POINTER(u), _OUT, _OUT
    )
    service = b"Aether cloud API key"
    query = (None, len(service), service, len(account), account.encode("ascii"))
    item, data, length = _PTR(), _PTR(), u()
    try:
        # Request password bytes only for a user-approved load.
        args = (c.byref(length), c.byref(data)) if action == "load" else (None, None)
        status = find(*query, *args, c.byref(item))
        if status == -25300:  # errSecItemNotFound
            if action != "save":
                raise KeyNotSaved()
            add = _function(api, "SecKeychainAddGenericPassword", c.c_int, *base, u, _PTR, _OUT)
            status = add(*query, c.sizeof(secret) - 1, secret, None)
        elif status == 0 and item.value:
            if action == "load":
                if not data.value or not 1 <= length.value <= 2048:
                    raise _StoreError(_ERROR)
                return c.string_at(data, length.value)
            if action == "exists":
                return True
            if action == "delete":
                status = _function(api, "SecKeychainItemDelete", c.c_int, _PTR)(item)
            else:
                update = _function(
                    api, "SecKeychainItemModifyAttributesAndData", c.c_int, _PTR, _PTR, u, _PTR
                )
                status = update(item, None, c.sizeof(secret) - 1, secret)
        else:
            raise _StoreError(_ERROR)
        if status:
            raise _StoreError(_ERROR)
    finally:
        if data.value:
            free(None, data)
        if item.value:
            release(item)


def _libsecret():
    """Only load a system installation, never a library from a working directory."""
    for directory in (
        "/usr/lib/x86_64-linux-gnu",
        "/usr/lib/aarch64-linux-gnu",
        "/usr/lib64",
        "/usr/lib",
    ):
        path = Path(directory, "libsecret-1.so.0")
        try:
            if not path.is_file():
                continue
            resolved = path.resolve(strict=True)
            if all(
                (info := part.stat()).st_uid == 0 and not info.st_mode & 0o022
                for part in (resolved, *resolved.parents)
            ):
                return str(resolved)
        except (OSError, RuntimeError):
            continue
    return ""


def _local_bus():
    # Do not opt into network, executable or fallback D-Bus addresses.
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
    return re.fullmatch(r"unix:(?:path=/|abstract=)[^;\s]{1,4096}", address) is not None


def _linux(action, account, secret):
    library = _libsecret()
    if not library or not _local_bus():
        raise _StoreError(_UNAVAILABLE)
    api = c.CDLL(library)
    text = c.c_char_p
    # libsecret variadic APIs use a NULL-terminated list of typed attributes.
    # Explicit C types are needed for both pointers and the schema's type enum.
    new = _function(api, "secret_schema_new", _PTR, text, c.c_int)
    unref = _function(api, "secret_schema_unref", None, _PTR)
    free = _function(api, "secret_password_free", None, _PTR)
    free_error = _function(api, "g_error_free", None, _PTR)
    schema = new(b"org.aether.desktop.CloudKey", 0, text(b"account"), c.c_int(0), _PTR())
    if not schema:
        raise _StoreError(_UNAVAILABLE)
    error = _PTR()
    value = None
    try:
        args = (None, c.byref(error), text(b"account"), text(account.encode("ascii")), _PTR())
        if action == "save":
            write = _function(
                api, "secret_password_store_sync", c.c_int, _PTR, text, text, _PTR, _PTR, _OUT
            )
            if not write(schema, None, b"Aether cloud API key", secret, *args) or error.value:
                raise _StoreError(_ERROR)
        elif action == "delete":
            clear = _function(api, "secret_password_clear_sync", c.c_int, _PTR, _PTR, _OUT)
            ok = clear(schema, *args)
            if error.value:
                raise _StoreError(_ERROR)
            if not ok:
                raise KeyNotSaved()
        elif action == "exists":
            # Matches attributes only. It neither unlocks the keyring nor loads a secret.
            search = _function(api, "secret_password_search_sync", _PTR, _PTR, c.c_int, _PTR, _OUT)
            rows = search(schema, 0, *args)
            if error.value:
                raise _StoreError(_ERROR)
            if not rows:
                raise KeyNotSaved()
            return True
        else:
            read = _function(api, "secret_password_lookup_sync", _PTR, _PTR, _PTR, _OUT)
            value = read(schema, *args)
            if error.value:
                raise _StoreError(_ERROR)
            if not value:
                raise KeyNotSaved()
            return c.string_at(value)
    finally:
        if error.value:
            free_error(error)
        if value:
            free(value)
        unref(schema)


class CredentialStore:
    """An account name is supplied by Workspace, never by the web renderer."""

    def __init__(self):
        self.name, self._call = "", None
        if sys.platform == "win32":
            self.name, self._call = "Windows Credential Manager", _windows
        elif sys.platform == "darwin":
            self.name, self._call = "macOS Keychain", _mac
        elif sys.platform == "linux" and _local_bus() and _libsecret():
            self.name, self._call = "Linux Secret Service", _linux

    def perform(self, action, profile, provider, key=None):
        if not self._call:
            raise _StoreError(_UNAVAILABLE)
        if (
            not isinstance(profile, str)
            or not _PROFILES.fullmatch(profile)
            or not isinstance(provider, str)
            or provider not in CLOUD_HOSTS
            or action not in ("load", "save", "delete")
        ):
            raise _StoreError(_ERROR)
        account = _ACCOUNT + profile + "/" + provider
        secret = (
            c.create_string_buffer(key_value(key).encode("ascii")) if action == "save" else None
        )
        try:
            data = self._call(action, account, secret)
            if action == "load":
                return key_value(data.decode("ascii"))
        except _StoreError:
            raise
        except Exception:
            # No native error description, path, secret or service reply returns to JS.
            raise _StoreError(_ERROR) from None
        finally:
            if secret is not None:
                c.memset(secret, 0, c.sizeof(secret))

    def saved(self, profiles):
        """List (profile, provider) pairs with a saved key. No secret is returned.

        Windows can list them all. Elsewhere, only the given profiles are checked.
        """
        if not self._call:
            return []
        if sys.platform == "win32":
            try:
                names = self._call("list", _ACCOUNT, None)
            except Exception:
                raise _StoreError(_ERROR) from None
            pairs = {tuple(name.removeprefix(_ACCOUNT).split("/", 1)) for name in names}
            return sorted(
                pair
                for pair in pairs
                if len(pair) == 2 and _PROFILES.fullmatch(pair[0]) and pair[1] in CLOUD_HOSTS
            )
        found = []
        for profile in profiles:
            for provider in CLOUD_HOSTS:
                try:
                    self._call("exists", _ACCOUNT + profile + "/" + provider, None)
                except KeyNotSaved:
                    pass
                except _StoreError:
                    raise
                except Exception:
                    raise _StoreError(_ERROR) from None
                else:
                    found.append((profile, provider))
        return found

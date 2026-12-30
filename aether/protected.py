"""Optional per-profile encrypted snapshots. No account or network is involved.

A profile is a single authenticated archive, replaced atomically for each edit.
Only validated application documents enter the snapshot. The ID and short
profile label are deliberately visible in the local profile chooser.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import stat
import threading
from copy import deepcopy
from pathlib import Path

from nacl import exceptions, pwhash
from nacl.secret import Aead

from .settings_store import _check_entry, _location, _write

_MAGIC = b"AETHER-PROFILE-1 "
_MAX = 64 << 20
_MAX_DOCS = 64
_MAX_HEADER = 224
_SUFFIX = ".aether"
_ID = re.compile("[0-9a-f]{32}")
_DOC = re.compile("[a-z][a-z0-9-]{0,60}\\.json")
_UNREADABLE = "Could not unlock this profile. Check the password and file."
_CANCEL = "The protected profile has been locked."
# Version 1 always uses libsodium Argon2id with these fixed costs. Never let
# a file or a remote input select the cost of a password operation.
_KDF = pwhash.argon2id
DEFAULT_OPTIONS = {"minutes": 15, "history": False, "days": 30}


def profile_options(data):
    if data is None:
        return DEFAULT_OPTIONS.copy()
    if (
        not isinstance(data, dict)
        or data.keys() != DEFAULT_OPTIONS.keys()
        or type(data["minutes"]) is not int
        or data["minutes"] not in (1, 5, 15, 30, 60)
        or type(data["history"]) is not bool
        or type(data["days"]) is not int
        or data["days"] not in (1, 7, 30, 90, 365, 0)
    ):
        raise ValueError("Choose the lock interval and how long to keep saved chats.")
    return data.copy()


def _password(value: str) -> bytes:
    if not isinstance(value, str) or not 12 <= len(value.strip()) <= 256 or len(value) > 256:
        raise ValueError("Use a password of 12 to 256 characters.")
    try:
        return value.encode("utf-8")
    except UnicodeError:
        raise ValueError("Enter a valid password.") from None


def _cipher(password, salt):
    return Aead(_KDF.kdf(Aead.KEY_SIZE, _password(password), salt, opslimit=3, memlimit=64 << 20))


def _label(value):
    if not isinstance(value, str) or not value.isprintable() or not 1 <= len(value.strip()) <= 32:
        raise ValueError("Use a short profile label of 1 to 32 visible characters.")
    return value.strip()


def _filename(uid):
    if not isinstance(uid, str) or not _ID.fullmatch(uid):
        raise ValueError("Choose an existing profile.")
    return uid + _SUFFIX


def _header(data: bytes, *, magic=_MAGIC):
    line, end, rest = data.partition(b"\n")
    if (
        not end
        or len(line) > _MAX_HEADER
        or not line.startswith(magic)
        or len(rest) < _KDF.SALTBYTES
    ):
        raise ValueError(_UNREADABLE)
    identity, name = line[len(magic) :].split(b" ", 1)
    uid = identity.decode("ascii")
    _filename(uid)
    return uid, _label(name.decode("utf-8")), rest[: _KDF.SALTBYTES], len(line) + 1 + _KDF.SALTBYTES


def _document_name(name):
    if not isinstance(name, str) or not _DOC.fullmatch(name):
        raise ValueError("Unknown profile data.")


def _encode(documents):
    if len(documents) > _MAX_DOCS:
        raise ValueError("Too many documents in this profile.")
    for name, doc in documents.items():
        _document_name(name)
        if not isinstance(doc, dict):
            raise ValueError("Invalid profile document.")
    data = json.dumps(documents, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode(
        "utf-8"
    )
    if len(data) > _MAX - 512:
        raise ValueError("The protected profile is full. Free some space or use another profile.")
    return data


def _load_file(path, folder=None, *, header=False, backup=False, limit=_MAX):
    def check(info):
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_size > limit
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError(_UNREADABLE)
        if not backup:
            _check_entry(info, limit=_MAX)

    orig = os.stat(path, dir_fd=folder, follow_symlinks=False)
    check(orig)
    flags = (
        os.O_RDONLY
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
    )
    with os.fdopen(os.open(path, flags, dir_fd=folder), "rb") as stream:
        opened = os.fstat(stream.fileno())
        check(opened)
        if not os.path.samestat(orig, opened):
            raise ValueError(_UNREADABLE)
        data = stream.read(_MAX_HEADER + 32 if header else limit + 1)
        if len(data) > limit:
            raise ValueError(_UNREADABLE)
        return data


def _new_archive(label, password, documents, *, magic=_MAGIC):
    """Use the same fixed-cost backup format with a distinct authenticated file type."""
    uid = secrets.token_hex(16)
    salt = secrets.token_bytes(_KDF.SALTBYTES)
    head = magic + uid.encode("ascii") + b" " + label.encode("utf-8") + b"\n" + salt
    cipher = _cipher(password, salt)
    return uid, head, cipher, head + cipher.encrypt(_encode(documents), aad=head)


def _unseal(data: bytes, password: str, *, magic=_MAGIC, object_pairs_hook=None):
    try:
        uid, label, salt, start = _header(data, magic=magic)
        cipher = _cipher(password, salt)
        plaintext = cipher.decrypt(data[start:], aad=data[:start])
        documents = json.loads(plaintext, object_pairs_hook=object_pairs_hook)
        if not isinstance(documents, dict):
            raise ValueError
        _encode(documents)
        return uid, label, data[:start], cipher, documents
    except (ValueError, TypeError, RecursionError, exceptions.CryptoError):
        raise ValueError(_UNREADABLE) from None


def _save_new(path, data):
    # Backups and project files never overwrite another file.
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags, 0o600)
    # Without a buffer, closing a file after a failed write cannot fail again
    # and skip the cleanup below.
    with os.fdopen(fd, "wb", buffering=0) as stream:
        created = os.fstat(fd)
        try:
            rest = memoryview(data)
            while rest:
                rest = rest[stream.write(rest) :]
            os.fsync(fd)
            stream.close()
        except BaseException:
            # Windows requires closing the handle before deleting a new file.
            # Never remove a different file moved into its place.
            try:
                stream.close()
                if os.path.samestat(created, path.lstat()):
                    path.unlink()
            except OSError:
                pass
            raise


class ProfileFolder:
    def __init__(self, root):
        self.parent = Path(root).absolute()
        self.root = self.parent / "profiles"

    def _folder(self, create=False):
        with _location(self.parent, "profiles", create=create):
            if create:
                self.root.mkdir(mode=0o700, exist_ok=True)
            _check_entry(self.root.lstat(), directory=True)

    def choices(self):
        try:
            self._folder()
        except FileNotFoundError:
            return []
        result = []
        for item in self.root.iterdir():
            if not _ID.fullmatch(item.stem) or item.suffix != _SUFFIX:
                continue
            try:
                with _location(self.root, item.name, create=False) as (path, folder):
                    uid, label, *_ = _header(_load_file(path, folder, header=True))
                    if uid != item.stem:
                        raise ValueError
                result.append({"id": uid, "label": label, "available": True})
            except (ValueError, OSError):
                result.append({"id": item.stem, "label": "Unreadable profile", "available": False})
        return sorted(result, key=lambda r: (r["label"].casefold(), r["id"]))

    def _lock(self, uid):
        from PySide6.QtCore import QLockFile

        _filename(uid)
        lock = QLockFile(str(self.root / (uid + ".lock")))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            if lock.error() != QLockFile.LockError.LockFailedError:
                raise ValueError("Could not open this profile. Check free space and file access.")
            raise ValueError("Close this profile in the other Aether window and try again.")
        return lock

    def create(self, label, password, documents=None):
        label = _label(label)
        if label.casefold() == "standard":
            raise ValueError("Standard is reserved for the unprotected workspace.")
        _password(password)
        self._folder(create=True)
        if any(item["label"].casefold() == label.casefold() for item in self.choices()):
            raise ValueError("Choose a different name for this profile.")
        docs = deepcopy(documents) if documents is not None else {}
        uid, head, cipher, sealed = _new_archive(label, password, docs)
        lock = self._lock(uid)
        try:
            # Move a complete file into place. An interrupted create or restore must
            # not leave a profile in the picker that cannot be opened.
            with _location(self.root, _filename(uid), create=False) as (path, folder):
                _write(path, folder, sealed)
            return ProtectedProfile(self, lock, uid, label, head, cipher, docs, sealed)
        except BaseException:
            lock.unlock()
            raise

    def unlock(self, uid, password):
        self._folder()
        lock = self._lock(uid)
        try:
            with _location(self.root, _filename(uid), create=False) as (path, folder):
                data = _load_file(path, folder)
            opened = _unseal(data, password)
            if opened[0] != uid:
                raise ValueError(_UNREADABLE)
            return ProtectedProfile(self, lock, *opened, data)
        except BaseException:
            lock.unlock()
            raise

    @staticmethod
    def _backup_documents(chosen: Path, password):
        if chosen.suffix.lower() != _SUFFIX or str(chosen).startswith(("//", "\\\\")):
            raise ValueError("Choose a local .aether backup.")
        try:
            documents = _unseal(_load_file(chosen, backup=True), password)[-1]
        except OSError:
            raise ValueError("Could not read the backup. Check file access.") from None
        except ValueError:
            raise ValueError("Check the backup file and its original password.") from None
        # Reject incompatible settings before creating a restored copy on disk.
        try:
            profile_options(documents.get("options.json"))
        except ValueError:
            raise ValueError("This backup has unsupported profile settings.") from None
        return documents

    def check_backup(self, chosen: Path, password):
        """Authenticate and inspect without retaining data or opening a workspace."""
        self._backup_documents(chosen, password)

    def restore(self, chosen: Path, label, password):
        documents = self._backup_documents(chosen, password)
        # A fresh ID, salt and file keep restore separate from the original
        # and prevent any OS keyring entries from following the backup.
        return self.create(label, password, documents)


class ProtectedProfile:
    def __init__(self, profiles, guard, uid, label, head, cipher, docs, sealed):
        self.uid = uid
        self.label = label
        self._profiles = profiles
        self._guard = guard
        self._head = head
        self._cipher = cipher
        self._docs = docs
        self._sealed = sealed
        self._lock = threading.RLock()

    def _require_open(self):
        if self._cipher is None:
            raise ValueError(_CANCEL)

    def read(self, name):
        _document_name(name)
        with self._lock:
            self._require_open()
            return deepcopy(self._docs.get(name))

    def write(self, name, document):
        self.write_many({name: document})

    def write_many(self, changes):
        """Commit related documents together, e.g. retention and pruned history."""
        with self._lock:
            self._require_open()
            docs = self._docs.copy()
            for name, document in changes.items():
                _document_name(name)
                if document is None:
                    docs.pop(name, None)
                else:
                    docs[name] = deepcopy(document)
            self._commit(docs, self._head, self._cipher)

    def change_password(self, old, new):
        with self._lock:
            self._require_open()
            _unseal(self._sealed, old)
            salt = secrets.token_bytes(_KDF.SALTBYTES)
            self._commit(self._docs, self._head[: -_KDF.SALTBYTES] + salt, _cipher(new, salt))

    def _commit(self, docs, head, cipher):
        sealed = head + cipher.encrypt(_encode(docs), aad=head)
        try:
            self._profiles._folder()
            with _location(self._profiles.root, _filename(self.uid), create=False) as (
                path,
                folder,
            ):
                if _load_file(path, folder) != self._sealed:
                    raise ValueError(
                        "The profile changed on disk. Lock and reopen it before editing."
                    )
                _write(path, folder, sealed)
        except OSError:
            raise ValueError("Could not save the protected profile. Check local storage.") from None
        self._docs, self._head, self._cipher, self._sealed = docs, head, cipher, sealed

    def backup(self, chosen: Path):
        if chosen.suffix.lower() != _SUFFIX or str(chosen).startswith(("//", "\\\\")):
            raise ValueError("Choose a local filename ending in .aether.")
        with self._lock:
            self._require_open()
            try:
                _save_new(chosen, self._sealed)
            except FileExistsError:
                raise ValueError("Choose a new filename. Backups are never overwritten.") from None
            except OSError:
                raise ValueError("Could not write the backup. Check the destination.") from None

    def close(self):
        with self._lock:
            if self._cipher is not None:
                self._docs.clear()
                self._sealed = b""
                self._cipher = None
                self._guard.unlock()

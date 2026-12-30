"""Atomic storage for small, schema-validated private preference files."""

from __future__ import annotations

import json
import os
import secrets
import stat
import threading
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path

_BINARY = getattr(os, "O_BINARY", 0)
_MAX_DOCUMENT = 15 << 20


def _check_entry(info: os.stat_result, *, directory=False, limit=_MAX_DOCUMENT):
    valid_type = stat.S_ISDIR if directory else stat.S_ISREG
    if (
        not valid_type(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or (not directory and (info.st_nlink != 1 or info.st_size > limit))
    ):
        raise ValueError
    if os.name == "posix":
        # Only the owner may write the directory or access the file.
        if info.st_uid != os.geteuid() or info.st_mode & (0o022 if directory else 0o077):
            raise ValueError


@contextmanager
def _location(root: Path, name: str, *, create: bool):
    if str(root).startswith(("//", "\\\\")):
        raise ValueError
    if create:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix":
        # Anchor every operation, including replace and cleanup, to one directory.
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            _check_entry(os.fstat(fd), directory=True)
            yield Path(name), fd
        finally:
            os.close(fd)
    else:
        _check_entry(root.lstat(), directory=True)
        yield root / name, None


def _load(path: Path, folder: int | None, max_bytes: int, decode) -> dict | None:
    try:
        info = os.stat(path, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return None
    _check_entry(info)
    flags = os.O_RDONLY | _BINARY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags, dir_fd=folder), "rb") as stream:
        actual = os.fstat(stream.fileno())
        _check_entry(actual)
        if not os.path.samestat(info, actual):
            raise ValueError
        data = stream.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError
    return decode(data)


def _write(path: Path, folder: int | None, data: bytes):
    temporary = path.with_name(f".{path.stem}-{secrets.token_hex(12)}.tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _BINARY
    descriptor = os.open(temporary, flags, 0o600, dir_fd=folder)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path, src_dir_fd=folder, dst_dir_fd=folder)
    except BaseException:
        os.unlink(temporary, dir_fd=folder)
        raise


class PrivateSettings:
    """One fixed settings document. Subclasses define defaults and a strict decoder."""

    name: str
    defaults: dict
    max_bytes: int
    label = "settings"

    def validate(self, payload):
        raise NotImplementedError

    def decode(self, data):
        return self.validate(json.loads(data.decode("ascii")))

    def __init__(self, root: Path | None = None):
        from .protected import ProtectedProfile

        self._protected = root if isinstance(root, ProtectedProfile) else None
        self._root = Path(root).absolute() if root is not None and not self._protected else None
        self._memory = deepcopy(self.defaults)
        self._lock = threading.Lock()

    @contextmanager
    def _exclusive(self):
        """Keep another running copy of Aether out between this change's read and save.

        Standard data can be open in two copies at once. Protected profiles already
        allow only one. Qt releases the lock of a copy that crashed.
        """
        if self._root is None:
            yield
            return
        from PySide6.QtCore import QLockFile

        try:
            with _location(self._root, self.name, create=True):
                lock = QLockFile(str(self._root / (Path(self.name).stem + ".lock")))
                locked = lock.tryLock(3000)
        except (OSError, ValueError):
            raise ValueError("Could not update local settings.") from None
        if not locked:
            if lock.error() == QLockFile.LockError.LockFailedError:
                raise ValueError(f"The {self.label} is busy in another Aether window. Try again.")
            # A full disk or a read-only folder also stops Clear, so say what to check.
            raise ValueError(
                f"Could not update the {self.label}. Nothing was changed. "
                "Check free disk space and folder access, then try again."
            )
        try:
            yield
        finally:
            lock.unlock()

    def read(self) -> dict:
        with self._lock:
            if self._protected is not None:
                data = self._protected.read(self.name)
                return deepcopy(self.defaults) if data is None else self.validate(data)
            if self._root is None:
                return deepcopy(self._memory)
            try:
                with _location(self._root, self.name, create=False) as (path, folder):
                    return _load(path, folder, self.max_bytes, self.decode) or deepcopy(
                        self.defaults
                    )
            except (OSError, ValueError, RecursionError):
                return deepcopy(self.defaults)

    def save(self, payload: dict) -> dict:
        with self._lock:
            return self._change(self.validate(payload))

    def reset(self) -> dict:
        with self._lock:
            return self._change(None)

    def _change(self, settings: dict | None) -> dict:
        result = settings or deepcopy(self.defaults)
        if self._protected is not None:
            if (
                settings is not None
                and len(json.dumps(settings, separators=(",", ":"), allow_nan=False))
                > self.max_bytes
            ):
                raise ValueError("Settings are too large.")
            self._protected.write(self.name, settings)
            return result
        if self._root is None:
            self._memory = deepcopy(result)
            return result

        try:
            with _location(self._root, self.name, create=settings is not None) as (path, folder):
                # Never replace or delete an unrecognized file at this location.
                existing = _load(path, folder, self.max_bytes, self.decode)
                if settings is not None:
                    data = json.dumps(settings, separators=(",", ":"), allow_nan=False).encode(
                        "ascii"
                    )
                    if len(data) > self.max_bytes:
                        raise ValueError("Settings are too large.")
                    _write(path, folder, data)
                elif existing is not None:
                    os.unlink(path, dir_fd=folder)
        except (OSError, ValueError, RecursionError) as exc:
            if settings is not None or not isinstance(exc, FileNotFoundError):
                raise ValueError("Could not update local settings.") from None
        return result

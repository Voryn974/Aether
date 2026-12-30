"""Private staging for approved Hub transfers. Nothing here authorizes a network call."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import stat
import time
from pathlib import Path

from .image_components import check_local_folder
from .model_files import UNAVAILABLE_ATTRIBUTES, change_time

RESUME_ERROR = (
    "The server could not resume this file. Saved bytes were kept. "
    "To start over, discard the partial download in Installed and review the full file."
)
_CHANGED = "Saved download changed. Refresh Model library and review it again."
_ID = re.compile("[0-9a-f]{64}")


class FileChanged(ValueError):
    """The file on disk was replaced or written while Aether was using it."""


class OperationCancelled(RuntimeError):
    """An explicit stop is recoverable even with every byte on disk."""

    def __init__(self):
        super().__init__("Operation cancelled.")


def check_response(response, offset: int, size: int):
    """Require exactly the approved suffix, including its starting byte and total."""

    def header(name):
        values = response.headers
        if hasattr(values, "get_all") and len(values.get_all(name) or []) > 1:
            raise ValueError("The server returned conflicting download headers.")
        return values.get(name)

    if (header("Content-Encoding") or "identity").lower() != "identity":
        raise ValueError("The server returned an encoded download.")
    span = header("Content-Range")
    if offset:
        if response.status != 206 or span != f"bytes {offset}-{size - 1}/{size}":
            raise ValueError(RESUME_ERROR)
    elif response.status != 200 or span is not None:
        raise ValueError("Expected a complete file from the model host.")
    length = header("Content-Length")
    if length is not None and length != str(size - offset):
        raise ValueError("Download length differs from the model metadata.")


def _regular(path: Path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or getattr(info, "st_file_attributes", 0) & UNAVAILABLE_ATTRIBUTES
    ):
        raise ValueError("Use regular private files without links in download storage.")
    return info


def _open(path: Path, *, writable=False, create=False):
    # Never truncate an existing file. Check the opened descriptor, not just its name.
    flags = os.O_RDWR | os.O_APPEND if writable else os.O_RDONLY
    for name in ("O_NOFOLLOW", "O_BINARY", "O_NONBLOCK"):
        flags |= getattr(os, name, 0)
    if create:
        flags |= os.O_CREAT | os.O_EXCL
    previous = None if create else _regular(path)
    if not create and previous is None:
        raise ValueError(_CHANGED)
    descriptor = os.open(path, flags, 0o600)
    try:
        opened = os.fstat(descriptor)
        current = _regular(path)
        if (
            not current
            or not os.path.samestat(opened, current)
            or (previous and not os.path.samestat(opened, previous))
        ):
            raise ValueError(_CHANGED)
        return os.fdopen(descriptor, "r+b" if writable else "rb")
    except Exception:
        os.close(descriptor)
        raise


def _lock(stream):
    """Only one writer per partial file, even if a second app shares the library."""
    try:
        if os.name == "nt":
            import msvcrt

            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise ValueError("Another process is using this partial download.") from None


class Partial:
    """A partial file and its local descriptor, named by the complete artifact identity."""

    def __init__(self, folder: Path, uid: str):
        if not isinstance(uid, str) or not _ID.fullmatch(uid):
            raise ValueError("Invalid download identifier.")
        check_local_folder(folder)
        self.data = folder / (uid + ".part")
        self.record = folder / (uid + ".json")

    @staticmethod
    def ids(folder):
        check_local_folder(folder)
        return sorted(
            {
                path.stem
                for path in folder.iterdir()
                if path.suffix in (".json", ".part") and _ID.fullmatch(path.stem)
            }
        )

    def received(self):
        meta = _regular(self.data)
        return meta.st_size if meta else 0

    def fields(self):
        with _open(self.record) as source:
            content = source.read(8193)
        if len(content) > 8192:
            raise ValueError(_CHANGED)
        try:
            fields = json.loads(content)
        except (ValueError, RecursionError):
            raise ValueError(_CHANGED) from None
        if not isinstance(fields, dict):
            raise ValueError(_CHANGED)
        return fields

    def discard(self, expected):
        """Also allow explicitly discarding an incomplete pair after a forced exit."""
        check_local_folder(self.data.parent)
        data = _regular(self.data)
        record = _regular(self.record)
        if type(expected) is not int or expected != (data.st_size if data else 0):
            raise ValueError(_CHANGED)
        if data:
            with _open(self.data, writable=True) as stream:
                _lock(stream)
                if os.fstat(stream.fileno()).st_size != expected:
                    raise ValueError(_CHANGED)
            self.unlink_data(data)
        if record and os.path.samestat(record, self.record.lstat()):
            self.record.unlink()

    def unlink_data(self, original):
        check_local_folder(self.data.parent)
        current = _regular(self.data)
        if current and os.path.samestat(current, original):
            self.data.unlink()

    @contextlib.contextmanager
    def writer(self, offset: int, size: int):
        """Keep only useful prefixes on interruption. A complete file needs verification."""
        if not offset and (_regular(self.record) or _regular(self.data)):
            raise ValueError("Review or discard the saved download in Installed first.")
        original = None
        try:
            with _open(self.data, writable=True, create=not offset) as stream:
                _lock(stream)
                opened = os.fstat(stream.fileno())
                if opened.st_size != offset:
                    raise ValueError(_CHANGED)
                original = opened
                yield stream
        except Exception as exc:
            if original:
                with contextlib.suppress(ValueError, OSError):
                    current = _regular(self.data)
                    if current and os.path.samestat(current, original):
                        # An unverified complete file can be checked again without
                        # retransmission. Never retain one that failed verification.
                        paused = isinstance(exc, OperationCancelled) and current.st_size == size
                        if not paused and not (8 < current.st_size < size):
                            self.unlink_data(original)
                            self.record.unlink(missing_ok=True)
            raise

    @contextlib.contextmanager
    def publishing(self, wait=0):
        """Keep another app sharing this library from undoing a publication in progress."""
        deadline = time.monotonic() + wait
        path = self.data.parent / "publish.lock"
        with contextlib.suppress(FileExistsError):
            _open(path, writable=True, create=True).close()
        with _open(path, writable=True) as stream:
            while True:
                try:
                    _lock(stream)
                    break
                except ValueError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.05)
            yield

    def reclaim(self, target: Path, size: int) -> bool:
        """Return a published file without an index record to its staging name."""
        check_local_folder(target.parent)
        published = target.lstat()
        staged = self.data.lstat() if os.path.lexists(self.data) else None
        if (
            not stat.S_ISREG(published.st_mode)
            or getattr(published, "st_file_attributes", 0) & UNAVAILABLE_ATTRIBUTES
            or published.st_size != size
        ):
            return False
        if staged:
            # POSIX publishes with a second link to the same file. Leave any other pair alone.
            if not os.path.samestat(staged, published) or published.st_nlink != 2:
                return False
            target.unlink()
        elif published.st_nlink != 1:
            return False
        else:
            # Both folders are in one private library. The staging name is free.
            os.rename(target, self.data)
        return True

    def verify(self, stream, expected_size, expected_hash, cancelled):
        """Read back the whole file, including any previously saved prefix."""
        stream.flush()
        os.fsync(stream.fileno())
        before = os.fstat(stream.fileno())
        digest = hashlib.sha256()
        stream.seek(0)
        while True:
            if cancelled():
                raise OperationCancelled()
            block = stream.read(4 * 1024**2)
            if not block:
                break
            digest.update(block)
        self.check_identity(before)
        if stream.tell() != expected_size or digest.hexdigest() != expected_hash:
            raise ValueError("Size or SHA-256 mismatch. The model was discarded.")
        return before

    def check_identity(self, original):
        check_local_folder(self.data.parent)
        current = _regular(self.data)
        if (
            not current
            or not os.path.samestat(original, current)
            or current.st_size != original.st_size
            or current.st_mtime_ns != original.st_mtime_ns
            or change_time(current) != change_time(original)
        ):
            raise FileChanged(_CHANGED)

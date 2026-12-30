"""Read and privately stage only the requested local SafeTensors image components."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .genio import MIB, GenerationError
from .image_family import inspect_file, standalone_sd
from .model_files import UNAVAILABLE_ATTRIBUTES, change_time, weights_name

_LIMIT = 2048 * MIB
_CHECKPOINT_LIMIT = 16 << 30
_INVALID = "Choose a standard LoRA or VAE SafeTensors file up to 2 GiB."
_INVALID_CHECKPOINT = "Choose a standalone SD 1.x, SD 2.x or SDXL .safetensors file up to 16 GiB."
_CHANGED = "An image component changed or is missing. Refresh the list and reselect it."
_BYTES = {"F16": 2, "BF16": 2, "F32": 4, "I64": 8, "I32": 4}
_LORA = re.compile(r"(.+?)(?:\.|_)lora(?:_linear_layer)?[_.](down|up|A|B)(?:\.default)?\.weight")


def _invalid(category):
    return _INVALID_CHECKPOINT if category == "checkpoints" else _INVALID


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _header(data: bytes, payload_size: int, category: str):
    """Bound tensor dimensions, byte ranges and supported adapter/decoder layouts."""
    try:
        records = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
        if not isinstance(records, dict) or not 1 <= len(records) <= 16384:
            raise ValueError
        metadata = records.pop("__metadata__", {})
        if not isinstance(metadata, dict) or any(not isinstance(v, str) for v in metadata.values()):
            raise ValueError
        ranges, down, up, decoder = [], {}, {}, set()
        for name, meta in records.items():
            if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,512}", name) or not isinstance(meta, dict):
                raise ValueError
            dtype, shape = meta["dtype"], meta["shape"]
            start, end = meta["data_offsets"]
            if (
                not isinstance(shape, list)
                or len(shape) > 4
                or any(type(n) is not int or not 1 <= n <= 65536 for n in shape)
                or type(start) is not int
                or type(end) is not int
                or end - start != math.prod(shape) * _BYTES[dtype]
            ):
                raise ValueError
            ranges.append((start, end))
            if category == "loras" and (match := _LORA.fullmatch(name)):
                if len(shape) not in (2, 4) or dtype.startswith("I"):
                    raise ValueError
                if match[2] in ("A", "down"):
                    down[match[1]] = shape[0]
                else:
                    up[match[1]] = shape[1]
            if category == "vae" and len(shape) == 4 and not dtype.startswith("I"):
                if name.endswith("decoder.conv_in.weight") and shape[1] == 4:
                    decoder.add("in")
                if name.endswith("decoder.conv_out.weight") and shape[0] == 3:
                    decoder.add("out")
        offset = 0
        for start, end in sorted(ranges):
            if start != offset:
                raise ValueError
            offset = end
        if offset != payload_size:
            raise ValueError
    except (KeyError, TypeError, ValueError, RecursionError):
        raise GenerationError(_invalid(category)) from None
    if category == "checkpoints":
        records["__metadata__"] = metadata
        if not standalone_sd(records):
            raise GenerationError(
                "Choose a complete SD 1.x, SD 2.x or SDXL checkpoint with its text encoder and VAE. "
                "Import LoRAs and VAEs separately in Studio."
            )
    if category == "loras" and (not down or down != up):
        raise GenerationError("Choose a standard LoRA with matching up and down weights.")
    if category == "vae" and decoder != {"in", "out"}:
        raise GenerationError("Choose a standalone SD 1.5 or SDXL VAE with a 4-channel decoder.")


def _stamp(info, category):
    limit = _CHECKPOINT_LIMIT if category == "checkpoints" else _LIMIT
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or getattr(info, "st_file_attributes", 0) & UNAVAILABLE_ATTRIBUTES
        or not 8 < info.st_size <= limit
    ):
        raise GenerationError(_invalid(category))
    return info.st_dev, info.st_ino, info.st_mtime_ns, change_time(info), info.st_size


def _local_file(path: Path, category: str) -> None:
    """Native file picker and model library both require ordinary local files."""
    if (
        not isinstance(path, Path)
        or not path.is_absolute()
        or str(path).startswith(("//", "\\\\"))
        or ".." in path.parts
        or not weights_name(path.name)
    ):
        raise GenerationError(_invalid(category))
    check_local_folder(path.parent)


def check_local_folder(folder: Path) -> None:
    if not folder.is_absolute() or str(folder).startswith(("//", "\\\\")) or ".." in folder.parts:
        raise GenerationError("Choose a folder on a local drive.")
    if os.name == "nt":
        from ctypes import windll

        if windll.kernel32.GetDriveTypeW(folder.anchor) not in (2, 3, 6):
            raise GenerationError("Choose a file on a local drive.")
    for parent in (*reversed(folder.parents), folder):
        info = parent.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & UNAVAILABLE_ATTRIBUTES
        ):
            raise GenerationError("Choose a local model folder without linked directories.")


def publish_new(staged: Path, target: Path) -> None:
    """Publish a complete private temporary file without replacing any existing entry."""
    check_local_folder(target.parent)
    if os.name == "nt":
        os.rename(staged, target)
    else:
        # POSIX rename replaces its destination. The caller's temporary directory
        # removes the staging name, leaving the library with a single file.
        os.link(staged, target, follow_symlinks=False)


@dataclass(frozen=True)
class Component:
    category: str
    path: Path
    stamp: tuple
    id: str
    digest: str = ""
    # Known from the publisher's repository when the weights do not say.
    source_family: str = ""

    @property
    def size(self):
        return self.stamp[-1]

    @property
    def family(self):
        family = inspect_file(self.path)
        return self.source_family if family == "unknown" and self.source_family else family

    @classmethod
    def inspect(cls, category: str, path: Path, model_id="", digest="", source_family=""):
        if category not in ("loras", "vae", "checkpoints"):
            raise GenerationError("Choose a checkpoint, LoRA or VAE.")
        _local_file(path, category)
        stamp = _stamp(path.lstat(), category)
        if not model_id:
            # Discovery is cheap even with many large adapters. A different file
            # version gets a different ID. Only Hub entries have a publisher hash.
            identity = json.dumps((category, path.name, stamp)).encode()
            model_id = hashlib.sha256(identity).hexdigest()
        return cls(category, path, stamp, model_id, digest, source_family)

    def describe(self):
        return {
            "id": self.id,
            "label": self.path.name,
            "source": "library" if self.digest else "folder",
            "family": self.family,
        }

    def publish(self, target: Path) -> None:
        """A crash while copying must never expose a partial adapter to either engine."""
        _local_file(target, self.category)
        if os.path.lexists(target):
            raise FileExistsError
        with tempfile.TemporaryDirectory(prefix=".aether-import-", dir=target.parent) as folder:
            staged = Path(folder) / "weights.part"
            self.copy(staged)
            publish_new(staged, target)

    def copy(self, destination: Path, cancelled=lambda: False, progress=None) -> str:
        """Exclusive private copy, returning the digest of the bytes read."""
        _local_file(self.path, self.category)
        size = self.size
        if shutil.disk_usage(destination.parent).free < size + 256 * MIB:
            raise GenerationError("Free additional disk space for the selected image components.")
        if _stamp(self.path.lstat(), self.category) != self.stamp:
            raise GenerationError(_CHANGED)
        binary = getattr(os, "O_BINARY", 0)
        flags = os.O_RDONLY | binary | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(self.path, flags), "rb") as source:
            if _stamp(os.fstat(source.fileno()), self.category) != self.stamp:
                raise GenerationError(_CHANGED)
            prefix = source.read(8)
            length = int.from_bytes(prefix, "little")
            if not 0 < length <= min(8 * MIB, size - 8):
                raise GenerationError(_invalid(self.category))
            header = source.read(length)
            if header[:1] != b"{" or len(header) != length:
                raise GenerationError(_invalid(self.category))
            remaining = size - 8 - length
            _header(header, remaining, self.category)
            digest = hashlib.sha256(prefix + header)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | binary
            fd = os.open(destination, flags, 0o600)
            try:
                with os.fdopen(fd, "wb") as output:
                    output.write(prefix)
                    output.write(header)
                    percent = -1
                    while remaining:
                        if cancelled():
                            raise GenerationError("Operation stopped.")
                        block = source.read(min(4 * MIB, remaining))
                        if not block:
                            raise GenerationError(_CHANGED)
                        remaining -= len(block)
                        output.write(block)
                        digest.update(block)
                        if progress and (current := (size - remaining) * 100 // size) > percent:
                            progress(size - remaining, size)
                            percent = current
                    if (
                        _stamp(os.fstat(source.fileno()), self.category) != self.stamp
                        or _stamp(self.path.lstat(), self.category) != self.stamp
                    ):
                        raise GenerationError(_CHANGED)
                    if self.digest and digest.hexdigest() != self.digest:
                        raise GenerationError(
                            "Image component checksum mismatch. Download it again."
                        )
            except Exception:
                destination.unlink(missing_ok=True)
                raise
        return digest.hexdigest()

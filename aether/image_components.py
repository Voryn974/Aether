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
from .model_files import UNAVAILABLE_ATTRIBUTES, weights_name

_LIMIT = 2048 * MIB
_INVALID = "Choose a standard LoRA or VAE SafeTensors file up to 2 GiB."
_CHANGED = "An image component changed or is missing. Refresh the list and reselect it."
_BYTES = {"F16": 2, "BF16": 2, "F32": 4, "I64": 8, "I32": 4}
_LORA = re.compile(r"(.+?)(?:\.|_)lora(?:_linear_layer)?[_.](down|up|A|B)(?:\.default)?\.weight")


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
        raise GenerationError(_INVALID) from None
    if category == "loras" and (not down or down != up):
        raise GenerationError("Choose a standard LoRA with matching up and down weights.")
    if category == "vae" and decoder != {"in", "out"}:
        raise GenerationError("Choose a standalone SD 1.5 or SDXL VAE with a 4-channel decoder.")


def _stamp(info):
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or getattr(info, "st_file_attributes", 0) & UNAVAILABLE_ATTRIBUTES
        or not 8 < info.st_size <= _LIMIT
    ):
        raise GenerationError(_INVALID)
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size


def _local_file(path: Path) -> None:
    """Native file picker and model library both require ordinary local files."""
    if (
        not isinstance(path, Path)
        or not path.is_absolute()
        or str(path).startswith(("//", "\\\\"))
        or ".." in path.parts
        or not weights_name(path.name)
    ):
        raise GenerationError(_INVALID)
    if os.name == "nt":
        from ctypes import windll

        if windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
            raise GenerationError("Choose a file on a local drive.")
    for parent in reversed(path.parents):
        info = parent.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & UNAVAILABLE_ATTRIBUTES
        ):
            raise GenerationError("Choose a local model folder without linked directories.")


@dataclass(frozen=True)
class Component:
    category: str
    path: Path
    stamp: tuple
    id: str
    digest: str = ""

    @classmethod
    def inspect(cls, category: str, path: Path, model_id="", digest=""):
        if category not in ("loras", "vae"):
            raise GenerationError("Choose a LoRA or VAE.")
        _local_file(path)
        stamp = _stamp(path.lstat())
        if not model_id:
            # Discovery is cheap even with many large adapters. A different file
            # version gets a different ID. Only Hub entries have a publisher hash.
            identity = json.dumps((category, path.name, stamp)).encode()
            model_id = hashlib.sha256(identity).hexdigest()
        return cls(category, path, stamp, model_id, digest)

    def describe(self):
        from .image_family import inspect_file

        return {
            "id": self.id,
            "label": self.path.name,
            "source": "library" if self.digest else "folder",
            "family": inspect_file(self.path),
        }

    def publish(self, target: Path) -> None:
        """A crash while copying must never expose a partial adapter to either engine."""
        _local_file(target)
        if os.path.lexists(target):
            raise FileExistsError
        with tempfile.TemporaryDirectory(prefix=".aether-import-", dir=target.parent) as folder:
            staged = Path(folder) / "weights.part"
            self.copy(staged)
            # Only publish complete bytes. A duplicate created during the copy
            # also wins. POSIX rename replaces an existing destination, so use
            # a same-volume link there and remove the staged name on exit.
            if os.name == "nt":
                os.rename(staged, target)
            else:
                os.link(staged, target, follow_symlinks=False)

    def copy(self, destination: Path, cancelled=lambda: False):
        """Exclusive private copy. Only pass the staged bytes to the native engine."""
        _local_file(self.path)
        size = self.stamp[-1]
        if shutil.disk_usage(destination.parent).free < size + 256 * MIB:
            raise GenerationError("Free additional disk space for the selected image components.")
        if _stamp(self.path.lstat()) != self.stamp:
            raise GenerationError(_CHANGED)
        binary = getattr(os, "O_BINARY", 0)
        flags = os.O_RDONLY | binary | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(self.path, flags), "rb") as source:
            if _stamp(os.fstat(source.fileno())) != self.stamp:
                raise GenerationError(_CHANGED)
            prefix = source.read(8)
            length = int.from_bytes(prefix, "little")
            if not 0 < length <= min(8 * MIB, size - 8):
                raise GenerationError(_INVALID)
            header = source.read(length)
            if header[:1] != b"{" or len(header) != length:
                raise GenerationError(_INVALID)
            remaining = size - 8 - length
            _header(header, remaining, self.category)
            digest = hashlib.sha256(prefix + header)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | binary
            fd = os.open(destination, flags, 0o600)
            try:
                with os.fdopen(fd, "wb") as output:
                    output.write(prefix)
                    output.write(header)
                    while remaining:
                        if cancelled():
                            raise GenerationError("Generation stopped.")
                        block = source.read(min(4 * MIB, remaining))
                        if not block:
                            raise GenerationError(_CHANGED)
                        remaining -= len(block)
                        output.write(block)
                        digest.update(block)
                    if _stamp(os.fstat(source.fileno())) != self.stamp:
                        raise GenerationError(_CHANGED)
                    if self.digest and digest.hexdigest() != self.digest:
                        raise GenerationError(
                            "Image component checksum mismatch. Download it again."
                        )
            except Exception:
                destination.unlink(missing_ok=True)
                raise

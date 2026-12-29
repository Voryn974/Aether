"""Check local prerequisites for the two Windows engines without loading DLLs."""

import ctypes
import sys
from pathlib import Path

CHAT_DLLS = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")
IMAGE_DLLS = CHAT_DLLS + ("msvcp140_codecvt_ids.dll", "vcomp140.dll")


def _system_folder() -> Path | None:
    # Use the actual system directory, not an arbitrary PATH entry.
    folder = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetSystemDirectoryW(folder, len(folder))
    return Path(folder.value) if 0 < length < len(folder) else None


def available(program: Path) -> bool:
    """Check only bundled native engines, leaving user-managed tools unchanged."""
    if sys.platform != "win32":
        return True
    folder = _system_folder()
    libraries = IMAGE_DLLS if program.stem.lower() == "sd-cli" else CHAT_DLLS
    return all(
        (program.parent / name).is_file() or (folder is not None and (folder / name).is_file())
        for name in libraries
    )

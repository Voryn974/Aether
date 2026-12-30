"""Portable filenames and model routing shared by the desktop and Windows helper."""

from __future__ import annotations

import os
import re
import stat

UNAVAILABLE_ATTRIBUTES = (
    stat.FILE_ATTRIBUTE_REPARSE_POINT
    | stat.FILE_ATTRIBUTE_OFFLINE
    | 0x40000  # Windows recall on open
    | 0x400000  # Windows recall on data access
)

COMFY_FOLDERS = (
    "checkpoints",
    "diffusion_models",
    "vae",
    "text_encoders",
    "clip_vision",
    "loras",
    "controlnet",
)
# A downloaded filename contains an ID suffix. Never silently treat an orphaned
# or damaged library entry as a manually added, unverified component.
MANAGED_NAME = re.compile(r"-[0-9a-f]{16}\.safetensors\Z", re.I)
# Reserved source in the private index. A Hub repository always has an owner/name.
LOCAL_SOURCE = "local"
_COMPONENT = re.compile(r"(?:^|[-._+])(loras?|vae)(?=[-._+]|$)", re.I)


def change_time(info: os.stat_result) -> int:
    """A change marker that compares equal for an open file and its path.

    On Windows os.fstat reports the last change here while os.lstat reports the
    creation time, so an untouched file looks modified. Callers there rely on
    the file identity, size, modification time and contents.
    """
    return 0 if os.name == "nt" else info.st_ctime_ns


def weights_name(name) -> bool:
    """A portable SafeTensors basename. Never interpret folders or drive aliases."""
    return (
        isinstance(name, str)
        and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.+ ()-]{0,180}\.safetensors", name) is not None
        and ".." not in name
        and not re.match(r"(?i)(?:con|prn|aux|nul|com[0-9]|lpt[0-9]) *\.", name)
    )


def local_checkpoint(repo: str, revision: str, filename: str, kind: str) -> bool:
    """Local records contain only a basename and never claim a Hub revision."""
    return (
        repo == LOCAL_SOURCE
        and revision == ""
        and kind == "image"
        and weights_name(filename)
        and not re.search(r"-\d+-of-\d+\.", filename, re.I)
    )


def local_checkpoint_name(filename: str, identifier: str) -> str:
    # Preserve the original basename in the UI, keep engine filenames portable.
    stem = re.sub(r"[ ()]", "_", filename.rsplit(".", 1)[0][:100])
    return f"{stem}-{identifier[:16]}.safetensors"


def safetensors_category(repo: str, filename: str, kind: str) -> str:
    """Classify Hub artifacts conservatively. Format and integrity checks are separate."""
    if repo == LOCAL_SOURCE and kind == "image":
        return "checkpoints"
    if kind == "lora":
        return "loras" if "/" not in filename else "unclassified"
    parts = filename.lower().split("/")
    folder = parts[-2] if len(parts) > 1 else ""
    base = parts[-1]
    if repo.lower() == "google-t5/t5-base" and filename == "model.safetensors":
        return "text_encoders"
    if folder in COMFY_FOLDERS:
        return folder
    if folder == "lora":
        return "loras"
    if kind in ("image", "other"):
        # E.g. pytorch_lora_weights, sdxl.vae or a standalone VAE repository
        # containing only diffusion_pytorch_model.safetensors.
        owner_name = repo.lower().split("/")[-1]
        match = _COMPONENT.search(base) or _COMPONENT.search(owner_name)
        if match:
            return "vae" if match[1] == "vae" else "loras"
    if kind in ("image", "video", "audio") and folder in ("", "all_in_one"):
        return "checkpoints"
    return "unclassified"

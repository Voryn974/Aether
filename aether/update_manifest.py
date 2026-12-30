"""The signed description of one release. No network or file access here.

A release carries `Aether-<version>-UPDATE.json`. It wraps the exact signed
bytes, so nothing is parsed before its Ed25519 signature has been checked.
"""

from __future__ import annotations

import base64
import binascii
import json
import re

from nacl.exceptions import CryptoError
from nacl.signing import VerifyKey

# Separates these signatures from any other use of the same key.
CONTEXT = b"Aether update manifest v1\n"
MAX_ENVELOPE = 256 * 1024
MAX_PACKAGE = 1 << 30
EDITIONS = ("Base", "Full")
# The first file with a listed suffix is used, so either Mac build can ship.
PACKAGES = {
    "windows": ("Windows-x64-Setup.exe",),
    "macos": ("macOS-universal2.dmg", "macOS-arm64.dmg"),
    "deb": ("Linux-x86_64.deb",),
    "portable": ("Linux-x86_64.tar.xz",),
}
_LABEL = re.compile(
    r"(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})(?:-rc\.([1-9]\d{0,3}))?", re.ASCII
)


class UpdateError(ValueError):
    """Only fixed, safe explanations may reach the user."""


_UNTRUSTED = "The update’s signature could not be verified. Nothing was downloaded or installed."


def parse_version(label) -> tuple[int, int, int, int] | None:
    """Order candidates before the stable release with the same numbers."""
    match = _LABEL.fullmatch(label) if isinstance(label, str) else None
    if not match:
        return None
    major, minor, patch, candidate = match.groups()
    return int(major), int(minor), int(patch), int(candidate or 10000)


def manifest_name(label: str) -> str:
    return f"Aether-{label}-UPDATE.json"


def package_names(edition: str, label: str, kind: str) -> list[str]:
    return [f"Aether-{edition}-{label}-{suffix}" for suffix in PACKAGES[kind]]


def seal(payload: bytes, sign) -> bytes:
    """Wrap reviewed manifest bytes. `sign` returns a detached 64-byte signature."""
    signature = sign(CONTEXT + payload)
    return json.dumps(
        {
            "payload": base64.b64encode(payload).decode("ascii"),
            "signature": base64.b64encode(signature).decode("ascii"),
        }
    ).encode("ascii")


def open_manifest(envelope: bytes, keys, label: str) -> dict:
    """Return the manifest only when a pinned key signed it for exactly this version."""
    try:
        if len(envelope) > MAX_ENVELOPE:
            raise ValueError
        outer = json.loads(envelope)
        if not isinstance(outer, dict) or set(outer) != {"payload", "signature"}:
            raise ValueError
        payload = base64.b64decode(outer["payload"], validate=True)
        signature = base64.b64decode(outer["signature"], validate=True)
    except (ValueError, TypeError, RecursionError, binascii.Error):
        raise UpdateError(_UNTRUSTED) from None
    for key in keys:
        try:
            VerifyKey(bytes.fromhex(key)).verify(CONTEXT + payload, signature)
            break
        except (CryptoError, ValueError, TypeError):
            continue
    else:
        raise UpdateError(_UNTRUSTED)
    try:
        manifest = json.loads(payload)
    except (ValueError, RecursionError):
        raise UpdateError(_UNTRUSTED) from None
    # A signature for another release must not be replayed under this tag.
    if (
        not isinstance(manifest, dict)
        or manifest.get("format") != 1
        or manifest.get("version") != label
        or parse_version(label) is None
    ):
        raise UpdateError("The signed update does not match this release. Nothing was installed.")
    return manifest


def package_for(manifest: dict, edition: str, kind: str) -> dict:
    """The one file for this edition and installation type."""
    files = manifest.get("files")
    rows = files if isinstance(files, list) else []
    for name in package_names(edition, manifest["version"], kind):
        for row in rows:
            if not isinstance(row, dict) or row.get("name") != name:
                continue
            size, digest = row.get("size"), row.get("sha256")
            if (
                type(size) is int
                and 1024 <= size <= MAX_PACKAGE
                and isinstance(digest, str)
                and re.fullmatch(r"[0-9a-f]{64}", digest)
            ):
                return {
                    "name": name,
                    "size": size,
                    "sha256": digest,
                    "version": manifest["version"],
                }
    raise UpdateError("This release has no update for your edition and type of installation.")


def notes_for(manifest: dict, edition: str) -> list[dict]:
    """Plain release notes. Drop anything outside the expected simple shape."""
    notes = manifest.get("notes")
    sections = notes.get(edition) if isinstance(notes, dict) else None
    result = []
    for section in sections[:12] if isinstance(sections, list) else []:
        if not isinstance(section, dict) or not isinstance(section.get("items"), list):
            continue
        items = [str(item)[:2000] for item in section["items"][:60] if isinstance(item, str)]
        if items:
            result.append({"label": str(section.get("label", ""))[:80], "items": items})
    return result

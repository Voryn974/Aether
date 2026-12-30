"""Create the owner's update key and sign a staged release. Run on your own computer.

The private key is written once, encrypted with a passphrase, outside the
repository. Signing never publishes a release. It adds one file to the draft.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

from nacl import pwhash, secret, utils
from nacl.exceptions import CryptoError
from nacl.signing import SigningKey

from aether.update_keys import PUBLIC_KEYS, REPOSITORY
from aether.update_manifest import (
    EDITIONS,
    MAX_ENVELOPE,
    PACKAGES,
    manifest_name,
    open_manifest,
    package_for,
    package_names,
    parse_version,
    seal,
)
from aether.updates import parse_changes
from scripts import export

ROOT = Path(__file__).resolve().parents[1]
_KDF = pwhash.argon2id


def _box(passphrase: str, salt: bytes) -> secret.SecretBox:
    return secret.SecretBox(
        _KDF.kdf(
            secret.SecretBox.KEY_SIZE,
            passphrase.encode("utf-8"),
            salt,
            opslimit=_KDF.OPSLIMIT_MODERATE,
            memlimit=_KDF.MEMLIMIT_MODERATE,
        )
    )


def create_key(path: Path, passphrase: str) -> str:
    """Write a new encrypted key and return its public half."""
    path = path.expanduser().absolute()
    if path.resolve().is_relative_to(ROOT):
        raise ValueError("Keep the private key outside the repository.")
    if len(passphrase) < 12:
        raise ValueError("Use a passphrase of at least 12 characters.")
    key = SigningKey.generate()
    salt = utils.random(_KDF.SALTBYTES)
    public = key.verify_key.encode().hex()
    data = {
        "type": "aether-update-key",
        "public": public,
        "salt": salt.hex(),
        "box": _box(passphrase, salt).encrypt(key.encode()).hex(),
    }
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="ascii") as stream:
        json.dump(data, stream)
        stream.flush()
        os.fsync(stream.fileno())
    if load_key(path, passphrase).verify_key.encode().hex() != public:
        raise ValueError("The saved key could not be read back.")
    return public


def load_key(path: Path, passphrase: str) -> SigningKey:
    try:
        data = json.loads(path.expanduser().read_text("ascii"))
        if data["type"] != "aether-update-key":
            raise ValueError
        seed = _box(passphrase, bytes.fromhex(data["salt"])).decrypt(bytes.fromhex(data["box"]))
        return SigningKey(seed)
    except (CryptoError, ValueError, KeyError, TypeError):
        raise ValueError("Wrong passphrase, or this is not an Aether update key.") from None


def build_manifest(label: str, commit: str, sums: str, sizes: dict, changelog: str) -> bytes:
    """Describe every desktop package. Fail if any edition or system is missing."""
    digests = {}
    for line in sums.splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (Aether-[A-Za-z0-9._-]+)", line)
        if not match or match[2] in digests:
            raise ValueError("Unexpected line in the checksum list.")
        digests[match[2]] = match[1]
    files = []
    for edition in EDITIONS:
        for kind in PACKAGES:
            names = [name for name in package_names(edition, label, kind) if name in digests]
            if len(names) != 1:
                raise ValueError(f"Expected one {edition} package for {kind}.")
            files.append({"name": names[0], "size": sizes[names[0]], "sha256": digests[names[0]]})
    notes = {}
    for edition in EDITIONS:
        text = changelog.encode("utf-8")
        if edition == "Base":
            text = export.base_version(PurePosixPath("CHANGELOG.md"), text)
        notes[edition] = parse_changes(text.decode("utf-8").splitlines())[0]["sections"]
    manifest = {
        "format": 1,
        "version": label,
        "commit": commit,
        "files": files,
        "notes": notes,
    }
    for edition in EDITIONS:
        for kind in PACKAGES:
            package_for(manifest, edition, kind)
    return json.dumps(manifest, indent=1).encode("ascii")


def _gh(*args, **options):
    return subprocess.run(["gh", *args], check=True, **options)


def _release(tag: str) -> dict:
    # The by-tag endpoint only finds published releases, so read the list.
    raw = _gh("api", f"repos/{REPOSITORY}/releases?per_page=100", stdout=subprocess.PIPE).stdout
    matches = [release for release in json.loads(raw) if release["tag_name"] == tag]
    if len(matches) != 1:
        raise ValueError("Expected exactly one release with this tag.")
    return matches[0]


def sign(key_path: Path, tag: str):
    label = tag.removeprefix("v")
    if tag != "v" + label or parse_version(label) is None:
        raise ValueError("Use a release tag such as v1.0.1.")
    release = _release(tag)
    commit = release["target_commitish"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("The release must be pinned to its exact commit by the staging workflow.")
    assets = {asset["name"]: asset for asset in release["assets"]}
    name = manifest_name(label)
    if name in assets:
        raise ValueError("This release already has a signed update. Nothing was changed.")
    with tempfile.TemporaryDirectory(prefix="aether-sign-") as temporary:
        folder = Path(temporary)

        def read(asset_name, expected=None):
            _gh(
                "release",
                "download",
                tag,
                "-R",
                REPOSITORY,
                "-p",
                asset_name,
                "-D",
                str(folder),
            )
            data = (folder / asset_name).read_bytes()
            if expected is not None and hashlib.sha256(data).hexdigest() != expected:
                raise ValueError(f"{asset_name} does not match the checksum list.")
            return data

        checksums = f"Aether-{label}-SHA256SUMS.txt"
        sums = read(checksums).decode("ascii")
        ref = "refs/heads/release/1.0" if "-rc." in label else "refs/heads/main"
        # Tie the checksums to the hosted build of this commit before signing.
        _gh(
            "attestation",
            "verify",
            str(folder / checksums),
            "--repo",
            REPOSITORY,
            "--signer-workflow",
            f"{REPOSITORY}/.github/workflows/stage.yml",
            "--source-ref",
            ref,
            "--source-digest",
            commit,
            "--deny-self-hosted-runners",
        )
        digests = dict(reversed(line.split("  ", 1)) for line in sums.splitlines())
        for asset_name, digest in digests.items():
            if assets.get(asset_name, {}).get("digest") != "sha256:" + digest:
                raise ValueError(f"{asset_name} is missing or differs from the checksum list.")
        changelog = f"Aether-{label}-CHANGELOG.md"
        payload = build_manifest(
            label,
            commit,
            sums,
            {asset_name: asset["size"] for asset_name, asset in assets.items()},
            read(changelog, digests[changelog]).decode("utf-8"),
        )
        print(f"\nAether {label}\nCommit {commit}")
        for row in json.loads(payload)["files"]:
            print(f"  {row['sha256'][:16]}…  {row['name']}")
        if input(f"\nType {label} to sign this release: ").strip() != label:
            raise ValueError("Not signed.")
        key = load_key(key_path, getpass.getpass("Key passphrase: "))
        public = key.verify_key.encode().hex()
        if public not in PUBLIC_KEYS:
            raise ValueError("This key is not listed in aether/update_keys.py.")
        envelope = seal(payload, lambda data: key.sign(data).signature)
        if len(envelope) > MAX_ENVELOPE:
            raise ValueError("The release notes are too long for an update.")
        open_manifest(envelope, [public], label)
        output = folder / name
        output.write_bytes(envelope)
        _gh("release", "upload", tag, str(output), "-R", REPOSITORY)
    print(f"Added {name}. The release has not been published by this command.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    new = commands.add_parser("keygen", help="Create the private update key once")
    new.add_argument("--key", type=Path, required=True)
    signing = commands.add_parser("sign", help="Sign a staged release")
    signing.add_argument("--key", type=Path, required=True)
    signing.add_argument("--tag", required=True)
    args = parser.parse_args()
    try:
        if args.command == "keygen":
            first = getpass.getpass("New passphrase: ")
            if getpass.getpass("Repeat it: ") != first:
                raise ValueError("The passphrases do not match.")
            public = create_key(args.key, first)
            print(f"Private key saved to {args.key.expanduser().absolute()}")
            print(f"Public key, safe to share: {public}")
        else:
            sign(args.key, args.tag)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"Stopped: {error}")


if __name__ == "__main__":
    main()

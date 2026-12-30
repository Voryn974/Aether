"""Keep one fictional provider key in the runner's own credential store during a rehearsal.

Installers and updates replace the application. They must leave saved keys and
the "Keep keys on this device" choice alone.
"""

from __future__ import annotations

import secrets
from contextlib import contextmanager
from pathlib import Path

from aether.credential_store import CredentialStore, KeyNotSaved, KeySettings

# A profile ID that no installation creates, beside the Standard profile.
PROFILES = ("default", "0123456789abcdef" * 2)
PROVIDER = "openai"


@contextmanager
def kept(root: Path | None = None):
    root = root or Path.home() / ".aether"
    store = CredentialStore()
    if not store.name:
        raise RuntimeError("This runner has no credential store, so saved keys were not checked.")
    keys = {profile: "sk-fictional-" + secrets.token_hex(16) for profile in PROFILES}
    for profile in PROFILES:
        try:
            store.perform("load", profile, PROVIDER)
        except KeyNotSaved:
            continue
        raise RuntimeError("Refusing to replace a key that is already saved.")
    settings = KeySettings(root)
    settings.save({"keep": False})
    try:
        for profile, key in keys.items():
            store.perform("save", profile, PROVIDER, key)

        def check(moment):
            # A new object reads the store again, as the updated app does.
            for profile, key in keys.items():
                if CredentialStore().perform("load", profile, PROVIDER) != key:
                    raise ValueError(f"A saved key changed after {moment}.")
            if KeySettings(root).choice() is not False:
                raise ValueError(f"The choice to keep keys changed after {moment}.")
            print(f"Saved keys in {store.name} are unchanged after {moment}.", flush=True)

        yield check
    finally:
        for profile in keys:
            try:
                store.perform("delete", profile, PROVIDER)
            except KeyNotSaved:
                pass
        # A damaged file must not hide the reason for a failure.
        (root / settings.name).unlink(missing_ok=True)

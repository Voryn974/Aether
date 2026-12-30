"""Public keys trusted to sign Aether updates.

Each entry is the 64-character hexadecimal Ed25519 public key printed by
`python -m scripts.sign_update keygen`. The private half stays with the release
owner and never belongs in this repository or in GitHub Actions. While this is
empty, Aether can look for a newer version but never downloads or installs one.
"""

REPOSITORY = "Voryn974/Aether"
PUBLIC_KEYS: tuple[str, ...] = ("2a8d1aaf24ba9809ec052ad36156d27aa95cf925ac38fedb7f0d9953e1844829",)

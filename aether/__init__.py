"""Aether personal AI workspace."""

__version__ = "1.0.0"
# Keep the numeric app version separate from the prerelease number used by
# GitHub and native package managers. Set this to None for the stable build.
RELEASE_CANDIDATE = 2
RELEASE_STAGE = f"Release candidate {RELEASE_CANDIDATE}" if RELEASE_CANDIDATE is not None else ""
RELEASE_VERSION = f"{__version__}-rc.{RELEASE_CANDIDATE}" if RELEASE_STAGE else __version__

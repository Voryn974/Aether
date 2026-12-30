"""Aether personal AI workspace."""

__version__ = "1.0.0"
# Keep the numeric app version separate from the prerelease number used by
# GitHub and native package managers. Set this to None for the stable build.
RELEASE_CANDIDATE = 1
RELEASE_STAGE = "Release candidate" if RELEASE_CANDIDATE is not None else ""

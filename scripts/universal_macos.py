"""Build both Mac desktop slices in a disposable Intel-hosted Python 3.12 venv.

The Qt, PyNaCl and PyInstaller wheels are Universal2. psutil, cffi and, in Full,
tesserocr ship separate Intel and Apple silicon wheels. Keep the Intel package
layout and combine each corresponding library with its pinned ARM counterpart.
The separately bundled chat and image engines are Apple silicon only.
"""

from __future__ import annotations

import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

# These are the ARM artifacts from the same hash-locked package versions as the
# Intel environment. Only matching native binaries are read from each wheel.
ARM_WHEELS = {
    "psutil": (
        "https://files.pythonhosted.org/packages/80/c4/"
        "f5af4c1ca8c1eeb2e92ccca14ce8effdeec651d5ab6053c589b074eda6e1/"
        "psutil-7.2.2-cp36-abi3-macosx_11_0_arm64.whl",
        "1a7b04c10f32cc88ab39cbf606e117fd74721c831c98a27dc04578deb0c16979",
    ),
    "cffi": (
        "https://files.pythonhosted.org/packages/54/7d/"
        "16e5a096677b5e313ca80cd5e5170efa3ea44624a82bb111925522da64b1/"
        "cffi-2.1.1-cp312-cp312-macosx_11_0_arm64.whl",
        "f81b3b8f3d4e343550fa4baa0e479bba9f2d29ce9c2e9b51d1ce1718d7442fcf",
    ),
    "tesserocr": (
        "https://files.pythonhosted.org/packages/ee/3e/"
        "6c7008897d6b7f06a8bde309ee6250ca36746f80a178549496a7bcfca3fd/"
        "tesserocr-2.13.0-cp312-cp312-macosx_15_0_arm64.whl",
        "9a172c4ec8d2eca0236bac569c8355a11b7210e34b3bc41c0d9874b9b3b19b8f",
    ),
}
BOTH = {"arm64", "x86_64"}
LIBRARIES = {".so", ".dylib"}


def _require_arches(binary: Path, wanted: set[str]) -> None:
    result = subprocess.run(
        ["/usr/bin/lipo", "-archs", str(binary)], capture_output=True, text=True, check=True
    )
    missing = wanted - set(result.stdout.split())
    if missing:
        raise ValueError(f"{binary} lacks the required {', '.join(sorted(missing))} slice.")


def check_interpreter(python: Path) -> None:
    try:
        _require_arches(python.resolve(strict=True), BOTH)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        raise ValueError(
            "An Intel Mac build requires the official CPython 3.12 Universal2 installation "
            "and Xcode command line tools."
        ) from exc


def _merge_binary(intel: Path, arm: bytes) -> None:
    """Replace a native build dependency only after both slices are present and signed."""
    with tempfile.TemporaryDirectory(dir=intel.parent) as tmp:
        extra, merged = Path(tmp) / "arm64", Path(tmp) / "merged"
        extra.write_bytes(arm)
        _require_arches(intel, {"x86_64"})
        _require_arches(extra, {"arm64"})
        subprocess.run(
            ["/usr/bin/lipo", "-create", str(intel), str(extra), "-output", str(merged)],
            check=True,
        )
        _require_arches(merged, BOTH)
        merged.chmod(0o755)
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(merged)], check=True)
        merged.replace(intel)


def merge_wheel(environment: Path, package: str, wheel: Path) -> None:
    """Match native entries to the installed Intel files, including OCR's private dylibs."""
    if package not in ARM_WHEELS or not (environment / "pyvenv.cfg").is_file():
        raise ValueError("Use a fresh build environment and a pinned package.")
    site = environment / "lib" / "python3.12" / "site-packages"
    base = site / package
    # cffi installs a single extension beside its package.
    binaries = site.glob("_cffi_backend.*.so") if package == "cffi" else base.rglob("*")
    expected = {
        path.relative_to(site).as_posix(): path
        for path in binaries
        if path.is_file() and path.suffix in LIBRARIES
    }
    with zipfile.ZipFile(wheel) as archive:
        names = [item for item in archive.namelist() if PurePosixPath(item).suffix in LIBRARIES]
        if not expected or sorted(names) != sorted(expected):
            raise ValueError(f"The Intel and ARM {package} wheel layouts do not match.")
        for name, path in expected.items():
            if path.is_symlink() or not path.resolve(strict=True).is_relative_to(
                environment.resolve()
            ):
                raise ValueError("Unexpected library link in the build environment.")
            _merge_binary(path, archive.read(name))
    print(f"Combined {len(expected)} {package} libraries for both Mac architectures.", flush=True)


def verify_application(contents: Path, *, universal: bool) -> None:
    """Check every desktop and engine library, including Qt's browser helper."""
    desktop = BOTH if universal else {"arm64"}
    engines = contents / "Frameworks"
    engine_dirs = {engines / "runtime", engines / "diffusion"}
    required = {
        "Aether",
        "QtCore",
        "QtWebEngineCore",
        "QtWebEngineProcess",
        "llama-server",
        "sd-cli",
    }
    inspected = 0
    for path in contents.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        # macOS framework executables have no extension. Skip resources and notices.
        if (
            path.suffix not in LIBRARIES
            and path.name not in required
            and not (
                not path.suffix
                and (path.parent.parent.name == "Versions" or path.parent.name == "MacOS")
            )
        ):
            continue
        bundled = path.parent in engine_dirs
        _require_arches(path, {"arm64"} if bundled else desktop)
        if bundled:
            subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(path)], check=True)
        required.discard(path.name)
        inspected += 1
    if required:
        raise ValueError(f"Missing macOS binaries: {', '.join(sorted(required))}")
    print(f"Verified architecture of {inspected} macOS executables and libraries.", flush=True)

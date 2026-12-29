"""Write an offline Windows Sandbox profile for inspection without opening a guest."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import re
import stat
import sys
import xml.etree.ElementTree as ET
from pathlib import Path, PureWindowsPath

if not __package__ and not getattr(sys, "frozen", False):
    # Support py -3 scripts\windows_sandbox.py without installing Aether.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aether.model_files import (
    LOCAL_SOURCE,
    MANAGED_NAME,
    UNAVAILABLE_ATTRIBUTES,
    local_checkpoint,
    local_checkpoint_name,
    safetensors_category,
    weights_name,
)
from aether.windows_runtime import IMAGE_DLLS

# Every guest command is a literal. No host path, file name or user argument
# is ever included in the command line, including when a path contains '&'.
_LAUNCH = r"C:\AetherApp\Aether.exe --offline --models C:\AetherData"
_SHELL = r"C:\Windows\System32\cmd.exe /d /e:on /c "
# The optional offline package is never run by this helper or its profile.
# Keep approval, publisher inspection and installation in the user's hands.
_REDIST_HELP = (
    r"echo Install Microsoft Visual C++ x64 inside this temporary guest. && "
    r"echo Open C:\AetherRedist in File Explorer and verify the Microsoft publisher. && "
    r"echo Run vc_redist.x64.exe there, then return here and press a key. && "
    r"pause && "
    + "".join("dir /b C:\\Windows\\System32\\" + dll + " >nul && " for dll in IMAGE_DLLS)
)
_METADATA = (
    _SHELL + r"mkdir C:\AetherData\.index && "
    r"copy /y /b C:\AetherIndex\*.json C:\AetherData\.index\ && "
)
_CHAT = (
    r"mkdir C:\AetherData\gguf && "
    r"copy /y /b C:\AetherGGUF\*.gguf C:\AetherData\gguf\ && "
)
_IMAGE = (
    r"mkdir C:\AetherData\checkpoints && "
    r"copy /y /b C:\AetherImages\*.safetensors C:\AetherData\checkpoints\ && "
)
_EXTRAS = {
    "loras": (
        r"C:\AetherAdapters",
        r"mkdir C:\AetherData\loras && "
        r"copy /y /b C:\AetherAdapters\*.safetensors C:\AetherData\loras\ && ",
    ),
    "vae": (
        r"C:\AetherDecoders",
        r"mkdir C:\AetherData\vae && "
        r"copy /y /b C:\AetherDecoders\*.safetensors C:\AetherData\vae\ && ",
    ),
}
_COPY_AND_LAUNCH = _METADATA + _CHAT + _LAUNCH
_COMMANDS = {
    "chat": _COPY_AND_LAUNCH,
    "image": _METADATA + _IMAGE + _LAUNCH,
    "both": _METADATA + _CHAT + _IMAGE + _LAUNCH,
}
_FIELDS = ("repo", "revision", "file", "size", "sha256", "kind")


def _windows_path(path: PureWindowsPath) -> None:
    if (
        not path.is_absolute()
        or not re.fullmatch("[A-Za-z]:", path.drive)
        or len(path.parts) < 2
        or any(
            part.endswith((".", " "))
            or re.search(r'[<>:"|?*%\x00-\x1f]', part)
            or re.fullmatch(r"(con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?", part, re.IGNORECASE)
            for part in path.parts[1:]
        )
    ):
        raise ValueError(
            "Choose a specific local Windows path without device or environment aliases."
        )


def _plain(path: Path) -> os.stat_result:
    info = path.lstat()
    if getattr(info, "st_file_attributes", 0) & UNAVAILABLE_ATTRIBUTES or not (
        stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    ):
        raise ValueError(f"Links, cloud placeholders and special files are unsupported: {path}")
    return info


def _local(path: Path) -> Path:
    # Validate the drive before any access to the path, then traverse ancestors
    # top down so junctions cannot redirect a check into another directory.
    path = path.expanduser().absolute()
    _windows_path(PureWindowsPath(path))
    if ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(path.anchor)) != 3:
        raise ValueError("Select a fixed local drive for the inputs and profile.")
    for parent in reversed(path.parents):
        _plain(parent)
    return path


def _application(app: Path, workload="chat") -> None:
    _plain(app)
    if app.name.lower() != "aether" or {p.name for p in app.iterdir()} != {
        "Aether.exe",
        "_internal",
    }:
        raise ValueError("Choose the dedicated Aether folder with only Aether.exe and _internal.")
    stack = [app]
    while stack:
        for item in stack.pop().iterdir():
            if stat.S_ISDIR(_plain(item).st_mode):
                stack.append(item)
    binaries = [app / "Aether.exe", app / "_internal" / "runtime" / "llama-server.exe"]
    if workload in ("image", "both"):
        binaries.append(app / "_internal" / "diffusion" / "sd-cli.exe")
    for binary in binaries:
        with binary.open("rb") as source:
            if source.read(2) != b"MZ":
                raise ValueError(f"Expected a Windows executable: {binary}")


def _manifest(path: Path) -> dict:
    info = _plain(path)
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_size > 8192
        or not re.fullmatch("[a-f0-9]{64}\\.json", path.name)
    ):
        raise ValueError("Choose a dedicated Aether library with only model metadata in .index.")
    item = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(item, dict)
        or item.keys() != {*_FIELDS, "license"}
        or not all(isinstance(item[k], str) for k in (*_FIELDS, "license") if k != "size")
        or type(item["size"]) is not int
        or item["size"] < 9
        or not re.fullmatch("[a-f0-9]{64}", item["sha256"])
        or (
            not local_checkpoint(item["repo"], item["revision"], item["file"], item["kind"])
            if item["repo"] == LOCAL_SOURCE
            else not re.fullmatch("[a-f0-9]{40}", item["revision"])
        )
        or not item["file"].lower().endswith((".gguf", ".safetensors"))
    ):
        raise ValueError("Invalid Aether library metadata.")
    identity = json.dumps([item[k] for k in _FIELDS]).encode()
    if hashlib.sha256(identity).hexdigest() != path.stem:
        raise ValueError("Aether model metadata does not match its identifier.")
    return item


def _weights(folder: Path, index: list, kind: str, suffix: str) -> tuple[int, int]:
    if not stat.S_ISDIR(_plain(folder).st_mode):
        raise ValueError("Choose an Aether library with the selected model directories.")
    expected = {}
    for identifier, item in index:
        if item["kind"] != kind or not item["file"].lower().endswith("." + suffix):
            continue
        if (
            kind == "image"
            and safetensors_category(item["repo"], item["file"], kind) != "checkpoints"
        ):
            continue
        if item["repo"] == LOCAL_SOURCE:
            name = local_checkpoint_name(item["file"], identifier)
        else:
            stem = item["file"].split("/")[-1].rsplit(".", 1)[0][:100]
            name = f"{stem}-{identifier[:16]}.{suffix}"
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.+-]*", name) or name in expected:
            raise ValueError("Invalid or duplicate weight filename.")
        expected[name] = item["size"]
    if not expected:
        raise ValueError(f"Install a {kind} model before selecting this workload.")
    total, largest = sum(expected.values()), max(expected.values())
    for path in folder.iterdir():
        info = _plain(path)
        if not stat.S_ISREG(info.st_mode) or expected.pop(path.name, None) != info.st_size:
            raise ValueError(f"Unexpected or incomplete file in {folder.name}.")
        with path.open("rb") as source:
            header = source.read(9)
        if kind == "chat" and header[:4] != b"GGUF":
            raise ValueError("Invalid GGUF header.")
        if kind == "image" and (
            header[8:9] != b"{"
            or not 0 < int.from_bytes(header[:8], "little") <= min(info.st_size - 8, 100_000_000)
        ):
            raise ValueError("Invalid SafeTensors header.")
    if expected:
        raise ValueError(f"A model listed in {folder.name} is missing.")
    return total, largest


def _image_extras(root: Path) -> dict[str, tuple[int, int]]:
    """Expose only requested nonempty, dedicated component folders after review."""
    expected = {category: {} for category in _EXTRAS}
    for path in (root / ".index").iterdir():
        item = _manifest(path)
        if item["kind"] not in ("image", "other", "lora") or not item["file"].lower().endswith(
            ".safetensors"
        ):
            continue
        category = safetensors_category(item["repo"], item["file"], item["kind"])
        if category in expected:
            stem = item["file"].split("/")[-1].rsplit(".", 1)[0][:100]
            expected[category][f"{stem}-{path.stem[:16]}.safetensors"] = item["size"]
    mapped = {}
    for category, entries in expected.items():
        folder = root / category
        if not stat.S_ISDIR(_plain(folder).st_mode):
            raise ValueError("Choose an Aether library with local image component folders.")
        sizes = []
        for path in folder.iterdir():
            info = _plain(path)
            if (
                not stat.S_ISREG(info.st_mode)
                or not weights_name(path.name)
                or not 8 < info.st_size <= 2 << 30
                or MANAGED_NAME.search(path.name)
                and entries.pop(path.name, None) != info.st_size
            ):
                raise ValueError(f"Unexpected or incomplete image component in {category}.")
            with path.open("rb") as source:
                header = source.read(9)
            if header[8:] != b"{" or not 0 < int.from_bytes(header[:8], "little") <= min(
                info.st_size - 8, 8 << 20
            ):
                raise ValueError("Invalid image component header.")
            sizes.append(info.st_size)
        if entries:
            raise ValueError(f"A downloaded image component in {category} is missing.")
        if sizes:
            mapped[category] = sum(sizes), max(sizes)
    if not mapped:
        raise ValueError("Add a LoRA or VAE before selecting --image-extras.")
    return mapped


def _library(root: Path, workload="chat") -> tuple[int, int]:
    """Inspect metadata and selected model headers. Aether hashes before loading."""
    if workload not in _COMMANDS:
        raise ValueError("Select chat, image or both.")
    index = root / ".index"
    for folder in (root, index):
        if not stat.S_ISDIR(_plain(folder).st_mode):
            raise ValueError("Choose an Aether library with a model index.")
    metadata = [(p.stem, _manifest(p)) for p in index.iterdir()]
    stats = []
    if workload in ("chat", "both"):
        stats.append(_weights(root / "gguf", metadata, "chat", "gguf"))
    if workload in ("image", "both"):
        stats.append(_weights(root / "checkpoints", metadata, "image", "safetensors"))
    return sum(s[0] for s in stats), max(s[1] for s in stats)


def _redist_folder(folder: Path) -> None:
    """Never map a Downloads folder or launch a user-supplied installer."""
    if not stat.S_ISDIR(_plain(folder).st_mode):
        raise ValueError("Choose a dedicated folder for the Microsoft x64 installer.")
    files = list(folder.iterdir())
    if len(files) != 1 or files[0].name.lower() != "vc_redist.x64.exe":
        raise ValueError("The folder must contain only vc_redist.x64.exe from Microsoft.")
    installer = files[0]
    info = _plain(installer)
    if not stat.S_ISREG(info.st_mode) or not (1 << 20) <= info.st_size <= (128 << 20):
        raise ValueError("Check the Microsoft x64 installer file.")
    with installer.open("rb") as source:
        if source.read(2) != b"MZ":
            raise ValueError("Expected a Windows installer from Microsoft.")


def _profile(
    app: PureWindowsPath,
    models: PureWindowsPath | None,
    memory_mb: int,
    workload="chat",
    extras=(),
    redist: PureWindowsPath | None = None,
) -> bytes:
    if workload not in _COMMANDS or (not models and workload != "chat"):
        raise ValueError("Select a supported workload and supply a dedicated model directory.")
    if type(memory_mb) is not int or not 2048 <= memory_mb <= 2**31 - 1:
        raise ValueError("Memory must be a whole number of MB, at least 2048.")
    if extras and (workload == "chat" or set(extras) - _EXTRAS.keys()):
        raise ValueError("Image components require an image workload.")
    config = ET.Element("Configuration")
    for feature in (
        "Networking",
        "VGpu",
        "AudioInput",
        "VideoInput",
        "ClipboardRedirection",
        "PrinterRedirection",
    ):
        ET.SubElement(config, feature).text = "Disable"
    ET.SubElement(config, "MemoryInMB").text = str(memory_mb)
    mapped = ET.SubElement(config, "MappedFolders")
    pairs = [(app, r"C:\AetherApp")]
    if models:
        pairs.append((models / ".index", r"C:\AetherIndex"))
        if workload in ("chat", "both"):
            pairs.append((models / "gguf", r"C:\AetherGGUF"))
        if workload in ("image", "both"):
            pairs.append((models / "checkpoints", r"C:\AetherImages"))
            for name in extras:
                pairs.append((models / name, _EXTRAS[name][0]))
    if redist:
        pairs.append((redist, r"C:\AetherRedist"))
    for host, guest in pairs:
        _windows_path(host)
        folder = ET.SubElement(mapped, "MappedFolder")
        ET.SubElement(folder, "HostFolder").text = str(host)
        ET.SubElement(folder, "SandboxFolder").text = guest
        ET.SubElement(folder, "ReadOnly").text = "true"
    logon = ET.SubElement(config, "LogonCommand")
    command = _COMMANDS[workload].removesuffix(_LAUNCH) if models else ""
    command += "".join(_EXTRAS[name][1] for name in extras)
    if redist:
        command = _SHELL + _REDIST_HELP + command.removeprefix(_SHELL)
    ET.SubElement(logon, "Command").text = command + _LAUNCH
    ET.indent(config, "  ")
    return ET.tostring(config, encoding="utf-8", xml_declaration=True)


def generate(
    app: Path,
    models: Path | None,
    memory_mb: int,
    output: Path,
    workload="chat",
    image_extras=False,
    redist: Path | None = None,
) -> None:
    if os.name != "nt":
        raise ValueError("Generate this profile on the Windows PC where you will use it.")
    app, output = _local(app), _local(output)
    if models:
        models = _local(models)
        if app.is_relative_to(models) or models.is_relative_to(app):
            raise ValueError("Keep the app and model library in separate folders.")
    if (
        output.suffix.lower() != ".wsb"
        or output.is_relative_to(app)
        or (models and output.is_relative_to(models))
    ):
        raise ValueError("Choose a new .wsb file outside the app and library.")
    if redist:
        redist = _local(redist)
        folders = [app] if not models else [app, models]
        if output.is_relative_to(redist) or any(
            redist.is_relative_to(item) or item.is_relative_to(redist) for item in folders
        ):
            raise ValueError("Keep the Microsoft installer folder separate from all other inputs.")
        _redist_folder(redist)
        print("The guest will see the installer folder read-only. Verify the Microsoft signature.")
    _application(app, workload)
    extras = {}
    if image_extras and (not models or workload not in ("image", "both")):
        raise ValueError("--image-extras requires --models and an image or both workload.")
    if models:
        total, largest = _library(models, workload)
        if image_extras:
            extras = _image_extras(models)
            for size, biggest in extras.values():
                total += size
                largest = max(largest, biggest)
            print("Additional read-only folders:", ", ".join(extras))
        print(
            f"The guest will copy {total / 2**30:.2f} GiB of models. "
            f"The largest uses {largest / 2**30:.2f} GiB on disk."
        )
    profile = _profile(app, models, memory_mb, workload, tuple(extras), redist)
    with output.open("xb") as file:
        file.write(profile)
    print(f"Wrote {output}. Inspect the XML and verify the app's source before opening it.")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--app", required=True, type=Path, help="Trusted Aether distribution folder"
    )
    parser.add_argument("--models", type=Path, help="Optional dedicated Aether model library")
    parser.add_argument(
        "--memory-mb", type=int, default=8192, help="Guest memory in MB (default 8192)"
    )
    parser.add_argument(
        "--workload",
        choices=("chat", "image", "both"),
        default="chat",
        help="Model folders to map read-only (default chat)",
    )
    parser.add_argument("--output", type=Path, default=Path("Aether.wsb"), help="New .wsb path")
    parser.add_argument(
        "--image-extras",
        action="store_true",
        help="Also map the dedicated loras and vae folders read-only for image or both workloads",
    )
    parser.add_argument(
        "--vc-redist-dir",
        type=Path,
        help="Map a dedicated folder containing only vc_redist.x64.exe for manual guest setup",
    )
    args = parser.parse_args(argv)
    try:
        generate(
            args.app,
            args.models,
            args.memory_mb,
            args.output,
            args.workload,
            args.image_extras,
            args.vc_redist_dir,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

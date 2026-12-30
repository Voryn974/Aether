"""Offline hardware survey, opt-in Hugging Face downloads and local GGUF runner.

Only lookup() and download() contact the Hub. Their caller must enforce network
policy. All other methods use local resources and never load Python model code.
"""

from __future__ import annotations

import atexit
import contextlib
import hashlib
import http.client
import json
import os
import platform
import re
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import NamedTuple

import psutil

from . import chat_limits, zimage_library
from .genio import COMMITTEE_LIMIT, GenerationError, tls_context
from .image_components import Component, check_local_folder, publish_new
from .image_family import checkpoint_family, inspect_file
from .image_options import SD_CHECKPOINTS, ImageOptions
from .model_download import RESUME_ERROR, OperationCancelled, Partial, check_response
from .model_files import (
    COMFY_FOLDERS,
    LOCAL_SOURCE,
    MANAGED_NAME,
    UNAVAILABLE_ATTRIBUTES,
    local_checkpoint,
    local_checkpoint_name,
    safetensors_category,
)
from .network_monitor import destination

_MIB = 1024**2
_GIB = 1024**3
_HEADROOM = 256 * _MIB
_HOST, _PORT, _MODEL = "127.0.0.1", 8086, "aether-local"


class _Suggestion(NamedTuple):
    repo: str
    name: str
    kind: str
    description: str
    license: str
    suggested_file: str
    size: int
    category: str


class _FluxCheckpoint(NamedTuple):
    variant: str
    size: int
    sha256: str
    license: str
    note: str

    @property
    def repo(self):
        return f"Comfy-Org/Flux-1-{self.variant.title()}"

    @property
    def filename(self):
        return f"flux1-{self.variant}-fp8.safetensors"


# The non-FP8 files share the same ModelSpec but contain only a transformer.
# Pin the reviewed all-in-one LFS objects with embedded CLIP-L, T5-XXL and VAE.
_FLUX = (
    _FluxCheckpoint(
        "schnell",
        17_236_328_572,
        "ead426278b49030e9da5df862994f25ce94ab2ee4df38b556ddddb3db093bf72",
        "apache-2.0",
        "Four-step image preset.",
    ),
    _FluxCheckpoint(
        "dev",
        17_246_524_772,
        "8e91b68084b53a7fc44ed2a3756d821e355ac1a7b6fe29be760c1db532f3d88a",
        "flux-1-dev-non-commercial-license",
        "Twenty-step preset. Review the non-commercial license.",
    ),
)
_FLUX_REPOS = {model.repo.lower(): model for model in _FLUX}


class _TurboCheckpoint(NamedTuple):
    variant: str
    filename: str
    size: int
    sha256: str
    catalog_name: str = ""

    @property
    def repo(self):
        return f"stabilityai/{self.variant}-turbo"


# SD-Turbo is based on SD 2.x. The name alone cannot identify a distillation
# method or distinguish the complete checkpoint from a split Diffusers model.
_TURBO_FAMILIES = {"sd": "sd2", "sdxl": "sdxl"}
_TURBO = (
    _TurboCheckpoint(
        "sd",
        "sd_turbo.safetensors",
        5_214_561_328,
        "3f067a1b943cf162f2b8f8588f6cf5824bd5b4c7d1d88d87164b9ca123616549",
        "SD Turbo",
    ),
    _TurboCheckpoint(
        "sdxl",
        "sd_xl_turbo_1.0_fp16.safetensors",
        6_938_081_905,
        "e869ac7d6942cb327d68d5ed83a40447aadf20e0c3358d98b2cc9e270db0da26",
        "SDXL Turbo · FP16",
    ),
    _TurboCheckpoint(
        "sdxl",
        "sd_xl_turbo_1.0.safetensors",
        13_875_761_366,
        "2e58e3704b4c0831bf848e0507c9b5ff2cd8d007b8d0719dba3874156f631050",
    ),
)
_TURBO_REPOS = {model.repo for model in _TURBO}


def _checkpoint_details(path, flux, turbo):
    """A replaced preset cannot silently fall back to an unrelated SD workflow."""
    expected = "flux1" if flux else _TURBO_FAMILIES.get(turbo)
    family = checkpoint_family(path) if path is not None else expected or "unknown"
    if expected and family not in (expected, "split"):
        return {"family": "conflict"}
    details = {"family": family}
    if flux and family == "flux1":
        details["fluxVariant"] = flux
    if turbo and family == expected:
        details["turboVariant"] = turbo
    return details


# Offline estimates based on one example variant. Always fetch fresh sizes,
# revisions, hashes and licenses before offering an actual download.
_CATALOG = (
    _Suggestion(
        "Qwen/Qwen2.5-0.5B-Instruct-GGUF",
        "Qwen 2.5 · 0.5B",
        "chat",
        "A compact first download for CPU chat. Try Q4_K_M.",
        "apache-2.0",
        "qwen2.5-0.5b-instruct-q4_k_m.gguf",
        491_400_032,
        "gguf",
    ),
    _Suggestion(
        "HuggingFaceTB/SmolLM2-1.7B-Instruct-GGUF",
        "SmolLM2 · 1.7B",
        "chat",
        "A single 4-bit instruction model for lighter machines.",
        "apache-2.0",
        "smollm2-1.7b-instruct-q4_k_m.gguf",
        1_055_609_536,
        "gguf",
    ),
    _Suggestion(
        "Qwen/Qwen3-4B-GGUF",
        "Qwen 3 · 4B",
        "chat",
        "Multilingual chat and reasoning. Try Q4_K_M.",
        "apache-2.0",
        "Qwen3-4B-Q4_K_M.gguf",
        2_497_280_256,
        "gguf",
    ),
    _Suggestion(
        "Qwen/Qwen2.5-Coder-7B-Instruct-GGUF",
        "Qwen 2.5 Coder · 7B",
        "chat",
        "Code assistance with several quantization choices.",
        "apache-2.0",
        "qwen2.5-coder-7b-instruct-q4_k_m.gguf",
        4_683_073_536,
        "gguf",
    ),
    _Suggestion(
        "stable-diffusion-v1-5/stable-diffusion-v1-5",
        "Stable Diffusion 1.5",
        "image",
        "Local checkpoint for 512 px images. Start with EMA-only.",
        "creativeml-openrail-m",
        "v1-5-pruned-emaonly.safetensors",
        4_265_146_304,
        "checkpoints",
    ),
    _Suggestion(
        "stabilityai/stable-diffusion-xl-base-1.0",
        "SDXL Base 1.0",
        "image",
        "Local base checkpoint for 1024 px images.",
        "openrail++",
        "sd_xl_base_1.0.safetensors",
        6_938_078_334,
        "checkpoints",
    ),
    *(
        _Suggestion(
            model.repo,
            model.catalog_name,
            "image",
            "Fast 512 px images in 1–4 steps. Use guidance 1 and leave the negative prompt empty.",
            "Stability AI Community License",
            model.filename,
            model.size,
            "checkpoints",
        )
        for model in _TURBO
        if model.catalog_name
    ),
    _Suggestion(
        zimage_library.REPO,
        "Z-Image Turbo · BF16",
        "image",
        "ComfyUI only. Install the diffusion model, Qwen 3 4B encoder and VAE together.",
        "apache-2.0",
        zimage_library.PARTS["diffusion_models"].file,
        zimage_library.TOTAL_SIZE,
        "diffusion_models",
    ),
    *(
        _Suggestion(
            model.repo,
            f"FLUX.1 {model.variant.title()} · FP8",
            "image",
            "ComfyUI only. GPU recommended. " + model.note,
            model.license,
            model.filename,
            model.size,
            "checkpoints",
        )
        for model in _FLUX
    ),
    _Suggestion(
        "latent-consistency/lcm-lora-sdv1-5",
        "LCM LoRA · SD 1.5",
        "image",
        "Adapter for faster SD 1.5 images. Try LCM, 4–8 steps and guidance 1.",
        "openrail++",
        "pytorch_lora_weights.safetensors",
        134_621_556,
        "loras",
    ),
    _Suggestion(
        "stabilityai/sd-vae-ft-mse-original",
        "MSE VAE · SD 1.5",
        "image",
        "Optional replacement decoder for SD 1.x. Requires a compatible checkpoint.",
        "mit",
        "vae-ft-mse-840000-ema-pruned.safetensors",
        334_641_190,
        "vae",
    ),
    _Suggestion(
        "madebyollin/sdxl-vae-fp16-fix",
        "FP16 VAE · SDXL",
        "image",
        "Optional replacement decoder for SDXL. Select sdxl.vae.safetensors.",
        "mit",
        "sdxl.vae.safetensors",
        334_641_162,
        "vae",
    ),
    _Suggestion(
        "Comfy-Org/stable-audio-open-1.0",
        "Stable Audio Open",
        "audio",
        "ComfyUI audio checkpoint. Also install T5 Base and review the model license.",
        "other",
        "stable-audio-open-1.0.safetensors",
        4_853_889_016,
        "checkpoints",
    ),
    _Suggestion(
        "google-t5/t5-base",
        "T5 Base",
        "audio",
        "Text encoder for Stable Audio Open. Also install the audio checkpoint.",
        "apache-2.0",
        "model.safetensors",
        891_646_390,
        "text_encoders",
    ),
    _Suggestion(
        "Comfy-Org/Wan-2.1",
        "Wan 2.1",
        "video",
        "Video components. A text-to-video workflow needs a T2V model, UMT5 and VAE.",
        "apache-2.0",
        "split_files/diffusion_models/wan2.1_t2v_1.3B_fp16.safetensors",
        2_838_303_560,
        "diffusion_models",
    ),
)
# These repositories publish only decoders for one family, and their weights carry
# no architecture metadata. Any other VAE without metadata stays unknown.
_DECODER_FAMILIES = {
    "stabilityai/sd-vae-ft-mse-original": "sd15",
    "stabilityai/sd-vae-ft-ema-original": "sd15",
    "madebyollin/sdxl-vae-fp16-fix": "sdxl",
    "stabilityai/sdxl-vae": "sdxl",
}
_KINDS = {item.repo.lower(): item.kind for item in _CATALOG}
_WAN_STARTER = (
    "wan2.1_t2v_1.3B_fp16.safetensors",
    "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
    "wan_2.1_vae.safetensors",
)


def _tool_dirs():
    """Never implicitly search the working directory or relative PATH entries."""
    for item in os.get_exec_path():
        path = Path(item)
        if not path.is_absolute() or item.startswith(("//", "\\\\")):
            continue
        try:
            path = path.resolve()
            if path == Path.cwd().resolve() or not path.is_dir():
                continue
            if os.name != "nt" and any(
                p.stat().st_mode & stat.S_IWOTH for p in (path, *path.parents)
            ):
                continue
            yield path
        except (OSError, RuntimeError):
            continue


def _tool(name: str, *, missing_runtime: list[str] | None = None) -> Path | None:
    filename = name + ".exe" if os.name == "nt" else name
    if (
        name in {"llama-server", "sd-cli"}
        and getattr(sys, "frozen", False)
        and hasattr(sys, "_MEIPASS")
    ):
        bundled = (
            Path(sys._MEIPASS) / ("runtime" if name == "llama-server" else "diffusion") / filename
        )
        # The two bundled macOS engine archives contain Apple silicon binaries.
        # Intel builds can instead discover separately installed native engines.
        compatible = sys.platform != "darwin" or platform.machine().lower() == "arm64"
        if compatible and name == "sd-cli" and sys.platform == "darwin":
            # This specific upstream image release targets macOS 26. Earlier
            # Macs can use another compatible local installation or ComfyUI.
            major = platform.mac_ver()[0].split(".")[0]
            compatible = major.isdecimal() and int(major) >= 26
        if (
            compatible
            and bundled.is_absolute()
            and bundled.is_file()
            and os.access(bundled, os.X_OK)
        ):
            from .windows_runtime import available

            if available(bundled):
                return bundled
            if missing_runtime is not None:
                missing_runtime.append(name)
    for directory in _tool_dirs():
        path = directory / filename
        try:
            if path.is_file() and os.access(path, os.X_OK):
                target = path.resolve()
                if target.parent == Path.cwd().resolve():
                    continue
                if os.name != "nt" and any(
                    p.stat().st_mode & stat.S_IWOTH for p in (target, *target.parents)
                ):
                    continue
                return target
        except (OSError, RuntimeError):
            continue
    return None


def _environment() -> dict:
    # Use an allowlist. In particular do not forward proxy credentials,
    # provider keys, model overrides, or dynamic loader configuration.
    keep = (
        "WINDIR",
        "SYSTEMROOT",
        "TEMP",
        "TMP",
        "LANG",
        "CUDA_VISIBLE_DEVICES",
        "HIP_VISIBLE_DEVICES",
        "ROCR_VISIBLE_DEVICES",
    )
    return {
        **{k: os.environ[k] for k in keep if k in os.environ},
        "PATH": os.pathsep.join(map(str, _tool_dirs())),
        "HF_HUB_OFFLINE": "1",
    }


def _probe(executable, *args) -> str:
    if not executable:
        return ""
    try:
        return (
            subprocess.run(
                [str(executable), *args],
                cwd=Path(executable).parent,
                shell=False,
                capture_output=True,
                timeout=4,
                check=True,
                env=_environment(),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            .stdout.decode("utf-8", "replace")
            .strip()
        )
    except (OSError, subprocess.SubprocessError):
        return ""


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _number(text: str) -> int | None:
    return int(text) if text.isascii() and text.isdecimal() and len(text) < 22 else None


def _gpu(name, vram=None, free=None, unified=False):
    return {"name": name, "vram": vram, "free": free, "unified": unified}


def _windows_displays():
    # Read only active video mappings. Older 32-bit AdapterRAM values wrap
    # above 4 GiB, so trust only explicit 64-bit dedicated memory counts.
    import winreg

    devices = []
    prefix = "\\registry\\machine\\"
    try:
        root = winreg.HKEY_LOCAL_MACHINE
        with winreg.OpenKey(root, r"HARDWARE\DEVICEMAP\VIDEO") as keys:
            for index in range(winreg.QueryInfoKey(keys)[1]):
                _, path, _ = winreg.EnumValue(keys, index)
                if isinstance(path, str) and path.lower().startswith(prefix):
                    devices.append(path[len(prefix) :])
    except OSError:
        return []
    result = []
    for path in dict.fromkeys(devices):
        try:
            with winreg.OpenKey(root, path) as key:
                name, _ = winreg.QueryValueEx(key, "DriverDesc")
                total = None
                with contextlib.suppress(OSError):
                    value, kind = winreg.QueryValueEx(key, "HardwareInformation.qwMemorySize")
                    if kind == winreg.REG_QWORD and isinstance(value, int) and value > 0:
                        total = value
                    elif isinstance(value, bytes) and len(value) == 8:
                        total = int.from_bytes(value, "little") or None
                if isinstance(name, str) and name.strip():
                    result.append(_gpu(name.strip(), total))
        except OSError:
            continue
    return result


def _graphics() -> list:
    found = []
    output = _probe(
        _tool("nvidia-smi"),
        "--query-gpu=name,memory.total,memory.free",
        "--format=csv,noheader,nounits",
    )
    for row in output.splitlines():
        parts = [p.strip() for p in row.rsplit(",", 2)]
        if len(parts) == 3:
            total, free = map(_number, parts[1:])
            found.append(
                _gpu(parts[0], total and total * _MIB, None if free is None else free * _MIB)
            )
    if platform.system() == "Linux":
        from_smi = bool(found)
        for card in Path("/sys/class/drm").glob("card[0-9]*"):
            if not card.name[4:].isdigit():
                continue
            device = card / "device"
            vendor = _read(device / "vendor")
            if from_smi and vendor == "0x10de":
                continue
            total = _number(_read(device / "mem_info_vram_total"))
            used = _number(_read(device / "mem_info_vram_used"))
            free = total - used if total and used is not None and used <= total else None
            label = {"0x1002": "AMD", "0x8086": "Intel", "0x10de": "NVIDIA"}.get(vendor, "GPU")
            found.append(
                _gpu(_read(device / "product_name") or f"{label} {card.name}", total, free)
            )
    elif platform.system() == "Darwin":
        shared = platform.machine().lower() in ("arm64", "aarch64")
        try:
            data = json.loads(_probe("/usr/sbin/system_profiler", "SPDisplaysDataType", "-json"))
            for row in data["SPDisplaysDataType"]:
                name = str(row.get("sppci_model", "Apple GPU"))
                found.append(_gpu(name, unified=shared or name.startswith("Apple M")))
        except (ValueError, KeyError, TypeError, AttributeError):
            if shared:
                found.append(_gpu("Apple silicon", unified=True))
    elif os.name == "nt" and not found:
        found = _windows_displays()
        if found:
            return found
        powershell = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / (
            "System32/WindowsPowerShell/v1.0/powershell.exe"
        )
        if powershell.is_absolute() and powershell.is_file():
            names = _probe(
                powershell,
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "(Get-CimInstance Win32_VideoController).Name",
            )
            found.extend(_gpu(s.strip()) for s in names.splitlines() if s.strip())
    return found


def _memory() -> tuple[int, int]:
    memory = psutil.virtual_memory()
    total, available = memory.total, memory.available
    if platform.system() == "Linux":
        # A container can see more physical RAM than it can actually allocate.
        base = Path("/sys/fs/cgroup")
        limit = _number(_read(base / "memory.max"))
        used = _number(_read(base / "memory.current"))
        if limit:
            total = min(total, limit)
            available = min(available, max(0, limit - (used or 0)))
    return total, available


def cpu_capacity() -> int:
    count = os.cpu_count() or 1
    if hasattr(os, "sched_getaffinity"):
        try:
            count = min(count, len(os.sched_getaffinity(0)))
        except OSError:
            pass
    try:
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text("ascii").split()
        count = min(count, int(quota) // int(period))
    except (OSError, ValueError, ZeroDivisionError):
        pass
    return max(1, count - (1 if count >= 4 else 0))


def _fit(item, hw: dict, installed=False, received=0, limits=None) -> dict:
    def verdict(level, reason):
        return {"level": level, "reason": reason}

    if not installed and hw["disk"] < item.size - received + _HEADROOM:
        return verdict("unlikely", "Insufficient disk space including a 256 MiB reserve.")
    if item.repo.lower() == zimage_library.REPO.lower():
        return verdict(
            "unknown",
            f"ComfyUI · {zimage_library.TOTAL_SIZE / _GIB:.1f} GiB across three files. "
            "GPU recommended. Memory use depends on resolution, precision and offloading.",
        )
    if item.category not in ("gguf", "checkpoints"):
        return verdict("unknown", "Component only. Memory depends on the complete workflow.")
    flux = item.repo.lower() in _FLUX_REPOS
    if flux and not hw.get("gpus"):
        return verdict("unknown", "ComfyUI only. A capable GPU is recommended for FLUX.1.")
    available = hw.get("available")
    if not hw.get("ram") or available is None:
        return verdict("unknown", "Available memory could not be measured.")
    if item.category == "gguf":
        limits = limits or chat_limits.describe(item.size)
        need = limits["bytes"]
        budget, capacity, label = available, hw["ram"], "RAM"
        detail = f"CPU estimate at a {limits['context']:,}-token context"
    elif (
        not flux
        and item.kind == "image"
        and hw.get("sd_cli")
        and (hw.get("sd_cpu") or not hw["gpus"])
    ):
        need = item.size + max(3 * _GIB, item.size // 2)
        budget, capacity, label = available, hw["ram"], "RAM"
        detail = "CPU estimate at 512 × 512. Rendering can be slow"
    else:
        # Batch one, ordinary image/audio inference. Never add system RAM to
        # shared GPU memory, or aggregate VRAM across separate devices.
        if item.kind not in ("image", "audio"):
            return verdict("unknown", "Memory depends on workflow, resolution and duration.")
        need = item.size + max(2 * _GIB, item.size // 2)
        if any(g["unified"] for g in hw["gpus"]):
            budget, capacity, label = available, hw["ram"], "shared memory"
        else:
            usable = [g for g in hw["gpus"] if g["free"] is not None and g["vram"]]
            if not usable:
                totals = [g["vram"] for g in hw["gpus"]]
                if totals and all(totals) and max(totals) < need:
                    return verdict(
                        "unlikely",
                        f"~{need / _GIB:.1f} GiB estimated, "
                        f"{max(totals) / _GIB:.1f} GiB VRAM total. Offload may help.",
                    )
                return verdict(
                    "unknown", "Free GPU memory is unknown. CPU offload may be possible."
                )
            gpu = max(usable, key=lambda g: g["free"])
            budget, capacity, label = gpu["free"], gpu["vram"], "VRAM"
            if available < 2 * _GIB:
                return verdict("tight", "Less than 2 GiB of host memory is available.")
        detail = "Batch-one estimate, workflow dependent"
    reason = f"{detail} · ~{need / _GIB:.1f} GiB {label} needed, {budget / _GIB:.1f} free."
    if need > capacity:
        return verdict("unlikely", reason + " Offload may help.")
    if need > budget * 0.85:
        return verdict("tight", reason + " Close other apps first.")
    return verdict("likely", reason)


_REPO = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,95}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,95}")
_SEGMENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+-]{0,179}")
_SHA = re.compile(r"[0-9a-f]{64}")
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", re.IGNORECASE)


def _repo_ok(repo):
    return (
        isinstance(repo, str)
        and _REPO.fullmatch(repo)
        and ".." not in repo
        and "--" not in repo
        and not any(p.endswith((".", "-", ".git")) for p in repo.split("/"))
    )


def _file_ok(filename):
    return (
        isinstance(filename, str)
        and len(filename) < 512
        and ".." not in filename
        and all(
            _SEGMENT.fullmatch(p) and not p.endswith(".") and not _RESERVED.fullmatch(p)
            for p in filename.split("/")
        )
        and filename.lower().endswith((".gguf", ".safetensors"))
        and not re.search(r"-\d+-of-\d+\.", filename, re.IGNORECASE)
    )


def _kind(repo, pipeline):
    if repo.lower() in _KINDS:
        return _KINDS[repo.lower()]
    if pipeline in ("text-generation", "conversational", "image-text-to-text"):
        return "chat"
    if pipeline in ("text-to-image", "image-to-image", "inpainting"):
        return "image"
    if pipeline in ("text-to-video", "image-to-video", "video-to-video"):
        return "video"
    if pipeline in ("text-to-audio", "text-to-speech", "audio-to-audio"):
        return "audio"
    return "other"


def _rank(entry):
    rank = {"likely": 0, "tight": 1, "unknown": 2, "unlikely": 3}
    name = entry["file"].split("/")[-1]
    priority = _WAN_STARTER.index(name) if name in _WAN_STARTER else len(_WAN_STARTER)
    return (
        rank[entry["fit"]["level"]],
        priority,
        entry["category"] not in ("gguf", "checkpoints"),
        "q4_k_m" not in name.lower(),
        entry["size"],
    )


@dataclass(frozen=True)
class _Artifact:
    repo: str
    revision: str
    file: str
    size: int
    sha256: str
    kind: str
    license: str

    def __post_init__(self):
        if self.repo == LOCAL_SOURCE:
            valid_source = local_checkpoint(self.repo, self.revision, self.file, self.kind)
        else:
            valid_source = (
                _repo_ok(self.repo)
                and _file_ok(self.file)
                and re.fullmatch("[0-9a-f]{40}", self.revision)
            )
        if (
            not valid_source
            or not _SHA.fullmatch(self.sha256)
            or type(self.size) is not int
            or not 8 < self.size < 2**63
            or self.kind not in ("chat", "image", "video", "audio", "other", "lora")
            or not isinstance(self.license, str)
            or len(self.license) > 100
        ):
            raise ValueError("Invalid file metadata.")

    @property
    def id(self):
        fields = (self.repo, self.revision, self.file, self.size, self.sha256, self.kind)
        return hashlib.sha256(json.dumps(fields).encode()).hexdigest()

    @property
    def format(self):
        return self.file.rsplit(".", 1)[1].lower()

    @property
    def category(self):
        parts = self.file.lower().split("/")
        name = parts[-1]
        if self.format == "gguf":
            if self.kind == "chat" and not re.search(r"mmproj|projector|adapter|lora|-be\.", name):
                return "gguf"
            return "unclassified"
        return safetensors_category(self.repo, self.file, self.kind)

    @property
    def local_name(self):
        if self.repo == LOCAL_SOURCE:
            return local_checkpoint_name(self.file, self.id)
        stem = self.file.split("/")[-1].rsplit(".", 1)[0][:100]
        if self.repo.lower() == "google-t5/t5-base" and self.file == "model.safetensors":
            stem = "t5-base"
        return f"{stem}-{self.id[:16]}.{self.format}"

    def _preset(self, presets):
        if self.kind == "image":
            for model in presets:
                if (
                    self.repo.lower() == model.repo.lower()
                    and self.file == model.filename
                    and self.size == model.size
                    and self.sha256 == model.sha256
                ):
                    return model.variant
        return ""

    @property
    def flux_variant(self):
        return self._preset(_FLUX_REPOS.values())

    @property
    def turbo_variant(self):
        return self._preset(_TURBO)

    @property
    def z_image(self):
        if self.repo.lower() != zimage_library.REPO.lower() or self.kind not in ("image", "other"):
            return False
        part = zimage_library.PARTS.get(self.category)
        return part is not None and (self.file, self.size, self.sha256) == part

    def describe(self, hw, path=None, *, received=0, limits=None):
        details = {"limits": limits} if limits else {}
        if received:
            details["received"] = received
        if self.repo == LOCAL_SOURCE:
            details["source"] = LOCAL_SOURCE
        if self.z_image:
            details.update(zImage=True, comfy_only=True)
        if self.kind == "image" and self.category == "checkpoints":
            details.update(_checkpoint_details(path, self.flux_variant, self.turbo_variant))
            details["comfy_only"] = details["family"] not in SD_CHECKPOINTS
        elif path is not None and self.category == "loras":
            details["family"] = inspect_file(path)
        return {
            **asdict(self),
            **details,
            "kind": "image" if self.kind == "lora" or self.z_image else self.kind,
            "id": self.id,
            "format": self.format,
            "category": self.category,
            "installed": path is not None,
            "fit": _fit(self, hw, path is not None, received, limits),
            "local_name": self.local_name,
            "path": str(path) if path else None,
        }


# Authorize individual download hosts, not the entire hf.co namespace.
_HOSTS = {
    "huggingface.co",
    "cdn-lfs.huggingface.co",
    "cdn-lfs.hf.co",
    "cdn-lfs-us-1.hf.co",
    "cdn-lfs-eu-1.hf.co",
    "cas-bridge.xethub.hf.co",
    "us.aws.cdn.hf.co",
    "eu.aws.cdn.hf.co",
}


def _check_url(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc.lower() not in _HOSTS:
        raise RuntimeError("The model host redirected outside the approved HTTPS origins.")


class _ModelTLS(urllib.request.HTTPSHandler):
    def https_open(self, req):
        # urllib uses this handler for each hop, including approved delivery hosts.
        _check_url(req.full_url)
        destination(urllib.parse.urlsplit(req.full_url).hostname, proxy=None)
        return super().https_open(req)


class _Redirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, cancelled):
        self.cancelled = cancelled

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _cancel(self.cancelled)
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url, cancelled=lambda: False, *, offset=0):
    _cancel(cancelled)
    _check_url(url)
    request = urllib.request.Request(
        url, headers={"User-Agent": "Aether/1", "Accept-Encoding": "identity"}
    )
    if offset:
        request.add_header("Range", f"bytes={offset}-")
    try:
        https = _ModelTLS(context=tls_context())
        response = urllib.request.build_opener(https, _Redirect(cancelled)).open(
            request, timeout=20
        )
    except urllib.error.HTTPError as error:
        error.close()
        if offset and error.code == 416:
            raise RuntimeError(RESUME_ERROR) from None
        if error.code in (401, 403, 404):
            raise RuntimeError(
                "Model not found or access restricted. Choose a public, ungated repository."
            ) from None
        raise RuntimeError(f"Hugging Face returned HTTP {error.code}.") from None
    except (OSError, http.client.HTTPException, ValueError):
        raise RuntimeError("Unable to connect securely to Hugging Face.") from None
    if offset and response.status != 206:
        response.close()
        raise RuntimeError(RESUME_ERROR)
    if (not offset and response.status != 200) or response.headers.get(
        "Content-Encoding", "identity"
    ) != "identity":
        response.close()
        raise RuntimeError("The server did not return an unencoded, complete file.")
    return response


def _artifacts(repo, data):
    if not isinstance(data, dict) or str(data.get("id")).lower() != repo.lower():
        raise ValueError("Repository identity mismatch. Use the canonical owner/name.")
    if data.get("gated") or data.get("private") or data.get("disabled"):
        raise ValueError("Only public, ungated repositories are supported.")
    card = data.get("cardData") or {}
    terms = card.get("license") if isinstance(card, dict) else None
    if repo.lower() in _FLUX_REPOS and terms == "other":
        terms = card.get("license_name", terms)
    if repo.lower() in _TURBO_REPOS and terms in (None, "other"):
        terms = "Review LICENSE.md on Hugging Face"
    if isinstance(terms, list):
        terms = ", ".join(filter(lambda s: isinstance(s, str), terms))
    if not isinstance(terms, str) or not terms.isprintable() or len(terms) > 100:
        terms = "Check model card"
    kind = _kind(repo, data.get("pipeline_tag"))
    gguf = data.get("gguf")
    # Some GGUF-only repositories supply the architecture in lieu of a
    # pipeline tag. Metadata is advisory. Only a runtime test confirms fit.
    if (
        kind == "other"
        and not data.get("pipeline_tag")
        and isinstance(gguf, dict)
        and gguf.get("architecture")
        in ("llama", "qwen2", "qwen3", "gemma", "gemma2", "gemma3", "phi3")
    ):
        kind = "chat"
    siblings = data.get("siblings")
    if not siblings or not isinstance(siblings, list):
        raise ValueError("Missing file metadata.")
    # A single adapter in a LoRA-tagged repository can have an arbitrary
    # filename. Never reclassify a whole mixed repository based on its tags.
    tags = data.get("tags")
    lone_adapter = (
        kind in ("image", "other")
        and isinstance(tags, list)
        and "lora" in tags
        and sum(
            1
            for sibling in siblings
            if isinstance(sibling, dict)
            and isinstance(sibling.get("rfilename"), str)
            and sibling["rfilename"].lower().endswith(".safetensors")
        )
        == 1
    )
    for entry in siblings:
        if not isinstance(entry, dict) or not _file_ok(entry.get("rfilename")):
            continue
        lfs = entry.get("lfs")
        if not isinstance(lfs, dict) or lfs.get("size") != entry.get("size"):
            continue
        item_kind = kind
        filename = entry["rfilename"]
        if (
            lone_adapter
            and "/" not in filename
            and filename.lower().endswith(".safetensors")
            and safetensors_category(repo, filename, kind) in ("checkpoints", "unclassified")
        ):
            item_kind = "lora"
        try:
            item = _Artifact(
                data["id"],
                data["sha"],
                entry["rfilename"],
                entry["size"],
                lfs["sha256"],
                item_kind,
                terms,
            )
        except (KeyError, TypeError, ValueError):
            continue
        if item.repo.lower() in _FLUX_REPOS and not item.flux_variant:
            continue
        if item.repo.lower() in _TURBO_REPOS and not item.turbo_variant:
            continue
        if item.repo.lower() == zimage_library.REPO.lower() and not item.z_image:
            continue
        if item.category != "unclassified":
            yield item


def _check_magic(item, header):
    if item.format == "gguf":
        if header[:4] == b"GGUF" and int.from_bytes(header[4:8], "little") in (2, 3):
            return
    elif header[8:9] == b"{" and 0 < int.from_bytes(header[:8], "little") <= min(
        item.size - 8, 100_000_000
    ):
        return
    raise ValueError("The content does not match the expected model format.")


def _cancel(cancelled):
    if cancelled():
        raise OperationCancelled()


def _stream(item, source, output, progress, cancelled, offset=0):
    check_response(source, offset, item.size)
    count = offset
    progress(count, item.size)
    header = bytearray()
    while True:
        _cancel(cancelled)
        block = source.read(_MIB)
        if not block:
            break
        if not offset and len(header) < 9:
            header.extend(block[: 9 - len(header)])
            if len(header) == 9:
                _check_magic(item, header)
        count += len(block)
        if count > item.size:
            output.truncate(offset)
            raise ValueError("Model exceeds its advertised size.")
        output.write(block)
        progress(count, item.size)
    _cancel(cancelled)
    if count != item.size:
        # A premature EOF on a declared body is a transport interruption. A
        # shorter, otherwise complete body with no length is a size mismatch.
        if source.headers.get("Content-Length") is None:
            output.truncate(offset)
            raise ValueError("Download size differs from the model metadata.")
        raise RuntimeError("The download was interrupted. Check Installed for saved progress.")


def _file_state(uid, weight, manifest):
    identity = [uid]
    shared = False
    for info in (weight, manifest):
        if not stat.S_ISREG(info.st_mode) or (
            getattr(info, "st_file_attributes", 0) & UNAVAILABLE_ATTRIBUTES
        ):
            raise ValueError("Unexpected model file or metadata link.")
        shared |= info.st_nlink != 1
        identity.extend(
            (
                info.st_dev,
                info.st_ino,
                info.st_size,
                info.st_mtime_ns,
                info.st_ctime_ns,
                info.st_nlink,
            )
        )
    return {"stamp": hashlib.sha256(json.dumps(identity).encode()).hexdigest(), "shared": shared}


def inventory_revision(records):
    """Bind a removal approval to all the records used in its impact review."""
    return hashlib.sha256(json.dumps(sorted(records)).encode()).hexdigest()


def _regular(path: Path, directory=False) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    check = stat.S_ISDIR if directory else stat.S_ISREG
    if not check(info.st_mode) or getattr(info, "st_file_attributes", 0) & UNAVAILABLE_ATTRIBUTES:
        raise ValueError("Unexpected link or special file in model storage.")
    return True


@contextlib.contextmanager
def _temporary(folder: Path, suffix: str):
    """Permit an explicit close before a Windows rename or child process read."""
    with tempfile.NamedTemporaryFile(dir=folder, suffix=suffix, delete=False) as tmp:
        try:
            yield tmp
        finally:
            tmp.close()
            Path(tmp.name).unlink(missing_ok=True)


def _write_private(path: Path, content: str):
    _regular(path)
    with _temporary(path.parent, ".part") as tmp:
        tmp.write(content.encode("utf-8"))
        tmp.close()
        os.replace(tmp.name, path)


def _llama_request(method, path, payload=None, key=None, timeout=1, *, worker=0):
    connection = http.client.HTTPConnection(_HOST, _PORT + worker, timeout=timeout)
    try:
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = "Bearer " + key
        connection.request(
            method, path, body=json.dumps(payload) if payload else None, headers=headers
        )
        response = connection.getresponse()
        return response.status, response.read(64 * 1024)
    finally:
        connection.close()


def _smoke_test(proc, key, cancelled, *, worker=0):
    deadline = time.monotonic() + 120
    while True:
        _cancel(cancelled)
        if proc.poll() is not None:
            raise RuntimeError(
                "llama-server exited. Check the model, available memory and llama.cpp version."
            )
        if time.monotonic() >= deadline:
            raise RuntimeError("llama-server did not become ready within two minutes.")
        try:
            code, _ = _llama_request("GET", "/health", worker=worker)
            if code == 200:
                break
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(0.25)
    payload = {
        "model": _MODEL,
        "messages": [{"role": "user", "content": "Hello"}],
        "max_tokens": 1,
        "stream": False,
    }
    path = "/v1/chat/completions"
    if _llama_request("POST", path, payload, worker=worker)[0] not in (401, 403):
        raise RuntimeError("llama-server did not enforce authentication.")
    _cancel(cancelled)
    code, result = _llama_request("POST", path, payload, key, timeout=60, worker=worker)
    reply = json.loads(result) if code == 200 else {}
    choices = reply.get("choices")
    if (
        not isinstance(choices, list)
        or not choices
        or not isinstance(choices[0], dict)
        or not isinstance(choices[0].get("message"), dict)
        or reply.get("usage", {}).get("completion_tokens") != 1
    ):
        raise RuntimeError("The local model did not pass a one-token chat test.")
    _cancel(cancelled)


class _ImageFile(NamedTuple):
    category: str
    path: Path
    uid: str = ""
    digest: str = ""
    kind: str = "image"
    flux_variant: str = ""
    turbo_variant: str = ""
    family: str = ""

    def component(self) -> Component:
        return Component.inspect(self.category, self.path, self.uid, self.digest, self.family)


class ModelHub:
    """One dedicated library and one managed runtime.

    The UI may display catalog entries offline. Only a live lookup creates
    selectable download IDs. A caller must obtain separate consent for network
    access, downloading, deleting a file and launching a local process.
    """

    def __init__(self, root: Path, *, worker: int = 0, threads: int = 1):
        if type(worker) is not int or not 0 <= worker <= COMMITTEE_LIMIT:
            raise ValueError("Invalid model worker.")
        if type(threads) is not int or not 1 <= threads <= 32:
            raise ValueError("Invalid CPU allocation.")
        self._worker = worker
        self._threads = threads
        self.root = Path(root).expanduser().absolute()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        _regular(self.root, directory=True)
        self._lock = threading.RLock()
        self._writer = threading.Lock()
        self._offers = {}
        self._presets_checked = {}
        self._process = self._model_id = self._key = self._limits = None
        self._tested = False
        self._gpu_time, self._gpus = float("-inf"), []
        self.comfy_config = self.root / "aether_paths.yaml"
        self._limits_file = self.root / "chat-limits.json"
        if worker:
            # A short-lived committee worker only reads the existing library.
            return
        for name in (*COMFY_FOLDERS, ".index", "gguf"):
            self._folder(name)
        config = (
            "aether:\n  base_path: "
            + json.dumps(str(self.root), ensure_ascii=False)
            + "\n"
            + "".join(f"  {name}: {name}\n" for name in COMFY_FOLDERS)
        )
        if not _regular(self.comfy_config) or _read(self.comfy_config) != config.strip():
            _write_private(self.comfy_config, config)

    def _folder(self, name):
        _regular(self.root, directory=True)
        folder = self.root / name
        folder.mkdir(mode=0o700, exist_ok=True)
        _regular(folder, directory=True)
        return folder

    def hardware(self) -> dict:
        """Return local measurements in bytes, with null for unavailable data."""
        total, available = _memory()
        cpu = platform.processor() or platform.machine()
        if platform.system() == "Linux":
            match = re.search(
                r"^model name\s*:\s*(.+)$", _read(Path("/proc/cpuinfo")), re.MULTILINE
            )
            if match:
                cpu = match[1]
        if time.monotonic() - self._gpu_time >= 10:
            self._gpus = _graphics()
            self._gpu_time = time.monotonic()
        missing_runtime = []
        renderer = _tool("sd-cli", missing_runtime=missing_runtime)
        chat = _tool("llama-server", missing_runtime=missing_runtime)
        # Estimate the bundled x64 CPU default. Studio can select a supported GPU.
        cpu_renderer = bool(
            renderer
            and getattr(sys, "frozen", False)
            and hasattr(sys, "_MEIPASS")
            and renderer.parent == Path(sys._MEIPASS) / "diffusion"
            and platform.system() in ("Linux", "Windows")
        )
        return {
            "os": platform.system(),
            "arch": platform.machine(),
            "cpu": cpu,
            "cores": os.cpu_count(),
            "ram": total,
            "available": available,
            "disk": shutil.disk_usage(self.root).free,
            "gpus": list(self._gpus),
            "llama_server": bool(chat),
            "missing_runtime": missing_runtime,
            "sd_cli": bool(renderer),
            "sd_cpu": cpu_renderer,
            "root": str(self.root),
            "checkpoint_folder": str(self.root / "checkpoints"),
            "comfy_config": str(self.comfy_config),
        }

    def catalog(self) -> list[dict]:
        hw = self.hardware()
        return [{**item._asdict(), "fit": _fit(item, hw)} for item in _CATALOG]

    def _manifest(self, model_id):
        if not isinstance(model_id, str) or not _SHA.fullmatch(model_id):
            raise ValueError("Invalid model identifier.")
        return self._folder(".index") / (model_id + ".json")

    def _path(self, item):
        if item.category == "unclassified":
            raise ValueError("Unsupported model component.")
        return self._folder(item.category) / item.local_name

    def _installed(self, model_id):
        manifest = self._manifest(model_id)
        if not _regular(manifest) or manifest.stat().st_size > 8192:
            raise ValueError("No matching installed model.")
        try:
            item = _Artifact(**json.loads(_read(manifest)))
        except (TypeError, ValueError, RecursionError):
            raise ValueError("Invalid local model metadata.") from None
        if item.id != model_id:
            raise ValueError("Local model identity mismatch.")
        path = self._path(item)
        if item.format == "safetensors" and not item.z_image and not _regular(path):
            # Older libraries routed some adapters and VAEs to checkpoints.
            # Keep those files usable without silently moving the user's data.
            previous = "loras" if "lora" in item.file.lower().split("/")[-1] else "checkpoints"
            if previous != item.category:
                path = self._folder(previous) / item.local_name
        if not _regular(path) or path.stat().st_size != item.size:
            raise ValueError("Missing or truncated model file.")
        return item, path

    def _describe(self, item, hw, path):
        limits = self.chat_limits(item, path) if item.category == "gguf" else None
        return item.describe(hw, path, limits=limits)

    def inventory(self) -> list[dict]:
        """Validate manifests and file sizes without hashing all weights on every refresh."""
        hw = self.hardware()
        results = []
        for manifest in self._folder(".index").glob("*.json"):
            try:
                item, path = self._installed(manifest.stem)
                results.append(self._describe(item, hw, path))
            except (OSError, ValueError):
                continue
        return sorted(results, key=lambda entry: (entry["kind"], entry["file"]))

    def _saved_limits(self) -> dict:
        try:
            if not _regular(self._limits_file) or self._limits_file.stat().st_size > _MIB:
                return {}
            saved = json.loads(_read(self._limits_file))
        except (OSError, ValueError, RecursionError):
            return {}
        return saved if isinstance(saved, dict) else {}

    def chat_limits(self, item, path) -> dict:
        """The context and answer length this chat model will use at its next start."""
        return chat_limits.describe(
            item.size, chat_limits.header(path), self._saved_limits().get(item.id)
        )

    def set_chat_limits(self, model_id: str, context: int, answer: int) -> dict:
        """Save a reviewed choice. A running model keeps the limits it started with."""
        with self._writing():
            if (current := self.running()) and current["id"] == model_id:
                raise RuntimeError("Stop the model before changing its limits.")
            item, path = self._installed(model_id)
            if item.category != "gguf":
                raise ValueError("Only standalone GGUF chat models have these limits.")
            if not chat_limits.valid(context, answer, chat_limits.header(path)):
                raise ValueError("Choose a listed context and answer length for this model.")
            self._save_limits({model_id: {"context": context, "answer": answer}})
            return self.chat_limits(item, path)

    def _save_limits(self, changes):
        # Drop entries for files that were removed since the last change.
        saved = {**self._saved_limits(), **changes}
        kept = {
            uid: value
            for uid, value in saved.items()
            if _SHA.fullmatch(uid) and _regular(self._manifest(uid))
        }
        _write_private(self._limits_file, json.dumps(kept))

    def _image_files(self):
        """List managed downloads and local additions without following directory links."""
        for manifest in self._folder(".index").glob("*.json"):
            try:
                item, path = self._installed(manifest.stem)
                if item.z_image:
                    yield _ImageFile(item.category, path, item.id, item.sha256, "zimage")
                elif item.category == "checkpoints" and item.kind == "image":
                    yield _ImageFile(
                        item.category,
                        path,
                        item.id,
                        item.sha256,
                        flux_variant=item.flux_variant,
                        turbo_variant=item.turbo_variant,
                    )
                elif item.category in ("loras", "vae") and item.kind in ("image", "other", "lora"):
                    known = _DECODER_FAMILIES.get(item.repo.lower(), "")
                    yield _ImageFile(
                        item.category,
                        path,
                        item.id,
                        item.sha256,
                        family=known if item.category == "vae" else "",
                    )
                elif item.category in ("checkpoints", "loras", "vae") and item.kind in (
                    "audio",
                    "video",
                ):
                    # A ComfyUI loader can mix several media types in one list.
                    yield _ImageFile(item.category, path, item.id, item.sha256, item.kind)
            except (ValueError, OSError):
                continue
        for category in ("loras", "vae"):
            for path in self._folder(category).glob("*.safetensors"):
                if MANAGED_NAME.search(path.name):
                    continue
                yield _ImageFile(category, path)

    def image_index(
        self,
        names: dict[str, set[str]] | None = None,
        *,
        verify_flux: str = "",
        verify_turbo: str = "",
        query_zimage: bool = False,
        verify_zimage: bool = False,
        cancelled: Callable[[], bool] = lambda: False,
    ) -> dict:
        """Look up local families without building paths from client or service input."""
        if query_zimage or verify_zimage:
            _cancel(cancelled)
            files = self._zimage_set()
            if verify_zimage:
                if not files:
                    raise GenerationError("Install the complete Z-Image Turbo set and scan again.")
                self._verify_preset(
                    [file.uid for file in files.values()], cancelled, "Z-Image Turbo"
                )
            return {category: file.path.name for category, file in files.items()}
        result = {"loras": [], "vae": [], "checkpoints": []}
        for file in self._image_files():
            category, path = file.category, file.path
            if names is not None and (
                path.parent.name != category or path.name not in names.get(category, set())
            ):
                continue
            try:
                if file.kind in ("audio", "video", "zimage"):
                    if names is None:
                        continue
                    entry = {"label": path.name, "kind": file.kind}
                elif category == "checkpoints":
                    details = _checkpoint_details(path, file.flux_variant, file.turbo_variant)
                    if names is None and details["family"] not in SD_CHECKPOINTS:
                        continue
                    entry = {"id": file.uid, "label": path.name, **details}
                else:
                    entry = file.component().describe()
            except (ValueError, OSError):
                continue
            entries = result.setdefault(category, [])
            if len(entries) >= 1024:
                raise ValueError("Reduce each image component folder to 1,024 files or fewer.")
            entries.append(entry)
        for entries in result.values():
            entries.sort(key=lambda entry: entry["label"].casefold())
        if verify_flux or verify_turbo:
            rows = result["checkpoints"]
            key, label = ("fluxVariant", "FLUX.1 FP8") if verify_flux else ("turboVariant", "Turbo")
            if len(rows) != 1 or rows[0].get(key) != (verify_flux or verify_turbo):
                raise GenerationError(f"Choose the matching {label} checkpoint from Model library.")
            self._verify_preset([rows[0]["id"]], cancelled, label)
        return result

    def _zimage_set(self) -> dict[str, _ImageFile]:
        # Most libraries lack these weights. Avoid scanning their manifests
        # until all three folders have a candidate with the managed prefix.
        for category, part in zimage_library.PARTS.items():
            candidates = self._folder(category).glob(Path(part.file).stem + "-*.safetensors")
            if next(candidates, None) is None:
                return {}
        found = {}
        for file in self._image_files():
            if file.kind == "zimage":
                # Two revisions can contain the same reviewed LFS object.
                if file.category not in found or file.uid < found[file.category].uid:
                    found[file.category] = file
        return found if found.keys() == zimage_library.PARTS.keys() else {}

    def _verify_preset(self, ids, cancelled, label):
        """Check each file once per session and recheck the set after hashing."""
        with self._writing():
            try:
                files = [self._installed(uid) for uid in ids]

                def identity(item, path):
                    info = path.lstat()
                    return (
                        item.id,
                        info.st_dev,
                        info.st_ino,
                        info.st_size,
                        info.st_mtime_ns,
                        info.st_ctime_ns,
                    )

                checked = {item.sha256: identity(item, path) for item, path in files}
                for item, path in files:
                    _cancel(cancelled)
                    if self._presets_checked.get(item.sha256) != checked[item.sha256]:
                        self._verify(item, path, cancelled)
                if any(checked[item.sha256] != identity(item, path) for item, path in files):
                    raise ValueError("A model file changed during verification.")
                self._presets_checked.update(checked)
            except (OSError, ValueError):
                raise GenerationError(
                    f"{label} verification failed. Check the installed weights or download them again."
                ) from None

    def image_components(self) -> dict:
        """Only the opaque ID and display information cross the UI boundary."""
        from .render_devices import devices

        result = self.image_index()
        result["devices"] = devices(_tool("sd-cli"))
        return result

    def resolve_components(self, controls: ImageOptions) -> dict[str, Component]:
        """Resolve only selected IDs while image_model holds the library lock."""
        requested = {uid: "loras" for uid, _ in controls.loras}
        if controls.vae:
            requested[controls.vae] = "vae"
        result = {}
        if requested:
            for file in self._image_files():
                if (
                    file.kind != "image"
                    or file.category == "checkpoints"
                    or (file.uid and file.uid not in requested)
                ):
                    continue
                try:
                    component = file.component()
                except (ValueError, OSError):
                    continue
                if requested.get(component.id) == file.category:
                    result[component.id] = component
            if result.keys() != requested.keys():
                raise ValueError(
                    "An image component is unavailable. Refresh the list and reselect it."
                )
        return result

    def import_checkpoint(self, chosen: Path, progress, cancelled) -> dict:
        """Install a copy of a user-selected SD checkpoint, without Hub access."""
        with self._writing():
            try:
                _cancel(cancelled)
                source = Component.inspect("checkpoints", chosen)
                if not local_checkpoint(LOCAL_SOURCE, "", chosen.name, "image"):
                    raise ValueError("Choose a single checkpoint. Sharded files are unsupported.")
                check_local_folder(self.root)
                with tempfile.TemporaryDirectory(prefix=".checkpoint-", dir=self.root) as folder:
                    staged = Path(folder) / "weights.part"
                    digest = source.copy(staged, cancelled, progress)
                    _cancel(cancelled)
                    item = _Artifact(
                        LOCAL_SOURCE,
                        "",
                        chosen.name,
                        source.size,
                        digest,
                        "image",
                        "Review the original model license",
                    )
                    for entry in self._folder(".index").glob("*.json"):
                        _cancel(cancelled)
                        try:
                            existing, _ = self._installed(entry.stem)
                        except (OSError, ValueError):
                            continue
                        if existing.category == "checkpoints" and existing.sha256 == digest:
                            raise ValueError("This checkpoint is already in Installed.")
                    record = Path(folder) / "index.part"
                    _write_private(record, json.dumps(asdict(item)))
                    target = self._path(item)
                    manifest = self._manifest(item.id)
                    _cancel(cancelled)
                    original = staged.lstat()
                    publish_new(staged, target)
                    try:
                        publish_new(record, manifest)
                    except Exception:
                        # Only roll back the file we just published.
                        if os.path.samestat(original, target.lstat()):
                            target.unlink()
                        raise
                return {"id": item.id}
            except FileExistsError:
                raise ValueError(
                    "A matching library entry already exists. No file was replaced."
                ) from None
            except OSError:
                raise ValueError(
                    "Cannot copy this checkpoint. Check access and free disk space."
                ) from None

    def import_image_component(self, chosen: Path, category: str) -> dict:
        """Copy a local component chosen in a native file picker. Never replace a file."""
        if category not in ("loras", "vae"):
            raise ValueError("Choose a LoRA or VAE to import.")
        with self._writing():
            try:
                component = Component.inspect(category, chosen)
                if MANAGED_NAME.search(chosen.name):
                    raise ValueError("Rename the file to remove its reserved library ID suffix.")
                target = self._folder(category) / chosen.name
                component.publish(target)
                return Component.inspect(category, target).describe()
            except FileExistsError:
                raise ValueError(
                    "A component with this name already exists. Choose a new name."
                ) from None
            except OSError:
                raise ValueError(
                    "Cannot copy the component. Check local file access and storage."
                ) from None

    def _saved_download(self, uid):
        stage = Partial(self.root / ".downloads", uid)
        received = stage.received()
        try:
            item = _Artifact(**stage.fields())
        except (TypeError, ValueError, OSError, RecursionError):
            raise ValueError("Invalid saved download. Discard it in Installed.") from None
        if (
            item.id != uid
            or item.repo == LOCAL_SOURCE
            or item.category == "unclassified"
            or not 8 < received <= item.size
        ):
            raise ValueError("Invalid saved download. Discard it in Installed.")
        return item, received

    def _restore_staged(self, uid) -> bool:
        """Undo a publication cut short by a forced exit, so the file can be verified again.

        Without its index record a published file is neither installed nor offered,
        and it blocks every later attempt. Nothing is loaded or trusted here: the
        bytes return to staging and still need approval and a full SHA-256 check.
        """
        stage = Partial(self.root / ".downloads", uid)
        with contextlib.suppress(OSError, ValueError, TypeError, GenerationError):
            item = _Artifact(**stage.fields())
            if item.id != uid or item.repo == LOCAL_SOURCE:
                return False
            target, manifest = self._path(item), self._manifest(uid)
            if not os.path.lexists(target):
                return False
            with stage.publishing():
                if os.path.lexists(manifest):
                    # Everything was published. Only the staging record is left.
                    self._installed(uid)
                    if os.path.lexists(stage.data):
                        return False
                    stage.record.unlink()
                    return True
                return stage.reclaim(target, item.size)
        return False

    def partials(self) -> list[dict]:
        """List saved progress locally. Descriptors never create download offers."""
        folder = self.root / ".downloads"
        try:
            ids = Partial.ids(folder)
            if ids and self._writer.acquire(blocking=False):
                try:
                    if any([self._restore_staged(uid) for uid in ids]):
                        ids = Partial.ids(folder)
                finally:
                    self._writer.release()
        except (OSError, GenerationError):
            # Browsing works even before the first transfer or with inaccessible staging.
            # Starting or resuming still requires a validated, private directory.
            return []
        results = []
        for uid in ids:
            try:
                item, received = self._saved_download(uid)
                results.append(
                    {
                        **asdict(item),
                        "id": uid,
                        "received": received,
                        "category": item.category,
                        "local_name": item.local_name,
                    }
                )
            except (ValueError, OSError):
                # An interrupted first write can leave an incomplete pair.
                # Allow local removal, never a lookup using malformed metadata.
                with contextlib.suppress(ValueError, OSError):
                    size = Partial(folder, uid).received()
                    results.append({"id": uid, "received": size, "damaged": True})
        return results

    def discard_download(self, uid, received):
        with self._writing():
            Partial(self._folder(".downloads"), uid).discard(received)
            return {"id": uid, "discarded": True}

    def lookup(
        self, repo: str, cancelled: Callable[[], bool] = lambda: False, *, partial=None
    ) -> list[dict]:
        """Query one public repository and rank its supported files by estimated fit."""
        if not _repo_ok(repo):
            raise ValueError("Enter a Hugging Face repository as owner/name.")
        url = f"https://huggingface.co/api/models/{repo}"
        if partial is not None:
            saved, _ = self._saved_download(partial)
            if saved.repo != repo:
                raise ValueError("Review the repository for this saved download.")
            url += f"/revision/{saved.revision}"
        try:
            with _open(url + "?blobs=true", cancelled) as response:
                data = response.read(4 * _MIB + 1)
            _cancel(cancelled)
            if len(data) > 4 * _MIB:
                raise ValueError("Repository metadata is too large.")
            items = list(_artifacts(repo, json.loads(data)))
        except (OSError, http.client.HTTPException, json.JSONDecodeError, RecursionError):
            raise RuntimeError("The model catalog could not be read.") from None
        if partial is not None:
            items = [item for item in items if item.id == partial]
            if len(items) != 1:
                raise ValueError("The original revision or file no longer matches this download.")
        if not items:
            raise ValueError(
                "No supported standalone GGUF or ComfyUI SafeTensors with verified file metadata."
            )
        if len(items) > 512:
            raise ValueError("Too many model files. Choose a smaller repository.")
        hw = self.hardware()
        results = []
        saved_sizes = {
            row["id"]: row["received"] for row in self.partials() if not row.get("damaged")
        }
        with self._lock:
            for item in items:
                self._offers.pop(item.id, None)
                self._offers[item.id] = item
                with contextlib.suppress(ValueError):
                    _, path = self._installed(item.id)
                    results.append(self._describe(item, hw, path))
                    continue
                results.append(item.describe(hw, received=saved_sizes.get(item.id, 0)))
            while len(self._offers) > 2048:
                self._offers.pop(next(iter(self._offers)))
        return sorted(results, key=_rank)

    @contextlib.contextmanager
    def _writing(self):
        if not self._writer.acquire(blocking=False):
            raise RuntimeError("Wait for the current model operation to finish.")
        try:
            yield
        finally:
            self._writer.release()

    def download(
        self,
        model_id: str,
        progress: Callable[[int, int], None],
        cancelled: Callable[[], bool],
        *,
        resume: int = 0,
    ) -> dict:
        """Use a reviewed live offer. Never infer consent to resume from local files."""
        with self._writing():
            _cancel(cancelled)
            manifest = self._manifest(model_id)
            with self._lock:
                item = self._offers.get(model_id)
            if item is None:
                raise ValueError("Refresh the repository before downloading.")
            target = self._path(item)
            if _regular(target) or _regular(manifest):
                raise ValueError("Model already installed or conflicting file found.")
            if type(resume) is not int or not 0 <= resume <= item.size:
                raise ValueError("Review saved download progress first.")
            stage = Partial(self._folder(".downloads"), model_id)
            if resume and self._saved_download(model_id)[1] != resume:
                raise ValueError("Saved download progress changed. Review it again.")
            hw = self.hardware()
            if hw["disk"] < item.size - resume + _HEADROOM:
                raise ValueError("Not enough disk space for this model.")
            url = f"https://huggingface.co/{item.repo}/resolve/{item.revision}/{item.file}"
            metadata = json.dumps(asdict(item))
            try:
                with stage.writer(resume, item.size) as out:
                    if resume:
                        out.seek(0)
                        _check_magic(item, out.read(9))
                        out.seek(0, os.SEEK_END)
                    else:
                        _write_private(stage.record, metadata)
                    _cancel(cancelled)
                    if resume < item.size:
                        opts = {"offset": resume} if resume else {}
                        with _open(url, cancelled, **opts) as response:
                            _stream(item, response, out, progress, cancelled, resume)
                    else:
                        progress(item.size, item.size)
                    verified = stage.verify(out, item.size, item.sha256, cancelled)
                # A stop right after hashing still precedes publication. Keep
                # the staged pair to verify on the next approved attempt.
                _cancel(cancelled)
                # Another app only holds this briefly while it lists the library.
                with stage.publishing(wait=2):
                    try:
                        if _regular(self._path(item)) or _regular(self._manifest(model_id)):
                            raise ValueError("A conflicting file appeared during download.")
                        stage.check_identity(verified)
                        publish_new(stage.data, target)
                        try:
                            if os.name != "nt":
                                stage.data.unlink()
                            with _temporary(manifest.parent, ".part") as record:
                                record.write(metadata.encode("utf-8"))
                                record.close()
                                publish_new(Path(record.name), manifest)
                        except Exception:
                            if os.path.samestat(verified, target.lstat()):
                                target.unlink()
                            raise
                    finally:
                        stage.unlink_data(verified)
                        stage.record.unlink(missing_ok=True)
            except (OSError, http.client.HTTPException):
                raise RuntimeError(
                    "Could not transfer or save the model. Check the connection, disk space "
                    "and saved progress in Installed."
                ) from None
            return self._describe(item, hw, target)

    def file_state(self, model_id, path):
        """Bind a removal review to both the weight file and its index record."""
        return _file_state(model_id, path.lstat(), self._manifest(model_id).lstat())

    def _inventory_revision(self):
        # Check the same managed records as inventory, without invoking hardware
        # discovery or reading model headers while holding the writer lock.
        records = []
        for manifest in self._folder(".index").glob("*.json"):
            try:
                item, path = self._installed(manifest.stem)
                records.append((item.id, self.file_state(item.id, path)["stamp"]))
            except (OSError, ValueError):
                continue
        return inventory_revision(records)

    def remove(self, model_id: str, *, stamp=None, revision=None) -> dict:
        with self._writing():
            if (current := self.running()) and current["id"] == model_id:
                raise RuntimeError("Stop the model before removing it.")
            _, path = self._installed(model_id)
            manifest = self._manifest(model_id)
            expected = self.file_state(model_id, path)
            if expected["shared"]:
                raise ValueError("Shared files cannot be removed from the library.")
            if stamp is not None and expected["stamp"] != stamp:
                raise ValueError("This file changed. Refresh and review it again before removal.")
            if revision is not None and self._inventory_revision() != revision:
                raise ValueError("Library changed. Check remaining copies and file sets again.")
            with contextlib.ExitStack() as cleanup:
                locations = [(path, None), (manifest, None)]
                if os.name == "posix":
                    # Pin both parent directories. Never follow a substituted folder link.
                    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                    root = os.open(self.root, flags)
                    cleanup.callback(os.close, root)
                    locations = []
                    for entry in (path, manifest):
                        parent, filename = entry.relative_to(self.root).parts
                        folder = os.open(parent, flags, dir_fd=root)
                        cleanup.callback(os.close, folder)
                        locations.append((filename, folder))
                current = _file_state(
                    model_id,
                    *(
                        os.stat(name, dir_fd=folder, follow_symlinks=False)
                        for name, folder in locations
                    ),
                )
                if current != expected:
                    raise ValueError("File changed before removal. Review the library again.")
                for name, folder in locations:
                    os.unlink(name, dir_fd=folder)
            if model_id in self._saved_limits():
                with contextlib.suppress(OSError, ValueError):
                    self._save_limits({})
            return {"id": model_id, "removed": True}

    def running(self) -> dict | None:
        with self._lock:
            if self._process is None:
                return None
            if self._process.poll() is not None:
                self.stop()
                return None
            return {
                "id": self._model_id,
                "model": _MODEL,
                "port": _PORT + self._worker,
                "status": "tested" if self._tested else "starting",
                "limits": self._limits,
            }

    def local_key(self) -> str:
        """For the backend provider only. Never expose this via a route."""
        with self._lock:
            if not self.running() or not self._tested:
                raise RuntimeError("Start an installed chat model first.")
            return self._key

    @staticmethod
    def _verify(item, path, cancelled, progress=None):
        digest = hashlib.sha256()
        checked = 0
        percent = -1
        with path.open("rb") as source:
            for block in iter(lambda: source.read(4 * _MIB), b""):
                _cancel(cancelled)
                digest.update(block)
                checked += len(block)
                if progress and (current := min(99, checked * 100 // item.size)) > percent:
                    progress(current)
                    percent = current
        if digest.hexdigest() != item.sha256:
            if item.repo == LOCAL_SOURCE:
                raise ValueError(
                    "The checkpoint changed after import. Remove it and import it again."
                )
            raise ValueError("The model changed since download. Remove it and download again.")
        if progress:
            progress(100)

    @contextlib.contextmanager
    def image_model(self, model_id, cancelled, progress=None):
        """Resolve an installed model ID to a checked image checkpoint for one job."""
        with self._writing():
            item, path = self._installed(model_id)
            if (
                item.kind != "image"
                or item.category != "checkpoints"
                or item.format != "safetensors"
                or item.flux_variant
                or checkpoint_family(path) not in SD_CHECKPOINTS
            ):
                raise ValueError(
                    "Select a full SD image checkpoint. FLUX.1 presets require ComfyUI."
                )
            executable = _tool("sd-cli")
            if executable is None:
                raise RuntimeError("Install sd-cli or use a desktop build with the image runtime.")
            self._verify(item, path, cancelled, progress)
            _cancel(cancelled)
            yield executable, path

    def start(
        self,
        model_id: str,
        cancelled: Callable[[], bool] = lambda: False,
        progress: Callable[[int], None] | None = None,
    ) -> dict:
        """Recheck a download, start its local server and verify authenticated inference."""
        with self._writing():
            if self.running():
                raise RuntimeError("Stop the current chat model first.")
            item, path = self._installed(model_id)
            if item.category != "gguf":
                raise ValueError("Only standalone GGUF chat models can run in llama-server.")
            executable = _tool("llama-server")
            if executable is None:
                raise RuntimeError("Install a current llama.cpp with llama-server on PATH.")
            self._verify(item, path, cancelled, progress)
            limits = self.chat_limits(item, path)
            try:
                with socket.socket() as probe:
                    # Restart immediately even if a previous connection is in
                    # TIME_WAIT. Windows has different SO_REUSEADDR semantics.
                    if os.name == "posix":
                        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    probe.bind((_HOST, _PORT + self._worker))
                    probe.listen(1)
            except OSError:
                raise RuntimeError(f"Local port {_PORT + self._worker} is unavailable.") from None
            key = secrets.token_urlsafe(32)
            try:
                with _temporary(self.root, ".key") as tmp:
                    tmp.write((key + "\n").encode())
                    tmp.close()
                    args = [
                        str(executable),
                        "--model",
                        str(path),
                        "--alias",
                        _MODEL,
                        "--host",
                        _HOST,
                        "--port",
                        str(_PORT + self._worker),
                        "--ctx-size",
                        str(limits["context"]),
                        "--parallel",
                        "1",
                        "--offline",
                        "--no-webui",
                        "--no-cache-prompt",
                        "--api-key-file",
                        tmp.name,
                    ]
                    if self._worker:
                        # The committee budget is based on host RAM, never summed VRAM.
                        args.extend(["--n-gpu-layers", "0"])
                    threads = self._threads if self._worker else min(8, cpu_capacity())
                    args.extend(["--threads", str(threads), "--threads-batch", str(threads)])
                    _cancel(cancelled)
                    with self._lock:
                        _cancel(cancelled)
                        proc = subprocess.Popen(
                            args,
                            cwd=executable.parent,
                            env={
                                **_environment(),
                                # Otherwise the server copies earlier prompts to RAM,
                                # up to 8 GiB beyond the reviewed estimate. Older
                                # versions ignore these variables.
                                "LLAMA_ARG_CACHE_RAM": "0",
                                "LLAMA_ARG_CTX_CHECKPOINTS": "0",
                            },
                            shell=False,
                            stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                        )
                        self._process, self._model_id, self._key = proc, item.id, key
                        self._limits = limits
                        atexit.register(self.stop)
                    _smoke_test(proc, key, cancelled, worker=self._worker)
                with self._lock:
                    _cancel(cancelled)
                    if self._process is not proc or proc.poll() is not None:
                        raise RuntimeError("The model stopped during its test.")
                    self._tested = True
                    running = self.running()
                    if running is None:
                        raise RuntimeError("The model stopped immediately after its test.")
                    return running
            except (OSError, http.client.HTTPException, ValueError, AttributeError):
                raise RuntimeError(
                    "llama-server startup or the one-token chat test failed."
                ) from None
            finally:
                if not self._tested:
                    self.stop()

    def stop(self) -> None:
        with self._lock:
            if self._process and self._process.poll() is None:
                self._process.terminate()
                try:
                    self._process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._process.kill()
                    self._process.wait(timeout=5)
            self._process = self._model_id = self._key = self._limits = None
            self._tested = False
            atexit.unregister(self.stop)

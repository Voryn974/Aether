"""Discover local sd-cli backends and route a render to explicit devices."""

from __future__ import annotations

import hashlib
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .genio import GenerationError

# Raw backend expressions can split models, load RPC devices or move weights.
# Accept only enumerated accelerators from the trusted local renderer.
_NAME = re.compile(r"(?:vulkan|cuda|hip|rocm|sycl|opencl)[0-9]{1,2}|metal[0-9]{0,2}", re.ASCII)
_SOFTWARE = re.compile(r"llvmpipe|lavapipe|swiftshader|basic render|software raster|\bwarp\b", re.I)


def _runtime(cpu: Path) -> Path | None:
    """Keep the bundled CPU renderer usable without a working graphics driver."""
    root = getattr(sys, "_MEIPASS", None)
    if root and getattr(sys, "frozen", False) and sys.platform != "darwin":
        bundled = Path(root) / "diffusion"
        if cpu.parent == bundled:
            gpu = bundled.parent / "diffusion-gpu"
            if gpu.is_symlink() or getattr(gpu, "is_junction", lambda: False)():
                return None
            if os.name == "nt":
                # The Vulkan engine links the driver loader at process startup.
                # Avoid a Windows missing-DLL dialog on CPU-only machines.
                system = Path(os.environ.get("SYSTEMROOT", "")) / "System32"
                if not system.is_absolute() or not (system / "vulkan-1.dll").is_file():
                    return None
            cpu = gpu / cpu.name
    try:
        if not cpu.is_absolute() or str(cpu).startswith(("//", "\\\\")):
            return None
        if os.name == "nt" and cpu.suffix.lower() != ".exe":
            return None
        info = cpu.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not os.access(cpu, os.X_OK)
        ):
            return None
    except (OSError, ValueError):
        return None
    return cpu


def _parse(output: str) -> dict[str, tuple[str, str]]:
    found = {}
    for line in output.splitlines():
        key, sep, text = line.partition("\t")
        uid = key.lower()
        if not sep or not key.isascii() or not _NAME.fullmatch(uid):
            continue
        label = " ".join("".join(ch for ch in text if ch.isprintable()).split())[:100]
        if not label or _SOFTWARE.search(label):
            continue
        found.setdefault(uid, (key, label))
    return found


def _device_id(slot: str, label: str) -> str:
    """Bind a selection to the displayed card as well as its backend slot."""
    return slot + "-" + hashlib.sha256(label.encode()).hexdigest()[:16]


def _validate_device(uid: str) -> None:
    if uid == "cpu":
        return
    slot, _, signature = uid.partition("-") if isinstance(uid, str) else ("", "", "")
    if not _NAME.fullmatch(slot) or not re.fullmatch("[0-9a-f]{16}", signature):
        raise GenerationError("Choose a listed local render device for each stage.")


def _scan(program: Path) -> dict[str, tuple[str, str]]:
    from .diffusion import _environment

    try:
        with tempfile.TemporaryDirectory(prefix="aether-devices-") as tmp:
            result = subprocess.run(
                [str(program), "--list-devices"],
                cwd=tmp,
                env=_environment(Path(tmp)),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=12,
                shell=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
    except (OSError, subprocess.SubprocessError):
        return {}
    parsed = _parse(result.stdout[:65536].decode("utf-8", "replace"))
    return {_device_id(slot, pair[1]): pair for slot, pair in parsed.items()}


def devices(cpu_executable: Path | None) -> list[dict]:
    """Advertise only working runtime backends, independently of OS hardware estimates."""
    result = [{"id": "cpu", "label": "CPU", "gpu": False}]
    engine = _runtime(cpu_executable) if cpu_executable else None
    if engine:
        for uid, (key, label) in _scan(engine).items():
            result.append({"id": uid, "label": f"GPU · {label} ({key})", "gpu": True})
    return result


_FIELDS = {
    "threads",
    "ram",
    "vram",
    "encoder",
    "decoder",
    "offload",
    "attention",
    "segmented",
    "batchedCfg",
    "loraApply",
    "tileSize",
    "tileOverlap",
}


def _tuning(compute: dict, *, tiled: bool, gpu: bool) -> list[str]:
    """Translate only supported options to literal, separate arguments."""
    args = []
    threads = compute.get("threads", 0)
    if type(threads) is not int or not 0 <= threads <= 256:
        raise GenerationError("Use 0 for automatic CPU threads or enter 1 to 256.")
    if threads:
        args.extend(["--threads", str(threads)])
    for key, maximum in (("ram", 4096), ("vram", 512)):
        amount = compute.get(key, 0)
        if type(amount) not in (int, float) or (amount != 0 and not 0.25 <= amount <= maximum):
            raise GenerationError(f"Use 0 or 0.25 to {maximum} GiB for {key.upper()}.")
        if amount:
            args.extend(["--max-" + key, str(amount)])
    offload = compute.get("offload", False)
    if type(offload) is not bool:
        raise GenerationError("Choose whether to keep weights in system memory.")
    if not gpu and (compute.get("vram") or offload):
        raise GenerationError("Select a GPU to adjust VRAM or offload model weights.")
    if offload:
        args.append("--offload-to-cpu")
    for key, flag, accepted in (
        ("attention", "--attn-type", ("auto", "flash", "off")),
        ("segmented", "--segmented-compute", ("auto", "on", "off")),
        ("batchedCfg", "--batched-cfg", ("auto", "on", "off")),
        ("loraApply", "--lora-apply-mode", ("auto", "merge", "forward")),
    ):
        setting = compute.get(key, "auto")
        if setting not in accepted:
            raise GenerationError("Choose one of the listed advanced processing options.")
        if setting != "auto":
            args.extend([flag, setting])
    size, overlap = compute.get("tileSize", 256), compute.get("tileOverlap", 0.5)
    if (
        type(size) is not int
        or size not in range(128, 513, 64)
        or type(overlap) not in (int, float)
        or not 0 <= overlap <= 0.75
    ):
        raise GenerationError("Use 128–512 px tiles in steps of 64 and overlap between 0 and 0.75.")
    if tiled:
        args.extend(["--vae-tile-size", str(size), "--vae-tile-overlap", str(overlap)])
    elif size != 256 or overlap != 0.5:
        raise GenerationError("Enable VAE tiling to customize the tile dimensions.")
    return args


def arguments(
    cpu_executable: Path, device: str, compute: dict, *, tiled: bool
) -> tuple[Path, list[str]]:
    """Recheck all devices together before rendering. Never replace a missing GPU with CPU."""
    if not isinstance(compute, dict) or compute.keys() - _FIELDS:
        raise GenerationError("Unsupported advanced device settings.")
    assignments = {"diffusion": device}
    for field, part in (("encoder", "clip"), ("decoder", "vae")):
        override = compute.get(field, "")
        assignments[part] = device if override == "" else override
    for uid in assignments.values():
        _validate_device(uid)
    gpu = any(uid != "cpu" for uid in assignments.values())
    tuning = _tuning(compute, tiled=tiled, gpu=gpu)
    if not gpu:
        return cpu_executable, ["--backend", "cpu", *tuning]
    engine = _runtime(cpu_executable)
    current = _scan(engine) if engine else {}
    current["cpu"] = ("cpu", "CPU")
    if engine is None or not all(uid in current for uid in assignments.values()):
        raise GenerationError("GPU unavailable. Refresh devices, check your driver or choose CPU.")
    if len(set(assignments.values())) == 1:
        backend = current[device][0]
    else:
        backend = ",".join(f"{stage}={current[uid][0]}" for stage, uid in assignments.items())
    return engine, ["--backend", backend, *tuning]


def submit_check(hub, jobs, payload: dict) -> str:
    """Measure one approved local render. Only timings and a digest leave the worker."""
    from . import diffusion

    if set(payload) != {"model", "device", "size", "confirm"}:
        raise ValueError("A render check accepts only a checkpoint, device, size and approval.")
    model, device, size = payload["model"], payload["device"], payload["size"]
    if not isinstance(model, str) or not re.fullmatch("[a-f0-9]{64}", model):
        raise ValueError("Choose an installed image checkpoint.")
    _validate_device(device)
    if type(size) is not int or size not in (256, 384, 512, 768, 1024):
        raise ValueError("Choose a listed resolution for the render check.")
    if payload["confirm"] != f"{model}:{device}:{size}":
        raise ValueError("Approve the selected model, device and resolution for this check.")
    if any(jobs.active(channel) for channel in ("committee", "runtime", "download")):
        raise ValueError("Finish the active model operation before checking render speed.")

    def measure(report, cancelled):
        def verified(percent):
            report(percent * 0.0015, f"Verifying checkpoint · {percent}%")

        options = {
            "device": device,
            "width": size,
            "height": size,
            "steps": 2,
            "cfg": 1,
            "seed": 42,
            "sampler": "euler",
            "scheduler": "simple",
        }
        report(0, "Verifying the checkpoint…")
        start = time.perf_counter()
        with hub.image_model(model, cancelled, verified) as (executable, checkpoint):
            rendering = time.perf_counter()
            image = diffusion.generate(
                executable,
                checkpoint,
                "Blue mountains above a still lake, early morning light, watercolor",
                options,
                report,
                cancelled,
            )
            end = time.perf_counter()
        if cancelled():
            raise GenerationError("Render check stopped.")
        if end <= rendering or rendering < start:
            raise GenerationError("No reliable timing was available. Try again.")
        # generate has validated the PNG and its dimensions, then removed the
        # temporary files. Do not enter the gallery or keep image bytes in Jobs.
        return {
            "model": model,
            "device": device,
            "size": size,
            "verifySeconds": rendering - start,
            "renderSeconds": end - rendering,
            "totalSeconds": end - start,
            "stepsPerSecond": options["steps"] / (end - rendering),
            "imagesPerMinute": 60 / (end - start),
            "sha256": hashlib.sha256(image["data"]).hexdigest(),
        }

    return jobs.submit("media", "", measure)

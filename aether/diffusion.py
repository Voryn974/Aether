"""Render one image using a caller-verified checkpoint and trusted sd-cli."""

from __future__ import annotations

import os
import re
import secrets
import stat
import subprocess
import tempfile
import time
import unicodedata
from collections.abc import Callable
from pathlib import Path

from . import png
from .genio import GenerationError

_OPTIONS = {"width", "height", "steps", "cfg", "seed", "negative"}
_PNG = png.SIGNATURE
_MAX_OUTPUT = 8 << 20
_TIMEOUT = 1800
_REFERENCE = re.compile(
    r"[<>/\\@{}]|(?:^|\s)--[a-z]|\b(?:embedding|lora|lyco|https?|ftp|smb|data|file|rpc|hf|script)\s*:"
    r"|\b[a-z]:\S|\.(?:safetensors|ckpt|gguf|dgl)\b",
    re.IGNORECASE,
)


def _plain(value, required=False) -> str:
    if not isinstance(value, str) or len(value) > 4096 or (required and not value.strip()):
        raise GenerationError("Use plain image prompts of up to 4,096 characters.")
    normalized = unicodedata.normalize("NFKC", value)
    if _REFERENCE.search(normalized) or any(
        unicodedata.category(ch) in {"Cc", "Cf", "Cs"} and ch not in "\n\r\t" for ch in normalized
    ):
        raise GenerationError("Use plain text without paths, URLs, tags or model directives.")
    return value


def _settings(options: dict) -> dict:
    if not isinstance(options, dict) or options.keys() - _OPTIONS:
        raise GenerationError("Unsupported local image settings.")
    values = {"width": 512, "height": 512, "steps": 24, "cfg": 7, "seed": -1, **options}
    for key in ("width", "height"):
        n = values[key]
        if type(n) is not int or not 256 <= n <= 1024 or n % 8:
            raise GenerationError("Use dimensions between 256 and 1024 in multiples of 8.")
    if type(values["steps"]) is not int or not 1 <= values["steps"] <= 100:
        raise GenerationError("Choose 1–100 steps.")
    if type(values["cfg"]) not in (int, float) or not 0 <= values["cfg"] <= 30:
        raise GenerationError("Choose a guidance scale from 0 to 30.")
    if type(values["seed"]) is not int or not -1 <= values["seed"] <= 4294967295:
        raise GenerationError("Use -1 for a random seed or an integer from 0 to 4294967295.")
    if values["seed"] == -1:
        values["seed"] = secrets.randbits(32)
    return values


def _regular(path: Path) -> bool:
    if not path.is_absolute() or str(path).startswith(("//", "\\\\")):
        return False
    attrs = path.lstat()
    return stat.S_ISREG(attrs.st_mode) and not (
        getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _args(executable: Path, checkpoint: Path, values: dict) -> list[str]:
    # No free-form flags, model directives, scripts, remote backends or previews.
    return [
        str(executable),
        "--mode",
        "img_gen",
        "--model",
        str(checkpoint),
        "--prompt-file",
        "positive.txt",
        "--negative-prompt-file",
        "negative.txt",
        "--output",
        "result.png",
        "--batch-count",
        "1",
        "--preview",
        "none",
        "--disable-image-metadata",
        "--log-level",
        "error",
        "--mmap",
        "--width",
        str(values["width"]),
        "--height",
        str(values["height"]),
        "--steps",
        str(values["steps"]),
        "--cfg-scale",
        str(values["cfg"]),
        "--seed",
        str(values["seed"]),
    ]


def _environment(work: Path) -> dict:
    allowed = (
        "SYSTEMROOT",
        "WINDIR",
        "CUDA_VISIBLE_DEVICES",
        "HIP_VISIBLE_DEVICES",
        "ROCR_VISIBLE_DEVICES",
    )
    env = {name: os.environ[name] for name in allowed if name in os.environ}
    for name in ("HOME", "USERPROFILE", "TMPDIR", "TEMP", "TMP", "XDG_CACHE_HOME"):
        env[name] = str(work)
    env.update(HF_HUB_OFFLINE="1", CUDA_CACHE_DISABLE="1", LANG="C")
    return env


def _check(cancelled):
    if cancelled():
        raise GenerationError("Generation stopped.")


def _render(argv, work, progress, cancelled):
    _check(cancelled)
    with subprocess.Popen(
        argv,
        shell=False,
        cwd=work,
        env=_environment(work),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        started = time.monotonic()
        last = -1
        try:
            while True:
                _check(cancelled)
                seconds = int(time.monotonic() - started)
                if seconds >= _TIMEOUT:
                    raise GenerationError(
                        "Local render exceeded 30 minutes. Try fewer steps or a smaller image."
                    )
                if seconds != last:
                    progress(0.3, f"Rendering locally · {seconds}s")
                    last = seconds
                try:
                    status = process.wait(timeout=0.15)
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    _check(cancelled)
    if status:
        raise GenerationError(
            "Local render failed. Check the checkpoint, available memory and sd-cli version."
        )


def _png(path: Path, width: int, height: int) -> bytes:
    """Keep only structural RGB(A) PNG chunks, even if a runtime adds metadata."""
    error = GenerationError("Local engine returned an invalid or unexpected PNG.")
    if not _regular(path):
        raise error
    with path.open("rb") as stream:
        raw = stream.read(_MAX_OUTPUT + 1)
    try:
        return png.clean_png(
            raw,
            byte_limit=_MAX_OUTPUT,
            side_limit=1024,
            pixel_limit=1024 * 1024,
            dimensions=(width, height),
        )
    except ValueError:
        raise error from None


def generate(
    executable: Path,
    checkpoint: Path,
    prompt: str,
    options: dict,
    progress: Callable[[float, str], None],
    cancelled: Callable[[], bool],
) -> dict:
    """Run after the application has authorized and verified this local model."""
    _check(cancelled)
    settings = _settings(options)
    positive = _plain(prompt, required=True)
    negative = _plain(settings.get("negative", ""))
    try:
        if (
            not _regular(executable)
            or not os.access(executable, os.X_OK)
            or (os.name == "nt" and executable.suffix.lower() != ".exe")
        ):
            raise GenerationError("Install the supported sd-cli executable.")
        if not _regular(checkpoint) or checkpoint.suffix.lower() != ".safetensors":
            raise GenerationError("Choose a full Safetensors image checkpoint.")
        progress(0.15, "Preparing private render files…")
        with tempfile.TemporaryDirectory(prefix="aether-image-") as name:
            work = Path(name).absolute()
            for filename, text in (("positive.txt", positive), ("negative.txt", negative)):
                fd = os.open(work / filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(text.encode("utf-8"))
            _render(_args(executable, checkpoint, settings), work, progress, cancelled)
            progress(0.95, "Checking local image…")
            data = _png(work / "result.png", settings["width"], settings["height"])
        _check(cancelled)
        progress(1, "Complete")
        return {"mime": "image/png", "data": data}
    except (OSError, subprocess.SubprocessError):
        raise GenerationError(
            "Check the local image runtime, model file and temporary storage."
        ) from None

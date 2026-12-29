"""Speech synthesis through a small set of installed native executables."""

from __future__ import annotations

import ctypes
import os
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .genio import MEDIA_LIMIT, Call, GenerationError, media

MAC = sys.platform == "darwin"
MODEL = "say" if MAC else "espeak"
VOICES = ["default"] if MAC else ["en-us", "en-gb", "fr", "de", "es", "it"]


def _programs():
    if MAC:
        yield Path("/usr/bin/say")
    elif os.name == "nt":
        folder = ctypes.create_unicode_buffer(260)
        # Only the OS-reported Program Files directory, never the working directory or PATH.
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x26, None, 0, folder) == 0:
            yield Path(folder.value) / "eSpeak NG" / "espeak-ng.exe"
    else:
        for root in ("/usr/bin", "/usr/local/bin"):
            for name in ("espeak-ng", "espeak"):
                yield Path(root) / name


def _find_program() -> Path | None:
    for candidate in _programs():
        try:
            if not candidate.is_absolute() or not candidate.is_file():
                continue
            actual = candidate.resolve(strict=True)
            if os.name == "nt":
                if actual == candidate:
                    return candidate
            # Avoid untrusted links or writable parent directories.
            elif os.access(actual, os.X_OK) and all(
                p.stat().st_uid == 0 and not p.stat().st_mode & (stat.S_IWGRP | stat.S_IWOTH)
                for p in (actual, *actual.parents, *candidate.parents)
            ):
                return actual
        except OSError:
            continue
    return None


# Resolve trusted locations before entering an optional Linux user namespace.
# There unmapped owners all look alike, so re-checking UID 0 would fail and
# allowing the overflow UID would grant trust to unrelated user-owned files.
_PROGRAM = _find_program()


def executable() -> Path | None:
    return _PROGRAM


def _run(call: Call, cmd: list[str], text: str) -> bytes:
    env = {"LANG": "en_US.UTF-8"}
    if os.name == "nt":
        env["SystemRoot"] = os.environ.get("SystemRoot", r"C:\Windows")
    call.check()
    with subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        shell=False,
        env=env,
        cwd=str(Path(cmd[0]).parent),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as proc:
        deadline = time.monotonic() + 30
        message = text.encode("utf-8")
        try:
            while True:
                call.check()
                if time.monotonic() > deadline:
                    raise GenerationError("Local speech took too long.")
                try:
                    data, _ = proc.communicate(input=message, timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    message = None
            if proc.returncode != 0:
                raise GenerationError("Local speech failed. Check the voice installation.")
            return data
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def synthesize(call: Call, prompt: str, voice: str) -> dict:
    binary = executable()
    if not binary:
        raise GenerationError("Install eSpeak NG in its standard system location for local speech.")
    if "[[" in prompt or voice not in VOICES:
        raise GenerationError("Use plain text and an installed voice for local speech.")
    try:
        if MAC:
            with tempfile.TemporaryDirectory(prefix="aether-") as work:
                output = Path(work) / "voice.wav"
                _run(
                    call,
                    [
                        str(binary),
                        "-o",
                        str(output),
                        "--file-format=WAVE",
                        "--data-format=LEI16@22050",
                        "-f",
                        "-",
                    ],
                    prompt,
                )
                with output.open("rb") as stream:
                    data = stream.read(MEDIA_LIMIT + 1)
        else:
            data = _run(call, [str(binary), "-b", "1", "-v", voice, "--stdin", "--stdout"], prompt)
            # eSpeak uses sentinel lengths for unseekable WAV output.
            if 44 <= len(data) <= MEDIA_LIMIT and data[36:40] == b"data":
                data = (
                    data[:4]
                    + (len(data) - 8).to_bytes(4, "little")
                    + data[8:40]
                    + (len(data) - 44).to_bytes(4, "little")
                    + data[44:]
                )
        return media(data, "speech")
    except (OSError, subprocess.SubprocessError):
        raise GenerationError("Could not run the local speech engine.") from None

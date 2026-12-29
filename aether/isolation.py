"""Linux network isolation for Aether and its child processes.

Call enter() once at startup. Any exception is fatal to the launch. Never
continue in normal mode if isolation was requested.
"""

from __future__ import annotations

import atexit
import ctypes
import errno
import os
import signal
import socket
import stat
import struct
import subprocess
import sys
from pathlib import Path

_active = False
_children: list[subprocess.Popen] = []
_SYSTEM_PATH = "/usr/local/bin:/usr/bin:/bin"


def _check_process() -> None:
    if os.getuid() == 0 or os.getuid() != os.geteuid() or os.getgid() != os.getegid():
        raise RuntimeError("Launch isolated mode as an ordinary user, without sudo.")
    if len(os.listdir("/proc/self/task")) != 1:
        raise RuntimeError("Enter isolation before starting any threads.")
    # Existing sockets retain access to the namespace where they were created.
    for fd in os.listdir("/proc/self/fd"):
        try:
            mode = os.fstat(int(fd)).st_mode
        except OSError as exc:
            if exc.errno == errno.EBADF:  # os.listdir's own temporary descriptor
                continue
            raise
        if stat.S_ISSOCK(mode):
            raise RuntimeError("Close inherited sockets before launching isolated mode.")


def _checked(result: int) -> None:
    if result != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def _private_loopback() -> None:
    import fcntl

    # Linux's interface ioctl uses struct ifreq, at most 40 bytes on supported
    # ABIs. Preserve all existing flags except the administrative UP bit.
    if [name for _, name in socket.if_nameindex()] != ["lo"]:
        raise RuntimeError("Expected only a private loopback interface.")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        request = struct.pack("16sH22x", b"lo", 0)
        flags = fcntl.ioctl(sock, 0x8913, request)  # SIOCGIFFLAGS
        current = struct.unpack_from("H", flags, 16)[0]
        fcntl.ioctl(sock, 0x8914, struct.pack("16sH22x", b"lo", current | 1))  # SIOCSIFFLAGS


def _check_routes() -> None:
    # UDP connect performs a kernel route lookup without sending any data.
    for family, address in ((socket.AF_INET, "192.0.2.1"), (socket.AF_INET6, "2001:db8::1")):
        try:
            with socket.socket(family, socket.SOCK_DGRAM) as probe:
                probe.connect((address, 9))
        except OSError as exc:
            if exc.errno == errno.ENETUNREACH:
                continue
            if family == socket.AF_INET6 and exc.errno in {errno.EAFNOSUPPORT, errno.EADDRNOTAVAIL}:
                continue
            raise
        raise RuntimeError("Unexpected external route inside the network sandbox.")
    with socket.socket() as listener:
        listener.settimeout(2)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        with socket.create_connection(listener.getsockname(), timeout=2):
            listener.accept()[0].close()


def _unshare() -> None:
    uid, gid = os.getuid(), os.getgid()
    old_net = os.stat("/proc/self/ns/net").st_ino
    libc = ctypes.CDLL(None, use_errno=True)
    _checked(libc.prctl(38, 1, 0, 0, 0))  # PR_SET_NO_NEW_PRIVS
    _checked(libc.unshare(0x10000000 | 0x40000000))  # CLONE_NEWUSER | CLONE_NEWNET
    if os.stat("/proc/self/ns/net").st_ino == old_net:
        raise RuntimeError("Network namespace did not change.")
    # Map the caller to the same non-root IDs, never to root. These mappings
    # apply only in this process's new user namespace and its descendants.
    Path("/proc/self/uid_map").write_text(f"{uid} {uid} 1\n", encoding="ascii")
    Path("/proc/self/setgroups").write_text("deny\n", encoding="ascii")
    Path("/proc/self/gid_map").write_text(f"{gid} {gid} 1\n", encoding="ascii")
    if (os.getuid(), os.getgid()) != (uid, gid):
        raise RuntimeError("Could not preserve the unprivileged user identity.")
    _private_loopback()
    # Drop effective, permitted and inheritable caps in our new namespace.
    # Linux capabilities V3 uses a two-word header and two 3-word data blocks.
    header = (ctypes.c_uint32 * 2)(0x20080522, 0)
    empty = (ctypes.c_uint32 * 6)()
    _checked(libc.capset(header, empty))
    _check_routes()


def enter() -> None:
    """Enter a private namespace or raise RuntimeError. No network fallback."""
    global _active
    if sys.platform != "linux":
        raise RuntimeError("--isolated requires Linux user and network namespaces.")
    if _active:
        raise RuntimeError("This process is already isolated.")
    try:
        _check_process()
        _unshare()
    except (OSError, AttributeError) as exc:
        raise RuntimeError(
            "Cannot establish network isolation. Linux must allow unprivileged user "
            f"and network namespaces and private /proc mappings ({exc})."
        ) from exc
    _active = True
    atexit.register(shutdown)


def _environment() -> dict[str, str]:
    # Rebuild from a short allowlist. Never pass keys, proxies, browser flags,
    # Python import paths or dynamic loader options through to children.
    env = {k: os.environ[k] for k in ("USER", "LOGNAME", "LANG", "LC_CTYPE") if k in os.environ}
    env.update(
        PATH=_SYSTEM_PATH,
        HOME=str(Path.home()),
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        DO_NOT_TRACK="1",
        DBUS_SESSION_BUS_ADDRESS="disabled:",
        DBUS_SYSTEM_BUS_ADDRESS="disabled:",
    )
    return env


def _file(path: Path, executable: bool = True) -> str:
    # Keep the original path so virtualenv Python symlinks still select the venv.
    path = path.expanduser().absolute()
    try:
        if not path.is_file() or (executable and not os.access(path, os.X_OK)):
            raise RuntimeError(f"Missing or inaccessible isolated runtime file: {path}")
        for candidate in (path, path.resolve(strict=True)):
            for item in (candidate, *candidate.parents):
                if item.stat().st_mode & stat.S_IWOTH:
                    raise RuntimeError(f"Refusing a publicly writable runtime path: {item}")
    except OSError as exc:
        raise RuntimeError(f"Cannot check isolated runtime file: {path}") from exc
    return str(path)


def _spawn(label: str, command: list[str], env: dict[str, str], cwd: Path) -> None:
    if not _active:
        raise RuntimeError("Network isolation must be active before launching children.")
    try:
        child = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
        )
    except OSError as exc:
        raise RuntimeError(f"Cannot launch isolated {label}: {exc}") from exc
    _children.append(child)
    try:
        result = child.wait(timeout=0.5)
    except subprocess.TimeoutExpired:
        return
    raise RuntimeError(
        f"Isolated {label} exited during startup (status {result}). Check docs/isolation.md."
    )


def start_services(
    *,
    ollama: bool = False,
    comfy: str | Path | None = None,
    comfy_python: str | Path | None = None,
    comfy_config: str | Path | None = None,
) -> None:
    """Start user-selected, already installed services inside this namespace."""
    if not _active:
        raise RuntimeError("Use --isolated to start isolated services.")
    if comfy_python and not comfy:
        raise RuntimeError("--comfy-python requires --isolated-comfy.")
    if ollama:
        candidates = [
            Path("/usr/local/bin/ollama"),
            Path("/usr/bin/ollama"),
            Path.home() / ".local/bin/ollama",
        ]
        exe = next((p for p in candidates if p.is_file()), None)
        if exe is None:
            raise RuntimeError("Install Ollama in /usr/local/bin, /usr/bin or ~/.local/bin first.")
        env = _environment()
        env.update(OLLAMA_HOST="127.0.0.1:11434", OLLAMA_NO_CLOUD="1")
        if os.environ.get("OLLAMA_MODELS"):
            env["OLLAMA_MODELS"] = os.environ["OLLAMA_MODELS"]
        _spawn("Ollama", [_file(exe), "serve"], env, Path.home())
    if comfy:
        root = Path(comfy).expanduser().absolute()
        entry = _file(root / "main.py", executable=False)
        if comfy_python:
            python = Path(comfy_python)
        else:
            python = next(
                (
                    root / name / "bin/python"
                    for name in (".venv", "venv")
                    if (root / name / "bin/python").is_file()
                ),
                None,
            )
            if python is None:
                raise RuntimeError(
                    "Supply --comfy-python with the path to ComfyUI's Python interpreter."
                )
        command = [
            _file(python),
            entry,
            "--listen",
            "127.0.0.1",
            "--port",
            "8188",
            "--disable-auto-launch",
            "--disable-all-custom-nodes",
            "--disable-api-nodes",
            "--disable-metadata",
        ]
        if comfy_config and Path(comfy_config).is_file():
            command.extend(
                ["--extra-model-paths-config", _file(Path(comfy_config), executable=False)]
            )
        _spawn("ComfyUI", command, _environment(), root)


def shutdown() -> None:
    """Stop managed process groups on a normal app shutdown."""
    while _children:
        child = _children.pop()
        if child.poll() is not None:
            continue
        try:
            os.killpg(child.pid, signal.SIGTERM)
            child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait(timeout=2)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                pass
        except ProcessLookupError:
            pass

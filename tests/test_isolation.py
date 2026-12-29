"""Unit tests and optional live kernel checks. See docs/isolation.md."""

import errno
import os
import signal
import socket
import subprocess
import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from aether import isolation


class IsolationTests(unittest.TestCase):
    def test_unsupported_platform_fails_closed(self):
        with (
            patch.object(sys, "platform", "win32"),
            self.assertRaisesRegex(RuntimeError, "Linux"),
        ):
            isolation.enter()

    def test_launcher_fails_closed_before_loading_the_desktop(self):
        from aether import __main__ as launcher

        overrides = {
            "QTWEBENGINE_DISABLE_SANDBOX": "1",
            "QTWEBENGINE_CHROMIUM_FLAGS": "--no-sandbox",
            "QTWEBENGINE_REMOTE_DEBUGGING": "10001",
            "QTWEBENGINEPROCESS_PATH": "unexpected",
        }
        with (
            patch.dict(os.environ, overrides),
            patch.object(os, "umask"),
            patch.object(isolation, "enter", side_effect=RuntimeError("Unavailable")),
            patch.object(launcher, "Workspace") as workspace,
            patch.object(sys, "stderr", new_callable=StringIO) as errors,
        ):
            self.assertEqual(launcher.main(["--isolated"]), 1)
            workspace.assert_not_called()
            self.assertIn("Unavailable", errors.getvalue())
            self.assertFalse(overrides.keys() & os.environ.keys())

    def test_services_require_isolation(self):
        with self.assertRaises(RuntimeError):
            isolation.start_services(ollama=True)

    def test_startup_error_cannot_enable_isolated_status(self):
        with (
            patch.object(sys, "platform", "linux"),
            patch.object(isolation, "_check_process"),
            patch.object(isolation, "_unshare", side_effect=PermissionError(errno.EPERM, "Denied")),
        ):
            with self.assertRaisesRegex(RuntimeError, "Cannot establish network isolation"):
                isolation.enter()
            self.assertFalse(isolation._active)

    @unittest.skipUnless(
        sys.platform == "linux" and getattr(os, "getuid", lambda: 0)(), "ordinary Linux user"
    )
    def test_existing_sockets_refused(self):
        real_listdir = os.listdir
        left, right = socket.socketpair()
        with left, right, patch.object(os, "listdir") as listing:
            # The test runner itself may have native threads.
            listing.side_effect = lambda path: (
                ["1"] if path == "/proc/self/task" else real_listdir(path)
            )
            with self.assertRaisesRegex(RuntimeError, "inherited sockets"):
                isolation._check_process()

    @unittest.skipUnless(sys.platform == "linux", "Linux interface ioctl")
    def test_rejects_extra_interfaces_before_any_configuration(self):
        with (
            patch.object(socket, "if_nameindex", return_value=[(1, "lo"), (2, "eth0")]),
            self.assertRaisesRegex(RuntimeError, "private loopback"),
        ):
            isolation._private_loopback()

    @unittest.skipUnless(sys.platform == "linux", "Linux file modes")
    def test_publicly_writable_service_location_refused(self):
        with tempfile.TemporaryDirectory() as root:
            script = Path(root) / "main.py"
            script.touch()
            Path(root).chmod(0o777)
            with self.assertRaisesRegex(RuntimeError, "publicly writable"):
                isolation._file(script, executable=False)

    def test_missing_executable_refused(self):
        with (
            tempfile.TemporaryDirectory() as root,
            self.assertRaisesRegex(RuntimeError, "inaccessible"),
        ):
            isolation._file(Path(root) / "missing")

    def test_bogus_isolation_with_route_fails(self):
        with (
            patch.object(socket, "socket"),
            self.assertRaisesRegex(RuntimeError, "Unexpected external route"),
        ):
            isolation._check_routes()

    def test_child_environment_allowlist(self):
        with patch.dict(
            os.environ,
            {
                "PYTHONPATH": "unsafe",
                "HTTPS_PROXY": "unsafe",
                "OPENAI_API_KEY": "unsafe",
                "CHROMIUM_FLAGS": "--no-sandbox",
                "LD_PRELOAD": "unsafe",
                "PATH": ".",
            },
        ):
            env = isolation._environment()
        self.assertNotIn("unsafe", env.values())
        self.assertNotIn("CHROMIUM_FLAGS", env)
        self.assertNotIn(".", env["PATH"].split(":"))
        self.assertEqual(env["HF_HUB_OFFLINE"], "1")

    def test_comfy_service_has_fixed_private_settings(self):
        with (
            patch.object(isolation, "_active", True),
            patch.object(isolation, "_file", side_effect=lambda path, **kw: str(path)),
            patch.object(isolation, "_spawn") as spawn,
            tempfile.TemporaryDirectory() as root,
        ):
            with self.assertRaisesRegex(RuntimeError, "requires"):
                isolation.start_services(comfy_python="/usr/bin/python")
            with self.assertRaisesRegex(RuntimeError, "interpreter"):
                isolation.start_services(comfy=root)
            config = Path(root) / "paths.yaml"
            config.touch()
            isolation.start_services(
                comfy=root, comfy_python="/usr/bin/python", comfy_config=config
            )
            _, args, env, cwd = spawn.call_args.args
            self.assertEqual(cwd, Path(root))
            self.assertIn("--disable-all-custom-nodes", args)
            self.assertIn("--disable-api-nodes", args)
            self.assertIn("--disable-metadata", args)
            self.assertEqual(args[args.index("--listen") + 1], "127.0.0.1")
            self.assertEqual(args[-1], str(config))
            self.assertNotIn("PYTHONPATH", env)

    def test_ollama_service(self):
        with (
            patch.object(isolation, "_active", True),
            patch.object(Path, "is_file", return_value=True),
            patch.object(isolation, "_file", return_value="/usr/bin/ollama"),
            patch.object(isolation, "_spawn") as spawn,
        ):
            isolation.start_services(ollama=True)
            _, args, env, _ = spawn.call_args.args
            self.assertEqual(args, ["/usr/bin/ollama", "serve"])
            self.assertEqual(env["OLLAMA_NO_CLOUD"], "1")
            self.assertEqual(env["OLLAMA_HOST"], "127.0.0.1:11434")


class LiveIsolationTests(unittest.TestCase):
    @unittest.skipUnless(os.getenv("AETHER_TEST_NETNS") == "1", "opt in with AETHER_TEST_NETNS=1")
    def test_live_namespace(self):
        # An existing listener on the parent loopback must have no effect
        # on binding the exact same address in the private namespace.
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen()
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "tests.test_isolation",
                    "kernel",
                    str(sock.getsockname()[1]),
                ],
                check=True,
                timeout=20,
            )


def _kernel_test(port):
    before = (os.getuid(), os.getgid())
    isolation.enter()
    assert (os.getuid(), os.getgid()) == before
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines())
    for key in ("CapEff", "CapInh", "CapPrm", "CapAmb"):
        assert int(status[key], 16) == 0, key
    assert int(status["NoNewPrivs"]) == 1
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", port))
        sock.listen()
        sock.settimeout(2)
        script = """
import os, socket, sys, time
from aether import isolation
assert os.stat('/proc/self/ns/net').st_ino == int(sys.argv[1])
assert [name for _, name in socket.if_nameindex()] == ['lo']
isolation._check_routes()
with socket.create_connection(('127.0.0.1', int(sys.argv[2])), timeout=2) as peer:
    peer.sendall(b'inside')
time.sleep(10)
"""
        isolation._spawn(
            "test service",
            [sys.executable, "-c", script, str(os.stat("/proc/self/ns/net").st_ino), str(port)],
            isolation._environment(),
            Path.cwd(),
        )
        child = isolation._children[-1]
        try:
            with sock.accept()[0] as peer:
                assert peer.recv(6) == b"inside"
        finally:
            isolation.shutdown()
        assert child.returncode == -signal.SIGTERM
        assert not isolation._children


if __name__ == "__main__":
    if sys.argv[1:2] == ["kernel"]:
        _kernel_test(int(sys.argv[2]))
    else:
        unittest.main()

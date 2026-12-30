"""Click through Setup and the uninstaller on a disposable GitHub Windows runner.

Every choice goes through the real buttons with fictional data in a temporary
home folder, and each page is saved as a picture. `--quick` compiles Setup
around a placeholder program, for a fast look at its pages.
"""

from __future__ import annotations

import argparse
import base64
import ctypes
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SILENT = ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")

# Windows UI Automation reads the names a screen reader would announce.
_ACT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type @'
using System; using System.Collections.Generic; using System.Runtime.InteropServices;
public class Tour {
  delegate bool Found(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] static extern bool EnumWindows(Found f, IntPtr l);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  // Dialogs included. Automation lists those below the window that owns them.
  public static IntPtr[] Windows() {
    var all = new List<IntPtr>();
    EnumWindows((h, l) => { if (IsWindowVisible(h)) all.Add(h); return true; }, IntPtr.Zero);
    return all.ToArray();
  }
}
'@
function Windows { foreach ($h in [Tour]::Windows()) { try { $A::FromHandle($h) } catch {} } }
$A = [Windows.Automation.AutomationElement]
$Below = [Windows.Automation.TreeScope]::Descendants
$end = (Get-Date).AddSeconds([int]$env:TOUR_WAIT)
do {
  foreach ($w in (Windows)) {
    if ($w.Current.Name -ne $env:TOUR_WINDOW) { continue }
    foreach ($e in $w.FindAll($Below, [Windows.Automation.Condition]::TrueCondition)) {
      $name = ($e.Current.Name -replace '&', '').Trim()
      if ($name -notlike $env:TOUR_NAME) { continue }
      if ($env:TOUR_DO -eq 'see') { $w.Current.NativeWindowHandle; exit 0 }
      if (-not $e.Current.IsEnabled) { continue }
      $p = $null
      if ($e.TryGetCurrentPattern([Windows.Automation.TogglePattern]::Pattern, [ref]$p)) {
        $p.Toggle(); $w.Current.NativeWindowHandle; exit 0 }
      if ($e.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern, [ref]$p)) {
        $p.Invoke(); exit 0 }
      # Setup's own controls are native buttons without an automation pattern.
      if ($e.Current.NativeWindowHandle -and $e.Current.ClassName -match 'Button|CheckBox|CheckList') {
        [Tour]::PostMessage($e.Current.NativeWindowHandle, 0xF5, 0, 0) | Out-Null; exit 0 }
    }
  }
  Start-Sleep -Milliseconds 250
} while ((Get-Date) -lt $end)
foreach ($w in (Windows)) {
  "window: $($w.Current.Name)"
  if ($w.Current.Name -eq $env:TOUR_WINDOW) {
    $w.FindAll($Below, [Windows.Automation.Condition]::TrueCondition) | ForEach-Object {
      "  $($_.Current.ClassName): $($_.Current.Name)" } }
}
exit 3
"""


def _automate(what, window, name, wait=30):
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", _ACT],
        env=dict(os.environ, TOUR_DO=what, TOUR_WINDOW=window, TOUR_NAME=name, TOUR_WAIT=str(wait)),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=wait + 90,
    )
    if result.returncode:
        raise AssertionError(f"No {name!r} in {window!r}.\n{result.stdout}\n{result.stderr}")
    print(what, repr(name), flush=True)
    return result.stdout.strip()


class Tour:
    def __init__(self, edition, out):
        self.product = "Aether " + edition
        self.setup_title = self.product + " Setup"
        self.window = "Uninstall " + self.product
        self.out = out
        self.count = 0

    def click(self, name, window=None, wait=30):
        _automate("click", window or self.setup_title, name, wait)

    def see(self, name, picture="", window=None, wait=30):
        handle = _automate("see", window or self.setup_title, name, wait)
        if picture:
            time.sleep(0.6)
            self.shoot(int(handle.split()[0]), picture)

    def shoot(self, handle, name):
        from PySide6.QtGui import QGuiApplication

        app = QGuiApplication.instance() or QGuiApplication([])
        user = ctypes.WinDLL("user32")
        user.SetForegroundWindow(ctypes.c_void_p(handle))
        time.sleep(0.4)
        rect = (ctypes.c_long * 4)()
        # The visible frame, without the invisible resize border.
        ctypes.WinDLL("dwmapi").DwmGetWindowAttribute(
            ctypes.c_void_p(handle), 9, ctypes.byref(rect), ctypes.sizeof(rect)
        )
        left, top, right, bottom = rect
        screen = app.primaryScreen()
        self.count += 1
        path = self.out / f"{self.count:02}-{name}.png"
        image = screen.grabWindow(0)
        image.copy(left, top, right - left, bottom - top).save(str(path))
        print("Saved", path.name, flush=True)
        # The job log is enough to review the pages. They show fictional data only.
        print(f"PNG {path.name} {base64.b64encode(path.read_bytes()).decode()}", flush=True)


def _gone(path, seconds=90):
    end = time.monotonic() + seconds
    while path.exists() and time.monotonic() < end:
        time.sleep(0.5)
    if path.exists():
        raise AssertionError(f"{path} was not removed.")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())


def _fictional(home, edition):
    root = home / ".aether"
    _write(root / "appearance.json", "{}")
    _write(root / "instructions.json", "{}")
    _write(root / "planner.sqlite3", "fictional planner")
    _write(root / "profiles" / ("a" * 32 + ".aether"), "fictional profile")
    _write(root / "models/gguf/Sample-0123456789abcdef.gguf", "fictional weights" * 90000)
    _write(root / "models/loras/my-style.safetensors", "fictional style" * 9000)
    _write(root / f"updates/{edition}/Aether-{edition}-0.9.0-Windows-x64-Setup.exe", "x" * 70000)
    _write(root / "keep-me.txt", "not Aether's")
    return root


def _digests(root):
    return {
        file.relative_to(root).as_posix(): hashlib.sha256(file.read_bytes()).hexdigest()
        for file in root.rglob("*")
        if file.is_file()
    }


def _setup_pages(tour, setup, target, env):
    process = subprocess.Popen(
        [setup, "/SP-", f"/DIR={target}", f"/LOG={target.parent / 'setup.log'}"], env=env
    )
    tour.see("Install " + tour.product, "setup-start")
    tour.click("Change...")
    tour.see("Browse*", "setup-folder")
    tour.click("Back")
    tour.see("Install " + tour.product)
    tour.click("Create a desktop shortcut")
    tour.click("Install")
    time.sleep(1)
    try:
        tour.see("Installing " + tour.product, "setup-progress", wait=5)
    except AssertionError:
        print("The placeholder installs too quickly to photograph.", flush=True)
    tour.see(tour.product + " is ready", "setup-finished", wait=300)
    tour.click("Finish")
    if process.wait(60):
        raise AssertionError("Setup reported an error.")
    assert (target / "Aether/Aether.exe").is_file()
    # Windows takes the desktop from the account, not from the temporary home folder.
    links = [
        Path(place["USERPROFILE"]) / "Desktop" / (tour.product + ".lnk")
        for place in (os.environ, env)
    ]
    found = [link for link in links if link.is_file()]
    if len(found) != 1:
        print((target.parent / "setup.log").read_text("utf-8-sig", errors="replace")[-6000:])
        raise AssertionError("Setup did not create the chosen shortcut.")
    link = found[0]

    process = subprocess.Popen([setup, "/SP-"], env=env)
    tour.see("Reinstall " + tour.product, "setup-again")
    # Leaving Setup changes nothing. The question has the standard title.
    tour.click("Cancel")
    tour.click("Yes", window="Exit Setup")
    process.wait(60)
    return link


def _standard_uninstaller(tour, target, root, env):
    """If the window cannot open, Setup's own uninstaller still works and keeps all data."""
    before = _digests(root)
    program = target / "Aether/Aether.exe"
    shutil.copyfile(Path(os.environ["SYSTEMROOT"]) / "System32/where.exe", program)
    subprocess.Popen([target / "unins000.exe"], env=env)
    title = tour.product + " Uninstall"
    for name in (title, "Uninstall " + tour.product):
        try:
            tour.see("Remove " + tour.product + "*", "standard-uninstaller", name, 45)
            title = name
            break
        except AssertionError as error:
            print(error)
    else:
        raise AssertionError("The standard uninstaller did not open.")
    tour.click("Yes", title)
    _gone(program)
    assert _digests(root) == before
    print("The standard uninstaller kept every saved file.", flush=True)
    _automate("click", title, "OK")
    _gone(target / "unins000.exe")


def _window(tour, edition, target, root, link, env):
    from aether.credential_store import CredentialStore

    store = CredentialStore()
    store.perform("save", "default", "openai", "sk-fictional-key")
    assert store.saved([]) == [("default", "openai")]
    before = _digests(root)
    uninstaller = target / "unins000.exe"

    # Cancel first. Nothing may change.
    subprocess.Popen([uninstaller], env=env)
    tour.see("Select everything", "uninstall-choose", tour.window, 90)
    tour.click("Cancel", tour.window)
    time.sleep(3)
    assert _digests(root) == before and uninstaller.is_file()

    subprocess.Popen([uninstaller], env=env)
    tour.click("Settings*", tour.window, 90)
    tour.click("Saved API keys*", tour.window)
    tour.click("Continue*", tour.window)
    tour.see("I understand*", "uninstall-confirm", tour.window)
    tour.click("I understand*", tour.window)
    tour.see("Delete *", "uninstall-confirmed", tour.window)
    tour.click("Delete * and uninstall", tour.window)
    for title in ("Uninstall " + tour.product, tour.product + " Uninstall"):
        try:
            tour.see(tour.product + " was removed*", "uninstall-done", title, 90)
            tour.click("OK", title)
            break
        except AssertionError as error:
            print(error)
    else:
        raise AssertionError("The uninstaller never reported the result.")
    _gone(uninstaller)
    assert not (target / "Aether/Aether.exe").exists() and not link.exists()
    chosen = {"appearance.json", "instructions.json"}
    after = _digests(root)
    expected = {
        name: digest
        for name, digest in before.items()
        if name not in chosen and not name.startswith("updates/")
    }
    assert after == expected, sorted(before.keys() ^ after.keys())
    assert store.saved([]) == []
    print("Removed only the chosen groups and the app.", flush=True)


def _source_window(tour, edition, home):
    """Photograph the uninstaller window without building the desktop first."""
    code = (
        "import sys; from pathlib import Path; from aether import uninstall, updater;"
        "updater.detect = lambda: updater.Target('windows', Path(sys.argv[1]));"
        "uninstall.run(Path.home() / '.aether')"
    )
    env = dict(os.environ, USERPROFILE=str(home))
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(ROOT / "aether")], env=env, cwd=ROOT
    )
    try:
        tour.see("Select everything", "uninstall-choose", tour.window, 90)
        tour.click("Select everything", tour.window)
        tour.click("Continue*", tour.window)
        tour.see("I understand*", "uninstall-confirm", tour.window)
    finally:
        process.kill()


def _placeholder(work, edition):
    payload = work / "payload"
    program = payload / "Aether/Aether.exe"
    program.parent.mkdir(parents=True)
    shutil.copyfile(Path(os.environ["SYSTEMROOT"]) / "System32/where.exe", program)
    (payload / "filler.bin").write_bytes(os.urandom(300 << 20))
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition", choices=("Base", "Full"), default="Full")
    parser.add_argument("--iscc", type=Path, help="Compile a placeholder Setup with this compiler")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "tour")
    args = parser.parse_args()
    if os.environ.get("BUILD_RUNNER") != "github-hosted" or sys.platform != "win32":
        parser.error("Use the manual desktop workflow on a disposable GitHub-hosted runner.")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    tour = Tour(args.edition, out)
    with tempfile.TemporaryDirectory(prefix="aether-tour-", ignore_cleanup_errors=True) as folder:
        work = Path(folder)
        home = work / "home"
        (home / "Desktop").mkdir(parents=True)
        root = _fictional(home, args.edition)
        env = dict(os.environ, USERPROFILE=str(home))
        target = work / tour.product
        if args.quick:
            from scripts import installers

            payload = _placeholder(work, args.edition)
            named = work / f"Aether-{args.edition}-1.0.0-Windows-x64"
            payload.rename(named)
            installers._windows(named, work, args.edition, "1.0.0", work, args.iscc, False)
            setup = work / (named.name + "-Setup.exe")
        else:
            (setup,) = (ROOT / "dist/packages").glob(
                f"Aether-{args.edition}-*-Windows-x64-Setup.exe"
            )
        before = _digests(root)
        link = _setup_pages(tour, setup, target, env)
        # The last page opened the program. It may add files, and it clears the
        # installer of an older version, but it never changes saved data.
        subprocess.run(["taskkill", "/F", "/T", "/IM", "Aether.exe"], check=False)
        time.sleep(3)
        after = _digests(root)
        changed = [
            name
            for name, digest in before.items()
            if after.get(name) != digest and not name.startswith("updates/")
        ]
        assert not changed, f"Setup changed saved data: {changed}"
        shutil.rmtree(root)
        _fictional(home, args.edition)
        if args.quick:
            _source_window(tour, args.edition, home)
        else:
            _window(tour, args.edition, target, root, link, env)
            subprocess.run([setup, *SILENT, "/SP-", f"/DIR={target}"], env=env, check=True)
        _standard_uninstaller(tour, target, root, env)
    print(f"Verified {args.edition} Setup and uninstaller pages.")


if __name__ == "__main__":
    main()

"""Exercise theme previews, actual window alpha and private wallpaper persistence."""

import base64
import json
import sys
import time
from pathlib import Path

from PySide6.QtTest import QTest

from aether.appearance import DEFAULTS
from aether.desktop import MAX_BODY
from tests.desktop_case import desktop_case

# A deterministic static image larger than the standard bridge request limit.
# Build it inside the renderer and exercise the same file input as a local PNG.
RASTER = """
(async () => {
  const canvas = document.createElement("canvas");
  canvas.width = 768;
  canvas.height = 432;
  const context = canvas.getContext("2d");
  const bitmap = context.createImageData(canvas.width, canvas.height);
  let state = 123;
  for (let i = 0; i < bitmap.data.length; i += 4) {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    bitmap.data[i] = state >>> 24;
    bitmap.data[i + 1] = (state >>> 16) & 255;
    bitmap.data[i + 2] = (state >>> 8) & 255;
    bitmap.data[i + 3] = 255;
  }
  context.putImageData(bitmap, 0, 0);
  const blob = await new Promise(resolve => canvas.toBlob(resolve, "image/png"));
  window.testRasterSize = blob.size;
  const dt = new DataTransfer();
  dt.items.add(new File([blob], "synthetic-wallpaper.png", {type: blob.type}));
  const input = document.getElementById("imagefile");
  input.files = dt.files;
  input.dispatchEvent(new Event("change"));
})()
"""


def assistant(ui):
    if ui.js("document.body.dataset.workspace === 'planner'"):
        ui.click("#rail [data-screen=chat]")
    ui.wait("document.body.dataset.page === 'chat'")


def open_appearance(ui):
    ui.click("#sidebar [data-appearance]")
    ui.wait("document.getElementById('appearance').open")


def save(ui):
    ui.click("#look-save")
    ui.wait(
        "!document.getElementById('appearance').open || !document.getElementById('look-error').hidden",
        15,
    )
    assert not ui.js("document.getElementById('appearance').open"), ui.js(
        "document.getElementById('look-error').textContent"
    )


def verify_window(ui, mode, alpha):
    """Sample an empty chat margin and an opaque control area after compositing."""
    assert ui.js("document.documentElement.dataset.mode") == mode
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        QTest.qWait(75)
        frame = ui.window.grab().toImage()
        x = round(frame.width() * 0.97)
        y = round(frame.height() * 0.18)
        pixel = frame.pixelColor(x, y)
        light = pixel.lightness()
        if mode == "light" and light < 200:
            continue
        if mode == "dark" and light > 70:
            continue
        if abs(pixel.alpha() - alpha) <= 2:
            assert frame.pixelColor(round(frame.width() * 0.02), y).alpha() >= 200
            return
    raise AssertionError((mode, "Unexpected window pixel", pixel.getRgb()))


def verify_wallpaper(ui, name):
    """Check the active CSS image actually decodes under the renderer policy."""
    assert ui.js("document.documentElement.dataset.wall") == name
    source = ui.js("getComputedStyle(document.getElementById('wallpaper')).backgroundImage")
    if name == "plain":
        assert source == "none"
        return
    assert source.startswith('url("') and source.endswith('")')
    url = source[5:-2]
    if name == "custom":
        assert url.startswith("blob:aether://app/")
    else:
        assert url.startswith("aether://app/" + name + ".")
    ui.js(
        """
        {
          window.testWallpaper = "";
          const picture = new Image();
          picture.src = """
        + json.dumps(url)
        + """;
          picture.decode().then(
            () => window.testWallpaper = "loaded",
            () => window.testWallpaper = "failed"
          );
        }
        """
    )
    ui.wait("window.testWallpaper", 10)
    assert ui.js("window.testWallpaper") == "loaded", name


def modes_and_builtins(ui):
    assert ui.window.page().backgroundColor().alpha() == 0
    for mode, alpha in (("dark", 255), ("light", 255), ("semi", 120), ("transparent", 0)):
        open_appearance(ui)
        ui.click(f"#modes [data-mode={mode}]")
        if mode == "semi":
            ui.write("#opacity", 47)
        if mode != "transparent":
            ui.click("#wall-plain")
        assert ui.js("document.getElementById('opacity-field').hidden") == (mode != "semi")
        assert ui.js("document.getElementById('wallpaper-group').hidden") == (mode == "transparent")
        save(ui)
        verify_window(ui, mode, alpha)
        ui.capture("appearance-" + mode)
    open_appearance(ui)
    ui.click("#modes [data-mode=dark]")
    for name in ("plain", "alpine", "aurora", "dusk", "silk"):
        ui.click("#wall-" + name)
        verify_wallpaper(ui, name)
        assert ui.js("document.getElementById('effects').hidden") == (name == "plain")
    ui.click("#look-cancel")
    verify_window(ui, "transparent", 0)
    verify_wallpaper(ui, "plain")


def wallpaper_and_preferences(ui):
    open_appearance(ui)
    ui.click("#modes [data-mode=semi]")
    ui.click("#swatches [aria-label=Mint]")
    assert ui.js("document.getElementById('accent-hex').textContent") == "#49D5B0"
    ui.write("#swatches input[type=color]", "#3479ab")
    ui.click("#motion")
    ui.js(RASTER)
    ui.wait(
        "document.documentElement.dataset.wall === 'custom' && !document.getElementById('look-save').disabled",
        15,
    )
    assert ui.js("window.testRasterSize") > MAX_BODY
    verify_wallpaper(ui, "custom")
    ui.write("#opacity", 75)
    ui.write("#strength", 63)
    ui.write("#blur", 7)
    ui.capture("appearance-custom-preview")
    save(ui)
    path = ui.root / "profile" / "appearance.json"
    stored = json.loads(path.read_bytes())
    assert "synthetic-wallpaper.png" not in path.read_text()
    png = base64.b64decode(stored.pop("image"), validate=True)
    assert png.startswith(b"\x89PNG\r\n\x1a\n") and len(png) > MAX_BODY
    assert stored == {
        "mode": "semi",
        "opacity": 75,
        "strength": 63,
        "blur": 7,
        "accent": "#3479ab",
        "background": "custom",
        "motion": False,
    }

    # Mark this document stale so the wait cannot pass before navigation.
    ui.js("document.documentElement.dataset.ready = 'reloading'")
    ui.window.reload()
    ui.wait("document.documentElement?.dataset.ready === 'yes'", 45)
    assistant(ui)
    verify_window(ui, "semi", 191)
    verify_wallpaper(ui, "custom")
    assert ui.js("document.documentElement.dataset.motion") == "off"
    assert ui.js("getComputedStyle(document.getElementById('orb')).animationName") == "none"
    assert ui.js("getComputedStyle(document.getElementById('wallpaper')).opacity") == "0.63"
    assert ui.js("getComputedStyle(document.getElementById('wallpaper')).filter") == "blur(7px)"

    open_appearance(ui)
    assert ui.js("document.getElementById('accent-hex').textContent") == "#3479AB"
    ui.click("#remove-wall")
    verify_wallpaper(ui, "plain")
    ui.click("#look-cancel")
    verify_wallpaper(ui, "custom")
    open_appearance(ui)
    ui.click("#look-reset")
    assert ui.js("document.getElementById('motion').checked")
    assert ui.js("document.getElementById('accent-hex').textContent") == DEFAULTS["accent"].upper()
    verify_wallpaper(ui, DEFAULTS["background"])
    save(ui)
    assert not path.exists()
    assert ui.app.dispatch("appearance", {})["preferences"] == DEFAULTS


def main(folder=None):
    with desktop_case(capture_dir=folder, isolated=True) as ui:
        assistant(ui)
        modes_and_builtins(ui)
        wallpaper_and_preferences(ui)
        ui.check_size()
        ui.window.resize(720, 580)
        ui.wait("window.innerWidth <= 720")
        open_appearance(ui)
        ui.wait("document.getElementById('appearance').clientWidth < 340")
        assert ui.js(
            """[...document.querySelectorAll('#appearance,.look-body,.look-actions,#backgrounds,#modes')]
               .every(el => el.scrollWidth <= el.clientWidth + 1)"""
        )
        ui.capture("appearance-compact")
        ui.click("#look-close")
    print("Appearance modes, window alpha, wallpaper, motion, accent, reload and reset passed.")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)

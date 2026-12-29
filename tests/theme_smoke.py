"""Exercise the editor through the isolated desktop and a temporary local profile."""

import json
import sys
import time
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog

from aether.appearance import DEFAULTS
from tests.appearance_smoke import RASTER, assistant, open_appearance, save
from tests.desktop_case import desktop_case
from tests.instructions_smoke import choose


def check_pane(ui):
    # The body scrolls vertically, the title and the commit actions stay in view.
    assert ui.js(
        """[...document.querySelectorAll(
            '#appearance,.look-head,#look-tabs,.look-body,.look-actions,[role=tabpanel]:not([hidden])'
        )].every(x=>x.scrollWidth<=x.clientWidth+1)"""
    ), ui.js("document.querySelector('.look-body').innerText")
    assert ui.js(
        "document.querySelector('#look-save').getBoundingClientRect().bottom <= innerHeight"
    )
    assert ui.js("document.querySelectorAll('#look-tabs [aria-selected=true]').length===1")


def import_file(ui, text):
    ui.js(
        """{const files = new DataTransfer();
        files.items.add(new File(["""
        + json.dumps(text)
        + """], "theme.json", {type:"application/json"}));
        const input=document.getElementById("theme-file");
        input.files=files.files;
        input.dispatchEvent(new Event("change"));}"""
    )


def style(ui, selector, key):
    return ui.js(f'getComputedStyle(document.querySelector("{selector}")).{key}')


def capture(ui, name):
    check_pane(ui)
    ui.capture("theme-" + name)


def key(ui, selector, key, mods=""):
    ui.js(
        f"""{{const target=document.querySelector("{selector}");target.focus();
        target.dispatchEvent(new KeyboardEvent("keydown",{{key:"{key}",bubbles:true{mods}}}));}}"""
    )


def edit_live(ui):
    open_appearance(ui)
    key(ui, "#tab-theme", "End")
    assert ui.js("document.activeElement.id") == "tab-saved"
    ui.by_text("Tidepool")
    assert ui.js("document.documentElement.dataset.wall") == "silk"
    capture(ui, "saved")
    ui.click("#tab-colors")
    ui.write("#hex-canvasColor", "092B29")
    ui.write("#pick-textColor", "#000000")
    assert ui.js("!!document.querySelector('#look-colors .adjusted')")
    assert ui.js("parseFloat(document.querySelector('.theme-ratio').textContent)") >= 4.5
    assert style(ui, "#backdrop", "backgroundColor") == "rgb(9, 43, 41)"
    assert style(ui, "#prompt", "color") != "rgb(0, 0, 0)"
    ui.click("#look-undo")
    ui.write("#hex-accent", "#71E8CD")
    capture(ui, "colors")
    ui.click("#tab-layout")
    choose(ui, "#theme-font", "system")
    choose(ui, "#theme-spacing", "compact")
    ui.write("#theme-fontSize", 16)
    ui.write("#theme-leading", 165)
    ui.write("#theme-panelAlpha", 89)
    ui.write("#theme-sidebarAlpha", 95)
    ui.write("#theme-radius", 4)
    ui.write("#theme-radius", 22)
    assert style(ui, "#prompt", "fontSize") == "16px"
    assert style(ui, "#composer", "borderTopLeftRadius") == "22px"
    key(ui, "#theme-radius", "z", ",ctrlKey:true")
    assert style(ui, "#composer", "borderTopLeftRadius") == "20px"
    key(ui, "#theme-radius", "z", ",metaKey:true,shiftKey:true")
    assert style(ui, "#composer", "borderTopLeftRadius") == "22px"
    capture(ui, "layout")
    ui.click("#tab-theme")
    ui.click("#wall-aurora")
    ui.click("#tab-backdrop")
    choose(ui, "#theme-wallFit", "contain")
    assert style(ui, "#wallpaper", "backgroundSize") == "contain"
    choose(ui, "#theme-wallFit", "cover")
    ui.write("#theme-wallZoom", 110)
    ui.write("#theme-wallX", 61)
    ui.write("#theme-wallY", 35)
    ui.write("#theme-vignette", 37)
    ui.write("#theme-saturation", 125)
    ui.write("#theme-brightness", 112)
    ui.write("#theme-strength", 97)
    choose(ui, "#theme-animation", "drift")
    ui.write("#theme-speed", 50)
    assert style(ui, "#wallpaper", "backgroundPosition") == "61% 35%"
    assert style(ui, "#wall-motion", "animationDuration") == "72s"
    ui.write("#theme-blur", 13)
    assert style(ui, "#wall-motion", "animationName") == "none"
    ui.write("#theme-blur", 0)
    if not ui.js('matchMedia("(prefers-reduced-motion:reduce)").matches'):
        assert style(ui, "#wall-motion", "animationName") == "theme-drift"
    capture(ui, "backdrop")
    ui.click("#tab-saved")
    ui.write("#theme-name", "Sea glass")
    ui.click("#theme-add")
    ui.click("#look-reset")
    assert style(ui, "#wall-motion", "animationName") == "none"
    ui.click(".theme-load")
    ui.click(".theme-saved .icon:last-child")
    assert ui.js("!document.querySelector('.theme-load')")
    ui.click("#look-undo")
    assert ui.js("document.querySelector('.theme-load').textContent") == "Sea glass"
    save(ui)


def reload_and_share(ui):
    path = ui.root / "profile" / "appearance.json"
    original = path.read_bytes()
    settings = json.loads(original)
    assert settings["theme"]["fontSize"] == 16
    assert settings["theme"]["animation"] == "drift"
    assert settings["theme"]["radius"] == 22
    assert len(settings["presets"]) == 1
    ui.js("document.documentElement.dataset.ready='reloading'")
    ui.window.reload()
    ui.wait("document.documentElement?.dataset.ready==='yes'", 45)
    assistant(ui)
    ui.check_size()
    assert style(ui, "#composer", "borderTopLeftRadius") == "22px"
    ui.capture("theme-applied")
    open_appearance(ui)
    ui.click("#tab-saved")
    assert ui.js("document.querySelector('.theme-load').textContent") == "Sea glass"
    ui.by_text("Parchment")
    ui.click("#tab-layout")
    capture(ui, "light")
    ui.click("#look-cancel")
    assert path.read_bytes() == original
    assert style(ui, "#prompt", "fontSize") == "16px"

    # A real desktop download runs through the fixed JSON extension filter.
    open_appearance(ui)
    ui.js(RASTER)
    ui.wait("document.documentElement.dataset.wall==='custom'", 15)
    ui.click("#tab-saved")
    export = ui.root / "shared.json"
    with patch.object(QFileDialog, "getSaveFileName", return_value=(str(export), "")) as picker:
        ui.click("#theme-export")
        deadline = time.monotonic() + 10
        while not export.is_file() and time.monotonic() < deadline:
            QTest.qWait(60)
        picker.assert_called_once()
        assert export.is_file()
    text = export.read_text()
    contents = json.loads(text)
    assert contents["format"] == "aether-theme-v1"
    assert contents["background"] == "plain"
    assert contents["animation"] == "drift"
    assert "image" not in contents and "presets" not in contents
    assert "Sea glass" not in text and "synthetic-wallpaper" not in text
    assert export.stat().st_size < 4096

    ui.click("#look-reset")
    import_file(ui, json.dumps({**contents, "filename": "/unrelated"}))
    ui.wait("!document.getElementById('theme-status').hidden")
    assert not ui.js("!!document.getElementById('theme-preview-accept')")
    assert ui.js("document.documentElement.dataset.wall") == DEFAULTS["background"]
    import_file(ui, text)
    ui.wait("document.getElementById('theme-preview-accept')")
    assert ui.js("document.documentElement.dataset.wall") == DEFAULTS["background"]
    ui.click("#theme-preview-accept")
    assert ui.js("document.documentElement.dataset.wall") == "plain"
    assert style(ui, "#composer", "borderTopLeftRadius") == "22px"
    ui.click("#look-cancel")
    assert path.read_bytes() == original
    assert ui.js("document.documentElement.dataset.wall") == "aurora"


def compact(ui):
    ui.window.resize(720, 580)
    ui.wait("innerWidth<=720")
    open_appearance(ui)
    for name in ("theme", "colors", "layout", "backdrop", "saved"):
        ui.click("#tab-" + name)
        capture(ui, "compact-" + name)
    ui.click("#tab-layout")
    choose(ui, "#theme-font", "mono")
    choose(ui, "#theme-spacing", "airy")
    ui.write("#theme-fontSize", 18)
    ui.write("#theme-leading", 200)
    ui.write("#theme-radius", 28)
    ui.write("#theme-panelAlpha", 65)
    ui.write("#theme-sidebarAlpha", 65)
    ui.click("#tab-colors")
    ui.write("#pick-panelColor", "#ffffff")
    ui.write("#pick-textColor", "#000000")
    capture(ui, "compact-contrast")
    ui.click("#tab-saved")
    ui.write("#theme-name", "W" * 32)
    ui.click("#theme-add")
    capture(ui, "compact-extremes")
    ui.check_size()
    ui.click("#look-undo")
    ui.click(".theme-saved .icon:last-child")
    ui.click("#look-reset")
    save(ui)
    assert ui.app.dispatch("appearance", {})["preferences"] == DEFAULTS


def main(folder=None):
    with desktop_case(capture_dir=folder, isolated=True) as ui:
        assistant(ui)
        edit_live(ui)
        reload_and_share(ui)
        compact(ui)
    print("Theme previews, contrast, undo, save, reload, import, export and compact layout passed.")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)

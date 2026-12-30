"""Reorder and hide menu pages by mouse and keyboard, then reopen the workspace."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from aether.menu import MenuStore

from .desktop_case import desktop_case

ASSISTANT = "#sidebar nav[data-menu=assistant]"
DAILY = "#rail nav[data-menu=daily]"
TOOLS = "#rail nav[data-menu=tools]"


def listed(ui, script):
    return json.loads(ui.js(f"JSON.stringify({script})"))


def shown(ui, menu):
    return listed(
        ui,
        f"Array.from(document.querySelectorAll('{menu} [data-screen]'))"
        ".filter(x=>x.offsetWidth).map(x=>x.dataset.screen)",
    )


def rows(ui):
    return listed(ui, "Array.from(document.querySelectorAll('.menu-item'),x=>x.dataset.item)")


def saved(ui, expected):
    ui.wait_event(
        Poll(lambda: ui.app.menu.read() == expected), description=f"the saved menu {expected}"
    )


class Poll:
    def __init__(self, check):
        self.check = check

    def wait(self, _seconds):
        return self.check()


def reopen(ui):
    ui.js("document.documentElement.dataset.ready='reloading'")
    ui.window.reload()
    ui.wait("document.documentElement?.dataset.ready==='yes'", 45)


def edit(ui, button="#customize-menu"):
    """Wait out the previous dialog, whose rows stay until its close event."""
    ui.wait("!document.querySelector('.menu-items')")
    ui.click(button)
    ui.wait("document.querySelector('#dialog[open] .menu-items')")


def drag(ui, source, target, cancel=False):
    """Use real pointer events, so losing the pointer mid-drag would fail here."""

    def middle(item, part):
        x, y = listed(
            ui,
            f"(r=>[r.x+r.width/2,r.y+r.height/2])(document.querySelector("
            f"'.menu-item[data-item={item}] {part}').getBoundingClientRect())",
        )
        return QPoint(round(x), round(y))

    view = ui.window.focusProxy()
    start, end = middle(source, ".menu-grip"), middle(target, ".menu-grip")
    end += QPoint(0, 6 if end.y() > start.y() else -6)
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, start)
    for step in range(1, 9):
        QTest.mouseMove(view, start + (end - start) * step / 8)
        QTest.qWait(40)
    ui.wait("document.querySelector('.menu-item.dragging')")
    if cancel:
        QTest.keyClick(view, Qt.Key_Escape)
        ui.wait("!document.querySelector('#dialog[open]')")
    QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, end)
    ui.wait("!document.querySelector('.menu-item.dragging')")


def assistant_menu(ui):
    standard = shown(ui, ASSISTANT)
    assert standard[:3] == ["chat", "projects", "committee"], standard
    edit(ui)
    assert rows(ui) == standard
    assert ui.js("document.querySelector('.menu-item[data-item=chat] .switch').disabled")

    # Hide a page. It leaves the menu at once, and Search still opens it.
    ui.click(".menu-item[data-item=market] .switch")
    order = [page for page in standard if page != "market"]
    ui.wait(f"!document.querySelector('{ASSISTANT} [data-screen=market]').offsetWidth")
    assert shown(ui, ASSISTANT) == order
    saved(ui, {"assistant": {"order": standard, "hidden": ["market"]}})

    # The arrows keep focus, including at the end where the pressed one turns off.
    up = ".menu-item[data-item=committee] [aria-label='Move Committee up']"
    ui.js(f'document.querySelector("{up}").focus()')
    QTest.keyClick(ui.window.focusProxy(), Qt.Key_Space)
    ui.wait("document.querySelector('.menu-item:nth-child(2)').dataset.item==='committee'")
    assert ui.js("document.activeElement.ariaLabel") == "Move Committee up"
    QTest.keyClick(ui.window.focusProxy(), Qt.Key_Space)
    ui.wait("document.activeElement.ariaLabel==='Move Committee down'")
    assert "1 of 10" in ui.js("document.querySelector('#menu-status').textContent")
    assert shown(ui, ASSISTANT)[:3] == ["committee", "chat", "projects"]

    drag(ui, "usage", "projects")
    assert shown(ui, ASSISTANT)[:4] == ["committee", "chat", "usage", "projects"]
    drag(ui, "committee", "usage")
    expected = shown(ui, ASSISTANT)
    assert expected[:4] == ["chat", "usage", "committee", "projects"], expected
    assert ui.js("document.querySelector('#menu-status').textContent") == "Committee is now 3 of 10."
    ui.capture("customize-assistant")
    saved(ui, {"assistant": {"order": rows(ui), "hidden": ["market"]}})

    # A failed save puts the menu back and says so.
    with patch.object(ui.app.menu, "change", side_effect=ValueError("The disk is full.")):
        ui.click(".menu-item[data-item=agents] .switch")
        ui.wait("document.querySelector('#dialog-status').textContent==='The disk is full.'")
    ui.wait("document.querySelector('.menu-item[data-item=agents] .switch.enabled')")
    assert shown(ui, ASSISTANT) == expected

    # Escape during a drag abandons it.
    before = rows(ui)
    drag(ui, "library", "chat", cancel=True)
    edit(ui)
    assert rows(ui) == before and shown(ui, ASSISTANT) == expected
    ui.by_text("Done")

    # Another window's change shows up when the editor opens, and survives a save here.
    other = {"order": ["studio", "chat"], "hidden": ["studio"]}
    MenuStore(ui.root / "profile").change({"group": "tools", "menu": other})
    edit(ui)
    ui.click(".menu-item[data-item=agents] .switch")
    ui.wait(f"!document.querySelector('{ASSISTANT} [data-screen=agents]').offsetWidth")
    saved(ui, {"tools": other, "assistant": {"order": before, "hidden": ["agents", "market"]}})
    ui.click(".menu-item[data-item=agents] .switch")
    saved(ui, {"tools": other, "assistant": {"order": before, "hidden": ["market"]}})
    ui.by_text("Done")
    MenuStore(ui.root / "profile").change({"group": "tools", "menu": None})

    # A failed load shows the standard menu, but editing starts from the saved one.
    with patch.object(ui.app.menu, "read", side_effect=ValueError("Too many requests.")):
        reopen(ui)
        ui.js("document.querySelector('#customize-menu').click()")
        ui.wait("document.querySelector('#toast').textContent==='Too many requests.'")
        assert not ui.js("!!document.querySelector('dialog[open]')")
    edit(ui)
    if ui.js("!!document.querySelector('#rail')"):
        ui.by_text("Assistant sidebar")
        ui.wait("document.querySelector('.menu-item[data-item=market]')")
    assert rows(ui) == before
    ui.by_text("Done")

    reopen(ui)
    if ui.js("!!document.querySelector('#rail')"):
        ui.click("#rail [data-screen=chat]")
        ui.wait("document.body.dataset.page==='chat'")
    assert shown(ui, ASSISTANT) == expected

    # Open the hidden page. F6 still reaches the menu.
    QTest.keyClick(ui.window.focusProxy(), Qt.Key_K, Qt.ControlModifier)
    ui.wait("document.querySelector('#quick-find')")
    ui.write("#quick-find", ">market desk")
    QTest.keyClick(ui.window.focusProxy(), Qt.Key_Return)
    ui.wait("document.body.dataset.page==='market' && !document.querySelector('dialog[open]')")
    ui.js("document.querySelector('main').focus()")
    QTest.keyClick(ui.window.focusProxy(), Qt.Key_F6)
    ui.wait(f"document.activeElement===document.querySelector('{ASSISTANT} [data-screen=chat]')")

    for width, height in ((1380, 900), (960, 620)):
        ui.window.resize(width, height)
        ui.wait(f"innerWidth==={width} && innerHeight==={height}")
        edit(ui)
        assert ui.js(
            "{const d=document.querySelector('#dialogbody');d.scrollWidth<=d.clientWidth+1 &&"
            "document.querySelector('#dialogactions').getBoundingClientRect().bottom<=innerHeight}"
        )
        ui.check_size()
        ui.by_text("Done")
    ui.window.resize(1380, 900)
    ui.wait("innerWidth===1380")

    edit(ui)
    ui.click("#menu-reset")
    saved(ui, {})
    assert shown(ui, ASSISTANT) == standard == rows(ui)
    assert ui.js("document.activeElement.id") == "menu-reset"
    ui.by_text("Done")


def daily_menus(ui):
    ui.click("#sidebar [data-screen=today]")
    ui.wait("document.querySelector('#today').childElementCount")
    daily, tools = shown(ui, DAILY), shown(ui, TOOLS)
    for height in (900, 768, 640):
        ui.window.resize(1380, height)
        ui.wait(f"innerHeight==={height}")
        ui.wait("(rail=>rail.scrollHeight<=rail.clientHeight)(document.querySelector('#rail'))")
    ui.window.resize(1380, 900)
    ui.wait("innerHeight===900")
    assert tools == ["chat", "committee", "studio", "library"], tools
    edit(ui, "#rail [data-customize-menu]")
    assert rows(ui) == daily
    ui.click(".menu-item[data-item=meals] .switch")
    ui.click(".menu-item[data-item=habits] [aria-label='Move Habits up']")
    ui.by_text("AI shortcuts")
    ui.wait("document.querySelector('.menu-item[data-item=inbox]')")
    ui.click(".menu-item[data-item=inbox] .switch")
    ui.wait(f"document.querySelector('{TOOLS} [data-screen=inbox]').offsetWidth")
    ui.capture("customize-daily")
    assert shown(ui, TOOLS) == [*tools, "inbox"]
    daily = [page for page in daily if page not in ("meals", "habits", "journal")]
    daily[-1:-1] = ["habits", "journal"]
    assert shown(ui, DAILY) == daily
    ui.by_text("Done")
    ui.capture("daily-menu")
    ui.wait_event(
        Poll(lambda: "inbox" not in ui.app.menu.read().get("tools", {}).get("hidden", ["inbox"])),
        description="the saved AI shortcuts",
    )
    reopen(ui)
    assert shown(ui, DAILY) == daily
    assert shown(ui, TOOLS) == [*tools, "inbox"]
    ui.click("#rail [data-screen=inbox]")
    ui.wait("document.body.dataset.page==='inbox'")
    # Hiding every daily page leaves the Aether button as the way back to Today.
    ui.click("#sidebar [data-screen=today]")
    ui.wait("document.querySelector('#today').childElementCount")
    edit(ui, "#rail [data-customize-menu]")
    for page in daily:
        ui.click(f".menu-item[data-item={page}] .switch")
    ui.wait(f"document.querySelector('{DAILY}').hidden")
    ui.by_text("Done")
    assert ui.js("!!document.querySelector('.rail-brand').offsetWidth")


if __name__ == "__main__":
    with desktop_case(capture_dir=Path(sys.argv[1]) if len(sys.argv) > 1 else None) as ui:
        full = ui.js("!!document.querySelector('#rail')")
        if full:
            ui.click("#rail [data-screen=chat]")
            ui.wait("document.body.dataset.page==='chat'")
        assistant_menu(ui)
        if full:
            daily_menus(ui)
    print("Menu order, visibility, keyboard use, failed saves and reopening passed.")

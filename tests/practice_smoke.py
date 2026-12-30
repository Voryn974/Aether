"""Drive the offline practice exercises in Qt. Every price is fictional."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

from aether import generation, headlines, market
from aether.edition import FULL
from tests.desktop_case import desktop_case

NAV = '#sidebar [data-screen="market"]'
DISCLAIMER = "AI-generated analysis may be inaccurate and cannot be taken as financial advice."


def text(ui, selector):
    return ui.js(f"document.querySelector({json.dumps(selector)})?.innerText || ''")


def candles(ui):
    return ui.js("document.querySelectorAll('.px-candle').length")


def focused(ui):
    return ui.js("document.activeElement.id")


def press(ui, selector):
    """Focus first, as a keyboard user would, so focus handling is exercised."""
    ui.wait(f"document.querySelector({json.dumps(selector)})")
    ui.js(f"document.querySelector({json.dumps(selector)}).focus()")
    ui.click(selector)


def choose(ui, index):
    press(ui, f".px-exercises button:nth-child({index})")


def until(ui, heading):
    for _ in range(20):
        if text(ui, "#px-decision") == heading:
            return
        before = candles(ui)
        press(ui, "#px-next")
        assert candles(ui) == before + 1
    raise AssertionError(text(ui, ".px-page"))


def plan_check(ui):
    """Start with $1,000, buy two at $100, sell both at $110, 0.1% each side."""
    assert text(ui, ".mk-risk") == DISCLAIMER
    assert "Fictional prices" in text(ui, ".px-page")
    assert candles(ui) == 14
    assert ui.js("document.querySelector('#px-units').value") == "2"
    assert ui.js("document.querySelector('#px-fee').value") == "0.1"
    assert "$1,019.58" in text(ui, ".px-preview")
    ui.check_size()
    ui.capture("practice-decision")

    # Mistakes explain themselves and leave the exercise where it was.
    ui.write("#px-stop", "100")
    assert "stop below" in text(ui, ".px-preview")
    press(ui, "#px-confirm")
    ui.wait("!document.querySelector('#toast').hidden")
    assert text(ui, "#px-decision") == "Your decision"
    ui.write("#px-stop", "95")
    press(ui, "#px-confirm")
    assert text(ui, "#px-decision") == "Simulated position open"
    assert focused(ui) == "px-decision"
    assert "$799.80" in text(ui, ".px-panel")
    press(ui, "#px-next")
    assert focused(ui) == "px-next" and candles(ui) == 15
    assert text(ui, ".px-status").startswith("Exercise 1, candle 15 of 30.")
    ui.capture("practice-holding")
    until(ui, "Sold at the target")
    assert text(ui, "#px-ending strong") == "$1,019.58"
    assert "Ending balance $1,019.58" in text(ui, ".px-status")
    assert focused(ui) == "px-decision"
    ui.capture("practice-result")

    # Later candles are for looking back only.
    press(ui, "#px-next")
    assert text(ui, "#px-ending strong") == "$1,019.58"


def wait_and_skip(ui):
    choose(ui, 2)
    assert text(ui, ".px-status").startswith("Exercise 2, candle 14 of 28.")
    ui.write("#px-units", "4")
    press(ui, "#px-next")
    assert candles(ui) == 15 and text(ui, "#px-decision") == "Your decision"
    assert focused(ui) == "px-next"
    assert ui.js("document.querySelector('#px-units').value") == "4"
    press(ui, "#px-skip")
    assert text(ui, "#px-decision") == "You skipped this exercise"
    assert text(ui, "#px-ending strong") == "$1,000.00"


def unknown_order(ui):
    press(ui, "#px-following")
    press(ui, "#px-confirm")
    until(ui, "The order is unknown")
    assert focused(ui) == "px-decision"
    panel = text(ui, ".px-panel")
    assert "both your stop at $242.00 and your target at $262.00" in panel
    assert "does not say whether the high or the low came first" in panel
    assert not ui.js("!!document.querySelector('#px-next, #px-sell')")
    ui.capture("practice-unknown")

    # Leaving the page and returning keeps the pause and never picks an answer.
    ui.click("#sidebar [data-screen=chat]")
    ui.click(NAV)
    ui.wait("document.querySelector('#market:not([hidden]) #px-unknown')")
    press(ui, "#px-unknown")
    assert text(ui, "#px-decision") == "Result left open"
    assert " or " in text(ui, "#px-ending strong")
    press(ui, "#px-again")
    press(ui, "#px-confirm")
    until(ui, "The order is unknown")
    press(ui, "#px-assume-stop")
    assert text(ui, "#px-decision") == "Sold at the stop (your assumption)"
    results = text(ui, ".px-results")
    assert "Exercise 1" in results and "Exercise 2" in results and "assumption" in results


def layout(ui):
    from PySide6.QtTest import QTest

    ui.click(".px-candles summary")
    ui.wait(
        "document.querySelectorAll('.px-table tbody tr').length===document.querySelectorAll('.px-candle').length"
    )
    choose(ui, 4)
    ui.window.resize(720, 580)
    QTest.qWait(180)
    ui.check_size()
    assert not ui.js(
        "[...document.querySelectorAll('.px-page,.px-panel,.px-body')].some(x=>x.scrollWidth>x.clientWidth+2)"
    )
    ui.js("document.querySelector('.px-panel').scrollIntoView({block:'start'})")
    ui.capture("practice-compact")
    ui.window.resize(1380, 900)
    QTest.qWait(150)


def isolation_and_clear(ui):
    # The journal, its statistics and the market permission stay untouched.
    assert ui.app.dispatch("paper", {})["entries"] == []
    assert not ui.app.markets
    ui.click("#mk-explore")
    ui.wait("document.querySelector('#pp-open')")
    assert not ui.js("document.querySelector('.pp-row')")
    ui.click("#mk-practice")
    assert "Exercise 1" in text(ui, ".px-results")
    ui.click("#privacy")
    ui.by_text("Clear session")
    ui.click("#dialogactions .danger")
    ui.wait("!document.querySelector('#dialog').open")
    ui.click(NAV)
    ui.click("#mk-practice")
    ui.wait("document.querySelector('.px-page')")
    assert candles(ui) == 14 and not text(ui, ".px-results")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    blocked = AssertionError("The practice exercise must stay offline")
    with (
        patch.object(market, "fetch", side_effect=blocked) as prices,
        patch.object(headlines, "read_headlines", side_effect=blocked) as news,
        patch.object(generation, "generate", side_effect=blocked) as model,
        desktop_case(capture_dir=args.capture, isolated=True) as ui,
    ):
        if FULL:
            ui.click("#rail [data-screen=chat]")
        ui.click(NAV)
        ui.wait("document.querySelector('#mk-practice')")
        ui.click("#mk-practice")
        plan_check(ui)
        wait_and_skip(ui)
        unknown_order(ui)
        layout(ui)
        isolation_and_clear(ui)
        for call in (prices, news, model):
            call.assert_not_called()
        print("Practice smoke passed")

"""Keep one Tips panel open while navigating the offline desktop in either edition."""

import json
from unittest.mock import patch

from aether import desktop
from aether.edition import FULL
from tests.desktop_case import desktop_case


def check_topic(ui, heading):
    ui.wait(
        "document.querySelector('#tips-body > h3:first-child')?.textContent === "
        + json.dumps(heading)
    )
    assert ui.js("""(() => {
        const $ = id => document.getElementById(id);
        return document.querySelectorAll('#tips-panel').length === 1 &&
            !$('tips-panel').hidden && $('tips-toggle').getAttribute('aria-expanded') === 'true' &&
            $('tips-context').textContent === $('pagetitle').textContent &&
            $('tips-body').scrollTop === 0 &&
            $('tips-body').querySelectorAll(':scope > ol > li').length >= 2;
    })()"""), heading
    # Expanding related topics must not push the close button off-screen.
    ui.js("document.querySelectorAll('#tips-body details').forEach(el => el.open = true)")
    for width, height in ((720, 580), (1380, 900)):
        ui.window.resize(width, height)
        ui.wait(f"innerWidth === {width} && innerHeight === {height}")
        problems = ui.js("""(() => {
            const issues = [];
            for (const selector of ['body', '#shell', 'header', '.screen:not([hidden])',
                                  '#tips-panel', '#tips-body', '#tips-toggle', '#tips-close']) {
                const el = document.querySelector(selector);
                const r = el.getBoundingClientRect();
                if (el.scrollWidth > el.clientWidth + 2)
                    issues.push([selector, el.clientWidth, el.scrollWidth]);
                if (selector.startsWith('#tips-') &&
                    (!r.width || !r.height || r.left < 0 || r.top < 0 ||
                     r.bottom > innerHeight + 1 || r.right > innerWidth + 1))
                    issues.push([selector, r]);
            }
            return JSON.stringify(issues);
        })()""")
        assert problems == "[]", (heading, width, problems)
    ui.js("document.querySelectorAll('#tips-body details').forEach(el => el.open = false)")


def page(ui, name, heading):
    nav = "#rail" if ui.js("document.body.dataset.workspace === 'planner'") else "#sidebar"
    ui.click(f"{nav} [data-screen={name}]")
    ui.wait(
        f"document.body.dataset.page === '{name}' && "
        "document.querySelector('.screen:not([hidden])').firstElementChild"
    )
    check_topic(ui, heading)


def press_tab(ui, selector):
    ui.click(selector)
    ui.wait(
        f"document.querySelector({json.dumps(selector)})?.getAttribute('aria-pressed') === 'true'"
    )


def tab(ui, selector, heading):
    press_tab(ui, selector)
    check_topic(ui, heading)


def filters(ui, selector, *indices):
    """Changing just the filter should leave the active guide and its open sections alone."""
    ui.js("document.querySelector('#tips-body details').open = true")
    heading = ui.js("document.querySelector('#tips-body h3').textContent")
    for index in indices:
        press_tab(ui, f"{selector} button:nth-child({index})")
        assert ui.js("document.querySelector('#tips-body h3').textContent") == heading
        assert ui.js("document.querySelector('#tips-body details').open")


def planner(ui):
    check_topic(ui, "Plan today")
    page(ui, "calendar", "Schedule an event")
    page(ui, "food", "Log food and water")
    page(ui, "meals", "Plan meals")
    meals = ".meal-layout > .tabs button"
    ui.by_text("Overview")
    ui.wait("document.querySelector('.meal-overview')")
    check_topic(ui, "Plan meals")
    tab(ui, meals + ":nth-child(2)", "Use saved recipes")
    tab(ui, meals + ":nth-child(3)", "Prepare a grocery list")
    tab(ui, meals + ":nth-child(4)", "Manage pantry stock")
    tab(ui, meals + ":first-child", "Plan meals")
    page(ui, "workouts", "Plan or log a workout")
    for index in (2, 3, 1):
        tab(
            ui, f'[aria-label="Training report"] button:nth-child({index})', "Plan or log a workout"
        )
    page(ui, "insights", "Review activity")
    insights = '[aria-label="Insights views"] button'
    tab(ui, insights + ":nth-child(2)", "Record recovery")
    filters(ui, ".iv-period .tabs", 2, 3, 1)
    tab(ui, insights + ":nth-child(3)", "Use wearable exports")
    tab(ui, insights + ":first-child", "Review activity")
    page(ui, "journal", "Write a journal note")
    page(ui, "habits", "Track a habit")
    page(ui, "focus", "Start a focus timer")


def run():
    with desktop_case(isolated=True) as ui:
        assert ui.js("!!document.querySelector('#rail')") == FULL
        ui.click("#tips-toggle")
        if FULL:
            planner(ui)
        page(ui, "committee", "Compare and refine answers")
        page(ui, "agents", "Work with an agent")
        tab(ui, "#ag-canvas", "Organize the agent canvas")
        tab(ui, "#ag-activity", "See what’s running")
        tab(ui, "#ag-map", "Work with an agent")
        page(ui, "inbox", "Draft a reply")
        ui.click("#tips-body .tips-actions button")
        check_topic(ui, "Control external access")
        ui.click("#tips-body .tips-actions button")
        check_topic(ui, "Set response preferences")
        page(ui, "market", "Ask the research team")
        tab(ui, "#mk-explore", "Track a paper scenario")
        filters(ui, ".mk-intervals", 2, 1)
        filters(ui, ".mk-sources", 2, 3, 1)
        tab(ui, "#mk-practice", "Practice with fictional prices")
        tab(ui, "#mk-team", "Ask the research team")
        page(ui, "vault", "Work with Obsidian")
        vault = ui.root / "Notes"
        vault.mkdir()
        (vault / "First.md").write_text("See [[Second]]", encoding="utf-8")
        (vault / "Second.md").write_text("Another note", encoding="utf-8")
        with patch.object(desktop.QFileDialog, "getExistingDirectory", return_value=str(vault)):
            ui.click("#vault-connect")
            tab(ui, "#vault-views button:nth-child(2)", "Link two notes")
            tab(ui, "#vault-views button:first-child", "Work with Obsidian")
        page(ui, "usage", "Understand session usage")
        filters(ui, '[aria-label="Chart metric"]', 2, 1)
        usage = '[aria-label="Usage views"] button'
        tab(ui, usage + ":nth-child(2)", "Check system load")
        tab(ui, usage + ":first-child", "Understand session usage")
        page(ui, "instructions", "Set response preferences")
        page(ui, "privacy", "Control external access")
        ui.click("#tips-close")
        ui.wait("document.querySelector('#tips-panel').hidden")
        assert ui.js("document.activeElement.id") == "tips-toggle"


if __name__ == "__main__":
    run()

"""Test selection, memory warnings, offline and cloud consent, choosing and synthesis."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aether import generation, models
from tests.desktop_case import desktop_case


def dialog(ui, title):
    ui.wait(
        "document.querySelector('#dialog[open] #dialogtitle')?.textContent===" + json.dumps(title),
        12,
    )


def choose_model(ui, selector, model):
    ui.js(
        "{const el=document.querySelector(" + json.dumps(selector) + ");"
        "el.value=" + json.dumps(model) + ";el.dispatchEvent(new Event('change',{bubbles:true}))}"
    )


def over_budget(ui, *, removable=False):
    dialog(ui, "Some models exceed available memory")
    assert ui.js("document.querySelector('#dialogbody').textContent.includes('Summit 1B')")
    assert ui.js("document.querySelector('#dialogactions .primary').textContent") == (
        "Remove from selection" if removable else "Back to model selection"
    )
    ui.click("#dialogactions .primary")


def check_smaller_model(ui):
    dialog(ui, "Run local models?")
    assert ui.js("document.querySelector('#dialogbody').textContent.includes('Brook 1B')")
    assert not ui.js("document.querySelector('#dialogbody').textContent.includes('Summit 1B')")
    ui.click("#close")


def first_round_selection(ui):
    ui.click("#cm-start")
    dialog(ui, "Some models exceed available memory")
    ui.click("#close")
    assert ui.js("document.querySelectorAll('.cm-chip').length") == 4
    ui.click("#cm-start")
    over_budget(ui, removable=True)
    ui.wait("document.querySelectorAll('.cm-chip').length===3")
    assert not ui.js("document.querySelector('.cm-chips').textContent.includes('Summit 1B')")
    assert ui.js("document.querySelector('#cm-prompt').value.includes('town test')")
    ui.click("#cm-select")
    ui.by_text("Select all")
    ui.by_text("Done")
    ui.wait("document.querySelectorAll('.cm-chip').length===4")


def followup_selection(ui, smaller):
    # An oversized follow-up preserves the original members and edited text.
    for selector, title in (
        ("#cm-combine", "Combine & refine"),
        ("#cm-analyze", "Agreements & differences"),
    ):
        ui.click(selector)
        dialog(ui, title)
        ui.write("#dialogbody textarea", "Keep this edited prompt.")
        ui.click("#dialogactions .primary")
        over_budget(ui)
        dialog(ui, title)
        assert (
            ui.js("document.querySelector('#dialogbody textarea').value")
            == "Keep this edited prompt."
        )
        assert ui.js("document.querySelectorAll('.cm-chip').length") == 4
        choose_model(ui, "#dialogbody select", smaller)
        ui.click("#dialogactions .primary")
        check_smaller_model(ui)
        dialog(ui, title)
        assert ui.js("document.querySelector('#dialogbody select').value") == smaller
        ui.click("#close")

    ui.click("#cm-second")
    dialog(ui, "Second round")
    ui.write("#dialogbody textarea[rows='2']", "Check delivery access.")
    ui.click("#cm-second-start")
    over_budget(ui)
    dialog(ui, "Second round")
    assert ui.js("document.querySelectorAll('.cm-role input:checked').length") == 4
    assert ui.js("document.querySelector('#dialogbody textarea').value") == "Check delivery access."
    ui.click(".cm-role input")
    ui.click("#cm-second-start")
    check_smaller_model(ui)
    dialog(ui, "Second round")
    assert ui.js("document.querySelectorAll('.cm-role input:checked').length") == 3
    ui.click("#close")
    assert ui.js("document.querySelectorAll('.cm-chip').length") == 4


def shared_selection(ui, larger, smaller):
    ui.click("#sidebar [data-screen=inbox]")
    ui.wait("document.querySelector('#in-draft')")
    ui.write("#in-draft", "Thank you for the update.")
    ui.click("#in-refine")
    ui.wait("document.querySelector('#write-model')", 12)
    choose_model(ui, "#write-model", larger)
    ui.click("#write-go")
    over_budget(ui)
    dialog(ui, "Refine my draft")
    assert ui.js("document.querySelector('#write-model').value") == larger
    assert ui.js(
        "document.querySelector('#write-exact').value.includes('Thank you for the update.')"
    )
    choose_model(ui, "#write-model", smaller)
    ui.click("#write-go")
    check_smaller_model(ui)
    dialog(ui, "Refine my draft")
    ui.click("#close")

    # The desk returns to its unchanged assignments until the user edits them.
    ui.click("#sidebar [data-screen=market]")
    ui.click("#mk-explore")
    ui.click(".mk-extra summary")
    ui.click("#desk-assign")
    dialog(ui, "Assign desk models")
    choose_model(ui, ".desk-model", larger)
    ui.click("#dialogactions .primary")
    ui.click(".desk-role[data-role=Scout]")
    dialog(ui, "Ask Scout?")
    ui.click("#dialogactions .primary")
    over_budget(ui)
    ui.click("#desk-assign")
    dialog(ui, "Assign desk models")
    assert ui.js("document.querySelector('.desk-model').value") == larger
    choose_model(ui, ".desk-model", smaller)
    ui.click("#dialogactions .primary")
    ui.click(".desk-role[data-role=Scout]")
    dialog(ui, "Ask Scout?")
    ui.click("#dialogactions .primary")
    check_smaller_model(ui)


def main(capture_dir=None):
    ids = ["a" * 64, "b" * 64]
    local = [
        dict(
            id=uid,
            file=name + ".gguf",
            size=900 * 1024**2,
            kind="chat",
            category="gguf",
            repo="Local library",
            installed=True,
        )
        for uid, name in zip(ids, ["Summit 1B", "Brook 1B"], strict=True)
    ]
    by_id = {item["id"]: item for item in local}
    visits = []
    sends = []

    def committee(ids, strategy, release, prompt, report, cancelled):
        visits.append((ids, strategy, prompt))
        return {
            "answers": [
                {
                    "id": uid,
                    "text": (
                        "Consider making the town square pedestrian-only on weekends."
                        if uid == ids[0]
                        else "Ask local businesses about delivery access and set morning unloading hours."
                    ),
                    # Only the first model stops at its length limit.
                    **({"truncated": True} if uid == ids[0] else {}),
                }
                for uid in ids
            ]
        }

    def cloud(request, **kwargs):
        sends.append(request)
        return {
            "text": "Review accessibility and run a trial before committing to permanent street closures.",
            "truncated": len(sends) == 3,
        }

    with (
        desktop_case(capture_dir=capture_dir) as ui,
        patch.object(ui.app.hub, "inventory", return_value=local),
        patch.object(
            ui.app.hub, "_installed", side_effect=lambda uid: (SimpleNamespace(**by_id[uid]), None)
        ),
        patch.object(ui.app.hub, "hardware", return_value={"llama_server": True}),
        patch.object(ui.app.hub, "catalog", return_value=[]),
        patch.object(ui.app.committee, "run", side_effect=committee),
        patch.object(models, "_memory", return_value=(8 << 30, 3 << 30)),
        patch.object(generation, "generate", side_effect=cloud),
    ):
        c, w, j = ui.click, ui.wait, ui.js
        ui.app.dispatch("privacy", {"cloud": True})
        ui.app.dispatch("key", {"provider": "openai", "key": "simulated"})
        c("#sidebar [data-screen=committee]")
        w("document.querySelectorAll('.cm-chip').length===3", 15)
        c("#cm-select")
        w("document.querySelector('#cm-menu:popover-open')")
        ui.capture("committee-pick")
        ui.write("#cm-menu input[type=search]", "Brook")
        w("document.querySelectorAll('.cm-choice').length===1")
        c(".cm-choice input")
        w("document.querySelectorAll('.cm-chip').length===2")
        ui.by_text("Select all")
        ui.by_text("Done")
        w("document.querySelectorAll('.cm-chip').length===4")
        ui.write("#cm-prompt", "How should a town test a car-free main square?")
        with patch.dict(by_id[ids[0]], size=9 << 30):
            first_round_selection(ui)
        assert not visits and not sends
        c("#cm-start")
        w("document.getElementById('dialogtitle').innerText.includes('fit together')")
        ui.capture("committee-warning")
        c("#close")
        assert not visits and not sends
        c("#cm-start")
        ui.by_text("Run consecutively")
        w("document.getElementById('dialogtitle').innerText.includes('cloud')")
        assert not visits and not sends
        c("#close")
        c("#cm-start")
        ui.by_text("Run consecutively")
        ui.by_text("Send once")
        w("document.querySelectorAll('.cm-card .cm-include').length===4", 12)
        assert visits[0][:2] == (ids, "sequential") and len(sends) == 2
        assert j("document.querySelectorAll('.cm-card').length") == 4
        assert j("document.querySelectorAll('.cm-card .notice.truncated').length") == 1
        assert "allow longer answers" in j(
            "document.querySelector('.cm-card .notice.truncated').textContent"
        )
        ui.capture("committee-answers")
        ui.check_size()
        with patch.dict(by_id[ids[0]], size=9 << 30):
            followup_selection(ui, ids[1])
        assert len(visits) == 1 and len(sends) == 2
        c(".cm-card .cm-include input")
        ui.by_text("Choose")
        w("document.querySelector('#cm-final').value.includes('town square')")
        assert j("!!document.querySelector('.cm-result .notice.truncated')")
        c("#cm-combine")
        choose_model(
            ui, "#dialogbody select", "openai/" + ui.app.providers["openai"]["modes"]["chat"][0]
        )
        ui.by_text("Refine answer")
        w("document.getElementById('dialogtitle').innerText.includes('cloud')")
        assert j("document.querySelector('#dialogbody pre').innerText.includes('delivery access')")
        assert not j(
            "document.querySelector('#dialogbody pre').innerText.includes('pedestrian-only')"
        )
        assert len(sends) == 2
        ui.by_text("Send once")
        w("document.querySelector('#cm-final')?.value.includes('accessibility')")
        assert j("!!document.querySelector('.cm-result .notice.truncated')")
        assert len(sends) == 3
        ui.by_text("Use in chat")
        w("document.querySelector('#prompt').value.includes('accessibility')")
        assert len(sends) == 3
        with patch.dict(by_id[ids[0]], size=9 << 30):
            shared_selection(ui, ids[0], ids[1])
        assert len(visits) == 1 and len(sends) == 3
        c("#sidebar [data-screen=committee]")
        ui.window.resize(720, 580)
        w("window.innerWidth<800")
        ui.check_size()
        c("#privacy")
        ui.by_text("Clear session")
        c("#dialogactions .danger")
        w("!document.querySelector('#committee').childElementCount")
        assert not j("document.body.textContent.includes('delivery access')")
        print("Committee UI passed")


if __name__ == "__main__":
    import sys

    main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)

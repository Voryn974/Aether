"""Exercise local Committee review, data minimization and opt-in debate in Qt."""

import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aether import generation, models

from .committee_rounds_smoke import _LOCAL, choose, dialog, review, save_budget
from .desktop_case import desktop_case

QUESTION = "Which entrance needs a shelter? case@example.test"
SOURCE = "https://example.test/study"
PRIVATE = "Private scoring note"
LOCAL = "The north entrance needs shelter. Look at the study " + SOURCE
CLOUD = "Prioritize the south entrance. There is very little shade."
PRIMARY = "#dialogactions .primary"
TEXT = "#dialogbody textarea[rows='7']"
COMMITTEE = "#sidebar [data-screen=committee]"


def configure(ui, cloud_key):
    ui.click("#cm-budget")
    dialog(ui, "Committee budget")
    if not ui.js("document.querySelector('#cm-budget-enabled').checked"):
        ui.click("#cm-budget-enabled")
    ui.write("#cm-budget-limit", "0.0105")
    ui.write("#cm-budget-in-openai", "4")
    ui.write("#cm-budget-out-openai", "8")
    ui.click(".cm-prices summary")
    choose(ui, "#cm-price-model", cloud_key)
    ui.by_text("Add prices")
    ui.write(".cm-price-entry label:nth-child(1) input", "2")
    ui.click(PRIMARY)
    ui.wait("document.querySelector('#dialog-status').innerText.includes('two positive')")
    ui.write(".cm-price-entry label:nth-child(2) input", "1")
    ui.click(PRIMARY)
    ui.wait("!document.querySelector('#dialog').open")


def assert_layout(ui):
    ui.check_size()
    assert ui.js("""['#dialogbody','#dialogactions'].every(s=>{
        const el=document.querySelector(s);
        return el.scrollWidth <= el.clientWidth + 2;
    })""")


def responses(ui, count):
    # Streaming cards can finish before approval cleanup and the final review
    # controls have rendered. Assert against the complete, editable board.
    ui.wait(
        f"document.querySelectorAll('.cm-card .cm-answer').length==={count} && "
        "document.querySelector('#cm-review:not([hidden])') && "
        "!document.querySelector('#cm-budget').disabled",
        25,
    )


def question(ui, local, cloud):
    price = ((1024 + len(QUESTION.encode())) * 2 + 4096) / 1_000_000
    assert f"${price:.6f}".rstrip("0") in ui.js(
        "document.querySelector('.cm-cost summary').innerText"
    )
    ui.click("#cm-blind")
    for confirm in (False, True):
        ui.click("#cm-start")
        dialog(ui, "Review round budget")
        assert "Model prices $2 / $1" in ui.js("document.querySelector('#dialogbody').innerText")
        ui.click(PRIMARY)
        dialog(ui, "Run local models?")
        ui.click(PRIMARY)
        dialog(ui, "Send to cloud?")
        ui.by_text("Edit text")
        ui.write(".shared-text textarea", "x" * 5000)
        ui.by_text("Review edits")
        assert ui.js("document.querySelector('.shared-estimate').innerText.includes('exceeds')")
        assert ui.js("document.querySelector('#dialogactions .primary').disabled")
        ui.by_text("Restore original")
        ui.by_text("Check sensitive data")
        ui.by_text("Apply redactions")
        assert not ui.js("document.querySelector('#dialogactions .primary').disabled")
        assert "case@" not in ui.js("document.querySelector('.shared-exact').textContent")
        ui.click(PRIMARY)
        dialog(ui, "Review round budget")
        assert not local and not cloud
        if confirm:
            ui.click(PRIMARY)
        else:
            ui.click("#close")
            ui.wait("!document.querySelector('#cm-start').disabled")
            assert not ui.app.reviews._grants
    responses(ui, 2)
    assert local == [QUESTION]
    assert len(cloud) == 1 and cloud[0]["prompt"] == QUESTION.replace(
        "case@example.test", "[Email]"
    )
    assert not ui.app.reviews._grants


def annotate(ui, model):
    for n, score, weight in [(1, "3", "3"), (2, "4", "1")]:
        ui.click(f".cm-card:nth-child({n}) .cm-rate")
        dialog(ui, "Review response")
        choose(ui, "#cm-rating", score)
        choose(ui, "#cm-weight", weight)
        ui.write("#cm-feedback", PRIVATE)
        ui.click(PRIMARY)
        ui.wait(f"document.querySelectorAll('.cm-rank').length==={n}")
    assert ui.js("document.querySelector('.cm-rank').textContent.includes('3 × 3 = 9')")
    assert ui.js("document.querySelector('#cm-review').open")
    assert not ui.js("document.querySelector('#cm-debate')")
    ui.click(".cm-card .cm-flag")
    dialog(ui, "Add claim")
    ui.write("#cm-claim", "The north entrance should be prioritized.")
    choose(ui, ".cm-link-row:nth-child(1) .cm-stance", "supports")
    choose(ui, ".cm-link-row:nth-child(2) .cm-stance", "challenges")
    initial = ui.js("document.querySelector('.cm-quote').value")
    ui.write(".cm-quote", "This was never said.")
    ui.click(PRIMARY)
    ui.wait("document.querySelector('#dialog-status').innerText.includes('exact passage')")
    ui.write(".cm-quote", initial)
    choose(ui, "#cm-cited", SOURCE)
    assert ui.js("document.querySelector('#cm-source').value") == SOURCE
    choose(ui, "#cm-verdict", "supports")
    ui.click(PRIMARY)
    ui.wait("document.querySelector('#dialog-status').innerText.includes('quotation')")
    ui.write("#cm-excerpt", "Both entrances are used daily.")
    assert ui.js("document.querySelector('#cm-verdict').value") == "unverified"
    ui.window.resize(720, 580)
    ui.wait("innerWidth===720")
    assert_layout(ui)
    ui.capture("committee-evidence")
    ui.click(PRIMARY)
    ui.wait("document.querySelector('.cm-claim-card')")
    assert_layout(ui)
    board = ui.js("document.querySelector('#cm-review').outerHTML")
    assert (
        "Disagreement" in board and "Support 3 · Challenge 1" in board and "1 unverified" in board
    )
    assert all(
        name not in board for name in (PRIVATE, model, _LOCAL["file"], "openai", _LOCAL["id"])
    )
    assert not ui.js("document.querySelector('#cm-review a')")
    ui.click(".cm-evidence summary")
    ui.click(".cm-evidence .subtle")
    ui.wait("document.querySelector('.cm-answer mark')")
    assert ui.js("document.querySelector('.cm-answer mark').textContent") == initial
    ui.click(".cm-card:nth-child(2) .cm-include input")
    assert ui.js("document.querySelectorAll('.cm-rank').length===1")
    assert "Partial view" in ui.js("document.querySelector('.cm-claim-card').innerText")
    ui.click(".cm-card:nth-child(2) .cm-include input")
    ui.window.resize(1380, 900)
    ui.wait("innerWidth===1380")
    ui.js("document.querySelector('#cm-review').scrollIntoView()")
    ui.capture("committee-board")
    ui.by_text("Reveal models")
    assert _LOCAL["file"] in ui.js("document.querySelector('#cm-review').innerText")
    ui.by_text("Review claim")
    dialog(ui, "Review claim")
    choose(ui, "#cm-verdict", "inconclusive")
    ui.write("#cm-claim", "Prioritize the north entrance.")
    assert ui.js("document.querySelector('#cm-verdict').value") == "unverified"
    choose(ui, "#cm-verdict", "inconclusive")
    ui.click(PRIMARY)
    ui.wait("document.querySelector('.cm-claim-card').textContent.includes('Source inconclusive')")


def debate(ui, local, cloud):
    ui.click("#cm-debate")
    dialog(ui, "Debate pass 1")
    ui.click("#cm-debate-start")
    dialog(ui, "Debate pass 1")
    ui.wait("document.querySelector('#dialog-status').innerText.includes('exceeds')")
    ui.click("#close")
    save_budget(ui, "0.08")
    ui.click("#cm-debate")
    dialog(ui, "Debate pass 1")
    original = ui.js(f'document.querySelector("{TEXT}").value')
    assert "Reader review" not in original and PRIVATE not in original
    ui.write("#dialogbody textarea[rows='2']", "Discuss weather protection.")
    ui.write("#dialogbody .effort-slider", "3")
    ui.click(".cm-add-review")
    edited = ui.js(f'document.querySelector("{TEXT}").value')
    assert "Disagreement" in edited and PRIVATE not in edited
    assert "Both entrances" in edited and "Reader check: Source inconclusive" in edited
    ui.capture("committee-debate")
    ui.click("#cm-debate-start")
    expected = review(ui, local=True, accept=False)
    dialog(ui, "Debate pass 1")
    assert (len(local), len(cloud)) == (1, 1)
    assert edited == ui.js(f'document.querySelector("{TEXT}").value')
    ui.click("#cm-debate-start")
    assert review(ui, local=True) == expected
    responses(ui, 4)
    assert len(expected) == 2 and local[-1] == {_LOCAL["id"]: expected[0]}
    assert cloud[-1]["prompt"] == expected[1] and cloud[-1]["options"]["effort"] == "high"
    assert all(PRIVATE not in text and "Debate pass 1" in text for text in expected)
    assert (len(local), len(cloud)) == (2, 2)
    assert ui.js("document.querySelector('#cm-second').disabled")
    assert "No positions" in ui.js("document.querySelector('.cm-claim-card').innerText")
    ui.click("#cm-debate")
    dialog(ui, "Debate pass 2")
    ui.by_text("Use latest pass")
    context = ui.js(f'document.querySelector("{TEXT}").value')
    assert "Response 3" in context and "Response 1" not in context
    assert "Reader review" not in context and PRIVATE not in context
    ui.click(".cm-role:nth-child(2 of .cm-role) input")
    ui.click("#cm-debate-start")
    dialog(ui, "Run local models?")
    ui.click(PRIMARY)
    responses(ui, 5)
    assert (len(local), len(cloud)) == (3, 2)
    ui.click("#cm-debate")
    dialog(ui, "Debate pass 3")
    ui.click(".cm-role input")
    ui.click("#cm-debate-start")
    assert len(review(ui)) == 1
    responses(ui, 6)
    assert (len(local), len(cloud)) == (3, 3)
    assert ui.js("document.querySelector('#cm-debate').disabled")
    assert not ui.app.reviews._grants
    assert all(PRIVATE not in r["prompt"] for r in cloud)


def reset(ui, local, cloud):
    ui.click("#cm-budget")
    dialog(ui, "Committee budget")
    ui.js("window.stalePriceSave=document.querySelector('#dialogactions .primary')")
    ui.click("#close")
    ui.click("#sidebar [data-screen=usage]")
    ui.by_text("Clear usage")
    ui.click("#dialogactions .danger")
    ui.wait("document.querySelector('.us-blank')")
    ui.js("window.stalePriceSave.click()")
    ui.click(COMMITTEE)
    ui.wait("document.querySelector('.cm-cost')?.innerText.includes('unpriced')")
    ui.click("#cm-budget")
    dialog(ui, "Committee budget")
    assert not ui.js("document.querySelector('.cm-price-entry')")
    ui.click("#close")
    ui.by_text("New round")
    ui.wait("!document.querySelector('#cm-review')")
    assert ui.js("document.querySelector('#cm-prompt').value") == ""
    assert (len(local), len(cloud)) == (3, 3)


def delayed_approval(ui, local, cloud, clear):
    """A late edited copy cannot replace another dialog or survive session clear."""
    ui.write("#cm-prompt", QUESTION)
    ui.click("#cm-start")
    for heading in ["Review round budget", "Run local models?"]:
        dialog(ui, heading)
        ui.click(PRIMARY)
    dialog(ui, "Send to cloud?")
    ui.by_text("Edit text")
    ui.write(".shared-text textarea", "Single send only.")
    ui.by_text("Review edits")
    issued = threading.Event()
    finish = threading.Event()
    released = threading.Event()
    dispatch = ui.app.dispatch

    def hold(action, payload):
        result = dispatch(action, payload)
        if action == "cloud-approve":
            issued.set()
            assert finish.wait(20)
        elif action == "cloud-release":
            released.set()
        return result

    with patch.object(ui.app, "dispatch", side_effect=hold):
        try:
            ui.click(PRIMARY)
            ui.wait_event(issued)
            assert ui.js("document.querySelector('#cm-budget').disabled")
            assert ui.js("document.querySelector('#cm-prompt').disabled")
            enabled = ui.js(
                """Array.from(document.querySelectorAll('.cm-compose button:not(:disabled)'))
                    .map(button => button.id || button.textContent.trim()).join(',')"""
            )
            assert enabled == "cm-stop", enabled
            ui.js("document.querySelector('#cm-budget').click()")
            assert not ui.js("document.querySelector('#dialog').open")
            if clear:
                ui.click("#privacy")
                ui.by_text("Clear session")
                ui.click("#dialogactions .danger")
                ui.wait("!document.querySelector('#committee').childElementCount", 12)
            else:
                ui.click("#quick-open")
                ui.wait("document.querySelector('#quick-palette').open")
        finally:
            finish.set()
        ui.wait_event(released)
    if not clear:
        ui.wait("!document.querySelector('#cm-budget').disabled")
        assert ui.js("document.querySelector('#quick-palette').open")
        assert not ui.js("document.querySelector('#dialog').open")
        assert not ui.app.reviews._grants
        assert (len(local), len(cloud)) == (3, 3)
        ui.js("document.querySelector('#quick-palette').close()")
        return
    ui.click(COMMITTEE)
    ui.wait("document.querySelectorAll('.cm-chip').length===1", 15)
    assert not ui.app.reviews._grants
    assert not ui.js("document.querySelector('#dialog').open")
    ui.click("#cm-budget")
    dialog(ui, "Committee budget")
    assert not ui.js("document.querySelector('#cm-budget-enabled').checked")
    assert not ui.js("document.querySelector('.cm-price-entry')")
    assert not ui.js("document.querySelector('#cm-budget-in-openai').value")
    assert (len(local), len(cloud)) == (3, 3)


def main():
    local, cloud = [], []

    def on_local(ids, strategy, release, prompt, report, cancelled):
        assert ids == [_LOCAL["id"]]
        local.append(prompt)
        return {
            "answers": [
                {"id": _LOCAL["id"], "text": LOCAL if len(local) == 1 else "Review opening hours."}
            ]
        }

    def on_cloud(request, **kwargs):
        cloud.append(request)
        return {"text": CLOUD if len(cloud) == 1 else "Verify temperatures."}

    with (
        desktop_case(capture_dir=Path(sys.argv[1]) if len(sys.argv) > 1 else None) as ui,
        patch.object(ui.app.hub, "inventory", return_value=[_LOCAL]),
        patch.object(ui.app.hub, "_installed", return_value=(SimpleNamespace(**_LOCAL), None)),
        patch.object(ui.app.hub, "hardware", return_value={"llama_server": True}),
        patch.object(ui.app.hub, "catalog", return_value=[]),
        patch.object(ui.app.committee, "run", side_effect=on_local),
        patch.object(models, "_memory", return_value=(8 << 30, 6 << 30)),
        patch.object(generation, "generate", side_effect=on_cloud),
    ):
        ui.app.dispatch("privacy", {"cloud": True})
        ui.app.dispatch("key", {"provider": "openai", "key": "simulated-session-value"})
        provider = next(p for p in ui.app.dispatch("state", {})["providers"] if p["id"] == "openai")
        model = provider["modes"]["chat"][0]
        if ui.js("!!document.getElementById('rail')"):
            ui.click("#rail [data-screen=chat]")
        ui.click(COMMITTEE)
        ui.wait("document.querySelectorAll('.cm-chip').length===2", 15)
        ui.write("#cm-prompt", QUESTION)
        configure(ui, "openai/" + model)
        question(ui, local, cloud)
        annotate(ui, model)
        debate(ui, local, cloud)
        reset(ui, local, cloud)
        configure(ui, "openai/" + model)
        delayed_approval(ui, local, cloud, False)
        delayed_approval(ui, local, cloud, True)


if __name__ == "__main__":
    main()
    print("Committee reviews, debate passes, privacy and estimates passed.")

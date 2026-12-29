"""Exercise Committee groups, blind comparison, roles and budgets using simulated models."""

import argparse
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aether import generation, models
from tests.desktop_case import desktop_case

_LOCAL = {
    "id": "c" * 64,
    "file": "Meadow.gguf",
    "size": 600 << 20,
    "kind": "chat",
    "category": "gguf",
    "repo": "Local library",
    "installed": True,
}
_GROUP = "Review team"
_QUESTION = "How could the library improve bicycle parking?"
_EDITED = "Add covered racks along the south entrance."
_COMMITTEE = "#sidebar [data-screen=committee]"


def dialog(ui, name):
    ui.wait(
        "document.querySelector('#dialog').open && document.querySelector('#dialogtitle').textContent==="
        + json.dumps(name)
    )


def choose(ui, selector, value):
    ui.js(
        "{const element=document.querySelector(" + json.dumps(selector) + ");"
        "element.value="
        + json.dumps(value)
        + ";element.dispatchEvent(new Event('change',{bubbles:true}))}"
    )


def save_budget(ui, cap, rate=""):
    ui.click("#cm-budget")
    dialog(ui, "Committee budget")
    if not ui.js("document.querySelector('#cm-budget-enabled').checked"):
        ui.click("#cm-budget-enabled")
    ui.write("#cm-budget-limit", cap)
    if rate:
        ui.write("#cm-budget-in-openai", rate)
        ui.write("#cm-budget-out-openai", rate)
    ui.click("#dialogactions .primary")
    ui.wait("!document.querySelector('#dialog').open")


def review(ui, local=False, accept=True):
    dialog(ui, "Review round budget")
    ui.click("#dialogactions .primary")
    prompts = []
    for title in (["Run local models?"] if local else []) + ["Send to cloud?"]:
        dialog(ui, title)
        prompts.extend(
            json.loads(
                ui.js(
                    "JSON.stringify(Array.from(document.querySelectorAll('#dialogbody pre'),p=>p.textContent))"
                )
            )
        )
        if title == "Send to cloud?" and not accept:
            ui.click("#dialogactions .secondary")
        else:
            ui.click("#dialogactions .primary")
    return prompts


def check_local_limits(ui, local_requests, cloud_requests):
    """Count local preferences in the initial, refinement and role prompts."""
    before = len(local_requests), len(cloud_requests)
    ui.click("#sidebar [data-screen=instructions]")
    ui.wait("document.querySelector('#instructions-text')")
    ui.write("#instructions-text", "Prefer short paragraphs. " * 80)
    ui.click("#instructions-cloud")
    ui.click("#instructions-save")
    ui.wait("document.querySelector('#instructions .chip')?.textContent==='Local only'")
    ui.click(_COMMITTEE)
    ui.wait("document.querySelectorAll('.cm-chip').length===1")
    long_text = "A" * 4300
    ui.write("#cm-prompt", long_text)
    assert ui.js("document.querySelector('#cm-start').disabled")
    ui.write("#cm-prompt", _QUESTION)
    ui.click("#cm-start")
    dialog(ui, "Run local models?")
    exact = ui.js("document.querySelector('#dialogbody pre').textContent")
    assert "Prefer short paragraphs." in exact and exact.endswith(_QUESTION)
    ui.click("#dialogactions .primary")
    ui.wait(
        "document.querySelector('.cm-answer') && !document.querySelector('#cm-combine').disabled"
    )
    assert local_requests[-1] == exact
    ui.click("#cm-combine")
    ui.write("#dialogbody textarea", long_text)
    assert ui.js("document.querySelector('#dialogactions .primary').disabled")
    ui.write("#dialogbody textarea", _EDITED)
    assert not ui.js("document.querySelector('#dialogactions .primary').disabled")
    ui.click("#close")
    ui.click("#cm-second")
    ui.write("#dialogbody textarea[rows='7']", long_text)
    assert ui.js("document.querySelector('#cm-second-start').disabled")
    ui.write("#dialogbody textarea[rows='7']", _EDITED)
    assert not ui.js("document.querySelector('#cm-second-start').disabled")
    ui.click("#close")
    assert (len(local_requests), len(cloud_requests)) == (before[0] + 1, before[1])


def check_missing_models(ui, local_requests, cloud_requests):
    """A saved group exposes missing IDs and never auto-connects or submits."""
    before = len(local_requests), len(cloud_requests)
    model = "gpt-example"
    unknown = "d" * 64
    saved = {"groups": [{"name": "Custom team", "members": ["openai/" + model, unknown]}]}
    ui.app.dispatch("committee-groups-save", saved)
    ui.click("#cm-groups")
    dialog(ui, "Model groups")
    ui.click("#dialogbody .cm-missing summary")
    body = ui.js("document.querySelector('#dialogbody').innerText")
    assert "0 available" in body and "2 missing" in body
    assert model in body and "OpenAI" in body and unknown in body
    assert "Model library" in body
    assert (
        ui.js("document.querySelectorAll('.cm-missing [aria-label^=\"Copy model ID\"]').length")
        == 2
    )
    assert ui.js(
        "Array.from(document.querySelectorAll('#dialogbody button')).find(b=>b.textContent==='Load').disabled"
    )
    ui.click(".cm-missing button.subtle")
    ui.wait("document.querySelector('#privacyPage .keyrow')")
    assert not ui.app.keys
    ui.app.dispatch("privacy", {"cloud": True})
    ui.app.dispatch("key", {"provider": "openai", "key": "simulated-session-value"})
    ui.app.dispatch("cloud-model-add", {"provider": "openai", "model": model})
    ui.js("window.previousGroupPicker=document.querySelector('#cm-groups')")
    ui.click(_COMMITTEE)
    ui.wait("!window.previousGroupPicker.isConnected")
    ui.click("#cm-groups")
    dialog(ui, "Model groups")
    ui.wait("document.querySelector('#dialogbody').textContent.includes('1 missing')")
    ui.by_text("Load")
    ui.wait("document.querySelector('.cm-chip')?.textContent.includes('gpt-example')")
    assert ui.js("document.querySelectorAll('.cm-chip').length") == 1
    assert ui.app.dispatch("committee-groups", {}) == saved
    assert (len(local_requests), len(cloud_requests)) == before


def exercise(ui, local_requests, cloud_requests, capture=False):
    ui.app.dispatch("privacy", {"cloud": True})
    ui.app.dispatch("key", {"provider": "openai", "key": "simulated-session-value"})
    if ui.js("!!document.getElementById('rail')"):
        ui.click("#rail [data-screen=chat]")
    ui.click(_COMMITTEE)
    ui.wait("document.querySelectorAll('.cm-chip').length===2", 15)
    ui.write("#cm-prompt", _QUESTION)
    ui.click("#cm-groups")
    dialog(ui, "Model groups")
    ui.write("#cm-group-name", _GROUP)
    ui.by_text("Save group")
    ui.wait("document.querySelector('#dialogbody h3')?.textContent==='Review team'")
    groups = ui.app.dispatch("committee-groups", {})["groups"]
    assert len(groups) == 1 and groups[0]["name"] == _GROUP
    keys = groups[0]["members"]
    cloud_key = next(key for key in keys if key.startswith("openai/"))
    assert set(keys) == {_LOCAL["id"], cloud_key}
    assert set(groups[0]) == {"name", "members"}
    ui.capture("committee-groups")
    ui.by_text("Done")
    ui.click(".cm-chip")
    assert ui.js("document.querySelectorAll('.cm-chip').length") == 1
    ui.click("#cm-groups")
    ui.by_text("Load")
    ui.wait("document.querySelectorAll('.cm-chip').length===2")

    # A capped mixed batch cannot start when a selected provider lacks a price.
    save_budget(ui, "0.04")
    ui.click("#cm-start")
    ui.wait("document.querySelector('#toast').textContent.includes('positive')")
    assert not local_requests and not cloud_requests
    save_budget(ui, "0.04", "1")
    ui.write(".cm-efforts .effort-slider", "2")
    ui.click("#cm-blind")
    ui.click("#cm-start")
    assert review(ui, True, False) == [_QUESTION, _QUESTION]
    ui.wait("document.querySelector('.cm-compose').textContent.includes('$0.00 of $0.04 reserved')")
    assert not local_requests and not cloud_requests
    ui.click("#cm-start")
    assert review(ui, True) == [_QUESTION, _QUESTION]
    ui.wait("document.querySelectorAll('.cm-card .cm-answer').length===2", 12)
    assert local_requests == [_QUESTION]
    assert [r["prompt"] for r in cloud_requests] == [_QUESTION]
    assert cloud_requests[0]["options"]["effort"] == "medium"
    assert ui.js(
        "Array.from(document.querySelectorAll('.cm-card')).every(node=>node.innerText.includes('Identity hidden') && !node.innerText.includes('OpenAI') && !node.innerText.includes('Meadow'))"
    )
    assert not ui.js("!!document.querySelector('#cm-analyze')")
    if capture:
        ui.wait("document.querySelector('#toast').hidden", 7)
        ui.capture("committee-blind")
    first = ui.js("document.querySelector('.cm-card .cm-answer').textContent")
    ui.by_text("Choose")
    ui.wait("document.querySelector('#cm-analyze')")
    assert ui.js("document.querySelector('#cm-final').value") == first
    assert ui.js("document.querySelector('.cm-grid').innerText.includes('Meadow.gguf')")

    # Compare only after seeing the exact composed prompt. Keep the chosen answer intact.
    ui.click("#cm-analyze")
    dialog(ui, "Agreements & differences")
    choose(ui, "#dialogbody select", cloud_key)
    ui.write("#dialogbody .effort-slider", "3")
    analysis = ui.js("document.querySelector('#dialogbody textarea').value")
    assert (
        "Compare the supplied drafts" in analysis
        and "bike shelter" in analysis
        and "rack" in analysis
    )
    analysis += "\n\nKeep this short."
    ui.write("#dialogbody textarea", analysis)
    ui.click("#dialogactions .primary")
    assert review(ui) == [analysis]
    ui.wait(
        "document.querySelector('.cm-analysis .cm-answer')?.textContent.includes('weather')", 12
    )
    assert cloud_requests[-1]["prompt"] == analysis
    assert cloud_requests[-1]["options"]["effort"] == "high"
    assert ui.js("document.querySelector('#cm-final').value") == first
    ui.capture("committee-analysis")

    # The receiver sees only the edited answer and individual role. No hidden history.
    ui.click(".cm-card .cm-include input")
    assert ui.js("document.querySelector('#cm-analyze').disabled")
    ui.write("#cm-final", _EDITED)
    ui.click("#cm-second")
    dialog(ui, "Second round")
    assert first not in ui.js("document.querySelector('#dialogbody textarea[rows=\"7\"]').value")
    ui.by_text("Use edited answer")
    ui.write("#dialogbody textarea[rows='2']", "Prioritize inclusive access.")
    choose(ui, ".cm-role:nth-child(1 of .cm-role) select", "Editor")
    choose(ui, ".cm-role:nth-child(2 of .cm-role) select", "Skeptic")
    ui.click(".cm-role:nth-child(3 of .cm-role) input")
    choose(ui, ".cm-role:nth-child(3 of .cm-role) select", "Planner")
    ui.write("#dialogbody .effort-control:nth-child(1 of .effort-control) .effort-slider", "1")
    ui.write("#dialogbody .effort-control:nth-child(2 of .effort-control) .effort-slider", "3")
    ui.wait("document.querySelectorAll('#dialogbody pre').length===3")
    expected = json.loads(
        ui.js(
            "JSON.stringify(Array.from(document.querySelectorAll('#dialogbody pre'),p=>p.textContent))"
        )
    )
    for role, prompt in zip(("editor", "skeptic", "planner"), expected, strict=True):
        assert prompt.startswith("Act as the " + role + ".")
        assert _EDITED in prompt and first not in prompt
        assert "Prioritize inclusive access." in prompt
    ui.capture("committee-role-setup")
    ui.click("#cm-second-start")
    assert review(ui, True) == expected
    ui.wait(
        "document.querySelectorAll('.cm-card .cm-answer').length===5 && !document.querySelector('#cm-combine').disabled",
        12,
    )
    assert local_requests[-1] == {_LOCAL["id"]: expected[0]}
    assert sorted(r["prompt"] for r in cloud_requests[-2:]) == sorted(expected[1:])
    assert {r["prompt"]: r["options"]["effort"] for r in cloud_requests[-2:]} == {
        expected[1]: "low",
        expected[2]: "high",
    }
    assert ui.js("document.querySelector('#cm-second').disabled")
    assert ui.js("document.querySelector('.cm-grid').innerText.includes('Round 2 · Skeptic')")
    assert len(local_requests) == 2 and len(cloud_requests) == 4
    ui.capture("committee-second")

    # Lowering the limit never forgives earlier reservations. A blocked refinement sends nothing.
    save_budget(ui, "0.001")
    ui.click("#cm-combine")
    choose(ui, "#dialogbody select", cloud_key)
    ui.click("#dialogactions .primary")
    dialog(ui, "Combine & refine")
    ui.wait(
        "!document.querySelector('#dialog-status').hidden && document.querySelector('#dialog-status').textContent.includes('exceeds')"
    )
    ui.click("#dialogactions .secondary")
    assert len(cloud_requests) == 4
    save_budget(ui, "0.05")
    ui.click("#cm-combine")
    choose(ui, "#dialogbody select", cloud_key)
    synthesis = ui.js("document.querySelector('#dialogbody textarea').value")
    assert first not in synthesis and "clear, accurate answer" in synthesis
    ui.click("#dialogactions .primary")
    assert review(ui) == [synthesis]
    ui.wait("document.querySelector('#cm-final')?.value.includes('covered parking')", 12)
    assert len(cloud_requests) == 5 and cloud_requests[-1]["prompt"] == synthesis
    assert cloud_requests[-1]["options"]["effort"] == "medium"
    assert all(not request.get("history") for request in cloud_requests)
    ui.window.resize(720, 580)
    ui.wait("window.innerWidth<800")
    ui.check_size()

    # Groups persist across a session clear, excluding prompts, rates and credentials.
    ui.click("#privacy")
    ui.by_text("Clear session")
    ui.click("#dialogactions .danger")
    ui.wait("!document.querySelector('#committee').childElementCount")
    ui.click(_COMMITTEE)
    ui.wait("document.querySelectorAll('.cm-chip').length===1", 15)
    assert ui.js("document.querySelector('.cm-compose').textContent.includes('Round limit off')")
    assert ui.js("document.querySelector('#cm-prompt').value") == ""
    assert ui.app.dispatch("committee-groups", {})["groups"] == groups
    assert not ui.app.keys
    ui.click("#cm-groups")
    dialog(ui, "Model groups")
    assert ui.js("document.querySelector('#dialogbody').textContent.includes('1 missing')")
    ui.click("#dialogbody .cm-missing summary")
    assert cloud_key.split("/", 1)[1] in ui.js("document.querySelector('.cm-missing').innerText")
    ui.by_text("Load")
    ui.wait("document.querySelectorAll('.cm-chip').length===1")
    ui.click("#cm-groups")
    dialog(ui, "Model groups")
    ui.click("#dialogbody [aria-label='Delete Review team']")
    dialog(ui, "Delete saved group?")
    ui.click("#dialogactions .danger")
    ui.wait("document.querySelector('#dialogbody').textContent.includes('No saved groups')")
    assert ui.app.dispatch("committee-groups", {})["groups"] == []
    ui.by_text("Done")
    check_local_limits(ui, local_requests, cloud_requests)
    check_missing_models(ui, local_requests, cloud_requests)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    capture = parser.parse_args().capture
    local_requests = []
    cloud_requests = []

    def local(ids, strategy, release, prompt, report, cancelled):
        local_requests.append(prompt)
        result = (
            "Build a bike shelter near the entrance."
            if isinstance(prompt, str)
            else "Choose accessible paths."
        )
        return {"answers": [{"id": id, "text": result} for id in ids]}

    def cloud(request, **kwargs):
        cloud_requests.append(request)
        prompt = request["prompt"]
        if prompt.startswith("Compare the supplied"):
            return {"text": "The proposals differ on weather protection."}
        if prompt.startswith("Act as the"):
            return {"text": "Check access before construction."}
        if prompt.startswith("Write one clear"):
            return {"text": "Provide covered parking near accessible paths."}
        return {"text": "Add bike racks by the main entrance."}

    with (
        desktop_case(capture_dir=capture) as ui,
        patch.object(ui.app.hub, "inventory", return_value=[_LOCAL]),
        patch.object(ui.app.hub, "_installed", return_value=(SimpleNamespace(**_LOCAL), None)),
        patch.object(ui.app.hub, "hardware", return_value={"llama_server": True}),
        patch.object(ui.app.hub, "catalog", return_value=[]),
        patch.object(ui.app.committee, "run", side_effect=local),
        patch.object(models, "_memory", return_value=(8 << 30, 6 << 30)),
        patch.object(generation, "generate", side_effect=cloud),
    ):
        exercise(ui, local_requests, cloud_requests, capture=bool(capture))
    print("Advanced Committee checks passed.")


if __name__ == "__main__":
    main()

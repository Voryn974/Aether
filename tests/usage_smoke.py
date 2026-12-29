"""Drive the desktop Usage UI in a temporary profile, without a provider connection."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from unittest.mock import patch

from aether import generation
from tests.desktop_case import desktop_case

USAGE = '#sidebar [data-screen="usage"]'
DIALOG = 'document.querySelector("#dialog").open'


def counts(ui):
    return json.loads(
        ui.js(
            'JSON.stringify(Array.from(document.querySelectorAll(".us-value"),node=>node.textContent))'
        )
    )


def check_integration(ui):
    """Exercise the actual chat and memory-clear hooks with simulated Ollama."""
    if ui.js('!!document.getElementById("rail")'):
        ui.click('#rail [data-screen="chat"]')
    ui.click(USAGE)
    ui.wait('document.querySelector(".us-blank")')
    assert counts(ui) == ["0"] * 4
    assert ui.js('document.querySelector(".us-toolbar>.secondary").disabled')
    ui.capture("usage-empty")
    ui.by_text("Machine")
    ui.wait('document.querySelector(".us-machine-summary")', seconds=45)
    ui.by_text("Refresh")
    ui.wait('document.querySelector(".us-disk")', seconds=45)
    assert str(ui.root) not in ui.js('document.querySelector("#usage").innerText')
    ui.by_text("Session")
    ui.click('#sidebar [data-screen="chat"]')
    answers = [
        {"text": "Private response", "usage": {"input": 160, "output": 55}},
        {"text": "Next"},
    ]
    with (
        patch.object(generation, "discover", return_value=["Local-Test"]),
        patch.object(generation, "generate", side_effect=answers) as provider,
    ):
        ui.click("#topmodel")
        ui.click('dialog .choice:has(input[aria-label="Ollama"]) button')
        ui.wait('document.querySelector("dialog input[aria-label=Ollama]").checked')
        ui.click("#dialogactions .primary")
        for i, msg in enumerate(["Private prompt", "abcd"]):
            if i:
                ui.click("#new")
            ui.write("#prompt", msg)
            ui.click("#send")
            ui.wait(
                f'document.querySelector(".prose")?.textContent==={json.dumps(answers[i]["text"])}'
            )
        assert provider.call_count == 2
    ui.click(USAGE)
    ui.wait('document.querySelectorAll(".us-event").length===2')
    assert counts(ui) == ["2", "215", "2", "0"], counts(ui)
    content = ui.js('document.querySelector("#usage").innerText')
    assert "Private prompt" not in content and "Private response" not in content
    assert "Local-Test" in content
    ui.click("#privacy")
    ui.by_text("Clear session")
    ui.click("#dialogactions .danger")
    ui.wait("!" + DIALOG)
    ui.click(USAGE)
    ui.wait('document.querySelector(".us-blank")')
    assert counts(ui) == ["0"] * 4


def fixture(ui):
    # A separate test component uses the same bundled module and renderer.
    # No hooks, artificial records or test controls ship in the application.
    ui.js("""{
        const names={llama:'llama.cpp',openai:'OpenAI',gemini:'Gemini',comfy:'ComfyUI',system:'Local speech'};
        const context={
          root:document.getElementById("usage"),
          active:()=>"usage",
          provider:key=>names[key]? {name:names[key]}:undefined,
          hardware:async()=>{
            window.hardwareCalls++;
            if(window.deviceError) throw new Error("Test path /private/location");
            return window.deviceFixture;
          }
        };
        window.hardwareCalls=0;
        window.deviceFixture={};
        import(new URL("/usage.js", document.baseURI).href).then(m=>{
            window.testUsage=m.initUsage(context);
            window.testUsage.open();
        });
    }""")
    ui.wait('!!window.testUsage && document.querySelector(".us-blank")')


def submit(ui, events):
    ui.js("for (const data of " + json.dumps(events) + ") window.testUsage.record(data)")


def example(i, **changes):
    end = 1750000000000 + i * 28000
    return {
        "provider": "llama",
        "model": "Local.gguf",
        "mode": "chat",
        "local": True,
        "status": "done",
        "started": end - 2000,
        "ended": end,
        "input": 1000,
        "output": 300,
        "estimated": False,
        **changes,
    }


def rates(ui):
    ui.by_text("Set rates")
    ui.write('[name="usageInputRate"]', "-1")
    ui.write('[name="usageOutputRate"]', "5")
    ui.click("#dialogactions .primary")
    assert ui.js(DIALOG)
    ui.write('[name="usageInputRate"]', "2.5")
    ui.click("#dialogactions .primary")
    ui.wait("!" + DIALOG)
    assert ui.js('document.querySelector(".us-cost>strong").textContent') == "$4.00"
    ui.by_text("Edit rates")
    ui.click("#dialogactions .danger")
    ui.wait("!" + DIALOG)
    assert ui.js('document.querySelector(".us-cost>strong").textContent') == "—"


def check_data(ui):
    submit(
        ui,
        [
            example(
                1, provider="openai", model="Cloud-Test", local=False, input=1000000, output=300000
            ),
            example(2, estimated=True),
            example(3, mode="image", model="C:\\private\\file.safetensors"),
            example(4, mode="speech", model="/users/private/file.wav"),
            example(5, mode="video", status="cancelled", model="<em>plain</em>"),
            example(6, mode="audio", status="error", model="Owner/Audio-Test"),
            example(7, mode="chat", status="done", model="d" * 64, input=-4, output=0),
        ],
    )
    assert counts(ui) == ["7", "1,300,000", "1,300", "2"], counts(ui)
    content = ui.js('document.querySelector("#usage").innerText')
    assert "Audio-Test" in content and "Owner" not in content
    assert "private" not in content and "d" * 64 not in content
    assert not ui.js('document.querySelector("#usage em")')
    assert "Cancelled" in content and "Failed" in content
    assert ui.js('document.querySelectorAll(".us-provider").length') == 2
    assert ui.js('document.querySelector(".us-center strong").textContent') == "85.7%"
    rates(ui)
    ui.by_text("Clear usage")
    ui.click("#dialogactions .secondary")
    assert counts(ui)[0] == "7"
    ui.by_text("Clear usage")
    ui.click("#dialogactions .danger")
    ui.wait('document.querySelector(".us-blank")')
    assert counts(ui) == ["0"] * 4
    assert ui.js("window.hardwareCalls") == 0


def demo(ui):
    items = []
    for i in range(138):
        provider, model, mode = [
            ("llama", "Orchid-7B.gguf", "chat"),
            ("openai", "Chat model", "chat"),
            ("llama", "Orchid-7B.gguf", "chat"),
            ("comfy", "Studio", "image"),
            ("gemini", "Language model", "chat"),
            ("llama", "Orchid-7B.gguf", "chat"),
        ][i % 6]
        item = example(
            i,
            provider=provider,
            local=provider not in {"openai", "gemini"},
            model=model,
            mode=mode,
            input=100 + i * 17 % 1012,
            output=50 + i * 71 % 513,
            estimated=i % 5 == 3,
            status="error" if i % 23 == 2 else "cancelled" if i % 31 == 0 else "done",
        )
        item["started"] = item["ended"] - 850 - (i**3 * 17) % 7521
        items.append(item)
    submit(ui, items)
    assert counts(ui)[0] == "138"
    assert (
        ui.js('document.querySelector(".us-recent .us-head span").textContent')
        == "8 of 128 requests"
    )
    assert ui.js('document.querySelectorAll(".us-column").length') == 24
    ui.by_text("Show more")
    assert ui.js('document.querySelectorAll(".us-event").length') == 16
    ui.by_text("Tokens")
    assert ui.js('document.querySelector(".us-caption").textContent.includes("tokens")')
    ui.js("""{
      const bar = document.querySelector(".us-column");
      bar.focus();bar.dispatchEvent(new KeyboardEvent("keydown",{key:"ArrowRight"}));
    }""")
    assert ui.js('document.activeElement===document.querySelectorAll(".us-column")[1]')
    ui.by_text("Time")
    ui.click('[aria-label="Set OpenAI chat rates"]')
    ui.write('[name="usageInputRate"]', "1.40")
    ui.write('[name="usageOutputRate"]', "6")
    ui.click("#dialogactions .primary")
    ui.wait("!" + DIALOG)
    assert ui.js('document.querySelector(".us-cost").textContent.includes("1 of 2")')
    ui.check_size()
    ui.capture("usage-session")
    ui.js('document.querySelector("#usage").scrollTop=9999')
    ui.capture("usage-history")
    ui.js('document.querySelector("#usage").scrollTop=0')


def machine(ui):
    ui.by_text("Machine")
    ui.wait('document.querySelector(".us-memory")')
    assert ui.js('document.querySelector(".us-disk-value").textContent') == "Unknown"
    assert ui.js("window.hardwareCalls") == 1
    ui.js("window.deviceError=true")
    ui.by_text("Refresh")
    ui.wait('document.querySelector(".us-loading")?.innerText.includes("unavailable")')
    assert "private" not in ui.js('document.querySelector("#usage").innerText')
    ui.js("""{
      window.deviceError=false;
      const gb=1024**3;
      window.deviceFixture={
        cpu:"Example processor",os:"Linux",arch:"x86_64",cores:12,root:"/private/location",
        available:21*gb,ram:32*gb,disk:232*gb,
        gpus:[{name:"Dedicated GPU",vram:16*gb,free:12*gb},{name:"Integrated GPU",unified:true}],
        llama_server:true,sd_cli:true,sd_cpu:true
      };
    }""")
    ui.by_text("Refresh")
    ui.wait('document.querySelector(".us-vram")')
    assert ui.js('document.querySelector(".us-vram").position') == 0.75
    assert ui.js('document.querySelector(".us-disk-value").textContent') == "232 GiB"
    assert "private" not in ui.js('document.querySelector("#usage").innerText')
    assert ui.js("window.hardwareCalls") == 3
    ui.capture("usage-machine")
    ui.check_size()


def responsive(ui):
    from PySide6.QtTest import QTest

    ui.click("#sidebar [data-appearance]")
    ui.click('.mode-tile[data-mode="light"]')
    ui.click("#look-save")
    ui.wait('!document.querySelector("#look-save").offsetWidth')
    ui.wait('document.querySelector("#toast").hidden', seconds=8)
    for width, height in ((1030, 750), (750, 585)):
        ui.window.resize(width, height)
        QTest.qWait(200)
        for tab in ("Machine", "Session"):
            ui.by_text(tab)
            if tab == "Machine":
                ui.wait('document.querySelector(".us-vram")')
            ui.check_size()
            if width == 750:
                ui.capture("usage-small-" + tab.lower())
    ui.js("window.testUsage.clearSession()")
    assert counts(ui) == ["0"] * 4
    assert not ui.js('document.querySelector(".us-event")')
    ui.js("delete window.testUsage")


def main():
    from PySide6.QtTest import QTest

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    with desktop_case(capture_dir=args.capture) as ui:
        if args.capture:
            original = ui.capture

            def capture(name):
                QTest.qWait(950)
                original(name)

            ui.capture = capture
        check_integration(ui)
        fixture(ui)
        check_data(ui)
        demo(ui)
        machine(ui)
        responsive(ui)
        assert ui.app.dispatch("state", {})["cloud"] is False
    print("Usage desktop checks passed.")


if __name__ == "__main__":
    main()

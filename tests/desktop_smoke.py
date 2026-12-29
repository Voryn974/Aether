"""Run with python -m tests.desktop_smoke. All providers are simulated by default."""

import argparse
import base64
from pathlib import Path
from unittest.mock import patch

from aether import generation, isolation

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    parser.add_argument("--isolated", action="store_true")
    parser.add_argument(
        "--test-library",
        type=Path,
        help="Also load the first installed GGUF in this trusted fixture library.",
    )
    parser.add_argument(
        "--render",
        action="store_true",
        help="Also render and save an image with the official SD 1.5 EMA-only test fixture.",
    )
    args = parser.parse_args()
    if args.render and not args.test_library:
        parser.error("--render requires --test-library with trusted chat and image models.")
    if args.isolated:
        isolation.enter()
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QFileDialog

    from tests.desktop_case import desktop_case

    try:
        with desktop_case(
            capture_dir=args.capture, test_library=args.test_library, isolated=args.isolated
        ) as ui:
            js, wait, click, by_text, write = ui.js, ui.wait, ui.click, ui.by_text, ui.write
            capture, check_size, window, app, root = (
                ui.capture,
                ui.check_size,
                ui.window,
                ui.app,
                ui.root,
            )

            def image_provider(value):
                wait('document.querySelector(".studioform select")')
                js(
                    '{const provider=document.querySelector(".studioform select");'
                    f'provider.value="{value}";'
                    'provider.dispatchEvent(new Event("change"))}'
                )
                wait(f'document.querySelector(".studioform select")?.value==="{value}"')
                if value == "comfy":
                    wait('document.querySelector(".scan button")')

            if js("!!document.getElementById('rail')"):
                capture("today")
                click('#rail [data-screen="chat"]')
            capture("assistant")
            check_size()
            # Switching threads cannot leave an unsent local attachment in
            # a different chat, including the very first, unnamed draft.
            write("#prompt", "Draft alpha")
            js("""{
              const files=new DataTransfer();
              files.items.add(new File(["One session only"],"draft.txt",{type:"text/plain"}));
              const target=document.getElementById("textfile");
              target.files=files.files;
              target.dispatchEvent(new Event("change"));
            }""")
            wait('document.querySelector("#attached").textContent.includes("draft.txt")')
            click("#new")
            assert js(
                'document.querySelector("#attached").hidden && !document.querySelector("#prompt").value'
            )
            write("#prompt", "Draft beta")
            click("#sessions button")
            wait('document.querySelector("#prompt").value==="Draft alpha"')
            assert js('document.querySelector("#attached").textContent.includes("draft.txt")')
            click("#sessions .current .delete")
            click("#dialogactions .danger")
            wait(
                'document.querySelector("#attached").hidden && !document.querySelector("#prompt").value'
            )
            click("#sessions button")
            assert js('document.querySelector("#prompt").value==="Draft beta"')
            click("#sessions .current .delete")
            click("#dialogactions .danger")
            wait('!document.querySelector("#sessions button")')
            click("#topmodel")
            wait('document.querySelector("dialog").open')
            capture("picker")
            click("#close")
            click("#models")
            wait('document.querySelector(".model")')
            check_size()
            capture("library")
            by_text("Hardware")
            wait('document.querySelector("#library").innerText.includes("Processor".toUpperCase())')
            capture("hardware")
            by_text("Create studio")
            wait('document.querySelector(".studioform")')
            capture("studio")
            by_text("Video")
            by_text("Workflow JSON")
            wait('document.querySelector("dialog textarea")?.value.includes("Wan".toLowerCase())')
            capture("workflow")
            by_text("Apply workflow")
            by_text("Sound")
            by_text("Speech")
            by_text("Image")
            window.resize(760, 600)
            click("#collapse")
            check_size()
            capture("narrow_studio")
            by_text("Local only" if not args.isolated else "Sandboxed")
            wait('document.querySelector(".switch")')
            check_size()
            capture("narrow_privacy")
            click("#expand")
            by_text("Assistant")
            click("#collapse")
            check_size()
            capture("narrow_assistant")
            window.resize(1380, 900)
            click("#expand")
            click("#privacy")
            wait('document.querySelector(".switch")')
            capture("privacy")
            if args.isolated:
                assert js('document.querySelector(".switch").disabled')
            else:
                with patch.object(
                    generation, "generate", return_value={"text": "Simulated response"}
                ) as simulate:
                    click("button.switch")
                    click("#dialogactions .primary")
                    wait('document.querySelector(".switch.enabled")')
                    write(".keyrow input", "sample-inert-value")
                    click(".keyrow button")
                    wait('document.querySelector(".keyrow input").placeholder.includes("added")')
                    click("#new")
                    click("#topmodel")
                    click('#dialog input[aria-label="OpenAI"]')
                    click("#dialogactions .primary")
                    write("#prompt", "A test prompt")
                    click("#send")
                    wait('document.querySelector("dialog pre")')
                    assert not simulate.called
                    by_text("Cancel")
                    wait('!document.querySelector("dialog").open')
                    assert not simulate.called
                    click("#send")
                    wait(
                        'document.querySelector("dialog").open && document.querySelector("dialog pre")'
                    )
                    # A delayed close from the previous dialog cannot authorize or cancel this one.
                    js('document.querySelector("dialog").dispatchEvent(new Event("close"))')
                    assert not simulate.called
                    click("#dialogactions .primary")
                    wait('document.querySelector(".prose")?.innerText==="Simulated response"')
                    assert simulate.call_count == 1
                    # Compare one local engine and a cloud API. Consent covers only the new prompt.
                    with patch.object(generation, "discover", return_value=["Local"]):
                        click("#compare")
                        click("dialog .choice button")
                        wait('document.querySelector("dialog input[aria-label=Ollama]").checked')
                        click("#dialogactions .primary")
                        write("#prompt", "Second question")
                        click("#send")
                        wait('document.querySelector("dialog pre")?.innerText==="Second question"')
                        assert simulate.call_count == 1
                        click("#dialogactions .primary")
                        wait('document.querySelectorAll(".multi .prose").length===2')
                        assert simulate.call_count == 3
                        assert {c.args[0]["provider"] for c in simulate.call_args_list[1:]} == {
                            "openai",
                            "ollama",
                        }
                        assert all(
                            "history" not in c.args[0]
                            for c in simulate.call_args_list
                            if c.args[0]["provider"] == "openai"
                        )
                        # The model menu must still allow a single selection after comparing.
                        click("#topmodel")
                        by_text("Use model")
                        wait('document.querySelector("#modelname").innerText==="gpt-5-mini"')
                        assert not js('document.querySelector("#compare").classList.contains("on")')
                    click("#privacy")
                    by_text("Lock for session")
                    click("#dialogactions .primary")
                    wait('document.querySelector("#scope").textContent==="Offline lock"')
                    assert not app.keys and app.locked
                    click("#privacy")
                    by_text("Clear session")
                    click("#dialogactions .danger")
                    wait(
                        'document.querySelector("#sessions").innerText.includes("No conversations")'
                    )
                    assert not app.keys
            with (
                patch.object(
                    generation, "generate", return_value={"mime": "image/png", "data": PNG}
                ),
                patch.object(
                    generation,
                    "comfy_components",
                    return_value={
                        "checkpoints": [
                            {
                                "id": "test.safetensors",
                                "label": "test.safetensors",
                                "family": "unknown",
                            }
                        ],
                        "loras": [],
                        "vae": [],
                    },
                ),
            ):
                click("#new")
                click("#image")
                image_provider("comfy")
                click(".scan button")
                wait('document.querySelector(".scan select").value==="test.safetensors"')
                write(".studioform textarea", "Preview check")
                click(".studioform .primary")
                by_text("Send to ComfyUI")
                wait('document.querySelector(".display img")?.naturalWidth===1')
                saved = root / "output.png"
                with patch.object(QFileDialog, "getSaveFileName", return_value=(str(saved), "")):
                    by_text("Save as…")
                    for _ in range(60):
                        if saved.exists():
                            break
                        QTest.qWait(50)
                    assert saved.exists() and saved.read_bytes() == PNG, "Could not save preview"
            if args.render:
                # The library honors the most recent provider. Leave the simulated
                # ComfyUI session before choosing the real on-device checkpoint.
                image_provider("diffusion")
            if args.test_library:
                click('[data-screen="library"]')
                by_text(f"Installed ({len(app.hub.inventory())})")
                by_text("Start & test")
                click("#dialogactions .primary")
                wait('!document.querySelector("#chat").hidden', 90)
                write("#prompt", "Reply with one word only. What color is a clear sky?")
                click("#send")
                wait('document.querySelector(".prose")?.innerText.length>0', 150)
                wait('document.querySelector("#send").title.includes("Send message")', 180)
                print("Local model produced a chat response.")
                capture("local-chat")
            if args.render:
                click('[data-screen="library"]')
                by_text("Stop")
                wait('document.querySelector("#library").innerText.includes("Start & test")')
                matches = [
                    i
                    for i in app.hub.inventory()
                    if i["sha256"]
                    == "6ce0161689b3853acaa03779ec93eafe75a02f4ced659bee03f50797806fa2fa"
                ]
                assert len(matches) == 1, "Install the official SD 1.5 EMA-only checkpoint"
                by_text("Use in studio")
                wait('document.querySelector(".studioform select")?.value==="diffusion"')
                assert (
                    js('document.querySelectorAll(".studioform select")[1].value')
                    == matches[0]["id"]
                )
                prompt = (
                    "A cozy mountain cabin with glowing windows beside a still lake, pine trees, "
                    "purple aurora above snowy peaks, moonlight, deep blue reflections, "
                    "detailed landscape illustration, soft atmospheric light"
                )
                write(".studioform textarea", prompt)
                by_text("Advanced")
                write(
                    ".params input[type=text]", "text, words, signature, frame, border, watermark"
                )
                settings = dict(width=384, height=384, seed=724, steps=12, cfg=7)
                for name, value in settings.items():
                    write(f".studioform input[name={name}]", str(value))
                by_text("Generate image")
                by_text("Render locally")
                print("Rendering a local image in the desktop…", flush=True)
                wait(
                    'document.querySelector(".display img")?.naturalWidth===384 || '
                    '(!document.querySelector(".meter") && !document.querySelector("#toast").hidden)',
                    1850,
                )
                wait('document.querySelector(".display img")?.naturalWidth===384')
                wait('document.querySelector("#toast").hidden', 8)
                capture("studio-render")
                write(".studioform textarea", "Other draft")
                by_text("Reuse settings")
                assert js('document.querySelector(".studioform textarea").value') == prompt
                assert js('document.querySelector(".studioform input[name=seed]").value') == "724"
                rendered = root / "render.png"
                with patch.object(QFileDialog, "getSaveFileName", return_value=(str(rendered), "")):
                    by_text("Save as…")
                    for _ in range(100):
                        if rendered.exists():
                            break
                        QTest.qWait(50)
                from aether.diffusion import _png

                assert _png(rendered, 384, 384) == rendered.read_bytes()
                if args.capture:
                    (args.capture / "render.png").write_bytes(rendered.read_bytes())
                print("Generated, previewed and saved a local PNG, and restored its settings.")
            print("Desktop smoke passed.")
    finally:
        if args.isolated:
            isolation.shutdown()


if __name__ == "__main__":
    main()

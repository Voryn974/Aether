"""Keep the active draft, file and send control in sync while local reads finish."""

from unittest.mock import patch

from aether import generation
from tests.desktop_case import desktop_case


def main():
    with (
        desktop_case() as ui,
        patch.object(generation, "discover", return_value=["example-local"]),
        patch.object(generation, "generate", return_value={"text": "Reply"}) as generate,
    ):
        if ui.js("!!document.querySelector('#rail')"):
            ui.click("#rail [data-screen=chat]")
        ui.click("#topmodel")
        ui.click("[data-picker=ollama-scan]")
        ui.wait("document.querySelector('[data-picker=ollama-model]')?.value === 'example-local'")
        ui.by_text("Use model")
        ui.write("#prompt", "Summarize this file")
        # Hold a real File read open, without depending on filesystem timing.
        ui.js("""{
          window.chooseFile = (name, hold) => {
            const transfer = new DataTransfer();
            transfer.items.add(new File(["Original text"], name));
            const input = document.querySelector("#textfile");
            input.files = transfer.files;
            if (hold) input.files[0].text = () => new Promise((resolve, reject) => {
              window.acceptRead = resolve;
              window.rejectRead = reject;
            });
            input.dispatchEvent(new Event("change"));
          };
          chooseFile("original.txt");
        }""")
        ui.wait("document.querySelector('#attached').textContent.includes('original.txt')")
        ui.js("""{
          chooseFile("replacement.txt", true);
          document.querySelector("#send").click();
          document.querySelector("#prompt").dispatchEvent(new KeyboardEvent("keydown", {key:"Enter"}));
        }""")
        assert ui.js("document.querySelector('#prompt').value === 'Summarize this file'"), (
            "A read in progress must never submit the previous attachment."
        )
        assert ui.js("document.querySelector('#send').disabled")
        ui.js("acceptRead('Replacement text')")
        ui.wait("!document.querySelector('#send').disabled")
        ui.click("#send")
        ui.wait("document.querySelector('#messages .prose')")
        generate.assert_called_once()
        assert generate.call_args.args[0]["prompt"].endswith("Attached text:\nReplacement text")

        # A failure leaves the text editable and no previous attachment queued.
        ui.write("#prompt", "Keep this draft")
        ui.js("chooseFile('original.txt')")
        ui.wait("!document.querySelector('#attached').hidden")
        ui.js("chooseFile('failed.txt',true); rejectRead(new Error('Unavailable'))")
        ui.wait(
            "document.querySelector('#attached').hidden && !document.querySelector('#send').disabled"
        )
        assert ui.js("document.querySelector('#prompt').value === 'Keep this draft'")

        # A new chat invalidates pending reads, even if a new file is chosen.
        ui.js("chooseFile('slow.txt', true)")
        ui.click("#new")
        ui.js("chooseFile('next.txt'); acceptRead('Delayed text')")
        ui.wait("document.querySelector('#attached').textContent.includes('next.txt')")
        assert ui.js("!document.querySelector('#send').disabled")
        ui.js("chooseFile('removed.txt', true)")
        ui.click("#attached button")
        ui.js("acceptRead('Removed text')")
        assert ui.js("document.querySelector('#attached').hidden")
        assert ui.js("!document.querySelector('#send').disabled")
        generate.assert_called_once()


if __name__ == "__main__":
    main()

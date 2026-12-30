"""Market review edits survive team changes, retries and Stop. Fictional data only."""

import threading
import time
from unittest.mock import patch

from aether import generation, headlines, market
from tests.desktop_case import desktop_case
from tests.market_smoke import NAV, dialog, select

ADDRESS = "sample.person@example.test"
TEAM = "Assign desk models"
PLAN = "Review research plan"


def exercise(ui):
    click, wait, js, write = ui.click, ui.wait, ui.js, ui.write
    requests, approvals = [], []
    fail = threading.Event()
    hold, held, freed = threading.Event(), threading.Event(), threading.Event()
    dispatch = ui.app.dispatch

    def observe(name, payload):
        if name == "cloud-approve":
            approvals.append(payload)
        return dispatch(name, payload)

    def reply(request, **kwargs):
        requests.append(request)
        if hold.is_set():
            held.set()
            assert freed.wait(15)
        if fail.is_set():
            raise RuntimeError("Simulated interruption.")
        return {"text": f"Synthetic reply. Contact {ADDRESS} about the sample."}

    def review(title=PLAN):
        click("#mr-review")
        dialog(ui, title)

    def shown():
        # Collapsed previews and notices count too, so read every text node.
        return js("document.querySelector('#dialog').textContent")

    def hidden():
        text = shown()
        assert ADDRESS not in text, text
        assert "[Email]" in text

    def redact(label):
        root = f"[...document.querySelectorAll('#dialog .shared-text')].find(x=>x.querySelector('[aria-label=\"{label}\"]'))"
        find = "[...%s.querySelectorAll('button')].find(b=>b.textContent.trim()==='%s')"
        wait(root)
        js((find % (root, "Check sensitive data")) + ".click()")
        # A suggestion still waiting for a choice cannot be dropped by changing the team.
        assert js("document.querySelector('#mr-approve').disabled")
        assert js(
            "[...document.querySelectorAll('#dialog button')].find(b=>b.textContent.trim()==='Edit team').disabled"
        )
        js((find % (root, "Apply redactions")) + ".click()")

    def finished():
        wait(
            "document.querySelector('#mr-stop').hidden && !document.querySelector('#mr-review').disabled",
            30,
        )

    def assign(model):
        dialog(ui, TEAM)
        select(ui, ".desk-model", model)
        click("#dialogactions .primary")

    def needs_approval():
        """Reopened plans never carry over the consent for the earlier recipients."""
        before = len(requests), len(approvals)
        assert not js("document.querySelector('#mr-share').checked")
        click("#mr-approve")
        assert js("document.querySelector('#dialog').open")
        assert (len(requests), len(approvals)) == before

    def run():
        click("#mr-share")
        click("#mr-approve")
        wait("!document.querySelector('#dialog').open")

    with (
        patch.object(ui.app.hub, "inventory", return_value=[]),
        patch.object(ui.app.hub, "hardware", return_value={"llama_server": False}),
        patch.object(ui.app.hub, "catalog", return_value=[]),
        patch.object(generation, "discover", return_value=["Local-test"]),
        patch.object(generation, "generate", side_effect=reply),
        patch.object(market, "fetch") as feed,
        patch.object(headlines, "read_headlines") as news,
        patch.object(ui.app, "dispatch", observe),
        patch.dict(ui.app.keys, {}),
    ):
        ui.app.dispatch("privacy", {"cloud": True})
        ui.app.keys.update(openai="simulated", anthropic="simulated")
        first = "openai/" + ui.app.providers["openai"]["modes"]["chat"][0]
        second = "anthropic/" + ui.app.providers["anthropic"]["modes"]["chat"][0]
        click(NAV)
        wait("document.querySelector('#mr-question')")
        select(ui, "#mr-audience", "Scout")
        question = f"Run a practice check of SOL. Contact {ADDRESS}."
        write("#mr-question", question)
        click("#mr-assign")
        dialog(ui, TEAM)
        ui.by_text("Scan Ollama")
        wait("document.querySelector('.desk-model option[value=\"ollama/Local-test\"]')")
        assign(first)
        review()
        assert ADDRESS in shown()
        redact("Research question")
        hidden()

        # Change the recipient from inside the review. Tick consent first to
        # prove that it belongs to the old recipient only.
        click("#mr-share")
        ui.by_text("Edit team")
        assign(second)
        dialog(ui, PLAN)
        hidden()
        needs_approval()

        # Close it, change the team from the desk and reopen it.
        click("#close")
        click("#mr-assign")
        assign(first)
        review()
        hidden()
        needs_approval()

        # A local team in between keeps the edit, both ways.
        ui.by_text("Edit team")
        assign("ollama/Local-test")
        dialog(ui, PLAN)
        hidden()
        ui.by_text("Edit team")
        assign(second)
        dialog(ui, PLAN)
        hidden()
        needs_approval()
        # Leaving the desk closes nothing the user already hid.
        click("#close")
        click("#sidebar [data-screen=chat]")
        click(NAV)
        wait("document.querySelector('#mr-question')")
        review()
        hidden()
        assert not requests and not approvals

        # Interrupted by a provider failure, then by Stop. Each retry stays
        # redacted and needs its own approval.
        fail.set()
        run()
        finished()
        assert len(requests) == len(approvals) == 1
        assert js(
            "document.querySelector('#mk-research').innerText.includes('Simulated interruption')"
        )
        assert ADDRESS not in js("document.querySelector('#mr-question').value")
        fail.clear()
        review()
        hidden()
        needs_approval()
        hold.set()
        run()
        ui.wait_event(held)
        click("#mr-stop")
        hold.clear()
        freed.set()
        finished()
        assert len(requests) == len(approvals) == 2
        review()
        hidden()
        needs_approval()
        run()
        finished()
        assert len(requests) == len(approvals) == 3
        provider, _, model = second.partition("/")
        for sent, approved in zip(requests, approvals, strict=True):
            assert (sent["provider"], sent["model"]) == (provider, model)
            assert [(r["provider"], r["model"]) for r in approved["recipients"]] == [
                (provider, model)
            ]
            assert ADDRESS not in sent["prompt"] and "[Email]" in sent["prompt"]
            assert ADDRESS not in str(approved)

        # The simulated reply repeats the address, so the follow-up quotes it.
        select(ui, "#mr-audience", "Scout")
        write("#mr-question", "Run another practice check of SOL.")
        review()
        assert ADDRESS in shown()
        redact("Discussion excerpts")
        hidden()
        ui.by_text("Edit team")
        assign(first)
        dialog(ui, PLAN)
        hidden()
        needs_approval()
        click("#close")
        # Asking a different set of roles rebuilds the excerpts from the replies.
        select(ui, "#mr-audience", "all")
        review()
        hidden()
        click("#close")
        select(ui, "#mr-audience", "Scout")
        review()
        hidden()
        fail.set()
        run()
        finished()
        fail.clear()
        review()
        hidden()
        needs_approval()
        run()
        finished()
        assert len(requests) == len(approvals) == 5
        assert all(ADDRESS not in r["prompt"] for r in requests)
        assert requests[-1]["provider"] == "openai"

        # Restoring the original is still the user's choice, and it sticks too.
        write("#mr-question", question)
        review()
        hidden()
        ui.by_text("Restore original")
        assert ADDRESS in shown()
        ui.by_text("Edit team")
        assign(second)
        dialog(ui, PLAN)
        assert ADDRESS in shown()

        # Clear session forgets a redaction, so the same question starts afresh.
        redact("Research question")
        hidden()
        click("#close")
        click("#privacy")
        ui.by_text("Clear session")
        click("#dialogactions .danger")
        wait("!document.querySelector('#dialog').open && !document.querySelector('#mr-question')")
        ui.app.dispatch("privacy", {"cloud": True})
        ui.app.keys.update(openai="simulated", anthropic="simulated")
        click(NAV)
        wait("document.querySelector('#mr-question')")
        select(ui, "#mr-audience", "Scout")
        write("#mr-question", question)
        click("#mr-assign")
        assign(first)
        review()
        assert ADDRESS in shown() and "[Email]" not in shown()
        click("#close")
        feed.assert_not_called()
        news.assert_not_called()


if __name__ == "__main__":
    start = time.monotonic()
    with desktop_case() as ui:
        exercise(ui)
    print(f"Market redaction, team changes and retries passed ({time.monotonic() - start:.0f}s).")

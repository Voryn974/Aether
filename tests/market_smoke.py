"""Drive the Market desk in Qt. Providers and public market data are simulated."""

import argparse
import json
import threading
import time
from pathlib import Path
from unittest.mock import patch

from aether import generation, headlines, market
from tests.desktop_case import desktop_case

NAV = '#sidebar [data-screen="market"]'
DIALOG = 'document.querySelector("#dialog").open'
DISCLAIMER = "AI-generated analysis may be inaccurate and cannot be taken as financial advice."


def price_data(symbols, interval, sentiment, cancelled):
    """Use local fixtures, including one missing pair and an optional index."""
    data = market.sample(symbols[0], interval)
    for symbol in symbols[1:]:
        if symbol == "SOL":
            data["errors"].append({"symbol": symbol, "message": "No bars available."})
        else:
            data["snapshots"].extend(market.sample(symbol, interval)["snapshots"])
    for quote in data["snapshots"]:
        quote.update(source="Simulated exchange", synthetic=False)
    if sentiment:
        data["sentiment"] = dict(
            value=52,
            label="Neutral",
            source="Simulated index",
            asOf=data["snapshots"][0]["asOf"],
            stale=False,
        )
    return data


def select(ui, selector, value):
    ui.js(
        "{const el=document.querySelector(" + json.dumps(selector) + ");"
        "el.value=" + json.dumps(value) + ";el.dispatchEvent(new Event('change',{bubbles:true}))}"
    )


def historical_csv(zero_prior=False):
    rows = ["time,open,high,low,close,volume"]
    for i in range(21):
        stamp = 1704067200 + i * 3600
        amount = 250 if i == 20 else 0 if zero_prior else 100
        rows.append(f"{stamp},{100 + i},{104 + i},{99 + i},{102 + i},{amount}")
    return "\n".join(rows)


def offline(ui):
    from PySide6.QtTest import QTest

    click, wait, js = ui.click, ui.wait, ui.js
    if js("!!document.getElementById('rail')"):
        click("#rail [data-screen=chat]")
    click(NAV)
    wait("document.querySelector('#mk-explore')")
    click("#mk-explore")
    wait("document.querySelector('.mk-extra summary')")
    click(".mk-extra summary")
    wait("document.querySelectorAll('.mk-candle').length===90")
    assert js("document.querySelector('.mk-risk').innerText") == DISCLAIMER
    assert js("document.querySelector('.mk-pair').innerText.includes('Synthetic example')")
    assert js("document.querySelector('.mk-ratio').innerText.includes('Example alert')")
    assert js("document.querySelectorAll('.mk-volume').length") == 90
    assert js("document.querySelectorAll('.mk-asset').length") == 3
    assert js("document.querySelector('#market-desk').childElementCount") > 0
    assert js("document.querySelector('#market-paper').childElementCount") > 0
    ui.check_size()
    ui.capture("market-example")

    # Inspect individual completed bars without a mouse.
    for key, index in (("Home", 1), ("ArrowRight", 2), ("End", 90), ("ArrowLeft", 89)):
        js(
            "document.querySelector('.mk-chart').dispatchEvent(new KeyboardEvent('keydown',{key:"
            + json.dumps(key)
            + "}))"
        )
        assert (
            js("Number(document.querySelector('.mk-chart').getAttribute('aria-valuenow'))") == index
        )
    click(".mk-range button:first-child")
    wait("document.querySelectorAll('.mk-candle').length===24")
    click(".mk-intervals button:last-child")
    wait("document.querySelector('.mk-quote .hint')?.textContent==='1d'")
    click(".mk-intervals button:first-child")
    wait("document.querySelector('.mk-quote .hint')?.textContent==='1h'")

    ui.write("#mk-headlines", "Private context for BTC only")
    click(".mk-asset[data-symbol=ETH]")
    assert not js("document.querySelector('#mk-headlines').value")
    click(".mk-asset[data-symbol=BTC]")
    assert js("document.querySelector('#mk-headlines').value") == "Private context for BTC only"
    click(".mk-watch [aria-label='Edit watchlist']")
    js("document.querySelectorAll('.mk-choices input').forEach(c=>c.checked=true)")
    click("#dialogactions .primary")
    assert js(DIALOG)
    js(
        "document.querySelectorAll('.mk-choices input').forEach(c=>c.checked=['BTC','ETH','SOL','LTC'].includes(c.value))"
    )
    ui.write("#mk-threshold", "4")
    click("#dialogactions .primary")
    wait("document.querySelectorAll('.mk-asset').length===4")
    assert not js("document.querySelector('.mk-ratio .chip')")

    click("#mk-csv")
    ui.write("#mk-csv-text", "bad header")
    click("#dialogactions .primary")
    wait("document.querySelector('#dialog-status').innerText.includes('header')")
    assert js(DIALOG)
    ui.write("#mk-csv-text", historical_csv())
    click("#dialogactions .primary")
    wait("document.querySelectorAll('.mk-candle').length===21")
    assert js("document.querySelector('.mk-pair').innerText.includes('Stale')")
    assert js("document.querySelector('.mk-ratio strong').textContent") == "2.50×"
    assert js("document.querySelector('.mk-quote strong').textContent") == "$122.00"
    click(".mk-asset[data-symbol=ETH]")
    assert js("!document.querySelector('.mk-candle')")
    click("#mk-csv")
    ui.write("#mk-csv-text", historical_csv(zero_prior=True))
    click("#dialogactions .primary")
    wait("document.querySelectorAll('.mk-candle').length===21")
    assert js("document.querySelector('.mk-ratio strong').textContent") == "Unavailable"
    click(".mk-asset[data-symbol=BTC]")
    assert js("document.querySelector('.mk-ratio strong').textContent") == "2.50×"

    # A source selection by itself must never fetch data.
    click(".mk-sources button:last-child")
    assert not js("document.querySelector('.mk-candle')")
    click(".mk-sources button:first-child")
    wait("document.querySelectorAll('.mk-candle').length===24")
    ui.window.resize(720, 580)
    QTest.qWait(180)
    ui.check_size()
    ui.capture("market-compact")
    ui.window.resize(1380, 900)
    QTest.qWait(150)
    for mode in ("light", "dark"):
        click("#sidebar [data-appearance]")
        click(f"#modes [data-mode={mode}]")
        click("#look-save")
        wait("!document.querySelector('#appearance').open")
        if mode == "light":
            ui.capture("market-light")
        ui.check_size()


def dialog(ui, name):
    ui.wait(
        "document.querySelector('#dialog[open] #dialogtitle')?.textContent===" + json.dumps(name),
        15,
    )


def instructions(ui, cloud, text="Use SI units and flag uncertainty."):
    ui.click("#sidebar [data-screen=instructions]")
    ui.write("#instructions-text", text)
    if ui.js("document.querySelector('#instructions-cloud').checked") != cloud:
        ui.click("#instructions-cloud")
    ui.click("#instructions-save")
    ui.wait("document.querySelector('#instructions .chip.good')")
    ui.click(NAV)
    ui.wait("document.querySelector('#market:not([hidden]) #desk-start')")


def leave_discussion(ui, run):
    """Leaving and immediately returning must not resume any approved roles."""
    from PySide6.QtTest import QTest

    started, stopped = threading.Event(), threading.Event()

    def slow_reply(request, *, cancelled, **kwargs):
        started.set()
        for _ in range(300):
            if cancelled():
                stopped.set()
                break
            time.sleep(0.01)
        return {"text": "Late response"}

    with patch.object(generation, "generate", side_effect=slow_reply) as model:
        run()
        ui.wait_event(started)
        ui.click("#sidebar [data-screen=chat]")
        ui.click(NAV)
        ui.wait("document.querySelector('#market:not([hidden]) #desk-start:not(:disabled)')")
        ui.wait_event(stopped)
        QTest.qWait(600)
        assert model.call_count == 1
        assert ui.js("document.querySelectorAll('.desk-post').length===6")
        assert not ui.js(
            "document.querySelector('.desk-panel').textContent.includes('Late response')"
        )
        assert (
            ui.js("document.querySelector('#desk-question').value")
            == "What else would need checking?"
        )


def discussion(ui):
    """Exercise simulated local and cloud roles with the real review controls."""
    roles = ("Scout", "News", "Sentiment", "Charts", "Skeptic", "Chief")
    requests = []

    def reply(request, **kwargs):
        requests.append(request)
        return {
            "text": f"Simulated research response {len(requests)}.",
            "truncated": len(requests) == 12,
        }

    click, wait, js = ui.click, ui.wait, ui.js
    prompt_context = "Use SI units and flag uncertainty."

    def run():
        click("#desk-start")
        dialog(ui, "Start six-role discussion?")
        click("#dialogactions .primary")

    def cloud_role(index, model, level):
        base = f".desk-picker > .stack:nth-child({index + 1})"
        select(ui, base + " .desk-model", "openai/" + model)
        options = ui.app.providers["openai"]["effort"][model]
        ui.write(base + " .effort-slider", str(options.index(level) + 1))

    with (
        patch.object(ui.app.hub, "hardware", return_value={"llama_server": False}),
        patch.object(ui.app.hub, "catalog", return_value=[]),
        patch.object(ui.app.hub, "inventory", return_value=[]),
        patch.object(generation, "discover", return_value=["Local-test"]),
        patch.object(generation, "generate", side_effect=reply),
        patch.dict(ui.app.keys, {}),
    ):
        instructions(ui, False)
        click("#desk-assign")
        dialog(ui, "Assign desk models")
        assert js(
            "document.querySelector('#dialogbody').textContent.includes('No chat model is ready')"
        )
        ui.by_text("Scan Ollama")
        wait("document.querySelector('.desk-model option[value=\"ollama/Local-test\"]')")
        assert not js(
            "document.querySelector('#dialogbody').textContent.includes('No chat model is ready')"
        )
        select(ui, ".desk-model", "ollama/Local-test")
        click("#dialogactions .primary")
        assert js(
            "[...document.querySelectorAll('.desk-assigned')].every(x=>x.textContent==='Local-test')"
        )
        ui.write("#mk-headlines", "Synthetic example exercise")
        ui.write("#desk-question", "What else would need checking?")
        click("#desk-start")
        dialog(ui, "Start six-role discussion?")
        assert js(
            "document.querySelector('#dialogbody pre').textContent.includes('Synthetic example exercise')"
        )
        click("#close")
        assert not requests
        run()
        wait("document.querySelectorAll('.desk-post').length===6", 20)
        assert len(requests) == 6
        for i, role in enumerate(roles):
            prompt = requests[i]["prompt"]
            assert f"You are the {role}" in prompt
            assert "Synthetic example exercise" in prompt
            assert "What else would need checking?" in prompt
            assert prompt.count(prompt_context) == 1
            if i:
                assert f"Simulated research response {i}." in prompt
        assert not ui.app.markets
        assert not ui.app.dispatch("paper", {})["entries"]
        js("document.querySelector('#market-desk').scrollIntoView({block:'start'})")
        ui.capture("market-discussion")
        click(".mk-asset[data-symbol=ETH]")
        assert not js("document.querySelector('.desk-post')")
        assert not js("document.querySelector('#mk-headlines').value")
        click(".mk-asset[data-symbol=BTC]")
        wait("document.querySelectorAll('.desk-post').length===6")
        leave_discussion(ui, run)

        # A dummy value in this temporary test profile enables simulated cloud UI.
        ui.app.dispatch("privacy", {"cloud": True})
        ui.app.keys["openai"] = "simulated"
        model = next(
            name
            for name, levels in ui.app.providers["openai"]["effort"].items()
            if "high" in levels and "medium" in levels
        )
        click("#desk-assign")
        dialog(ui, "Assign desk models")
        ui.by_text("Apply to all six")
        cloud_role(0, model, "high")
        click("#close")
        click("#desk-assign")
        dialog(ui, "Assign desk models")
        assert js("document.querySelector('#desk-mode').value") == "one"
        ui.by_text("Apply to all six")
        assert js("document.querySelectorAll('.desk-model').length") == 6
        cloud_role(0, model, "high")
        cloud_role(5, model, "medium")
        ui.capture("market-roles")
        click("#dialogactions .primary")

        # A canceled cloud call must preserve the earlier completed discussion.
        run()
        dialog(ui, "Send to cloud?")
        assert prompt_context not in js("document.querySelector('#dialogbody pre').textContent")
        click("#close")
        wait("!document.querySelector('#desk-start').disabled")
        assert len(requests) == 6
        assert js("document.querySelectorAll('.desk-post').length") == 6

        instructions(ui, True)
        run()
        dialog(ui, "Send to cloud?")
        scout = js("document.querySelector('#dialogbody pre').textContent")
        assert "You are the Scout" in scout and scout.count(prompt_context) == 1
        assert js("document.querySelector('#dialogbody').innerText.includes('high effort')")
        assert len(requests) == 6
        click("#dialogactions .primary")
        dialog(ui, "Send to cloud?")
        chief = js("document.querySelector('#dialogbody pre').textContent")
        assert "You are the Chief" in chief and "Simulated research response 11." in chief
        assert js("document.querySelector('#dialogbody').innerText.includes('medium effort')")
        assert len(requests) == 11
        click("#dialogactions .primary")
        wait(
            "document.querySelector('.desk-transcript')?.textContent.includes('Simulated research response 12.')"
        )
        assert len(requests) == 12
        for request, prompt, level in (
            (requests[6], scout, "high"),
            (requests[11], chief, "medium"),
        ):
            assert request["prompt"] == prompt
            assert request["provider"] == "openai" and request["options"]["effort"] == level
        assert all(r["provider"] == "ollama" for r in requests[7:11])
        ui.write("#desk-question", "Unsent question")
        note = export_note(ui, "#desk-save", "discussion.md")
        assert "What else would need checking?" in note and "Unsent question" not in note
        assert "Simulated research response 12.\n\n[This reply was cut off" in note
        assert js("document.querySelectorAll('.desk-post .notice.truncated').length") == 1

        # A later role must fit its context before an earlier cloud call starts.
        local = dict(id="a" * 64, file="Test.gguf", size=10**9, kind="chat", category="gguf")
        with (
            patch.object(ui.app.hub, "hardware", return_value={"llama_server": True}),
            patch.object(ui.app.hub, "inventory", return_value=[local]),
        ):
            instructions(ui, True, "a" * 4000)
            click("#desk-assign")
            dialog(ui, "Assign desk models")
            select(ui, ".desk-model[aria-label=Chief]", local["id"])
            click("#dialogactions .primary")
            ui.write("#mk-headlines", "b" * 2000)
            click("#desk-start")
            wait("document.querySelector('#toast').textContent.includes('Chief needs more')")
            assert not js(DIALOG)
            assert len(requests) == 12
            instructions(ui, True)
        ui.app.dispatch("privacy", {"cloud": False})
        ui.write("#mk-headlines", "Private context for BTC only")
        js("document.querySelector('#market').scrollTop=0")


def reviewed_headlines(ui):
    """Keep the public news request and use of selected titles separate."""
    from PySide6.QtTest import QTest

    items = [{"date": "2025-01-01 12:00 UTC", "title": f"Example report {i}"} for i in range(6)]
    started, stopped = threading.Event(), threading.Event()

    def slow_read(cancelled):
        started.set()
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if cancelled():
                stopped.set()
                break
            time.sleep(0.02)
        return {"items": items}

    click, js = ui.click, ui.js
    with (
        patch.object(headlines, "read_headlines", side_effect=slow_read) as reader,
        patch.object(ui.app.hub, "hardware", return_value={"llama_server": False}),
        patch.object(ui.app.hub, "inventory", return_value=[]),
        patch.object(ui.app.hub, "catalog", return_value=[]),
    ):
        click("#desk-news")
        dialog(ui, "Check recent headlines?")
        click("#close")
        reader.assert_not_called()
        click("#desk-news")
        dialog(ui, "Check recent headlines?")
        click("#dialogactions .primary")
        dialog(ui, "Recent headlines")
        ui.wait_event(started)
        click("#close")
        click("#mk-csv")
        dialog(ui, "Local price history")
        for _ in range(50):
            if stopped.is_set():
                break
            QTest.qWait(40)
        assert stopped.is_set()
        QTest.qWait(510)
        dialog(ui, "Local price history")
        click("#close")
        reader.side_effect = None
        reader.return_value = {"items": items}
        click("#desk-news")
        dialog(ui, "Check recent headlines?")
        click("#dialogactions .primary")
        dialog(ui, "Select headlines")
        assert reader.call_count == 2
        js("document.querySelectorAll('#dialogbody input').forEach(x=>x.checked=true)")
        click("#dialogactions .primary")
        assert js(DIALOG)
        js("document.querySelectorAll('#dialogbody input').forEach((x,i)=>x.checked=i===2)")
        click("#dialogactions .primary")
        click(".desk-role[data-role=News]")
        dialog(ui, "Ask News?")
        packet = js("document.querySelector('#dialogbody pre').textContent")
        assert "Example report 2" in packet and "Example report 1" not in packet
        assert "Private context for BTC only" in packet and "CoinDesk" in packet
        click("#close")
        click(".desk-panel [aria-label='Remove headlines']")
        assert not js(
            "document.querySelector('.desk-panel').textContent.includes('Example report')"
        )


def export_note(ui, button, filename):
    """Exercise the actual local writer by replacing only the native picker."""
    from PySide6.QtWidgets import QFileDialog

    path = ui.root / filename
    ui.click(button)
    dialog(ui, "Save to Obsidian")
    text = ui.js("document.querySelector('#vault-save-text').value")
    assert DISCLAIMER in text
    assert not ui.js("document.querySelector('#vault-markdown').checked")
    assert not path.exists()
    with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "Markdown (*.md)")):
        ui.click("#vault-save-file")
        ui.wait("!" + DIALOG)
    assert text in path.read_text(encoding="utf-8")
    return text


def paper_journal(ui):
    """Record a practice long and a separate manual short. Only explicit closes realize P&L."""
    click, wait, js, write = ui.click, ui.wait, ui.js, ui.write

    def rows():
        return ui.app.dispatch("paper", {})["entries"]

    wait("document.querySelector('#pp-open')")
    click("#pp-open")
    assert js("document.querySelector('#pp-source').value") == "chart"
    assert js("document.querySelector('#pp-entry').readOnly")
    select(ui, "#pp-source", "manual")
    write("#pp-entry", "100")
    write("#pp-quantity", "2")
    write("#pp-stop", "101")
    write("#pp-target", "120")
    write("#pp-fee", "0.25")
    write("#pp-note", "Check the next close")
    click("#pp-confirm")
    wait("document.querySelector('#dialog-status').innerText.includes('correct sides')")
    assert not rows()
    write("#pp-stop", "90")
    click("#pp-confirm")
    wait("document.querySelector('.pp-row')")
    [entry] = rows()
    assert entry["synthetic"] and entry["exit"] is None
    click(".pp-overview")
    assert js("document.querySelector('.pp-details').innerText.includes('Check the next close')")
    click(".pp-close")
    select(ui, "#pp-source", "manual")
    write("#pp-exit", "110")
    assert rows()[0]["exit"] is None
    click("#pp-confirm")
    wait("!" + DIALOG)
    assert rows()[0]["pnl"] == 18.95
    journal = export_note(ui, "#pp-save", "paper.md")
    assert "Check the next close" in journal and "$18.95" in journal
    assert "Synthetic examples" in journal
    assert js("document.querySelector('.pp-stats').innerText.includes('100.0% wins')")

    click(".pp-mode button:first-child")
    assert not js("document.querySelector('.pp-row')")
    click("#pp-open")
    assert js("document.querySelector('#pp-source').value") == "manual"
    select(ui, "#pp-side", "short")
    write("#pp-entry", "100")
    write("#pp-quantity", "3")
    write("#pp-stop", "115")
    write("#pp-target", "80")
    write("#pp-fee", "0.1")
    click("#pp-confirm")
    wait("!" + DIALOG)
    assert js("document.querySelector('.pp-stats').innerText.includes('0 of 1 marked')")
    click(".mk-sources button:nth-child(2)")
    wait("document.querySelector('.pp-stats').innerText.includes('1 of 1 marked')")
    assert js("document.querySelector('.pp-row').innerText.includes('Stale mark')")
    assert rows()[0]["closed"] == ""
    click(".pp-overview")
    js("document.querySelector('#market-paper').scrollIntoView({block:'start'})")
    ui.check_size()
    ui.capture("market-journal")
    click(".pp-close")
    assert js("document.querySelector('#pp-exit').valueAsNumber") == 122
    click("#pp-confirm")
    wait("!" + DIALOG)
    assert rows()[0]["pnl"] == -66.666
    assert js("document.querySelector('.pp-stats').innerText.includes('0.0% wins')")
    click(".pp-row .icon")
    click("#close")
    assert len(rows()) == 2
    click(".pp-row .icon")
    click("#dialogactions .danger")
    wait("!document.querySelector('.pp-row')")
    assert len(rows()) == 1
    click(".mk-sources button:first-child")
    js("document.querySelector('#market').scrollTop=0")


def stop_in_flight(ui, remote):
    """A network job can still be finishing when the user cancels a refresh."""
    from PySide6.QtTest import QTest

    started, stopped = threading.Event(), threading.Event()

    def wait_for_cancel(symbols, interval, sentiment, cancelled):
        started.set()
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if cancelled():
                stopped.set()
                break
            time.sleep(0.02)
        return price_data(symbols, interval, sentiment, cancelled)

    remote.side_effect = wait_for_cancel
    ui.click("#mk-refresh")
    ui.click("#dialogactions .primary")
    ui.wait("document.querySelector('#mk-refresh').textContent==='Stop refresh'")
    ui.wait_event(started)
    ui.click("#mk-refresh")
    ui.wait("document.querySelector('.mk-liveness').innerText==='Auto-refresh off'")
    for _ in range(50):
        if stopped.is_set():
            break
        QTest.qWait(40)
    assert stopped.is_set()
    QTest.qWait(510)
    assert ui.js("!document.querySelector('#dialog').open")
    remote.side_effect = price_data


def confirmed_refresh(ui, remote):
    click, wait, js = ui.click, ui.wait, ui.js
    assert ui.app.markets is False
    click("#mk-refresh")
    wait("document.querySelector('#dialogtitle').textContent==='Market access is off'")
    click("#dialogactions .primary")
    click("#privacyPage [aria-label='Market data']")
    assert not ui.app.markets
    click("#dialogactions .primary")
    wait(
        "document.querySelector('#privacyPage [aria-label=\"Market data\"]')?.getAttribute('aria-checked')==='true'"
    )
    click(NAV)
    wait("document.querySelector('#market:not([hidden]) #mk-refresh')")
    click("#mk-refresh")
    wait("document.querySelector('#mk-frequency')")
    assert js("document.querySelector('#mk-frequency').value") == "0"
    assert not js("document.querySelector('#mk-index').checked")
    click("#close")
    remote.assert_not_called()

    # Capture the single five-minute timer in the test renderer. Execute its
    # callback directly so the test observes real polling with no wall-clock delay.
    js("""{
      const schedule=window.setTimeout;
      window.setTimeout=(callback,delay,...args)=>{
        if(delay===300000)window.testMarketPoll=callback;
        return schedule(callback,delay,...args);
      };
    }""")
    click("#mk-refresh")
    select(ui, "#mk-frequency", "5")
    click("#mk-index")
    remote.assert_not_called()
    click("#dialogactions .primary")
    wait("document.querySelector('.mk-signals')?.innerText.includes('Neutral')")
    wait("!!window.testMarketPoll")
    assert remote.call_count == 1
    assert remote.call_args.args[:3] == (["BTC", "ETH", "SOL", "LTC"], "1h", True)
    assert js("document.querySelector('.mk-status').innerText.includes('No bars available')")
    assert js("document.querySelector('.mk-pair').innerText.includes('Simulated exchange')")
    assert js("document.querySelector('#mk-headlines').value") == "Private context for BTC only"

    js("{const callback=window.testMarketPoll; window.testMarketPoll=null; callback()}")
    wait("!!window.testMarketPoll")
    assert remote.call_count == 2
    click("#mk-refresh")
    wait("document.querySelector('.mk-liveness').innerText==='Auto-refresh off'")
    js("window.testMarketPoll()")
    assert remote.call_count == 2

    reviewed_headlines(ui)
    click("#mk-refresh")
    select(ui, "#mk-frequency", "5")
    click("#dialogactions .primary")
    wait("document.querySelector('.mk-liveness').innerText.includes('every 5 min')")
    assert remote.call_count == 3
    assert remote.call_args.args[2] is False
    click("#privacy")
    wait("document.querySelector('#privacyPage .switch')")
    js("window.testMarketPoll()")
    click(NAV)
    wait("document.querySelector('.mk-liveness')?.innerText==='Auto-refresh off'")
    assert remote.call_count == 3
    stop_in_flight(ui, remote)
    click("#privacy")
    ui.by_text("Clear session")
    click("#dialogactions .danger")
    wait("!" + DIALOG)
    wait(
        "document.querySelector('#privacyPage [aria-label=\"Market data\"]')?.getAttribute('aria-checked')==='false'"
    )
    click(NAV)
    wait("document.querySelector('#mk-explore')")
    click("#mk-explore")
    wait("document.querySelectorAll('.mk-candle').length===90")
    assert not js("document.querySelector('#mk-headlines').value")
    assert js("document.querySelectorAll('.mk-asset').length") == 3
    wait("document.querySelector('.pp-row')")
    assert len(ui.app.dispatch("paper", {})["entries"]) == 1
    click("#pp-clear")
    click("#dialogactions .danger")
    wait("!document.querySelector('.pp-row')")
    assert not ui.app.dispatch("paper", {})["entries"]
    click(".mk-sources button:nth-child(2)")
    assert not js("document.querySelector('.mk-candle')")


def research_chart(ui):
    """Preserve partial-data warnings and expire journal marks without closing forms."""
    click, wait, js = ui.click, ui.wait, ui.js
    data = price_data(["BTC", "SOL"], "1h", False, lambda: False)
    quote = data["snapshots"][0]
    quote["source"] = "Coinbase Exchange"
    with (
        patch.object(ui.app.hub, "hardware", return_value={"llama_server": False}),
        patch.object(ui.app.hub, "catalog", return_value=[]),
        patch.object(ui.app.hub, "inventory", return_value=[]),
        patch.object(generation, "discover", return_value=["Local-test"]),
        patch.object(generation, "generate", return_value={"text": "BTC only."}) as model,
        patch.object(market, "fetch", return_value=data) as feed,
    ):
        click("#mk-team")
        select(ui, "#mr-audience", "Scout")
        ui.write("#mr-question", "Check BTC and SOL hourly. No news or sentiment.")
        click("#mr-review")
        dialog(ui, "Assign desk models")
        ui.by_text("Scan Ollama")
        wait("document.querySelector('.desk-model option[value=\"ollama/Local-test\"]')")
        select(ui, ".desk-model", "ollama/Local-test")
        click("#dialogactions .primary")
        dialog(ui, "Review research plan")
        # Hold the chart clock at the candle close, then fire its freshness
        # callback at the next boundary. No actual refresh interval elapses.
        js("window.testClose=Date.parse(" + json.dumps(quote["asOf"]) + ")")
        js("""{
          window.originalClock=Date.now;
          Date.now=()=>window.testClose;
          window.originalTimer=window.setTimeout;
          window.setTimeout=(callback,delay,...args)=>{
            if(delay===3600050)window.testExpiry=callback;
            return window.originalTimer(callback,delay,...args);
          };
        }""")
        try:
            click("#mr-approve")
            wait("document.querySelector('.mr-post')", 15)
            assert js("document.querySelectorAll('.mr-asset').length===1")
            for index, destination in enumerate((".mr-asset", "#mk-explore", ".mr-asset")):
                if index:
                    click("#mk-team")
                click(destination)
                wait("document.querySelector('.mk-status').innerText.includes('No bars available')")
                assert (
                    js("document.querySelector('.mk-status').innerText").count("No bars available")
                    == 1
                )
                assert js("document.querySelectorAll('.mk-asset').length===1")
            feed.assert_called_once()
            model.assert_called_once()
            click("#pp-open")
            ui.write("#pp-quantity", "1")
            click("#pp-confirm")
            wait("document.querySelector('.pp-overview')")
            select(ui, ".pp-page [aria-label='Filter status']", "open")
            click(".pp-overview")
            click(".pp-close")
            before = js("document.querySelector('#pp-exit').value")
            assert not js("document.querySelector('.pp-overview').textContent.includes('Stale')")
            js("window.testClose+=3600000;window.testExpiry()")
            assert js("document.querySelector('.pp-overview').textContent.includes('Stale mark')")
            assert js("document.querySelector('.pp-stats').textContent.includes('Stale')")
            assert js("document.querySelector('.pp-row details').open")
            assert (
                js("document.querySelector('.pp-page [aria-label=\"Filter status\"]').value")
                == "open"
            )
            assert js(DIALOG)
            assert js("document.querySelector('#pp-exit').value") == before
            assert js("document.querySelector('#dialogbody').textContent.includes('Stale data')")
            click("#close")
            assert not ui.app.dispatch("paper", {})["entries"][0]["closed"]
        finally:
            js("Date.now=window.originalClock;window.setTimeout=window.originalTimer")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    with (
        patch.object(market, "fetch", side_effect=price_data) as remote,
        patch.object(
            headlines, "read_headlines", side_effect=AssertionError("Unexpected headline request")
        ) as news,
        patch.object(
            generation, "generate", side_effect=AssertionError("Unexpected AI request")
        ) as model,
        desktop_case(capture_dir=args.capture) as ui,
    ):
        offline(ui)
        discussion(ui)
        paper_journal(ui)
        remote.assert_not_called()
        confirmed_refresh(ui, remote)
        research_chart(ui)
        model.assert_not_called()
        news.assert_not_called()
        print("Market smoke passed")

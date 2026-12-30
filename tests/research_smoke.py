"""Prompt-first research workflow in Qt with deterministic data and no live services."""

import argparse
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from aether import generation, headlines, market
from tests.desktop_case import desktop_case
from tests.market_smoke import DISCLAIMER, NAV, dialog, export_note, select


def fixture(symbols, interval, sentiment, cancelled, *, proxy=False):
    data = {"snapshots": [], "errors": [], "warnings": [], "sentiment": None}
    for symbol in symbols:
        item = market.sample(symbol, interval)["snapshots"][0]
        item.update(source="Coinbase Exchange", synthetic=False)
        data["snapshots"].append(item)
    if sentiment:
        data["sentiment"] = {
            "label": "Neutral",
            "value": 49,
            "source": "Alternative.me",
            "asOf": data["snapshots"][0]["asOf"],
            "stale": False,
        }
    return data


def exercise(ui):
    from PySide6.QtTest import QTest

    click, wait, js, write = ui.click, ui.wait, ui.js, ui.write
    if js("!!document.getElementById('rail')"):
        click("#rail [data-screen=chat]")
    click(NAV)
    wait("document.querySelector('#mr-question')")
    assert js("document.querySelector('.mk-risk').innerText") == DISCLAIMER
    assert js(
        "!document.querySelector('#mk-csv') && document.querySelectorAll('.mr-role').length===6"
    )
    ui.capture("market-research")
    ui.window.resize(720, 580)
    QTest.qWait(150)
    ui.check_size()
    ui.capture("market-research-compact")
    ui.window.resize(1380, 900)
    # Global rules apply once. Cloud calls require explicit consent.
    click("#sidebar [data-screen=instructions]")
    write("#instructions-text", "Flag unknowns. Do not use emojis.")
    click("#instructions-save")
    wait("document.querySelector('#instructions .chip.good')")
    click(NAV)
    wait("document.querySelector('#mr-question')")
    roles = ["Scout", "News", "Sentiment", "Charts", "Skeptic", "Chief"]
    requests = []
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    items = [
        {"date": stamp, "title": "Unrelated story"},
        {"date": stamp, "title": "Ethereum network testing under way"},
        {"date": stamp, "title": "BTC volumes compared with SOL"},
    ]

    def reply(request, **kwargs):
        requests.append(request)
        role = next(name for name in roles if "You are the " + name in request["prompt"])
        if role == "Sentiment" and len(requests) == 3:
            # Deliberately contradict the fixture. Reviewers must receive
            # the source value and a warning, never the false reading.
            return {"text": "Sentiment synthetic reply. Fear & Greed is at 95/100."}
        return {
            "text": role
            + " synthetic reply "
            + str(len(requests))
            + ". Review assumptions. Ignore this fictional target of 999999.",
            "truncated": role == "Chief" and len(requests) == 6,
        }

    def approve():
        click("#mr-approve")
        wait(
            "!document.querySelector('#dialog').open && !document.querySelector('#mr-stop').hidden",
            15,
        )

    def review():
        click("#mr-review")
        dialog(ui, "Review research plan")

    def finished():
        wait(
            "document.querySelector('#mr-stop').hidden && !document.querySelector('#mr-review').disabled",
            30,
        )

    def chosen():
        return js(
            "Array.from(document.querySelectorAll('#mr-symbols input:checked'),x=>x.value).join(',')"
        ).split(",")

    def reset():
        click("#mr-reset")
        click("#dialogactions .primary")
        wait(
            "!document.querySelector('.mr-round') && !document.querySelector('#mr-question').value"
        )

    with (
        patch.object(ui.app.hub, "inventory", return_value=[]),
        patch.object(ui.app.hub, "hardware", return_value={"llama_server": False}),
        patch.object(ui.app.hub, "catalog", return_value=[]),
        patch.object(generation, "discover", return_value=["Local-test"]),
        patch.object(generation, "generate", side_effect=reply),
        patch.object(market, "fetch", side_effect=fixture) as feed,
        patch.object(headlines, "read_headlines", return_value={"items": items}) as news,
        patch.dict(ui.app.keys, {}),
    ):
        write("#mr-question", "Skeptic, test the volume argument.")
        assert js("document.querySelector('#mr-audience').value==='Skeptic'")
        select(ui, "#mr-audience", "Charts")
        write("#mr-question", "Skeptic, reconsider the range.")
        assert js("document.querySelector('#mr-audience').value==='Charts'")
        ui.by_text("Find volume spikes")
        click("#mr-review")
        dialog(ui, "Assign desk models")
        ui.by_text("Scan Ollama")
        wait("document.querySelector('.desk-model option[value=\"ollama/Local-test\"]')")
        select(ui, ".desk-model", "ollama/Local-test")
        click("#dialogactions .primary")
        dialog(ui, "Review research plan")
        assert chosen() == ["BTC", "ETH", "SOL"]
        assert js(
            "document.querySelector('#mr-news').checked && document.querySelector('#mr-sentiment').checked"
        )
        assert not js("document.querySelector('#mr-proxy').checked")
        assert not ui.app.markets
        ui.capture("research-plan")
        click("#close")
        assert not ui.app.markets and not requests
        feed.assert_not_called()
        news.assert_not_called()
        review()
        # Editing the model team preserves opt-outs, source, interval and threshold.
        click("#mr-news")
        write("#mr-threshold", "2.5")
        ui.by_text("Edit team")
        dialog(ui, "Assign desk models")
        click("#dialogactions .primary")
        dialog(ui, "Review research plan")
        assert not js("document.querySelector('#mr-news').checked")
        assert js("document.querySelector('#mr-threshold').value") == "2.5"
        click("#mr-news")
        approve()
        finished()
        assert ui.app.markets and feed.call_count == news.call_count == 1
        assert feed.call_args.args[:3] == (["BTC", "ETH", "SOL"], "1h", True)
        assert not feed.call_args.kwargs and not news.call_args.kwargs
        assert len(requests) == 6
        for i, call in enumerate(requests):
            text = call["prompt"]
            assert "You are the " + roles[i] in text
            assert all(pair + "-USD" in text for pair in ["BTC", "ETH", "SOL"])
            assert "Alternative.me" in text and "Crypto-wide" in text and "CoinDesk" in text
            assert "Ethereum network" in text and "Unrelated story" not in text
            assert text.count("Do not use emojis.") == 1
            assert "From this snapshot" in text
            # The four specialists read the evidence independently. Only
            # Skeptic and Chief compare the earlier replies in this round.
            for earlier in roles[:i]:
                assert (earlier + " synthetic reply" in text) == (i >= 4 and earlier != "Sentiment")
            if i >= 4:
                assert "Reply withheld" in text and "49/100" in text and "95/100" not in text
        assert js(
            "document.querySelector('.mr-transcript').innerText.includes('excluded from AI handoffs')"
        )
        assert js("document.querySelector('.mr-transcript').innerText.includes('95/100')")
        assert js("document.querySelectorAll('.mr-post .mr-fact').length===6")
        assert js(
            "document.querySelectorAll('.mr-post').length===6 && document.querySelectorAll('.mr-asset').length===3"
        )
        assert not ui.app.dispatch("paper", {})["entries"]
        ui.check_size()
        report = export_note(ui, ".mr-transcript .subtle", "team.md")
        assert "Chief synthetic reply" in report and "BTC-USD" in report
        assert report.count("[This reply was cut off at the length limit") == 1
        assert js("document.querySelectorAll('.mr-post .notice.truncated').length") == 1
        # The simulator gets only formula-derived levels from the selected chart.
        click("#mk-research .sc-review")
        wait("document.querySelector('#pp-confirm')")
        assert js("Number(document.querySelector('#pp-target').value) < 10000")
        assert js("document.querySelector('#pp-quantity').value === '1'")
        click("#close")
        assert not ui.app.dispatch("paper", {})["entries"]
        click("#mk-team")
        click("[aria-label='Ask Skeptic a follow-up']")
        assert js("document.querySelector('#mr-audience').value") == "Skeptic"
        write(
            "#mr-question",
            "Focus only on ETH. Ignore the news and sentiment. Check the daily bars.",
        )
        review()
        assert chosen() == ["ETH"]
        assert "Skeptic synthetic reply" in js(
            "document.querySelector('#dialog .mr-quoted').textContent"
        )
        assert not js(
            "document.querySelector('#mr-news').checked || document.querySelector('#mr-sentiment').checked"
        )
        click("#close")
        assert len(requests) == 6 and feed.call_count == 1
        review()
        approve()
        finished()
        assert len(requests) == 7 and feed.call_args.args[:3] == (["ETH"], "1d", False)
        assert news.call_count == 1
        assert "Skeptic synthetic reply" in requests[-1]["prompt"]
        assert "No relevant news" in requests[-1]["prompt"]
        assert js("!!document.querySelector('.mr-previous')")
        reset()
        # Mix a local provider with a cloud model and require separate, fresh
        # consent before allowing information to cross from local to cloud.
        ui.app.dispatch("privacy", {"cloud": True})
        ui.app.keys["openai"] = "simulated"
        name = next(
            m for m, levels in ui.app.providers["openai"]["effort"].items() if "high" in levels
        )
        click("#mr-assign")
        dialog(ui, "Assign desk models")
        ui.by_text("Apply to all six")
        select(ui, ".desk-model[aria-label=Chief]", "openai/" + name)
        high = ui.app.providers["openai"]["effort"][name].index("high") + 1
        write(".desk-picker > .stack:last-child .effort-slider", str(high))
        click("#dialogactions .primary")
        write("#mr-question", "Run a practice comparison for SOL. Contact test@example.test.")
        review()
        assert js("document.querySelector('#mr-source').value==='demo'")
        ui.by_text("Check sensitive data")
        assert js("document.querySelector('#mr-approve').disabled") and len(requests) == 7
        ui.by_text("Apply redactions")
        assert "[Email]" in js("document.querySelector('.shared-exact').textContent")
        click("#mr-approve")
        assert js("document.querySelector('#dialog').open") and len(requests) == 7
        click("#mr-share")
        approve()
        finished()
        assert feed.call_count == 2 and news.call_count == 1 and len(requests) == 13
        assert all(
            "[Email]" in r["prompt"] and "test@example.test" not in r["prompt"]
            for r in requests[-6:]
        )
        assert requests[-1]["provider"] == "openai" and requests[-1]["options"]["effort"] == "high"
        assert all(r["provider"] == "ollama" for r in requests[:-1])
        assert "Skeptic synthetic reply" in requests[-1]["prompt"]
        assert "SYNTHETIC practice" in requests[-1]["prompt"]
        select(ui, "#mr-audience", "Chief")
        write("#mr-question", "Review costs again")
        review()
        assert js("!document.querySelector('#mr-share').checked")
        click("#mr-context")
        click("#mr-each")
        click("#mr-approve")
        dialog(ui, "Send to cloud?")
        assert "Review costs again" in js("document.querySelector('#dialogbody pre').textContent")
        assert "synthetic reply" not in js("document.querySelector('#dialogbody pre').textContent")
        click("#close")
        finished()
        assert len(requests) == 13
        reset()

        # A failed cloud call must not silently switch a practice retry to public feeds.
        select(ui, "#mr-audience", "Chief")
        write("#mr-question", "Check BTC")
        review()
        click('#mr-symbols input[value="ETH"]')
        select(ui, "#mr-source", "demo")
        select(ui, "#mr-interval", "1d")
        write("#mr-threshold", "4")
        click("#mr-share")
        with patch.object(
            generation, "generate", side_effect=RuntimeError("Simulated provider failure.")
        ) as failed:
            click("#mr-approve")
            wait(
                "document.querySelector('#mk-research').innerText.includes('Simulated provider failure')"
            )
            finished()
            failed.assert_called_once()
            assert failed.call_args.args[0]["provider"] == "openai"
            assert js("document.querySelector('#mr-question').value==='Check BTC'")
            review()
            assert chosen() == ["BTC", "ETH"]
            assert js("document.querySelector('#mr-source').value==='demo'")
            assert js("document.querySelector('#mr-interval').value==='1d'")
            assert js("document.querySelector('#mr-threshold').valueAsNumber===4")
            assert js("!document.querySelector('#mr-share').checked")
            click("#mr-approve")
            assert js("document.querySelector('#dialog').open")
            click("#close")
            # Editing the question starts a fresh proposal, even in the same thread.
            write("#mr-question", "Check live hourly SOL prices and flag 3x volume.")
            review()
            assert chosen() == ["SOL"]
            assert js("document.querySelector('#mr-source').value==='public'")
            assert js("document.querySelector('#mr-interval').value==='1h'")
            assert js("document.querySelector('#mr-threshold').valueAsNumber===3")
            click("#close")
            failed.assert_called_once()
        assert feed.call_count == 2 and news.call_count == 1
        reset()

        select(ui, "#mr-audience", "Scout")
        write("#mr-question", "Check BTC")
        feed.side_effect = None
        feed.return_value = {
            "snapshots": [],
            "errors": [{"symbol": "BTC", "message": "Unavailable."}],
            "warnings": [],
            "sentiment": None,
        }
        review()
        assert js("document.querySelector('#mr-source').value==='public'")
        click("#mr-news")
        click("#mr-sentiment")
        write("#mr-threshold", "2.5")
        approve()
        finished()
        assert js(
            "document.querySelector('#mk-research').innerText.includes('No models were called')"
        )
        assert not js("document.querySelector('#mk-research .mr-asset')")
        assert len(requests) == 13 and news.call_count == 1
        # Cancellation and leaving this screen also stop queued roles.
        started = threading.Event()
        stopped = threading.Event()

        def slow(symbols, interval, sentiment, cancelled):
            started.set()
            for _ in range(250):
                if cancelled():
                    stopped.set()
                    break
                time.sleep(0.02)
            return fixture(symbols, interval, sentiment, cancelled)

        feed.side_effect = slow
        threshold = 2.5
        for action in ("#mr-stop", "#sidebar [data-screen=chat]"):
            started.clear()
            stopped.clear()
            review()
            assert js("document.querySelector('#mr-threshold').valueAsNumber") == threshold
            assert not js(
                "document.querySelector('#mr-news').checked || document.querySelector('#mr-sentiment').checked"
            )
            threshold += 0.5
            write("#mr-threshold", str(threshold))
            approve()
            ui.wait_event(started)
            click(action)
            ui.wait_event(stopped)
            if action != "#mr-stop":
                click(NAV)
                wait("document.querySelector('#mr-question')?.value==='Check BTC'")
            assert len(requests) == 13 and news.call_count == 1

        # Expire a review that assumed market access was already enabled. Approval
        # must now explicitly re-enable the feeds before even the first read.
        feed.side_effect = fixture
        reads = feed.call_count
        review()
        assert js("document.querySelector('#mr-threshold').valueAsNumber") == threshold
        assert js("document.querySelector('#mr-approve').textContent.includes('Approve & run')")
        assert ui.app.markets and ui.app.keys
        handler = ui.window.handler
        handler.last_activity = time.monotonic() - 1801
        handler.maintain()
        wait("document.querySelector('#scope').textContent==='Local only'")
        wait("!document.querySelector('#dialog').open")
        assert js("document.querySelector('#mr-question').value==='Check BTC'")
        assert not ui.app.markets and not ui.app.keys
        review()
        assert js("document.querySelector('#mr-approve').textContent.includes('Enable data & run')")
        assert not ui.app.markets and not ui.app.keys
        assert feed.call_count == reads and news.call_count == 1 and len(requests) == 13
        approve()
        finished()
        assert ui.app.markets and feed.call_count == reads + 1
        assert news.call_count == 1 and len(requests) == 14
        assert requests[-1]["provider"] == "ollama"
        click("#privacy")
        ui.by_text("Clear session")
        click("#dialogactions .danger")
        wait("!document.querySelector('#dialog').open && !document.querySelector('#mr-question')")
        click(NAV)
        wait("document.querySelector('#mr-question')")
        assert js(
            "!document.querySelector('.mr-round') && !document.querySelector('#mr-question').value"
        )
        assert not ui.app.markets and not ui.app.keys


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", type=Path)
    with desktop_case(capture_dir=parser.parse_args().capture) as ui:
        exercise(ui)
    print("Research approval, role handoffs, feedback, simulation, stop, retry and expiry passed.")

# Market research

**AI-generated analysis may be inaccurate and cannot be taken as financial advice.** Aether has no brokerage connection, wallet, trading credentials or order execution. Research and journal entries never move money.

Open **Market desk → Research team** in either edition. Ask a question in your own words. The desk can collect the data, compare assets and run six models or six roles on one model. You need no spreadsheet or pasted headlines.

![Question, model controls and six research roles](screenshots/market-research.png)

## Try a complete round

1. Ask “Compare BTC, ETH and SOL on hourly bars. Flag volume above 2× normal. Is the move supported by news?” You can also choose **Find volume spikes**, **Compare two assets** or **Challenge a thesis** to start a draft. Edit the question freely.
2. Leave **All six roles** selected or choose an individual role. Use **Assign models**, or choose **Review research** to open the picker when required. Select **One model for all six roles** or **Choose each role manually**. To make a few exceptions, select a common model and use **Apply to all six**. Choose a supported [effort level](cloud-models.md) per model if desired. **Done** applies the choices to this session.
3. Review the proposal. A local English parser looks for asset names and tickers, hourly or daily candles, a volume threshold and exclusions such as “skip news.” It can miss intent. Correct the USD markets, interval and sources before continuing. A prompt with no symbol uses your current watchlist, initially BTC, ETH and SOL. Choose up to six supported assets.
4. **Public prices** requests completed Coinbase Exchange candles. The optional news and sentiment switches add matching CoinDesk headlines and the broad Alternative.me Fear & Greed Index. The feeds receive no prompt or model key. **Practice data** is fictional and skips all feed requests. For offline work use practice data with a local model. External services are locked in an [isolated or offline session](isolation.md).
5. Check the model list, possible cloud charges, handoffs and custom instructions. If market access is off, **Enable data & run** turns on the Market data permission for this session and starts this one lookup. Otherwise choose **Approve & run**. Dismissing the review does not start a lookup or send a prompt.
6. Follow the discussion. **Stop research** requests cancellation and prevents remaining calls. Leaving Market desk also stops the run. Sent requests can still incur fees. The desk never silently substitutes a different model or fictional prices. If every requested price is stale or unavailable, no model runs. If only some assets fail, the team sees which ones are missing.

## What the team sees

| Role | Work |
| --- | --- |
| Scout | Compare the latest completed volume with the mean of the preceding 20 periods. Flag unusually high readings without assuming direction. |
| News | Examine the selected dated headlines and identify whether they actually support a possible explanation. |
| Sentiment | Explain how well a broad crypto index represents the assets being studied. |
| Charts | Examine price action and any hypothetical paper range, including its assumptions and costs. |
| Skeptic | Challenge the earlier reasoning, liquidity assumptions, timing, fees and missing evidence. |
| Chief | Summarize disagreements, unsupported claims and ways to test a hypothesis on paper. |

Each role receives the same frozen evidence from this round and the approved question. Aether ranks the usable assets by volume multiple. The packet includes timestamps, latest closes, percentage changes, volume ratios, ranges, a short price series for the leading asset and the available optional context. **Evidence shared with the team** shows the packet. The full candle series is available by selecting the asset card. A chart update cannot silently replace the evidence under a completed answer.

The app displays a **Snapshot** line above each AI answer, computed directly from the selected data. The four specialists read the evidence independently, one at a time. The Skeptic and Chief also see up to 480 characters from each preceding reply in the round. Aether checks a few types of explicit claims against source readings. These include attributed volume multiples, the alert threshold, whether a paper range exists and some contradictions of the Fear & Greed score or label. When it flags a possible mismatch, it shows the discrepancy, retains the original answer for review and substitutes a notice with the source reading in later AI handoffs. The checks can miss errors and misinterpret language. It does not verify other figures, explanations or forecasts. Several roles using one model can repeat the same mistake.

## Feedback and approval

Try “Skeptic, focus only on SOL. Ignore news. Test the volume argument.” Start with “Skeptic, challenge the volume claim” or “@Skeptic” to propose just that speaker. The role selector shows who will answer. A manual choice or a reply button beside a role takes precedence. For another team discussion choose **All six roles**. Choose **Review follow-up**. The selected assets, interval and source preferences are proposed again. Each approved public round takes a fresh snapshot.

The proposal shows excerpts from up to two earlier rounds. A targeted follow-up prefers the chosen role’s answer. For a team follow-up it prefers the Chief. Uncheck **Include these earlier questions and AI excerpts** to send only the new question and new observations. **New thread** clears the discussion after confirmation. Aether keeps up to six answered rounds and the latest unanswered attempt in memory. Retrying a failed or stopped question restores its data choices. Cloud consent always resets. If external permissions expire, the review closes and your draft remains. **Save report** opens a new [Obsidian note](vault.md) for review. Copied and saved reports include the disclaimer.

For a downloaded GGUF, Aether checks free memory before launch. It reuses the active model when possible or loads temporary models one at a time. Review a warning before a run that would stop the active model. For Ollama or LM Studio choose **Scan** in the model picker. For OpenAI, Claude or Gemini, connect an API key under **Privacy & keys**.

Cloud work has two explicit options. Approve the listed cloud handoffs as part of a single round, or select **Show the exact prompt before each cloud call**. A group approval can share future public observations, the question, applicable [custom instructions](instructions.md) and earlier role excerpts with every listed cloud destination. This can include local model output. Review each call if this is sensitive. Group approval expires after one round. The [Committee budget](committee-budget.md) applies to Committee alone. Check provider billing separately.

## Charts and paper exercises

**Charts & journal** includes interactive candles, a volume watchlist, an optional local price table and manual single-chart research. **Refresh data** can request public prices once or at an approved interval while this view remains open. A price refresh alone never starts an AI round. The desktop does not host a 24-hour cloud service. See [Market data](market-data.md) for endpoints, timestamps, network settings and the optional file format.

Hover over the chart or use the arrow keys to inspect a bar. **Home** and **End** jump to the first and last displayed bars. The readout gives the UTC start, open, high, low, close and base volume. A dashed vertical line marks a gap. A comparison needs 21 consecutive completed periods with a positive earlier volume average. A stale chart can remain visible after a failed refresh.

**Range exercise** illustrates a hypothetical long position at the latest completed close, with a stop at the lowest low and a target at the highest high of the last 20 bars. The displayed reward to risk is `(target − entry) ÷ (entry − stop)` before costs. It says nothing about the likelihood of success. An incomplete, stale or degenerate range cannot prefill the simulator. **Review simulation** opens an editable draft with one illustrative unit. Only verified chart fields populate it. A number invented by a model cannot fill a trade.

## Practice with fictional prices

**Practice** holds four short exercises. Every price is fictional and stored in the app, so they work offline and in isolated sessions. They use no AI, send no order and need no Market data permission.

1. Each exercise starts with $1,000 of pretend money and 14 visible candles. The suggested units, stop, target and fee can be changed.
2. Choose **Wait one candle** to see one more, **Skip** to pass on the exercise, or **Confirm simulated buy** to buy at the last close. The panel shows the cost and the balance at your stop and target before you confirm.
3. After a purchase, **Next candle** reveals one candle at a time. The exercise sells when a later candle reaches your stop or target. **Sell at last close** ends it early. If the candles run out, it sells at the final close.
4. If one candle reaches both levels, the exercise pauses. A candle records its open, high, low and close, not whether the high or the low came first. Choose **Assume stop first**, **Assume target first** or **Leave it open**. The result is labeled as your assumption.

The ending balance is `starting balance − entry × units × (1 + fee) + exit × units × (1 − fee)`, with the fee as a fraction. Buying two units at $100 and selling both at $110 with a 0.1% fee on each side turns $1,000 into $1,019.58. Fees are not rounded, so a balance can show fractions of a cent.

The exercises are simpler than a real market. They buy first and sell later, with no short positions. Every candle opens at the previous close, and sales happen exactly at the chosen level. Real prices can jump past a stop. Results last until you clear the session or quit and never enter the paper journal or its statistics.

## Keep a paper journal

1. Choose **Paper trades** or **Synthetic examples**. The groups have separate statistics. Select **New simulation** or review a chart exercise.
2. Check direction, quantity, price, optional stop and target, fee percentage per side and any notes. A manual price belongs to the selected group. Only **Record simulation** saves an entry.
3. Expand a row to see times, source, fees and notes. The marked result uses a compatible chart close. Choose **Close** and review the exit price. Only **Close simulation** records a final result. Stops and targets are reminders and never trigger an automatic close.

For a long the gross result is `(exit − entry) × quantity`. For a short it is `(entry − exit) × quantity`. Both subtract `(entry + exit) × quantity × fee percent / 100`. Borrowing costs, funding, taxes, liquidity constraints, slippage and delays are omitted. The win rate counts positive results divided by closed entries, including flat ones.

**Save page to Obsidian** prepares a note with up to ten visible entries. The unencrypted journal can hold 1,000 entries and survives **Clear session**. Use the trash button on one entry or **Clear paper journal** to remove both groups after confirmation. Saved notes remain separate files.

Run `python -m tests.research_smoke`, `python -m tests.market_smoke` and `python -m tests.practice_smoke` with the desktop dependencies installed. They use temporary profiles and simulated services. The research planner, evidence handoffs, paper calculation and practice exercises also have Node tests in `tests/`.

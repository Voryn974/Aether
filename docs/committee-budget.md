# Committee round budget

Open **Committee → Budget**. Enable **Limit cloud spending per round**, enter a USD limit, and choose **Save budget**. Enter both the input and output prices in USD per million tokens for each cloud provider you plan to use. The guard is optional and starts off each session. A zero-dollar limit leaves local runs available.

One rate pair applies to every chat model from that provider, including models used elsewhere in Aether. Use the highest prices that apply to your selection. Aether does not retrieve provider pricing. Check current rates and set account-level limits with each provider where available.

## What the guard checks

Before a capped cloud run, **Review round budget** shows the amount reserved for each call, prior reservations and the remaining balance. Continuing this review does not send anything. You must still approve the actual prompt. Declining a confirmation before execution leaves the previous balance unchanged.

- Each new primary question starts a fresh round after all approvals. Follow-up critiques and synthesis count toward the current round. Each separate cloud model counts, including models at the same provider.
- If the estimated total exceeds your limit or a selected provider lacks positive, valid prices, Aether blocks the proposed batch. Choose fewer models, run only local models or adjust the settings. A mixed batch needs approval for the entire selection.
- Reservations remain in place after failures, cancellation and short responses. Changing rates affects future reservations. Lowering a limit never erases earlier reservations. If you enable the guard after an uncapped cloud request, begin a new round before making another capped cloud request.
- **Usage** shares the same rates and estimates costs from reported or approximate token counts. Clearing Usage removes rates, which blocks future capped cloud calls until prices are supplied again. **Clear session** removes the guard, reservations and rates.

## Estimate and limitations

For each cloud call, Aether counts the UTF-8 bytes in the exact prompt, including any enabled custom instructions. It adds 1,024 tokens for formatting and multiplies the result by the input rate. It adds 4,096 times the output rate, then divides the total by one million. Each provider chat adapter requests up to 4,096 output tokens. Prices and individual reservations round up to millionths of a dollar.

For example, a 100-byte prompt at $2 per million input tokens and $6 per million output tokens reserves $0.026824. Two calls at those rates reserve $0.053648, so a $0.05 round limit blocks the pair.

This estimate cannot guarantee the final bill. Tokenization, hidden reasoning, extra fees, price changes, taxes, exchange rates and account-specific rules can change charges. The guard only covers Committee cloud calls in this app session. It does not control other Aether features, separate sessions, third-party tools or provider accounts.

Run `python -m tests.committee_budget_smoke` with desktop dependencies installed to test the budget and shared rates. Run `python -m tests.committee_rounds_smoke` for budget checks across blind comparison, role-based review and synthesis. Both tests use simulated models.

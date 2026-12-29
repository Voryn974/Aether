# Committee round budget

Type a question in **Committee**. Expand the cloud estimate to see how many calls are planned, each input allowance, the output limit and the price used. Local calls add no cloud charges. Missing prices appear as **Unpriced**. A priced subtotal leaves out those calls.

1. Open **Committee → Budget**. Enter both input and output prices in USD per million tokens. Provider prices are shared with **Usage**. Use the highest applicable prices if the provider has multiple tiers.
2. For a model with different prices, expand **Model-specific prices**, choose an exact model ID, choose **Add prices** and fill in both positive prices. Up to 64 model overrides take precedence in Committee only. Usage continues to show provider-wide estimates.
3. To enforce a round limit, enable **Limit cloud spending per round** and enter the USD limit. Choose **Save budget**. The guard starts off each session. A zero-dollar limit leaves local runs available. Estimates work with or without a limit.

Aether does not retrieve provider pricing. Check current rates and set account-level limits with each provider where available.

## What the guard checks

Before a capped cloud run, **Review round budget** shows the amount reserved for each call, prior reservations and the remaining balance. Continuing this review does not send anything. You must still approve the actual prompt. Declining a confirmation before execution leaves the previous balance unchanged.

- Each new primary question starts a fresh round after all approvals. Critiques, debate passes, comparisons and synthesis count toward the current round. Each separate cloud model counts, including models at the same provider.
- Editing or redacting an outgoing cloud prompt recalculates the estimate before **Send once**. If the edited copy exceeds your limit, shorten the text or restore it. A changed prompt goes through the budget check again before any calls start. Declining that review sends nothing and releases any one-use approvals.
- If the estimated total exceeds your limit or a selected provider lacks positive, valid prices, Aether blocks the proposed batch. Choose fewer models, run only local models or adjust the settings. A mixed batch needs approval for the entire selection.
- Reservations remain in place after failures, cancellation and short responses. Changing rates affects future reservations. Lowering a limit never erases earlier reservations. If you enable the guard after an uncapped cloud request, begin a new round before making another capped cloud request.
- **Usage** estimates costs from reported or approximate token counts. Clearing Usage removes provider prices and model overrides, while earlier reservations remain. Future capped cloud calls need prices again. **Clear session** removes the guard, reservations and rates.

## Estimate and limitations

For each cloud call, Aether counts the UTF-8 bytes in the exact prompt, including any enabled custom instructions. It adds 1,024 tokens for formatting and multiplies the result by the input rate. It adds 4,096 times the output rate, then divides the total by one million. Each provider chat adapter requests up to 4,096 output tokens. Prices and individual reservations round up to millionths of a dollar.

For example, a 100-byte prompt at $2 per million input tokens and $6 per million output tokens reserves $0.026824. Two calls at those rates reserve $0.053648, so a $0.05 round limit blocks the pair.

This estimate cannot guarantee the final bill. Tokenization, hidden reasoning, extra fees, price changes, taxes, exchange rates and account-specific rules can change charges. The guard only covers Committee cloud calls in this app session. It does not control other Aether features, separate sessions, third-party tools or provider accounts.

Run `python -m tests.committee_budget_smoke` with desktop dependencies installed to test the budget and shared rates. Run `python -m tests.committee_rounds_smoke` for budget checks across blind comparison, role-based review and synthesis. Both tests use simulated models.

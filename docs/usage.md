# Usage and machine resources

In the Assistant workspace, open **Usage** in the sidebar. Both editions include the Session and Machine tabs. The dashboard works with external access off. Opening Usage never contacts an AI provider.

## Session

Each generation appears when it finishes, fails or is cancelled. Choosing several models for a comparison counts as a request for each model. The dashboard summarizes requests made through Aether in this app session. It cannot see usage in a provider’s website, another client or another Aether session.

- **Requests** counts all outcomes. **Media created** counts successful image, audio, speech and video requests. Saving a file again does not create another request.
- **Reported tokens** come from the chat provider or local engine. **Estimated tokens** are counted separately when the engine omits usage. The fallback divides text length by four and rounds up for each message. This approximation can vary widely by language, model and formatting. It cannot measure hidden reasoning, prompt wrappers or caching.
- **Model activity** shows the 24 most recent requests in completion order, oldest on the left. Switch between elapsed time and chat tokens. Hover or focus a bar to read it, or use the arrow keys. A missing token count appears as a dash. Elapsed time includes the work between request submission and the app receiving the final result.
- **Request mix** compares the number of local and cloud requests, including unsuccessful ones. **Providers** lists completed, failed and cancelled totals. Use **Show more** under **Recent requests** to browse up to the last 128 requests. Older activity still counts toward session totals.

### Optional chat cost estimate

Once a cloud provider has recorded chat tokens, choose **Set rates** beside it. Enter your input and output prices in US dollars per million tokens. For example, 100,000 input tokens at $2 per million and 50,000 output tokens at $6 per million give a $0.50 estimate. **Edit rates** changes or removes these prices.

These prices apply to all chat models for this provider during this session, including earlier requests. The estimate combines reported and approximate token counts. Only providers with rates and available counts contribute to the amount shown. Aether does not check your account or fetch prices. [Committee’s optional round budget](committee-budget.md) uses these prices by default. Model-specific overrides apply only to Committee estimates and reservations. The Usage dashboard always uses provider-wide prices. Media charges, discounts, cached token pricing, taxes and fees may change the actual bill. A provider may charge for a request that failed or was cancelled. Check your provider’s billing records for actual charges.

### Privacy and clearing

The dashboard keeps session totals, optional rates and recent activity in renderer memory. Recent activity contains a display model label, provider name, local or cloud selection, format, completion time, duration, status and token counts. The dashboard does not store prompts, outputs, API keys, request identifiers, attachments or file paths. Model names themselves can be sensitive if you choose to share a screenshot.

**Clear usage** removes the dashboard’s activity and rates, including Committee price overrides. Existing Committee reservations, conversations and generated media stay available. A request already running can add a new entry when it finishes. **Privacy & keys → Clear session** also clears usage. Closing Aether discards the session. These actions cannot erase a provider’s billing history or a separate runtime’s records.

## Machine

Machine reads local system information when opened. Choose **Refresh** to take a new snapshot. Aether shows the processor, logical core count, platform, available RAM and free space on the model library’s drive. The graphics panel lists available GPU information. A device with shared memory draws on system RAM. Dedicated video memory appears separately when reported. GPU information can be cached for ten seconds.

These readings describe the system as seen by the app. Containers and operating system permissions can limit reported resources. Unknown readings remain unreported. An available engine means Aether detected an executable. Model compatibility still depends on hardware, memory and model format. See **Model library** to check specific models.

## This device in the sidebar

**This device** in the Assistant sidebar shows RAM and graphics memory in use, updated every 10 seconds. Select it to see processor usage and, for each graphics card, usage, memory, temperature, power, fan speed and clocks. These update every 2 seconds. **Hardware and engines** opens the matching page in Model library. Aether stops reading while the sidebar is out of sight.

With several cards, the collapsed widget follows the one with the most memory. The details list all of them. Aether shows only what the system reports and labels the rest **Not reported**. It needs no administrator rights or extra driver.

| System | Source | Usually missing |
| --- | --- | --- |
| Windows, any card | The counters and adapter data Task Manager uses. GPU usage is the busiest engine. Power is a percentage of the card’s limit. | GPU clock. Integrated graphics often omit temperature, power and fan speed. |
| Linux, NVIDIA | The library installed with NVIDIA’s driver | Fan speed on laptops |
| Linux, AMD | Kernel sensor files | Memory clock |
| Linux, Intel | Kernel sensor files where present | Usage and memory |
| Apple silicon | macOS graphics statistics | Temperature, power, fan speed and clocks |

Integrated graphics and Apple silicon use RAM instead of separate VRAM, so the widget says **Shared with RAM**. On Linux, a laptop card that has powered down shows **Asleep**, because reading it would wake it. Aether does not read processor temperature, which needs an extra driver on Windows.

## Verification

With desktop dependencies installed, run `python -m tests.usage_smoke` and `python -m tests.device_smoke`. The test uses a temporary profile, a simulated local chat provider and synthetic UI fixtures. It checks counters, estimates, rates, history limits, clearing, unknown hardware readings and responsive layouts. Add `--capture PATH` for screenshots. Tests need no external credentials or live AI service.

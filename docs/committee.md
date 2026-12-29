# Committee

Open **Committee** in the Assistant sidebar. A round asks multiple chat models one question. Each model starts with the question, applicable [custom instructions](instructions.md) and any excerpts you explicitly include. Chat history and earlier rounds are excluded from the first request.

## Choose the members

1. Install chat GGUFs from **Model library** or enable cloud access and add a session key in **Privacy & keys**. [Choose or add API model IDs](cloud-models.md) there. Aether lists the local downloads and the available models for each connected provider.
2. Open **Models**. Search the list, toggle individual entries or use **Select all**, **Local only** or **Clear**. Check the visible selection. Each cloud entry is a separate billable request. On first use, Aether preselects ready downloads and one model per connected provider.
3. Use **Groups** to save or load a selection. Up to 16 groups of 1–64 models are stored on this computer. Expand **Missing model IDs** to see unavailable entries. Reconnect the provider and add the missing ID or download the missing file. Loading a group selects only its available members and leaves the saved group intact. The saved data contains group names and model identifiers. Provider keys and prompts are excluded.
4. Expand **Reasoning effort by model** to set supported cloud models individually. Select **Blind comparison** before starting if you want shuffled, anonymous response cards. The approval screen still identifies every provider and model. For a spending estimate and a per-round guard, see [Budget](committee-budget.md).

## Ask a question

Write the prompt and optionally choose **Obsidian note** to add a reviewed excerpt. Shorten the question, context or instructions if the text exceeds 6,000 characters for a managed GGUF or 32,768 for other chat models. These bounds are approximate guides to the engines’ token limits.

Choose **Together if possible** or **Consecutively**, then **Ask committee**. For managed downloads Aether estimates each worker’s memory from its file size and runtime overhead. It reserves at least 512 MiB or 20% of available RAM for other work, whichever is greater, and allows at most six simultaneous workers subject to CPU capacity. The plan is checked again at execution. Free memory can change while a model loads.

- If all selected downloads fit individually but the group is too large, Aether offers to load them one at a time. Cancelling leaves the selection available for editing.
- When a single download exceeds the budget, free memory or remove it from your selection. This leaves the installed file intact. Aether can offer to stop an active model and measure again.
- Review whether the current local model will be stopped. A single matching tested model can be reused. Other local workers are temporary. Cloud calls use their own schedule and approval.
- Review the exact prompt and cloud destinations before approving. A refusal cancels the proposed batch. **Stop** requests cancellation after the run has started. External services can still receive or charge for calls already made.

## Decide what to keep

- **Choose** copies one answer into the editable final draft and reveals identities. **Reveal models** shows names without choosing a winner.
- Check the answers to use. **Agreements & differences** asks a selected model to compare at least two included responses. Shared claims still need independent verification.
- **Second round** lets you edit the context, choose reviewers and assign Researcher, Skeptic, Editor or Planner to each. Those names describe text roles. They grant no browsing, code execution or device access.
- **Combine & refine** sends the reviewed excerpts to one selected model. Read its proposal and edit the result. A cloud reviewer or synthesizer can see a local answer if you include it. These calls draw from the same round budget.
- Copy your final text, open it as a chat or email draft, or review a new Obsidian file. The handoff alone never sends a message.

**New round** clears the question and answers. Closing the app or clearing the session removes in-memory discussions. Saved groups, notes and the rules you explicitly saved persist. Use **Usage** to inspect the session’s requests and estimated costs.

For a repeatable check with synthetic providers, run `python -m tests.committee_smoke`, `python -m tests.committee_rounds_smoke` and `python -m tests.committee_budget_smoke`.

# Committee

Open **Committee** in the Assistant sidebar. A round asks multiple chat models one question. Each model starts with the question, applicable [custom instructions](instructions.md) and any excerpts you explicitly include. Chat history and earlier rounds are excluded from the first request.

## Choose the members

1. Install chat GGUFs from **Model library** or enable cloud access and add a session key in **Privacy & keys**. [Choose or add API model IDs](cloud-models.md) there. Aether lists the local downloads and the available models for each connected provider.
2. Open **Models**. Search the list, toggle individual entries or use **Select all**, **Local only** or **Clear**. Check the visible selection. Each cloud entry is a separate billable request. On first use, Aether preselects ready downloads and one model per connected provider.
3. Use **Groups** to save or load a selection. Up to 16 groups of 1–64 models are stored on this computer. Expand **Missing model IDs** to see unavailable entries. Reconnect the provider and add the missing ID or download the missing file. Loading a group selects only its available members and leaves the saved group intact. The saved data contains group names and model identifiers. Provider keys and prompts are excluded.
4. Expand **Reasoning effort by model** to set supported cloud models individually. Select **Blind comparison** before starting if you want shuffled, anonymous response cards. The approval screen still identifies every provider and model. For a spending estimate and a per-round guard, see [Budget](committee-budget.md).

## Ask a question

Write the prompt and optionally choose **Obsidian note** to add a reviewed excerpt. Shorten the question, context or instructions if the text exceeds 32,768 characters, or the limit of a managed GGUF. That limit is 6,000 by default and grows with a [longer context](models.md#context-and-answer-length). These bounds are approximate guides to the engines’ token limits.

Choose **Together if possible** or **Consecutively**, then **Ask committee**. For managed downloads Aether estimates each worker’s memory from its file size, chosen context and runtime overhead. It reserves at least 512 MiB or 20% of available RAM for other work, whichever is greater, and allows at most six simultaneous workers subject to CPU capacity. The plan is checked again at execution. Free memory can change while a model loads.

- If all selected downloads fit individually but the group is too large, Aether offers to load them one at a time. Cancelling leaves the selection available for editing.
- If free memory drops after you approve the round, Aether pauses before any download starts and shows **Run one at a time** and **Skip downloaded models**. The choice stays on the page if you open another tab. Cloud models in the round continue. **Stop** ends the round and keeps your question.
- When a single download exceeds the budget, free memory or remove it from your selection. This leaves the installed file intact. Aether can offer to stop an active model and measure again.
- Review whether the current local model will be stopped. A single matching tested model can be reused. Other local workers are temporary. Cloud calls use their own schedule and approval.
- Review the exact prompt and cloud destinations before approving. A refusal cancels the proposed batch. **Stop** requests cancellation after the run has started. External services can still receive or charge for calls already made.

## Rank answers and check claims

The **Review board** works locally in both editions. Opening it, rating an answer and checking a claim make no model or network requests. You can do all three before revealing identities in a blind comparison. The cards and ranking use shuffled response numbers. Approvals always name the actual recipients, and a reply can identify its author.

1. Choose **Review** on a response. Give it a rating from 1 to 5, set a model weight from 1× to 5× and optionally add **Private feedback**. Choose **Save review**. Use the same button to edit your feedback or return the rating to **Unrated**.
2. Expand **Review board**. A response rated 4 with weight 2× has a priority of 8. Ties share a rank. The rating applies to one answer. A model’s weight applies across all its replies to this question. Choose a ranked response to find the original. Clearing **Include** takes it out of the ranking and future drafts. The board never picks a winner or calls a model for you.
3. Select text in an answer and use its book icon, or choose **Add claim**. State one point to check. Link an exact passage of up to 500 characters from each relevant response. Choose **Supports**, **Challenges**, **Unclear** or **Quoted only**. Aether checks that the quoted words occur in that reply.
4. Leave **Your source check** at **Unverified** until you have checked a source yourself. Suggested HTTPS references come from the replies and can be wrong. Aether never opens them. Enter a document or URL and the relevant quotation before recording support, a contradiction or an inconclusive result. Editing the claim or reference resets that check.
5. Choose **Save claim**. **Linked passages** shows the source and the supporting or conflicting quotations. Choose a response number to highlight the words in the original. **Review claim** lets you change or remove a claim. You can track up to 24 per question.

The board counts only the **latest included reply per model** for each claim. A new unclassified reply leaves that model unmarked until you review it. Earlier quotations stay available. Weighted totals show how much priority you gave each side. Any support and opposition is a disagreement, even if one answer has far more weight. Consensus needs at least two models and everyone on the same side. Agreement alone never changes an unverified claim.

![Committee comparing two weighted replies and a disputed claim using sample data](screenshots/committee-review.png)

## Run a debate

1. Choose **Reveal models** if needed. Use **Include** to choose the source replies, then **Debate**. Choose the participating models separately. Assign a Critic, Advocate, Mediator or Evidence reviewer and set individual effort where supported.
2. Edit the shared context and instructions. **Use latest pass** limits context to replies from the most recent included pass. **Use edited answer** switches to your draft. **Preview review summary** shows which ratings, positions, source references and quotations could be shared. Only **Add review summary** appends these to the editable draft. Private feedback is always excluded. Remove sensitive information before approving.
3. Review the [cost estimate](committee-budget.md) and expand **Exact prompts by model**. Choose **Review debate pass**. Confirm any budget reservation, local scheduling and cloud prompt review. Each selected model gets one request with its role and the shared material. A one-send edit or redaction changes only the reviewed cloud copy. Review future prompts separately.
4. Read the new responses, update the claim positions and choose **Debate again** if another pass would help. Up to three debate passes are available per question, each with its own selection and approval. No pass starts automatically. **Second round** remains an alternative first follow-up with Researcher, Skeptic, Editor and Planner roles.

## Decide what to keep

- **Choose** copies one answer into the editable final draft and reveals identities. **Reveal models** shows names without choosing a winner.
- Check the answers to use. **Agreements & differences** asks a selected model to compare at least two included responses. Shared claims still need independent verification.
- Review and debate roles are text instructions. They grant no browsing, code execution or device access.
- **Combine & refine** sends the reviewed excerpts to one selected model. Read its proposal and edit the result. A cloud reviewer or synthesizer can see a local answer if you include it. These calls draw from the same round budget.
- Copy your final text, open it as a chat or email draft, or review a new Obsidian file. The handoff alone never sends a message.

**New round** clears the question, answers, ratings, private feedback, weights and claim records. Closing the app or clearing the session also removes these. Saved groups, exported notes and rules you explicitly saved persist. Use **Usage** to inspect the session’s requests and estimated costs.

For repeatable checks in a development checkout, run `python -m tests.committee_smoke`, `python -m tests.committee_memory_smoke`, `python -m tests.committee_rounds_smoke`, `python -m tests.committee_budget_smoke` and `python -m tests.committee_review_smoke`. They use simulated providers.

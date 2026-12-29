# Aether

Aether is a privacy-first desktop AI assistant combining local and cloud models, multi-agent collaboration, creative generation, market research and personal productivity in one customizable workspace.

Aether opens its own window and runs chat and still image generation on your computer with separately downloaded models. You can also choose a cloud API per request. External access starts off.

![Assistant in local-only mode](docs/screenshots/assistant.png)

See the [changelog](CHANGELOG.md) for new features, changes, fixes and known issues.

## Choose a download

**Base** includes Assistant, Model library, Create studio, Committee, Agents, Inbox, Obsidian, Market desk, Usage, Appearance, Custom instructions and privacy controls.

<!-- full:start -->
**Full** adds [Today and Calendar](docs/planner.md), habits, focus, [nutrition and water](docs/nutrition.md), [English nutrition label scanning](docs/label-parsing.md), [meal planning](docs/meals.md), [workouts](docs/workouts.md), [activity and recovery](docs/insights.md) and a [journal](docs/journal.md). Full opens on Today. Choose **Assistant** in the rail for the AI workspace.

![Today with sample activities, meals and hydration](docs/screenshots/full-today.png)

Optional iOS and Android companion source projects in the Full source ZIP can export selected Apple Health and Health Connect records. Review and import the resulting CSV files in **Insights → Sources**. This is a manual transfer, without direct watch pairing or continuous health sync.

The repository builds Full by default. Use `python scripts/export.py` in a Git checkout to produce separate Base and Full source ZIPs from the current commit. The Base export omits the planner modules, database code, OCR assets and phone projects.
<!-- full:end -->

**Desktop archive** — verify the [checksum](docs/build.md#check-an-archive-before-use), then extract the whole archive to a private local folder. On Linux x86-64, run `./Aether/Aether` inside the extracted directory. After obtaining your models, use `./Aether-Isolated` for a private Linux network. Keep the adjacent folders and symlinks intact. A packaged app needs no separate Python install or web browser.

**Source ZIP** — extract it and build on the target OS using a trusted 64-bit Python 3.12 installation. The commands download pinned Python packages and engine archives. See [Build and run](docs/build.md) for a source launch or offline build.

| Platform | Build command | Inside `dist/Aether-desktop` |
| --- | --- | --- |
| Windows x64 | `py -3.12 scripts\build.py --bootstrap --fetch-engines` | `Aether\Aether.exe` |
| Apple silicon, macOS 14+ for Base or 15+ for Full | `python3.12 scripts/build.py --bootstrap --fetch-engines` | `Aether.app` |
| Linux x86-64 | `python3.12 scripts/build.py --bootstrap --fetch-engines` | `./Aether/Aether` |

The prebuilt Linux preview targets recent distributions with glibc 2.39 or later. The bundled Apple silicon image engine needs macOS 26 or later. Windows and macOS are source build targets pending native verification. This preview is unsigned. Keep operating system protections enabled.

## Try a local model

1. Open **Model library → Hardware**. Check available memory, disk and detected accelerators. The [fit estimates](docs/models.md) work offline.
2. In **Browse**, choose **Qwen 2.5 · 0.5B → View files**. Approve the Hugging Face lookup and review the publisher and license. Keep **Cloud APIs** off.
3. Download a single `q4_k_m.gguf` variant, about 469 MiB for this starter. Aether checks the revision, format, byte count and SHA-256. Larger models generally need more resources. A successful short test cannot guarantee long-context performance or accurate answers.
4. Disable **Model downloads** under **Privacy & keys**, or quit and relaunch [in isolation](docs/isolation.md). Under **Installed** choose **Start & test**. After a successful test, open **Assistant** and type your message. Press Enter to send or Shift+Enter for a new line.

Model files are separate downloads with their own terms. You can [move a verified library to a disconnected computer](docs/models.md#move-a-library-to-a-disconnected-computer).

## Connect your notes

Open **Obsidian → Explore example graph** without choosing a folder, or connect a trusted Markdown vault. Choose **Graph** to browse the entire index, direct connections or two hops from a note. Click a node to read it. Select the source, choose **Link notes** and choose the destination. Review the wiki link and backup before confirming. [The vault guide](docs/vault.md) covers limits, file changes and restoring a backup.

![A local graph with a selected note and its links](docs/screenshots/obsidian-graph.png)

Choose up to six notes to ask a question. The crystal control in Assistant and **Obsidian note** in Committee, Agents and Inbox add a reviewed excerpt to an unsent draft. Aether keeps the index in memory until you disconnect, clear the session or quit.

## Choose how the AI responds

Open **[Custom instructions](docs/instructions.md)** once. Choose **Professional** and **No emojis** or write your own rules. After saving, every eligible text request gets your style automatically. Switch off **Apply to cloud models too** for local-only preferences.

For cloud use, enable **Cloud APIs** under **Privacy & keys** and enter your own session key. Use **Refresh from provider** or add a documented API model ID. [Reasoning effort](docs/cloud-models.md) appears where the selected model supports it. Provider access and billing are separate from consumer subscriptions. Review prompts and destinations before approving a request. Market research also offers a one-round approval for future evidence and AI handoffs.

| Tool | How to use it |
| --- | --- |
| Assistant | Choose one model or compare replies. Local options include managed GGUF chat, Ollama and LM Studio. Cloud options include OpenAI, Anthropic Claude and Google Gemini. |
| [Committee](docs/committee.md) | Select downloads and connected cloud models. Review local memory requirements, run together or consecutively, compare blindly, assign second-round roles, choose an answer or combine responses. [Budget controls](docs/committee-budget.md) use your rates. |
| [Agents](docs/agents.md) | Set roles, connect them on a map or canvas and review each text handoff. |
| [Inbox](docs/inbox.md) | Connect Gmail, Outlook, Slack, Discord, WhatsApp Business or SMS through supported accounts. Recent messages refresh on a schedule while Aether is open. Choose **Refine my draft** or **Generate reply** with approved context. The hub is read-only. Send the result yourself in the original service. |
| [Market desk](docs/market.md) | Ask a question, approve the feeds and model assignments and let six roles collect and discuss the evidence. Follow up with the team or one role. Track hypothetical trades without a wallet or real orders. |
| [Usage](docs/usage.md) | Inspect session activity, token estimates, optional provider costs and current machine resources. |
| Appearance | Use dark, light, transparent or semi-transparent mode. Pick an accent and background or choose a local image. Desktop transparency depends on the OS compositor. |

## Ask the research team

Try “Compare BTC, ETH and SOL. Where is hourly volume unusual?” **Review research** proposes a plan on your device. Pick one model for all six roles or assign each manually. Upon approval, Aether gathers public prices, optional news and sentiment and runs the discussion in order. No file is required. Each follow-up gets a separate approval. **Practice data** works offline with local models.

![Market research question and six roles](docs/screenshots/market-research.png)

**Market information produced by AI may be inaccurate and cannot be taken as financial advice.** Synthetic examples are fictional. Paper simulations cannot predict real returns.

## Create media

In **Create studio → Image**, choose **On-device image** and a full downloaded Stable Diffusion checkpoint. A starter is `v1-5-pruned-emaonly.safetensors`, about 4 GiB. Enter a description, review the settings and confirm the render. CPU generation can take several minutes. Save a result before closing the app. **Reuse settings** brings the local prompt and seed back into the editor.

![Image produced during a local network-isolated test](docs/screenshots/studio.png)

The [generation guide](docs/generation.md) covers local speech, optional ComfyUI image, short video and sound workflows, and provider-dependent cloud images, speech and video. Aether never substitutes a paid API for a local engine.

## Privacy and release status

The four network permissions for cloud AI, model downloads, Inbox and market feeds are independent. **Lock for session** or `--offline` keeps them off until exit. For OS-enforced network isolation use the [Linux isolated launcher, Windows Sandbox profile or disconnected VM instructions](docs/isolation.md). Separately operated local services, plugins and sync programs can use their own network connections.

[Security and privacy](SECURITY.md) lists data that survives a session, including unencrypted settings. Read the [verification notes](docs/verification.md) before relying on a build. Review [dependency notices](THIRD_PARTY.md) and [source and release packaging](docs/build.md) before distribution. No project-wide license has been chosen for the original application code.

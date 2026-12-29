# Security and privacy

Aether is an unsigned desktop preview for one trusted user on a trusted computer. It has no telemetry, advertising, extension store, automatic cloud fallback or remote UI listener. It has not had an independent security audit. Keep the OS, Qt, Python and inference engines patched. For sensitive data use an encrypted device, a separate OS account and a disconnected virtual machine.

## Connections

All four switches in **Privacy & keys** start off at every launch. **Lock for session** and `--offline` keep them off until exit. The [isolation guide](docs/isolation.md) explains how to enforce a network boundary outside Aether. Aether cannot prevent other software, including local AI services, from using its own connections.

![The four independent permissions](docs/screenshots/privacy.png)

| Permission | What can leave the computer after approval |
| --- | --- |
| Cloud APIs | A session key to its own provider. Model list requests are separate from generation. Generation sends the selected prompt, model and settings to fixed provider APIs. Approved text may include global instructions, pasted content, extracts from notes, messages, calendar details or another model’s response. |
| Model downloads | A repository, revision and filename to Hugging Face and its permitted delivery hosts. Downloads can use the system proxy. Hardware readings stay local. |
| Inbox connections | Read-only requests to the chosen account or channel. A connected source can refresh in other tabs while the app is open. [Inbox](docs/inbox.md) has no send, delete or mark-as-read API. The provider sees its connection credentials. |
| Market data | Approved USD pairs and candle intervals to Coinbase Exchange, optionally a broad sentiment request to Alternative.me and a public headline feed request to CoinDesk. The optional HTTP CONNECT proxy can see destination names. A prompt is never part of a feed request. Public data services can see connection metadata such as IP addresses. |

**Model approvals.** Check the actual recipients. The normal cloud confirmation shows the complete request and destination. For [Market research](docs/market.md), you can instead explicitly approve one listed group of sequential calls with future data and bounded handoffs. Some text will be generated after that approval. Review each cloud prompt individually if you need to inspect every excerpt first. In a mixed round a local model's answer may reach a cloud provider. Each follow-up needs fresh approval. No automatic fallback or broker access is available.

Cloud providers can retain content and charge for requests. Cancellation cannot recall a sent request. Model output, uploaded content, news and incoming messages are untrusted text. They can give misleading instructions. Review suggestions before using them. Aether never grants an AI a shell, browser or trading account. AI-generated market information cannot be taken as financial advice.

## Local trust boundaries

- **Desktop** uses an off-the-record Qt WebEngine profile and a private URL scheme. The request interceptor limits navigation and asset access. Aether restricts scripts and network resources with a content security policy and renders model output as text. Keep the Chromium sandbox enabled.
- **Model files** can trigger complex native parsers. Choose trusted publishers. Downloads require an expected revision, byte count and SHA-256. Aether checks supported formats and rehashes managed chat and direct image weights before launch. Matching metadata cannot establish that the publisher or weights are trustworthy. Keep the library and executable directories private and use one running Aether instance per library.
- **Local AI services** receive prompts on IPv4 loopback. Managed llama.cpp uses port 8086, with temporary workers on 8087–8092. Workers have random per-run credentials. Verify the processes on Ollama 11434, LM Studio 1234 and ComfyUI 8188 before use. These are independently operated services. A loopback address does not guarantee offline inference.
- **Obsidian** connects only to a chosen vault or notes folder. Explicit exports write a file. Adding an existing-note link requires a reviewed preview and creates a hidden backup beside the source. Concurrent editors and sync clients can still change, upload or delete files. See [linking and recovery](docs/vault.md). Use private local drives outside cloud-synchronized folders.

## What survives a session

The normal profile lives in `~/.aether` under the current user's home folder. Both editions use the same profile. **The following data is unencrypted** and survives **Clear session**.

| File or folder | Contents |
| --- | --- |
| `appearance.json` | Saved theme, colors and optional processed background image |
| `instructions.json` | Saved global instructions and where they apply |
| `committees.json` | Saved model groups and their configuration |
| `paper-journal.json` | Saved paper simulations, including notes |
| `models/` or the folder passed with `--models` | Downloaded weights, verification metadata and the ComfyUI paths file |

<!-- full:start -->
Full also stores planner entries, health data, goals, imported activity, workouts, recipes and journal content in `planner.sqlite3`. Database side files can exist while in use. Back up this directory with Aether closed. Removing a database row does not guarantee physical erasure. Nutrition OCR works locally. The language pack is bundled and verified before recognition. Review all food and health estimates. Optional companion export files on phones or computers remain wherever you save them.
<!-- full:end -->

Saved images, reports, notes, backups and clipboard copies also remain. To remove saved data, use the matching delete controls or close Aether and privately back up the profile before removing any unwanted files. Removing the program itself leaves these files intact. Never publish the profile or include it in a bug report.

**Session data** includes keys, linked accounts, chats, usage counters, research discussions, unsaved drafts and the note index. Aether does not write provider keys into its settings or return them in state responses. After approximately 30 minutes without keyboard, pointer or wheel input, Aether revokes external permissions, cancels associated work and forgets credentials. The UI sends an empty activity signal, without the key value or pointer coordinates. Polling does not extend the timer. Already loaded messages and drafts remain accessible until cleared.

**Clear session** requests cancellation, stops managed local chat, forgets keys and connections, disconnects the vault and clears session content. Quit before handing the machine to another user. Neither action securely erases memory, swap, crash records or external provider logs.

Local chat startup briefly uses a credential file. Image generation uses private temporary input and output files. Speech synthesis can create a temporary WAV. Normal cleanup and handled cancellation remove temporary files. An abrupt exit can leave copies. ComfyUI and external services may keep independent outputs, metadata, prompts and logs.

## Reporting a problem

Report concerns privately to the repository owner. Include the release version, OS and a minimal example with invented data. Do not include personal paths, private vaults, health records, keys or tokens. Revoke a potentially exposed key at its provider. Repository owners should enable private vulnerability reporting before wider distribution.

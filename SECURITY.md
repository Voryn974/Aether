# Security and privacy

Aether is a desktop preview for one trusted user on a trusted computer. **All four external permissions start off at every launch.** You can use the desktop without an account. Aether has no telemetry, advertising, automatic cloud fallback or remote UI listener.

[Verify your installation](docs/install.md#verify-the-download) and keep system protections enabled. From 0.3.1, [GitHub attestations](docs/attestations.md) cover each named download. Windows Setup lacks a publisher signature. The Mac app is signed locally and lacks Apple notarization. This preview has had no independent security audit. Keep the OS, Qt, Python and inference engines updated. For sensitive material, use an encrypted device, a separate OS account and an isolated environment.

## Connections

**Privacy & keys → Lock for session** or starting with `--offline` keeps external permissions off until you quit. These controls apply to Aether. **Local services and sync tools can still use their own network connections.** See [network isolation](docs/isolation.md) for an operating-system boundary.

![The four independent permissions](docs/screenshots/privacy.png)

| Permission | What you authorize |
| --- | --- |
| Cloud APIs | [Refreshing a model list](docs/cloud-models.md) sends your key to that provider. Generation sends the selected model, prompt, settings and any earlier messages you approved to the chosen OpenAI, Anthropic or Google API. Each provider sees only its own API key. |
| Model downloads | Browsing the built-in catalog stays local. An exact repository lookup sends its name to Hugging Face. A public **LoRA keyword search** shows the term for approval and sends it to Hugging Face. Keep private details out of searches. File transfers identify the repository, revision and filename and can use approved delivery hosts and the system proxy. Hardware readings stay local. |
| Inbox connections | The [connected service](docs/inbox-connections.md) receives its credentials and read-only requests for the chosen account or channel. Scheduled refresh can continue in other tabs. Inbox cannot send, delete or mark messages read. Sending text to a cloud AI for drafting requires separate approval. |
| Market data | Coinbase Exchange receives approved USD pairs, intervals and time ranges. Optional requests fetch a broad sentiment index from Alternative.me and headlines from CoinDesk. Feed requests exclude your question. The optional [research proxy](docs/market-data.md#connections) can see destination names. |

**Aether updates** are separate from these permissions. Aether asks GitHub about new versions only when you choose **Check now**, or once a day if you turn that on. **Lock for session**, `--offline` and `--isolated` block it. Downloads need your approval and a valid signature from the release key. See [updates](docs/updates.md) for what GitHub can see and how a file is verified.

External services can observe your IP address and request timing. Some actions offer to enable a permission for the session. Check the switches afterward. Search results and repository lookups authorize no transfer of weights. Review the exact file or [set of files](docs/models.md) before downloading. Stopping a set leaves completed files installed. Interrupted downloads can leave a partial file and a descriptor in the model library’s `.downloads/` folder. These identify the repository, revision and file. Aether needs approval to check the revision and request the remaining bytes. Use **Installed → Discard** to remove a partial file locally. Clearing a session leaves these files in place.

### Review AI requests

[Privacy & keys](docs/privacy.md) includes per-feature cloud controls, an editable prompt review with optional suggestions to hide common private details and a session monitor of recent external HTTP attempts. The monitor shows destinations and feature names, and omits full URLs, private identifiers, request contents and keys. Suggestions can miss sensitive information. Check every listed recipient and prompt before approving. One comparison can send several billable requests. Assistant text attachments require a local-only selection. Conversation history stays local unless you turn on [Cloud context](docs/privacy.md#earlier-messages-in-assistant) for a chat. The review then shows every earlier message that will be sent. An approved cloud prompt can contain pasted text, note excerpts, messages or a local model’s output.

Enabled [custom instructions](docs/instructions.md) apply to cloud chat by default. Turn off **Apply to cloud models too** to keep them local. Creative prompts have a separate opt-in. Never put secrets in prompts, searches or instructions.

[Market research](docs/market.md) lets you approve one round of up to six calls, including future observations and excerpts generated during the round. Select **Show the exact prompt before each cloud call** for individual review. Follow-ups require fresh approval. AI-generated market information may be inaccurate and cannot be taken as financial advice. Aether has no broker, wallet or order access.

Treat model output, notes, headlines and messages as untrusted text. Review any suggested action independently. Agents have no shell or browser access. Cancellation cannot retract a sent request or prevent all charges and retention.

## Local trust boundaries

- **Desktop** uses an off-the-record Qt WebEngine profile, a private URL scheme, a content security policy and restricted navigation. Keep the Chromium sandbox enabled.
- **Model library** checks supported formats, size and SHA-256 for downloads. It rechecks managed GGUFs and direct image checkpoints before loading. A local checkpoint import records a checksum of the copy. Imported LoRAs and VAEs have no independent publisher checksum. Hashes and family checks cannot guarantee model safety. Use trusted files, keep the library and executable directories private and run one Aether instance per library.
- **Obsidian** indexes a chosen Markdown folder in memory. Explicit exports create files. Adding a reviewed link creates a hidden backup beside the source note. Sync clients can copy both. See [vault privacy and recovery](docs/vault.md).

### Local services and isolation

Local HTTP requests use `127.0.0.1`. Verify the actual service on each port before sharing text or images. A local address alone cannot authenticate the server or restrict its internet access.

| Service | Port and scope |
| --- | --- |
| Managed llama.cpp | `8086` for chat and `8087–8092` for temporary workers. Each launched server uses a random bearer key. |
| Ollama and LM Studio | `11434` and `1234` respectively. Check the server’s model, logging and cloud settings. |
| ComfyUI | **Standard** uses `8188` by default. **Desktop** uses `8000` when selected. Scans, generation and training use the chosen service without a silent switch to another port. |

On supported Linux hosts, `--isolated` gives Aether and its children private loopback networking. They cannot reach the host’s IP services. Local files and filesystem-based Unix sockets can remain accessible. Add `--isolated-comfy` with a trusted installation for a private Standard server on `8188`. Desktop on `8000` is unavailable there.

The Windows Sandbox profile disables guest networking. For macOS or stricter separation, use a disconnected VM. [Check the setup and limits](docs/isolation.md) before relying on isolation.

### Studio images and LoRA training

- **Starting images** are flattened locally and stripped of embedded metadata. Visible content can still identify people or places. Aether holds one prepared image in memory until you replace or remove it, lock or clear the session, or quit. Cloud image generation uses the reviewed text prompt, including expanded wildcard choices, and excludes the starting image.
- **On-device image** uses a private temporary folder for prompts, inputs, selected components and the output. Normal cleanup removes these copies. The original file stays in place.
- **ComfyUI** scans and compatibility checks can request model names and metadata before you approve a render. Review the destination, prompt, workflow and iterations. Each image-to-image iteration uploads a cleaned PNG to that local service. **ComfyUI keeps each copy in its input folder**, even if a later step fails. It also manages its own outputs, history, logs and queue. Use a trusted [server configuration](docs/generation.md) with custom nodes, API nodes and output metadata disabled.
- **[LoRA training](docs/training.md)** uses the selected local ComfyUI service. A scan lists supported nodes, checkpoints and input folders. After approval, Aether sends the folder name, checkpoint, caption, adapter prefix and settings. ComfyUI reads every supported image in that folder at execution time. Use a dedicated, unchanged dataset you have permission to use. Trained weights can memorize private details. Importing the result copies it into Aether’s library and leaves the original in ComfyUI.

Stopping a ComfyUI render in Aether stops monitoring. Training cancellation requests removal of that pending job only. **Check ComfyUI’s queue to stop a running job.** Clearing Aether leaves the server’s files and history intact.

## What survives a session

Both editions share `~/.aether` under the current user’s home folder (`%USERPROFILE%\.aether` on Windows). **The Standard workspace stores these files unencrypted.** They survive **Clear session**, and uninstalling keeps them unless you [choose to delete them](docs/uninstall.md).

| File or folder | Contents |
| --- | --- |
| `appearance.json` | Saved theme, colors and optional processed background |
| `instructions.json` | Saved custom instructions and where they apply |
| `committees.json` | Saved model groups and configuration |
| `paper-journal.json` | Saved paper simulations and notes |
| `cloud-keys.json` | Whether to keep provider keys in the OS credential store, once you change the switch. It never contains a key |
| `updates.json` and `updates/` | Whether to check for updates daily, the time of the last check and any downloaded installer |
| `models/` or the folder passed with `--models` | Downloaded and imported weights, verification metadata, `aether_paths.yaml` containing the library path and `chat-limits.json` with the context and answer length chosen for each model |

<!-- full:start -->
Full also stores planner entries, health data, goals, imported activity, workouts, recipes and journal content in `planner.sqlite3`. Database side files can exist while in use. Nutrition label recognition runs locally. Review estimates before saving or including health information in an AI request. Companion exports remain wherever you save them.
<!-- full:end -->

[Protected profiles](docs/profiles.md) use password-based encryption for their own saved documents in `~/.aether/profiles`. File names, labels and sizes remain visible. Only explicitly enabled history stores completed Assistant turns. A profile backup covers saved records inside that profile. It excludes keys and shared models. Creating a profile leaves all Standard files unchanged. Use the OS screen lock and keep copies and exports private. Full-disk encryption also protects swap and other local files.

**Transfers** are separate copies. Keep the password for a `.aetherproject` file or the phone key for a `.aetherhealth` file separate from the file. Anyone with both can read the export. Only open files from a trusted source, review each record and confirm the destination before saving. Aether skips matching records and leaves conflicts for you to decide. In Standard, imported health records are stored in the local planner database without encryption. Use a protected profile to keep them encrypted on disk. Closing a review does not remove copies from your phone, computer or file sharing service.

**Session memory** includes provider keys, Inbox credentials, messages, chats, drafts, usage counters, Studio previews and the note index. Aether omits key values from its settings and state responses. After about 30 minutes without a key press, pointer press or scroll in the app, external permissions expire. Background polling does not extend them. Expiration disconnects Inbox, forgets credentials and requests cancellation of external work. Loaded messages, drafts and local work can remain visible. In Full, the length and end time (or time left) of a focus timer stay in memory through a profile lock or workspace switch so the timer can resume. The desktop returns them only to the same workspace once it is open, never writes them to disk and drops them when Aether closes.

**Saved provider keys** are separate. With **Keep keys on this device** on, which is the default, adding a key also saves it in Windows Credential Manager, macOS Keychain or Linux Secret Service, scoped to the current profile and provider. Access depends on your OS account, and other software running under it may be able to read the key. Aether reads saved keys only after you turn on Cloud APIs or load one yourself, never on startup. It never writes a key to its own files, a profile backup or an export. Turn the switch off to use keys for one session only. A saved key outlasts inactivity, profile locks and session clearing. Delete it in **Privacy & keys** before discarding the profile. Revoke it separately with the provider if needed.

**Clear session** requests cancellation, stops managed local chat, forgets in-memory keys and connections, disconnects the vault and clears session content. Quit before handing over the computer. Neither action securely erases memory, swap, crash records or provider logs. Local chat startup briefly creates a key file. Speech synthesis can create a temporary WAV. A forced shutdown may leave temporary files.

Back up the profile privately with Aether closed before removing files. Check separately saved images, wildcard lists, reports, vault backups, clipboard history, model folders and other applications’ storage. Keep sensitive files outside synced directories.

## Reporting a problem

Report concerns privately to the repository owner. Include the version, OS and a minimal example with invented data. Omit personal paths, private vaults, health records, keys and tokens. Never publish your profile or include it in a report. Revoke any exposed credentials at the provider.

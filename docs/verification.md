# Aether release verification

## 1.0.0 candidate

**v1.0.0-rc.1** is the published prerelease. The stable version is **0.7.0**. The release branch is testing **RC2**. Use the [installation guide](install.md) and the SHA-256 list from the same tag as your download.

### Published RC1 · 2026-12-30

The tag points to `149dcfd`. All six jobs in **Desktop builds #32** passed. **Stage verified installers #9** produced a GitHub attestation covering eight desktop packages, both edition ZIPs, the changelog and checksum list. Each public download matched the signed SHA-256 and byte count. The source archives excluded developer tests.

| Clean Linux export | Python passed | JavaScript passed | Qt desktop passed |
| --- | ---: | ---: | ---: |
| Base | 558 | 137 | 44 |
| Full | 631 | 160 | 54 |

Both editions passed separate Linux namespace and Windows drive tests. Two planner cases ran only in Full. Each edition restored five historical backups. On GitHub’s Intel Mac, Apple’s icon service stalled during foreground activation. Each copied app opened without taking focus. Both Windows installers passed Setup, launch, reinstall and removal. Both Linux package formats matched and started offline and isolated.

During RC1 review, dpkg installed each published 0.7.0 package in a temporary root, upgraded it to RC1, reinstalled it and removed it. Both editions reopened after a clean reinstall of 0.7.0. This used synthetic profiles. The [data recovery test](build.md#rehearse-a-release) exercises the contents of older backups separately.

### Initial candidate checks · 2026-12-29

These results apply to commit `9695a7f`, before the prerelease packaging and documentation updates. All six jobs in GitHub Actions **Desktop builds #31** passed. The Full Mac job passed on retry after a dependency download timed out.

| Platform | What the initial candidate passed |
| --- | --- |
| Windows x64 | Setup installed each edition, launched it, repeated the installation and launch, then uninstalled it. |
| macOS universal2 | The Intel runner verified both architectures and the ad-hoc signatures, then mounted each DMG and launched a copy. Apple’s icon service stalled during foreground activation. Both editions started with an unfocused window. |
| Linux x86-64 | Both editions opened through X11. The Debian and portable packages matched on file contents, links and executable flags. Each extracted copy started in both offline and isolated modes. |

<!-- full:start -->
Full’s companion checks also passed Android compilation, protected export tests with synthetic data and an unsigned iOS Simulator build.
<!-- full:end -->

The [clean export checks](build.md#rehearse-a-release) ran on Linux with Python 3.12.14, Node 24.22.3 and offscreen Qt. The developer tests ran in temporary copies. The installers and source downloads excluded test cases.

| Edition | Python passed | JavaScript passed | Qt desktop passed |
| --- | ---: | ---: | ---: |
| Base | 554 | 137 | 44 |
| Full | 627 | 160 | 54 |

Python totals exclude four skips in Base and two in Full. The Linux network isolation and Windows drive checks passed separately. The other two Base skips cover Full’s planner.

Both editions passed an upgrade rehearsal with temporary workspaces from 0.3.1, 0.4.0, 0.5.0, 0.6.0 and 0.7.0. Each edition checked and restored five backups and reopened a separate pre-upgrade copy after an edit. Linux accessibility checks confirmed keyboard focus changes. Screen reader speech, upgrades of installed apps and [other device checks](#remaining-platform-checks) remain open.

### Verifying the prerelease

For the tagged revision, check the six native jobs against the tag’s commit and review the [staged downloads](build.md#stage-a-github-release). Verify the installers, source archives, changelog and checksum list against the [GitHub attestations](attestations.md) for that revision.

## 0.7.0 verification history

The edition checks ran on Debian 13 x86-64 with a 16 GiB memory limit, Python 3.12, Node 24 and Qt’s offscreen renderer. Native packages use separate Windows, Intel Mac and Linux runners. Run the [verification commands](build.md#verification) from a developer checkout to repeat the offline checks. You do not need a subscription or account data.

## Checks by edition

| Source package | Python checks passed | JavaScript checks passed | Desktop suites |
| --- | ---: | ---: | ---: |
| Base | 545 | 136 | 44 |
| Full | 617 | 159 | 54 |

These counts describe the release candidate built from the 0.7.0 source. Later development checks may add more tests. Each source ZIP was checked for excluded files before extracting it. The matching developer tests were copied into separate working directories after extraction. Neither the desktop packages nor the named source ZIPs include these test cases.

Python counts exclude a Windows-only drive test skipped on Linux and one planner test that runs only in Full. The Windows build runs that check separately. The Linux tests include a real network isolation check. Both packages have overlapping coverage. The desktop tests drive the actual Qt interface, mainly with temporary profiles, synthetic examples and simulated service responses. The JavaScript counts refer to individual test cases.

## Checks added for 0.7.0

- Paused a session reset during navigation to Agents, Projects and Studio. Verified that only the last destination opened. Replayed a rejected clear and a partial runtime shutdown to check that an unsent draft stays with a surviving project and that removed Standard projects disappear. Delayed model responses could not enable a stopped runtime.
- Delayed the local device scan while refreshing Hardware and completing a checkpoint import. Checked dismissal, immediate retries, late errors and keyboard focus. The test uses simulated hardware and requires approval before each render.
- At 720 × 580, edited a personal Activity note with the keyboard, filtered the agent out and refreshed the list during Save and Escape. Checked that focus remained visible at 1× and at 1.5× with 18 px minimum text. The offscreen test simulated a roster refresh without running a model.
- Rehearsed Linux package upgrades from 0.5 to 0.6 with both public Debian packages in separate temporary roots. Checked paths, links, contents and removal while keeping a synthetic profile. This used unprivileged ownership mapping and did not configure system dependencies.

- Used a narrow Base window to move an agent excerpt through a project, an encrypted file and a one-message reference. The private Activity note stayed out of the project. Saving, retrying or canceling left unrelated drafts and references intact.
- Confirmed that an approved chat move survives a delayed write and a profile restart. During a move, manual and spoken sends wait. Moving away and back or changing references during a simulated cloud approval canceled the pending request without losing the draft.
- Created synthetic profiles in both editions, upgraded directly and through successive 0.3.1, 0.4, 0.5, 0.6 and 0.7 development revisions, changed passwords and restored eight older backups on Linux. The Full planner survived edits from Base. A private paper journal survived recovery and stayed out of project transfers.
- Checked duplicate, conflict, expiry and history decisions for encrypted project transfers. Kept deadline checks in force while a slow write deferred routine cleanup.
- Tested the Android companion against API 34 and imported Java exports. Ran the portable Swift data checks and imported sample Swift data in a test envelope on Linux. Tested entering the transfer key before and after choosing the file. Verified that a canceled or late preview cannot replace a newer review.
- Used Linux AT-SPI on a separate virtual display to check nine focus positions in Agents and Projects, including note editing and focus returning to a moved draft. This check reads names and focus state. It does not listen to spoken feedback.

## Checks added for 0.6.0

- Ran a Committee with seven assigned members and held four synthetic workers open. Stopping the run kept the three waiting members from starting. Rechecked the local memory warning, consecutive option and model weights.
- Traced selected quotations back to the original member replies. Checked saved claims for conflicting votes, model changes, edited answers and private feedback. Exercised three review passes and confirmed that cost limits still apply.
- In Full, previewed 21 meals, edited individual portions, subtracted pantry items, logged a planned meal outside the displayed week and checked the results in Calendar. A newer edit blocks stale approvals and undo.
- Compared offline and AI briefings in Full, including an opt-in check for calendar titles. Verified compact layouts, overlap suggestions, consecutive training periods and missing recovery days.
- Restored both editions from earlier profile backups and checked that the backup dialog names saved prompt text and Full planner data.
- Checked that the desktop build copies only the published guide pages and figures. Tested exclusions for private settings, transfers and planner database files.

## Checks added for 0.5.0

- Reopened temporary profiles through 0.3.1, 0.4 and 0.5, with direct and incremental upgrades. Checked password changes, older backups, chat labels and Full records after a settings change in Base. Copying Standard data into a new profile includes planner records only when created in Full.
- Reviewed hardware recommendations, missing model components, duplicate files, storage calculations and a fixed chat benchmark. A changed dependency blocked a removal until reviewed again.
- Exercised image edits, canvas extension, pose guides, adapter timing, local batch ordering, pause, interruption and retry. Checked gallery capacity, favorites, side-by-side and wipe comparisons, clearing the session and protected presets. Renderer fixtures model the ComfyUI interfaces. Individual plugins and model combinations need their own checks.
- Paused a planner refresh after a save to verify the next draft sees the right day. Replayed a fast native pointer release on the Agents canvas and checked that the card moved without opening its editor.
- Delayed cloud approvals and model scans to check cancellation, project moves, changing providers and leaving the current tool. Inspected keyboard focus through a compact sidebar, zoomed Agents, the model picker and project editors. These checks do not establish how a native screen reader announces the controls.
- Used in-memory HTTP responses to simulate DNS failures, truncated engine downloads and changed files. Confirmed bounded retries and that certificate and checksum failures do not create a cache entry.

## Checks added for 0.4.0

- Created, locked and restored a temporary protected profile. Tested wrong passwords, inactivity lock, pruning saved replies, rollback, stale responses and isolation between profiles. Verified the Standard workspace stayed separate.
- Created projects and moved conversations with unsent drafts. Reopened a protected chat after a backup restore. Confirmed memory and snapshots require explicit selection, and spoken messages cannot pick up pending project references.
- Ran simultaneous agent roles with synthetic replies. Verified status, cancellation, note privacy, cloud edits, delayed approvals, switching workspaces and returning to a draft from Activity.
- Exercised cloud blocking, edited requests, suggested redactions, request history and credential-store failures. Mock OS records remained separate for Standard, two protected profiles and a restored copy. No real account or key was used.
- Checked theme previews, undo, transfer and contrast. Tested search scopes, the floating workspace, local voice with synthetic audio, and reviewed text transfers between tools.

The following sections include previous installation and inference checks. Earlier results do not establish that a new version has passed them. Consult the [published release](../CHANGELOG.md) for the matching changes.

## Previous release verification

For 0.6.0, all 11 named downloads matched their checksums and GitHub build attestations. Both editions passed Windows, Linux and hosted Intel Mac package checks. The Linux downloads launched offline and in isolated mode. The hosted Mac verification included an unfocused startup after documented IconServices stalls. Both GitHub source archives and the two edition ZIPs excluded developer tests.

For 0.5.0, all eleven named public download hashes matched GitHub's signed build record. Both editions started on Windows, Linux and a hosted Intel Mac. Published Linux packages opened in both ordinary and isolated sessions. The two GitHub-generated source archives and both edition ZIPs excluded development tests.

For 0.4.0, all eleven public downloads matched the GitHub-hosted signed statement for the release commit. Both automatic source archives matched the 305-file Full export. The 235-file Base export omitted the optional planner. The real local chat and CPU image checks ran with external networking isolated. Both Linux downloads for each edition passed startup in offline and isolated modes.

For 0.3.1, all eleven public download hashes matched the signed GitHub provenance and the release commit. Both GitHub-generated source archives matched the 252-file Full export. The Base source contains 182 files. Neither edition includes test cases. The published portable and Debian packages each passed the offline and isolated launches for both editions. Both Intel Mac jobs needed the unfocused launch check after the hosted IconServices block.

## Checks added for 0.3.1

- Verified single-model chat, switching models and explicit comparisons through the desktop with synthetic replies. Checked duplicate names across providers, repeat answers, error handling, drafts, the model list and light mode.
- Paused the public Qwen 2.5 0.5B Q4_K_M download at 4 MiB. Opened a fresh library instance, confirmed the pinned revision, resumed the remaining bytes and independently checked the SHA-256 of all 491,400,032 bytes. Desktop transfer checks also cover servers refusing a range and discarding a partial file offline.
- Ran two isolated [local render checks](render-devices.md#check-render-speed) with SD 1.5 on CPU at 256 × 256, seed 42 and two Euler steps. Both produced the same PNG digest. The jobs took 41.08 and 37.92 seconds including checkpoint verification. No physical GPU was available for these checks.
- Tested the release workflow’s checks for a mismatched tag, unapproved revision, altered or missing asset and the [GitHub attestation input](attestations.md). The workflow runs only on manual dispatch.

## Installation checks

| Environment | What the checks cover |
| --- | --- |
| Windows x64 | Verify Sandbox profile creation on a local drive without starting a guest, compile Setup, install to an empty per-user folder, compare staged and installed files, start the desktop with external access locked, reinstall the same version in place, repeat the file comparison and launch, then uninstall and check removal. |
| Intel Mac | Inspect both architectures in the universal desktop, verify ad-hoc signatures, mount the DMG read-only, copy the app, compare the copied files and links and start the copy. The runner’s IconServices process sometimes stalled on focus. The check now retries in the foreground with Qt Fusion on detecting this specific stack. Only a second matching stall allows a visible, unfocused check. These fallbacks only apply to verification. |
| Linux x86-64 | Inspect dynamic library dependencies, open Qt through X11 on a virtual display, extract the Debian package and portable archive, compare files and links and start the extracted applications. No system package installation as root was performed. |
| All | Check for development files, test modules in the Python bundle, private data formats and generative weights. Verify packaging and source checksums. The startup check loads the actual desktop interface with a temporary profile. It cannot test all hardware or third-party services. |

## Application checks

These include hands-on checks performed during development and regression checks against both editions. The table distinguishes local inference from simulated responses.

| Area | What was exercised |
| --- | --- |
| Models | Queried Hugging Face public metadata and verified the files listed below. Tested one local chat model and a pair of models. Hardware labels are estimates. |
| Committee | Ran both Qwen fixtures concurrently and one after the other, verified replies and released temporary workers. Tested memory warnings, mixed-provider consent, groups and synthesis using simulated services. |
| Style preferences | Two actual local chat requests received standing response instructions once per request. The simulated checks cover cloud opt-out and structured outputs. |
| Studio | Rendered Stable Diffusion 1.5 on a network-isolated CPU. Tested prompt-only and starting-image requests with the bundled renderer and a local ComfyUI 0.50.0 service. Checked two LoRAs and a separate VAE, settings reuse, previews and PNG output. |
| Training | Ran a one-step BF16 LoRA exercise with local ComfyUI, imported the resulting adapter and reused it. The FP32 trial did not complete on this host. This confirms that training can export an adapter. It cannot establish the quality of the resulting images. |
| Turbo | Verified publisher metadata and SafeTensors headers for SD Turbo, SDXL Turbo and the three Z-Image Turbo components. Rendered 512 × 512 images with the official SD Turbo and SDXL Turbo checkpoints and an FP16 SD Turbo conversion. See the [offline render checks](#offline-render-checks) for the settings and timings. Checked the Z-Image starter against local ComfyUI node schemas with stand-in files. The UI checks simulate generation responses. |
| Tips and downloads | Navigated both editions, including the model picker and narrow windows. Used native F1 and Escape events in both editions and checked four appearance modes at widths from 720 to 1,840 pixels. Tested file-set selection, cancellation, retry of missing files, exact component routing, local checkpoint import and README consistency. |
| Notes and Inbox | Used synthetic accounts and local fixtures to test refresh, draft generation and refinement. Checked local Markdown indexing, backlinks, graph navigation and reviewed edits. |
| Market desk | After approval, retrieved Coinbase Exchange candles, CoinDesk titles and the Alternative.me index using the optional system proxy. A local Qwen 1.5B ran the six roles. A second approval refreshed just SOL for a Skeptic follow-up without news. No simulation was recorded by either round. |
| Network isolation | Compared private and host loopback, verified absence of external IP routes and tested a child on private loopback. Launched packaged Linux applications normally and in isolation. |
| Release packaging | Checked pinned runtime archives and Python 3.12 wheels. Verified local documentation links, app asset lists, edition controls and omitted private state formats. The Full macOS build needs macOS 15 for its OCR wheel. |

<!-- full:start -->
Full also exercised manual nutrition entry, on-device OCR against a generated English label, changes to the recognized values, meal planning, water, calendar, workouts and journal screens. A real local model drafted a workout, which remained a proposal until approval. Phone compatibility checks covered synthetic health data and companion export logic. HealthKit, Health Connect permissions and paired watches still require testing on real devices.
<!-- full:end -->

The market exercise checks data flow and permission handling. During development a small model repeated a previous speaker’s error, confused an alert threshold with an observation and sometimes missed facts in the snapshot. The app separates calculated readings from AI interpretation and checks some volume and sentiment discrepancies. It cannot verify every statement. **AI-generated market information cannot be taken as financial advice.**

## Real local fixtures

Aether checks files against fresh metadata during installation. These records identify the particular variants used for the tests. They do not replace the model card, license or current file metadata.

| File | Source revision | SHA-256 |
| --- | --- | --- |
| `qwen2.5-0.5b-instruct-q4_k_m.gguf` | [Qwen 2.5 0.5B](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67) | `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db` |
| `qwen2.5-1.5b-instruct-q4_k_m.gguf` | [Qwen 2.5 1.5B](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9) | `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` |
| `v1-5-pruned-emaonly.safetensors` | [Stable Diffusion 1.5](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/tree/451f4fe16113bff5a5d2269ed5ad43b0592e9a14) | `6ce0161689b3853acaa03779ec93eafe75a02f4ced659bee03f50797806fa2fa` |
| `sd_turbo.safetensors` | [SD Turbo](https://huggingface.co/stabilityai/sd-turbo/tree/b261bac6fd2cf515557d5d0707481eafa0485ec2) | `3f067a1b943cf162f2b8f8588f6cf5824bd5b4c7d1d88d87164b9ca123616549` |
| `sd_xl_turbo_1.0_fp16.safetensors` | [SDXL Turbo](https://huggingface.co/stabilityai/sdxl-turbo/tree/71153311d3dbb46851df1931d3ca6e939de83304) | `e869ac7d6942cb327d68d5ed83a40447aadf20e0c3358d98b2cc9e270db0da26` |

## Offline render checks

Aether checked each official checkpoint against the publisher’s file size and SHA-256 digest before starting the isolated local renderer. Both tests used 512 × 512 pixels, two steps, CFG 1, Simple scheduling and an empty negative prompt. Each result decoded as a PNG at the requested dimensions and contained varied pixel values.

| Model | Checkpoint bytes | Sampler | CPU threads | Elapsed time after download |
| --- | ---: | --- | ---: | ---: |
| SD Turbo | 5,214,561,328 | Euler | 2 | 164 seconds |
| SDXL Turbo | 6,938,081,905 | Euler ancestral | 3 | 137 seconds |

These timings include local file validation and model loading. The different thread counts and single runs make them unsuitable for comparing model speeds. They check the generation path and output format. They do not measure image quality.

In both editions, the isolated desktop check obtained a real Qwen response, switched from the simulated ComfyUI service to the on-device provider, stopped the chat server, rendered a Stable Diffusion 1.5 image, saved the PNG and restored its prompt and seed.

Receiving a reply checks connectivity and inference. It does not establish answer quality. Check important answers independently.

[View the offline studio result](screenshots/studio.png) or [open the saved PNG](screenshots/local-render.png). A twelve-step image with seed 724 took several minutes on CPU. The generated illustration captures part of the prompt. Fine details and prompt adherence depend on the checkpoint and settings.

## Remaining platform checks

The Windows installer lacks a publisher signature. The universal Mac app has an ad-hoc signature and lacks Apple notarization. Leave operating system protections enabled. [GitHub attestations](attestations.md) identify the build workflow and source revision.

| Area | Evidence still needed before 1.0 |
| --- | --- |
| Windows x64 | Upgrade a previous installed version, verify rollback with a backup, run a Windows Sandbox guest and check Narrator, hotkeys, microphone permission and credential storage. |
| Intel and Apple silicon Macs | Verify foreground activation from Finder, first launch, app replacement and recovery, VoiceOver, Keychain, microphone prompts and on-device inference. |
| Linux x86-64 | Check package-manager upgrades, desktop shortcuts, screen reader speech in Orca, file pickers, keyring integration and display composition under X11 and Wayland. |
| Accessibility | Use keyboard only at larger text sizes and display scaling on each platform. Listen for task changes, movement between projects, errors, approval prompts and return of focus after a dialog closes. |
| Reminders in Full | Confirm that a real notification appears, opens the window when clicked and disappears after an answer on Windows, macOS and GNOME, KDE and other Linux desktops. Check a reminder that comes due during sleep, do-not-disturb and behind an automatic lock. |
| Recovery | Restore an older backup into a separate profile on another OS. Confirm that private drafts and project permissions stay behind. Check recovery after interruption and when disk space runs out. |
| Full companions | Select, deny and revoke permissions on real iPhones and Android phones. Check the phone’s file picker, app switching and differences in sleep dates. Confirm that a paired wearable actually supplies the selected data. |
| Models and devices | Verify real GPU renders, large FLUX.1 and Z-Image workflows, user-managed runtimes, system speech and provider-specific usage on supported hardware. Memory estimates cannot guarantee compatibility. |

Hosted builds, simulated providers and automated accessibility checks do not establish how every device or live account behaves. An independent security audit remains open. Read the [security notes](../SECURITY.md) before using sensitive information.

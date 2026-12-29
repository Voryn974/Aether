# Aether 0.2.0 preview checks

These checks used Debian 13 on x86-64, Python 3.12, Node 24 for JavaScript tests, Qt’s offscreen renderer and CPU inference. The environment had a 16 GiB memory limit. Run the [verification commands](build.md#verification) from each unzipped edition to repeat the offline checks. No subscription or real account data is needed.

## Checks by edition

| Source package | Python checks passed | JavaScript checks passed | Desktop suites |
| --- | ---: | ---: | ---: |
| Base | 277 | 34 | 13 |
| Full | 323 | 43 | 19 |

Python counts exclude a Windows-only drive test skipped on Linux. They include the real Linux network isolation check. Both packages have overlapping coverage. The desktop tests drive the actual Qt interface, mainly with temporary profiles, synthetic examples and simulated service responses. The JavaScript counts refer to individual test cases.

## Additional checks

| Area | What was exercised |
| --- | --- |
| Models | Queried Hugging Face public metadata and verified the files listed below. Tested one local chat model and a pair of models. Hardware labels are estimates. |
| Committee | Ran both Qwen fixtures concurrently and one after the other, verified replies and released temporary workers. Tested memory warnings, mixed-provider consent, groups and synthesis using simulated services. |
| Style preferences | Two actual local chat requests received standing response instructions once per request. The simulated checks cover cloud opt-out and structured outputs. |
| Studio | Rendered a 384 × 384 image with Stable Diffusion 1.5 on CPU inside a private network namespace. Checked settings reuse, the preview and the saved PNG. |
| Notes and Inbox | Used synthetic accounts and local fixtures to test refresh, draft generation and refinement. Checked local Markdown indexing, backlinks, graph navigation and reviewed edits. |
| Market desk | After approval, retrieved Coinbase Exchange candles, CoinDesk titles and the Alternative.me index using the optional system proxy. A local Qwen 1.5B ran the six roles. A second approval refreshed just SOL for a Skeptic follow-up without news. No simulation was recorded by either round. |
| Network isolation | Compared private and host loopback, verified absence of external IP routes and tested a child on private loopback. Launched packaged Linux applications normally and in isolation. |
| Release packaging | Checked the six pinned runtime archives for the three build targets. Compared the pinned Python 3.12 hashes with published wheel metadata for Windows x64, Linux x86-64 and Apple silicon. The Full macOS build needs macOS 15 for the OCR wheel. Verified source editions, local documentation links, app asset lists, edition controls and omitted private state formats. |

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

Receiving a reply checks connectivity and inference. It does not establish answer quality. Check important answers independently.

[View the offline studio result](screenshots/studio.png) or [open the saved PNG](screenshots/local-render.png). A twelve-step image with seed 724 took several minutes on CPU. The generated illustration captures part of the prompt. Fine details and prompt adherence depend on the checkpoint and settings.

## Remaining platform checks

Native Windows launch, Windows Sandbox, macOS launch and signing, GPU acceleration, authenticated mailbox access, live cloud inference and billing, system speech and user-installed Ollama, LM Studio and ComfyUI instances still need testing on the intended machines. No independent security audit or code signing was performed on this preview. Read the [security notes](../SECURITY.md) before using sensitive information. See the [build guide](build.md#verification) to repeat the checks.

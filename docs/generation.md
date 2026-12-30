# Generation guide

Choose one engine for each request. If a local engine is unavailable, Aether stops and reports the error. It never substitutes a paid service. Model downloads and cloud inference are separate permissions.

## Local engines

| Engine | What to prepare | Formats |
| --- | --- | --- |
| llama.cpp | Use a bundled or installed llama-server and start a downloaded GGUF in the model library. Aether uses a private bearer key and the alias `aether-local` on port 8086. | Chat |
| Ollama | Install the model locally, disable cloud features, restart the service and refresh the model list. | Chat |
| LM Studio | Load your model and start its local server on port 1234. This adapter requires the native v1 model list and a loaded LLM instance. | Chat |
| On-device image | Download or import a full Stable Diffusion checkpoint through Model library. Use a build with the image engine or install a compatible `sd-cli`. | PNG image |
| ComfyUI | Share the model folders with a trusted local server. Choose Standard on port 8188 or Desktop on port 8000. | Image, video, sound, LoRA training |
| Local speech | On Linux or Windows, install eSpeak NG and restart Aether. On macOS, install a local system voice. | WAV speech |

All local HTTP connections use `127.0.0.1`. Aether consults [LM Studio’s model list](https://lmstudio.ai/docs/developer/rest/list) before sending a prompt. Ollama discovery on port 11434 filters remote flags, cloud names, tiny records and unknown formats. A second check requires local model metadata from `/api/show`. Unusual aliases or unsupported model formats can fail these checks.

Local chat replies stream into the current session. Running image inference and chat at once can result in slow responses or timeouts on a CPU. Wait for a render to finish or stop it before starting a chat.

The managed GGUF runtime starts with a 2,048-token context and requests up to 512 answer tokens. You can [raise both for each downloaded model](models.md#context-and-answer-length). Ollama and LM Studio responses are capped at 2,048 tokens. Every tool that shows a model reply adds a notice if it was cut off at a length limit. If an engine rejects a long input, start a new chat or shorten the prompt.

**Loopback alone cannot prevent a separate server from using the internet.** Only use trusted processes on these ports. For Ollama, set `OLLAMA_NO_CLOUD=1` on the server or use the [local-only configuration](https://docs.ollama.com/faq) and restart. For outbound network isolation on supported Linux systems, see [isolation](isolation.md). An isolated process cannot reach a server running outside its namespace.

Speech uses fixed executable paths. On Linux the binary must be installed under `/usr/bin` or `/usr/local/bin` by the system administrator. On Windows, use the standard `eSpeak NG` installation in Program Files. macOS uses `/usr/bin/say` and writes a temporary WAV in a private directory, removed on normal completion or handled failure. Speech input travels over standard input and never appears in the command line. Use plain text of up to 4,000 characters.

## Render a still image directly

See an [example rendered locally](screenshots/local-render.png) with Stable Diffusion 1.5 at 384 × 384, twelve steps and seed 724 inside a Linux network namespace.

Follow [Make an image](studio.md#make-an-image) for a first render. Use a full SD 1.x, SD 2.x or SDXL checkpoint from [File sets](models.md#file-sets) or [Import checkpoint](models.md#import-a-checkpoint). For SD 1.5 try 512 × 512, 24 steps and guidance 7. For the Turbo models use the [specialized settings](#specialized-image-starters) instead.

- Use plain text. The expanded prompt and negative prompt each allow up to 4,096 characters. Omit paths, slashes, URLs, model directives, tags and command flags. Add [LoRAs](studio.md#loras-and-vaes), [a starting image](studio.md#start-from-a-reference-image) or [wildcards](studio.md#wildcards) through Studio.
- Set each side to 256–1,024 pixels in increments of 8. Use 1–100 steps, guidance from 0 to 30 and a seed from 0 to 4294967295. Seed −1 chooses a random value. [Compare up to six sequential iterations](studio.md#compare-results).
- Allow several minutes on a CPU. Aether stops a single on-device render after 30 minutes. **Stop** ends the local process and skips the remaining iterations. See [CPU and GPU rendering](render-devices.md) to change devices or reduce memory use.

### Local engine and privacy

Aether verifies the installed checkpoint and runs [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp) directly in single-image mode. No ComfyUI service is needed. For a manual installation, use a trusted `sd-cli` executable with matching libraries on PATH. The adapter needs support for `--prompt-file`, `--negative-prompt-file`, `--disable-image-metadata`, `--backend` and `--mmap`. Use a version supporting all requested controls.

Aether uses a private temporary directory for prompts, the starting image, selected adapters, an optional VAE and the resulting PNG. Prompts stay off the command line. Aether discards engine logs, disables image metadata and keeps only validated structural PNG chunks. Normal completion, cancellation and handled failures remove these temporary files. A crash or forced shutdown can leave copies. The engine receives no cloud credentials. For an OS-enforced network boundary, see [isolation](isolation.md).

## Images, video and sound with ComfyUI

1. Choose a [File set](models.md#file-sets) and install its required files. Select **Use in studio**. This loads the starter and asks before replacing a custom workflow. The built-in starters do not require node editing.
2. [Connect a trusted local ComfyUI installation](models.md#connect-the-library-to-comfyui) with the same model folders. Choose **Standard** for `127.0.0.1:8188` or **Desktop** for `127.0.0.1:8000`. For images, click **Connect ComfyUI** and confirm the checkpoint. For Sound or Video, confirm the service and starter in the corresponding tab.
3. Enter a prompt. Try the examples below, then review the model files and settings before approving. Aether submits one job per iteration through the [local ComfyUI API](https://docs.comfy.org/development/comfyui-server/comms_routes). ComfyUI chooses the compute device.
4. Save the result. Aether stops waiting after 30 minutes per job. **Stop** ends the wait and skips remaining iterations. A submitted job can continue in ComfyUI. Cancel that specific job there if needed.

| Studio tab and set | Example prompt | Starter output |
| --- | --- | --- |
| Image · Stable Diffusion 1.5 | `A red sailboat below pale limestone cliffs, watercolor` | One PNG per iteration |
| Sound · Stable Audio Open | `Rain tapping on a canvas tent with a faint breeze` | Six-second FLAC |
| Video · Wan 2.1 | `A single autumn leaf drifting down past a stone wall, static camera` | Silent 448 × 256 animated WebP, 17 frames at 8 fps |

For manually installed [Stable Audio](https://docs.comfy.org/tutorials/audio/stable-audio/stable-audio-1) weights, check `ckpt_name` and `clip_name` in **Workflow JSON** against the physical files. The T5 encoder may be named `model.safetensors`. For video check `unet_name`, `clip_name` and `vae_name`. Use the actual suffixes shown in **Installed**. When the managed files are present, the starters look up those names for you.

**ComfyUI keeps its own queue, history, input and output directories.** Each submitted [reference image](studio.md#start-from-a-reference-image) leaves a PNG in ComfyUI’s input folder. Clearing Aether does not clear the server. Use built-in nodes with custom and API nodes disabled. Start ComfyUI with `--disable-metadata` to keep prompts out of saved output metadata.

### Specialized image starters

Choose the named model under **Model library → File sets**. Preserve filenames when sharing Aether’s library with ComfyUI. These profiles are tied to the exact publisher files listed in the [storage table](models.md#required-files-and-disk-space). The first verification can take extra time.

| Profile | Engine | Starting settings |
| --- | --- | --- |
| SD Turbo | On-device or ComfyUI | SD 2.x, 512 × 512, 2 steps, Euler, Simple, CFG 1 |
| SDXL Turbo | On-device or ComfyUI | SDXL, 512 × 512, 2 steps, Euler ancestral, Simple, CFG 1 |
| Z-Image Turbo | ComfyUI | 1024 × 1024, 9 steps, RES multistep, Simple, shift 3, CFG 1 |
| FLUX.1 Schnell · FP8 | ComfyUI | 4 steps, Euler, Simple, CFG 1 |
| FLUX.1 Dev · FP8 | ComfyUI | 20 steps, Euler, Simple, CFG 1, separate FLUX guidance 3.5 |

**SD Turbo and SDXL Turbo** include their encoders and VAE. Start with an empty negative prompt. Choose a one- to four-step preset or use **Reset Turbo** to restore the recommended settings. With a starting image, check [minimum denoise strength](studio.md#start-from-a-reference-image). A separately imported checkpoint may use conventional SD controls. Its filename alone cannot select the automatic Turbo profile.

**Z-Image Turbo** requires the image model, Qwen 3 encoder and matching VAE together. Select the **Z-Image Turbo** set, share all three folders and scan ComfyUI. The set appears as one choice when all three filenames are available to the correct loaders. Use matching model-only LoRAs. If the server reports a missing node, check that it supports `CLIPLoader` with `lumina2`, `ModelSamplingAuraFlow`, `ConditioningZeroOut` and `res_multistep`.

Z-Image and FLUX.1 use dimensions from 256 to 1,536 in multiples of 16. You can attach a starting image, use compatible LoRAs, tile the VAE and vary seed or steps. The starters fix CFG at 1, use their own decoders and omit negative prompts, CLIP skip, training and custom workflows.

### FLUX.1 in ComfyUI

Use the all-in-one FP8 edition of [Schnell](https://huggingface.co/Comfy-Org/Flux-1-Schnell) or [Dev](https://huggingface.co/Comfy-Org/Flux-1-Dev). Each includes the transformer, CLIP-L and T5-XXL text encoders, and a 16-channel VAE. The similarly named transformer-only files cannot run this starter. Schnell uses Apache 2.0. Review the [Dev non-commercial license](https://huggingface.co/black-forest-labs/FLUX.1-dev/blob/main/LICENSE.md) before use.

Start at 512 × 512 and check available memory before trying 1024 × 1024. Both use `EmptySD3LatentImage` for text-to-image or `VAEEncode` for variations. Dev adds `FluxGuidance` with a separate control from 0 to 10. Use a current server and GPU drivers. The standard on-device renderer does not offer these presets.

### Importing a workflow

Use an API-format JSON graph with numeric string node IDs. The regular canvas export is a different format. Begin with the supplied template for the selected mode. Aether rebuilds a restricted graph and discards editor metadata. It accepts a single connected pipeline of up to 20 nodes, one KSampler, one output and batch size 1. Supported node families are listed below.

- Loaders include CheckpointLoaderSimple, CLIPLoader, UNETLoader and VAELoader. Select a plain `.safetensors` basename. Each image checkpoint in the graph must match the selected model. Folders, pickle checkpoints, embedding references and custom loaders are unsupported.
- Encoding and sampling use CLIPTextEncode, optional ModelSamplingSD3, a mode-specific empty latent node and KSampler. The latent nodes are EmptyLatentImage, EmptyLatentAudio and EmptyHunyuanLatentVideo.
- Decoding uses VAEDecode or VAEDecodeAudio. Output uses SaveImage, SaveAudio, SaveAudioAdvanced with FLAC or WAV, SaveAnimatedWEBP, or CreateVideo with SaveVideo. Node versions vary. Use the bundled template if an export has additional inputs or different codec controls.
- Use a simple alphanumeric `filename_prefix` such as `aether`. Aether replaces it with a unique name and accepts only the matching file from ComfyUI's output root. Imported graphs cannot load local input files, add LoRA nodes or fetch URLs.

Each placeholder occupies an entire JSON string value. `{{prompt}}` must be the positive CLIP text. `{{negative}}` can fill the negative CLIP text. `{{model}}` selects the current image checkpoint. Numeric placeholders `{{width}}`, `{{height}}`, `{{steps}}`, `{{cfg}}` and `{{seed}}` work only in their corresponding fields. Literal graph settings take precedence over the sliders. Keep sampler settings within these ranges.

| Setting | Values |
| --- | --- |
| Width and height | 256–1536 in increments of 8, or 16 for video |
| Steps | 1–100, default 24 for still images |
| Guidance scale | 0–30, default 7 for still images |
| Seed | 0–4294967295. Set the UI to -1 for a fresh random seed. |
| Video length | 5–81 frames in increments of 4, up to 36 million pixels across all frames |
| Sound duration | 1–47.6 seconds |

## Cloud generation

Use a provider API key with its own billing and usage limits. A consumer chat subscription may not include API access. In **Privacy & keys**, choose **Refresh from provider** or enter an exact chat model ID. See [cloud chat models and reasoning effort](cloud-models.md) for session lists, supported slider levels and limits. Media models use fixed choices.

Confirm the prompt, selected model and controls before sending. The generation adapter sends only that request. It does not attach local chat history, workflow files, device information or model paths. If you include context such as a selected message in a prompt, the provider receives that text. Keys go in request headers. Aether does not follow redirects or download arbitrary provider URLs.

| Provider | Modes | Endpoint host |
| --- | --- | --- |
| OpenAI | [Text](https://developers.openai.com/api/docs/guides/text), [one 1024 × 1024 image](https://developers.openai.com/api/docs/guides/image-generation), [WAV speech](https://developers.openai.com/api/docs/guides/audio-chat-completions) | `api.openai.com` |
| Anthropic | [Claude text](https://platform.claude.com/docs/en/models/overview) | `api.anthropic.com` |
| Google | [Text](https://ai.google.dev/api/generate-content), [image](https://ai.google.dev/gemini-api/docs/image-generation), [speech](https://ai.google.dev/gemini-api/docs/speech-generation), [short video](https://ai.google.dev/gemini-api/docs/omni) | `generativelanguage.googleapis.com` |

OpenAI speech uses an audio chat model with a fixed instruction to read the prompt aloud. Verify generated speech before sharing because a generative voice can paraphrase. Label it as AI-generated.

### Gemini video charges and retention

A cloud video request submits up to 4,000 characters to `gemini-omni-1.2-flash` on the Gemini Interactions API. It requests one three-second, 360p landscape MP4 at 16:9 with generated audio. The [model pricing page](https://ai.google.dev/gemini-api/docs/models/gemini-omni-flash) lists token-based pricing. Check your project's rates and spending limits before confirming. Text and additional processing can affect the total.

The request sets `store=false` and `background=false`. Only an inline MP4 is accepted. Aether waits up to ten minutes, never retries automatically, and never follows a file link. **Stopping or losing the connection does not reverse submission and may still incur charges.** Check usage before trying again. The [Interactions storage setting](https://ai.google.dev/gemini-api/docs/interactions#data-storage-retention) controls later retrieval. Provider policies for logs and other processing still apply.

All media results are limited to 64 MiB. The app checks file signatures before returning bytes. Keep the app and local runtimes updated. Some systems require a separate media player for certain codecs.

## Verification

See [verification notes](verification.md) for the configurations exercised and the limits of those checks. Live availability, billing, model IDs, local model compatibility and codec support can vary by installation.

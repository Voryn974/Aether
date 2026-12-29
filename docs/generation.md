# Generation guide

Choose one engine for each request. If a local engine is unavailable, Aether stops and reports the error. It never substitutes a paid service. Model downloads and cloud inference are separate permissions.

## Local engines

| Engine | What to prepare | Formats |
| --- | --- | --- |
| llama.cpp | Use a bundled or installed llama-server and start a downloaded GGUF in the model library. Aether uses a private bearer key and the alias `aether-local` on port 8086. | Chat |
| Ollama | Install the model locally, disable cloud features, restart the service and refresh the model list. | Chat |
| LM Studio | Load your model and start its local server on port 1234. This adapter requires the native v1 model list and a loaded LLM instance. | Chat |
| On-device image | Install a full Stable Diffusion checkpoint through Model library. Use a build with the image engine or install a compatible `sd-cli`. | PNG image |
| ComfyUI | Install the required model files and run a trusted installation on port 8188. | Image, video, sound |
| Local speech | On Linux or Windows, install eSpeak NG and restart Aether. On macOS, install a local system voice. | WAV speech |

All local HTTP connections use `127.0.0.1`. Aether consults [LM Studio’s model list](https://lmstudio.ai/docs/developer/rest/list) before sending a prompt. Ollama discovery on port 11434 filters remote flags, cloud names, tiny records and unknown formats. A second check requires local model metadata from `/api/show`. Unusual aliases or unsupported model formats can fail these checks.

Local chat replies stream into the current session. Running image inference and chat at once can result in slow responses or timeouts on a CPU. Wait for a render to finish or stop it before starting a chat.

The managed GGUF runtime uses a 2,048-token context and requests up to 512 answer tokens. Ollama and LM Studio responses are capped at 2,048 tokens. If an engine rejects a long input, start a new chat or shorten the prompt.

**Loopback alone cannot prevent a separate server from using the internet.** Only use trusted processes on these ports. For Ollama, set `OLLAMA_NO_CLOUD=1` on the server or use the [local-only configuration](https://docs.ollama.com/faq) and restart. For outbound network isolation on supported Linux systems, see [isolation](isolation.md). An isolated process cannot reach a server running outside its namespace.

Speech uses fixed executable paths. On Linux the binary must be installed under `/usr/bin` or `/usr/local/bin` by the system administrator. On Windows, use the standard `eSpeak NG` installation in Program Files. macOS uses `/usr/bin/say` and writes a temporary WAV in a private directory, removed on normal completion or handled failure. Speech input travels over standard input and never appears in the command line. Use plain text of up to 4,000 characters.

## Render a still image directly

See an [example rendered locally](screenshots/local-render.png) with Stable Diffusion 1.5 at 384 × 384, twelve steps and seed 724 inside a Linux network namespace.

1. Install a full [Stable Diffusion 1.5 or SDXL checkpoint](models.md) in Model library. A standalone UNet, LoRA or VAE cannot supply a complete pipeline.
2. In **Create studio**, choose **Image** and **On-device image**. Select the installed checkpoint. Try a 512 × 512 landscape at 24 steps and guidance 7.
3. Enter plain text, review the selected model and confirm the render. Each prompt can contain up to 4,096 characters. Omit paths, slashes, URLs, tags, model directives and command flags. Your optional negative prompt follows the same rules.
4. Save the resulting PNG if you want to keep it. CPU generation can take minutes. Stop ends the local process. Aether stops renders that exceed 30 minutes.

Each side must be 256–1024 pixels in increments of 8. Use 1–100 steps and guidance between 0 and 30. Set the seed to -1 to randomize or enter a number from 0 to 4294967295. The on-device preview shows the seed actually used. Choose **Reuse settings** to restore that seed, the prompt, negative prompt, model, dimensions, steps and guidance to the form. The settings are session-only and are stripped from the exported PNG. Results can vary between engine versions and hardware.

Aether verifies the installed checkpoint and runs [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp) directly in single-image mode. No ComfyUI service is needed. For a manual installation, make a trusted `sd-cli` executable available on PATH with its matching libraries. The adapter requires support for `--prompt-file`, `--negative-prompt-file`, `--disable-image-metadata` and `--mmap`.

The prompts and PNG exist in a private temporary directory during rendering. Prompts stay out of the command line. Aether discards engine logs, disables image metadata, and returns only the validated structural PNG chunks. It cleans up the directory on normal completion, cancellation or handled failure. A crash or forced shutdown can leave temporary files. The engine receives no cloud credentials. For an OS-enforced network boundary, use [isolation](isolation.md).

## Images, video and sound with ComfyUI

Aether submits a local workflow through the [ComfyUI server API](https://docs.comfy.org/development/comfyui-server/comms_routes). Use trusted built-in nodes with custom and API nodes disabled. To prevent prompts being embedded in files, start ComfyUI with `--disable-metadata`. The following example assumes you already have a working ComfyUI Python environment and are in its installation directory.

```sh
python main.py --listen 127.0.0.1 --port 8188 --disable-auto-launch --disable-all-custom-nodes --disable-api-nodes --disable-metadata
```

The server also needs access to your weights. See [model storage and configuration](models.md) for the model library’s extra paths file or place each file in the matching ComfyUI model directory. The workflow templates use installed filenames from the library when the repository and filename match the expected assets. Refresh a template after changing the library.

| Starter | Files under ComfyUI/models | Result |
| --- | --- | --- |
| Image | A full SD 1.5 or SDXL checkpoint in `checkpoints` | One PNG, 512 × 512 by default |
| Sound | [Stable Audio Open 1.0](https://huggingface.co/Comfy-Org/stable-audio-open-1.0) in `checkpoints` and [T5 Base](https://huggingface.co/google-t5/t5-base) in `text_encoders` | Six-second FLAC |
| Video | [Wan 2.1](https://huggingface.co/Comfy-Org/Wan-2.1) T2V 1.3B FP16 in `diffusion_models`, UMT5 XXL FP8 in `text_encoders` and Wan 2.1 VAE in `vae` | Silent 448 × 256 animated WebP with 17 frames at 8 fps |

For the [Stable Audio starter](https://docs.comfy.org/tutorials/audio/stable-audio/stable-audio-1), try a short environmental effect such as “Rain tapping on a canvas tent with a faint breeze.” When installing manually, match the workflow’s `ckpt_name` and `clip_name` to the physical files. Google’s T5 weights may be named `model.safetensors`. For video, check `unet_name`, `clip_name` and `vae_name`. A weight file's disk size alone cannot predict peak memory during a workflow. Start small.

**ComfyUI keeps its own queue, history and output directory.** Clearing Aether does not clear them. Stopping a request stops Aether’s wait. ComfyUI may keep rendering. Cancel the specific job in ComfyUI if needed. Aether never interrupts the entire shared queue.

### Importing a workflow

Use an API-format JSON graph with numeric string node IDs. The regular canvas export is a different format. Begin with the supplied template for the selected mode. Aether rebuilds a restricted graph and discards editor metadata. It accepts a single connected pipeline of up to 20 nodes, one KSampler, one output and batch size 1. Supported node families are listed below.

- Loaders include CheckpointLoaderSimple, CLIPLoader, UNETLoader and VAELoader. Select a plain `.safetensors` basename. Folders, pickle checkpoints, embedding references and custom loaders are unsupported.
- Encoding and sampling use CLIPTextEncode, optional ModelSamplingSD3, a mode-specific empty latent node and KSampler. The latent nodes are EmptyLatentImage, EmptyLatentAudio and EmptyHunyuanLatentVideo.
- Decoding uses VAEDecode or VAEDecodeAudio. Output uses SaveImage, SaveAudio, SaveAudioAdvanced with FLAC or WAV, SaveAnimatedWEBP, or CreateVideo with SaveVideo. Node versions vary. Use the bundled template if an export has additional inputs or different codec controls.
- Use a simple alphanumeric `filename_prefix` such as `aether`. Aether replaces it with a unique name and accepts only the matching file from ComfyUI's output root. Graphs cannot load local input files or fetch URLs.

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

Use a provider API key with its own billing and usage limits. A consumer chat subscription may not include API access. In **Privacy**, choose **Refresh from provider** or enter an exact chat model ID. See [cloud chat models and reasoning effort](cloud-models.md) for session lists, supported slider levels and limits. Media models use fixed choices.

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

Run `python -m unittest tests.test_generation tests.test_cloud_models tests.test_diffusion`. The tests use simulated provider replies, a simulated local renderer and a temporary loopback HTTP server. They need no credentials, model downloads or GPU. Live availability, billing, model IDs, local model compatibility and codec support can vary by installation.

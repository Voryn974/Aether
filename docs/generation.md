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
2. In **Create studio → Image**, choose **On-device image** and select the installed checkpoint. Start with 512 × 512 pixels, 24 steps and guidance 7. The render device defaults to CPU. Choose an available GPU or adjust individual stages in **Advanced device settings**.
3. Enter a plain text prompt. The expanded prompt and optional negative prompt each allow up to 4,096 characters. Omit paths, slashes, URLs, model directives, tags and command flags. Select adapters separately.
4. Choose **Generate image**, review the model, device, controls and expanded text for each image, then confirm. CPU generation can take minutes. **Stop** ends the local process and cancels remaining iterations. Aether stops an on-device render that exceeds 30 minutes.
5. Save any PNG you want to keep. The session gallery holds up to six recent outputs or 128 MiB across media types. Select an image to see its settings. **Reuse settings** restores the expanded prompt, seed, checkpoint and local controls. **New seed** prepares another take with a random seed. Engine versions and hardware can affect reproducibility.

### Text-to-image and image-to-image

Leave the starting image empty for text-to-image. For a variation, choose **Add starting image** with a JPEG, PNG or WebP. Aether prepares a flattened PNG up to 1,536 pixels per side and 8 MiB, discarding embedded metadata. Check the preview and match the aspect ratio to avoid stretching. Lower **Denoise strength** for a closer variation or increase it for a more substantial change. At 100% the result can lose most of its resemblance to the source.

The direct renderer receives a temporary copy. **ComfyUI keeps a separate copy of the starting image for each submitted iteration** in its input directory. This file can remain even if a render fails after transfer. Remove those copies in ComfyUI when you no longer need them. Cloud image requests do not include this local starting image.

### LoRAs and VAEs

Open **LoRAs & VAE**. Use the [Model library](models.md#image-components) to download or import compatible components. A LoRA adapts the base model to a particular style, subject or sampling process. A VAE decodes the model’s latent representation into visible pixels. Check each component’s base model and license. A mismatched component may be ignored, produce a poor image or make the render fail. Some engines apply only part of a trained adapter. Compare a fixed seed with and without it, and try the same engine used for training if details are missing.

- Choose **Add LoRA** for each adapter, up to three. Start with weight 1 and adjust one at a time. The range is −2 to 2. Negative weights can reduce a learned effect. Remove the adapter to disable it. Include any trigger words specified by its publisher.
- Leave **VAE decoder** on **From checkpoint** unless you have a compatible standalone decoder. **Tile VAE decoding** can reduce peak memory use. It may change the image and increase render time.
- To train a new adapter on your own images, see [LoRA fine-tuning](training.md). Training needs a separate local ComfyUI installation. You can use its resulting adapter in the on-device renderer.

Aether checks model families before applying LoRAs. A known mismatch or conflicting family evidence blocks the request. If information is missing, review the model cards and confirm that combination explicitly. A family match cannot guarantee engine support, exact checkpoint compatibility or image quality. Check VAE compatibility separately.

For a quick example, select Stable Diffusion 1.5, add the matching LCM LoRA at weight 1 and set **Sampler** to LCM. Try 4–8 steps and guidance 1. Keep the default VAE until the combination works. These settings are specific to the adapter.

### Compare samples

**Generation settings** includes a sampler, scheduler, CLIP skip and negative prompt. Keep the engine defaults unless a model specifies particular settings. CLIP skip 1 uses the last text encoder layer and 2 goes back one layer. The on-device engine also offers **Seamless tiling** for repeating textures along the horizontal axis, vertical axis or both. This is independent of VAE memory tiling.

Set each side to 256–1024 pixels in increments of 8 for direct renders. Select 1–100 steps and guidance from 0 to 30. Enter a seed from 0 to 4294967295 or use −1 for a random seed. With the on-device renderer or ComfyUI image starter, choose **Iterations** from 1 to 6. Aether processes the images one at a time after one review.

See [Studio image controls](studio.md) for wildcard examples, reusing settings and comparing guidance or step counts while keeping the prompt and seed fixed. When using a cloud provider, review the expanded prompt before sending. Only one image is requested per approval. Local adapters, wildcard lists and hardware settings stay on this device.

### Local engine and privacy

Aether verifies the installed checkpoint and runs [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp) directly in single-image mode. No ComfyUI service is needed. For a manual installation, use a trusted `sd-cli` executable with matching libraries on PATH. The adapter needs support for `--prompt-file`, `--negative-prompt-file`, `--disable-image-metadata`, `--backend` and `--mmap`. Use a version supporting all requested controls.

Aether uses a private temporary directory for prompts, the starting image, selected adapters, an optional VAE and the resulting PNG. Prompts stay off the command line. Aether discards engine logs, disables image metadata and keeps only validated structural PNG chunks. Normal completion, cancellation and handled failures remove these temporary files. A crash or forced shutdown can leave copies. The engine receives no cloud credentials. For an OS-enforced network boundary, see [isolation](isolation.md).

## Images, video and sound with ComfyUI

Aether submits a local workflow through the [ComfyUI server API](https://docs.comfy.org/development/comfyui-server/comms_routes). Use trusted built-in nodes with custom and API nodes disabled. To prevent prompts being embedded in files, start ComfyUI with `--disable-metadata`. The following example assumes you already have a working ComfyUI Python environment and are in its installation directory.

```sh
python main.py --listen 127.0.0.1 --port 8188 --disable-auto-launch --disable-all-custom-nodes --disable-api-nodes --disable-metadata
```

ComfyUI 0.50.0 also supports `--offline` in place of `--disable-api-nodes`. The server needs access to your weights. Follow [model storage and configuration](models.md) to use the library’s extra paths file, or place each file in the matching ComfyUI model directory. Aether looks up installed filenames when possible.

For still images, scan ComfyUI for installed checkpoints, LoRAs and VAEs. The starter supports the same sampler, scheduler, CLIP skip, LoRA, VAE and iteration controls as the on-device engine. ComfyUI manages its own compute device. Aether checks the selected names against the advertised built-in loaders before submission. It adds fixed LoraLoader, CLIPSetLastLayer, VAELoader or VAEDecodeTiled nodes only when needed. Image-to-image uses the local `/api/upload/image` endpoint with a generated filename, then runs LoadImage, ImageScale and VAEEncode before sampling. Custom workflows keep their own graph and run one image at a time. Use **Workflow JSON → Use starter → Apply workflow** to return to the standard controls.

| Starter | Files under ComfyUI/models | Result |
| --- | --- | --- |
| Image | A full SD 1.5 or SDXL checkpoint in `checkpoints` | One PNG, 512 × 512 by default |
| FLUX.1 image | A verified, all-in-one [Schnell or Dev FP8 checkpoint](#flux1-in-comfyui) in `checkpoints` | One PNG per iteration |
| Sound | [Stable Audio Open 1.0](https://huggingface.co/Comfy-Org/stable-audio-open-1.0) in `checkpoints` and [T5 Base](https://huggingface.co/google-t5/t5-base) in `text_encoders` | Six-second FLAC |
| Video | [Wan 2.1](https://huggingface.co/Comfy-Org/Wan-2.1) T2V 1.3B FP16 in `diffusion_models`, UMT5 XXL FP8 in `text_encoders` and Wan 2.1 VAE in `vae` | Silent 448 × 256 animated WebP with 17 frames at 8 fps |

For the [Stable Audio starter](https://docs.comfy.org/tutorials/audio/stable-audio/stable-audio-1), try a short environmental effect such as “Rain tapping on a canvas tent with a faint breeze.” When installing manually, match the workflow’s `ckpt_name` and `clip_name` to the physical files. Google’s T5 weights may be named `model.safetensors`. For video, check `unet_name`, `clip_name` and `vae_name`. A weight file's disk size alone cannot predict peak memory during a workflow. Start small.

**ComfyUI keeps its own queue, history and output directory.** Clearing Aether does not clear them. Stopping a request stops Aether’s wait. ComfyUI may keep rendering. Cancel the specific job in ComfyUI if needed. Aether never interrupts the entire shared queue.

### FLUX.1 in ComfyUI

Use **Model library → Image** to get one of the following all-in-one FP8 checkpoints. Each includes the transformer, CLIP-L and T5-XXL text encoders, and a 16-channel VAE. Both downloads are about 16.1 GiB. Use a capable GPU with current drivers. Peak memory also depends on resolution, the runtime, offloading and any adapters. Start at 512 × 512 and check the available memory before trying 1024 × 1024.

| Model | File | Starting settings | License |
| --- | --- | --- | --- |
| [FLUX.1 Schnell](https://huggingface.co/Comfy-Org/Flux-1-Schnell) | `flux1-schnell-fp8.safetensors` | 4 steps | Apache 2.0 |
| [FLUX.1 Dev](https://huggingface.co/Comfy-Org/Flux-1-Dev) | `flux1-dev-fp8.safetensors` | 20 steps and FLUX guidance 3.5 | [Non-commercial license](https://huggingface.co/black-forest-labs/FLUX.1-dev/blob/main/LICENSE.md) |

1. Start a trusted, current ComfyUI server using [the library's model paths](models.md#connect-the-library-to-comfyui). Keep the downloaded filenames intact. Avoid duplicate filenames in other model directories.
2. In **Create studio → Image**, connect ComfyUI and choose the downloaded checkpoint. Keep the image starter active. Aether chooses the appropriate preset automatically. You can attach a starting image, use compatible LoRAs and compare iterations.
3. Choose dimensions in multiples of 16, enter a prompt and review the run. Both presets use Euler sampling, the Simple scheduler and CFG 1. Dev offers a separate FLUX guidance control from 0 to 10. The presets use the bundled VAE and omit negative prompts, CLIP skip and custom graphs.

The standard on-device renderer does not offer these presets. The similarly named files without the FP8 suffix contain only the transformer. Their architecture labels match the full files, so Aether identifies the reviewed downloads by repository, filename, byte count and published SHA-256. It rechecks the local hash on first use each session and after a detected file change. The first run can take extra time. If a publisher changes the file, the preset requires a catalog update.

The starter uses ComfyUI’s built-in `EmptySD3LatentImage` for text-to-image or `VAEEncode` for variations. Dev also uses `FluxGuidance`. Aether checks the local loader names and architecture metadata before submission. Keep a clean server with its standard modules enabled. Third-party graphs and independently named FLUX files cannot activate these presets.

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

From the developer Git checkout, run `python -m unittest tests.test_generation tests.test_cloud_models tests.test_diffusion tests.test_image_controls`. These checks use simulated providers, tiny synthetic tensor fixtures and a temporary loopback HTTP server. Release downloads omit the test suite. Live availability, billing, model IDs, local model compatibility and codec support can vary by installation.

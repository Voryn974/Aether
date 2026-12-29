# Find and run a local model

Open **Model library**. Aether reads the hardware on this computer and estimates the fit of each example file in the catalog. This step works offline. No GPU is required to try a small GGUF chat model with a CPU build of llama.cpp.

![Browse models with estimated fit](screenshots/library.png)

## First local chat

1. Check whether the library detects `llama-server`. If your build does not include it, install a current [llama.cpp release](https://github.com/ggml-org/llama.cpp/releases) for your OS and processor. Put its directory on your user PATH and restart Aether. Keep the runtime and its libraries in a trusted location.
2. In **Privacy & keys**, enable model downloads. Cloud inference can remain disabled. An offline-locked or isolated session must be closed and launched normally first.
3. In **Model library**, look up [Qwen 2.5 0.5B Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF). The `q4_k_m.gguf` variant is about 469 MiB. Review the publisher, license, variant and size, then confirm the download. Choose one complete variant.
4. Turn downloads off. Start the installed model. Aether checks its SHA-256 again, launches llama-server on `127.0.0.1:8086` and confirms that an authenticated one-token chat request succeeds. This is a real inference check with a fixed greeting. It says little about answer quality or long prompts.
5. In **Assistant**, select **llama.cpp** and send a short prompt. If more memory is available, try the 4-bit SmolLM2 1.7B, Qwen 3 4B or Qwen 2.5 Coder 7B variants. Stop the active model before starting a different one or removing its files.

Aether prefers its bundled runtime when present. Otherwise it checks absolute PATH directories, skipping the current working directory and publicly writable directories on POSIX systems. It never auto-installs an executable from a model repository. The managed server uses a 2,048-token context, a single slot, offline mode, disabled web UI and disabled prompt caching. Its random bearer key travels in a temporary key file during startup and is removed after the check. The server receives a limited environment without provider keys, proxy settings or inherited llama.cpp overrides.

## Interpreting hardware fit

| Result | Meaning |
| --- | --- |
| Likely | The estimate uses at most 85% of the currently available memory in the relevant pool. |
| Tight | The model could fit if memory is freed, or little headroom remains. Close other workloads first. |
| Unlikely | The file exceeds the free disk budget or estimated memory exceeds capacity. A smaller quantization, resolution or an offloading runtime may help. |
| Unknown | The device lacks a reliable reading, or a component must be evaluated within a complete workflow. |

The built-in catalog uses example sizes captured from public metadata. A new repository lookup checks the current revision and recalculates each file's estimate. Catalog sizes refer to **one file**. For audio and video, include the other files listed below when budgeting storage.

- Downloads require space for the file plus a 256 MiB reserve on the volume holding the library. Aether checks space again immediately before writing.
- Chat estimates use the GGUF file size plus the larger of 1 GiB or 25% for context and runtime overhead. They assume CPU-capable inference. Actual GPU acceleration depends on the installed llama.cpp build and drivers.
- The bundled x64 renderer on Linux and Windows defaults to CPU. Select a supported GPU in **Create studio**. The library’s CPU estimate for 512 × 512 images uses the checkpoint size plus the larger of 3 GiB or 50%. For other workflows with a GPU detected, image and audio estimates use the checkpoint size plus the larger of 2 GiB or 50% as a rough guide for one image or audio clip. Estimates do not reflect all device overrides, LoRAs or extra VAEs. Apple silicon uses a single shared memory budget. Dedicated VRAM is assessed per device. Aether never pools separate GPUs or adds shared and dedicated memory.
- Aether reads RAM and disk space locally. NVIDIA memory queries use `nvidia-smi` when available. Linux also checks DRM memory counters. Windows can report adapter names and 64-bit memory capacity when drivers supply it. macOS uses the display report from System Information. Missing free VRAM stays unknown. GPU readings may be cached for ten seconds.
- Resolution, batch size, context, encoders, driver support, CPU instructions, architecture and other applications can change the result. Only a successful run tests that particular configuration. A GGUF passing the short startup test can still fail on a longer conversation. Test still images using the on-device renderer or a ComfyUI workflow. Test local sound and video in ComfyUI.

## Public Hugging Face repositories

Enter an exact `owner/repository` such as `Qwen/Qwen3-4B-GGUF`. Aether supports public, ungated repositories. It requires a commit ID, the file byte count and the Hub's LFS SHA-256. It selects standalone little-endian GGUF v2/v3 chat models and identifiable SafeTensors checkpoints or components. It skips split weights, pickle checkpoints, executables, model Python code, unsupported paths and unclassified files. Some models require separate converters or loaders and will not appear.

Looking up a repository sends the requested name to Hugging Face. Downloads use the exact commit and filename you selected. Hugging Face, its delivery service and any configured network proxy can observe connection details and the requested assets. Aether sends no hardware readings, prompts or provider keys during these requests. Only an explicit set of HTTPS hosts is accepted. An unrecognized redirect stops the download.

Each transfer checks the file format signature, exact byte count and SHA-256 before the downloaded file enters the library. Interrupted transfers are discarded on handled errors or cancellation. Cancellation is cooperative and a network read can take time to return. A matching hash confirms that the file matches the published metadata. It cannot establish trust in the publisher or guarantee the safety of a native file parser. Review model cards and licenses independently, keep runtimes updated and only load models from publishers you trust.

## Image components

The **Image** catalog includes optional adapters and decoders for [Studio image controls](studio.md). Select a full image checkpoint first. Match each component to its base family and review the publisher’s license.

| Component | Intended base | Suggested file |
| --- | --- | --- |
| [LCM LoRA](https://huggingface.co/latent-consistency/lcm-lora-sdv1-5) | SD 1.5 | `pytorch_lora_weights.safetensors` |
| [MSE VAE](https://huggingface.co/stabilityai/sd-vae-ft-mse-original) | SD 1.x | `vae-ft-mse-840000-ema-pruned.safetensors` |
| [FP16 VAE](https://huggingface.co/madebyollin/sdxl-vae-fp16-fix) | SDXL | `sdxl.vae.safetensors` |

Aether uses repository, folder and file names to recognize image components. A single root SafeTensors file in a LoRA-tagged public repository can also be identified as an adapter. The file’s model architecture may still be incompatible with your selected checkpoint. For an existing trusted local file, open **Create studio → Image → On-device image → LoRAs & VAE** and choose **Import LoRA** or **Import VAE**. The native picker copies the file into your local model library without replacing an existing file. You can also place a file directly in the library’s top-level `loras` or `vae` folder, then choose **Refresh**. The path appears under **Local component folders**. To remove an imported file, close Aether and remove your copy from the corresponding folder. Use **Installed** to remove downloads managed by Aether.

The on-device engine accepts standard SafeTensors LoRAs and SD 1.5 or SDXL decoders up to 2 GiB per file. Use a plain filename ending in `.safetensors`. Avoid subdirectories, symbolic links, hard links and cloud placeholders. Filenames ending in a dash and 16 hexadecimal digits before the extension are reserved for indexed downloads. Keep each component folder to 1,024 files or fewer.

Aether checks the tensor header, byte ranges and expected adapter or decoder layout before importing or staging a file. For managed downloads it also rechecks the published SHA-256 at render time. Local additions have no independent publisher hash. Verify those files yourself before importing them. Keep temporary disk space for one additional copy of all active components, plus a 256 MiB reserve. These copying and validation steps apply to on-device rendering. A separately running ComfyUI server controls the files that it loads.

Aether estimates the family of a local checkpoint or LoRA from its SafeTensors header. The ComfyUI adapter uses matching local library entries and queries the local server for model metadata. It limits the initial scan and rechecks selected adapters before submission. Metadata may be missing or incorrect, and identical filenames in different libraries can refer to different files. Avoid duplicate names and confirm any uncertain match against the publisher’s documentation.

Imports use a private staging directory and appear in the library only after validation. A forced shutdown can leave an incomplete `.aether-import-*` directory in `loras` or `vae`. While Aether is closed, check for leftover temporary files before retrying. On macOS and Linux the library volume must support hard links for the import picker. Direct placement remains available.

## Move a library to a disconnected computer

1. On a trusted connected machine, prepare a **dedicated** library with Aether. Use `--models` with a new local path and download only the required models. Record the publisher, file, revision and SHA-256 values from **Installed → File details** separately.
2. Quit the app. Copy the library folder, including the hidden `.index` folder and the matching weights, onto trusted transfer media. Do not copy temporary files, credentials or unrelated data. Respect each model's license.
3. Copy that library into a new private folder on the offline machine. Keep the same subdirectories and filenames. Run Aether with `--offline --models "/absolute/path/to/models"` or use `./Aether-Isolated --models "/absolute/path/to/models"` on a compatible Linux machine. On Windows, pass the full Windows folder path in quotes.
4. Compare the **File details** hashes with the known values from the publisher before using the models. Aether regenerates its ComfyUI paths file and rehashes managed chat and image models at launch or render time. The metadata travels with the weights. Matching local metadata alone cannot establish the source of files from an unfamiliar computer.

## Connect the library to ComfyUI

Aether stores models under `~/.aether/models` by default. On Windows that is `%USERPROFILE%\.aether\models`. Use `--models` with a private local directory to choose another volume. Each downloaded file receives a short identifier in its basename so similarly named files can coexist. The generated `aether_paths.yaml` points ComfyUI at the appropriate subdirectories without copying large weights.

From a trusted ComfyUI installation with its Python environment active, run the following command. Replace the example path with the absolute configuration path shown by Aether.

```sh
python main.py --listen 127.0.0.1 --port 8188 --disable-auto-launch --disable-all-custom-nodes --disable-api-nodes --disable-metadata --extra-model-paths-config "/absolute/path/to/aether_paths.yaml"
```

ComfyUI 0.50.0 also accepts `--offline` in place of `--disable-api-nodes`. For Linux network isolation, use [the isolated launcher](isolation.md) instead. It supplies the paths file automatically. A separately launched server controls its own network use, history and output storage.

| Workflow | Repository | Required files in that repository |
| --- | --- | --- |
| Image at 512 px | [Stable Diffusion 1.5](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5) | `v1-5-pruned-emaonly.safetensors` |
| Image at 1024 px | [SDXL Base](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0) | `sd_xl_base_1.0.safetensors` |
| Sound | [Stable Audio Open](https://huggingface.co/Comfy-Org/stable-audio-open-1.0) and [T5 Base](https://huggingface.co/google-t5/t5-base) | `stable-audio-open-1.0.safetensors` and T5's `model.safetensors` |
| Video | [Wan 2.1](https://huggingface.co/Comfy-Org/Wan-2.1) | `wan2.1_t2v_1.3B_fp16.safetensors`, `umt5_xxl_fp8_e4m3fn_scaled.safetensors` and `wan_2.1_vae.safetensors` under `split_files` |

The sound starter needs about 5.35 GiB of weights and the video starter about 9.15 GiB. Allow extra room for the runtime, outputs and temporary data. Refresh the template in **Create studio** after installing files. Check that each loader uses the installed filename, including the identifier. The [generation guide](generation.md) covers supported nodes and settings. The image starter can load compatible LoRAs and VAEs from the configured model folders. Scan ComfyUI after adding or moving files.

## Care and troubleshooting

- Keep the model directory private, local and outside source control. The weights, index and paths file persist when a chat is cleared. Aether does not encrypt these files. Use OS disk encryption when needed.
- If no variants appear, check the canonical repository name, access restrictions, supported file types and integrity metadata. A renamed repository can require a new lookup.
- If launch fails, close any existing server on port 8086, check RAM and confirm a current llama-server is installed. Its command-line interface must support `--offline`, `--no-webui`, `--no-cache-prompt` and `--api-key-file`.
- A missing or truncated file is omitted from the inventory. After a hard crash, inspect the dedicated library folder while Aether is closed for incomplete `.part` files and orphaned entries. Aether avoids overwriting conflicting files. An empty directory passed with `--models` provides a clean library without altering the existing one.
- From the developer Git checkout, run `python -m unittest tests.test_models tests.test_image_controls` for offline checks. The tests simulate downloads and runtime behavior. They need no cloud key, GPU or model files.

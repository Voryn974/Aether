# Find and run a local model

Open **Model library**. Aether reads the hardware on this computer and estimates the fit of each example file in the catalog. This step works offline. No GPU is required to try a small GGUF chat model with a CPU build of llama.cpp.

For images, sound or video, start with [File sets](#file-sets). To reuse existing files, see [Import a checkpoint](#import-a-checkpoint), [local LoRAs and VAEs](#use-a-trusted-local-lora-or-vae) or [ComfyUI folders](#connect-the-library-to-comfyui). Open **Tips** for help with the current tab.

![Browse models with estimated fit](screenshots/library.png)

## First local chat

1. Check whether the library detects `llama-server`. If your build does not include it, install a current [llama.cpp release](https://github.com/ggml-org/llama.cpp/releases) for your OS and processor. Put its directory on your user PATH and restart Aether. Keep the runtime and its libraries in a trusted location.
2. In **Privacy & keys**, enable model downloads. Cloud inference can remain disabled. An offline-locked or isolated session must be closed and launched normally first.
3. In **Model library**, look up [Qwen 2.5 0.5B Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF). The `q4_k_m.gguf` variant is about 469 MiB. Review the publisher, license, variant and size, then confirm the download. Choose one complete variant.
4. Turn downloads off. Start the installed model. Aether checks its SHA-256 again, launches llama-server on `127.0.0.1:8086` and confirms that an authenticated one-token chat request succeeds. This is a real inference check with a fixed greeting. It says little about answer quality or long prompts.
5. In **Assistant**, select **llama.cpp** and send a short prompt. If more memory is available, try the 4-bit SmolLM2 1.7B, Qwen 3 4B or Qwen 2.5 Coder 7B variants. Stop the active model before starting a different one or removing its files.

Aether prefers its bundled runtime when present. Otherwise it checks absolute PATH directories, skipping the current working directory and publicly writable directories on POSIX systems. It never auto-installs an executable from a model repository. The managed server uses the [context length you chose](#context-and-answer-length), a single slot, offline mode, disabled web UI and disabled prompt caching, including the server’s separate RAM cache. Its random bearer key travels in a temporary key file during startup and is removed after the check. The server receives a limited environment without provider keys, proxy settings or inherited llama.cpp overrides.

## Context and answer length

Each downloaded chat model starts with a 2,048-token context and answers of up to 512 tokens. The context holds the prompt, recent messages and the answer. A token is often about four characters of English text.

1. In **Model library → Installed**, choose **Context and answer length** beside a chat GGUF. The same controls appear when you choose **Start & test**.
2. Select a context of 2,048, 4,096, 8,192, 16,384 or 32,768 tokens. Aether reads the file’s header and lists only lengths the model supports. A file without readable metadata keeps the default.
3. Select the longest answer to request, from 512 to 4,096 tokens. It can use up to a quarter of the context, so 1,024 tokens needs a 4,096-token context. The model can finish sooner.
4. Check the estimated RAM against the current budget, then choose **Save**. Stop a running model before changing its limits. The choice applies the next time the model starts.

| Context | Prompt limit with the default answer length | Prompt limit with the longest answer |
| --- | --- | --- |
| 2,048 (default) | 6,000 characters | 6,000 characters |
| 4,096 | 14,000 characters | 12,000 characters |
| 8,192 | 30,000 characters | 24,000 characters |
| 16,384 or 32,768 | 32,768 characters | 32,768 characters |

These character limits are approximate. Code and some languages use more tokens for the same text, and a request that exceeds the context fails. The Assistant includes up to six recent turns that fit the remaining space. Longer settings can take much longer on a CPU. Aether waits 10 minutes for an answer at the default context and up to an hour for the longest ones.

A protected profile locks after 15 minutes without interaction by default, and locking stops a reply in progress. Background work does not keep it open. For a long answer, interact with Aether now and then, or choose a longer time in [Profiles](profiles.md).

Committee, Agents and other features use the same saved choice for a downloaded model. Aether stores it by model identifier in `chat-limits.json` in the model library, which profiles on this computer share. Removing a model also removes its entry. Ollama and LM Studio manage their own context.

## Interpreting hardware fit

| Result | Meaning |
| --- | --- |
| Likely | The estimate uses at most 85% of the currently available memory in the relevant pool. |
| Tight | The model could fit if memory is freed, or little headroom remains. Close other workloads first. |
| Unlikely | The file exceeds the free disk budget or estimated memory exceeds capacity. A smaller quantization, resolution or an offloading runtime may help. |
| Unknown | The device lacks a reliable reading, or a component must be evaluated within a complete workflow. |

The built-in catalog uses example sizes captured from public metadata. A new repository lookup checks the current revision and recalculates each file’s estimate. **Browse** shows a size per file. For audio, video and Z-Image, check the [total for the whole set](#required-files-and-disk-space).

- Downloads require space for the file plus a 256 MiB reserve on the volume holding the library. Aether checks space again immediately before writing.
- Chat estimates use the GGUF file size plus the larger of 1 GiB or 25% for the default context and runtime overhead. A longer context adds the extra memory for its key and value cache, calculated from the model’s own dimensions, plus 25%. The estimates assume CPU-capable inference. Actual GPU acceleration depends on the installed llama.cpp build and drivers.
- The bundled x64 renderer on Linux and Windows defaults to CPU. Select a supported GPU in **Create studio**. The library’s CPU estimate for 512 × 512 images uses the checkpoint size plus the larger of 3 GiB or 50%. For other workflows with a GPU detected, image and audio estimates use the checkpoint size plus the larger of 2 GiB or 50% as a rough guide for one image or audio clip. Estimates do not reflect all device overrides, LoRAs or extra VAEs. Apple silicon uses a single shared memory budget. Dedicated VRAM is assessed per device. Aether never pools separate GPUs or adds shared and dedicated memory.
- Aether reads RAM and disk space locally. NVIDIA memory queries use `nvidia-smi` when available. Linux also checks DRM memory counters. Windows can report adapter names and 64-bit memory capacity when drivers supply it. macOS uses the display report from System Information. Missing free VRAM stays unknown. GPU readings may be cached for ten seconds.
- Resolution, batch size, context, encoders, driver support, CPU instructions, architecture and other applications can change the result. Only a successful run tests that particular configuration. A GGUF passing the short startup test can still fail on a longer conversation. Test still images using the on-device renderer or a ComfyUI workflow. Test local sound and video in ComfyUI.

## Check chat speed and plan a committee

Open **Model library → Hardware**. **Local chat** shows the current memory budget and worker slots. **Show installed** locates a file you already have. **Browse example** fills in a repository name and leaves the lookup to you. Review each variant’s size before downloading. A larger file can be slower and is no guarantee of a better answer.

1. With a trusted GGUF installed, choose **Check chat speed**. Select one model and review the short, fixed prompt. The check uses only the managed local llama.cpp server. It leaves chats, instructions and personal files out of the request.
2. Choose **Run chat check**. Aether verifies and loads a temporary model, tests startup, measures up to 48 output tokens, discards the reply and unloads the model. A model that was already running stays loaded, even if you cancel. Use **Unload model → Unload** to free memory without deleting the file.
3. Choose **Check another** to compare different models under similar conditions. **Compare checks** shows the latest 12 results this session. Output tokens per second include prompt processing and local request time. The separate **Verify + load** time includes startup. Response lengths, tokenizers and background activity can change the comparison. **Clear results** removes the readings.
4. To compare models in one round, choose **Plan a committee**, select installed GGUFs and choose **Check fit**. Aether reserves 20% of available RAM or 512 MiB, whichever is greater. It considers up to six local workers, limited by available CPU capacity. If the selection fits only one model at a time, use a consecutive round. If a model exceeds the individual budget, free memory and refresh, or choose a smaller variant.

This plan starts no models and leaves your current selection unchanged. **Open Committee** to choose participants and review the actual run. For images, use **Check render speed** instead. See [render devices](render-devices.md).

## Review storage and remove one model

1. In **Model library → Installed**, choose **Review storage**. Check the managed file totals, paused transfers, protected files and required or missing components of known file sets. **View set** opens the corresponding list.
2. **Possible duplicates** groups records with matching sizes and SHA-256 values. Choose **Verify copies** to reread a group of up to 64 files locally and check each digest. Verification can take time and can be canceled. It never removes a file.
3. Use **Show file** and **File details** to confirm the exact filename and revision. Check other profiles, apps and custom workflows yourself. Aether cannot see their dependencies. The potential saving keeps one copy and excludes linked, running, referenced and known file-set entries. Actual space recovered depends on filesystem sharing and compression.
4. To delete one managed copy, choose **Remove file** and review its impact. If it would break one complete file set, the confirmation says **Remove required file**. An imported checkpoint’s original file stays in place. To delete only unfinished download data, use **Discard** under **Paused downloads**.

Wait for model and download jobs to finish. Unload a running model first and change any saved Committee memberships or project defaults in the current profile. The library protects linked files and files required by several complete sets. If any managed file changes during confirmation, including a copy you planned to keep, Aether stops the removal. Refresh the library and review the remaining files before trying again.

## Public Hugging Face repositories

In **Browse**, enter an exact `owner/repository` such as `Qwen/Qwen3-4B-GGUF` and choose **Look up**. Aether supports public, ungated repositories. It requires a commit ID, the file byte count and the Hub’s LFS SHA-256. It selects standalone little-endian GGUF v2/v3 chat models and identifiable SafeTensors checkpoints or components. It skips sharded weights, pickle checkpoints, executables, model Python code, unsupported paths and unclassified files. Some models require separate converters or loaders and will not appear.

Looking up a repository sends the requested name to Hugging Face. Downloads use the exact commit and filename you selected. Hugging Face, its delivery service and any configured network proxy can observe connection details and the requested assets. Aether sends no hardware readings, prompts or provider keys during these requests. Only an explicit set of HTTPS hosts is accepted. An unrecognized redirect stops the download.

Before installation Aether checks the file format signature, exact byte count and SHA-256 of the complete file, including any previously saved bytes. A matching hash confirms that the file matches the published metadata. It cannot establish trust in the publisher or guarantee the safety of a native file parser. Review model cards and licenses independently, keep runtimes updated and only load models from publishers you trust.

## Resume a download

Use **Stop** to pause a transfer. A network read can take a moment to finish. If the connection drops or you close Aether, any usable partial download stays in the same library. If Aether is forced to close while installing a finished file, that file returns to **Paused downloads** so it can be verified again. Aether never reconnects or starts a new transfer automatically.

1. Open **Model library → Installed** or choose **Review in Installed**. Under **Paused downloads**, check the filename, repository, revision and saved amount.
2. Choose **Review resume**, then **Check revision** or **Enable & check**. This asks Hugging Face for metadata at the original commit, even if a newer revision is available. It does not fetch the remaining weights yet.
3. Review the size still needed, license, destination and SHA-256. Choose **Resume** with the remaining size. If you stopped during verification, choose **Verify and install**. Aether rechecks the complete file without downloading its contents again. Keep 256 MiB of spare disk space beyond the remaining bytes.
4. If the server no longer offers that revision or cannot send the requested byte range, Aether keeps your partial copy. Retry later, or choose **Discard → Discard download** and review a fresh download from **Browse** or **File sets**. Discard works offline and never removes an installed model.

The private `.downloads` directory inside the model library holds unencrypted partial weights and file metadata. Clearing a session does not erase them. They cannot run as installed models. A malformed transfer or failed full-file checksum can require a fresh download. Keep the library on a local volume that supports hard links on macOS and Linux.

## File sets

For a first image, open **Model library → File sets** and leave **Stable Diffusion 1.5** selected. The 3.97 GiB checkpoint contains everything the model needs for a 512 × 512 picture. You can use **On-device image** where available. For another starter, check its engine and total storage below. Already have a full model? [Import a checkpoint](#import-a-checkpoint) or [connect an existing ComfyUI folder](#connect-the-library-to-comfyui).

1. Under **Model and supporting files**, pick a starter. Leave the optional files unchecked for the smallest installation. A checked option must also be installed before you can use the set.
2. Click **Review downloads**. Verify the repository names and choose **Enable & check** or **Check files**. This requests current file details from Hugging Face. It does not download the weights yet. Restart normally first if downloads are locked.
3. Review each file’s publisher, revision, license, destination, size and hardware estimate. Expand **File details** for SHA-256. Allow space for the remaining bytes plus at least 256 MiB. Choose **Download** or **Resume** with the displayed total. **Stop** keeps finished files and usable partial progress. Review again to fetch the rest. A set resumes only exact matches to the current publisher files. For an older revision, [resume the individual file](#resume-a-download).
4. At **Files ready**, choose **Use in studio**. An image set selects the base and the checked extras, replacing previous adapter and decoder selections. If you picked a Fast LCM LoRA, apply the [LCM settings](studio.md#faster-sd-15-or-sdxl-sampling) too. For a ComfyUI starter, [share the library](#connect-the-library-to-comfyui) before generating.
5. You can turn off downloads in **Privacy & keys**. Continue to [your first image](studio.md#make-an-image) or [sound and video](generation.md#images-video-and-sound-with-comfyui).

### Required files and disk space

These are example disk sizes before optional files, cache and output. See [hardware fit](#interpreting-hardware-fit) for memory. The table uses the **local folder / publisher filename**. For Wan and Z-Image the publisher adds `split_files/` before that path. Aether stores each download with a dash and 16 hexadecimal characters before the extension. T5 Base becomes `text_encoders/t5-base-<id>.safetensors`. Use the copy icon on a file row for the actual installed path or its destination folder.

| Set and minimum storage | Local folder and publisher file | Engine |
| --- | --- | --- |
| [Stable Diffusion 1.5](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5) · 3.97 GiB | `checkpoints/v1-5-pruned-emaonly.safetensors` | On-device or ComfyUI |
| [SDXL Base 1.0](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0) · 6.46 GiB | `checkpoints/sd_xl_base_1.0.safetensors` | On-device or ComfyUI |
| [SD Turbo](https://huggingface.co/stabilityai/sd-turbo) · 4.86 GiB | `checkpoints/sd_turbo.safetensors` | On-device or ComfyUI |
| [SDXL Turbo](https://huggingface.co/stabilityai/sdxl-turbo) · 6.46 GiB | `checkpoints/sd_xl_turbo_1.0_fp16.safetensors` | On-device or ComfyUI |
| [Z-Image Turbo](https://huggingface.co/Comfy-Org/Z-Image-Turbo) · 19.27 GiB | `diffusion_models/z_image_turbo_bf16.safetensors` (11.46 GiB)<br>`text_encoders/qwen_3_4b.safetensors` (7.49 GiB)<br>`vae/ae.safetensors` (319.8 MiB) | ComfyUI |
| [FLUX.1 Schnell · FP8](https://huggingface.co/Comfy-Org/Flux-1-Schnell) · 16.05 GiB | `checkpoints/flux1-schnell-fp8.safetensors` | ComfyUI |
| [FLUX.1 Dev · FP8](https://huggingface.co/Comfy-Org/Flux-1-Dev) · 16.06 GiB | `checkpoints/flux1-dev-fp8.safetensors` | ComfyUI |
| [Stable Audio Open](https://huggingface.co/Comfy-Org/stable-audio-open-1.0) and [T5 Base](https://huggingface.co/google-t5/t5-base) · 5.35 GiB | `checkpoints/stable-audio-open-1.0.safetensors` (4.52 GiB)<br>`text_encoders/model.safetensors` (850.3 MiB) | ComfyUI |
| [Wan 2.1 · Text to video](https://huggingface.co/Comfy-Org/Wan-2.1) · 9.15 GiB | `diffusion_models/wan2.1_t2v_1.3B_fp16.safetensors` (2.64 GiB)<br>`text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors` (6.27 GiB)<br>`vae/wan_2.1_vae.safetensors` (242.1 MiB) | ComfyUI |

A set matches the expected repository, filename and destination. The automatic SD Turbo, SDXL Turbo, FLUX.1 and Z-Image profiles also require the exact reviewed publisher files. If a publisher changes one, the set can become unavailable. Renaming a file will not activate a profile. Use all three Z-Image files together.

## Import a checkpoint

1. Find a trusted, complete **SD 1.x, SD 2.x or SDXL** file with its text encoder or encoders, VAE and standard four-channel image model. Use a regular, fully local `.safetensors` file up to 16 GiB with a simple filename such as `landscape-v2.safetensors`. Keep the file and its parent folders free of links. Avoid cloud placeholders and network shares.
2. In **Model library**, click **Import checkpoint**. Check the destination and allow free space for another full copy plus 256 MiB. Click **Choose file to copy** and select the file. No config file or network access is needed.
3. After validation and copying, find **Local import** under **Installed**. Check the SHA-256 in **File details** against a trusted source, then choose **Use in studio**. The importer keeps your original in place. Removing the installed entry deletes only Aether’s copy. If Aether detects a duplicate by hash, use the existing entry in **Installed**.

This route is for conventional complete image checkpoints. Standalone transformers, sharded weights, incomplete or unsupported layouts, LoRAs and VAEs do not qualify. The local hash helps detect later changes and cannot establish who published a file. An imported file stays separate from publisher-backed file sets. Dropping a file directly into `checkpoints` does not register it for on-device rendering.

## Image components

A LoRA changes what a base model draws. A VAE encodes and decodes images. Full checkpoints usually have their own VAE. Start there before adding extras.

| Optional file | Intended base | Disk space |
| --- | --- | --- |
| [Fast LCM](https://huggingface.co/latent-consistency/lcm-lora-sdv1-5) · `loras/pytorch_lora_weights.safetensors` | SD 1.5 | 128.4 MiB |
| [MSE decoder](https://huggingface.co/stabilityai/sd-vae-ft-mse-original) · `vae/vae-ft-mse-840000-ema-pruned.safetensors` | SD 1.x | 319.1 MiB |
| [Pixel art](https://huggingface.co/nerijs/pixel-art-xl) · `loras/pixel-art-xl.safetensors` | SDXL | 162.6 MiB |
| [Fast LCM](https://huggingface.co/latent-consistency/lcm-lora-sdxl) · `loras/pytorch_lora_weights.safetensors` | SDXL | 375.6 MiB |
| [FP16 decoder](https://huggingface.co/madebyollin/sdxl-vae-fp16-fix) · `vae/sdxl.vae.safetensors` | SDXL | 319.1 MiB |
| [Watercolor](https://huggingface.co/gokaygokay/Flux-Watercolor-Strokes-LoRA) · `loras/watercolor_strokes.safetensors` | FLUX.1 Dev | 85.6 MiB |

### Download another LoRA

1. From **Create studio → Image → LoRAs & VAE**, click **Download LoRAs**, or open **Model library → LoRAs**.
2. Filter suggestions by checkpoint family and choose **View LoRAs**, or enter a public `owner/repository`. These actions request public file information when downloads are enabled. For a keyword search, enter 2–80 characters and confirm the search term that Hugging Face will receive.
3. Check the publisher’s intended base, license, trigger words and recommended strength. Choose one compatible `.safetensors` variant, click **Download** and review the destination before confirming.
4. In **Downloaded LoRAs** or **Installed**, click **Use in studio**. Check the adapter and base together under [LoRAs & VAE](studio.md#loras-and-vaes). If ComfyUI cannot see it, share the library and scan again.

### Use a trusted local LoRA or VAE

To download a decoder with SD 1.5 or SDXL Base, choose **LoRAs & VAE → Download VAE**, then check the optional MSE or FP16 decoder in that file set. Confirm the files and choose **Use in studio** to load the selected starter.

For local files, open **Create studio → Image → On-device image → LoRAs & VAE**. Choose **Import LoRA** or **Import VAE** to copy a trusted file into the library. Alternatively, put the file directly in `loras` or `vae` under **Local component folders** and click **Refresh**. For a separate ComfyUI library, see [the folder guide](#connect-the-library-to-comfyui).

On-device components must be standard SafeTensors LoRAs or compatible SD decoders, up to 2 GiB per file. Keep up to 1,024 files at the top level of each folder. Avoid subdirectories, symbolic links, hard links and cloud placeholders. A dash followed by 16 hexadecimal digits before the extension is reserved for managed downloads.

Aether checks tensor headers, byte ranges and the expected layout. For managed downloads it also rechecks SHA-256 when staging on-device components. Verify any local additions yourself. Leave temporary space for one copy of all active components plus 256 MiB. ComfyUI controls its own loading.

On macOS and Linux, use a volume with hard-link support for the import picker. To remove manually added components, close Aether and remove the corresponding copies from their folders. Remove managed downloads through **Installed**. After an interrupted import, check for incomplete `.aether-import-*` folders while Aether is closed.

## Move a library to a disconnected computer

1. On a trusted connected machine, prepare a **dedicated** library with Aether. Use `--models` with a new local path and download only the required models. Record the publisher, file, revision and SHA-256 values from **Installed → File details** separately.
2. Quit the app. Copy the library folder, including the hidden `.index` folder and the matching weights, onto trusted transfer media. Leave out `.downloads`, temporary files, credentials and unrelated data. Respect each model’s license.
3. Copy that library into a new private folder on the offline machine. Keep the same subdirectories and filenames. Run Aether with `--offline --models "/absolute/path/to/models"` or use `./Aether-Isolated --models "/absolute/path/to/models"` on a compatible Linux machine. On Windows, pass the full Windows folder path in quotes.
4. Compare the **File details** hashes with the known values from the publisher before using the models. Aether regenerates its ComfyUI paths file and rehashes managed chat and image models at launch or render time. The metadata travels with the weights. Matching local metadata alone cannot establish the source of files from an unfamiliar computer.

## Connect the library to ComfyUI

Aether uses `~/.aether/models` by default, or `%USERPROFILE%\.aether\models` on Windows. Choose a different private local folder with `--models`. The library includes `aether_paths.yaml`, a generated list of model folders. Sharing it lets ComfyUI read the same weights without making another copy.

1. Install or start a trusted local [ComfyUI](https://docs.comfy.org/installation/desktop). Use **Create studio → Image → ComfyUI → Local ComfyUI service** to match the running server. **Standard** uses `127.0.0.1:8188` and **Desktop** uses `127.0.0.1:8000`. The selected service also applies to Sound, Video and LoRA training.
2. **If your files already appear in ComfyUI**, skip to step 4. For ordinary image models, put standalone `.safetensors` files at the top level of the service’s `models/checkpoints`, `models/loras` and `models/vae` folders. Keep filenames unique across all shared folders. Use Aether’s [managed file sets](#file-sets) for the automatic Turbo, FLUX.1 and Z-Image profiles.
3. **If you downloaded files in Aether**, expand **Set up ComfyUI** in Studio or **Model library → Hardware**. Copy the configuration path and add it to the server’s extra model paths, then restart the server. For a manual or Windows portable install, you can use the displayed command instead. Run it in the indicated folder with the correct Python environment. Close any server already using that port first.
4. In **Image**, choose **Connect ComfyUI**. Select a checkpoint and check any LoRAs and VAE. After adding files, choose **Scan again**. For sound or video, open the corresponding set and choose **Use in studio**. Check the selected service before approval.

For example, this starts a Standard server from its own folder. Replace the path with the absolute path shown by Aether.

```sh
python main.py --listen 127.0.0.1 --port 8188 --disable-auto-launch --disable-all-custom-nodes --disable-api-nodes --disable-metadata --extra-model-paths-config "/absolute/path/to/aether_paths.yaml"
```

Aether does not start or reconfigure an existing Desktop server for you. Switching ports clears the previous service’s scanned selections. ComfyUI 0.50.0 also accepts `--offline` in place of `--disable-api-nodes`. On Linux the [isolated launcher](isolation.md) can provide the paths file automatically and uses Standard only. A separately launched server controls its own network access, history and storage.

## Care and troubleshooting

- Keep the model directory private, local and outside source control. The weights, index and paths file persist when a chat is cleared. Aether does not encrypt these files. Use OS disk encryption when needed.
- If a trusted file is missing from a picker, try a short basename such as `sky-study.safetensors`. Use up to 181 characters before the lowercase extension. Begin with an ASCII letter, digit or underscore. Spaces, periods, parentheses, plus signs and hyphens can follow. Avoid double periods and reserved device names.
- If no variants appear, check the canonical repository name, access restrictions, supported file types and integrity metadata. A renamed repository can require a new lookup.
- If launch fails, close any existing server on port 8086, check RAM and confirm a current llama-server is installed. Its command-line interface must support `--offline`, `--no-webui`, `--no-cache-prompt` and `--api-key-file`.
- A missing or truncated model is omitted from the inventory. After a forced exit, check **Paused downloads** first. Use **Discard** for an incomplete record. Aether avoids overwriting conflicting files. An empty directory passed with `--models` provides a clean library without altering the existing one.
- See [verification notes](verification.md) for tested configurations and limits.

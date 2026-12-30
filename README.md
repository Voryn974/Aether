# Aether

Aether is a desktop AI assistant for Windows, macOS and Linux. Chat with a model on your computer, compare answers from several models or create an image from a prompt and a reference photo. External access starts off. You choose when to use a cloud provider.

**[Install Aether](docs/install.md)** · [What’s new](CHANGELOG.md) · [Roadmap](docs/roadmap.md) · [Linked drafts](docs/linked-actions.md) · [Voice](docs/voice.md) · [Search and quick access](docs/quick.md) · [Profiles](docs/profiles.md) · [Projects](docs/projects.md) · [Appearance](docs/appearance.md) · [Model downloads](docs/models.md) · [Image generation](docs/studio.md) · [Privacy](SECURITY.md)

![Assistant with local-only mode and the Tips panel open](docs/screenshots/tips.png)

**Aether 1.0 release candidate 2** is under review on this branch. The published prerelease is **v1.0.0-rc.1**. Back up your data before testing. Read the [verification status](docs/verification.md) and choose **v0.7.0** under Releases for the stable version.

## Choose a download

In **Releases → v1.0.0-rc.1 → Assets**, select **Base** or **Full** and the file for your computer. The desktop downloads include the interface and Python. Model weights are downloaded separately. The installers and named source archives exclude the project’s test cases.

| Computer | Download | Install |
| --- | --- | --- |
| Windows x64 | `-Windows-x64-Setup.exe` | Run Setup and open Aether from Start. The bundled engines need the Microsoft Visual C++ v14 x64 runtime. |
| Mac, Intel or Apple silicon | `-macOS-universal2.dmg` | Drag the app to Applications. Base requires macOS 14 or later and Full requires macOS 15 or later. |
| Linux x86-64, glibc 2.39+ | `-Linux-x86_64.deb` or `.tar.xz` | Install the Debian package on a compatible system or extract the portable archive and open the launcher. |

[Verify your download](docs/install.md#verify-the-download) before installing. [GitHub artifact verification](docs/attestations.md) starts with 0.3.1. Windows Setup is unsigned. The Mac app has an ad-hoc signature and lacks Apple notarization. Keep system protections enabled if your computer blocks it. Bundled Mac inference needs Apple silicon, and the bundled image engine needs macOS 26 or later. Intel Macs can use compatible separately installed local services or cloud APIs.

**Base** includes Assistant, Projects, Model library, Create studio, Committee, Agents, Inbox, Obsidian, Market desk, Usage, Appearance, Custom instructions and privacy controls.

<!-- full:start -->
**Full** adds [Today and Calendar](docs/planner.md), habits, focus, [nutrition and water](docs/nutrition.md), [English nutrition label scanning](docs/label-parsing.md), [meal planning](docs/meals.md), [workouts](docs/workouts.md), [activity and recovery](docs/insights.md) and a [journal](docs/journal.md). Full opens on Today. Choose **Assistant** in the rail for the AI workspace.

![Today with sample activities, meals and hydration](docs/screenshots/full-today.png)

Optional [iOS](companions/ios/README.md) and [Android](companions/android/README.md) companion source projects in the Full source ZIP read selected Apple Health or Health Connect records. Check the individual rows and choose a protected `.aetherhealth` file or a plain CSV. On the computer, open **Insights → Sources**. For a protected file, use **Enter key first** before switching apps on the phone, or **Choose transfer** if the file is already on your computer. [Review the records](docs/insights.md#encrypted-phone-transfer) before importing. The phone projects require their own builds. Watch data must first reach the phone’s health store. Transfers start when you request them.
<!-- full:end -->

For contributors, the [build guide](docs/build.md) explains how to run from source and build the two editions. A Git checkout defaults to Full.

## Try the 1.0 candidate

- **Move by keyboard.** Press **F6** to move between panes and **Shift+F6** to go back. In [Assistant](docs/quick.md#move-between-panes), move between the conversation and your message without tabbing through every reply.
- **Review agent drafts.** In [Agents](docs/agents.md), keep reading the task as a draft finishes. Choose **Read draft** when you are ready.
- **Review permissions.** In [Privacy & keys](docs/privacy.md), change a switch without losing another field you were editing. Turning Cloud APIs off disconnects your keys. Keys you keep on this device reconnect when you turn it on again.
- **Check recovery.** Use a separate test profile for the candidate. Keep a backup from before you upgraded. [Check the file](docs/profiles.md) and try a restore into a fresh profile before relying on it.

## Keep your work together

- Open **[Projects](docs/projects.md) → New project**. Give it a name, then choose **New project chat**. Use the folder beside a conversation to move it into a project. Moving a chat preserves its draft. You choose what context to share on each message.
- **Standard** keeps conversations and projects in memory for the session. For encrypted storage, create a [protected profile](docs/profiles.md). Turn on **Save new Assistant conversations** separately to keep completed chats.
- Before an upgrade, save a protected profile backup. On the locked picker, choose **Restore**, enter the password and select **Check backup**. A check leaves the workspace locked. To try a complete restore, give the copy a new name.
- In **[Agents](docs/agents.md) → Activity**, check the current task, model and status for each role. Add a private note, stop a task or inspect a draft. Use **Save to project** beside a task or draft to review a separate copy. The clock in the window header shows activity without leaving the page.

## See which model replied

In **Assistant**, choose one model and send a message. Switching models for the next message keeps earlier replies labeled. Select the icons beside a chat to see the full names, local or cloud status and reply counts. Drafts and failed requests add no icons.

Use **Compare** for separate replies to one prompt. **Committee** lets selected models review and combine answers.

![Three separate messages answered by three different models in a fictional chat](docs/screenshots/stacked-chat.png)

## Follow along in the app

Choose **Tips** in the top bar or press **F1**. Keep the panel open as you move between pages. The steps change with the active tab, model and generation mode. In Assistant, **Select model → Tips** shows how to connect a model without closing the menu. Press **Escape** to dismiss the panel. The instructions work offline and never read your prompts or drafts.

<!-- tips:start -->
<!-- Generated with node scripts/update_guide.mjs -->

## Assistant and model setup

### Add a local chat model

1. Open Model library → Hardware. Check free memory, disk and the chat engine.
2. In Browse → Chat, choose Qwen 2.5 · 0.5B → View files. Approve model downloads when asked. Cloud APIs can stay off.
3. Check the publisher and license. Download one complete GGUF variant such as Q4_K_M. Aether puts it in gguf/.
4. In Installed, choose Start & test. When it passes, Assistant selects the model. Type a message and press Enter.

Keep **Model downloads** off after installation if you want to stay local. The [model guide](docs/models.md) covers hardware estimates and moving a library to a disconnected computer.

<details>
<summary>Chat with your selection</summary>

1. Use the model menu to switch models. Compare sends one prompt to several selected models.
2. Select the icons beside a chat for the full model names, where they ran and how many replies each contributed.
3. Choose Use in… on a reply or select a passage first. Review the text and destination before creating a draft.
4. Choose Session context to include recent messages with a local model. Cloud models get only the reviewed prompt unless you turn on Cloud context and approve the earlier messages shown.
5. Choose Search to jump to an earlier reply or draft. Start a query with > to show actions only.
6. Press Shift+F6 from the message box to review the conversation. Press F6 to return to your draft.
7. Press Enter to send or Shift+Enter for a new line. Save anything you need before you clear the session.

</details>

<details>
<summary>Use project references and approved memory</summary>

1. Choose New project and optionally add a brief and a default chat model. Start the model or connect the provider separately.
2. Add a note or review a UTF-8 text or Markdown snapshot. Use in Studio opens a draft for image generation or speech.
3. Use Save to project in Agents to review a task or selected draft text as a project note. In Standard, notes last only for this session.
4. Choose New project chat. In Assistant, select the folder icon and check only the references you want for your next typed message.
5. Use the folder beside New chat for a project chat. In Projects → Chats or the sidebar, choose the folder beside an existing chat to move it. The model icons show which models replied.
6. For cloud models, enable Allow cloud review for these items, then send and review the complete request.
7. Highlight a reply excerpt and choose Save excerpt to memory. Edit and approve it for General or one project. Choose Forget memory to remove it.
8. For one project, choose Export project. Expand each item, check what to include and review the selection. Choose a new transfer password and store it separately.
9. Open transfer reads a local .aetherproject file for review. Choose a separate project or add items to a matching one. Use Keep both for individual conflicts. Exact duplicates are skipped.
10. Only completed, saved turns can travel. Turn on chat saving in both protected profiles to include them. Standard holds imported project text for this session only.

</details>

<details>
<summary>Use the voice assistant</summary>

1. Run a trusted whisper-server on 127.0.0.1:8178. Choose the microphone beside Send and allow access for this session.
2. In Push to talk, hold the button and release it to put a transcript in your draft. Review the text before sending.
3. For Hands-free or Wake phrase, select one local chat model first. Say the phrase and question together. All detected clips reach the local recognizer.
4. Close the dialog to stop listening and reading aloud. Voice sessions end after ten minutes.
5. If microphone access changes, check your system settings. Start a fresh session to try again.

</details>

<details>
<summary>Connect Ollama or LM Studio</summary>

1. Load a chat model in Ollama on port 11434 or start the LM Studio local server on port 1234.
2. In Assistant, open Select model and scan the matching service. Aether connects only to this computer.
3. Pick a model and choose Use model. Separately installed services manage their own network access.

</details>

<details>
<summary>Connect a cloud model</summary>

1. In Privacy & keys, turn on Cloud APIs. Add your own key for the provider you want.
2. Expand its chat models. Refresh from provider or add the exact API model ID available to your account.
3. In Assistant, open Select model and choose the provider and model. Adjust reasoning effort when supported.
4. Use Check sensitive data to preview possible redactions locally. Apply them or edit the text yourself. Review the final copy before Send once. Providers can retain data and charge for requests.

</details>

<details>
<summary>Set response preferences</summary>

1. Choose a preset such as Professional or No emojis, or write your own rules.
2. Decide whether to apply them to cloud models and creative prompts. Keep secrets out of instructions.
3. Choose Save and enable the first time, or Save instructions to update your rules. Check the preview before sharing anything externally.

</details>

<details>
<summary>Choose a model</summary>

1. Check Hardware for available memory and storage. Fit estimates depend on the runtime and settings.
2. Use Browse for one model or File sets for a complete media starter. You can also enter a public Hugging Face owner/repository.
3. View files and check the variant, license and download size. Each approved file goes into its own model folder.
4. Open Installed to run a chat model or use a media model in Studio.

</details>

<details>
<summary>Check this computer</summary>

1. Refresh hardware after closing other workloads. Check free disk, memory and the detected engines.
2. Compare estimated fit with current free memory. A larger canvas, context or batch can use more.
3. Check chat speed runs a fixed local prompt on an installed GGUF after approval. Use Check another to compare results. Unload model frees RAM and keeps the file.
4. Choose Plan a committee, select GGUFs and use Check fit to compare simultaneous and consecutive runs without launching models.
5. Choose Check render speed. Select an installed SD checkpoint, a CPU or GPU and a size, then approve Run local check.
6. Compare devices at the same size with the same model. Cancel any time. The check discards its temporary image.
7. Review results in Studio under Render device. ComfyUI handles its own hardware selection.

</details>

<details>
<summary>Use installed models</summary>

1. For a chat GGUF, choose Start & test. Stop a running model before switching to another GGUF.
2. Choose Context and answer length for longer chats and replies. Check the estimated RAM before saving. The change applies the next time the model starts.
3. For an image checkpoint, choose Use in studio. For a split model, open its File set and finish missing downloads.
4. File details shows the saved path and checksum. Keep the generated filenames intact.
5. Review storage shows dependencies and possible duplicates. Verify copies checks matching files locally. Show file locates a copy without deleting it.
6. Check other profiles and external workflows before choosing Remove file. Unload active models and edit saved references first.
7. For a paused file, choose Review resume → Check revision. Review the remaining size and choose Resume. Discard removes saved bytes offline.

</details>

## Create studio

Describe a scene or add a starting image. Use the built-in controls for local images, or connect a separate trusted ComfyUI installation. The starters build the workflow for you.

![Image prompt, starting image and settings in Create studio](docs/screenshots/studio-controls.png)

### Install a file set

1. Select a starter to see its required files. Check optional LoRAs or a replacement decoder only if you want them.
2. Choose Review downloads. Approve the repository lookup, then check each exact file, size, license and destination.
3. Confirm the download. If you stop, finished files remain installed. Review the set again to resume eligible files and get missing ones.
4. Aether adds a file ID to the saved name. Keep it intact. You can find the path later in Installed → File details.
5. Choose Use in studio to load your selection. With ComfyUI, share the folders and connect before rendering.

### Make an image

1. Open Model library → File sets. Stable Diffusion 1.5 needs one complete checkpoint. Its text encoder and decoder are included.
2. Choose Use in studio. With On-device image, select the CPU or an available GPU. With ComfyUI, select the local service and connect.
3. For an optional local benchmark, choose Check render speed. Use this device and size applies only those two settings.
4. Describe the subject, composition and light. Use Add starting image under the prompt for an optional reference.
5. Choose Generate image, review the settings and approve. Save the results you want to keep.

### Required files and optional extras

Choose **one** starter. The table counts required files only. Leave room for working files and review the live download size. Expand a starter below the table to see each file’s path in the publisher’s repository and its destination folder on your computer.

| Starter | Required | Approx. size | Local engine |
| --- | ---: | ---: | --- |
| Stable Diffusion 1.5 | 1 | 4.0 GiB | On-device or ComfyUI |
| SDXL Base 1.0 | 1 | 6.5 GiB | On-device or ComfyUI |
| SD Turbo | 1 | 4.9 GiB | On-device or ComfyUI |
| SDXL Turbo | 1 | 6.5 GiB | On-device or ComfyUI |
| Z-Image Turbo | 3 | 19.3 GiB | ComfyUI |
| FLUX.1 Schnell · FP8 | 1 | 16.1 GiB | ComfyUI |
| FLUX.1 Dev · FP8 | 1 | 16.1 GiB | ComfyUI |
| Stable Audio Open | 2 | 5.4 GiB | ComfyUI |
| Wan 2.1 · Text to video | 3 | 9.2 GiB | ComfyUI |

<details>
<summary>Stable Diffusion 1.5</summary>

Use one full checkpoint for 512 px images. Its built-in decoder is enough to get started.

| Component | Publisher repository | Publisher file | Aether folder | Size |
| --- | --- | --- | --- | ---: |
| Complete checkpoint (required) | [stable-diffusion-v1-5/stable-diffusion-v1-5](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5) | `v1-5-pruned-emaonly.safetensors` | `checkpoints/` | 4.0 GiB |
| Fast LCM LoRA (optional) | [latent-consistency/lcm-lora-sdv1-5](https://huggingface.co/latent-consistency/lcm-lora-sdv1-5) | `pytorch_lora_weights.safetensors` | `loras/` | 128.4 MiB |
| MSE decoder (optional) | [stabilityai/sd-vae-ft-mse-original](https://huggingface.co/stabilityai/sd-vae-ft-mse-original) | `vae-ft-mse-840000-ema-pruned.safetensors` | `vae/` | 319.1 MiB |

</details>

<details>
<summary>SDXL Base 1.0</summary>

Start with the full checkpoint. Try 1024 × 1024 if your device has enough memory.

| Component | Publisher repository | Publisher file | Aether folder | Size |
| --- | --- | --- | --- | ---: |
| Complete checkpoint (required) | [stabilityai/stable-diffusion-xl-base-1.0](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0) | `sd_xl_base_1.0.safetensors` | `checkpoints/` | 6.5 GiB |
| Pixel art LoRA (optional) | [nerijs/pixel-art-xl](https://huggingface.co/nerijs/pixel-art-xl) | `pixel-art-xl.safetensors` | `loras/` | 162.6 MiB |
| Fast LCM LoRA (optional) | [latent-consistency/lcm-lora-sdxl](https://huggingface.co/latent-consistency/lcm-lora-sdxl) | `pytorch_lora_weights.safetensors` | `loras/` | 375.6 MiB |
| FP16 decoder (optional) | [madebyollin/sdxl-vae-fp16-fix](https://huggingface.co/madebyollin/sdxl-vae-fp16-fix) | `sdxl.vae.safetensors` | `vae/` | 319.1 MiB |

</details>

<details>
<summary>SD Turbo</summary>

SD 2.x · 512 × 512, 2 steps, CFG 1, Euler and Simple. Includes the text encoder and decoder.

| Component | Publisher repository | Publisher file | Aether folder | Size |
| --- | --- | --- | --- | ---: |
| Complete checkpoint (required) | [stabilityai/sd-turbo](https://huggingface.co/stabilityai/sd-turbo) | `sd_turbo.safetensors` | `checkpoints/` | 4.9 GiB |

</details>

<details>
<summary>SDXL Turbo</summary>

512 × 512, 2 steps, CFG 1, Euler ancestral and Simple. Includes both encoders and the decoder.

| Component | Publisher repository | Publisher file | Aether folder | Size |
| --- | --- | --- | --- | ---: |
| Complete checkpoint (required) | [stabilityai/sdxl-turbo](https://huggingface.co/stabilityai/sdxl-turbo) | `sd_xl_turbo_1.0_fp16.safetensors` | `checkpoints/` | 6.5 GiB |

</details>

<details>
<summary>Z-Image Turbo</summary>

ComfyUI · 9 steps, CFG 1. The three files work together. Use the matching Qwen encoder and decoder.

| Component | Publisher repository | Publisher file | Aether folder | Size |
| --- | --- | --- | --- | ---: |
| Image model (required) | [Comfy-Org/Z-Image-Turbo](https://huggingface.co/Comfy-Org/Z-Image-Turbo) | `split_files/diffusion_models/z_image_turbo_bf16.safetensors` | `diffusion_models/` | 11.5 GiB |
| Qwen 3 text encoder (required) | [Comfy-Org/Z-Image-Turbo](https://huggingface.co/Comfy-Org/Z-Image-Turbo) | `split_files/text_encoders/qwen_3_4b.safetensors` | `text_encoders/` | 7.5 GiB |
| Image decoder (required) | [Comfy-Org/Z-Image-Turbo](https://huggingface.co/Comfy-Org/Z-Image-Turbo) | `split_files/vae/ae.safetensors` | `vae/` | 319.8 MiB |

</details>

<details>
<summary>FLUX.1 Schnell · FP8</summary>

ComfyUI · 4 steps. This all-in-one file includes CLIP-L, T5-XXL and the decoder.

| Component | Publisher repository | Publisher file | Aether folder | Size |
| --- | --- | --- | --- | ---: |
| Complete checkpoint (required) | [Comfy-Org/Flux-1-Schnell](https://huggingface.co/Comfy-Org/Flux-1-Schnell) | `flux1-schnell-fp8.safetensors` | `checkpoints/` | 16.1 GiB |

</details>

<details>
<summary>FLUX.1 Dev · FP8</summary>

ComfyUI · 20 steps, guidance 3.5. Includes the encoders and decoder. Check the non-commercial license.

| Component | Publisher repository | Publisher file | Aether folder | Size |
| --- | --- | --- | --- | ---: |
| Complete checkpoint (required) | [Comfy-Org/Flux-1-Dev](https://huggingface.co/Comfy-Org/Flux-1-Dev) | `flux1-dev-fp8.safetensors` | `checkpoints/` | 16.1 GiB |
| Watercolor LoRA (optional) | [gokaygokay/Flux-Watercolor-Strokes-LoRA](https://huggingface.co/gokaygokay/Flux-Watercolor-Strokes-LoRA) | `watercolor_strokes.safetensors` | `loras/` | 85.6 MiB |

</details>

<details>
<summary>Stable Audio Open</summary>

ComfyUI · Pair the audio checkpoint with the T5 text encoder for the Sound starter.

| Component | Publisher repository | Publisher file | Aether folder | Size |
| --- | --- | --- | --- | ---: |
| Audio checkpoint (required) | [Comfy-Org/stable-audio-open-1.0](https://huggingface.co/Comfy-Org/stable-audio-open-1.0) | `stable-audio-open-1.0.safetensors` | `checkpoints/` | 4.5 GiB |
| T5 Base text encoder (required) | [google-t5/t5-base](https://huggingface.co/google-t5/t5-base) | `model.safetensors` | `text_encoders/` | 850.3 MiB |

</details>

<details>
<summary>Wan 2.1 · Text to video</summary>

ComfyUI · Use the 1.3B text-to-video model, its UMT5 encoder and its decoder together.

| Component | Publisher repository | Publisher file | Aether folder | Size |
| --- | --- | --- | --- | ---: |
| Video model (required) | [Comfy-Org/Wan-2.1](https://huggingface.co/Comfy-Org/Wan-2.1) | `split_files/diffusion_models/wan2.1_t2v_1.3B_fp16.safetensors` | `diffusion_models/` | 2.6 GiB |
| UMT5 text encoder (required) | [Comfy-Org/Wan-2.1](https://huggingface.co/Comfy-Org/Wan-2.1) | `split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors` | `text_encoders/` | 6.3 GiB |
| Video decoder (required) | [Comfy-Org/Wan-2.1](https://huggingface.co/Comfy-Org/Wan-2.1) | `split_files/vae/wan_2.1_vae.safetensors` | `vae/` | 242.1 MiB |

</details>

### Where the files go

Use **Tips → Model folders on this device** in Assistant, Model library or Create studio to copy the actual paths. The default library is `~/.aether/models` on macOS and Linux or `%USERPROFILE%\.aether\models` on Windows.

| Folder | Contents |
| --- | --- |
| `gguf/` | Chat models. Use Download and Start & test so Aether can verify and register the file. |
| `checkpoints/` | Complete image or audio models. Use Download or Import checkpoint for supported local SD files. |
| `loras/` | Optional image adapters. Match the checkpoint family. You can import a trusted .safetensors file here. |
| `vae/` | Decoders. A complete checkpoint usually includes one. Use the specified VAE for split models. |
| `diffusion_models/` | Separate Z-Image or Wan model weights. These need the matching encoder and decoder. |
| `text_encoders/` | Qwen, T5 or UMT5 weights used by the corresponding media starter. |
| `clip_vision/` | Image encoders for compatible external workflows. |
| `controlnet/` | Control weights for compatible external workflows. |

Each downloaded filename includes a 16-character identifier. For example, the T5 Base encoder `model.safetensors` is saved as `text_encoders/t5-base-<id>.safetensors`. Keep the generated names and `.index/` intact. Use **Installed → File details** to find a saved file. To [share the folders with ComfyUI](docs/models.md#connect-the-library-to-comfyui), use the generated `aether_paths.yaml` and restart the service.

### Studio controls

<details>
<summary>Add a reference image</summary>

1. In Image, use On-device image or a ComfyUI starter. Choose Add starting image below the prompt and select a PNG, JPEG or WebP.
2. Match aspect ratio to reduce stretching. Lower Denoise strength preserves more of the original image.
3. With the ComfyUI starter, open Edit & guide. Inpaint changes the painted area. Outpaint extends an edge. Finish only resizes or cleans up the whole image without diffusion.
4. Use Scan edit models for optional local upscalers or up to three ControlNet guides. Check the model family and guide type before approving.
5. Generate and review. Use as input starts another variation from a result. Remove clears the current starting image.
6. ComfyUI retains copies of each submitted source, mask and guide in its input folder. Cloud image requests here use text only.

</details>

<details>
<summary>Connect ComfyUI</summary>

1. Start a trusted ComfyUI installation locally. Standard normally uses port 8188 and Desktop uses 8000.
2. If you downloaded files in Aether, open Model library → Hardware → Set up ComfyUI. Use the generated aether_paths.yaml with a local server, then restart it.
3. In Create studio → Image, choose ComfyUI and the matching service. Select Connect ComfyUI, or scan again after adding files.
4. Pick the model, enter your prompt and review the request. ComfyUI manages its own GPU, history and output folder.

</details>

<details>
<summary>Pick a matching LoRA</summary>

1. Check the base model family. A FLUX.1 adapter cannot be used with SDXL.
2. In Model library → LoRAs, filter the catalog or search by keyword. Review the public search term before sending it.
3. Download a matching SafeTensors file. In Studio, open LoRAs & VAE and choose Add LoRA. Use Download VAE for SD 1.5 or SDXL Base.
4. Adjust each weight. Known mismatches are blocked. Check the publisher’s model card before approving an unknown pairing.

</details>

<details>
<summary>Use SD Turbo or SDXL Turbo</summary>

1. In File sets, choose the exact Turbo variant. The tuned controls appear for a recognized checkpoint.
2. Start at 512 × 512, 2 steps and CFG 1 with no negative prompt. SD Turbo uses Euler and SDXL Turbo uses Euler ancestral. Both use Simple.
3. Try 1–4 steps. For a starting image, steps multiplied by denoise strength must be at least 1. For example, use 2 steps with 50% or more.
4. Use Advanced for fine control or Reset Turbo to restore the preset.

</details>

<details>
<summary>Use Z-Image Turbo</summary>

1. In File sets, install the BF16 image model, Qwen 3 4B text encoder and matching VAE. Allow about 19.3 GiB on disk plus working space.
2. Share the library, restart ComfyUI and scan it. The starter appears when all three managed files are visible.
3. Start at 1024 × 1024, 9 steps, CFG 1 and RES multistep. Use Advanced to adjust seed or steps. Review all three filenames before sending.

</details>

<details>
<summary>Use FLUX.1</summary>

1. Choose the complete Schnell or Dev FP8 file from File sets. Both contain the encoders and VAE. Check the license.
2. Share the library with ComfyUI and rescan. Select the recognized checkpoint in Studio.
3. Try 4 steps for Schnell or 20 steps and guidance 3.5 for Dev. Use matching LoRAs and dimensions divisible by 16.

</details>

<details>
<summary>Use an LCM accelerator</summary>

1. In File sets, select the Fast LCM LoRA that matches Stable Diffusion 1.5 or SDXL Base.
2. After Use in studio, choose Simple → Set up fast LCM rendering → Apply LCM. Selecting the LoRA alone leaves the existing sampler in place.
3. Check for the LCM sampler, Normal scheduler, 6 steps, guidance 1 and LoRA weight 1 before generating.

</details>

<details>
<summary>Compare image settings</summary>

1. Switch to Advanced for seed, step and sampler controls supported by your model. A fixed seed helps compare settings.
2. Set Iterations and choose what to vary. Use Wildcards to pick text from a local list for each seed.
3. In LoRAs & VAE, select compatible adapters and an optional decoder where supported. Review each take before rendering.

</details>

<details>
<summary>Queue and compare images</summary>

1. Review a local image and choose Render locally or Send to ComfyUI. Prepare the next prompt, then Add to queue. Each batch keeps its own inputs.
2. Use Earlier or Later to change the order. Pause queue takes effect after the current image. If a job fails, choose Review retry and check the remaining images.
3. Open Gallery to find an output by prompt, seed or model. Choose Compare on two images, then Compare images. Wipe reveals parts of each picture with a slider.
4. Use Save preset under a local starter image. Prompts are optional. Apply it from Presets, then review the device, source and LoRAs.
5. Save outputs before clearing or closing. When the gallery fills, save and remove outputs and choose Resume queue. A favorite lasts for this session.

</details>

<details>
<summary>Train a local LoRA</summary>

1. Use a trusted local ComfyUI with the built-in training nodes and a supported SD 1.5 or SDXL checkpoint.
2. Place images you have rights to use in a dedicated ComfyUI folder such as input/MySet/. The entire folder is used.
3. In LoRAs & VAE, choose Train LoRA → Scan local trainer. Check caption, resolution, steps, rank, precision and learning rate.
4. Review the run before starting. Training can use substantial memory. Import the resulting SafeTensors adapter from ComfyUI’s output folder.

</details>

<details>
<summary>Generate speech</summary>

1. Choose a provider and voice. Local speech uses the Mac voice service or an installed eSpeak NG engine.
2. Enter the exact words to read aloud. Custom response instructions do not change spoken scripts.
3. Generate, play back the result and use Save as to keep it.

</details>

<details>
<summary>Generate sound</summary>

1. In File sets, choose Stable Audio Open and review the checkpoint and T5 Base encoder.
2. Share both folders with ComfyUI and select the service in Sound. Use the starter and describe the sound.
3. Review the workflow, generate and save the clip. Sound uses local ComfyUI. For cloud voices, choose Speech.

</details>

<details>
<summary>Generate video</summary>

1. In File sets, install the Wan 2.1 text-to-video model, UMT5 encoder and Wan VAE.
2. Share those folders with ComfyUI. In Video, select the service and describe the scene and camera movement.
3. Review the starter and save the result. Video can take significant time and memory.

</details>

<details>
<summary>Create with a cloud API</summary>

1. Enable Cloud APIs in Privacy & keys and add a key for a provider that supports this media type.
2. Select the provider and an available model. Enter a prompt or speech script. Local checkpoints and LoRAs stay on your device.
3. Review the submitted text, destination and potential cost before sending once.

</details>

See the [Studio walkthrough](docs/studio.md), [queue and gallery](docs/studio.md#manage-the-image-queue), [image editing](docs/image-edits.md), [CPU and GPU settings](docs/render-devices.md), [local LoRA training](docs/training.md) and [media guide](docs/generation.md).

## Tips for the other pages

<details>
<summary>Get started with Aether</summary>

1. Open Assistant to choose a chat model or Create studio to generate media.
2. Press Ctrl+K or Command+K to find chats, pages and commands. Use the arrow keys, Enter to open and Escape to close.
3. Press Ctrl+Shift+Space or Command+Shift+Space inside Aether to float the same chat or restore the workspace.
4. Choose Tips or press F1 to see steps for the page you are on. Press Escape to close Tips.
5. Press F6 or Shift+F6 to move between visible panes. Tab moves between controls in a pane.
6. Use What’s new to read about features, fixes and known issues included with this version.
7. Choose Updates to look for a newer version. Aether contacts GitHub only when you ask, or once a day if you turn that on.

</details>

<details>
<summary>Compare and refine answers</summary>

1. Open the model count dropdown, select participants and choose Done. Set effort where supported. Groups save reusable selections.
2. Use Budget to enter provider prices, optional model overrides and a round limit. Expand the estimate to review planned cloud calls.
3. Enter one question and choose Ask committee. If memory is tight, review the warning and choose Run consecutively.
4. Choose Review on a reply to rate it, weight its model or write private feedback. The Review board ranks included replies and works before revealing names.
5. Choose Add claim to link exact passages. Mark support or disagreement and check an independent source yourself. Consensus does not verify a claim.
6. Choose Debate to assign roles and edit the context. Add review summary includes ratings and source references. Every pass requires a new approval.
7. Choose one answer or tick Include on several replies. Combine & refine lets you select the writer and review the synthesis.

</details>

<details>
<summary>Work with an agent</summary>

1. Select a role or choose Add agent. Set its instructions and choose a model.
2. Enter a task and choose Generate draft. Review what the agent proposes.
3. Choose Read draft to jump to the result. From Generate again, press Shift+Tab and then Enter.
4. Choose Save to project beside a task or draft. Select a passage first for an excerpt. Pick a project, edit the copy and choose Save note.
5. Use Hand off → Add to prompt to give another role selected text for review.

</details>

<details>
<summary>Organize the agent canvas</summary>

1. Choose an agent on Canvas to see its role and model. Add agent creates another role.
2. Generate a draft for the selected role. Use Hand off to pass the reviewed draft to another agent.
3. Save to project lets you keep a task or draft excerpt as an editable note. Check where it will be stored before you save.
4. Reset zoom to 100% or switch to Map to find a role.

</details>

<details>
<summary>See what’s running</summary>

1. Open Activity in the Agents toolbar. Filter by workspace or status, or search for an agent, task or personal note.
2. Open agent returns to the role and its draft. Stop requests cancellation. The pencil adds a session-only note that never enters a model prompt.
3. Use the clock in the window header to check progress without leaving the current tool. Clear recent removes finished activity records only.

</details>

<details>
<summary>Draft a reply</summary>

1. Enable Inbox connections in Privacy & keys. Choose Connect, select a service and refresh interval, then Connect & refresh.
2. In Search, turn on Inbox to include messages already loaded from connected accounts. This choice resets when Search closes.
3. Open a message. Set Context & tone, select a model and choose Generate reply. For your own text, choose Refine my draft.
4. Review the suggestion before Use suggestion. Copy draft and send it in your messaging app.

</details>

<details>
<summary>Work with Obsidian</summary>

1. Choose vault folder and select a trusted local Markdown vault. Open Notes or Graph.
2. Search for a title, folder or tag. Select a note to read its links and backlinks.
3. For a workspace search, press Ctrl+K or Command+K and opt into Obsidian for that search.
4. Use Ask about this note or include up to six notes. Review any text you send to a model.

</details>

<details>
<summary>Link two notes</summary>

1. In Graph, select the source note and choose Link notes.
2. Select the destination node. Check the proposed link and source file.
3. Choose Add link to write the change. Use the reader to inspect the link.

</details>

<details>
<summary>Ask the research team</summary>

1. Use Assign models to pick one model for all six roles or assign each role manually. Choose Done.
2. Describe your research question. Review research shows the sources, model calls and permissions before approval.
3. Approve the plan to fetch supported market data. Review follow-ups separately. AI-generated information is not financial advice.

</details>

<details>
<summary>Track a paper scenario</summary>

1. Choose a market and refresh data once or start a refresh interval. Check the source and time.
2. Open a new simulation, review the assumptions and choose Record simulation.
3. Review outcomes in the journal. This is paper trading only. AI-generated information is not financial advice.

</details>

<details>
<summary>Understand session usage</summary>

1. Run a request and return to Session to see calls and reported or estimated tokens.
2. Choose Set rates and Apply rates to estimate costs. Confirm actual charges with your provider.
3. Clear usage removes the session counts and rates.

</details>

<details>
<summary>Check system load</summary>

1. Use Refresh to update this computer’s hardware readings.
2. For live readings, expand This device in the sidebar. It shows RAM, VRAM, GPU usage and temperature where your system reports them.
3. Compare available memory while models are running. Stop unused models or lower image resolution if space is tight.

</details>

<details>
<summary>Control external access</summary>

1. Enable only what you need. Cloud APIs, downloads, Inbox connections and market data have separate switches.
2. In Cloud access by feature, choose Block to keep a feature local. Ask first still requires your approval.
3. You can change a switch without leaving the keyboard. Press Space to toggle it and Escape to cancel a review.
4. Keep keys on this device saves each key in your OS credential store and reconnects it when you turn on Cloud APIs. Delete a key with the button beside its field.
5. Open Request monitor to see which hosts Aether tried to contact. Lock for session blocks new external requests until restart. Use OS isolation to restrict separate services too.
6. Save your work before choosing Clear session. Standard loses its projects and chats. The last page you choose while clearing opens when the reset finishes.
7. To check a backup without opening a profile, use Restore on the lock screen. Enter the backup password and choose Check backup.

</details>

<details>
<summary>Customize your workspace</summary>

1. Open Appearance and choose a window mode and accent. Semi-transparent adds an opacity control.
2. Choose a background or a local image and adjust strength and blur. Transparent mode hides the background.
3. Colors lets you adjust surfaces, text, borders and both accents. Aether adapts shades for contrast while keeping your picks.
4. Use Layout to change fonts, spacing, corner radius and surface opacity. Backdrop controls cropping, color effects and optional motion.
5. Try a starting point in Saved or name your own theme. JSON exports omit names, local pictures and other presets.
6. Undo a change or choose Cancel to return to your saved look. Reset restores the defaults while keeping your collection.
7. Select Save changes to keep these settings on this device.
8. Choose Customize menu beside the Aether name to show, hide or reorder the pages in the menu. Hidden pages still open from Search.
9. Choose Search → Keyboard & layout to adjust session density or opt into the Windows shortcut. Drag the sidebar edge on wide screens.

</details>

<!-- full:start -->
### Full edition

<details>
<summary>Plan today</summary>

1. Type a task, food or water entry into Quick entry and choose Add. Review the proposed changes. Use “every day” or “every Monday” to repeat an event.
2. Choose Customize to show, hide or reorder widgets. Save layout applies the change to every date.
3. Daily briefing opens a local overview. Brief with AI uses open event times and optional titles. Review the prompt before approving.
4. Use the sparkle control to plan with a local or cloud model. Check the entries before saving.
5. Open Assistant from the rail for chat, model downloads and creative tools.
6. Clear session keeps planner entries. Erase planner affects only the open workspace. Other profiles and saved backups stay unchanged.

</details>

<details>
<summary>Schedule an event</summary>

1. Pick the day and select New event. Choose the time and optional repeat schedule, then Add to calendar.
2. Choose Review overlaps to try a later time. Save a new time or confirm that you want to keep an overlap.
3. Use Ctrl+K or Command+K to find calendar events, workouts and meal plans by name or date. Open a result to jump to its day.
4. For a proposed schedule, use Plan with AI → Generate draft. Review the dates and times before adding events.

</details>

<details>
<summary>Log food and water</summary>

1. Choose Log food. Enter a portion such as 6 oz of chicken breast, then Estimate locally or Use AI. Manual entry accepts your own values.
2. For a label, use Scan label → Choose photo → Read label. Verify the serving size and nutrients before logging the portion.
3. Use Custom amount → Log water for a drink. Set daily targets in Goals. AI estimates can be wrong.

</details>

<details>
<summary>Plan meals</summary>

1. Set Preferences and daily goals under Planned nutrition. Check labels yourself because text matching can miss allergens.
2. Choose Build week, pick the open meals and days you want, then Use recipes for a local rotation or Use AI to review a model request.
3. Select a day to edit dishes and portions. Review additions shows each proposed meal before you add it. Undo additions removes that unchanged batch.
4. Overview compares planned totals with seven days of goals. Choose Log in Meal plan or Calendar and confirm the servings you ate to update Nutrition.

</details>

<details>
<summary>Use saved recipes</summary>

1. Review a saved recipe’s portions, ingredients and nutrition.
2. Add the recipe to your week. Check Grocery list for its ingredients and log the serving when eaten.

</details>

<details>
<summary>Prepare a grocery list</summary>

1. Use one measured ingredient per line in your meals. Grocery list scales each amount by servings and deducts matching pantry coverage from this week’s list.
2. Check off items as you shop. Use the plus beside a measured item to review a new pantry batch. A check alone leaves stock unchanged.

</details>

<details>
<summary>Manage pantry stock</summary>

1. Choose Add stock. Match the ingredient name in your recipe and enter the quantity and unit. Give each batch its own expiration date if known.
2. Review the earliest dates first. Stock past its date or due to expire before a meal cannot cover that meal.
3. Choose Use to record what you consumed. Review the remainder and select Update stock. Use Edit to correct a quantity or date.

</details>

<details>
<summary>Plan or log a workout</summary>

1. Choose Add workout and select Planned or Completed. Record exercises, sets or cardio details.
2. Choose Plan workout or Log workout. Plan with AI can draft a session for review.
3. Compare History, Strength and Cardio. Year view opens Insights.
4. Choose Plan progression to set weekly targets from a completed exercise. Review each date and measurement before saving.

</details>

<details>
<summary>Review activity</summary>

1. Choose a year in Activity. Select a day to open its workouts.
2. Use Recovery to add a check-in or Sources to review an encrypted phone transfer or CSV.

</details>

<details>
<summary>Record recovery</summary>

1. Select a day and choose Add check-in.
2. Calculate sleep time can fill the duration from your sleep and wake times. Choose Use duration and check the result.
3. Compare the latest 7, 14 or 30 days with the previous period in Recovery trends. Missing readings are skipped.
4. Review your recovery data and choose Save check-in. Check Sources before adding a duplicate wearable record.

</details>

<details>
<summary>Use wearable exports</summary>

1. Export the selected Apple Health or Health Connect records with the matching companion.
2. Enter key first if you must leave the phone app to move the file. Check the key, then choose the .aetherhealth file within five minutes. Otherwise use Choose transfer.
3. Review matches before importing. Check nearby dates for the same night of sleep, as phones and manual check-ins can group it differently.
4. Under Workouts or Recovery, select Choose CSV. Review the records and import them locally. Watch data does not sync automatically.

</details>

<details>
<summary>Write a journal note</summary>

1. Choose New note, add text and #tags, then Save note.
2. Ask about this note or select up to six notes for a question. Review what the model will receive.
3. Save to Obsidian writes a separate copy after your approval.

</details>

<details>
<summary>Track a habit</summary>

1. Choose New habit. Enter a name and start date, then choose Add habit.
2. Tick days in the grid as you complete the habit. Select its name to edit it or check your streak.

</details>

<details>
<summary>Start a focus timer</summary>

1. Select 25, 50 or 90 minutes to start, or choose Custom minutes and Start.
2. Pause, resume or cancel as needed. Keep Aether open for the completed session to be recorded. A profile lock does not stop the timer.

</details>

<!-- full:end -->
<!-- tips:end -->

## Connect your notes

Open **Obsidian → Explore example graph** without choosing a folder, or connect a trusted Markdown vault. Choose **Graph** to browse the entire index, direct connections or two hops from a note. Click a node to read it. Select the source, choose **Link notes** and choose the destination. Review the wiki link and backup before confirming. [The vault guide](docs/vault.md) covers limits, file changes and restoring a backup.

![A local graph with a selected note and its links](docs/screenshots/obsidian-graph.png)

Choose up to six notes to ask a question. The crystal control in Assistant and **Obsidian note** in Committee, Agents and Inbox add a reviewed excerpt to an unsent draft. Aether keeps the index in memory until you disconnect, clear the session or quit.

## Choose how the AI responds

Open **[Custom instructions](docs/instructions.md)** once. Choose **Professional** and **No emojis** or write your own rules. After saving, every eligible text request gets your style automatically. Switch off **Apply to cloud models too** for local-only preferences.

For cloud use, enable **Cloud APIs** under [Privacy & keys](docs/privacy.md) and enter your own key. Aether keeps it in a supported OS credential store until you delete it, unless you turn off **Keep keys on this device**. You can also block cloud use by feature, edit a prompt before sending and check recent destinations. Use **Refresh from provider** or add a documented API model ID. [Reasoning effort](docs/cloud-models.md) appears where the selected model supports it. Provider access and billing are separate from consumer subscriptions. Review prompts and destinations before approving a request. Market research also offers a one-round approval for future evidence and AI handoffs.

| Tool | How to use it |
| --- | --- |
| Assistant | Choose one model or compare replies. Local options include managed GGUF chat, Ollama and LM Studio. Cloud options include OpenAI, Anthropic Claude and Google Gemini. |
| [Committee](docs/committee.md) | Select downloads and connected cloud models. Review local memory requirements, run together or consecutively, compare blindly, assign second-round roles, choose an answer or combine responses. [Budget controls](docs/committee-budget.md) use your rates. |
| [Agents](docs/agents.md) | Connect roles on a map or canvas. Use Activity to check current tasks, keep private notes and stop a role. |
| [Inbox](docs/inbox.md) | Connect Gmail, Outlook, Slack, Discord, WhatsApp Business or SMS through supported accounts. Recent messages refresh on a schedule while Aether is open. Choose **Refine my draft** or **Generate reply** with approved context. The hub is read-only. Send the result yourself in the original service. |
| [Market desk](docs/market.md) | Ask a question, approve the feeds and model assignments and let six roles collect and discuss the evidence. Follow up with the team or one role. Track hypothetical trades without a wallet or real orders. |
| [Usage](docs/usage.md) | Inspect session activity, token estimates, optional provider costs and current machine resources. |
| Appearance | Use dark, light, transparent or semi-transparent mode. Pick an accent and background or choose a local image. Desktop transparency depends on the OS compositor. |

## Ask the research team

Try “Compare BTC, ETH and SOL. Where is hourly volume unusual?” **Review research** proposes a plan on your device. Pick one model for all six roles or assign each manually. Upon approval, Aether gathers public prices, optional news and sentiment and runs the discussion in order. No file is required. Each follow-up gets a separate approval. **Practice data** works offline with local models.

![Market research question and six roles](docs/screenshots/market-research.png)

**Market information produced by AI may be inaccurate and cannot be taken as financial advice.** Synthetic examples are fictional. Paper simulations cannot predict real returns.

## Privacy and release status

[Updates](docs/updates.md) are signed and never install without your approval. The four network permissions for cloud AI, model downloads, Inbox and market feeds are independent. **Lock for session** or `--offline` keeps them off until exit. For OS-enforced network isolation use the [Linux isolated launcher, Windows Sandbox profile or disconnected VM instructions](docs/isolation.md). Separately operated local services, plugins and sync programs can use their own network connections.

[Security and privacy](SECURITY.md) lists data that survives a session, including unencrypted settings. Read the [verification notes](docs/verification.md) before relying on a build. Review [dependency notices](THIRD_PARTY.md) and [source and release packaging](docs/build.md) before distribution. No project-wide license has been chosen for the original application code.

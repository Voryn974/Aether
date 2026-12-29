# CPU and GPU rendering

1. Open **Create studio → Image**, choose **On-device image** and select a [complete image checkpoint](models.md#file-sets). For a first run try Stable Diffusion 1.5 at 512 × 512 with one iteration.
2. Choose **Render device**. CPU is the default. To use a supported GPU, install its driver, click the refresh icon beside the device list and select the card by name.
3. Enter a prompt and choose **Generate image**. Review the selected device and any stage overrides before approving. If a device is missing, refresh and choose again. Aether will not silently move that render to CPU.

The on-device renderer asks its own engine which backends work. **Model library → Hardware** uses system information to estimate memory. A GPU can appear there even when the engine cannot use it. A library estimate covers the default configuration. It cannot predict whether custom limits or stages split across devices will fit.

| System | Bundled image acceleration |
| --- | --- |
| Windows x64 | Vulkan with a working graphics driver and 64-bit Vulkan loader |
| Linux x86-64 | Vulkan with the system loader and a compatible vendor driver |
| Apple silicon | Metal in the bundled image engine on macOS 26 or later |

The CPU engine is separate on Windows and Linux. A missing Vulkan driver leaves CPU rendering available. A compatible engine installed for a source build may offer additional GPU backends. Aether lists the local devices it can identify, excludes known software emulation and rechecks the selected slots and device labels before rendering. If a card becomes unavailable or its label changes, refresh the list and choose again. Two identical cards may share the same label.

**ComfyUI manages its own device.** For [a separate ComfyUI installation](models.md#connect-the-library-to-comfyui), check the server’s startup log to confirm its GPU or CPU. The controls below affect only on-device image rendering. Cloud services manage their own hardware.

## Check render speed

1. Open **Model library → Hardware → Check render speed** or choose **Check render speed** under **Render device** in Studio. Hardware reads the local checkpoints and devices first. You can close this scan and try again. Rendering starts only after approval. Select an installed SD checkpoint, a CPU or GPU, and a square resolution. Start at 256 × 256 if memory is tight.
2. Review the settings and choose **Run local check**. Allow seconds to several minutes. The engine has a 30-minute limit after verification and setup. Use **Cancel check** to stop. **Hide** leaves the job running. Open **Check render speed** again to cancel it.
3. To compare cards, run the same checkpoint and size on each one. The dialog identifies the shortest total time among the most recent matching checks. In Studio, **Use this device and size** updates just the main render device, width and height. Review any existing stage overrides before generating.

Each approved check renders one temporary image locally with Euler sampling, the Simple scheduler, two steps, CFG 1, seed 42 and automatic processing settings. The fixed prompt is “Blue mountains above a still lake, early morning light, watercolor”. The check ignores Studio prompts, custom instructions, reference images, LoRAs and overrides. It makes no downloads or uploads. Aether validates the PNG and removes it without adding it to the gallery.

| Reading | What it measures |
| --- | --- |
| Checkpoint verification | Opening the installed model and checking its integrity. |
| Render | Device recheck, engine startup, model loading, sampling, decoding, PNG validation and cleanup. |
| Effective steps/s | Two steps divided by render time. This includes engine overhead. |
| Checks/min | 60 divided by the total seconds for one complete check, including verification. Studio suggests a count of sequential two-step previews for a one-minute budget, up to six. |
| Output SHA-256 | A digest for repeatability checks. Changes in drivers, precision or scheduling can change the bytes. |

The session retains the latest successful reading for each checkpoint, device and resolution, up to 12 combinations. A failed or cancelled check adds no result. Clearing the session or exiting removes the readings.

Success means the engine produced a valid image at the selected size using the requested backend setting. This check cannot measure physical GPU utilization, detect every internal offload or predict image quality. Larger images, different models, adapters and more steps can require more time or memory. Test the next size before committing to a longer run.

## Fine control

In **Advanced**, expand **Advanced device settings**. Start with the automatic values and change one setting at a time.

| Control | When to use it |
| --- | --- |
| CLIP encoder and VAE decoder | **Follow main** uses the render device. You can place each stage on CPU or another listed device. Try CPU if only the sampling stage fits on the GPU. |
| CPU threads | Use 0 for automatic selection or 1–256 threads. Leave some logical cores free for other applications. |
| RAM target and VRAM target | Use 0 for automatic limits. Set RAM from 0.25 to 4,096 GiB and VRAM from 0.25 to 512 GiB. Peak use can exceed these targets. VRAM appears when at least one stage uses a GPU. |
| Keep GPU weights in RAM | Hold weights in system memory to reduce GPU pressure. Transfers can take extra time. |
| Attention | Automatic, Flash or Off. Flash attention depends on engine and GPU support. |
| Segmented compute | Automatic, On or Off. Split processing into smaller chunks where supported. |
| CFG batching | Automatic, On or Off. Processing conditional and unconditional inputs together can use more memory. |
| LoRA application | With an active adapter, choose Automatic, Merge or Forward. Forward applies the adapter during inference instead of combining its weights with the base beforehand. |
| VAE tile size and Tile overlap | Enable **Tile VAE decoding** under **LoRAs & VAE** first. Use 128–512 px in steps of 64, default 256. Overlap is a fraction from 0 to 0.75 in steps of 0.01, default 0.5. Smaller tiles can reduce peak memory. More overlap can soften seams and increase render time. |

## If a render fails

- **The GPU is missing.** Check the driver and platform requirements above, restart Aether and refresh render devices. Recheck the CLIP and VAE menus if you had assigned them to a different card.
- **The job runs out of memory.** Close competing workloads and reduce image dimensions. Try tiled VAE decoding. If GPU memory is still tight, put the encoders and decoder on CPU or move the whole job to CPU.
- **The engine rejects an override.** Choose **Reset device settings** to restore automatic values. This keeps the main device, prompt and image settings. Try a single change and review the next approval.

Use [a fixed seed](studio.md#compare-results) when comparing settings. Drivers, GPU kernels, optimizations and different engines can change the result even with that seed.

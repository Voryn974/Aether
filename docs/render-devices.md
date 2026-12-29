# CPU and GPU rendering

Open **Create studio → Image**, select **On-device image** and choose a **Render device**. CPU is the default. Connect a supported GPU, install its driver, and refresh the device list to choose a different processor.

The on-device renderer asks its own engine which backends work. The Hardware page estimates memory using system information. Seeing a GPU there does not guarantee that the renderer can use it.

| System | Bundled image acceleration |
| --- | --- |
| Windows x64 | Vulkan with a working graphics driver and 64-bit Vulkan loader |
| Linux x86-64 | Vulkan with the system loader and a compatible vendor driver |
| Apple silicon | Metal in the bundled image engine on macOS 26 or later |

The CPU engine is separate on Windows and Linux. A missing Vulkan driver leaves CPU rendering available. A compatible engine installed for a source build may offer additional GPU backends. Aether lists the local devices it can identify, excludes known software emulation and rechecks the selected slots and device labels before rendering. If a card becomes unavailable or its label changes, refresh the list and choose again. Two identical cards may share the same label.

**ComfyUI manages its own device.** Choose that backend in Studio to use the device configured in an existing local ComfyUI installation. Check the server's startup log to confirm which GPU or CPU it is using. Cloud services manage their own hardware.

## Fine control

In **Advanced**, expand **Advanced device settings**. Start with the automatic values and change one setting at a time.

| Control | When to use it |
| --- | --- |
| CPU threads | Leave at zero for automatic selection or reserve some logical cores for other tasks. |
| RAM and VRAM | Set soft targets in GiB. Zero keeps the automatic behavior. They cannot guarantee that a job will fit. VRAM applies only when using a GPU. |
| Offload to CPU | Hold weights in system memory to reduce GPU memory pressure. Transfers can add latency. |
| CLIP encoder and VAE decoder | Follow the main device or choose a different one for each stage. Try CPU here if sampling fits on the GPU but the whole pipeline does not. |
| Attention | Auto, flash or off. Flash attention depends on engine and GPU support. |
| Segmented compute | Split processing into smaller chunks if supported. |
| CFG batching | Process conditional and unconditional inputs together where supported. Batching may use more memory. |
| LoRA mode | Apply adapters by merging weights or during the forward pass. Auto lets the engine choose. |
| VAE tiling | Decode in tiles to reduce peak memory. Smaller tiles can reduce memory use. More overlap may soften seams at the cost of time. |

For a first image, try a full SD 1.5 checkpoint at 512 × 512 with one iteration. If the job runs out of memory, reduce the dimensions, close competing workloads or switch to CPU. GPU kernels, drivers, optimizations and different engines can produce different images even with the same seed. See [Studio](studio.md) for prompts, images and model choices.

# Train a local image LoRA

A LoRA is a small set of learned weights you can switch on for a specific subject or style. Aether trains a new adapter through the built-in trainer in a **separate local ComfyUI installation**. Your original checkpoint stays unchanged. Both editions include the controls. You can also use existing LoRAs with Aether’s on-device image engine without installing ComfyUI.

## Prepare the local trainer

1. [Connect a trusted ComfyUI installation](models.md#connect-the-library-to-comfyui). In **Create studio → Image → ComfyUI**, choose **Standard** for `127.0.0.1:8188` or **Desktop** for `127.0.0.1:8000`. Check that the service shown in the training dialog matches. Use the built-in nodes with custom nodes, API nodes and output metadata disabled. For a stronger network boundary, see [Linux isolation](isolation.md).
2. Choose a full SD 1.5 or SDXL Base `.safetensors` checkpoint. [File sets](models.md#file-sets) offers both. Share the library or use a trusted file at the top level of the service’s `models/checkpoints` folder. Review the checkpoint license for training and sharing.
3. Create a private directory directly inside the running service’s input folder, for example `input/SkyStudy`. Use a name up to 80 characters beginning with an ASCII letter, number or underscore. Put a few small PNG, JPEG or WebP files you have permission to use there. **Every supported image in the folder is part of the dataset.** Avoid links, sensitive material and oversized files. Studio’s starting image is separate.

ComfyUI reads the images from that local folder. Aether sends the folder name, selected checkpoint, caption, training settings and a unique output prefix to the local service. No cloud key is used. Aether does not modify ComfyUI’s installation or fetch missing training packages. ComfyUI can retain prompts, files, logs and history independently. Keep the input, output and model folders outside cloud-synchronized directories.

## Run one fine-tune

1. Open **Create studio → Image** with the standard ComfyUI image starter or **On-device image**. Expand **LoRAs & VAE → Train LoRA**. Training always uses the selected ComfyUI service. If the button is missing, restore the starter and switch from FLUX.1 or Z-Image to an SD checkpoint.
2. Choose **Scan local trainer**. This requests supported node types, checkpoints and input folder names from ComfyUI. Select the exact base and dataset. Use an adapter name of 1–32 ASCII letters or digits, with optional dashes or underscores after the first character, for example `SkyStudy`.
3. Enter a shared caption for all images, such as “skystudy, watercolor clouds at sunset”. Choose a distinctive word you can reuse when generating. Use one line of plain text, up to 500 characters. Paths, colons and model directives are excluded. Global chat instructions do not change your training caption.
4. Choose **Review training**, check the input folder and settings, confirm that you have permission and select **Start training**. Aether checks the available inputs again, then submits one local job. ComfyUI reads the folder at execution time. Keep its contents unchanged until the run finishes.
5. **Hide** leaves monitoring active. Select **Train LoRA** again to see the elapsed time. ComfyUI shows individual steps. Aether stops waiting after six hours. **Cancel if queued** stops monitoring and requests removal of this pending job only. To stop an already running job, use ComfyUI. Check its queue after a timeout, cancellation or lost connection before submitting again.

![Fine-tuning the local image checkpoint with the AuroraLake dataset](screenshots/training.png)

### Choosing settings

| Control | What it changes |
| --- | --- |
| Resolution | 256, 384, 512, 768 or 1024 pixels per side. Each image is center-cropped to a square. Larger inputs need more memory. |
| Training steps | 1 to 5,000 weight updates. Use a very short trial to check compatibility. Too many updates on a small dataset can memorize images. |
| Rank | 1, 2, 4, 8, 16 or 32. Higher ranks increase capacity, file size and memory requirements. |
| Learning rate | 0.000001 to 0.001. Start at 0.0001. Reduce it if updates are unstable. |
| Precision | BF16 by default on supported hardware. FP32 uses significantly more memory. Some CPU configurations reject FP32 during the backward pass. |
| Seed | Integer from 0 to 4294967295. Use a fixed seed to compare changes to the other settings. Hardware and backend differences can affect results. |

The trainer uses AdamW, mean squared error, batch size one and gradient checkpointing. Start small. Even a one-step SD 1.5 trial at 256 × 256 with rank 2 and BF16 used about 12 GiB of system memory on one Linux CPU setup. One step is only a compatibility check. Keep enough free RAM, GPU memory and disk space for your model and dataset. Close other inference sessions first.

## Use the result

1. Check ComfyUI’s `output` directory for the unique prefix displayed by Aether. An adapter named `SkyStudy` produces a file matching `output/Aether_SkyStudy_*.safetensors`.
2. Choose **Import LoRA…** and select that result. Aether copies [a validated adapter up to 2 GiB](models.md#use-a-trusted-local-lora-or-vae) into its `loras` folder. The original stays in ComfyUI. Imported weights remain after **Clear session**.
3. In **On-device image**, confirm the base checkpoint and adapter under **LoRAs & VAE**. Aether can select them automatically when the checkpoint filename and output prefix match. In **ComfyUI**, rescan the shared library to select the import. For a separate library, copy the adapter to `models/loras` there and scan again.
4. Include your trigger word in the prompt. Compare [fixed-seed renders](studio.md#compare-results) with and without the adapter. Lower its weight if the effect is too strong.

## Compatibility

The six-node workflow was exercised with ComfyUI 0.50.0, CPU PyTorch 2.14.1, a Stable Diffusion 1.5 checkpoint and BF16 on Linux. These experimental built-in nodes can change. Use a trusted installation providing [folder input](https://docs.comfy.org/built-in-nodes/LoadImageDataSetFromFolder), [dataset encoding](https://docs.comfy.org/built-in-nodes/MakeTrainingDataset), [Train LoRA](https://docs.comfy.org/built-in-nodes/TrainLoraNode) and [Save LoRA](https://docs.comfy.org/built-in-nodes/SaveLoRA). Aether checks the advertised node modules and file lists before submission. This check cannot authenticate another process on the computer.

If training fails, check ComfyUI’s queue and local logs, GPU or CPU precision support, memory and checkpoint compatibility. On the CPU setup above, ComfyUI reported an inference tensor error with FP32. BF16 worked. A completed run does not guarantee a useful adapter. Inspect and test the result privately before sharing it.

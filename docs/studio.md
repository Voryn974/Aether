# Create images in Studio

Open **Create studio → Image**. A single prompt is enough. For a variation on something you already have, attach one starting image. Aether handles the built-in workflow.

1. Choose **On-device image** and a full checkpoint from [Model library](models.md), or start a trusted local [ComfyUI server](generation.md#images-video-and-sound-with-comfyui) and choose **Connect ComfyUI**. Aether contacts the local server when you connect or submit work. It never silently switches to a cloud provider.
2. Describe your image. Try `A cabin beside a glassy alpine lake, __light__, watercolor landscape`.
3. Optionally choose **Add starting image**. Check the preview and use **Match aspect ratio** to reduce stretching. Lower denoise strength preserves more of the original. Higher values allow larger changes.
4. Choose an aspect ratio. In **Simple**, **Fast**, **Balanced** and **Detailed** set steps and guidance. Switch to **Advanced** for exact controls. Switching views preserves your choices.
5. Choose **Generate image**. Check the expanded prompts, model, device and settings, then approve. Select a thumbnail to inspect the result. Save each image you want to keep.

## Choose how to render

| Mode | What Aether does |
| --- | --- |
| On-device image | Uses a local image engine and a downloaded checkpoint. The default is CPU. Choose an available GPU under **Render device**. |
| ComfyUI | Scans a local installation on request and builds the workflow from your choices. The server manages its own devices, files and history. Select **Set up ComfyUI** for the library configuration and startup instructions. |
| Cloud | Sends one reviewed text prompt per approval. Starting images, negative prompts, adapters, wildcard lists and device settings stay on this computer. The provider sees the selected wildcard values as expanded text and any enabled cloud creative instructions. |

The local image starters support prompt-only and image-to-image generation. In **Advanced**, choose **Generation settings** for negative prompts, sampler, scheduler, CLIP skip and a fixed seed. **Workflow JSON** is optional. A custom ComfyUI graph can override controls and runs one image at a time. It disables the starting image and adapter controls. Choose **Restore starter** to return to the standard controls.

### Starting images and privacy

Choose a static PNG, JPEG or WebP up to 12 MiB, 24 megapixels and 8,192 pixels per side. Aether creates a new PNG from the pixels, flattening transparency onto white and reducing the long edge to at most 1,536 pixels. The renderer receives the prepared image, without the original filename, camera metadata or embedded workflow.

**Replace image** replaces that copy. **Remove**, **Lock for session**, **Clear session** or closing Aether discards it. Each approved ComfyUI iteration uploads a cleaned PNG to that server’s input folder. Delete those copies and any saved outputs or history from ComfyUI separately.

![Studio with the Add starting image button below the prompt and a gallery of local results](screenshots/studio-controls.png)

## Pair a checkpoint with LoRAs

Open **LoRAs & VAE → Download LoRAs** for [library downloads](models.md#image-components). Use **Add LoRA** to select an available adapter. Compare checkpoint and adapter families before you render.

| Status | What to do |
| --- | --- |
| Compatible | The detected families match. Check the exact version, license and any trigger words on the model card. |
| Incompatible | Select a different checkpoint or remove the conflicting adapter. Aether blocks known mismatches. |
| Unknown | Verify the model cards and acknowledge the uncertainty on each approval. If unsure, leave that adapter off. |

The family check covers the checkpoint and up to three active LoRAs. It cannot establish that a file is safe or that the runtime supports a particular model. Use trusted files. VAE compatibility is a separate check you make against the model card.

Each adapter has a weight from −2 to 2. Start with 1. Remove it to disable it. Use the publisher’s trigger words if required. Keep **VAE decoder** on **From checkpoint** unless the model calls for a compatible separate decoder. **Tile VAE decoding** can reduce peak memory. It differs from **Seamless tiling**, which creates repeating textures on the on-device engine.

For a quick SD 1.5 example, download a full SD 1.5 checkpoint and its LCM LoRA from the library. When both matching files are detected, **Simple → Set up fast LCM rendering** offers weight 1, the LCM sampler, Normal scheduler, six steps and guidance 1. Review the change before applying. With LCM selected, **Fast**, **Balanced** and **Detailed** use four, six and eight steps.

If a download is missing in ComfyUI, share the library configuration in **Set up ComfyUI**, restart the server and scan again. Verify the exact filenames. For a manually managed installation, put trusted standalone `.safetensors` files at the top level of the appropriate checkpoint, LoRA or VAE folder.

## Wildcards

Select **Wildcards** beside either prompt. The starter lists are `__light__`, `__palette__`, `__medium__` and `__view__`. Edit the lists directly or import a UTF-8 text file.

```text
[light]
morning mist
golden hour
moonlight

[palette]
slate and amber
pine green and ivory
```

Select a token to save the lists for this session and insert it at the cursor. **Use lists** saves without inserting. Each seed chooses one value per list. Repeated tokens match in both prompts. A different seed can still choose the same value.

**Import .txt** merges lists into the editor. Matching names replace the old entries. A plain file with one choice per line uses its filename as the list name. Review before accepting. **Export .txt** saves a local copy. Clearing or closing Aether drops session lists.

Use up to 24 named lists and 64 KiB of text total. Start each name with an ASCII letter and keep it to 24 characters. Letters, digits and single hyphens or underscores between words work. Each list can hold 128 choices of up to 160 characters each. Use plain phrases without nested tokens, paths, tags, flags or model references. A prompt can contain up to 64 tokens.

## Compare results

On-device rendering and the ComfyUI starter support one to six sequential iterations. Choose **Seed +1** for fresh samples, or vary **Guidance** or **Steps** to compare one setting at a time with the same prompt and seed. Review the full series before starting.

For example, set **Steps** to 12, choose three **Iterations**, switch **Vary each image** to **Steps** and enter 24 for **End steps**. The three images use 12, 18 and 24 steps. Even with seed −1, all three share the same randomly chosen seed and expanded prompt. Hardware, engine versions and model files can affect reproducibility.

**Stop** skips the remaining iterations. A submitted ComfyUI job can continue on the server. The session gallery holds up to six recent outputs or 128 MiB across media types. Save your favorites before starting another series.

**Reuse settings** restores the expanded prompt, seed and controls for a single image. **New seed** prepares those settings with a fresh seed. **Use as input** starts another variation from a result. Review the current custom instructions and selected source before generating again.

For more detail, see [generation settings](generation.md), [render devices](render-devices.md) and [LoRA fine-tuning](training.md).

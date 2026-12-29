# Create images in Studio

Open **Create studio → Image**. A single prompt is enough. For a variation on something you already have, attach one starting image. Aether handles the built-in workflow.

1. Choose **On-device image** and a full checkpoint from [Model library](models.md), or start a trusted local [ComfyUI server](generation.md#images-video-and-sound-with-comfyui) and choose **Connect ComfyUI**. Aether contacts the local server when you connect or submit work. It never silently switches to a cloud provider.
2. Describe your image. Try `A cabin beside a glassy alpine lake, __light__, watercolor landscape`.
3. Optionally choose **Add starting image**. Check the preview and use **Match aspect ratio** to reduce stretching. Lower denoise strength preserves more of the original. Higher values allow larger changes.
4. Choose an aspect ratio. In **Simple**, **Fast**, **Balanced** and **Detailed** set steps and guidance. Switch to **Advanced** for exact controls. Switching views preserves your choices.
5. Choose **Generate image**. Check the expanded prompts, model, device and settings, then approve. Select a thumbnail to inspect the result. Save each image you want to keep.

## Pair a checkpoint with LoRAs

Open **LoRAs & VAE → Download LoRAs** for [library downloads](models.md#image-components). Use **Add LoRA** to select an available adapter. Compare checkpoint and adapter families before you render.

| Status | What to do |
| --- | --- |
| Compatible | The detected families match. Check the exact version, license and any trigger words on the model card. |
| Incompatible | Select a different checkpoint or remove the conflicting adapter. Aether blocks known mismatches. |
| Unknown | Verify the model cards and acknowledge the uncertainty on each approval. If unsure, leave that adapter off. |

The family check covers the checkpoint and up to three active LoRAs. It cannot establish that a file is safe or that the runtime supports a particular model. Use trusted files. VAE compatibility is a separate check you make against the model card.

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

## Compare results

On-device rendering and the ComfyUI starter support one to six sequential iterations. Choose **Seed +1** for fresh samples, or vary **Guidance** or **Steps** to compare one setting at a time with the same prompt and seed. Review the full series before starting.

**Stop** skips the remaining iterations. A submitted ComfyUI job can continue on the server. The session gallery holds up to six recent outputs or 128 MiB across media types. Save your favorites before starting another series.

**Reuse settings** restores the expanded prompt, seed and controls for a single image. **New seed** prepares those settings with a fresh seed. **Use as input** starts another variation from a result. Review the current custom instructions and selected source before generating again.

For more detail, see [generation settings](generation.md), [render devices](render-devices.md) and [LoRA fine-tuning](training.md).

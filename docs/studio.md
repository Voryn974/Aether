# Create images in Studio

Open **Create studio → Image**. Both editions can make images from text alone or use a reference image with a local engine. You can complete the whole local workflow with the built-in controls.

## Make an image

1. In **Model library → File sets**, install [Stable Diffusion 1.5](models.md#file-sets) and choose **Use in studio**. Already have a model? [Import a complete checkpoint](models.md#import-a-checkpoint) or [connect ComfyUI](models.md#connect-the-library-to-comfyui).
2. Check **Provider** and **Checkpoint**. Studio keeps ComfyUI selected when you open a new model from the library. Choose **On-device image** for CPU or an [available GPU](render-devices.md), then check the checkpoint again. For **ComfyUI**, select **Standard** (8188) or **Desktop** (8000) and click **Connect ComfyUI**. The server manages its own devices.
3. Describe the scene, for example `A cabin beside a glassy alpine lake, __light__, watercolor landscape`. The `__light__` [wildcard](#wildcards) chooses a lighting phrase. Leave the starting image empty for a new scene.
4. For SD 1.5, try 512 × 512, **Simple → Balanced** and one iteration. Some [specialized models](generation.md#specialized-image-starters) have different presets. Switch to **Advanced** for exact settings. Switching views keeps your choices.
5. Click **Generate image**. Check the expanded text, model, destination, device and settings, then approve. Select a thumbnail to inspect the result. Save any images you want to keep.

For cloud image generation, choose the provider and model instead of a local engine. Review each request separately. Only the expanded text and any enabled cloud creative instructions go into the cloud image prompt. The starting image, negative prompt, wildcard lists, adapters and device settings stay on your computer. A local error never switches you to a paid provider.

![Studio showing a prompt, optional starting image and gallery of local results](screenshots/studio-controls.png)

## Start from a reference image

1. With a local image starter selected, choose **Add starting image** or select a gallery result and click **Use as input**. For a file, use a static PNG, JPEG or WebP up to 12 MiB, 24 megapixels and 8,192 pixels per side.
2. Inspect the preview. Choose **Match aspect ratio** to adjust output dimensions to the source. If the image is too wide or tall, crop a copy first to avoid stretching. **Replace image** changes the source. **Remove** returns to text alone.
3. Describe what to keep and what to change. For instance, try `The same cabin at dusk, amber windows and fine snow on the roof`. Set **Denoise strength** from 1% to 100%. Start at 35% for a close variation on a conventional model, or the default 65% for larger changes. At 100% little of the source may remain.
4. For SD Turbo, SDXL Turbo and Z-Image Turbo, allow at least one denoising step in **every** iteration. Two steps require at least 50%, four require 25% and nine require 12%. Raise the strength or step count if prompted.
5. Click **Generate image** and review the preview and destination. Aether flattens transparency onto white and creates a new PNG up to 1,536 pixels on its longest edge and 8 MiB. The copy omits the original filename, camera metadata and embedded workflow. Visible details in the picture remain.

On-device rendering uses a temporary copy. **ComfyUI retains a separate PNG for each submitted iteration** in its input folder, even if rendering later fails. Remove copies, outputs and history from that server separately. **Remove**, **Lock for session**, **Clear session** or closing Aether discards the source in Aether.

For local masking, outpainting, pose and edge guides, adapter timing and upscaling, open **Edit & guide** in the [ComfyUI starter](image-edits.md).

## LoRAs and VAEs

1. Select a base checkpoint. Expand **LoRAs & VAE** and choose **Add LoRA**. For new files, use **Download LoRAs**, **Download VAE** for SD 1.5 or SDXL Base, or [import a trusted local component](models.md#image-components). In a file set, tick the optional decoder, review missing downloads and select **Use in studio**. This loads the selected starter and its checked options. After changing files, refresh the list or rescan ComfyUI with the icon beside **Checkpoint**.
2. Choose up to three distinct adapters. Managed files display their repository and variant so you can distinguish identical filenames. With eight or more choices you can filter by publisher, filename or family. Check the selected filename even when a filter is active.
3. Review the detected family for each adapter and add any trigger words from the model card to the prompt. Start with weight 1 or the publisher’s recommendation. Use a nonzero weight between −2 and 2. Remove the adapter to disable it.
4. Leave **VAE decoder** on **From checkpoint** unless the model calls for a separate decoder. The detected family appears below the menu. Aether blocks a known mismatch, such as an SDXL decoder with an SD 1.x checkpoint, and keeps your prompt. SD 1.x and SD 2.x share decoders. Many VAE files do not state a family. Check an Unknown one against the publisher’s model card. Z-Image Turbo and FLUX.1 use their matched decoders. Try **Tile VAE decoding** to reduce peak memory.
5. Compare a fixed seed with the adapter on and off. Change just one weight at a time. For a custom adapter trained on your own images, see [LoRA fine-tuning](training.md).

| Status | What to do |
| --- | --- |
| Compatible | The detected families match. Check the exact version and intended base. An architecture match alone cannot guarantee that an engine applies every layer. |
| Incompatible | Remove a conflicting adapter or switch models. Known mismatches between adapters are blocked even if the base family is unclear. |
| Unknown | Review the model cards and acknowledge the uncertainty at each approval. If unsure, leave that adapter off. |

Aether estimates families from local SafeTensors headers or matching library and server metadata. It rechecks selected ComfyUI adapters before submission. Metadata can be incomplete. An adapter labeled only FLUX requires confirmation with a FLUX.1 base. An identified FLUX.2 adapter conflicts with FLUX.1. Use trusted files and keep filenames unique across shared folders.

### Faster SD 1.5 or SDXL sampling

Choose the matching **Fast LCM LoRA** in [File sets](models.md#file-sets) for SD 1.5 or SDXL Base. After selecting **Use in studio**, choose **Simple → Set up fast LCM rendering → Apply LCM** when offered. Attaching the adapter alone does not set up the sampler. Check for weight 1, LCM sampler, Normal scheduler, six steps and guidance 1. With LCM active, **Fast**, **Balanced** and **Detailed** use four, six and eight steps. Start with the checkpoint’s own VAE.

## Advanced controls

Open **Advanced → Generation settings** to adjust seed, steps, guidance, sampler, scheduler, negative prompt and CLIP skip where supported. CLIP skip 1 uses the last text encoder layer and 2 goes back one layer. Use engine defaults unless the model card says otherwise. On-device **Seamless tiling** creates repeating textures along either or both axes. VAE tiling changes how decoding uses memory.

**Workflow JSON** is optional on supported ComfyUI starters. A [custom graph](generation.md#importing-a-workflow) can override controls, runs one image at a time and disables starting images and the adapter panel. Choose **Restore starter** to return to built-in controls.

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

On-device rendering and the ComfyUI starter support one to six sequential iterations. Choose **Seed +1** for fresh samples, or vary **Steps** or **Guidance** to compare one setting at a time with the same prompt and seed. FLUX.1 and Z-Image keep CFG fixed, so choose steps or seed. Review the full series before starting.

For example, set **Steps** to 12, choose three **Iterations**, switch **Vary each image** to **Steps** and enter 24 for **End steps**. The three images use 12, 18 and 24 steps. Even with seed −1, all three share the same randomly chosen seed and expanded prompt. Hardware, engine versions and model files can affect reproducibility.

**Stop** requests cancellation of the current image and pauses the remaining work. A submitted ComfyUI job can continue on its server. Check ComfyUI before retrying.

## Manage the image queue

1. Choose the on-device image engine or a local ComfyUI service. Review the full prompt, settings and any reference files before approving. The first batch starts immediately. While it renders, edit the next prompt and choose **Add to queue**. Aether keeps the reviewed copy for each job, including its starting image, mask and guides. Changing the draft does not change approved jobs.
2. Queue up to six batches, with up to six images in each starter batch. Choose **Earlier** or **Later** to reorder waiting jobs. **Pause queue** leaves the current image running. **Resume queue** continues with the next unfinished image. Aether reports an approximate time when it has measured a matching local render. A slower device, larger model or different scheduler can change the time.
3. **Stop** or a failed render holds the other work. Select **Review retry** and check the prompt and inputs for the unfinished images. Canceling leaves the failed job available. An approved retry goes to the end. Resume when ready. Remove a waiting or stopped batch with its trash button.
4. Leaving Studio keeps approved local work running. Open **Agents → Activity** to check the current generation. Cloud requests, training, speech, audio and video stay outside this queue. They need an idle Studio.
5. Only the last three interrupted batches keep their inputs for retry. The queue holds at most 96 MiB of distinct input pixels in cleaned PNG files. Remove old jobs to release space. Clearing the session, locking the profile or closing the app removes the queue. **Lock for session** also cancels local image batches and clears their inputs. Aether cannot remove copies from a separate service.

## Gallery and presets

Open **Gallery** above the preview to search output text, model labels or seed values. Filter by media type or select the heart to mark a favorite. Select **Compare** on two pictures and choose **Compare images**. Switch between side-by-side and **Wipe**, use the slider or its arrow keys, and swap sides to check an edge. Expand **Prompt and controls** to see what changed.

![Side-by-side comparison using two sample images](screenshots/image-comparison.png)

All media and favorites last for the session. Use **Save as…** before clearing the session or closing Aether. New work pauses when the gallery reaches 36 outputs or 128 MiB across all media. The most recent file may take the total over 128 MiB. Save and remove individual outputs to make room, then select **Resume queue**. The small gallery beneath the preview shows up to six at a time.

Choose **Save preset** under an image made with the local starter controls. Name it and decide whether to include the expanded prompt and negative prompt. The default keeps text out. A protected profile saves up to 16 presets across restarts and includes them in encrypted backups. Standard keeps them in memory for the session. Delete a preset in **Presets**.

To reuse one, select its engine and scan the same library, then choose **Presets → Apply**. Confirm any prompt or workflow replacement. Aether checks for missing checkpoints, adapters and VAEs. Review the current device before rendering. Presets exclude device assignments, starting images, masks, guides, LoRA timing, finish settings, custom graphs, global instructions and previous approvals.

**Reuse settings** restores the expanded prompt, seed and controls for a single image. **New seed** prepares those settings with a fresh seed. **Use as input** starts another variation from a result. Review the current custom instructions and selected source before generating again.

For more detail, see [generation settings](generation.md), [render devices](render-devices.md) and [LoRA fine-tuning](training.md).

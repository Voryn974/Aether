# Edit an image in Studio

Open **Create studio → Image**, choose **ComfyUI**, select your local service and [connect it](models.md#connect-the-library-to-comfyui). Use the built-in starter. **Edit & guide** works in both editions with the standard ComfyUI nodes. If a required node is missing, check your installation before retrying. No custom workflow or extension is needed.

## Change one area

1. Choose a complete checkpoint. [Add a starting image](studio.md#start-from-a-reference-image), match its aspect ratio and describe what should appear in the selected area. For example, try `A blue ceramic vase with fresh daisies, soft daylight`.
2. In **Edit & guide → Inpaint**, paint over the area to replace. Purple shows the selection. Zoom for detail. Use the arrow keys to move the brush and Space to paint, or drag with the pointer. Hold Shift for larger keyboard moves.
3. Erase unwanted strokes or use **Undo** and **Redo**. **Invert** swaps the selected and protected areas. **Feather** softens the boundary. Choose **Use mask**. White in the preview marks the editable area.
4. Review the prompt, mask, strength, dimensions and selected server. Approve when ready. For a larger change raise denoise strength. Choose **Edit mask** to refine your selection.

The starter resizes the source and mask to the selected dimensions before encoding. It applies a latent noise mask during sampling, then composites the untouched area from that resized source. Finishing effects affect the entire result, including protected areas. Use 1× Lanczos with both sliders at zero to leave those pixels alone.

## Extend the frame

Choose **Outpaint**. For example, start with 512 × 512 and add 128 pixels to each side horizontally to make 768 × 512. The preview shows where the original will sit. Use a higher denoise strength to fill the new area. **Blend into original** sets the width of the transition, up to 128 pixels.

Each edge accepts 0–1,024 pixels in multiples of 8, or 16 for FLUX.1 and Z-Image. Keep the expanded frame within 1,536 pixels on each axis before finishing. For a second pass on another area, choose a result and select **Use as input**.

## Resize and clean up

In **Finish only**, Studio skips the checkpoint, prompt, guides and sampler. Choose **Fit to image size** to start near the cleaned image’s dimensions, rounded to multiples of 8 within 256–1,536 pixels. Check the resulting aspect ratio. Set a scale of 1×, 1.5× or 2×. Scale multiplies the selected base dimensions.

**Smooth** blends a soft blur into the image. **Sharpen** brings out edges. Start low because either can hide detail or emphasize artifacts. Lanczos resizing works without extra model files. A learned upscaler can add plausible detail that differs from the original. Choose trusted `.safetensors` weights in the root of ComfyUI’s `models/upscale_models` folder and select **Scan edit models**. Keep the input to that model at or below 1,048,576 pixels. ComfyUI runs the model at its own scale first, which can use considerably more memory than the final size.

## Guide the composition

With an SD 1.x, SD 2.x or SDXL checkpoint, put trusted matching ControlNet `.safetensors` files directly in ComfyUI’s `models/controlnet` folder. Choose **Scan edit models → Add guide**. Scan again after changing files. Check the publisher’s base family and guide type, particularly when metadata is missing. Known mismatches are blocked.

- **Draw pose** lets you adjust 18 joints by dragging or by selecting a joint and pressing the arrow keys. Pair the drawing with an OpenPose-compatible model.
- **Prepared map** accepts a guide such as a depth map or a pose map you already have. Choose weights trained for that guide.
- **Canny edges** derives outlines from a photo in ComfyUI. Use Canny-compatible weights.

Stack up to three guides. Try strength 0.6 with a single guide first. Start and end percentages refer to the diffusion schedule. With lower denoise strength a starting image may skip the earliest portion. Review every thumbnail, model and range before approving.

## Control a LoRA

In **LoRAs & VAE**, add a compatible adapter. Expand **Trigger & timing** or **Trigger phrase**, type the phrase recommended by its publisher and choose **Insert** to add it to the visible prompt. No text is taken automatically from the file.

For Stable Diffusion with Euler in the ComfyUI starter, select **Apply only during selected steps**. The first and last steps are inclusive. For example, 1 through 6 in a 20-step run applies the adapter early. Choose a range that fits every iteration. Changing adapter stacks mid-render can take more time and memory. Clear the checkbox to use the adapter throughout.

## Privacy and cleanup

Aether shows the selected local server and images before sending. Each approved iteration may leave a separate cleaned PNG for the source, mask and each guide in ComfyUI’s input folder, even if a later stage fails. Remove those copies, outputs and history on that server separately. Use **Reset edits** to clear masks, guides and finishing controls in Studio. Remove the starting image separately. Locking or closing Aether clears its session references. A server you run separately controls its own storage and network access.

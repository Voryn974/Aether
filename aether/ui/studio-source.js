import { box, btn, commitButton, field, hint, input, make, row, spacer } from "./kit.js";
import { fitSource } from "./studio-plan.js";

// Keep the restrictive blob-only image policy. Reuse the flattened pixels at
// full resolution in the brush editor, never the original file or its path.
export function pickedSource({ token, preview, width, height }) {
  const prefix = "data:image/png;base64,";
  if (
    !/^[a-f0-9]{64}$/.test(token) ||
    !preview?.startsWith(prefix) ||
    preview.length > 11184812 + prefix.length
  )
    throw Error("The starting image preview is unavailable.");
  const bytes = Uint8Array.from(atob(preview.slice(prefix.length)), (ch) => ch.charCodeAt(0));
  const blob = new Blob([bytes], { type: "image/png" });
  return { token, blob, url: URL.createObjectURL(blob), width, height };
}

function thumbnail(source) {
  const picture = make("img", "studio-source-preview");
  picture.alt = "Starting image";
  picture.src = source.url;
  return picture;
}

export function sourceLabel(source, strength) {
  return (
    "Starting image · " +
    source.width +
    " × " +
    source.height +
    " · " +
    Math.round(strength * 100) +
    "% denoise"
  );
}

export function sourceReview(source, comfy, count) {
  return box(
    "row studio-source-review",
    thumbnail(source),
    hint(
      comfy
        ? "ComfyUI receives " +
            count +
            (count === 1 ? " cleaned PNG" : " cleaned PNGs, one per iteration") +
            ". Its input folder retains each image until you remove it there."
        : "The on-device renderer uses a temporary PNG of this starting image.",
    ),
  );
}

export function sourcePanel(draft, busy, choose, remove, redraw, finishOnly = false) {
  const source = draft.source;
  const browse = commitButton(
    source ? "Replace image" : "Add starting image",
    "image",
    choose,
    "subtle",
  );
  browse.disabled = busy;
  if (!source) return box("row wrap studio-source-add", browse, spacer());
  const discard = commitButton("Remove", "trash", remove, "subtle");
  discard.disabled = busy;
  const label = make("span");
  const slider = input("", "", "range");
  Object.assign(slider, {
    name: "strength",
    min: 1,
    max: 100,
    step: 1,
    value: Math.round(draft.strength * 100),
  });
  slider.oninput = () => {
    draft.strength = slider.valueAsNumber / 100;
    label.textContent = "Denoise strength · " + slider.value + "%";
    slider.setAttribute("aria-valuetext", slider.value + "%");
  };
  slider.oninput();
  const fit = () =>
    fitSource(
      source.width,
      source.height,
      draft.width,
      draft.height,
      draft.provider === "diffusion" ? 1024 : 1536,
      draft.fluxVariant || draft.zImage ? 16 : 8,
    );
  const ratio = fit()
    ? btn(
        "Match aspect ratio",
        "expand",
        () => {
          [draft.width, draft.height] = fit();
          redraw();
        },
        "subtle",
      )
    : hint("The image is too wide or tall for these dimensions. Crop it first to avoid stretching.");
  return box(
    "stack studio-start",
    row(
      thumbnail(source),
      box("grow", hint(source.width + " × " + source.height), box("row wrap", browse, discard)),
    ),
    ratio,
    finishOnly ? null : field(label, slider),
    finishOnly
      ? null
      : hint("Lower values keep more of the starting image. Higher values allow larger changes."),
  );
}

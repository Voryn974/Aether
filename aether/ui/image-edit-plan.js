// No edits apply to a cloud provider, the command-line renderer, or custom JSON.
import { familyLabel } from "./studio-families.js";

export function editDefaults() {
  return {
    mode: "all",
    mask: null,
    guides: [],
    expand: { left: 128, top: 0, right: 128, bottom: 0, feather: 32 },
    clean: 0,
    sharp: 0,
    scale: 1,
    upscaler: "",
  };
}

export function outputSize(draft, state) {
  const { left, top, right, bottom } = state.expand;
  const spread = state.mode === "expand";
  return [draft.width + (spread ? left + right : 0), draft.height + (spread ? top + bottom : 0)];
}

export const finishOnly = (draft, state) =>
  draft.provider === "comfy" && !draft.workflow && state.mode === "finish";

const inRange = (v, min, max) => Number.isFinite(v) && v >= min && v <= max;
const isToken = (value) => typeof value === "string" && /^[a-f0-9]{64}$/.test(value);
export const guideLabel = { map: "Prepared map", pose: "Pose", canny: "Canny edges" };

export function finishRun(draft) {
  if (!draft.source) throw Error("Choose a starting image to finish.");
  const { width, height } = draft;
  return {
    raw: "",
    prompt: "Finish the starting image without diffusion.",
    options: { width, height, initImage: draft.source.token },
  };
}

export function applyEditPlan(draft, state, tools, base, runs) {
  const labels = [];
  if (draft.provider !== "comfy" || draft.workflow) return labels;
  const finish = finishOnly(draft, state);
  const step = !finish && (draft.fluxVariant || draft.zImage) ? 16 : 8;
  const edit = {};
  const { mask, expand, clean, sharp, scale, upscaler } = state;
  if (state.mode !== "all" && !isToken(draft.source?.token))
    throw Error("Choose the starting image again.");
  if (finish) {
    edit.finishOnly = true;
    labels.push("No prompt, checkpoint or diffusion pass");
  }
  if (state.mode === "mask") {
    if (!isToken(mask?.token) || mask.source !== draft.source.token)
      throw Error("Paint a mask on the current image first.");
    edit.mask = mask.token;
    labels.push("Inpaint · Only the painted area is replaced before finishing");
  }
  if (state.mode === "expand") {
    const { left, top, right, bottom, feather } = expand;
    const sides = [left, top, right, bottom];
    if (
      !sides.some((v) => v > 0) ||
      sides.some((v) => !inRange(v, 0, 1024) || v % step !== 0) ||
      !Number.isInteger(feather) ||
      !inRange(feather, 0, 128)
    )
      throw Error(
        "Extend at least one edge in multiples of " + step + " px and use 0–128 px of feathering.",
      );
    edit.expand = { left, top, right, bottom, feather };
    labels.push(
      "Outpaint · Left " +
        left +
        " · Top " +
        top +
        " · Right " +
        right +
        " · Bottom " +
        bottom +
        " · Feather " +
        feather +
        " px",
    );
  }
  const [width, height] = outputSize(draft, state);
  if ([width, height, draft.width, draft.height].some((v) => !inRange(v, 256, 1536) || v % step !== 0))
    throw Error("Choose 256–1,536 px per side including extensions, in multiples of " + step + ".");
  if (![1, 1.5, 2].includes(scale) || !inRange(sharp, 0, 2) || !inRange(clean, 0, 1))
    throw Error("Check the finishing controls.");
  if (upscaler) {
    const row = tools?.upscale_models.find((v) => v.id === upscaler);
    if (!row || !isToken(row.id)) throw Error("Scan edit models again or choose Lanczos.");
    if (width * height > 1024 ** 2)
      throw Error("Reduce the image to one megapixel or less before using a learned upscaler.");
    edit.upscaler = upscaler;
    labels.push("Upscaler · " + row.label + " · May temporarily use more memory than the output size");
  }
  if (scale !== 1) edit.scale = scale;
  if (clean) edit.clean = clean;
  if (sharp) edit.sharp = sharp;
  if (clean || sharp)
    labels.push(
      "Whole image · Smooth " +
        Math.round(clean * 100) +
        "% · Sharpen " +
        Math.round(sharp * 100) +
        "%",
    );
  if (!finish && state.guides.length) {
    if (draft.fluxVariant || draft.zImage || state.guides.length > 3)
      throw Error(
        "ControlNet supports up to three guides with a Stable Diffusion checkpoint. Remove guides or switch models.",
      );
    const known = new Set([base].filter((v) => v && v !== "unknown"));
    edit.guides = state.guides.map((guide, i) => {
      const { model, kind, strength, start, end } = guide;
      const file = tools?.controlnet.find((v) => v.id === model);
      if (!file || !isToken(file.id)) throw Error("Select a listed ControlNet for each guide.");
      if (file.family && file.family !== "unknown") known.add(file.family);
      if (!isToken(guide.source?.token))
        throw Error("Add an image or draw a pose for guide " + (i + 1) + ".");
      if (
        !Object.hasOwn(guideLabel, kind) ||
        !inRange(strength, 0.01, 2) ||
        !inRange(start, 0, 1) ||
        !inRange(end, 0, 1) ||
        end <= start
      )
        throw Error("Check guide strength and set its start before its end.");
      labels.push(
        "Guide " +
          (i + 1) +
          " · " +
          guideLabel[kind] +
          " · " +
          file.label +
          " · " +
          familyLabel(file.family) +
          " · ×" +
          strength +
          " · " +
          Math.round(start * 100) +
          "–" +
          Math.round(end * 100) +
          "%",
      );
      return { model, kind, strength, start, end, image: guide.source.token };
    });
    if (known.size > 1 || [...known].some((v) => !["sd15", "sd2", "sdxl"].includes(v)))
      throw Error("Choose ControlNet weights from the same Stable Diffusion family as the checkpoint.");
  }
  if (!finish) {
    const timed = [];
    for (const [i, slot] of (draft.comfy?.loras || []).entries()) {
      if (!slot.timing) continue;
      if (draft.fluxVariant || draft.zImage || !["", "euler"].includes(draft.comfy.sampler || ""))
        throw Error("Timed LoRAs need Stable Diffusion with Euler. Change sampler or turn off timing.");
      const { first, last } = slot.timing;
      if (
        !Number.isInteger(first) ||
        !Number.isInteger(last) ||
        first < 1 ||
        last < first ||
        runs.some((r) => last > r.options.steps)
      )
        throw Error("Check the LoRA timing range against the number of steps in every iteration.");
      timed.push({ id: slot.id, first, last });
      labels.push("LoRA " + (i + 1) + " · Active on steps " + first + "–" + last + " inclusive");
    }
    if (timed.length) edit.timings = timed;
  }
  if (Object.keys(edit).length) {
    labels.push("Output · " + width * scale + " × " + height * scale + " · " + scale + "×");
    for (const run of runs) run.options.edit = structuredClone(edit);
  }
  return labels;
}

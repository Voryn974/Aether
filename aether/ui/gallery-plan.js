import { stripImageInputs } from "./image-leases.js";

// Leave room for the newest result. The desktop accepts at most 64 MiB of
// media per request. Check before dispatch so a finished take is never evicted.
export const galleryLimit =
  "Session gallery · Rendering pauses at 36 outputs or 128 MiB. Save what you want to keep before clearing or closing.";
export const galleryBytes = (results) => results.reduce((total, item) => total + item.size, 0);
export const galleryRoom = (results) => results.length < 36 && galleryBytes(results) < 128 * 1024 * 1024;

export function filterGallery(items, { query = "", mode = "", favorites = false } = {}) {
  const words = query.trim().toLowerCase().split(/\s+/);
  return items.filter((item) => {
    if ((mode && mode !== item.mode) || (favorites && !item.favorite)) return false;
    const text = [
      item.mode,
      "Take " + item.take,
      item.provider,
      item.model,
      item.note?.model,
      item.raw,
      item.prompt,
      item.settings?.negative,
      item.settings?.seed,
      ...(item.note?.labels || []),
    ]
      .join(" ")
      .toLowerCase();
    return words.every((word) => text.includes(word));
  });
}

// Only the controls below belong in a preset. Prompt text is a separate,
// explicit choice and never includes the applied global instructions.
export function presetFor(item, name, includeText = false) {
  if (
    !["diffusion", "comfy"].includes(item.provider) ||
    !item.settings ||
    item.settings.edit?.finishOnly ||
    item.note?.custom
  )
    throw Error("Choose a local image made with the starter controls.");
  const allowed = [
    "width",
    "height",
    "steps",
    "cfg",
    "seed",
    "sampler",
    "scheduler",
    "clipSkip",
    "tile",
    "vae",
    "vaeTiling",
    "loras",
    "fluxVariant",
    "fluxGuidance",
    "zImage",
  ];
  if (includeText) allowed.push("negative");
  const clean = stripImageInputs(item.settings);
  const settings = {};
  for (const key of allowed) {
    if (clean[key] !== undefined) settings[key] = structuredClone(clean[key]);
  }
  if (settings.loras) settings.loras = settings.loras.map(({ id, weight }) => ({ id, weight }));
  return {
    name: name.trim(),
    provider: item.provider,
    model: item.model,
    comfyDesktop: !!item.comfyDesktop,
    turboVariant: item.turboVariant || "",
    raw: includeText ? item.raw : null,
    settings,
  };
}

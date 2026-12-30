// Family IDs come from the local model inspector. The renderer independently
// checks selected files again before loading any weights.
const familyLabels = new Map([
  ["sd15", "SD 1.x"],
  ["sd2", "SD 2.x"],
  ["sdxl", "SDXL"],
  ["sdxl-refiner", "SDXL Refiner"],
  ["sd3", "SD 3"],
  ["sd35", "SD 3.5"],
  ["flux", "FLUX (version unknown)"],
  ["flux1", "FLUX.1"],
  ["flux2", "FLUX.2"],
  ["wan", "Wan"],
  ["zimage", "Z-Image"],
]);

export function familyLabel(family) {
  if (family === "split") return "Incomplete checkpoint";
  return family === "conflict" ? "Conflicting data" : familyLabels.get(family) || "Unknown";
}

export function checkpointFamily(available, id) {
  return available?.checkpoints?.find((item) => item.id === id)?.family;
}

export const isFlux = (family) => ["flux", "flux1", "flux2"].includes(family);

function fluxProfile(entry) {
  return entry?.family === "flux1" && ["dev", "schnell"].includes(entry.fluxVariant)
    ? entry.fluxVariant
    : "";
}

export function verifiedZImage(available, id) {
  const entry = available?.checkpoints?.find((item) => item.id === id);
  return !!(entry?.zImage && entry.family === "zimage" && entry.files?.length === 3);
}

export function verifiedFlux(available, id) {
  return fluxProfile(available?.checkpoints?.find((item) => item.id === id));
}

// Keep in step with image_options.SD_CHECKPOINTS and ComfyUI's verified starters.
export function checkpointProblem(entry, provider = "comfy", custom = false) {
  const family = entry?.family ?? "unknown";
  if (["sd15", "sd2", "sdxl", "unknown"].includes(family)) return "";
  if (family === "split") return "Select a complete checkpoint with text encoders and a VAE.";
  if (family === "zimage") {
    if (provider !== "comfy" || !entry.zImage || entry.files?.length !== 3)
      return "Install all three Z-Image Turbo files in Model library → File sets and connect ComfyUI.";
    return custom ? "Restore the Z-Image Turbo starter to use this model." : "";
  }
  if (isFlux(family)) {
    if (provider !== "comfy" || !fluxProfile(entry))
      return "Choose a verified all-in-one FLUX.1 Schnell or Dev checkpoint from Model library and connect ComfyUI.";
    return custom ? "Restore the built-in FLUX.1 starter to use this checkpoint." : "";
  }
  return (
    familyLabel(family) + " is unsupported. Choose SD 1.x, SD 2.x, SDXL or a verified FLUX.1 preset."
  );
}

function alignLatentSize(draft) {
  const { width, height } = draft;
  if ([width, height].every((n) => n >= 256 && n <= 1536 && n % 16 === 0)) return;
  // Preserve the aspect ratio of the SD 1.x widescreen preset, including a swapped orientation.
  if (Math.max(width, height) === 896 && Math.min(width, height) === 504) {
    draft.width = width > height ? 1024 : 576;
    draft.height = width > height ? 576 : 1024;
    return;
  }
  const align = (value) => Math.min(1536, Math.max(256, 16 * Math.round((value || 512) / 16)));
  draft.width = align(width);
  draft.height = align(height);
}

// Curated Turbo checkpoints carry a content identity from the model library.
// A filename, a similarly named LoRA or an SDXL family hint alone is insufficient.
export function verifiedTurbo(available, id) {
  const entry = available?.checkpoints?.find((item) => item.id === id);
  if (entry?.turboVariant === "sd" && entry.family === "sd2") return "sd";
  if (entry?.turboVariant === "sdxl" && entry.family === "sdxl") return "sdxl";
  return "";
}

export function turboLabel(variant) {
  return variant === "sdxl" ? "SDXL Turbo" : "SD Turbo";
}

export function turboSampler(variant) {
  return { sampler: variant === "sdxl" ? "euler_ancestral" : "euler", scheduler: "simple", clipSkip: 0 };
}

export const turboDefaults = Object.freeze({
  width: 512,
  height: 512,
  steps: 2,
  cfg: 1,
  negative: "",
  vary: "seed",
  end: 4,
});

export const zImageDefaults = Object.freeze({
  width: 1024,
  height: 1024,
  steps: 9,
  cfg: 1,
  negative: "",
  vary: "seed",
  end: 12,
});

// Save separate controls for the standard, Turbo and FLUX.1 starters.
// Switching away and back must preserve the user's original guidance and prompt.
export function selectProfile(draft, available) {
  const variant = draft.provider === "comfy" ? verifiedFlux(available, draft.model) : "";
  const turbo = ["diffusion", "comfy"].includes(draft.provider)
    ? verifiedTurbo(available, draft.model)
    : "";
  const zImage = draft.provider === "comfy" && verifiedZImage(available, draft.model);
  const previous = draft.fluxVariant || draft.turboVariant || (draft.zImage ? "zimage" : "standard");
  const next = variant || turbo || (zImage ? "zimage" : "standard");
  if (previous === next) return;
  const { width, height, steps, cfg, negative, vary, end, fluxGuidance } = draft;
  const profiles = (draft.profiles ??= {});
  profiles[previous] = { width, height, steps, cfg, negative, vary, end, fluxGuidance };
  Object.assign(
    draft,
    profiles[next] ??
      (zImage
        ? zImageDefaults
        : turbo
          ? turboDefaults
          : {
              steps: variant === "schnell" ? 4 : variant === "dev" ? 20 : 24,
              cfg: variant ? 1 : 7,
              negative: "",
              vary: "seed",
              end: 12,
              fluxGuidance: 3.5,
            }),
  );
  draft.turboVariant = turbo;
  draft.zImage = zImage;
  if (variant || zImage) alignLatentSize(draft);
  draft.fluxVariant = variant;
}

export function compareFamilies(base, adapter) {
  if (base === "conflict" || adapter === "conflict") return "Incompatible";
  if (!familyLabels.has(base) || !familyLabels.has(adapter)) return "Unknown";
  if ((base === "flux" || adapter === "flux") && base.startsWith("flux") && adapter.startsWith("flux"))
    return "Unknown";
  return base === adapter ? "Compatible" : "Incompatible";
}

export function checkLoras(available, model, loras = []) {
  const base = checkpointFamily(available, model);
  const families = loras.map(({ id }) => available?.loras?.find((item) => item.id === id)?.family);
  return families.map((adapter, index) => {
    const status = compareFamilies(base, adapter);
    const other = families.find((name) => compareFamilies(name, adapter) === "Incompatible");
    if (status === "Unknown" && other)
      return {
        status: "Incompatible",
        summary:
          "LoRA " +
          (index + 1) +
          " · Incompatible · " +
          familyLabel(adapter) +
          " with " +
          familyLabel(other) +
          " adapter",
      };
    const prefix = "LoRA " + (index + 1) + " · ";
    if (status === "Compatible")
      return { status, summary: prefix + status + " · " + familyLabel(adapter) };
    if (status === "Unknown" && !familyLabels.has(adapter))
      return { status, summary: prefix + "Unknown family · " + familyLabel(base) + " checkpoint" };
    return {
      status,
      summary: prefix + status + " · " + familyLabel(adapter) + " with " + familyLabel(base),
    };
  });
}

// SD 1.x and 2.x share a latent space. SDXL scales the same layout differently, so the
// wrong decoder loads without an error and ruins the image. Keep in step with assess_decoder.
const decoderGroup = (family) => ({ sd2: "sd15", "sdxl-refiner": "sdxl" })[family] || family;

export function checkDecoder(available, model, id) {
  if (!id) return;
  const base = checkpointFamily(available, model);
  const family = available?.vae?.find((item) => item.id === id)?.family;
  const status = compareFamilies(decoderGroup(base), decoderGroup(family));
  if (status === "Compatible") return { status, summary: "VAE · Compatible · " + familyLabel(family) };
  if (status === "Unknown")
    return { status, summary: "VAE · Unknown family · " + familyLabel(base) + " checkpoint" };
  return {
    status,
    summary: "VAE · Incompatible · " + familyLabel(family) + " with " + familyLabel(base),
  };
}

function adapterName(file) {
  const path = file.file.replace(/\.safetensors$/i, "").split("/");
  if (/^(pytorch_lora_weights|adapter_model|model|lora)$/i.test(path.at(-1))) path.pop();
  const variant = path.join(" / ").replaceAll("_", " ");
  return variant ? file.repo + " · " + variant : file.repo;
}

// Display metadata only. The raw engine ID, filename and family remain authoritative.
// ComfyUI returns its own IDs, so match only a unique, exact managed filename.
export function namedLoras(available, inventory) {
  if (!available.loras.length) return available;
  const byName = new Map();
  const byId = new Map();
  for (const file of inventory) {
    if (file.category !== "loras" || !file.repo || !file.file || !file.local_name) continue;
    byName.set(file.local_name, byName.has(file.local_name) ? null : file);
    byId.set(file.id, file);
  }
  const names = new Map();
  const loras = available.loras.map((entry) => {
    if (entry.source !== "comfy" && entry.source !== "library") return entry;
    const file = entry.source === "comfy" ? byName.get(entry.label) : byId.get(entry.id);
    if (!file || file.local_name !== entry.label) return entry;
    const display = adapterName(file);
    names.set(display, (names.get(display) || 0) + 1);
    return { ...entry, display };
  });
  for (const entry of loras) {
    if (names.get(entry.display) > 1) entry.display += " · " + entry.id.slice(0, 8);
  }
  return { ...available, loras };
}

export function orderedLoras(available, model, selected) {
  const base = checkpointFamily(available, model);
  const used = new Set(selected.map((item) => item.id));
  const peers = available.loras.filter((row) => used.has(row.id));
  const groups = { Compatible: [], Unknown: [], Incompatible: [] };
  for (const item of available.loras) {
    if (used.has(item.id)) continue;
    const conflict = peers.some((row) => compareFamilies(row.family, item.family) === "Incompatible");
    groups[conflict ? "Incompatible" : compareFamilies(base, item.family)].push(item);
  }
  const name = (item) => item.display || item.label || item.id;
  for (const group of Object.values(groups)) group.sort((a, b) => name(a).localeCompare(name(b)));
  return [...groups.Compatible, ...groups.Unknown, ...groups.Incompatible];
}

export function preferredLora(available, model, selected) {
  return orderedLoras(available, model, selected)[0];
}

export function imageSizes(base) {
  return base === "sdxl" || base === "sdxl-refiner" || base === "flux1" || base === "zimage"
    ? [
        ["1∶1", 1024, 1024],
        ["4∶5", 768, 960],
        ["3∶2", 960, 640],
        ["16∶9", 1024, 576],
      ]
    : [
        ["1∶1", 512, 512],
        ["4∶5", 512, 640],
        ["3∶2", 768, 512],
        ["16∶9", 896, 504],
      ];
}

// Presets only change steps and guidance. Switching views never applies one.
export function qualityPresets(base, sampler, variant) {
  const settings =
    variant === "schnell"
      ? [
          [1, 1],
          [2, 1],
          [4, 1],
        ]
      : variant === "dev"
        ? [
            [12, 1],
            [20, 1],
            [28, 1],
          ]
        : sampler === "lcm"
          ? [
              [4, 1],
              [6, 1],
              [8, 1],
            ]
          : base === "sdxl" || base === "sdxl-refiner"
            ? [
                [16, 5],
                [28, 5.5],
                [40, 6],
              ]
            : [
                [12, 6],
                [24, 7],
                [36, 7.5],
              ];
  return ["Fast", "Balanced", "Detailed"].map((name, i) => ({
    name,
    steps: settings[i][0],
    cfg: settings[i][1],
  }));
}

const lcmRepositories = new Map([
  ["sd15", "latent-consistency/lcm-lora-sdv1-5"],
  ["sdxl", "latent-consistency/lcm-lora-sdxl"],
]);

// Offer the optional accelerator only when a matching library download is
// visible to the selected engine. Never classify an adapter by filename alone.
export function findLcm(available, model, inventory) {
  const base = checkpointFamily(available, model);
  const repository = lcmRepositories.get(base);
  if (!repository) return;
  return available.loras.find(
    (adapter) =>
      adapter.family === base &&
      inventory.some(
        (file) =>
          file.category === "loras" &&
          file.repo?.toLowerCase() === repository &&
          (adapter.source === "comfy" ? adapter.label === file.local_name : adapter.id === file.id),
      ),
  );
}

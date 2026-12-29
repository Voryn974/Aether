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
]);

export function familyLabel(family) {
  if (family === "split") return "Incomplete checkpoint";
  return family === "conflict" ? "Conflicting data" : familyLabels.get(family) || "Unknown";
}

export function checkpointFamily(available, id) {
  return available?.checkpoints?.find((item) => item.id === id)?.family;
}

export const isFlux = (family) => ["flux", "flux1", "flux2"].includes(family);

export function verifiedFlux(available, id) {
  const entry = available?.checkpoints?.find((item) => item.id === id);
  return entry?.family === "flux1" && ["dev", "schnell"].includes(entry.fluxVariant)
    ? entry.fluxVariant
    : "";
}

// Save separate controls for the standard, FLUX.1 Dev and Schnell starters.
// Switching away and back must preserve the user's original guidance and prompt.
export function selectProfile(draft, available) {
  const variant = draft.provider === "comfy" ? verifiedFlux(available, draft.model) : "";
  const previous = draft.fluxVariant || "";
  if (previous === variant) return;
  const { steps, cfg, negative, vary, end, fluxGuidance } = draft;
  const profiles = (draft.profiles ??= {});
  profiles[previous || "standard"] = { steps, cfg, negative, vary, end, fluxGuidance };
  Object.assign(
    draft,
    profiles[variant || "standard"] ?? {
      steps: variant === "schnell" ? 4 : variant === "dev" ? 20 : 24,
      cfg: variant ? 1 : 7,
      negative: "",
      vary: "seed",
      end: 12,
      fluxGuidance: 3.5,
    },
  );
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

export function preferredLora(available, model, selected) {
  const base = checkpointFamily(available, model);
  const used = new Set(selected.map((item) => item.id));
  const peers = available.loras.filter((row) => used.has(row.id));
  let first, unknown;
  for (const item of available.loras) {
    if (used.has(item.id)) continue;
    first ??= item;
    if (peers.some((row) => compareFamilies(row.family, item.family) === "Incompatible")) continue;
    const status = compareFamilies(base, item.family);
    if (status === "Compatible") return item;
    if (status === "Unknown") unknown ??= item;
  }
  return unknown || first;
}

export function imageSizes(base) {
  return base === "sdxl" || base === "sdxl-refiner" || base === "flux1"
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

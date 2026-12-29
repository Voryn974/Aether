// The catalog contains repository names and descriptions, never model weights
// or remote images. A click requests current file metadata after approval.
export const loraSuggestions = [
  {
    family: "SD 1.x",
    name: "LCM · SD 1.5",
    repo: "latent-consistency/lcm-lora-sdv1-5",
    note: "Try a faster first draft with the LCM preset on a Stable Diffusion 1.5 checkpoint.",
  },
  {
    family: "SDXL",
    name: "LCM · SDXL",
    repo: "latent-consistency/lcm-lora-sdxl",
    note: "Use the LCM preset to reduce sampling steps on an SDXL base model.",
  },
  {
    family: "SDXL",
    name: "Pixel art",
    repo: "nerijs/pixel-art-xl",
    note: "Give a scene a pixel-art look. Try a short prompt with a simple subject.",
  },
  {
    family: "SDXL",
    name: "Lightning",
    repo: "ByteDance/SDXL-Lightning",
    note: "Choose a 2-, 4- or 8-step LoRA. Match the step count and settings on the model card.",
  },
  {
    family: "SDXL",
    name: "Contrast and light",
    repo: "stabilityai/stable-diffusion-xl-base-1.0",
    note: "An offset adapter from the SDXL authors for scenes with very bright or dark lighting.",
  },
  {
    family: "FLUX.1",
    name: "Watercolor strokes",
    repo: "gokaygokay/Flux-Watercolor-Strokes-LoRA",
    note: "A watercolor style for FLUX.1 dev. Review the publisher’s suggested trigger words.",
  },
  {
    family: "FLUX.1",
    name: "Anti-blur",
    repo: "Shakker-Labs/FLUX.1-dev-LoRA-AntiBlur",
    note: "For an existing FLUX.1 dev setup. Check the model card for strength and trigger words.",
  },
];

export function loraFiles(files) {
  return files.filter(
    (item) =>
      item.category === "loras" &&
      ["image", "other"].includes(item.kind) &&
      item.format === "safetensors",
  );
}

// Generate ready-to-copy instructions only. Aether never starts a shell.
// Keep the config path a single literal even with spaces, quotes or $ signs.
export function launchCommand(system, config, portable = false, desktop = false) {
  if (
    typeof config !== "string" ||
    !config ||
    /[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]/u.test(config)
  )
    return "";
  const windows = system === "Windows";
  if (windows && /[\u2018\u2019\u201a\u201b]/u.test(config)) return "";
  const quoted = "'" + config.replaceAll("'", windows ? "''" : "'\\''") + "'";
  const start =
    windows && portable ? ".\\python_embeded\\python.exe -s ComfyUI\\main.py" : "python main.py";
  return (
    start +
    " --listen 127.0.0.1 --port " +
    (desktop ? "8000" : "8188") +
    " --disable-auto-launch --disable-all-custom-nodes --disable-api-nodes --disable-metadata --extra-model-paths-config " +
    quoted
  );
}

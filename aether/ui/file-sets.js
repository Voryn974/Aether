// Recipes refer to reviewed, public publisher filenames. They contain no download
// URLs or executable instructions. A live lookup provides the revision and digest.
function file(role, category, repo, name, size, optional = false) {
  return { role, category, repo, file: name, size, optional };
}

function image(id, name, note, repo, filename, size, ...extras) {
  return {
    id,
    name,
    note,
    mode: "image",
    files: [file("Complete checkpoint", "checkpoints", repo, filename, size), ...extras],
  };
}

function split(repo, category, filename, size, role) {
  return file(role, category, repo, "split_files/" + category + "/" + filename, size);
}

const sd15 = "stable-diffusion-v1-5/stable-diffusion-v1-5";
const sdxl = "stabilityai/stable-diffusion-xl-base-1.0";
const z = "Comfy-Org/Z-Image-Turbo";
const wan = "Comfy-Org/Wan-2.1";
const audio = "Comfy-Org/stable-audio-open-1.0";

export const fileSets = [
  image(
    "sd15",
    "Stable Diffusion 1.5",
    "Use one full checkpoint for 512 px images. Its built-in decoder is enough to get started.",
    sd15,
    "v1-5-pruned-emaonly.safetensors",
    4265146304,
    file(
      "Fast LCM LoRA",
      "loras",
      "latent-consistency/lcm-lora-sdv1-5",
      "pytorch_lora_weights.safetensors",
      134621556,
      true,
    ),
    file(
      "MSE decoder",
      "vae",
      "stabilityai/sd-vae-ft-mse-original",
      "vae-ft-mse-840000-ema-pruned.safetensors",
      334641190,
      true,
    ),
  ),
  image(
    "sdxl",
    "SDXL Base 1.0",
    "Start with the full checkpoint. Try 1024 × 1024 if your device has enough memory.",
    sdxl,
    "sd_xl_base_1.0.safetensors",
    6938078334,
    file("Pixel art LoRA", "loras", "nerijs/pixel-art-xl", "pixel-art-xl.safetensors", 170543052, true),
    file(
      "Fast LCM LoRA",
      "loras",
      "latent-consistency/lcm-lora-sdxl",
      "pytorch_lora_weights.safetensors",
      393855224,
      true,
    ),
    file(
      "FP16 decoder",
      "vae",
      "madebyollin/sdxl-vae-fp16-fix",
      "sdxl.vae.safetensors",
      334641162,
      true,
    ),
  ),
  image(
    "sd-turbo",
    "SD Turbo",
    "SD 2.x · 512 × 512, 2 steps, CFG 1, Euler and Simple. Includes the text encoder and decoder.",
    "stabilityai/sd-turbo",
    "sd_turbo.safetensors",
    5214561328,
  ),
  image(
    "sdxl-turbo",
    "SDXL Turbo",
    "512 × 512, 2 steps, CFG 1, Euler ancestral and Simple. Includes both encoders and the decoder.",
    "stabilityai/sdxl-turbo",
    "sd_xl_turbo_1.0_fp16.safetensors",
    6938081905,
  ),
  {
    id: "zimage",
    name: "Z-Image Turbo",
    mode: "image",
    comfy: true,
    note: "ComfyUI · 9 steps, CFG 1. The three files work together. Use the matching Qwen encoder and decoder.",
    files: [
      split(z, "diffusion_models", "z_image_turbo_bf16.safetensors", 12309866400, "Image model"),
      split(z, "text_encoders", "qwen_3_4b.safetensors", 8044982048, "Qwen 3 text encoder"),
      split(z, "vae", "ae.safetensors", 335304388, "Image decoder"),
    ],
  },
  {
    ...image(
      "schnell",
      "FLUX.1 Schnell · FP8",
      "ComfyUI · 4 steps. This all-in-one file includes CLIP-L, T5-XXL and the decoder.",
      "Comfy-Org/Flux-1-Schnell",
      "flux1-schnell-fp8.safetensors",
      17236328572,
    ),
    comfy: true,
  },
  {
    ...image(
      "dev",
      "FLUX.1 Dev · FP8",
      "ComfyUI · 20 steps, guidance 3.5. Includes the encoders and decoder. Check the non-commercial license.",
      "Comfy-Org/Flux-1-Dev",
      "flux1-dev-fp8.safetensors",
      17246524772,
      file(
        "Watercolor LoRA",
        "loras",
        "gokaygokay/Flux-Watercolor-Strokes-LoRA",
        "watercolor_strokes.safetensors",
        89745224,
        true,
      ),
    ),
    comfy: true,
  },
  {
    id: "audio",
    name: "Stable Audio Open",
    mode: "audio",
    comfy: true,
    note: "ComfyUI · Pair the audio checkpoint with the T5 text encoder for the Sound starter.",
    files: [
      file("Audio checkpoint", "checkpoints", audio, "stable-audio-open-1.0.safetensors", 4853889016),
      file("T5 Base text encoder", "text_encoders", "google-t5/t5-base", "model.safetensors", 891646390),
    ],
  },
  {
    id: "video",
    name: "Wan 2.1 · Text to video",
    mode: "video",
    comfy: true,
    note: "ComfyUI · Use the 1.3B text-to-video model, its UMT5 encoder and its decoder together.",
    files: [
      split(wan, "diffusion_models", "wan2.1_t2v_1.3B_fp16.safetensors", 2838303560, "Video model"),
      split(
        wan,
        "text_encoders",
        "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
        6735906897,
        "UMT5 text encoder",
      ),
      split(wan, "vae", "wan_2.1_vae.safetensors", 253815318, "Video decoder"),
    ],
  },
];

// Only match curated filenames under the expected owner and folder. A name
// match in a different repository must never make a set appear installed.
export function matchFile(files, wanted) {
  const repo = wanted.repo.toLowerCase();
  return files.find((item) => {
    if (
      item.category !== wanted.category ||
      item.file !== wanted.file ||
      item.repo?.toLowerCase() !== repo
    )
      return false;
    // These starters require the precise publisher object checked by the
    // backend. Older records with matching names alone cannot satisfy them.
    if (repo === z.toLowerCase()) return item.zImage === true;
    if (repo === "stabilityai/sd-turbo") return item.turboVariant === "sd";
    if (repo === "stabilityai/sdxl-turbo") return item.turboVariant === "sdxl";
    if (repo === "comfy-org/flux-1-schnell") return item.fluxVariant === "schnell";
    if (repo === "comfy-org/flux-1-dev") return item.fluxVariant === "dev";
    return true;
  });
}

export function setFor(item) {
  if (!item) return;
  return fileSets.find((set) =>
    set.files.some(
      (part) =>
        part.repo.toLowerCase() === item.repo?.toLowerCase() &&
        part.file === (item.file || item.suggested_file),
    ),
  );
}

export function setStatus(set, inventory, extras = new Set()) {
  const rows = set.files.map((item) => ({
    ...item,
    installed: matchFile(inventory, item),
    selected: !item.optional || extras.has(item.file),
  }));
  const missing = rows.filter((item) => item.selected && !item.installed);
  const required = rows.filter((item) => !item.optional);
  return {
    rows,
    missing,
    required: required.length,
    ready: required.filter((item) => item.installed).length,
    remaining: missing.reduce((n, item) => n + item.size, 0),
  };
}

export function filePath(hardware, category, name = "") {
  const slash = hardware.os === "Windows" ? "\\" : "/";
  return [hardware.root, category, name].join(slash);
}

export function resolveOffers(requested, offers) {
  return requested
    .map((item) => {
      const current = matchFile(offers, item);
      if (!current)
        throw Error(
          item.role +
            " is unavailable from the expected publisher. Check the model card before choosing another version.",
        );
      return current;
    })
    .filter((item) => !item.installed);
}

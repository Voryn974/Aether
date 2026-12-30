// Build immutable requests before asking for consent. This module has no access to files,
// providers or the desktop bridge. Wildcards select literal text, never a path or a script.
import {
  checkDecoder,
  checkLoras,
  checkpointProblem,
  isFlux,
  turboSampler,
  verifiedFlux,
  verifiedTurbo,
  verifiedZImage,
} from "./studio-families.js";

export const MAX_TAKES = 6;
export const LIST_BYTES = 64 * 1024;
const groupName = /^[a-z][a-z0-9]*(?:[-_][a-z0-9]+)*$/;
const groupMarker = /^\[([^\]]+)\]$/;
const unsafeChoice =
  /[\p{Cc}\p{Cf}\p{Cs}<>/\\@{}]|__|\b(?:lora|embedding|file|https?|ftp|script|lyco)\s*:|(?:^|\s)--[a-z]/iu;

export function starterLists() {
  return new Map([
    ["light", ["cool blue hour", "soft window light", "low amber sunlight", "misty morning light"]],
    ["palette", ["sage and ivory", "indigo and gold", "coral and teal", "monochrome ink"]],
    ["medium", ["linocut print", "textured gouache", "cinematic photograph", "colored pencil"]],
    ["view", ["from above", "at eye level", "a wide panorama", "a close-up"]],
  ]);
}

export function listText(lists) {
  return Array.from(lists, ([name, choices]) => "[" + name + "]\n" + choices.join("\n")).join("\n\n");
}

export function readLists(text, fallback = "") {
  if (new TextEncoder().encode(text).length > LIST_BYTES)
    throw Error("Use up to 64 KiB of wildcard text.");
  const lists = new Map();
  let name;
  function add(key) {
    name = key.trim().toLowerCase();
    if (name.length > 24 || !groupName.test(name))
      throw Error("Use short list names starting with a letter, such as [light] or [film_grain].");
    if (lists.has(name)) throw Error("Duplicate list [" + name + "].");
    if (lists.size >= 24) throw Error("Use up to 24 wildcard lists.");
    lists.set(name, []);
  }
  for (const line of text.split(/\r\n?|\n/)) {
    const value = line.trim();
    if (!value) continue;
    const marker = groupMarker.exec(value);
    if (marker) {
      add(marker[1]);
      continue;
    }
    if (!name && !fallback) throw Error("Start each list with a name in brackets, such as [light].");
    if (!name) add(fallback);
    const choices = lists.get(name);
    if (choices.length >= 128 || value.length > 160)
      throw Error("Use up to 128 choices per list and 160 characters per line.");
    if (unsafeChoice.test(value.normalize("NFKC")))
      throw Error(
        "Use plain wildcard text without nested lists, paths, tags, flags or model directives.",
      );
    choices.push(value);
  }
  if (!lists.size) throw Error("Add at least one named list.");
  for (const [key, choices] of lists)
    if (!choices.length) throw Error("Add a choice below [" + key + "].");
  if (new TextEncoder().encode(listText(lists)).length > LIST_BYTES)
    throw Error("Use up to 64 KiB of wildcard text.");
  return lists;
}

// Mix the name and seed so moving a wildcard or adding another doesn't affect its value.
// A repeated name picks the same text, including across positive and negative prompts.
export function expand(text, lists, seed) {
  let count = 0;
  return text.replace(/__([a-zA-Z0-9_-]{1,24}?)__/g, (_, group) => {
    if (++count > 64) throw Error("Use up to 64 wildcards in a prompt.");
    const name = group.toLowerCase();
    const choices = lists.get(name);
    if (!choices) throw Error("Add [" + name + "] to Wildcards or remove __" + group + "__.");
    let value = seed;
    for (const ch of name) value = Math.imul(value ^ ch.charCodeAt(0), 16777619);
    value = Math.imul(value ^ (value >>> 16), 0x45d9f3b);
    return choices[((value ^ (value >>> 16)) >>> 0) % choices.length];
  });
}

export function randomSeed() {
  return crypto.getRandomValues(new Uint32Array(1))[0];
}

export function renderDevices(available) {
  return available?.devices?.length ? available.devices : [{ id: "cpu", label: "CPU", gpu: false }];
}

export const COMPUTE_DEFAULTS = Object.freeze({
  threads: 0,
  ram: 0,
  vram: 0,
  encoder: "",
  decoder: "",
  offload: false,
  attention: "auto",
  segmented: "auto",
  batchedCfg: "auto",
  loraApply: "auto",
  tileSize: 256,
  tileOverlap: 0.5,
});
export const tileSizes = [128, 192, 256, 320, 384, 448, 512];
export const attentionModes = ["auto", "flash", "off"];
export const binaryModes = ["auto", "on", "off"];
export const loraModes = ["auto", "merge", "forward"];

export function computeSections(draft, available) {
  const { encoder, decoder } = draft.compute || COMPUTE_DEFAULTS;
  const used = [draft.device, encoder, decoder];
  return {
    gpu: renderDevices(available).some((v) => v.gpu && used.includes(v.id)),
    lora: !!draft.diffusion?.loras?.length,
    tiles: !!draft.diffusion?.vaeTiling,
  };
}

// Hidden settings remain in the draft if the user switches back. Only active
// overrides from known controls go to the renderer and its approval summary.
export function computeOptions(draft, available) {
  const values = { ...COMPUTE_DEFAULTS, ...draft.compute };
  const selected = computeSections(draft, available);
  const output = {};
  function add(key, valid, reason) {
    if (values[key] === COMPUTE_DEFAULTS[key]) return;
    if (!valid) throw Error(reason);
    output[key] = values[key];
  }
  const { threads, ram, vram, tileOverlap } = values;
  const budget = (n, limit) => Number.isFinite(n) && n >= 0.25 && n <= limit;
  add(
    "threads",
    Number.isInteger(threads) && threads >= 1 && threads <= 256,
    "Choose 1 to 256 CPU threads or 0 for automatic.",
  );
  add("ram", budget(ram, 4096), "Use 0.25 to 4,096 GiB of RAM or 0 for automatic.");
  for (const key of ["encoder", "decoder"])
    add(
      key,
      renderDevices(available).some((v) => v.id === values[key]),
      "Choose an available " + key + " device in Advanced device settings.",
    );
  if (selected.gpu) {
    add("vram", budget(vram, 512), "Use 0.25 to 512 GiB of VRAM or 0 for automatic.");
    add("offload", values.offload === true, "Check the GPU offload setting.");
  }
  add("attention", attentionModes.includes(values.attention), "Choose a supported attention mode.");
  for (const key of ["segmented", "batchedCfg"])
    add(key, binaryModes.includes(values[key]), "Choose a supported memory mode.");
  if (selected.lora)
    add("loraApply", loraModes.includes(values.loraApply), "Choose a supported LoRA mode.");
  if (selected.tiles) {
    add("tileSize", tileSizes.includes(values.tileSize), "Choose a supported VAE tile size.");
    add(
      "tileOverlap",
      Number.isFinite(tileOverlap) &&
        tileOverlap >= 0 &&
        tileOverlap <= 0.75 &&
        Math.abs(tileOverlap * 100 - Math.round(tileOverlap * 100)) < 1e-8,
      "Choose a VAE tile overlap from 0 to 0.75 in increments of 0.01.",
    );
  }
  return output;
}

export function samplerSettings(draft) {
  const prefs = (draft[draft.provider] ??= {
    loras: [],
    vae: "",
    sampler: "",
    scheduler: "",
    clipSkip: 0,
    vaeTiling: false,
    tile: "",
  });
  // Each provider owns its component IDs. Switch only the sampling defaults
  // and remember advanced edits when the user returns to that profile.
  const previous = prefs.turboVariant || "standard";
  const next = draft.turboVariant || "standard";
  if (previous !== next) {
    const { sampler, scheduler, clipSkip } = prefs;
    const profiles = (prefs.samplingProfiles ??= {});
    profiles[previous] = { sampler, scheduler, clipSkip };
    Object.assign(prefs, profiles[next] ?? turboSampler(next));
    prefs.turboVariant = draft.turboVariant;
  }
  return prefs;
}

export function advancedOptions(draft, available) {
  const { loras, vae, sampler, scheduler, clipSkip, vaeTiling, tile } = samplerSettings(draft);
  const opts = {};
  if (draft.source) {
    if (!/^[a-f0-9]{64}$/.test(draft.source.token)) throw Error("Choose the starting image again.");
    if (!Number.isFinite(draft.strength) || draft.strength < 0.01 || draft.strength > 1)
      throw Error("Set denoise strength between 1% and 100%.");
    opts.initImage = draft.source.token;
    opts.strength = draft.strength;
  }
  if (draft.provider === "diffusion") {
    const target = draft.device || "cpu";
    if (!renderDevices(available).some((v) => v.id === target))
      throw Error("The selected render device is unavailable. Refresh or choose another device.");
    opts.device = target;
    const compute = computeOptions(draft, available);
    if (Object.keys(compute).length) opts.compute = compute;
  }
  if (loras.length > 3 || new Set(loras.map((l) => l.id)).size !== loras.length)
    throw Error("Choose at most three different LoRAs.");
  const mismatch = checkLoras(available, draft.model, loras).find(
    (row) => row.status === "Incompatible",
  );
  if (mismatch) throw Error(mismatch.summary + ". Choose a compatible checkpoint or remove this LoRA.");
  for (const { id, weight } of loras) {
    if (!available.loras.some((v) => v.id === id))
      throw Error("A LoRA is unavailable. Refresh the list or remove it.");
    if (!Number.isFinite(weight) || Math.abs(weight) < 0.000001 || Math.abs(weight) > 2)
      throw Error("Set each LoRA weight between −2 and 2. Remove a LoRA to disable it.");
  }
  const variant = draft.fluxVariant;
  if (!variant && !draft.zImage && vae && !available.vae.some((v) => v.id === vae))
    throw Error("The selected VAE is unavailable. Refresh the list or choose the checkpoint VAE.");
  const decoder = !variant && !draft.zImage && checkDecoder(available, draft.model, vae);
  if (decoder?.status === "Incompatible")
    throw Error(decoder.summary + ". Choose a matching VAE or use the checkpoint decoder.");
  if (loras.length) opts.loras = loras.map(({ id, weight }) => ({ id, weight }));
  if (draft.zImage) {
    if (draft.provider !== "comfy" || !verifiedZImage(available, draft.model))
      throw Error("Refresh the Z-Image Turbo files in ComfyUI.");
    if (draft.cfg !== 1 || (draft.iterations > 1 && draft.vary === "cfg"))
      throw Error("Z-Image Turbo uses fixed CFG 1. Vary steps or seed instead.");
    Object.assign(opts, { zImage: true, sampler: "res_multistep", scheduler: "simple" });
  } else if (variant) {
    if (draft.provider !== "comfy" || variant !== verifiedFlux(available, draft.model))
      throw Error("Reconnect ComfyUI and select a verified all-in-one FLUX.1 checkpoint.");
    if (draft.cfg !== 1 || (draft.iterations > 1 && draft.vary === "cfg"))
      throw Error("FLUX.1 uses fixed CFG. Vary the steps or seed instead.");
    Object.assign(opts, { fluxVariant: variant, sampler: "euler", scheduler: "simple" });
    if (variant === "dev") {
      const guidance = draft.fluxGuidance ?? 3.5;
      if (!Number.isFinite(guidance) || guidance < 0 || guidance > 10)
        throw Error("Choose FLUX guidance from 0 to 10.");
      opts.fluxGuidance = guidance;
    }
  } else {
    if (vae) opts.vae = vae;
    if (sampler) opts.sampler = sampler;
    if (scheduler) opts.scheduler = scheduler;
    if (clipSkip) opts.clipSkip = clipSkip;
  }
  if (vaeTiling) opts.vaeTiling = true;
  if (tile && draft.provider === "diffusion") opts.tile = tile;
  return opts;
}

export function workflowModel(workflow, selection) {
  const checkpoints = new Set();
  for (const node of Object.values(workflow)) {
    if (node?.class_type !== "CheckpointLoaderSimple") continue;
    const name = node.inputs?.ckpt_name;
    if (typeof name === "string" && name !== "{{model}}") checkpoints.add(name);
  }
  const [literal] = checkpoints;
  if (checkpoints.size > 1 || (literal && selection && literal !== selection))
    throw Error(
      "The workflow specifies a different checkpoint. Choose that checkpoint or use {{model}}.",
    );
  if (literal) return literal;
  if (!JSON.stringify(workflow).includes("{{model}}")) return "workflow";
  if (!selection) throw Error("Connect ComfyUI and choose a checkpoint first.");
  return selection;
}

export function fitSource(width, height, currentWidth, currentHeight, max, step = 8) {
  const aspect = width / height;
  if (
    ![width, height].every((v) => Number.isInteger(v) && v > 0) ||
    aspect > max / 256 ||
    aspect < 256 / max
  )
    return;
  const current = Math.max(currentWidth, currentHeight);
  const estimate = Number.isFinite(current) ? current : 512;
  const size = Math.min(max, Math.max(estimate, 256 * Math.max(aspect, 1 / aspect)));
  const round = (n) => step * Math.round(n / step);
  return aspect >= 1 ? [round(size), round(size / aspect)] : [round(size * aspect), round(size)];
}

function variations(draft, count) {
  const { width, height, seed, steps, cfg, vary, end } = draft;
  const side = draft.provider === "diffusion" ? 1024 : 1536;
  const increment = draft.fluxVariant || draft.zImage ? 16 : 8;
  if (![width, height].every((n) => Number.isInteger(n) && n >= 256 && n <= side && n % increment === 0))
    throw Error("Choose dimensions between 256 and " + side + " in multiples of " + increment + ".");
  if (!Number.isInteger(seed) || seed < -1 || seed > 4294967295)
    throw Error("Use seed −1 for random or a number from 0 to 4294967295.");
  if (!Number.isInteger(steps) || steps < 1 || steps > 100) throw Error("Use between 1 and 100 steps.");
  if (!Number.isFinite(cfg) || cfg < 0 || cfg > 30) throw Error("Use guidance between 0 and 30.");
  const first = seed === -1 ? randomSeed() : seed;
  const axis = count === 1 ? "seed" : vary;
  if (!["steps", "cfg", "seed"].includes(axis)) throw Error("Choose what to vary between images.");
  if (
    axis === "steps" &&
    (!Number.isInteger(end) || end < 1 || end > 100 || Math.abs(end - steps) < count - 1)
  )
    throw Error("Choose an end step between 1 and 100 with a distinct value per iteration.");
  if (
    axis === "cfg" &&
    (!Number.isFinite(end) ||
      end < 0 ||
      end > 30 ||
      Math.abs(Math.round(end * 100) - Math.round(cfg * 100)) < count - 1)
  )
    throw Error("Choose ending guidance between 0 and 30 with a distinct value per iteration.");
  return Array.from({ length: count }, (_, i) => {
    const result = { width, height, steps, cfg, seed: first };
    if (axis === "seed") result.seed = (first + i) >>> 0;
    else {
      const amount = draft[axis] + ((end - draft[axis]) * i) / (count - 1);
      result[axis] = axis === "steps" ? Math.round(amount) : Number(amount.toFixed(2));
    }
    return result;
  });
}

// ComfyUI fills only exact placeholders. Follow the sampler's actual links,
// since imported graphs can use different node IDs from the starter. Python
// still validates the entire original graph before it can reach the renderer.
function workflowInputs(draft, graph) {
  const nodes = Object.values(graph);
  const samplers = nodes.filter((node) => node?.class_type === "KSampler");
  const sampler = samplers[0]?.inputs;
  if (samplers.length !== 1 || !sampler) throw Error("Use one KSampler in the image workflow.");
  if (
    typeof sampler.sampler_name !== "string" ||
    typeof sampler.scheduler !== "string" ||
    !Number.isFinite(sampler.denoise)
  )
    throw Error("Check the sampler name, scheduler and denoise settings in the workflow.");
  function linked(field, kind) {
    const edge = sampler[field];
    const node = Array.isArray(edge) && graph[edge[0]];
    if (node?.class_type !== kind || !node.inputs)
      throw Error("Connect the KSampler " + field + " input to " + kind + ".");
    return node.inputs;
  }
  const latent = linked("latent_image", "EmptyLatentImage");
  const negative = linked("negative", "CLIPTextEncode").text;
  if (linked("positive", "CLIPTextEncode").text !== "{{prompt}}" || typeof negative !== "string")
    throw Error("Use {{prompt}} for the positive text and a string for the negative text.");
  const settings = { ...draft };
  for (const key of ["width", "height", "steps", "cfg", "seed"]) {
    const value = ["width", "height"].includes(key) ? latent[key] : sampler[key];
    if (value === "{{" + key + "}}") continue;
    if (!Number.isFinite(value) || (key === "seed" && value < 0))
      throw Error("Check the workflow " + key + " value or use {{" + key + "}}.");
    settings[key] = value;
  }
  const labels = [
    "Sampler · " + sampler.sampler_name + " · " + sampler.scheduler + " · Denoise " + sampler.denoise,
  ];
  for (const node of nodes) {
    const fields = node?.inputs;
    if (node?.class_type === "UNETLoader") labels.push("Model · " + fields?.unet_name);
    if (node?.class_type === "CLIPLoader") labels.push("CLIP · " + fields?.clip_name);
    if (node?.class_type === "VAELoader") labels.push("VAE · " + fields?.vae_name);
    if (node?.class_type === "ModelSamplingSD3") labels.push("Sampling shift · " + fields?.shift);
  }
  return { settings, negative, labels };
}

export function imagePlan(draft, lists, available, prepare, starter) {
  const { provider, prompt, negative, iterations } = draft;
  const comfy = provider === "comfy";
  const local = comfy || provider === "diffusion";
  const custom = comfy && !!draft.workflow;
  if (local) {
    const checkpoint = available.checkpoints?.find((entry) => entry.id === draft.model);
    const problem = checkpointProblem(checkpoint, provider, custom);
    if (problem) throw Error(problem);
    if (checkpoint?.zImage && !draft.zImage) throw Error("Choose the Z-Image Turbo starter first.");
    if (draft.turboVariant && draft.turboVariant !== verifiedTurbo(available, draft.model))
      throw Error("The Turbo checkpoint changed. Refresh and review your settings.");
    if (isFlux(checkpoint?.family) && !draft.fluxVariant)
      throw Error("Reconnect ComfyUI and select a verified all-in-one FLUX.1 checkpoint.");
  }
  const count = local && !custom ? iterations : 1;
  if (!Number.isInteger(count) || count < 1 || count > MAX_TAKES)
    throw Error("Choose between 1 and " + MAX_TAKES + " iterations.");
  const advanced = local && !custom ? advancedOptions(draft, available) : {};
  const workflow = comfy ? (custom ? JSON.parse(draft.workflow) : starter) : null;
  const inputs = custom ? workflowInputs(draft, workflow) : null;
  const runs = local ? variations(inputs?.settings ?? draft, count) : [{ seed: randomSeed() }];
  const limit = provider === "diffusion" ? 4096 : 32768;
  return runs.map((settings) => {
    if (
      advanced.initImage &&
      (draft.turboVariant || draft.zImage) &&
      settings.steps * advanced.strength < 1
    )
      throw Error(
        "Turbo needs at least one denoising step. Raise strength or steps for every iteration.",
      );
    const raw = expand(prompt.trim(), lists, settings.seed);
    const prepared = prepare(raw, "image", !local);
    if (!raw) throw Error("Enter an image prompt first.");
    if (prepared.length > limit)
      throw Error(
        "Shorten the expanded prompt or custom instructions to fit " +
          limit.toLocaleString() +
          " characters.",
      );
    const options = {};
    if (local) {
      // A literal negative is already in the graph. Never expand it, or send
      // the unused contents of the negative prompt field in its place.
      const useNegative =
        !draft.fluxVariant && !draft.zImage && (!inputs || inputs.negative === "{{negative}}");
      const avoid = useNegative ? expand(negative, lists, settings.seed) : "";
      if (avoid.length > 4096) throw Error("Shorten the expanded negative prompt to 4,096 characters.");
      Object.assign(options, settings, advanced, { negative: avoid });
      if (comfy) options.workflow = workflow;
    }
    const run = { raw, prompt: prepared, options };
    if (inputs) {
      const text = inputs.negative;
      run.workflowReview = {
        labels: inputs.labels,
        negative: text === "{{negative}}" ? options.negative : text === "{{prompt}}" ? prepared : text,
      };
    }
    return run;
  });
}

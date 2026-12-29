import { box, btn, field, hint, input, make, numberField, stack, title } from "./kit.js";
import { fold, menu } from "./studio-controls.js";
import {
  COMPUTE_DEFAULTS,
  attentionModes,
  binaryModes,
  computeOptions,
  computeSections,
  loraModes,
  renderDevices,
  tileSizes,
} from "./studio-plan.js";

const modeName = {
  auto: "Automatic",
  flash: "Flash",
  on: "On",
  off: "Off",
  merge: "Merge",
  forward: "Forward",
};
const modeList = (values) => values.map((value) => [value, modeName[value]]);
const row = (...children) => box("pair", ...children);

export function describeCompute(values, available) {
  if (!values) return [];
  const result = [];
  const limits = [];
  if (values.threads) limits.push(values.threads + " CPU threads");
  if (values.ram) limits.push("RAM target " + values.ram + " GiB");
  if (values.vram) limits.push("VRAM target " + values.vram + " GiB");
  if (values.offload) limits.push("Keep GPU weights in RAM");
  if (limits.length) result.push(limits.join(" · "));
  for (const [key, label] of [
    ["encoder", "CLIP encoder"],
    ["decoder", "VAE decoder"],
  ]) {
    if (values[key])
      result.push(label + " · " + renderDevices(available).find((v) => v.id === values[key]).label);
  }
  const modes = [];
  for (const [key, label] of [
    ["attention", "Attention"],
    ["segmented", "Segmented compute"],
    ["batchedCfg", "CFG batching"],
    ["loraApply", "LoRA mode"],
  ])
    if (values[key]) modes.push(label + " " + modeName[values[key]].toLowerCase());
  if (modes.length) result.push(modes.join(" · "));
  if (values.tileSize || values.tileOverlap !== undefined)
    result.push(
      "VAE tiles · " +
        (values.tileSize ?? COMPUTE_DEFAULTS.tileSize) +
        " px · " +
        Math.round((values.tileOverlap ?? COMPUTE_DEFAULTS.tileOverlap) * 100) +
        "% overlap",
    );
  return result;
}

export function advancedDevice(draft, available, hardware) {
  const summary = hint();
  const controls = stack();
  const values = (draft.compute ??= { ...COMPUTE_DEFAULTS });
  const devices = renderDevices(available);
  const panel = fold("Advanced device settings", summary, controls, draft, "advancedDevice");
  let gpu, lora, tiles, reset;
  const warning = hint();
  warning.classList.add("warn");
  warning.setAttribute("role", "status");
  function update() {
    const active = computeSections(draft, available);
    gpu.hidden = !active.gpu;
    lora.hidden = !active.lora;
    tiles.hidden = !active.tiles;
    reset.disabled = Object.keys(COMPUTE_DEFAULTS).every((key) => values[key] === COMPUTE_DEFAULTS[key]);
    const warnings = [];
    try {
      const overrides = computeOptions(draft, available);
      const count = Object.keys(overrides).length;
      summary.textContent = count === 0 ? "Auto" : count === 1 ? "1 change" : count + " changes";
      if (hardware.cores && overrides.threads > hardware.cores)
        warnings.push("This exceeds the detected " + hardware.cores + " logical CPU cores.");
      if (hardware.available && overrides.ram * 1024 ** 3 > hardware.available)
        warnings.push("The RAM target exceeds the current free memory estimate.");
    } catch (error) {
      summary.textContent = "Check values";
      warnings.push(error.message);
    }
    warning.hidden = !warnings.length;
    warning.textContent = warnings.join(" ");
  }
  function number(key, label, min, max, step) {
    const el = numberField(values[key], min, max, step);
    el.name = key;
    el.oninput = () => {
      values[key] = el.valueAsNumber;
      update();
    };
    return field(label, el);
  }
  function choose(key, label, items) {
    const el = menu(items, String(values[key]), (v) => {
      values[key] = key === "tileSize" ? Number(v) : v;
      update();
    });
    el.name = key;
    return field(label, el);
  }
  function stage(key, label) {
    const options = [["", "Follow main"], ...devices.map((v) => [v.id, v.label])];
    if (!options.some(([id]) => id === values[key])) options.push([values[key], "Unavailable"]);
    return choose(key, label, options);
  }
  function populate() {
    const offload = input("", "", "checkbox");
    offload.name = "offload";
    offload.checked = values.offload;
    offload.onchange = () => {
      values.offload = offload.checked;
      update();
    };
    gpu = row(
      number("vram", "VRAM target (GiB)", 0, 512, 0.25),
      make("label", "studio-tiling", offload, "Keep GPU weights in RAM"),
    );
    lora = choose("loraApply", "LoRA application", modeList(loraModes));
    tiles = row(
      choose(
        "tileSize",
        "VAE tile size",
        tileSizes.map((n) => [String(n), n + " px"]),
      ),
      number("tileOverlap", "Tile overlap", 0, 0.75, 0.01),
    );
    reset = btn(
      "Reset device settings",
      "undo",
      () => {
        Object.assign(values, COMPUTE_DEFAULTS);
        populate();
      },
      "subtle",
    );
    controls.replaceChildren(
      title("Device placement"),
      row(stage("encoder", "CLIP encoder"), stage("decoder", "VAE decoder")),
      hint("Follow main uses the selected render device. Select CPU to free GPU memory for sampling."),
      title("Resource targets"),
      row(number("threads", "CPU threads", 0, 256, 1), number("ram", "RAM target (GiB)", 0, 4096, 0.25)),
      gpu,
      hint("Use 0 for automatic. Memory targets are estimates. Peak use can be higher."),
      warning,
      title("Engine options"),
      row(
        choose("attention", "Attention", modeList(attentionModes)),
        choose("segmented", "Segmented compute", modeList(binaryModes)),
      ),
      row(choose("batchedCfg", "CFG batching", modeList(binaryModes)), lora),
      tiles,
      hint(
        "LoRA and VAE tile controls appear when enabled in LoRAs & VAE. Some combinations require specific model and driver support.",
      ),
      reset,
    );
    update();
  }
  populate();
  return { panel, update };
}

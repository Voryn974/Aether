import {
  box,
  btn,
  chip,
  commitButton,
  confirmAction,
  group,
  heading,
  hint,
  make,
  para,
  row,
  spacer,
  stack,
  toast,
} from "./kit.js";
import { addLora } from "./studio-controls.js";
import {
  checkpointFamily,
  familyLabel,
  findLcm,
  qualityPresets,
  turboDefaults,
  turboLabel,
  turboSampler,
  zImageDefaults,
} from "./studio-families.js";
import { samplerSettings } from "./studio-plan.js";

export function viewSwitch(draft, family, redraw) {
  const custom = draft.provider === "comfy" && draft.workflow;
  const tabs = group(
    [
      ["simple", "Simple", "sparkle"],
      ["advanced", "Advanced", "sliders"],
    ],
    draft.advanced || custom ? "advanced" : "simple",
    (id) => {
      if (custom && id === "simple") {
        toast("Restore the starter below to switch from a custom workflow.");
        return;
      }
      draft.advanced = id === "advanced";
      redraw();
    },
  );
  tabs.classList.add("studio-switch");
  tabs.setAttribute("aria-label", "Image controls");
  const profile = draft.zImage
    ? "Z-Image Turbo"
    : draft.fluxVariant === "dev"
      ? "FLUX.1 Dev"
      : draft.fluxVariant
        ? "FLUX.1 Schnell"
        : draft.turboVariant
          ? turboLabel(draft.turboVariant)
          : familyLabel(family);
  return box(
    "row wrap",
    tabs,
    spacer(),
    chip(custom ? "Custom workflow" : draft.model ? profile : "Choose model"),
  );
}

function settingsText(draft, prefs) {
  const parts = [
    draft.steps + " steps",
    "CFG " + draft.cfg,
    draft.seed === -1 ? "Random seed" : "Seed " + draft.seed,
  ];
  if (draft.fluxVariant) {
    if (draft.fluxVariant === "dev") parts.push("Guidance " + draft.fluxGuidance);
    return parts.join(" · ");
  }
  if (prefs.sampler) parts.push(prefs.sampler.replaceAll("_", " ").toUpperCase());
  if (prefs.scheduler) parts.push(prefs.scheduler);
  if (prefs.clipSkip) parts.push("CLIP skip " + prefs.clipSkip);
  if (draft.negative) parts.push("Negative prompt");
  if (prefs.tile) parts.push("Seamless " + prefs.tile.toUpperCase());
  if (prefs.vaeTiling) parts.push("Tiled VAE");
  return parts.join(" · ");
}

export function zImagePreset(draft, redraw) {
  const action = btn(
    "Reset Turbo",
    "refresh",
    () => {
      Object.assign(draft, zImageDefaults);
      redraw();
    },
    "subtle",
  );
  action.title = "Restore 1024 × 1024, 9 steps and seed variation";
  return box(
    "stack studio-presets studio-turbo",
    row(heading("Z-Image Turbo"), spacer(), action),
    hint(draft.steps + " steps · RES multistep · Simple · CFG 1"),
    hint("Start at 1024 × 1024. Use Advanced to adjust steps and seed."),
  );
}

export function turboPresets(draft, redraw, form) {
  const prefs = samplerSettings(draft);
  const defaults = turboSampler(draft.turboVariant);
  const name = turboLabel(draft.turboVariant);
  const sampler = defaults.sampler === "euler" ? "Euler" : "Euler ancestral";
  const reset = btn(
    "Reset Turbo",
    "refresh",
    async () => {
      if (
        draft.negative &&
        !(await confirmAction(
          "Reset Turbo settings?",
          stack(
            para(
              "This clears the negative prompt and restores 512 × 512, 2 steps, CFG 1 and the recommended sampler. Your main prompt, reference image and components stay in place.",
            ),
          ),
          "Reset Turbo",
        ))
      )
        return;
      if (!reset.isConnected) return;
      Object.assign(draft, turboDefaults);
      Object.assign(prefs, defaults);
      redraw();
    },
    "subtle",
  );
  reset.title =
    "Restore the 512 × 512 preset, 2 steps, CFG 1, seed variation and an empty negative prompt";
  const steps = box("row studio-quality");
  const help = hint();
  for (const count of [1, 2, 3, 4]) {
    const choose = btn(
      count === 1 ? "1 step" : count + " steps",
      null,
      () => {
        draft.steps = count;
        redraw();
      },
      "size-option",
    );
    steps.append(choose);
  }
  function sync() {
    const tuned =
      draft.cfg === 1 &&
      !draft.negative &&
      Object.entries(defaults).every(([key, value]) => prefs[key] === value);
    Array.from(steps.children).forEach((choose, index) => {
      const count = index + 1;
      choose.setAttribute("aria-pressed", String(draft.steps === count));
      choose.disabled = !!draft.source && count * draft.strength < 1;
      choose.title = choose.disabled ? "Increase denoise strength to use this step count." : "";
    });
    if (draft.source && draft.steps * draft.strength < 1)
      help.textContent = "Increase steps or denoise strength to keep at least one denoising step.";
    else
      help.textContent =
        tuned && draft.steps <= 4
          ? sampler + " · Simple · CFG 1. Start at 512 × 512. Guidance is off at CFG 1."
          : "Custom settings. Reset Turbo restores 512 × 512, 2 steps, " +
            sampler +
            ", Simple, CFG 1 and an empty negative prompt.";
  }
  form.addEventListener("input", sync);
  form.addEventListener("change", sync);
  sync();
  return box("stack studio-presets studio-turbo", row(heading(name), spacer(), reset), steps, help);
}

export function simplePresets(draft, available, inventory, redraw) {
  const prefs = samplerSettings(draft);
  const base = checkpointFamily(available, draft.model);
  const lcm = findLcm(available, draft.model, inventory);
  const presets = qualityPresets(base, prefs.sampler, draft.fluxVariant);
  const buttons = box("row studio-quality");
  const active = presets.find((item) => item.steps === draft.steps && item.cfg === draft.cfg);
  for (const preset of presets) {
    const button = btn(
      preset.name,
      null,
      () => {
        draft.steps = preset.steps;
        draft.cfg = preset.cfg;
        redraw();
      },
      "size-option",
    );
    button.title =
      "Set " + preset.steps + (preset.steps === 1 ? " step" : " steps") + " and CFG " + preset.cfg;
    if (draft.fluxVariant === "dev") button.title += " · Keep guidance at " + draft.fluxGuidance;
    button.setAttribute("aria-pressed", String(active === preset));
    buttons.append(button);
  }
  const current = hint(settingsText(draft, prefs));
  const section = box(
    "stack studio-presets",
    row(make("span", "", "Quality"), spacer(), active ? null : chip("Custom")),
    buttons,
    current,
  );
  if (lcm && (prefs.sampler !== "lcm" || !prefs.loras.some((item) => item.id === lcm.id))) {
    section.append(
      btn(
        "Set up fast LCM rendering",
        "sparkle",
        async () => {
          if (prefs.loras.length >= 3 && !prefs.loras.some((item) => item.id === lcm.id))
            return toast("Remove an active LoRA before adding the LCM accelerator.");
          const confirm = await confirmAction(
            "Set up LCM rendering?",
            stack(
              heading(lcm.label),
              para(
                "Use this LoRA at weight 1 with the LCM sampler, Normal scheduler, 6 steps and guidance 1.",
              ),
              hint(
                "Other adapters, dimensions and device settings stay as they are. Review all settings before generating.",
              ),
            ),
            "Apply LCM",
          );
          if (!confirm || !section.isConnected) return;
          if (!addLora(draft, lcm.id)) return;
          prefs.loras.find((item) => item.id === lcm.id).weight = 1;
          prefs.sampler = "lcm";
          prefs.scheduler = "normal";
          draft.steps = 6;
          draft.cfg = 1;
          redraw();
        },
        "subtle",
      ),
    );
  }
  return section;
}

export function connectPanel(available, error, connect, browse, service) {
  const scan = commitButton(available ? "Scan again" : "Connect ComfyUI", "link", connect, "secondary");
  const explanation = hint(
    error ||
      (available
        ? "No full checkpoints found. Connect the library to ComfyUI and scan again."
        : "Start " + service + ". Connect to find checkpoints, LoRAs and VAEs."),
  );
  if (error) explanation.classList.add("warn");
  explanation.setAttribute("role", "status");
  return box(
    "stack studio-connect",
    explanation,
    box("row wrap", scan, btn("Browse models", "cube", browse, "subtle")),
  );
}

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
import { checkpointFamily, familyLabel, findLcm, qualityPresets } from "./studio-families.js";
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
  const profile =
    draft.fluxVariant === "dev"
      ? "FLUX.1 Dev"
      : draft.fluxVariant
        ? "FLUX.1 Schnell"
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

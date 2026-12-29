import { box, btn, chip, heading, hint, make, para, row, stack, tool } from "./kit.js";

import { familyLabel } from "./studio-families.js";
import { launchCommand, loraSuggestions } from "./adapter-options.js";

export function loraCatalog({ family, choose, blocked, lookup }) {
  const categories = ["All", ...new Set(loraSuggestions.map((item) => item.family))];
  const filters = box("tabs");
  for (const name of categories) {
    const button = btn(name, null, () => choose(name), name === family ? "chosen" : "");
    button.setAttribute("aria-pressed", String(name === family));
    filters.append(button);
  }
  const cards = box("cards");
  for (const item of loraSuggestions) {
    if (family !== "All" && item.family !== family) continue;
    const view = btn("View LoRAs", "right", () => lookup(item.repo), "subtle");
    view.disabled = blocked;
    cards.append(
      box(
        "card model stack",
        row(chip(item.family)),
        box("grow", heading(item.name), hint(item.repo), para(item.note)),
        row(hint("Hugging Face"), view),
      ),
    );
  }
  return stack(
    heading("LoRAs for images"),
    para(
      "Pick an adapter for your checkpoint. Studio checks each selected file and lets you adjust its strength.",
    ),
    filters,
    cards,
    hint(
      "Family labels here describe the publishers’ intended base models. Studio checks the files you actually select. Some FLUX workflows require separate components that the simple checkpoint loader cannot use.",
    ),
  );
}

export function comfyGuide(hardware, copy, desktop = false) {
  const { os, comfy_config: config } = hardware;
  const portable = os === "Windows";
  const guide = stack(
    para(
      "Use a trusted local ComfyUI installation. Aether builds the workflow for you. The separate On-device image engine also works without ComfyUI.",
    ),
    row(
      heading("1. Get ComfyUI"),
      tool("Copy installation guide URL", "copy", () =>
        copy("https://docs.comfy.org/installation/desktop"),
      ),
    ),
    hint(
      "In Studio, choose Desktop for port 8000 or Standard for 8188. Use only a trusted service on 127.0.0.1. If your files are already in its model folders, skip to step 3.",
    ),
    row(
      heading("2. Share Aether’s model library"),
      tool("Copy library configuration path", "copy", () => copy(config)),
    ),
    make("pre", "", config),
    hint(
      "This generated configuration points to downloaded weights. Use it with a local installation that you trust. Restart ComfyUI after adding it.",
    ),
  );
  function command(label, portableBuild) {
    const text = launchCommand(os, config, portableBuild, desktop);
    if (!text) return;
    guide.append(
      row(
        hint(label),
        tool("Copy " + label, "copy", () => copy(text)),
      ),
      make("pre", "", text),
    );
  }
  if (portable) command("PowerShell in the portable ComfyUI folder", true);
  command(
    (portable ? "PowerShell" : "Terminal") + " in the ComfyUI folder with its Python environment active",
    false,
  );
  guide.append(
    heading("3. Connect and generate"),
    para(
      "Open Create studio, choose Image and ComfyUI, then connect or scan again. Pick a full checkpoint, add optional LoRAs and enter your prompt.",
    ),
    hint(
      "Use standalone .safetensors files at the top level of checkpoints, loras and vae. Aether only contacts the local server. ComfyUI manages its own history, network access, GPU and input files.",
    ),
  );
  return make("details", "meta comfy-guide", make("summary", "", "Set up ComfyUI"), guide);
}

export function publicResults(found, { back, lookup, blocked }) {
  const list = stack(
    row(btn("LoRA catalog", "back", back, "subtle"), hint(found.results.length + " repositories")),
    heading("Results for “" + found.query + "”"),
    hint("Publisher tags are suggestions. Check the model card, license and files before downloading."),
  );
  if (!found.results.length)
    list.append(
      para(
        "No matching public image adapters in the top results. Try a different term or paste an exact owner/repository.",
      ),
    );
  for (const result of found.results) {
    const open = btn("View files", "right", () => lookup(result.repo), "subtle");
    open.disabled = blocked;
    list.append(
      box("card row wrap", box("grow filename", result.repo), chip(familyLabel(result.family)), open),
    );
  }
  return list;
}

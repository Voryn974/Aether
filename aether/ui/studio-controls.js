import {
  box,
  btn,
  closeModal,
  commitButton,
  editArea,
  field,
  hint,
  input,
  make,
  modal,
  numberField,
  options as setOptions,
  para,
  problem,
  row,
  select,
  spacer,
  stack,
  toast,
  tool,
} from "./kit.js";
import {
  LIST_BYTES,
  MAX_TAKES,
  listText,
  randomSeed,
  readLists,
  renderDevices,
  samplerSettings,
  starterLists,
} from "./studio-plan.js";
import {
  checkDecoder,
  checkLoras,
  checkpointFamily,
  familyLabel,
  imageSizes,
  orderedLoras,
  preferredLora,
} from "./studio-families.js";

const samplers = [
  ["", "Engine default"],
  ["euler", "Euler"],
  ["euler_ancestral", "Euler ancestral"],
  ["heun", "Heun"],
  ["dpmpp_2m", "DPM++ 2M"],
  ["dpmpp_2m_sde", "DPM++ 2M SDE"],
  ["lms", "LMS"],
  ["lcm", "LCM"],
];
const schedulers = [
  ["", "Engine default"],
  ["normal", "Normal"],
  ["karras", "Karras"],
  ["exponential", "Exponential"],
  ["sgm_uniform", "SGM uniform"],
  ["simple", "Simple"],
  ["beta", "Beta"],
];

export function menu(items, value, changed) {
  const control = select(items, value);
  const title = () => (control.title = control.selectedOptions[0]?.textContent || "");
  title();
  control.onchange = () => {
    title();
    changed(control.value);
  };
  return control;
}

export function devicePanel(draft, available, refresh, enabled, changed) {
  const devices = renderDevices(available);
  const choices = devices.map((v) => [v.id, v.label]);
  const id = draft.device || "cpu";
  if (!devices.some((v) => v.id === id)) choices.push([id, "Unavailable · choose a device"]);
  const message = hint();
  const update = (value) => {
    draft.device = value;
    const current = devices.find((v) => v.id === value);
    message.hidden = !!current && devices.some((v) => v.gpu);
    message.classList.toggle("warn", !current);
    message.textContent = !current
      ? "That render device is unavailable. Refresh or choose another."
      : "No compatible GPU detected. Check your graphics driver and refresh.";
  };
  const device = menu(choices, id, (value) => {
    update(value);
    changed();
  });
  device.name = "device";
  device.disabled = !enabled;
  update(id);
  if (!enabled) message.hidden = true;
  const scan = tool("Refresh render devices", "refresh", async () => {
    scan.disabled = true;
    try {
      await refresh();
    } finally {
      scan.disabled = false;
    }
  });
  return box("stack", box("row studio-device", field("Render device", device), scan), message);
}

function number(name, draft, key, min, max, step = 1) {
  const value = numberField(draft[key], min, max, step);
  value.name = key;
  value.oninput = () => (draft[key] = value.valueAsNumber);
  return field(name, value);
}

export function fold(label, detail, body, draft, key) {
  const area = make(
    "details",
    "studio-fold " + key,
    make("summary", "", make("span", "", label), detail),
    body,
  );
  area.open = !!draft[key];
  area.ontoggle = () => {
    if (area.isConnected) draft[key] = area.open;
  };
  return area;
}

function insertToken(editor, name) {
  const start = editor.selectionStart;
  const end = editor.selectionEnd;
  const before = editor.value.slice(0, start);
  const after = editor.value.slice(end);
  const token = (/\S$/.test(before) ? " " : "") + "__" + name + "__" + (/^\w/.test(after) ? " " : "");
  if (before.length + after.length + token.length > editor.maxLength)
    return toast("Shorten the prompt to make room for this wildcard.");
  editor.setRangeText(token, start, end, "end");
  editor.dispatchEvent(new Event("input", { bubbles: true }));
  editor.focus();
}

// Session lists are changed only when the user accepts the editor or an insert.
// Importing a file merely proposes changes. It cannot initiate a render.
function editWildcards(draft, target, lists) {
  const editor = editArea(listText(lists), "[light]\nblue hour\nsoft sunlight", LIST_BYTES, 11);
  editor.className = "studio-list-editor";
  const message = hint();
  message.setAttribute("role", "status");
  const chips = box("row wrap wildcard-tokens");
  const apply = (token) => {
    try {
      draft.lists = readLists(editor.value);
      closeModal();
      if (token) insertToken(target, token);
      else toast("Wildcard lists saved for this session.");
    } catch (error) {
      problem(error);
    }
  };
  const save = btn("Use lists", "check", () => apply(), "primary");
  const load = input("", "", "file");
  load.hidden = true;
  load.accept = ".txt,text/plain";
  load.onchange = async () => {
    const file = load.files[0];
    if (!file) return;
    load.value = "";
    try {
      if (file.size > LIST_BYTES || !/\.txt$/i.test(file.name))
        throw Error("Choose a UTF-8 .txt file up to 64 KiB.");
      const raw = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
      if (!editor.isConnected) return;
      const current = editor.value.trim() ? readLists(editor.value) : new Map();
      const added = readLists(raw, file.name.slice(0, -4).replace(/\s+/g, "_"));
      for (const [name, values] of added) current.set(name, values);
      const next = listText(current);
      readLists(next);
      editor.value = next;
      editor.oninput();
      toast("Review the merged lists. Imported names replace matching entries.");
    } catch (error) {
      if (editor.isConnected)
        toast(error instanceof TypeError ? "Choose a plain UTF-8 text file." : error.message);
    }
  };
  const download = btn(
    "Export .txt",
    "download",
    () => {
      const values = readLists(editor.value);
      const link = make("a");
      link.href = URL.createObjectURL(new Blob([listText(values)], { type: "text/plain" }));
      link.download = "Aether wildcards.txt";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    },
    "subtle",
  );
  editor.oninput = () => {
    chips.replaceChildren();
    try {
      const values = readLists(editor.value);
      for (const [name, choices] of values) {
        const button = btn("__" + name + "__", "plus", () => apply(name), "secondary");
        button.title = "Insert one of " + choices.length + " choices";
        chips.append(button);
      }
      save.disabled = download.disabled = false;
      message.classList.remove("warn");
      message.textContent = "Session only. Export to keep your lists after clearing or closing Aether.";
    } catch (error) {
      save.disabled = download.disabled = true;
      message.classList.add("warn");
      message.textContent = error.message;
    }
  };
  editor.oninput();
  modal(
    "Wildcard lists",
    stack(
      para(
        "Use one choice per line below each [name]. Select a token to save and insert it at the cursor.",
      ),
      chips,
      field("Lists", editor),
      box(
        "row wrap",
        load,
        btn("Import .txt", "file", () => load.click(), "subtle"),
        download,
        spacer(),
        btn(
          "Show examples",
          "refresh",
          () => {
            editor.value = listText(starterLists());
            editor.oninput();
          },
          "subtle",
        ),
      ),
      message,
      hint(
        "Each seed picks one value per list. Repeated tokens match. Review the expanded prompts before rendering.",
      ),
    ),
    [btn("Cancel", null, closeModal), save],
    "wide",
  );
}

export function promptField(draft, label, target) {
  const element = field(label, target);
  const button = btn(
    "Wildcards",
    "sparkle",
    () => editWildcards(draft, target, draft.lists ?? starterLists()),
    "subtle",
  );
  button.setAttribute("aria-label", "Wildcards for " + label.toLowerCase());
  return box("studio-prompt", element, button);
}

function dimensions(draft, custom, base) {
  const sizes = imageSizes(draft.turboVariant ? "sd2" : base);
  const max = draft.provider === "diffusion" ? 1024 : 1536;
  const step = draft.fluxVariant || draft.zImage ? 16 : 8;
  const width = number("Width", draft, "width", 256, max, step);
  const height = number("Height", draft, "height", 256, max, step);
  const inputs = box("studio-size", width, height);
  const presets = box("row wrap studio-ratios");
  function sync() {
    sizes.forEach(([, w, h], index) =>
      presets.children[index].setAttribute(
        "aria-pressed",
        String(draft.width === w && draft.height === h),
      ),
    );
  }
  function set(w, h) {
    draft.width = w;
    draft.height = h;
    width.querySelector("input").value = w;
    height.querySelector("input").value = h;
    sync();
  }
  for (const [name, w, h] of sizes) {
    const choice = btn(name, null, () => set(w, h), "size-option");
    choice.title = w + " × " + h;
    choice.setAttribute("aria-label", "Use " + choice.title);
    presets.append(choice);
  }
  presets.append(tool("Swap width and height", "refresh", () => set(draft.height, draft.width)));
  sync();
  inputs.addEventListener("input", sync);
  if (custom) return box("stack", presets, inputs);
  const iterations = menu(
    Array.from({ length: MAX_TAKES }, (_, n) => String(n + 1)),
    String(draft.iterations),
    (value) => {
      draft.iterations = Number(value);
      options();
    },
  );
  iterations.name = "iterations";
  inputs.append(field("Iterations", iterations));
  const variation = box("studio-variation");
  function options() {
    variation.replaceChildren();
    variation.hidden = draft.iterations < 2;
    if (variation.hidden) return;
    const vary = menu(
      [
        ["seed", "Seed +1"],
        ...(draft.fluxVariant || draft.zImage ? [] : [["cfg", "Guidance"]]),
        ["steps", "Steps"],
      ],
      draft.vary,
      (value) => {
        draft.vary = value;
        draft.end =
          value === "steps" ? (draft.fluxVariant === "schnell" ? 1 : draft.turboVariant ? 4 : 40) : 12;
        options();
      },
    );
    vary.name = "vary";
    variation.append(field("Vary each image", vary));
    if (draft.vary === "seed")
      variation.append(hint("Advance the seed and redraw wildcards each time."));
    else {
      const isSteps = draft.vary === "steps";
      variation.append(
        number(
          isSteps ? "End steps" : "End guidance",
          draft,
          "end",
          isSteps ? 1 : 0,
          isSteps ? 100 : 30,
          isSteps ? 1 : 0.01,
        ),
        hint("Starts at the value in Generation settings. Seed and prompt stay fixed."),
      );
    }
  }
  options();
  return box("stack", presets, inputs, variation);
}

export function imageSettings(draft, base) {
  const custom = draft.provider === "comfy" && !!draft.workflow;
  const flux = draft.fluxVariant;
  const fixed = flux || draft.zImage;
  const negative = input("What to avoid…", draft.negative);
  negative.maxLength = 4096;
  negative.oninput = () => (draft.negative = negative.value);
  const seed = number("Seed (−1 random)", draft, "seed", -1, 4294967295);
  const roll = tool("Choose a random fixed seed", "refresh", () => {
    draft.seed = randomSeed();
    seed.querySelector("input").value = draft.seed;
  });
  const summary = hint();
  const guidance = fixed
    ? flux === "dev"
      ? number("FLUX guidance", draft, "fluxGuidance", 0, 10, 0.1)
      : null
    : number("Guidance", draft, "cfg", 0, 30, 0.01);
  const settings = stack(
    fixed ? null : promptField(draft, "Negative prompt", negative),
    box("row studio-seed", seed, roll),
    box("pair", number("Steps", draft, "steps", 1, 100), guidance),
    draft.zImage
      ? hint("Z-Image Turbo uses RES multistep, Simple and CFG 1. No negative prompt or CLIP skip.")
      : flux
        ? hint(
            "FLUX.1 uses Euler, the Simple scheduler and fixed CFG 1. No negative prompt or CLIP skip.",
          )
        : null,
  );
  const sync = () =>
    (summary.textContent =
      (Number.isFinite(draft.steps) ? draft.steps : "–") +
      " steps · CFG " +
      (Number.isFinite(draft.cfg) ? draft.cfg : "–"));
  settings.addEventListener("input", sync);
  sync();
  if (!custom && !fixed) {
    const prefs = samplerSettings(draft);
    const sampler = menu(samplers, prefs.sampler, (v) => (prefs.sampler = v));
    sampler.name = "sampler";
    const scheduler = menu(schedulers, prefs.scheduler, (v) => (prefs.scheduler = v));
    scheduler.name = "scheduler";
    const clip = menu(
      [
        ["0", "Automatic"],
        ["1", "1 · All layers"],
        ["2", "2 · Skip one"],
        ["3", "3 · Skip two"],
        ["4", "4 · Skip three"],
      ],
      String(prefs.clipSkip),
      (v) => (prefs.clipSkip = Number(v)),
    );
    clip.name = "clipSkip";
    const extra = box("pair", field("CLIP skip", clip));
    if (draft.provider === "diffusion") {
      const tile = menu(
        [
          ["", "Off"],
          ["x", "Horizontal"],
          ["y", "Vertical"],
          ["xy", "Both axes"],
        ],
        prefs.tile,
        (v) => (prefs.tile = v),
      );
      tile.name = "tile";
      extra.append(field("Seamless tiling", tile));
    }
    settings.append(box("pair", field("Sampler", sampler), field("Scheduler", scheduler)), extra);
  }
  const parameters = fold("Generation settings", summary, settings, draft, "params");
  parameters.hidden = !draft.advanced && !custom;
  return [dimensions(draft, custom, base), parameters];
}

const unavailable = "Unavailable · refresh or remove";
const adapterLabel = (item) => (item.display ? item.display + " · " + item.label : item.label);

function loraPicker(items, id, index, change, remove) {
  const label = "LoRA " + (index + 1);
  const selected = items.find((entry) => entry.id === id);
  const choices = items.map((entry) => {
    const family = familyLabel(entry.family);
    return {
      option: [entry.id, (entry.display || entry.label) + " · " + family],
      search: [adapterLabel(entry), family, entry.family].join(" ").toLowerCase(),
    };
  });
  const current = choices.find(({ option }) => option[0] === id)?.option || [id, unavailable];
  const model = menu([], id, change);
  model.name = "lora";
  model.title = selected ? adapterLabel(selected) : unavailable;
  const filter = input("Find by publisher, adapter or file", "", "search");
  filter.name = "loraFilter";
  filter.maxLength = 120;
  filter.setAttribute("aria-label", "Filter installed adapters for " + label);
  const count = hint();
  count.setAttribute("role", "status");
  filter.oninput = () => {
    const term = filter.value.trim().toLowerCase();
    const words = term.split(/\s+/);
    const matches = choices.filter((item) => words.every((word) => item.search.includes(word)));
    const rows = matches.map(({ option }) => option);
    count.textContent = term ? matches.length + (matches.length === 1 ? " match" : " matches") : "";
    // A filter never changes a layer or selects a replacement for a missing file.
    if (!rows.some(([value]) => value === id))
      rows.unshift([id, selected ? "Current · " + current[1] : unavailable]);
    setOptions(model, rows, id);
  };
  filter.oninput();
  return box(
    "studio-adapter",
    items.length >= 8 ? box("studio-adapter-filter", filter, count) : null,
    row(field(label, model), remove),
    selected?.display ? hint(selected.label) : null,
  );
}

export function addLora(draft, id) {
  const { loras } = samplerSettings(draft);
  if (loras.some((item) => item.id === id)) return true;
  if (loras.length >= 3) return false;
  loras.push({ id, weight: 1 });
  return true;
}

function adapterOptions(draft, item, prompt) {
  const trigger = input("Trigger phrase from the model card", item.trigger || "");
  trigger.name = "loraTrigger";
  trigger.maxLength = 120;
  const insert = btn(
    "Insert",
    "plus",
    () => {
      if (!prompt?.isConnected) return;
      const value = trigger.value.trim();
      const next = [prompt.value.trimEnd(), value].filter(Boolean).join(", ");
      if (next.length > prompt.maxLength) return toast("Shorten the prompt before adding a trigger.");
      prompt.value = next;
      prompt.dispatchEvent(new Event("input", { bubbles: true }));
      prompt.focus();
    },
    "subtle",
  );
  trigger.oninput = () => {
    item.trigger = trigger.value;
    insert.disabled = !trigger.value.trim();
  };
  trigger.oninput();
  const timing = input("", "", "checkbox");
  timing.name = "loraTiming";
  timing.checked = !!item.timing;
  const body = stack(
    row(field("Optional trigger", trigger), insert),
    hint("Use the publisher’s exact words. Insert adds them to the visible prompt."),
  );
  if (draft.provider === "comfy" && ((!draft.fluxVariant && !draft.zImage) || item.timing)) {
    const range = stack();
    const sync = () => {
      range.hidden = !timing.checked;
      if (!timing.checked) {
        delete item.timing;
        range.replaceChildren();
        return;
      }
      const values = (item.timing ??= { first: 1, last: draft.steps });
      range.replaceChildren(
        box(
          "pair",
          number("First step", values, "first", 1, 100),
          number("Last step", values, "last", 1, 100),
        ),
        hint(
          "Stable Diffusion with Euler. Earlier steps shape the layout, later steps affect details. Keep the range within every iteration.",
        ),
      );
    };
    timing.onchange = sync;
    sync();
    body.append(make("label", "row", timing, "Apply only during selected steps"), range);
  }
  const controls = make(
    "details",
    "edit-lora",
    make("summary", "", body.contains(timing) ? "Trigger & timing" : "Trigger phrase"),
    body,
  );
  controls.open = !!item.timing || !!item.trigger;
  return controls;
}

export function componentsPanel(draft, available, actions) {
  const prefs = samplerSettings(draft);
  const { loras } = prefs;
  const direct = draft.provider === "diffusion";
  const summary = hint();
  const base = checkpointFamily(available, draft.model);
  const matching = hint();
  matching.setAttribute("role", "status");
  const slots = stack();
  const add = btn("Add LoRA", "plus", () => {
    const next = preferredLora(available, draft.model, loras);
    if (next) addLora(draft, next.id);
    update();
  });
  const decoders = available.vae.map((item) => [
    item.id,
    item.label + (item.family && item.family !== "unknown" ? " · " + familyLabel(item.family) : ""),
  ]);
  decoders.unshift(["", "From checkpoint"]);
  if (prefs.vae && !available.vae.some((item) => item.id === prefs.vae))
    decoders.push([prefs.vae, unavailable]);
  const vae = menu(decoders, prefs.vae, (v) => {
    prefs.vae = v;
    update();
  });
  vae.name = "vae";
  const decoderVerdict = hint();
  decoderVerdict.classList.add("studio-family");
  decoderVerdict.setAttribute("role", "status");
  const tiling = input("", "", "checkbox");
  tiling.checked = prefs.vaeTiling;
  tiling.name = "vaeTiling";
  tiling.onchange = () => {
    prefs.vaeTiling = tiling.checked;
    actions.changed?.();
  };
  function update() {
    actions.changed?.();
    const matches = checkLoras(available, draft.model, loras);
    const loraConflict = matches.find((match) => match.status === "Incompatible");
    const decoder =
      draft.fluxVariant || draft.zImage ? null : checkDecoder(available, draft.model, prefs.vae);
    const conflict = loraConflict || (decoder?.status === "Incompatible" ? decoder : undefined);
    decoderVerdict.hidden = !decoder;
    decoderVerdict.textContent = decoder?.summary || "";
    decoderVerdict.classList.toggle("good", decoder?.status === "Compatible");
    decoderVerdict.classList.toggle("warn", !!decoder && decoder.status !== "Compatible");
    const unknown = matches.some((match) => match.status === "Unknown");
    const status = loraConflict ? "Incompatible" : unknown ? "Unknown" : "Compatible";
    actions.compatibility(conflict);
    matching.classList.toggle("warn", !!conflict || unknown);
    matching.textContent = conflict
      ? loraConflict
        ? "Choose a compatible checkpoint or remove the incompatible LoRA."
        : "Choose a matching VAE or use the checkpoint decoder."
      : unknown
        ? "Some families are unknown. Verify the model cards before approving."
        : loras.length
          ? "Family match only. Check model versions and trigger words."
          : "Checkpoint family · " + familyLabel(base);
    summary.classList.toggle("warn", !!conflict || unknown);
    summary.textContent =
      (loras.length ? String(loras.length) + " · " + status : "No LoRA") +
      (prefs.vae && !draft.fluxVariant && !draft.zImage
        ? " · VAE" + (decoder?.status === "Incompatible" ? " incompatible" : "")
        : "");
    add.disabled = loras.length >= 3 || available.loras.every((v) => loras.some((l) => l.id === v.id));
    slots.replaceChildren();
    for (const [index, item] of loras.entries()) {
      const choices = orderedLoras(
        available,
        draft.model,
        loras.filter((l) => l !== item),
      );
      const weight = numberField(item.weight, -2, 2, 0.01);
      weight.name = "weight";
      const slider = input("", item.weight, "range");
      slider.min = "-2";
      slider.max = "2";
      slider.step = "0.01";
      slider.value = Number.isFinite(item.weight) ? String(item.weight) : "0";
      slider.setAttribute("aria-label", "LoRA " + (index + 1) + " weight");
      slider.oninput = () => {
        weight.value = slider.value;
        item.weight = slider.valueAsNumber;
      };
      weight.oninput = () => {
        item.weight = weight.valueAsNumber;
        if (Number.isFinite(item.weight)) slider.value = weight.value;
      };
      const remove = tool("Remove LoRA " + (index + 1), "trash", () => {
        loras.splice(index, 1);
        update();
      });
      const match = matches[index];
      const verdict = hint(match.summary);
      verdict.classList.add("studio-family", match.status === "Compatible" ? "good" : "warn");
      slots.append(
        box(
          "studio-lora",
          loraPicker(
            choices,
            item.id,
            index,
            (id) => {
              item.id = id;
              delete item.timing;
              delete item.trigger;
              update();
            },
            remove,
          ),
          verdict,
          row(slider, field("Weight", weight)),
          adapterOptions(draft, item, actions.prompt),
        ),
      );
    }
    if (!loras.length)
      slots.append(
        hint(
          available.loras.length
            ? "Combine up to three compatible LoRAs. Start with weight 1."
            : direct
              ? "Import a trusted .safetensors file or download a compatible LoRA in Model library."
              : "Scan ComfyUI above to list installed LoRAs and VAEs.",
        ),
      );
  }
  const buttons = box(
    "row wrap studio-component-actions",
    add,
    draft.fluxVariant || draft.zImage ? null : btn("Train LoRA", "sliders", actions.train, "subtle"),
  );
  const section = stack(
    box(
      "row wrap",
      btn("Download LoRAs", "download", actions.browseLoras, "subtle"),
      actions.getDecoder ? btn("Download VAE", "download", actions.getDecoder, "subtle") : null,
      spacer(),
      commitButton("Refresh", "refresh", actions.refresh, "subtle"),
    ),
    matching,
    slots,
    buttons,
    draft.zImage
      ? hint("Z-Image Turbo uses its matched decoder and model-only LoRAs.")
      : draft.fluxVariant
        ? hint("FLUX.1 uses the VAE included with this checkpoint.")
        : stack(field("VAE decoder", vae), decoderVerdict),
    make("label", "studio-tiling", tiling, "Tile VAE decoding to reduce memory use"),
  );
  if (direct) {
    const action = (label, key) => commitButton(label, "file", () => actions.importFile(key), "subtle");
    section.append(
      box("row wrap studio-imports", action("Import LoRA", "loras"), action("Import VAE", "vae")),
      hint("Imported files stay on this device. Match each component to your checkpoint."),
      make(
        "details",
        "studio-folders",
        make("summary", "", "Local component folders"),
        hint("Put trusted .safetensors files in the loras or vae subfolder here, then refresh."),
        make("code", "", actions.path),
      ),
    );
  }
  update();
  return fold("LoRAs & VAE", summary, section, draft, "adapters");
}

export function labelsFor(options, available) {
  const items = [];
  if (options.fluxVariant)
    items.push(
      options.fluxVariant === "dev" ? "FLUX.1 Dev · Guidance " + options.fluxGuidance : "FLUX.1 Schnell",
    );
  if (options.device)
    items.push("Render device · " + renderDevices(available).find((v) => v.id === options.device).label);
  for (const [index, item] of (options.loras || []).entries()) {
    const adapter = available.loras.find((v) => v.id === item.id);
    const file = adapter ? adapterLabel(adapter) : "Unavailable";
    items.push("LoRA " + (index + 1) + " · " + file + " × " + item.weight);
  }
  if (options.vae)
    items.push("VAE · " + (available.vae.find((v) => v.id === options.vae)?.label || "Unavailable"));
  const controls = [
    options.zImage ? "RES multistep" : samplers.find(([key]) => key === options.sampler)?.[1],
    schedulers.find(([key]) => key === options.scheduler)?.[1],
    options.clipSkip ? "CLIP skip " + options.clipSkip : null,
    options.vaeTiling ? "Tiled VAE" : null,
    options.tile ? "Seamless " + options.tile.toUpperCase() : null,
  ].filter(Boolean);
  if (controls.length) items.push(controls.join(" · "));
  return items;
}

// Editor-only state is intentionally separate from settings and the gallery.
import {
  $,
  box,
  btn,
  closeModal,
  commitButton,
  field,
  heading,
  hint,
  input,
  make,
  numberField,
  row,
  spacer,
  stack,
  toast,
  tool,
} from "./kit.js";
import { fold, menu } from "./studio-controls.js";
import { familyLabel } from "./studio-families.js";
import { pickSource, submitRaster } from "./studio-raster.js";
import { pickedSource } from "./studio-source.js";
import { drawPose, paintMask } from "./image-canvas.js";
import { applyEditPlan, editDefaults, finishOnly, guideLabel, outputSize } from "./image-edit-plan.js";

function thumb(source, alt) {
  const img = make("img", "studio-source-preview");
  img.alt = alt;
  img.src = source.url;
  return img;
}

function amount(name, label, owner, key, max, changed) {
  const slider = Object.assign(input("", "", "range"), {
    name,
    min: 0,
    max,
    step: 1,
    value: Math.round(owner[key] * 100),
  });
  const text = make("span", "", label + " · " + slider.value + "%");
  slider.oninput = () => {
    owner[key] = slider.valueAsNumber / 100;
    text.textContent = label + " · " + slider.value + "%";
    changed();
  };
  return field(text, slider);
}

function number(name, title, owner, key, low, high, step, changed) {
  const el = numberField(owner[key], low, high, step);
  el.name = name;
  el.oninput = () => {
    owner[key] = el.valueAsNumber;
    changed?.();
  };
  return field(title, el);
}

function listed(items, previous, format) {
  const list = (items || []).map((item) => [item.id, format(item)]);
  if (previous && !list.some(([id]) => id === previous))
    list.push([previous, "Unavailable · scan again"]);
  return list;
}

const modes = { all: "Whole image", mask: "Inpaint", expand: "Outpaint", finish: "Finish only" };

export function initImageEdits({ api, draw, route, busy, visible }) {
  let state = editDefaults(),
    tools = null,
    pending = false;
  const repaint = () => {
    if (visible()) draw();
  };
  function drop(source) {
    if (!source) return;
    URL.revokeObjectURL(source.url);
    api("image-source-clear", { token: source.token }).catch(() => {});
  }
  function reset(service = false) {
    drop(state.mask);
    for (const guide of state.guides) drop(guide.source);
    state = editDefaults();
    pending = false;
    if (service) tools = null;
  }
  function changeSource() {
    drop(state.mask);
    state.mask = null;
    state.mode = "all";
  }
  function update() {
    state.open = true;
    repaint();
  }
  async function scan() {
    const previous = state;
    const result = await api("image-edit-tools", { provider: "comfy", ...route("comfy") });
    if (state === previous) {
      tools = result;
      update();
    }
  }
  async function read(makeImage, accept, dialog = false) {
    if (busy() || pending) return toast("Wait for the current Studio action.");
    const current = state;
    const owner = dialog ? $("dialogbody").firstChild : null;
    pending = true;
    try {
      const result = await makeImage();
      if (result.cancelled) return;
      const item = pickedSource(result);
      if (current !== state) {
        drop(item);
        return;
      }
      accept(item);
      if (owner?.isConnected) closeModal();
      update();
    } finally {
      if (current === state) pending = false;
    }
  }
  function brush(draft) {
    if (busy() || pending) return toast("Wait for the current Studio action.");
    const source = draft.source;
    paintMask(source, state.mask?.recipe, (canvas, recipe) => {
      if (draft.source !== source) return toast("The source changed. Open the mask again.");
      return read(
        () => submitRaster(api, canvas, "mask"),
        (item) => {
          if (state.mask) URL.revokeObjectURL(state.mask.url);
          state.mask = { ...item, source: source.token, recipe };
          state.mode = "mask";
        },
        true,
      );
    });
  }
  function pose(guide) {
    if (busy() || pending) return toast("Wait for the current Studio action.");
    drawPose(guide.source?.recipe, (canvas, recipe) =>
      read(
        () => submitRaster(api, canvas, guide.slot),
        (item) => {
          if (guide.source) URL.revokeObjectURL(guide.source.url);
          guide.source = { ...item, recipe };
          guide.kind = "pose";
        },
        true,
      ),
    );
  }
  function guideCard(guide, i) {
    const entries = listed(
      tools?.controlnet,
      guide.model,
      (file) => familyLabel(file.family) + " · " + file.label,
    );
    const model = menu([["", "Select local weights"], ...entries], guide.model, (v) => {
      guide.model = v;
    });
    model.name = "guideModel";
    const kind = menu(Object.entries(guideLabel), guide.kind, (v) => {
      guide.kind = v;
    });
    kind.name = "guideKind";
    const pick = commitButton(
      guide.source ? "Replace map" : "Choose image",
      "image",
      () => {
        return read(
          () => pickSource(api, guide.slot),
          (item) => {
            if (guide.source) URL.revokeObjectURL(guide.source.url);
            guide.source = item;
            if (guide.kind === "pose") guide.kind = "map";
          },
        );
      },
      "subtle",
    );
    const remove = tool("Remove guide " + (i + 1), "trash", () => {
      if (pending) return;
      drop(guide.source);
      state.guides.splice(i, 1);
      update();
    });
    const start = { value: Math.round(guide.start * 100) },
      end = { value: Math.round(guide.end * 100) };
    const controls = box(
      "edit-numbers",
      number("guideStrength", "Strength", guide, "strength", 0.01, 2, 0.01),
      number("guideFrom", "Start %", start, "value", 0, 99, 1, () => {
        guide.start = start.value / 100;
      }),
      number("guideTo", "End %", end, "value", 1, 100, 1, () => {
        guide.end = end.value / 100;
      }),
    );
    const sketch = btn(
      guide.source?.recipe ? "Edit pose" : "Draw pose",
      "edit",
      () => pose(guide),
      "subtle",
    );
    return box(
      "stack edit-guide",
      row(heading("Guide " + (i + 1)), spacer(), remove),
      box("row wrap", guide.source ? thumb(guide.source, "Guide " + (i + 1)) : null, pick, sketch),
      field("ControlNet", model),
      field("Guide type", kind),
      controls,
      hint(
        "Use a pose or prepared map with matching weights. Canny derives edges from an ordinary photo.",
      ),
    );
  }
  function addGuide() {
    if (state.guides.length >= 3 || pending) return;
    const slot = ["guide1", "guide2", "guide3"].find((s) => !state.guides.some((g) => g.slot === s));
    state.guides.push({
      model: tools?.controlnet[0]?.id || "",
      slot,
      kind: "map",
      source: null,
      strength: 0.8,
      start: 0,
      end: 1,
    });
    update();
  }

  function panel(draft) {
    const finish = finishOnly(draft, state);
    const current = state;
    const summary = hint();
    const contents = stack();
    const size = hint();
    const preview = box("edit-expand-preview");
    const inset = box("edit-expand-frame");
    function measure() {
      const [width, height] = outputSize(draft, state);
      const total = width * state.scale + " × " + height * state.scale;
      const details = [
        state.mode !== "all" ? modes[state.mode] : "",
        state.scale !== 1 ? state.scale + "×" : "",
        state.clean || state.sharp || state.upscaler ? "Enhance" : "",
        !finish && state.guides.length
          ? state.guides.length + (state.guides.length === 1 ? " guide" : " guides")
          : "",
      ].filter(Boolean);
      summary.textContent = details.join(" · ") || "Mask, extend, upscale";
      const good = width > 0 && width <= 1536 && height > 0 && height <= 1536;
      size.textContent = good
        ? "Final size · " + total + " px"
        : "Keep the extended canvas within 1,536 px per side.";
      size.classList.toggle("warn", !good);
      if (state.mode === "expand" && good) {
        const ratio = Math.min(260 / width, 160 / height);
        preview.style.width = Math.round(width * ratio) + "px";
        preview.style.height = Math.round(height * ratio) + "px";
        for (const key of ["top", "left", "right", "bottom"])
          inset.style[key] = Math.round(state.expand[key] * ratio) + "px";
      }
    }
    const expand = state.expand;
    if (draft.source) {
      const choices = box("row wrap edit-modes");
      for (const [id, label] of Object.entries(modes)) {
        const choice = btn(
          label,
          null,
          () => {
            if (id === "mask" && !state.mask) return brush(draft);
            state.mode = id;
            update();
          },
          "size-option",
        );
        choice.dataset.edit = id;
        choice.setAttribute("aria-pressed", String(state.mode === id));
        choices.append(choice);
      }
      contents.append(choices);
      if (state.mode === "mask" && state.mask) {
        contents.append(
          row(
            thumb(state.mask, "Current mask"),
            box(
              "grow",
              hint("White areas change. Black areas stay protected."),
              btn("Edit mask", "edit", () => brush(draft), "subtle"),
            ),
            tool("Remove mask", "trash", () => {
              changeSource();
              update();
            }),
          ),
        );
      }
      if (state.mode === "expand") {
        const step = draft.fluxVariant || draft.zImage ? 16 : 8;
        const inputs = box("edit-numbers sides");
        for (const key of ["left", "top", "right", "bottom"])
          inputs.append(
            number(
              "pad-" + key,
              key[0].toUpperCase() + key.slice(1),
              expand,
              key,
              0,
              1024,
              step,
              measure,
            ),
          );
        inset.append(thumb(draft.source, "Image within enlarged canvas"));
        preview.append(inset);
        contents.append(
          preview,
          inputs,
          number("pad-feather", "Blend into original · px", expand, "feather", 0, 128, 1, measure),
          hint("Adds pixels around the render size. Higher denoise helps fill empty edges."),
        );
      }
      if (finish)
        contents.append(
          hint("Scale multiplies the base size below. This pass skips diffusion, prompts and guides."),
          btn(
            "Fit to image size",
            "expand",
            () => {
              const fit = (v) => Math.min(1536, Math.max(256, Math.round(v / 8) * 8));
              draft.width = fit(draft.source.width);
              draft.height = fit(draft.source.height);
              update();
            },
            "subtle",
          ),
          box(
            "pair",
            number("finishWidth", "Base width", draft, "width", 256, 1536, 8, measure),
            number("finishHeight", "Base height", draft, "height", 256, 1536, 8, measure),
          ),
        );
    } else
      contents.append(
        hint(
          "Add a starting image above to paint a mask, extend its edges or finish it without diffusion.",
        ),
      );
    const factor = menu(
      [
        ["1", "1×"],
        ["1.5", "1.5×"],
        ["2", "2×"],
      ],
      String(state.scale),
      (v) => {
        state.scale = Number(v);
        measure();
      },
    );
    factor.name = "editScale";
    const choices = listed(tools?.upscale_models, state.upscaler, (v) => v.label);
    const model = menu([["", "Lanczos"], ...choices], state.upscaler, (v) => {
      state.upscaler = v;
      measure();
    });
    model.name = "editUpscaler";
    const find = commitButton("Scan edit models", "refresh", scan, "subtle");
    const count = tools
      ? tools.controlnet.length +
        " ControlNet · " +
        tools.upscale_models.length +
        (tools.upscale_models.length === 1 ? " upscaler" : " upscalers")
      : "Optional local Safetensors";
    contents.append(
      box("row wrap", heading("Finish"), spacer(), size),
      box("pair", field("Scale", factor), field("Upscaler", model)),
      box(
        "pair",
        amount("clean", "Smooth", state, "clean", 100, measure),
        amount("sharp", "Sharpen", state, "sharp", 200, measure),
      ),
      hint("Smoothing softens noise. Sharpening lifts edges. These controls affect the whole result."),
      box("row wrap", find, hint(count)),
    );
    if (!finish) {
      if ((!draft.fluxVariant && !draft.zImage) || state.guides.length) {
        const add = btn("Add guide", "plus", addGuide, "subtle");
        add.disabled = state.guides.length >= 3 || !!draft.fluxVariant || !!draft.zImage;
        contents.append(row(heading("ControlNet"), spacer(), add));
        if (!tools?.controlnet.length)
          contents.append(
            hint(
              tools
                ? "No supported files found. Place compatible .safetensors in ComfyUI’s controlnet folder and scan again."
                : "Use up to three reference images or draw a pose. Scan local weights to enable generation.",
            ),
          );
        else if (!state.guides.length)
          contents.append(
            hint("Stack up to three pose, depth or edge guides. Match each to its ControlNet."),
          );
        contents.append(...state.guides.map(guideCard));
      } else contents.append(hint("Choose a Stable Diffusion checkpoint for ControlNet guides."));
    }
    contents.append(
      btn(
        "Reset edits",
        "refresh",
        () => {
          reset();
          update();
        },
        "subtle",
      ),
    );
    measure();
    const section = fold("Edit & guide", summary, contents, current, "open");
    section.id = "studio-edit";
    queueMicrotask(() => {
      if (!section.isConnected) return;
      const form = section.closest(".studioform");
      form?.addEventListener("input", measure);
      form?.addEventListener("click", measure);
    });
    return section;
  }

  function inputs(runs) {
    const edit = runs[0].options.edit;
    return [
      ...(edit?.mask ? [state.mask] : []),
      ...(edit?.guides ? state.guides.map((guide) => guide.source) : []),
    ];
  }

  function review(runs, images) {
    const edit = runs[0].options.edit;
    if (!edit) return null;
    const previews = box("row wrap edit-review");
    if (edit.mask) previews.append(thumb(images[0], "Mask"));
    if (edit.guides)
      images
        .slice(edit.mask ? 1 : 0)
        .forEach((image, i) => previews.append(thumb(image, "Guide " + (i + 1))));
    if (!previews.childElementCount) return null;
    const count = previews.childElementCount * runs.length;
    previews.append(
      box(
        "grow",
        hint(
          "ComfyUI also retains " +
            count +
            " mask or guide PNG" +
            (count === 1 ? "" : "s") +
            " in its input folder. Remove them there.",
        ),
      ),
    );
    return previews;
  }
  return {
    panel,
    reset,
    changeSource,
    review,
    inputs,
    hasChanges: () =>
      !!(
        state.mask ||
        state.mode !== "all" ||
        state.guides.length ||
        state.scale !== 1 ||
        state.upscaler ||
        state.clean ||
        state.sharp
      ),
    busy: () => pending,
    finish: (draft) => finishOnly(draft, state),
    plan: (draft, base, runs) => applyEditPlan(draft, state, tools, base, runs),
  };
}

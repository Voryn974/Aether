// Keep the full photo inside a short-lived dialog. The local reader receives
// only grayscale pixels from the crop, without EXIF, file paths or filenames.
import {
  make,
  box,
  row,
  stack,
  hint,
  heading,
  btn,
  field,
  spacer,
  input,
  numberField,
  editArea,
  notice,
  toast,
  modal,
  closeModal,
  requireValid,
  commitButton,
} from "./kit.js";
import { imageBitmap } from "./appearance.js";
import { round } from "./dates.js";
import { reviewFoods } from "./food.js";

const LIMIT = 2400000;
const editable = { kcal: "Calories (kcal)", protein: "Protein (g)", carbs: "Carbs (g)", fat: "Fat (g)" };

function rotate(source, quarter = false, rect = null) {
  const { x, y, w, h } = rect || { x: 0, y: 0, w: source.width, h: source.height };
  const scale = Math.min(1, 3200 / Math.max(w, h), Math.sqrt(LIMIT / (w * h)));
  const width = Math.max(1, Math.floor(w * scale)),
    height = Math.max(1, Math.floor(h * scale));
  const canvas = make("canvas");
  canvas.width = quarter ? height : width;
  canvas.height = quarter ? width : height;
  const c = canvas.getContext("2d", { willReadFrequently: true });
  c.fillStyle = "#fff";
  c.fillRect(0, 0, canvas.width, canvas.height);
  if (quarter) {
    c.translate(height, 0);
    c.rotate(Math.PI / 2);
  }
  c.imageSmoothingQuality = "high";
  c.drawImage(source, x, y, w, h, 0, 0, width, height);
  return canvas;
}
async function readPixels(canvas, contrast) {
  const { width, height } = canvas;
  if (width < 24 || height < 24) throw Error("Choose a larger crop.");
  const data = canvas.getContext("2d").getImageData(0, 0, width, height).data;
  const gray = new Uint8ClampedArray(width * height);
  for (let i = 0, j = 0; i < gray.length; i++, j += 4) {
    const value = (data[j] * 54 + data[j + 1] * 183 + data[j + 2] * 19) / 256;
    gray[i] = contrast ? (value - 128) * 1.9 + 128 : value;
  }
  const pixels = await new Promise((resolve, reject) => {
    const file = new FileReader();
    file.onload = () => resolve(file.result.split(",")[1]);
    file.onerror = () => reject(Error("Unable to prepare this photo."));
    file.readAsDataURL(new Blob([gray]));
  });
  return { width, height, pixels };
}

export function scanLabel(ctx, initialName = "", back = closeModal) {
  const name = Object.assign(input("Food or product", initialName.slice(0, 180)), {
    id: "label-name",
    maxLength: 180,
    required: true,
  });
  const file = Object.assign(make("input"), {
    id: "label-file",
    type: "file",
    accept: "image/jpeg,image/png,image/webp",
    hidden: true,
  });
  const preview = box("label-photo");
  const cropFrame = box("label-crop");
  const stage = box("label-stage");
  const choose = btn("Choose photo", "image", () => file.click());
  const contrast = Object.assign(make("input"), { type: "checkbox" });
  const text = editArea("", "Paste English Nutrition Facts or correct the scanned text…", 16000, 8);
  text.id = "label-text";
  const original = make(
    "details",
    "label-raw",
    make("summary", "", "Enter or correct label text"),
    text,
  );
  const message = hint("");
  message.setAttribute("role", "status");
  const output = box("stack");
  let base = null,
    frame = null,
    crop = null,
    anchor = null,
    version = 0,
    reading = false;
  const setBusy = (value) => {
    reading = value;
    choose.disabled =
      rotateBtn.disabled =
      reset.disabled =
      contrast.disabled =
      parse.disabled =
      text.disabled =
        value;
    scan.disabled = value || !frame;
    scan.lastChild.textContent = value ? "Reading locally…" : "Read label";
    preview.classList.toggle("label-busy", value);
  };
  function clearDraft() {
    version++;
    output.replaceChildren();
    proceed.disabled = true;
    message.textContent = "";
  }
  function showPreview(canvas) {
    frame = canvas;
    crop = null;
    anchor = null;
    clearDraft();
    text.value = "";
    cropFrame.hidden = true;
    stage.replaceChildren(frame, cropFrame);
    preview.replaceChildren(stage);
    controls.hidden = false;
    setBusy(false);
  }
  const point = (e) => {
    const r = frame.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)),
      y: Math.max(0, Math.min(1, (e.clientY - r.top) / r.height)),
    };
  };
  stage.onpointerdown = (e) => {
    if (!frame || reading || e.button !== 0) return;
    stage.setPointerCapture(e.pointerId);
    anchor = point(e);
    crop = null;
    cropFrame.hidden = true;
  };
  stage.onpointermove = (e) => {
    if (!anchor || reading) return;
    const p = point(e);
    const x = Math.min(p.x, anchor.x),
      y = Math.min(p.y, anchor.y);
    const w = Math.abs(p.x - anchor.x),
      h = Math.abs(p.y - anchor.y);
    crop = { x: x * frame.width, y: y * frame.height, w: w * frame.width, h: h * frame.height };
    Object.assign(cropFrame.style, {
      left: 100 * x + "%",
      top: 100 * y + "%",
      width: 100 * w + "%",
      height: 100 * h + "%",
    });
    cropFrame.hidden = w * frame.width < 24 || h * frame.height < 24;
  };
  stage.onlostpointercapture = () => {
    if (!anchor) return;
    anchor = null;
    if (cropFrame.hidden) crop = null;
    clearDraft();
    text.value = "";
    message.textContent = crop
      ? "Read label to scan this area."
      : "Read label to scan the entire photo.";
  };
  const reset = btn("Reset", "undo", () => showPreview(rotate(base)));
  const rotateBtn = btn("Rotate", "refresh", () => showPreview(rotate(frame, true)));
  const controls = box(
    "row wrap",
    rotateBtn,
    reset,
    make("label", "label-check", contrast, "High contrast"),
  );
  controls.hidden = true;
  file.onchange = async () => {
    const photo = file.files[0];
    file.value = "";
    if (!photo) return;
    const which = ++version;
    try {
      const bitmap = await imageBitmap(photo);
      try {
        if (!preview.isConnected || which !== version) return;
        base = rotate(bitmap);
        showPreview(rotate(base));
        original.open = false;
        message.textContent = "Drag over the label to crop, or read the entire photo.";
      } finally {
        bitmap.close();
      }
    } catch (e) {
      if (preview.isConnected && which === version) toast(e.message);
    }
  };
  const scan = commitButton("Read label", "scan", async () => {
    if (!frame || reading) return;
    clearDraft();
    const which = version;
    setBusy(true);
    message.textContent = "Reading English text on this device…";
    text.value = "";
    try {
      const payload = await readPixels(crop ? rotate(frame, false, crop) : frame, contrast.checked);
      if (!preview.isConnected || version !== which) return;
      const result = await ctx.api("label-scan", payload);
      if (!preview.isConnected || version !== which) return;
      text.value = result.text;
      fill(result.values);
    } catch (e) {
      if (preview.isConnected && version === which) {
        message.textContent = e.message;
        original.open = true;
      }
    } finally {
      if (preview.isConnected) setBusy(false);
    }
  });
  scan.id = "label-read";
  const parse = commitButton(
    "Use label text",
    "check",
    async () => {
      if (!text.value.trim()) return toast("Enter the printed nutrition values first.");
      clearDraft();
      const which = version;
      const values = await ctx.api("label-parse", { text: text.value.trim() });
      if (preview.isConnected && version === which) fill(values);
    },
    "secondary",
  );
  original.append(parse);
  text.oninput = clearDraft;
  contrast.onchange = () => {
    clearDraft();
    text.value = "";
  };
  const proceed = btn("Review portion", "arrow", null, "primary");
  proceed.id = "label-next";
  proceed.disabled = true;
  function fill(values) {
    message.textContent = "Check each number against the label before continuing.";
    original.open = false;
    const reference = values.basis === "100g" ? "g" : values.basis === "100ml" ? "ml" : "";
    const serving = Object.assign(
      input("e.g. 1 cup (50 g)", reference ? "100 " + reference : values.serving || ""),
      { maxLength: 100, required: true, readOnly: !!reference, id: "label-serving" },
    );
    const qty = numberField(reference ? 100 : 1, 0.01, reference ? 20000 : 500, "any");
    qty.id = "label-qty";
    const fields = box("macro-fields label-macros");
    const numbers = {};
    for (const [k, label] of Object.entries(editable)) {
      const n = numberField(values[k] ?? "", 0, k === "kcal" ? 100000 : 10000, k === "kcal" ? 1 : "any");
      n.id = "label-" + k;
      n.placeholder = "Check label";
      numbers[k] = n;
      fields.append(field(label, n));
    }
    const totals = hint("");
    totals.id = "label-totals";
    const multiplier = () => qty.valueAsNumber / (reference ? 100 : 1);
    const amounts = () =>
      Object.fromEntries(
        Object.entries(numbers).map(([k, n]) => [
          k,
          (k === "kcal" ? Math.round : round)(n.valueAsNumber * multiplier()),
        ]),
      );
    const refresh = () => {
      const valid = [qty, ...Object.values(numbers)].every((c) => c.checkValidity());
      const v = amounts();
      totals.textContent = valid
        ? "Portion total · " +
          v.kcal +
          " kcal · Protein " +
          v.protein +
          " g · Carbs " +
          v.carbs +
          " g · Fat " +
          v.fat +
          " g"
        : "Enter missing values to calculate your portion.";
      proceed.disabled = !valid;
    };
    const whole =
      !reference && Number(values.servings) > 0 && values.servings <= 500
        ? btn(
            "Whole package · " + values.servings + " servings",
            null,
            () => {
              qty.value = values.servings;
              refresh();
            },
            "subtle",
          )
        : null;
    output.replaceChildren(
      heading(reference ? "Printed values per 100 " + reference : "Printed values per serving"),
      ...values.warnings.map((w) => hint(w)),
      field("Label serving", serving),
      fields,
      field(reference ? "Amount eaten (" + reference + ")" : "Servings eaten", qty),
      whole || box(""),
      totals,
    );
    for (const el of output.querySelectorAll(".hint:not(#label-totals)")) el.classList.add("warn");
    for (const macroInput of [qty, ...Object.values(numbers)]) macroInput.oninput = refresh;
    refresh();
    proceed.onclick = () => {
      if (!requireValid(name, serving, qty, Object.values(numbers))) return;
      if (!name.value.trim() || !serving.value.trim())
        return toast("Add a food name and verify the serving size.");
      const portion = reference
        ? qty.value + " " + reference
        : qty.valueAsNumber === 1
          ? serving.value
          : qty.value + " × " + serving.value;
      reviewFoods(
        ctx,
        [
          {
            name: name.value.trim(),
            serving: portion.slice(0, 120),
            ...amounts(),
            source: "Nutrition label",
            note: "Values entered from a label and scaled to the portion.",
          },
        ],
        present,
      );
    };
  }
  const first = stack(file, row(choose, scan), preview, controls, message, original);
  preview.append(
    hint("Choose a clear, straight-on photo of the nutrition panel. PNG, JPEG or WebP up to 12 MiB."),
  );
  const pane = stack(field("Food name", name), output);
  const body = stack(
    notice(
      "On-device OCR can misread quantities. The photo and extracted text stay in this dialog. Only the reviewed entry is logged.",
      "lock",
    ),
    box("label-grid", first, pane),
  );
  function present() {
    modal("Scan nutrition label", body, [btn("Back", null, back), spacer(), proceed], "label-dialog");
  }
  setBusy(false);
  present();
}

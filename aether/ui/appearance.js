import { $, box, make, btn, toast } from "./kit.js";
import { icon } from "./icons.js";
import { editHistory, expand, pack, portable } from "./theme-model.js";
import { initThemeControls, initThemeRenderer } from "./theme-controls.js";

const modes = { dark: "Dark", light: "Light", semi: "Semi-transparent", transparent: "Transparent" };
const backgrounds = { plain: "Plain", alpine: "Alpine", aurora: "Aurora", dusk: "Dusk", silk: "Silk" };
const accents = {
  Violet: "#a79bff",
  Sky: "#66b4ff",
  Mint: "#49d5b0",
  Amber: "#ffbf62",
  Coral: "#ff856e",
  Rose: "#f496c8",
};

// Inspect dimensions before handing a local raster to the sandboxed decoder.
// Arbitrary URLs, SVG, HTML and animated WebP are never wallpaper sources.
function dimensions(buffer) {
  const v = new DataView(buffer);
  const u8 = (i) => v.getUint8(i);
  const u16 = (i) => v.getUint16(i);
  const u32 = (i) => v.getUint32(i);
  const le24 = (i) => v.getUint16(i, true) + 65536 * u8(i + 2);
  if (u32(0) === 0x89504e47 && u32(4) === 0x0d0a1a0a && u32(8) === 13 && u32(12) === 0x49484452)
    return [u32(16), u32(20), "image/png"];
  if (u32(0) === 0x52494646 && u32(8) === 0x57454250) {
    if (u32(12) === 0x56503858 && !(u8(20) & 2)) return [le24(24) + 1, le24(27) + 1, "image/webp"];
    if (u32(12) === 0x5650384c && u8(20) === 0x2f) {
      const packed = v.getUint32(21, true);
      return [(packed & 16383) + 1, ((packed >>> 14) & 16383) + 1, "image/webp"];
    }
    if (u32(12) === 0x56503820 && u8(23) === 0x9d && u16(24) === 0x012a)
      return [v.getUint16(26, true) & 16383, v.getUint16(28, true) & 16383, "image/webp"];
  }
  if (u16(0) === 0xffd8) {
    let n = 2;
    while (n + 9 < buffer.byteLength && u8(n++) === 255) {
      while (u8(n) === 255) n++;
      const marker = u8(n++);
      if ([0xc0, 0xc1, 0xc2].includes(marker)) return [u16(n + 5), u16(n + 3), "image/jpeg"];
      if (marker === 0xda || marker === 0xd9 || u16(n) < 2) break;
      n += u16(n);
    }
  }
  throw Error();
}

export async function imageBitmap(file) {
  if (!file.size || file.size > 12 * 1024 * 1024) throw Error("Choose an image up to 12 MiB.");
  let w, h, type;
  try {
    [w, h, type] = dimensions(await file.slice(0, 1048576).arrayBuffer());
  } catch {
    throw Error("Choose a static PNG, JPEG or WebP image.");
  }
  if (!w || !h || w > 8192 || h > 8192 || w * h > 24000000)
    throw Error("Choose an image up to 24 megapixels and 8,192 pixels per side.");
  const bitmap = await createImageBitmap(file.slice(0, file.size, type)).catch(() => null);
  if (!bitmap) throw Error("This image couldn't be opened. Try another file.");
  if (bitmap.width * bitmap.height > 24000000 || bitmap.width > 8192 || bitmap.height > 8192) {
    bitmap.close();
    throw Error("Choose a smaller image.");
  }
  return bitmap;
}

async function raster(file) {
  const bitmap = await imageBitmap(file);
  const w = bitmap.width,
    h = bitmap.height;
  try {
    const scale = Math.min(1, 1920 / Math.max(w, h), Math.sqrt(2304000 / (w * h)));
    const canvas = make("canvas");
    canvas.width = Math.max(1, Math.floor(bitmap.width * scale));
    canvas.height = Math.max(1, Math.floor(bitmap.height * scale));
    const painter = canvas.getContext("2d");
    painter.imageSmoothingQuality = "high";
    painter.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const png = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!png || png.size > 10 * 1024 * 1024) throw Error("Try an image with smaller dimensions.");
    return await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result.split(",")[1]);
      reader.onerror = () => reject(Error("Could not read the resized background."));
      reader.readAsDataURL(png);
    });
  } finally {
    bitmap.close();
  }
}

export function initAppearance(api) {
  const dialog = $("appearance"),
    root = document.documentElement;
  const color = make("input");
  color.type = "color";
  color.setAttribute("aria-label", "Custom accent color");
  let saved,
    defaults,
    baseDefaults,
    extraDefaults,
    draft,
    activeImage = "",
    imageURL = "",
    busy = false,
    version = 0;
  const note = (message) => {
    $("look-error").textContent = message;
    $("look-error").hidden = !message;
    if (message) $("look-error").scrollIntoView({ block: "nearest" });
  };
  const history = editHistory();
  const drawTheme = initThemeRenderer(root);
  const controls = initThemeControls({
    api,
    edit,
    note,
    end: history.end,
    current: () => draft,
    defaults: () => defaults,
    snapshot: () => portable(draft, baseDefaults, extraDefaults),
    revision: () => version,
  });
  function imageSource(value) {
    if (value === activeImage) return;
    if (imageURL) URL.revokeObjectURL(imageURL);
    activeImage = value;
    imageURL = "";
    root.style.removeProperty("--custom-image");
    if (value) {
      const bytes = Uint8Array.fromBase64
        ? Uint8Array.fromBase64(value)
        : Uint8Array.from(atob(value), (c) => c.charCodeAt(0));
      imageURL = URL.createObjectURL(new Blob([bytes], { type: "image/png" }));
      root.style.setProperty("--custom-image", 'url("' + imageURL + '")');
    }
  }
  function paint(theme) {
    const { mode, background, blur, strength, opacity, motion, image } = theme;
    root.dataset.mode = mode;
    root.dataset.wall = background;
    root.dataset.motion = motion ? "on" : "off";
    root.classList.toggle("scenic", background !== "plain" && strength > 0 && mode !== "transparent");
    root.classList.toggle("glass", mode === "transparent" || mode === "semi");
    root.style.setProperty(
      "--surface-alpha",
      mode === "semi" ? opacity / 100 : mode === "transparent" ? 0 : 1,
    );
    root.style.setProperty("--image-alpha", strength / 100);
    root.style.setProperty("--image-blur", blur + "px");
    imageSource(image);
    return drawTheme(theme);
  }
  function update() {
    const colors = paint(draft);
    controls.refresh(draft, colors);
    $("look-undo").disabled = !history.canUndo();
    $("look-redo").disabled = !history.canRedo();
    const { mode, background, image, accent } = draft;
    for (const [name, items] of [
      ["mode", $("modes")],
      ["accent", $("swatches")],
      ["background", $("backgrounds")],
    ]) {
      for (const button of items.querySelectorAll("button"))
        button.setAttribute("aria-pressed", String(button.dataset[name] === draft[name]));
    }
    color.value = accent;
    $("accent-hex").textContent = accent.toUpperCase();
    $("motion").checked = draft.motion;
    for (const key of ["opacity", "strength", "blur"]) {
      $(key).value = draft[key];
      $(key).nextElementSibling.value = draft[key] + (key === "blur" ? " px" : "%");
    }
    $("opacity-field").hidden = mode !== "semi";
    $("glass-note").hidden = !root.classList.contains("glass");
    $("glass-note").textContent =
      mode === "transparent"
        ? "The desktop shows through on supported systems. Your background is hidden in this mode."
        : "Blends with the desktop where your system supports transparency.";
    $("wallpaper-group").hidden = mode === "transparent";
    $("effects").hidden = background === "plain";
    $("wall-custom").hidden = !image;
    $("backgrounds").classList.toggle("with-custom", !!image);
    $("remove-wall").hidden = !image;
    $("choose-wall").lastElementChild.textContent = image ? "Replace image" : "Choose local image";
    $("custom-note").hidden = !image;
    $("custom-note").textContent =
      background === "custom"
        ? "Saving keeps a resized copy on this device. It is never added to AI prompts."
        : "Saving a different background removes the local copy.";
    $("look-info").textContent =
      saved.image && background !== "custom"
        ? "Saving this background removes Aether’s copy of your previous picture. Your original file stays on your device."
        : "Changes preview live. Save to remember them on this device.";
  }
  function edit(changes, control = "") {
    if (!draft || busy) return;
    if (Object.keys(changes).every((key) => draft[key] === changes[key])) return;
    version++;
    $("look-save").disabled = false;
    note("");
    history.record(draft, control);
    draft = { ...draft, ...changes };
    update();
  }
  const change = (key, value) => edit({ [key]: value });
  function step(redo) {
    if (!draft || busy) return;
    version++;
    $("look-save").disabled = false;
    draft = history.move(draft, redo);
    note("");
    update();
  }
  $("look-undo").onclick = () => step(false);
  $("look-redo").onclick = () => step(true);
  for (const [id, name] of Object.entries(modes)) {
    const button = btn(name, null, () => change("mode", id), "mode-tile");
    button.dataset.mode = id;
    button.prepend(
      box("window-sample", box("mini-rail"), box("mini-panel"), box("mini-input")),
      icon("check", 15),
    );
    $("modes").append(button);
  }
  for (const [name, value] of Object.entries(accents)) {
    const swatch = btn("", null, () => change("accent", value), "accent-tile");
    swatch.style.setProperty("--swatch", value);
    swatch.dataset.accent = value;
    swatch.title = name;
    swatch.setAttribute("aria-label", name);
    swatch.append(icon("check", 16));
    $("swatches").append(swatch);
  }
  color.oninput = () => edit({ accent: color.value }, "accent");
  color.onchange = history.end;
  const custom = make("label", "mix-color", color, icon("plus", 16));
  custom.title = "Custom accent color";
  $("swatches").append(custom);
  for (const [id, name] of Object.entries({ ...backgrounds, custom: "Custom" })) {
    const button = btn(name, null, () => change("background", id), "back-tile");
    button.id = "wall-" + id;
    button.dataset.background = id;
    button.prepend(box("wall-sample"), icon("check", 14));
    $("backgrounds").append(button);
  }
  for (const key of ["opacity", "strength", "blur"]) {
    $(key).oninput = () => edit({ [key]: $(key).valueAsNumber }, key);
    $(key).onchange = history.end;
  }
  $("motion").onchange = () => change("motion", $("motion").checked);
  function open() {
    if (!saved || document.querySelector("dialog[open]")) return false;
    version++;
    $("look-save").disabled = false;
    draft = { ...saved };
    controls.open();
    update();
    note("");
    dialog.showModal();
    dialog.querySelector(".look-body").scrollTop = 0;
    dialog.querySelector(".mode-tile[aria-pressed=true]").focus({ preventScroll: true });
    return true;
  }
  function cancel() {
    if (busy) return;
    version++;
    draft = null;
    history.clear();
    controls.close();
    $("imagefile").value = "";
    dialog.close();
    paint(saved);
  }
  async function pick(file) {
    const token = ++version;
    $("look-save").disabled = true;
    note("");
    try {
      const image = await raster(file);
      if (token !== version) return;
      edit({
        image,
        background: "custom",
        mode: draft.mode === "transparent" ? "semi" : draft.mode,
        strength: draft.strength || defaults.strength,
      });
    } catch (e) {
      if (token === version) note(e.message);
    } finally {
      if (token === version) $("look-save").disabled = false;
    }
  }
  $("remove-wall").onclick = () => {
    edit({ image: "", background: draft.background === "custom" ? "plain" : draft.background });
  };
  $("choose-wall").onclick = () => $("imagefile").click();
  $("imagefile").onchange = () => {
    const file = $("imagefile").files[0];
    $("imagefile").value = "";
    if (file) pick(file);
  };
  $("look-reset").onclick = () => {
    version++;
    note("");
    $("look-save").disabled = false;
    edit({ ...defaults, presets: draft.presets });
  };
  $("look-save").onclick = async () => {
    if (busy) return;
    busy = true;
    $("look-save").disabled = true;
    dialog.querySelector(".look-body").inert = true;
    $("look-reset").disabled = true;
    try {
      const settings = pack(draft, baseDefaults, extraDefaults);
      if (!settings.theme && Object.keys(baseDefaults).every((k) => baseDefaults[k] === settings[k]))
        await api("appearance-reset", { confirm: true });
      else await api("appearance-save", settings);
      saved = expand(settings, extraDefaults);
      busy = false;
      cancel();
      toast("Appearance saved on this device.");
    } catch (e) {
      note(e.message);
    } finally {
      busy = false;
      dialog.querySelector(".look-body").inert = false;
      $("look-save").disabled = false;
      $("look-reset").disabled = false;
    }
  };
  dialog.oncancel = (e) => {
    e.preventDefault();
    cancel();
  };
  dialog.onclick = (e) => {
    if (e.target === dialog && e.clientX < dialog.getBoundingClientRect().left) cancel();
  };
  $("look-close").onclick = $("look-cancel").onclick = cancel;
  document.querySelectorAll("[data-appearance]").forEach((el) => (el.onclick = open));
  document.addEventListener("keydown", (e) => {
    if (
      dialog.open &&
      (e.ctrlKey || e.metaKey) &&
      !e.altKey &&
      !e.isComposing &&
      !e.target.matches?.("input[type=text],textarea")
    ) {
      const key = e.key.toLowerCase();
      if (key === "z" || key === "y") {
        e.preventDefault();
        step(key === "y" || e.shiftKey);
        return;
      }
    }
    if ((e.ctrlKey || e.metaKey) && e.key === ",") {
      e.preventDefault();
      if (dialog.open) cancel();
      else open();
    }
  });
  return {
    async load() {
      const result = await api("appearance");
      baseDefaults = result.defaults;
      extraDefaults = result.themeDefaults;
      saved = expand(result.preferences, extraDefaults);
      defaults = expand(baseDefaults, extraDefaults);
      paint(saved);
    },
    fromImage(file) {
      if (open()) return pick(file);
    },
  };
}

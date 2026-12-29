// Decode in the browser sandbox. The app sees a fresh raster and dimensions,
// never the original file, path, metadata, embedded workflow or camera location.
import { imageBitmap } from "./appearance.js";

function flatten(bitmap, limit) {
  const scale = Math.min(1, limit / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  const ctx = canvas.getContext("2d", { alpha: false });
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return canvas;
}

export async function prepareSource(api, file) {
  const bitmap = await imageBitmap(file);
  try {
    const canvas = flatten(bitmap, 1536);
    const preview = flatten(canvas, 384).toDataURL("image/png");
    const pixels = canvas.toDataURL("image/png").split(",")[1];
    if (!pixels || pixels.length > 11184812) throw Error("Try an image with smaller dimensions.");
    const result = await api("image-source", {
      confirm: true,
      width: canvas.width,
      height: canvas.height,
      pixels,
    });
    return { ...result, preview };
  } finally {
    bitmap.close();
  }
}

export async function pickSource(api) {
  const selection = document.createElement("input");
  selection.type = "file";
  selection.accept = "image/jpeg,image/png,image/webp";
  const file = await new Promise((resolve) => {
    selection.onchange = () => resolve(selection.files[0]);
    selection.oncancel = () => resolve(null);
    selection.click();
  });
  return file ? prepareSource(api, file) : { cancelled: true };
}

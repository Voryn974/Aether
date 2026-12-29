import assert from "node:assert/strict";
import test from "node:test";
import { galleryRoom, filterGallery, presetFor } from "../aether/ui/gallery-plan.js";

const take = {
  mode: "image",
  provider: "comfy",
  raw: "An alpine vista",
  prompt: "instructions plus text",
  model: "lake.safetensors",
  note: { model: "Lake landscape", labels: ["A warm LoRA"] },
  take: 4,
  settings: {
    width: 512,
    height: 512,
    steps: 30,
    cfg: 4.5,
    seed: 72,
    negative: "mist",
    initImage: "token",
    edit: { mask: "token" },
    workflow: {},
    confirmUnknown: true,
    device: "device",
    approval: "once",
    loras: [{ id: "a".repeat(64), weight: 0.5, trigger: "do not keep" }],
  },
};

test("preset serialization only keeps allowed controls and opt-in raw prompts", () => {
  const plain = presetFor(take, " Ink ");
  assert.equal(plain.name, "Ink");
  assert.equal(plain.raw, null);
  assert.deepEqual(plain.settings, {
    width: 512,
    height: 512,
    steps: 30,
    cfg: 4.5,
    seed: 72,
    loras: [{ id: "a".repeat(64), weight: 0.5 }],
  });
  const stored = presetFor(take, "Ink", true);
  assert.equal(stored.raw, "An alpine vista");
  assert.equal(stored.settings.negative, "mist");
  assert.doesNotMatch(JSON.stringify(stored), /instructions|token|trigger|device|workflow|approval/);
  for (const bad of [
    { provider: "openai" },
    { note: { custom: true } },
    { settings: { edit: { finishOnly: true } } },
  ]) {
    assert.throws(() => presetFor({ ...take, ...bad }, "bad"));
  }
});

test("gallery filters combine terms, favorites, seeds and media types", () => {
  const sound = { mode: "audio", take: 1, raw: "lake waves", favorite: true };
  const items = [take, sound];
  assert.deepEqual(filterGallery(items, { query: "WARM 72 lake" }), [take]);
  assert.deepEqual(filterGallery(items, { query: "lake", favorites: true }), [sound]);
  assert.deepEqual(filterGallery(items, { mode: "image", favorites: true }), []);
  assert.deepEqual(filterGallery(items, { query: "Take 4" }), [take]);
});

test("the gallery blocks further work before either boundary can evict a take", () => {
  assert.equal(galleryRoom(Array.from({ length: 35 }, () => ({ size: 123 }))), true);
  assert.equal(galleryRoom(Array.from({ length: 36 }, () => ({ size: 123 }))), false);
  assert.equal(galleryRoom([{ size: 127 * 2 ** 20 }, { size: 2 ** 20 }]), false);
  assert.equal(galleryRoom([{ size: 127 * 2 ** 20 }]), true);
});

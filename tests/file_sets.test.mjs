import assert from "node:assert/strict";
import test from "node:test";
import {
  fileSets,
  filePath,
  matchFile,
  resolveOffers,
  setFor,
  setStatus,
} from "../aether/ui/file-sets.js";

const starter = (id) => fileSets.find((set) => set.id === id);

test("each starter has a unique ID, safe routes and complete required files", () => {
  assert.equal(new Set(fileSets.map((set) => set.id)).size, fileSets.length);
  for (const set of fileSets) {
    assert.equal(setFor(set.files[0]), set);
    const status = setStatus(set, []);
    assert.ok(status.remaining > 0);
    assert.ok(status.required);
    assert.equal(status.required, status.missing.length);
    for (const item of set.files) {
      assert.match(item.repo, /^[\w.-]+\/[\w.-]+$/);
      assert.match(item.file, /^(split_files\/[a-z_]+\/)?[\w.-]+\.safetensors$/);
      if (item.file.startsWith("split_files/")) assert.equal(item.file.split("/")[1], item.category);
      assert.equal(item.file.includes(".."), false);
    }
  }
  assert.equal(setStatus(starter("audio"), []).required, 2);
  assert.equal(setStatus(starter("video"), []).required, 3);
  assert.equal(setStatus(starter("zimage"), []).remaining, 20690152836);
});

test("file sets check publisher, category, file and pinned model identity", () => {
  const item = starter("sdxl").files[0];
  assert.equal(matchFile([{ ...item, repo: "other/other" }], item), undefined);
  assert.equal(matchFile([{ ...item, category: "vae" }], item), undefined);
  assert.equal(matchFile([{ ...item, file: "other.safetensors" }], item), undefined);
  assert.ok(matchFile([{ ...item, repo: item.repo.toUpperCase() }], item));
  for (const [id, flags] of [
    ["zimage", { zImage: true }],
    ["sd-turbo", { turboVariant: "sd" }],
    ["sdxl-turbo", { turboVariant: "sdxl" }],
    ["dev", { fluxVariant: "dev" }],
    ["schnell", { fluxVariant: "schnell" }],
  ]) {
    const config = starter(id);
    const files = config.files.filter((f) => !f.optional);
    assert.equal(setStatus(config, files).ready, 0);
    assert.equal(
      setStatus(
        config,
        files.map((part) => ({ ...part, ...flags })),
      ).missing.length,
      0,
    );
  }
});

test("optional files, already installed offers and review failures preserve user choice", () => {
  const set = starter("sd15");
  const [model, lora, vae] = set.files;
  const extras = new Set([vae.file]);
  const first = setStatus(set, [], extras);
  assert.equal(first.remaining, model.size + vae.size);
  assert.equal(first.rows[1].selected, false);
  const status = setStatus(set, [model], extras);
  assert.equal(status.missing.length, 1);
  assert.equal(status.missing[0].file, vae.file);
  assert.throws(() => resolveOffers(first.missing, [model, lora]), /unavailable/);
  assert.deepEqual(resolveOffers(first.missing, [{ ...model, installed: true }, vae]), [vae]);
});

test("display destinations use the actual platform directory", () => {
  assert.equal(filePath({ os: "Windows", root: "D:\\Models" }, "vae"), "D:\\Models\\vae\\");
  assert.equal(filePath({ os: "Linux", root: "/home/models" }, "loras", "f"), "/home/models/loras/f");
});

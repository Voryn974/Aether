import assert from "node:assert/strict";
import test from "node:test";
import { launchCommand, loraFiles, loraSuggestions } from "../aether/ui/adapter-options.js";

test("catalog is offline and only contains unique public repository names", () => {
  const names = loraSuggestions.map((entry) => entry.repo);
  assert.equal(new Set(names).size, names.length);
  assert.ok(names.every((name) => /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(name)));
  assert.deepEqual(
    [...new Set(loraSuggestions.map((entry) => entry.family))],
    ["SD 1.x", "SDXL", "FLUX.1"],
  );
});

test("LoRA filter excludes complete checkpoints, videos and arbitrary formats", () => {
  const adapter = { kind: "image", format: "safetensors", category: "loras" };
  const other = { ...adapter, kind: "other" };
  const files = [
    adapter,
    other,
    { ...adapter, category: "checkpoints" },
    { ...adapter, kind: "video" },
    { ...adapter, format: "pickle" },
  ];
  assert.deepEqual(loraFiles(files), [adapter, other]);
});

test("setup guide only generates loopback launch instructions with quoted paths", () => {
  const path = "Archive's $models/aether_paths.yaml";
  const unix = launchCommand("Linux", path);
  assert.ok(unix.startsWith("python main.py --listen 127.0.0.1 --port 8188 "));
  assert.ok(unix.endsWith("'Archive'\\''s $models/aether_paths.yaml'"));
  assert.equal(launchCommand("Darwin", path), unix);
  const windows = launchCommand("Windows", path, true);
  assert.ok(windows.startsWith(".\\python_embeded\\python.exe -s ComfyUI\\main.py"));
  assert.ok(windows.endsWith("'Archive''s $models/aether_paths.yaml'"));
  for (const cmd of [unix, windows]) {
    assert.ok(cmd.includes("--disable-all-custom-nodes"));
    assert.ok(cmd.includes("--disable-api-nodes"));
    assert.ok(cmd.includes("--disable-metadata"));
  }
  for (const invalid of ["", null, "a\nb", "a\u0000b", "a’b"])
    assert.equal(launchCommand("Windows", invalid), "");
});

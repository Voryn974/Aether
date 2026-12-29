import assert from "node:assert/strict";
import test from "node:test";
import {
  MAX_TAKES,
  advancedOptions,
  expand,
  fitSource,
  imagePlan,
  listText,
  readLists,
  samplerSettings,
  starterLists,
  workflowModel,
} from "../aether/ui/studio-plan.js";
import {
  checkLoras,
  compareFamilies,
  findLcm,
  imageSizes,
  preferredLora,
  qualityPresets,
  selectProfile,
} from "../aether/ui/studio-families.js";

const devices = [
  { id: "cpu", label: "CPU", gpu: false },
  { id: "vulkan0", label: "GPU", gpu: true },
];
const available = { loras: [{ id: "a" }, { id: "b" }, { id: "c" }], vae: [{ id: "v" }], devices };
const starter = { example: { seed: "{{seed}}" } };
const draft = (overrides = {}) => ({
  provider: "diffusion",
  prompt: "__medium__ in __light__",
  negative: "avoid __light__",
  width: 512,
  height: 512,
  seed: 42,
  steps: 24,
  cfg: 7,
  iterations: 1,
  vary: "seed",
  ...overrides,
});
const prepare = (raw, mode, remote) => (remote ? "remote " : "local ") + mode + " " + raw;
const plan = (d, lists = starterLists()) => imagePlan(d, lists, available, prepare, starter);

test("verified FLUX.1 starters keep standard settings separate and require a supported profile", () => {
  const catalog = {
    ...available,
    checkpoints: [
      { id: "normal", family: "sd15" },
      { id: "dev", family: "flux1", fluxVariant: "dev" },
      { id: "quick", family: "flux1", fluxVariant: "schnell" },
      { id: "unverified", family: "flux1" },
    ],
  };
  const d = draft({ provider: "comfy", model: "normal", iterations: 2, vary: "cfg", end: 12 });
  Object.assign(samplerSettings(d), {
    vae: "v",
    sampler: "lcm",
    scheduler: "karras",
    clipSkip: 3,
    vaeTiling: true,
  });
  const render = () => imagePlan(d, starterLists(), catalog, prepare, starter)[0].options;
  const original = render();
  d.model = "dev";
  selectProfile(d, catalog);
  const dev = render();
  assert.equal(dev.steps, 20);
  assert.equal(dev.cfg, 1);
  assert.equal(dev.fluxVariant, "dev");
  assert.equal(dev.fluxGuidance, 3.5);
  assert.equal(dev.sampler, "euler");
  assert.equal(dev.scheduler, "simple");
  assert.equal(dev.negative, "");
  assert.equal(dev.vaeTiling, true);
  assert.equal(dev.clipSkip, undefined);
  assert.equal(dev.vae, undefined);
  d.fluxGuidance = 11;
  assert.throws(render, /guidance/);
  d.fluxGuidance = 4.5;
  d.model = "quick";
  assert.throws(render, /checkpoint/);
  selectProfile(d, catalog);
  const quick = render();
  assert.equal(quick.steps, 4);
  assert.equal(quick.fluxGuidance, undefined);
  assert.equal(quick.fluxVariant, "schnell");
  d.height = 504;
  assert.throws(render, /16/);
  d.height = 512;
  d.workflow = "{}";
  assert.throws(render, /starter/);
  delete d.workflow;
  d.model = "dev";
  selectProfile(d, catalog);
  assert.equal(render().fluxGuidance, 4.5);
  d.model = "normal";
  selectProfile(d, catalog);
  assert.deepEqual(render(), original);
  d.model = "unverified";
  selectProfile(d, catalog);
  assert.throws(render, /verified/);
});

test("checkpoint checks distinguish unknown, versionless and conflicting model families", () => {
  const families = ["sd15", "sd2", "sdxl", "sdxl-refiner", "sd3", "sd35", "flux1", "flux2", "wan"];
  for (const base of families) {
    assert.equal(compareFamilies(base, "unknown"), "Unknown");
    assert.equal(compareFamilies(undefined, base), "Unknown");
    assert.equal(compareFamilies(base, "conflict"), "Incompatible");
    for (const other of families)
      assert.equal(compareFamilies(base, other), other === base ? "Compatible" : "Incompatible");
  }
  for (const base of ["flux", "flux1", "flux2"]) {
    assert.equal(compareFamilies("flux", base), "Unknown");
    assert.equal(compareFamilies(base, "flux"), "Unknown");
  }
  assert.equal(compareFamilies("flux", "sdxl"), "Incompatible");
  assert.equal(compareFamilies("unlisted", "unlisted"), "Unknown");
  assert.equal(compareFamilies("conflict", undefined), "Incompatible");
});

test("adapter menus prefer a match, unknown base cannot hide conflicting adapters", () => {
  const files = {
    checkpoints: [{ id: "x", family: "sdxl" }],
    loras: [
      { id: "a", family: "sd15" },
      { id: "b", family: "other" },
      { id: "c", family: "sdxl" },
    ],
  };
  assert.equal(preferredLora(files, "x", []).id, "c");
  assert.equal(preferredLora(files, "x", [{ id: "c" }]).id, "b");
  const d = draft({ model: "unknown" });
  samplerSettings(d).loras = [
    { id: "a", weight: 1 },
    { id: "c", weight: 1 },
  ];
  assert.ok(
    checkLoras(files, d.model, d.diffusion.loras).every((item) => item.status === "Incompatible"),
  );
  assert.throws(() => advancedOptions(d, files), /Incompatible/);
  d.diffusion.loras = [{ id: "a", weight: 1 }];
  assert.equal(advancedOptions(d, files).confirmUnknown, undefined);
  d.model = "x";
  assert.throws(() => advancedOptions(d, files), /Incompatible/);
});

test("LCM fast setup requires both matching family and exact library provenance", () => {
  const item = {
    id: "a",
    category: "loras",
    repo: "latent-consistency/lcm-lora-sdv1-5",
    local_name: "fast.safetensors",
  };
  const files = {
    checkpoints: [{ id: "x", family: "sd15" }],
    loras: [{ id: "a", family: "sd15", source: "library" }],
  };
  assert.equal(findLcm(files, "x", [item]).id, "a");
  assert.equal(findLcm(files, "x", [{ ...item, repo: "other/project" }]), undefined);
  files.loras = [{ id: "b", family: "sd15", source: "comfy", label: "fast.safetensors" }];
  assert.equal(findLcm(files, "x", [item]).id, "b");
  files.loras[0].family = "sdxl";
  assert.equal(findLcm(files, "x", [item]), undefined);
  assert.equal(qualityPresets("sd15", "lcm")[1].steps, 6);
  assert.equal(qualityPresets("sd15", "")[1].steps, 24);
  assert.equal(imageSizes("sdxl")[0][1], 1024);
});

test("starting images use an opaque handle and explicit strength on local starters only", () => {
  const d = draft({
    source: { token: "a".repeat(64), url: "blob:private" },
    strength: 0.31,
    iterations: 2,
  });
  for (const provider of ["diffusion", "comfy"]) {
    const requests = plan({ ...d, provider });
    assert.equal(requests.length, 2);
    for (const { options } of requests) {
      assert.equal(options.initImage, d.source.token);
      assert.equal(options.strength, 0.31);
      assert.ok(!JSON.stringify(options).includes("blob:private"));
    }
  }
  for (const other of [
    { provider: "openai" },
    { provider: "gemini" },
    { provider: "comfy", workflow: "{}" },
  ]) {
    const [{ options }] = plan({ ...d, ...other });
    assert.equal(options.initImage, undefined);
    assert.equal(options.strength, undefined);
  }
  for (const strength of [NaN, 0, 1.01]) assert.throws(() => plan({ ...d, strength }));
  assert.throws(() => plan({ ...d, source: { token: "path.png" } }));
  assert.deepEqual(fitSource(1280, 720, 512, 512, 1024), [512, 288]);
  assert.deepEqual(fitSource(720, 1280, 512, 512, 1024), [288, 512]);
  assert.equal(fitSource(1536, 30, 512, 512, 1024), undefined);
});

test("ComfyUI review cannot present a misleading model name for a literal workflow", () => {
  const node = (ckpt_name) => ({ class_type: "CheckpointLoaderSimple", inputs: { ckpt_name } });
  const one = { 1: node("one.safetensors") };
  assert.equal(workflowModel(one, ""), "one.safetensors");
  assert.equal(workflowModel(one, "one.safetensors"), "one.safetensors");
  assert.throws(() => workflowModel(one, "other.safetensors"));
  assert.throws(() => workflowModel({ ...one, 2: node("other.safetensors") }, ""));
  assert.throws(() => workflowModel({ 1: node("{{model}}") }, ""));
  assert.equal(workflowModel({ 1: node("{{model}}") }, "chosen.safetensors"), "chosen.safetensors");
});

test("wildcard libraries round-trip and single-list text files use their basename", () => {
  assert.deepEqual(readLists(listText(starterLists())), starterLists());
  assert.deepEqual(readLists("blue\nred\n", "PALETTE"), new Map([["palette", ["blue", "red"]]]));
  assert.deepEqual(
    readLists("  [Light]  \r\n  soft  \r\n\n  twilight\n"),
    new Map([["light", ["soft", "twilight"]]]),
  );
});

test("invalid wildcard files fail before they can replace a library", () => {
  for (const text of [
    "",
    "orphan",
    "[empty]",
    "[a]\nchoice\n[A]\nother",
    "[bad:name]\nred",
    "[a]\n__b__",
    "[a]\n<lora:abc:1>",
    "[a]\nhttps://example.invalid",
    "[a]\n--config",
    "[a]\ntrailing\u200bhidden",
    "[a]\n" + "b".repeat(161),
    "[a]\n" + "choice\n".repeat(129),
    "[a]\n" + "あ".repeat(23000),
    Array.from({ length: 25 }, (_, i) => "[item" + i + "]\nblue").join("\n"),
  ])
    assert.throws(() => readLists(text));
});

test("wildcards are seeded, stable across fields, and bounded", () => {
  const lists = starterLists();
  const first = expand("__light__", lists, 78);
  assert.ok(lists.get("light").includes(first));
  assert.equal(expand("__LIGHT__ __light__", lists, 78), first + " " + first);
  assert.ok(expand("__view__, __light__", lists, 78).endsWith(first));
  assert.throws(() => expand("__unknown__", lists, 78), /add \[unknown\]/i);
  assert.throws(() => expand("__light__ ".repeat(65), lists, 78), /64/);
  const results = plan(draft({ iterations: MAX_TAKES, seed: 4294967294 }));
  assert.deepEqual(results, plan(draft({ iterations: MAX_TAKES, seed: 4294967294 })));
  assert.deepEqual(
    results.map((r) => r.options.seed),
    [4294967294, 4294967295, 0, 1, 2, 3],
  );
  for (const r of results) {
    assert.ok(r.raw.endsWith(r.options.negative.slice(6)));
    assert.equal(r.prompt, "local image " + r.raw);
    assert.ok(!r.prompt.includes("__"));
  }
});

test("fixed-seed comparison varies only the selected axis and keeps the chosen prompts", () => {
  for (const [vary, end, want] of [
    ["steps", 11, [24, 20, 15, 11]],
    ["cfg", 10, [7, 8, 9, 10]],
    ["cfg", 6.97, [7, 6.99, 6.98, 6.97]],
  ]) {
    const rows = plan(draft({ iterations: 4, vary, end, seed: -1 }));
    assert.deepEqual(
      rows.map((v) => v.options[vary]),
      want,
    );
    assert.ok(Number.isInteger(rows[0].options.seed) && rows[0].options.seed >= 0);
    for (const row of rows.slice(1)) {
      assert.deepEqual(row.options, { ...rows[0].options, [vary]: row.options[vary] });
      assert.equal(row.prompt, rows[0].prompt);
    }
  }
});

test("invalid numbers and oversized expansions cannot start a partial batch", () => {
  for (const d of [
    { iterations: 0 },
    { iterations: MAX_TAKES + 1 },
    { iterations: 1.5 },
    { iterations: 3, vary: "other" },
    { iterations: 3, vary: "steps", end: 25 },
    { iterations: 3, vary: "cfg", end: 7.01 },
    { cfg: NaN },
    { steps: 100.5 },
    { width: 3200 },
    { height: 511 },
    { seed: -2 },
    { seed: 4294967296 },
  ])
    assert.throws(() => plan(draft(d)));
  const lists = readLists("[long]\n" + "r".repeat(155));
  assert.throws(
    () => plan(draft({ prompt: "__long__ ".repeat(32), negative: "" }), lists),
    /expanded prompt/,
  );
  assert.throws(
    () => plan(draft({ prompt: "valid", negative: "__long__ ".repeat(32) }), lists),
    /negative prompt/,
  );
});

test("local controls and selected device are snapshotted for all approved iterations", () => {
  const d = draft({ device: "vulkan0", iterations: 2 });
  const controls = samplerSettings(d);
  Object.assign(controls, {
    loras: [
      { id: "a", weight: 0.7 },
      { id: "b", weight: -0.3 },
    ],
    vae: "v",
    sampler: "lcm",
    scheduler: "karras",
    clipSkip: 2,
    tile: "xy",
    vaeTiling: true,
  });
  const expected = structuredClone(controls);
  const runs = plan(d);
  controls.loras[0].weight = 2;
  d.device = "cpu";
  for (const r of runs) {
    assert.equal(r.options.device, "vulkan0");
    for (const [k, v] of Object.entries(expected)) assert.deepEqual(r.options[k], v);
  }
  assert.deepEqual(advancedOptions(draft(), available), { device: "cpu" });
  assert.throws(() => plan(draft({ device: "vulkan9" })), /render device/);
});

test("missing, duplicate or invalid local controls require explicit repair", () => {
  for (const loras of [
    [{ id: "a", weight: 0 }],
    [{ id: "a", weight: NaN }],
    [{ id: "a", weight: 2.01 }],
    [{ id: "missing", weight: 1 }],
    [
      { id: "a", weight: 1 },
      { id: "a", weight: 1 },
    ],
    ["a", "b", "c", "d"].map((id) => ({ id, weight: 1 })),
  ]) {
    const d = draft();
    samplerSettings(d).loras = loras;
    assert.throws(() => plan(d), /LoRA/);
  }
  const d = draft();
  samplerSettings(d).vae = "missing";
  assert.throws(() => plan(d), /VAE/);
});

test("switching to ComfyUI keeps local device and component selections out of its graph", () => {
  const d = draft({ device: "vulkan0", iterations: 2 });
  samplerSettings(d).loras.push({ id: "a", weight: 0.9 });
  d.provider = "comfy";
  Object.assign(samplerSettings(d), { vae: "v", tile: "x", sampler: "euler" });
  const runs = plan(d);
  for (const { options } of runs) {
    assert.equal(options.device, undefined);
    assert.equal(options.tile, undefined);
    assert.equal(options.loras, undefined);
    assert.equal(options.vae, "v");
    assert.equal(options.sampler, "euler");
    assert.deepEqual(options.workflow, starter);
  }
  d.workflow = '{"custom":true}';
  const one = plan(d);
  assert.equal(one.length, 1);
  assert.deepEqual(one[0].options.workflow, { custom: true });
  assert.equal(one[0].options.vae, undefined);
  assert.equal(one[0].options.sampler, undefined);
});

test("cloud image requests expand the reviewed prompt once and omit all local settings", () => {
  const d = draft({ device: "vulkan0", iterations: 6, negative: "private", workflow: "sensitive" });
  samplerSettings(d).loras.push({ id: "a", weight: 1 });
  for (const cloud of ["openai", "gemini"]) {
    d.provider = cloud;
    const runs = plan(d);
    assert.equal(runs.length, 1);
    assert.deepEqual(runs[0].options, {});
    assert.equal(runs[0].prompt, "remote image " + runs[0].raw);
    assert.ok(!/__|private|sensitive|vulkan0/.test(JSON.stringify(runs)));
  }
});

test("device overrides follow the active processing stages and omitted controls never leak", () => {
  const d = draft({
    device: "cpu",
    compute: {
      threads: 4,
      ram: 8.25,
      vram: 5.5,
      offload: true,
      encoder: "",
      decoder: "",
      attention: "flash",
      segmented: "on",
      batchedCfg: "off",
      loraApply: "forward",
      tileSize: 320,
      tileOverlap: 0.15,
      unknown: "ignored",
    },
  });
  const ordinary = { threads: 4, ram: 8.25, attention: "flash", segmented: "on", batchedCfg: "off" };
  assert.deepEqual(plan(d)[0].options.compute, ordinary);
  d.compute.encoder = "vulkan0";
  const withGpu = { ...ordinary, encoder: "vulkan0", vram: 5.5, offload: true };
  assert.deepEqual(plan(d)[0].options.compute, withGpu);
  samplerSettings(d).vaeTiling = true;
  samplerSettings(d).loras.push({ id: "a", weight: 1 });
  const tuned = plan(d)[0].options.compute;
  assert.deepEqual(tuned, { ...withGpu, loraApply: "forward", tileSize: 320, tileOverlap: 0.15 });
  d.compute.threads = 5;
  assert.equal(tuned.threads, 4);
  for (const id of ["comfy", "openai", "gemini"]) {
    d.provider = id;
    assert.equal(plan(d)[0].options.compute, undefined);
  }
});

test("active renderer overrides require valid devices, ranges and enumerated modes", () => {
  const d = draft({ device: "vulkan0" });
  samplerSettings(d).vaeTiling = true;
  samplerSettings(d).loras.push({ id: "a", weight: 1 });
  for (const compute of [
    { threads: 257 },
    { threads: 2.4 },
    { ram: 0.1 },
    { ram: 4097 },
    { vram: 513 },
    { vram: -1 },
    { encoder: "missing" },
    { decoder: "remote" },
    { batchedCfg: true },
    { segmented: "1" },
    { attention: "custom" },
    { offload: "on" },
    { tileSize: 321 },
    { tileOverlap: 0.751 },
    { tileOverlap: 0.013 },
    { loraApply: "custom" },
  ]) {
    d.compute = compute;
    assert.throws(() => plan(d));
  }
  d.compute = { threads: 0, ram: 0, vram: 0, offload: false, tileSize: 256, tileOverlap: 0.5 };
  assert.equal(plan(d)[0].options.compute, undefined);
  d.compute.tileOverlap = 0;
  assert.deepEqual(plan(d)[0].options.compute, { tileOverlap: 0 });
});

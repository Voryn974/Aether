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
  checkDecoder,
  checkLoras,
  checkpointProblem,
  compareFamilies,
  findLcm,
  imageSizes,
  namedLoras,
  orderedLoras,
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
// Deliberately use node IDs different from Aether's built-in workflow.
const customWorkflow = {
  10: { class_type: "CheckpointLoaderSimple", inputs: { ckpt_name: "{{model}}" } },
  11: { class_type: "CLIPTextEncode", inputs: { text: "{{prompt}}", clip: ["10", 1] } },
  12: { class_type: "CLIPTextEncode", inputs: { text: "{{negative}}", clip: ["10", 1] } },
  13: {
    class_type: "EmptyLatentImage",
    inputs: { width: 768, height: "{{height}}", batch_size: 1 },
  },
  14: {
    class_type: "KSampler",
    inputs: {
      model: ["10", 0],
      positive: ["11", 0],
      negative: ["12", 0],
      latent_image: ["13", 0],
      seed: 0,
      steps: 32,
      cfg: 5.5,
      sampler_name: "heun",
      scheduler: "karras",
      denoise: 0.8,
    },
  },
  15: { class_type: "VAEDecode", inputs: { samples: ["14", 0], vae: ["10", 2] } },
  16: { class_type: "SaveImage", inputs: { images: ["15", 0], filename_prefix: "example" } },
};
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
  d.width = 896;
  d.height = 504;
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
  assert.deepEqual([dev.width, dev.height], [1024, 576]);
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

test("library and Studio allow the same checkpoint profiles as local renderers", () => {
  for (const family of ["sd15", "sd2", "sdxl", "unknown"]) {
    assert.equal(checkpointProblem({ family }), "");
    assert.equal(checkpointProblem({ family }, "diffusion"), "");
  }
  for (const family of ["split", "conflict", "sd3", "sd35", "sdxl-refiner", "wan", "flux", "flux2"]) {
    const checkpoint = { id: "x", family };
    const files = { ...available, checkpoints: [checkpoint] };
    assert.ok(checkpointProblem(checkpoint));
    for (const provider of ["diffusion", "comfy"])
      assert.throws(
        () => imagePlan(draft({ model: "x", provider }), {}, files, prepare, starter),
        /complete checkpoint|unsupported|verified/,
      );
  }
  const preset = { family: "flux1", fluxVariant: "schnell" };
  assert.equal(checkpointProblem(preset), "");
  assert.ok(checkpointProblem(preset, "diffusion"));
  assert.ok(checkpointProblem(preset, "comfy", true));
});

test("valid FLUX dimensions carry over while the standard profile retains its original size", () => {
  const catalog = { checkpoints: [{ id: "x", family: "flux1", fluxVariant: "dev" }] };
  for (const [width, height] of [
    [504, 896],
    [640, 768],
    [848, 632],
  ]) {
    const d = draft({ width, height, provider: "comfy", model: "x" });
    selectProfile(d, catalog);
    assert.equal(d.width % 16, 0);
    assert.equal(d.height % 16, 0);
    if (height === 896) assert.equal(d.width / d.height, width / height);
    if (height === 768) assert.deepEqual([d.width, d.height], [width, height]);
    d.model = "standard";
    selectProfile(d, catalog);
    assert.deepEqual([d.width, d.height], [width, height]);
  }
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

test("a decoder from another family is blocked and an unknown one is only labeled", () => {
  const files = {
    checkpoints: ["sd15", "sd2", "sdxl"].map((family) => ({ id: family, family })),
    loras: [],
    vae: [{ id: "sd", family: "sd15" }, { id: "xl", family: "sdxl" }, { id: "other", family: "unknown" }],
  };
  assert.equal(checkDecoder(files, "sd15", ""), undefined);
  for (const [model, vae, status] of [
    ["sd15", "sd", "Compatible"],
    ["sd2", "sd", "Compatible"],
    ["sdxl", "xl", "Compatible"],
    ["sdxl", "other", "Unknown"],
    ["missing", "xl", "Unknown"],
    ["sdxl", "sd", "Incompatible"],
    ["sd2", "xl", "Incompatible"],
  ]) {
    assert.equal(checkDecoder(files, model, vae).status, status);
    const d = draft({ model });
    samplerSettings(d).vae = vae;
    if (status === "Incompatible") assert.throws(() => advancedOptions(d, files), /VAE · Incompatible/);
    else assert.equal(advancedOptions(d, files).vae, vae);
  }
});

test("picker names distinguish generic LoRAs while retaining local or ComfyUI identity", () => {
  const file = "pytorch_lora_weights.safetensors";
  const inventory = ["sky", "ink", "ink"].map((publisher, i) => ({
    id: "i" + i,
    category: "loras",
    repo: publisher + "/style",
    local_name: "pytorch_lora_weights-" + i + ".safetensors",
    file: i === 2 ? "soft_lines/" + file : file,
  }));
  const rows = inventory.map((item, i) =>
    Object.freeze({
      id: i === 0 ? item.id : "comfy" + i,
      label: item.local_name,
      family: i === 0 ? "sdxl" : "sd15",
      source: i === 0 ? "library" : "comfy",
    }),
  );
  const files = namedLoras({ loras: rows, checkpoints: [{ id: "x", family: "sdxl" }] }, inventory);
  assert.deepEqual(
    files.loras.map((item) => item.display),
    ["sky/style", "ink/style", "ink/style · soft lines"],
  );
  assert.deepEqual(
    files.loras.map(({ display, ...raw }) => raw),
    rows,
  );
  assert.deepEqual(
    orderedLoras(files, "x", []).map((item) => item.id),
    ["i0", "comfy1", "comfy2"],
  );
  assert.deepEqual(
    orderedLoras(files, "x", [{ id: "comfy1" }]).map((item) => item.id),
    ["comfy2", "i0"],
  );
  const ambiguous = namedLoras(
    {
      loras: [
        { ...rows[0], source: "folder" },
        rows[1],
        { ...rows[2], label: "other/" + rows[2].label },
      ],
    },
    [...inventory, { ...inventory[1], id: "new", repo: "other/style" }],
  );
  assert.ok(ambiguous.loras.every((item) => !item.display));
});

test("separate revisions with the same adapter name remain distinguishable", () => {
  const inventory = ["one", "two"].map((id) => ({
    id,
    category: "loras",
    repo: "ink/style",
    file: "pastel_4step.safetensors",
    local_name: id + ".safetensors",
  }));
  const rows = inventory.map((v) => ({ id: v.id, label: v.local_name, source: "library" }));
  const { loras } = namedLoras({ loras: rows }, inventory);
  assert.match(loras[0].display, /pastel 4step/);
  assert.notEqual(loras[0].display, loras[1].display);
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
    { provider: "comfy", workflow: JSON.stringify(customWorkflow) },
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

test("custom graphs use the actual sampler seed for both prompts and review literal settings", () => {
  const d = draft({ provider: "comfy", workflow: JSON.stringify(customWorkflow), seed: -1 });
  const [run] = plan(d);
  assert.equal(run.raw, expand(d.prompt, starterLists(), 0));
  assert.equal(run.workflowReview.negative, expand(d.negative, starterLists(), 0));
  assert.equal(run.options.negative, run.workflowReview.negative);
  assert.deepEqual(run.workflowReview.labels, ["Sampler · heun · karras · Denoise 0.8"]);
  const { seed, width, height, steps, cfg } = run.options;
  assert.deepEqual([seed, width, height, steps, cfg], [0, 768, 512, 32, 5.5]);
  assert.deepEqual(run.options.workflow, customWorkflow);
  assert.deepEqual(plan({ ...d, seed: 21 }), [run]);
  assert.deepEqual([d.seed, d.width, d.steps, d.cfg], [-1, 512, 24, 7]);
});

test("literal workflow negatives stay literal and unused form text stays out of the request", () => {
  const graph = structuredClone(customWorkflow);
  graph[12].inputs.text = "avoid __light__";
  graph[14].inputs.seed = "{{seed}}";
  const d = draft({ provider: "comfy", negative: "private __missing__" });
  const run = () => plan({ ...d, workflow: JSON.stringify(graph) })[0];
  const result = run();
  assert.equal(result.options.seed, d.seed);
  assert.equal(result.workflowReview.negative, "avoid __light__");
  assert.ok(!JSON.stringify(result).includes("private"));
  graph[12].inputs.text = "";
  assert.equal(run().workflowReview.negative, "");
  graph[14].inputs.seed = -1;
  assert.throws(run, /seed/);
  graph[14].inputs.seed = 123;
  graph[17] = graph[14];
  assert.throws(run, /one KSampler/);
});

test("custom review follows shared text and explicitly loaded decoders", () => {
  const graph = structuredClone(customWorkflow);
  graph[14].inputs.negative = ["11", 0];
  delete graph[12];
  graph[17] = { class_type: "VAELoader", inputs: { vae_name: "decoder.safetensors" } };
  graph[15].inputs.vae = ["17", 0];
  const run = () => plan(draft({ provider: "comfy", workflow: JSON.stringify(graph) }))[0];
  const result = run();
  assert.equal(result.workflowReview.negative, result.prompt);
  assert.ok(result.workflowReview.labels.includes("VAE · decoder.safetensors"));
  delete graph[14].inputs.scheduler;
  assert.throws(run, /scheduler/);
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
  d.workflow = JSON.stringify(customWorkflow);
  const one = plan(d);
  assert.equal(one.length, 1);
  assert.deepEqual(one[0].options.workflow, customWorkflow);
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

test("Turbo uses verified content, isolates both samplers and preserves advanced edits", () => {
  const installed = {
    ...available,
    checkpoints: [
      { id: "regular", label: "sd_xl_turbo.safetensors", family: "sdxl" },
      { id: "sd", family: "sd2", turboVariant: "sd" },
      { id: "xl", family: "sdxl", turboVariant: "sdxl" },
      { id: "other", family: "sd15", turboVariant: "sdxl" },
    ],
  };
  for (const provider of ["comfy", "diffusion"]) {
    const d = draft({ model: "regular", provider, width: 896, height: 504 });
    const select = (id) => {
      d.model = id;
      selectProfile(d, installed);
      return imagePlan(d, starterLists(), installed, prepare, starter)[0].options;
    };
    Object.assign(samplerSettings(d), { scheduler: "karras", sampler: "heun", clipSkip: 2 });
    const initial = select("regular");
    assert.equal(initial.cfg, 7);
    for (const [id, sampler] of [
      ["sd", "euler"],
      ["xl", "euler_ancestral"],
    ]) {
      const options = select(id);
      assert.deepEqual([options.width, options.height, options.cfg, options.steps], [512, 512, 1, 2]);
      assert.equal(options.sampler, sampler);
      assert.equal(options.scheduler, "simple");
      assert.equal(options.negative, "");
      assert.equal(options.clipSkip, undefined);
      assert.equal(options.turboVariant, undefined);
      d.steps = 4;
      samplerSettings(d).sampler = "lms";
      const custom = select(id);
      assert.equal(custom.steps, 4);
      assert.equal(custom.sampler, "lms");
      assert.deepEqual(select("other"), initial);
      assert.deepEqual(select(id), custom);
      assert.deepEqual(select("regular"), initial);
    }
  }
});

test("image-to-image Turbo checks every iteration and settings stay off cloud requests", () => {
  const installed = { ...available, checkpoints: [{ id: "x", family: "sd2", turboVariant: "sd" }] };
  const d = draft({ model: "x", strength: 0.49, source: { token: "f".repeat(64) } });
  selectProfile(d, installed);
  const render = () => imagePlan(d, starterLists(), installed, prepare, starter);
  assert.throws(render, /denoising step/);
  d.strength = 0.5;
  assert.equal(render()[0].options.initImage, d.source.token);
  Object.assign(d, { iterations: 2, vary: "steps", end: 1 });
  assert.throws(render, /denoising step/);
  d.end = 4;
  assert.equal(render().length, 2);
  d.model = "another";
  assert.throws(render, /Turbo checkpoint/);
  d.provider = "openai";
  selectProfile(d, {});
  assert.deepEqual(render()[0].options, {});
});

test("Z-Image Turbo is a separate three-file ComfyUI profile with strict adapter families", () => {
  const files = {
    checkpoints: [
      { id: "base", family: "sdxl" },
      { id: "z", family: "zimage", zImage: true, files: ["model", "encoder", "decoder"] },
    ],
    loras: [
      { id: "new", family: "zimage" },
      { id: "old", family: "sdxl" },
    ],
    vae: [],
  };
  const d = draft({ provider: "comfy", model: "z" });
  selectProfile(d, files);
  const render = () => imagePlan(d, starterLists(), files, prepare, starter)[0].options;
  const options = render();
  assert.equal(options.zImage, true);
  assert.equal(options.steps, 9);
  assert.equal(options.width, 1024);
  assert.equal(options.negative, "");
  assert.equal(options.sampler, "res_multistep");
  assert.equal(options.scheduler, "simple");
  assert.equal(options.cfg, 1);
  assert.ok(checkpointProblem(files.checkpoints[1], "diffusion"));
  assert.ok(checkpointProblem({ ...files.checkpoints[1], files: [] }));
  samplerSettings(d).loras = [{ id: "old", weight: 0.4 }];
  assert.throws(render, /Incompatible/);
  samplerSettings(d).loras = [{ id: "new", weight: 1 }];
  assert.deepEqual(render().loras, [{ id: "new", weight: 1 }]);
  d.workflow = "{}";
  assert.throws(render, /starter/);
  delete d.workflow;
  d.height = 504;
  assert.throws(render, /16/);
  d.model = "base";
  selectProfile(d, files);
  assert.equal(d.width, 512);
  assert.equal(d.zImage, false);
  assert.equal(d.steps, 24);
  assert.equal(d.negative, "avoid __light__");
});

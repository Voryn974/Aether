import assert from "node:assert/strict";
import test from "node:test";
import {
  chatFit,
  dependencies,
  installedChats,
  storagePlan,
  suggestions,
} from "../aether/ui/library-plan.js";
import { fileSets } from "../aether/ui/file-sets.js";

const item = (id, fields = {}) => ({
  id,
  file: id + ".gguf",
  repo: "Example/Chat",
  installed: true,
  category: "gguf",
  kind: "chat",
  size: 50,
  chatBytes: 70,
  stamp: id,
  sha256: "a".repeat(64),
  ...fields,
});
const state = (inventory, more = {}) => ({
  inventory,
  catalog: [],
  resources: { budget: 100, reserve: 20 },
  hardware: { disk: 100, llama_server: true },
  ...more,
});
const a = item("a"),
  b = item("b"),
  c = item("c");

test("eligible checks require an engine and enough RAM, only downloads need free disk", () => {
  const example = item("d", { installed: false, size: 90 });
  const model = item("f", { chatBytes: 110 });
  const library = state([a, b, model]);
  assert.equal(chatFit(a, library), "fits");
  assert.equal(chatFit(example, library), "disk");
  assert.equal(chatFit(model, library), "memory");
  library.running = { id: "f", status: "tested" };
  assert.equal(chatFit(model, library), "running");
  assert.equal(suggestions(library)[0].item, model);
  library.hardware.llama_server = false;
  assert.equal(chatFit(a, library), "engine");
  assert.deepEqual(suggestions(library), []);
});

test("suggestions skip oversized, duplicate and unrecognized examples", () => {
  const example = item("q", { size: 60, suggested_file: "q.gguf", installed: false });
  const other = item("big", { chatBytes: 101, installed: false });
  const image = item("i", {
    category: "checkpoints",
    kind: "image",
    repo: "stable-diffusion-v1-5/stable-diffusion-v1-5",
    fit: { level: "likely" },
  });
  const library = state([a], { catalog: [{ ...a, suggested_file: a.file }, example, other, image] });
  assert.deepEqual(installedChats(library), [a]);
  assert.deepEqual(
    suggestions(library).map((choice) => choice.item),
    [a, example],
  );
  library.hardware.sd_cli = true;
  assert.equal(suggestions(library).at(-1).item, image);
  library.inventory = [];
  assert.equal(suggestions(library)[0].item.file, a.file);
});

test("required, optional, missing and redundant file set roles differ", () => {
  const [set] = fileSets;
  const base = item("base", set.files[0]);
  const extra = item("extra", set.files[1]);
  const copy = { ...base, id: "second" };
  let plan = dependencies([extra]);
  assert.equal(plan.bundles[0].missingBytes, base.size);
  assert.equal(plan.byId.get("extra")[0].optional, true);
  plan = dependencies([base, extra]);
  assert.ok(plan.byId.get("base")[0].breaksSet);
  assert.equal(plan.byId.get("extra")[0].breaksSet, false);
  plan = dependencies([base, copy, extra]);
  assert.equal(plan.byId.get("base")[0].breaksSet, false);
  const shared = storagePlan(state([base]), new Map(), [set, { ...set, id: "other" }]);
  assert.match(shared.impacts.get("base").block, /Multiple/);
  const audio = fileSets.find((s) => s.id === "audio");
  const checkpoint = item("audio", audio.files[0]);
  const parts = dependencies([checkpoint]);
  assert.deepEqual(parts.bundles[0].missing, [audio.files[1].role]);
});

test("matching names from other publishers and unverified special profiles stay unrelated", () => {
  const set = fileSets.find((set) => set.id === "zimage");
  const genuine = item("main", { ...set.files[0], zImage: true });
  assert.equal(dependencies([genuine]).bundles.length, 1);
  assert.equal(dependencies([{ ...genuine, repo: "Other/Publisher" }]).bundles.length, 0);
  assert.equal(dependencies([{ ...genuine, zImage: false }]).bundles.length, 0);
});

test("physical verification requires matching file state and keeps one copy", () => {
  const library = state([a, b, c], { partials: [{ received: 14 }] });
  const verified = new Map([
    ["a", "a"],
    ["b", "b"],
    ["c", "c"],
  ]);
  const plan = storagePlan(library, verified);
  assert.equal(plan.bytes, 150);
  assert.equal(plan.paused, 14);
  assert.equal(plan.potential, 100);
  assert.equal(plan.confirmed, 100);
  assert.equal(plan.duplicates[0].files.length, 3);
  verified.set("c", "stale");
  assert.equal(storagePlan(library, verified).confirmed, 0);
  assert.equal(storagePlan(state([a, { ...b, size: 123 }])).potential, 0);
});

test("running, shared, referenced and unstamped entries are excluded from savings", () => {
  const d = item("d", { shared: true });
  const e = item("e", { stamp: "" });
  const library = state([a, b, c, d, e], {
    running: { id: "a" },
    resources: { references: { b: { projects: 1 }, c: { committees: 1 } } },
  });
  const plan = storagePlan(library);
  assert.equal(plan.shared, 1);
  assert.equal(plan.potential, 0);
  assert.equal(plan.duplicates[0].files.length, 3);
  for (const file of library.inventory) assert.ok(plan.impacts.get(file.id).block);
});

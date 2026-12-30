import assert from "node:assert/strict";
import { guide } from "../scripts/update_guide.mjs";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import { fileSets } from "../aether/ui/file-sets.js";
import { tipPlan, folders, setHelp } from "../aether/ui/tip-plan.js";
import { topics } from "../aether/ui/tip-topics.js";

const root = new URL("../", import.meta.url);
const full = existsSync(new URL("aether/ui/daily-tips.js", root));
const daily = full ? (await import("../aether/ui/daily-tips.js")).dailyTopics : {};
const available = { ...topics, ...daily };

function check(state, expected) {
  const keys = tipPlan(state);
  assert.equal(keys[0], expected);
  assert.equal(keys.length, new Set(keys).size);
  for (const key of keys) assert.ok(available[key]?.length >= 3, key);
}

test("the README and in-app steps stay synchronized in this edition", () => {
  const readme = readFileSync(new URL("README.md", root), "utf8");
  assert.ok(readme.includes(guide), "Regenerate README.md with node scripts/update_guide.mjs");
  for (const [title, ...steps] of Object.values(available)) {
    assert.ok(readme.includes(title.replaceAll("&", "&amp;")) || readme.includes(title), title);
    for (const step of steps) assert.ok(readme.includes(step), step);
  }
  assert.equal(readme.includes("Schedule an event"), full);
  for (const set of fileSets)
    for (const file of set.files) {
      assert.ok(readme.includes(file.repo));
      assert.ok(folders.some(([folder]) => folder === file.category));
      assert.ok(readme.includes("`" + file.file + "` | `" + file.category + "/`"), file.file);
    }
});

test("each page and starter offers an existing local topic without duplicates", () => {
  const markup = readFileSync(new URL("aether/ui/index.html", root), "utf8");
  const pages = new Set([...markup.matchAll(/data-screen="([a-z]+)"/g)].map((match) => match[1]));
  assert.ok(pages.has("chat"));
  assert.equal(pages.has("today"), full);
  for (const page of pages) check({ page }, page === "studio" ? "images" : page);
  for (const set of fileSets) {
    const input = { page: "library", tab: "sets", set: set.id };
    check(input, "sets");
    assert.ok(tipPlan(input).includes(setHelp(set.id)));
  }
  for (const [page, tab] of [
    ["market", "paper"],
    ["market", "practice"],
    ["agents", "canvas"],
    ["agents", "agentActivity"],
    ["vault", "graph"],
    ["usage", "machine"],
  ])
    check({ page, tab }, tab);
  if (full)
    for (const [page, tab] of [
      ["meals", "recipes"],
      ["meals", "groceries"],
      ["meals", "pantry"],
      ["insights", "sources"],
      ["insights", "recovery"],
    ])
      check({ page, tab }, tab);
});

test("help follows Studio and Assistant selections without using draft contents", () => {
  const image = { page: "studio", mode: "image", service: "comfy" };
  check({ page: "chat", connected: true }, "chatReady");
  check(image, "comfy");
  check({ ...image, profile: "turbo" }, "turbo");
  check({ ...image, source: true, profile: "turbo" }, "reference");
  check({ ...image, source: true, addons: true }, "loras");
  check({ ...image, custom: true }, "advanced");
  check({ ...image, queue: true }, "imageQueue");
  check({ ...image, service: "cloud", addons: true }, "cloudMedia");
  for (const mode of ["audio", "video", "speech"]) check({ ...image, mode }, mode);
  const sensitive = new Proxy(image, {
    get(target, key) {
      if (["prompt", "draft", "messages", "key", "credentials"].includes(key))
        throw new Error("Unexpected prompt or credential access");
      return target[key];
    },
  });
  assert.deepEqual(tipPlan(sensitive), tipPlan(image));
});

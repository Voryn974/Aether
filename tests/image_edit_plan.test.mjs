import test from "node:test";
import assert from "node:assert/strict";
import {
  applyEditPlan,
  editDefaults,
  finishOnly,
  finishRun,
  outputSize,
} from "../aether/ui/image-edit-plan.js";

const token = "a".repeat(64),
  image = "b".repeat(64),
  model = "c".repeat(64);
const draft = {
  provider: "comfy",
  source: { token },
  width: 512,
  height: 512,
  comfy: { loras: [{ id: model, timing: { first: 2, last: 4 } }] },
};
const tools = { controlnet: [{ id: model, family: "sdxl", label: "Pose" }] };
const guide = { model, kind: "pose", strength: 0.6, start: 0, end: 0.8, source: { token: image } };
const run = (steps = 6) => ({ options: { steps } });

test("A review snapshot binds the current mask to its source and separates each iteration", () => {
  const state = { ...editDefaults(), mode: "mask", mask: { token: image, source: token } };
  const runs = [run(), run()];
  applyEditPlan(draft, state, tools, "sdxl", runs);
  runs[0].options.edit.timings[0].first = 4;
  state.mask.source = image;
  assert.equal(runs[1].options.edit.timings[0].first, 2);
  assert.equal(runs[1].options.edit.mask, image);
  assert.throws(() => applyEditPlan(draft, state, tools, "sdxl", [run()]), /current image/);
});

test("Known-family conflicts and a too-short iteration fail before mutating any job", () => {
  const state = { ...editDefaults(), guides: [guide] };
  const runs = [run(), run(3)];
  assert.throws(() => applyEditPlan(draft, state, tools, "sd15", runs), /same Stable Diffusion/);
  assert.throws(() => applyEditPlan(draft, state, tools, "sdxl", runs), /every iteration/);
  assert.deepEqual(runs, [run(), run(3)]);
  applyEditPlan(draft, state, tools, "sdxl", [runs[0]]);
  assert.equal(runs[0].options.edit.guides[0].image, image);
  assert.equal("confirmGuides" in runs[0].options.edit, false);
});

test("Finish-only excludes prompts, guides and timed adapters even after switching modes", () => {
  const state = { ...editDefaults(), mode: "finish", scale: 2, guides: [guide] };
  const result = finishRun({ ...draft, prompt: "private draft" });
  assert.equal(finishOnly(draft, state), true);
  applyEditPlan(draft, state, tools, null, [result]);
  assert.deepEqual(result.options, {
    width: 512,
    height: 512,
    initImage: token,
    edit: { scale: 2, finishOnly: true },
  });
  assert.ok(!result.prompt.includes("private draft"));
  for (const overrides of [{ provider: "openai" }, { provider: "diffusion" }, { workflow: {} }]) {
    const inactive = { ...draft, ...overrides },
      item = run();
    assert.equal(finishOnly(inactive, state), false);
    assert.deepEqual(applyEditPlan(inactive, state, tools, "sdxl", [item]), []);
    assert.deepEqual(item, run());
  }
});

test("The expansion preview and review use the same bounded frame", () => {
  const state = { ...editDefaults(), mode: "expand", scale: 1.5 };
  assert.deepEqual(outputSize(draft, state), [768, 512]);
  assert.match(applyEditPlan(draft, state, tools, "sdxl", [run()]).at(-1), /1152 × 768/);
  state.expand.right = 1024;
  assert.throws(() => applyEditPlan(draft, state, tools, "sdxl", [run()]), /including extensions/);
});

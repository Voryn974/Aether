import assert from "node:assert/strict";
import test from "node:test";
import { destinations, draftPlan, fillDraft } from "../aether/ui/linked-plan.js";

const targets = destinations("vault", true);
const calendar = targets.find((t) => t.id === "calendar");
const speech = targets.find((t) => t.id === "speech");
const market = targets.find((t) => t.id === "market");

test("a finish-only editor explains why it cannot receive an image prompt", () => {
  const image = targets.find((t) => t.id === "image");
  const saved = { blocked: "Switch from Finish only", text: "Keep this draft" };
  assert.equal(draftPlan(image, saved, "New image", { replace: true, confirmed: true }).error, saved.blocked);
  assert.equal(saved.text, "Keep this draft");
});

test("review offers local destinations in this edition only, without a route back to the same editor", () => {
  const ids = (origin, full) => destinations(origin, full).map((t) => t.id);
  assert.deepEqual(ids("chat", false), ["committee", "inbox", "vault", "market", "image", "speech"]);
  assert.ok(ids("chat", true).includes("calendar"));
  assert.ok(!ids("calendar", true).includes("calendar"));
  for (const target of targets) assert.ok(!ids(target.id, true).includes(target.id));
});

test("exact text preserves whitespace, including any existing draft or market disclosure", () => {
  const edit = "  First line.\n  <b>quoted text</b>  \n";
  const saved = { text: "Original. " };
  const disclosure = "Example disclosure.";
  const add = draftPlan(calendar, saved, edit, { disclosure });
  assert.equal(add.text, saved.text + "\n\n" + disclosure + "\n\n" + edit);
  assert.equal(add.action, "Append to draft");
  assert.equal(add.error, "");
  const replace = draftPlan(speech, saved, edit, { replace: true });
  assert.match(replace.error, /Confirm/);
  assert.equal(replace.text, edit);
  const ok = draftPlan(speech, saved, edit, { replace: true, confirmed: true });
  assert.equal(ok.error, "");
  assert.equal(ok.action, "Replace draft");
  assert.equal(ok.text, edit);
});

test("counts every character, refuses truncation, and respects the active editor limit", () => {
  const over = "A".repeat(2001);
  const plan = draftPlan(calendar, {}, over, {});
  assert.match(plan.error, /Shorten/);
  assert.equal(plan.text, over);
  assert.equal(draftPlan(market, {}, "x".repeat(1400), {}).error, "");
  assert.match(draftPlan(market, { text: "old" }, "x".repeat(1400), {}).error, /Shorten/);
  assert.match(draftPlan(speech, { limit: 30 }, "x".repeat(31), {}).error, /Shorten/);
  assert.match(draftPlan(speech, { text: "old" }, "  ", {}).error, /Enter some text/);
  assert.match(draftPlan(speech, { busy: true }, "new", {}).error, /Wait/);
});

function editor() {
  return {
    isConnected: true,
    maxLength: 32,
    value: "old",
    closest: () => null,
    draft: "old",
    oninput() {
      this.draft = this.value;
    },
  };
}

test("commits exactly to the unchanged, live editor and leaves stale destinations alone", () => {
  const real = editor();
  fillDraft(real, "old", "Draft only");
  assert.equal(real.draft, "Draft only");
  for (const unavailable of [
    { disabled: true },
    { readOnly: true },
    { isConnected: false },
    { oninput: null },
    { closest: () => ({}) },
    { value: "new edit" },
    { maxLength: 3 },
  ]) {
    const blocked = { ...editor(), ...unavailable };
    assert.throws(() => fillDraft(blocked, "old", "Draft only"));
    assert.equal(blocked.value, unavailable.value ?? "old");
    assert.equal(blocked.draft, "old");
  }
});

test("a failed editor update restores its prior text and state", () => {
  const real = editor();
  real.oninput = function () {
    this.draft = this.value;
    if (this.value === "fail") throw Error("Render problem");
  };
  assert.throws(() => fillDraft(real, "old", "fail"), /original draft/);
  assert.equal(real.value, "old");
  assert.equal(real.draft, "old");
});

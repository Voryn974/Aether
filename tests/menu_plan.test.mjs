import assert from "node:assert/strict";
import test from "node:test";

import { arrange, move, pack } from "../aether/ui/menu-plan.js";

const standard = [
  { id: "chat", hidden: false, locked: true },
  { id: "studio", hidden: false },
  { id: "library", hidden: false },
  { id: "inbox", hidden: true },
];
const ids = (items) => items.map((item) => item.id);

test("a workspace without a saved menu gets the standard one, and saves nothing", () => {
  const items = arrange(standard);
  assert.deepEqual(ids(items), ["chat", "studio", "library", "inbox"]);
  assert.deepEqual(items.map((item) => item.hidden), [false, false, false, true]);
  assert.equal(pack(standard, items), null);
});

test("a changed menu survives saving", () => {
  const items = move(arrange(standard), "inbox", 0).map((item) => ({ ...item, hidden: item.id === "studio" }));
  const saved = pack(standard, items);
  assert.deepEqual(saved, { order: ["inbox", "chat", "studio", "library"], hidden: ["studio"] });
  assert.deepEqual(arrange(standard, saved), items);
});

test("moves stay inside the menu", () => {
  const items = arrange(standard);
  assert.deepEqual(ids(move(items, "chat", 99)), ["studio", "library", "inbox", "chat"]);
  assert.deepEqual(ids(move(items, "library", -4)), ["library", "chat", "studio", "inbox"]);
  assert.equal(move(items, "missing", 0), items);
});

test("Assistant cannot be hidden by a saved menu", () => {
  const items = arrange(standard, { order: ["studio", "chat"], hidden: ["chat"] });
  assert.equal(items.find((item) => item.id === "chat").hidden, false);
});

test("a page added later appears after its usual neighbor with its usual visibility", () => {
  const saved = { order: ["library", "studio", "chat"], hidden: ["studio"] };
  assert.deepEqual(arrange(standard, saved), [
    { id: "library", hidden: false },
    { id: "inbox", hidden: true },
    { id: "studio", hidden: true },
    { id: "chat", hidden: false },
  ]);
  const first = arrange(standard, { order: ["studio"], hidden: [] });
  assert.deepEqual(ids(first), ["chat", "studio", "library", "inbox"]);
});

test("pages this edition does not have are kept in the saved menu", () => {
  const saved = { order: ["future", "studio", "chat", "library", "inbox", "later"], hidden: ["later"] };
  const items = arrange(standard, saved);
  assert.deepEqual(ids(items), ["studio", "chat", "library", "inbox"]);
  assert.deepEqual(pack(standard, items, saved), {
    order: ["studio", "chat", "library", "inbox", "future", "later"],
    hidden: ["later"],
  });
});

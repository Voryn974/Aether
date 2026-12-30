// Run with node --test tests/review_edits.test.mjs (Node 22.7 or newer).
import assert from "node:assert/strict";
import test from "node:test";
import { createEdits, editedSection } from "../aether/ui/review-edits.js";

const address = "sample.person@example.test";
const label = "User question or feedback\n";
const source = "Contact " + address + " about SOL.";
const prompt = "You are the Scout.\n\n" + label + source + "\n\nSYNTHETIC practice values.\n\nYour task";

test("a review reopens with its last edit until the user restores the text", () => {
  const edits = createEdits();
  assert.equal(edits.read("question", source), source);
  edits.save("question", source, "Contact [Email] about SOL.");
  assert.equal(edits.read("question", source), "Contact [Email] about SOL.");
  assert.equal(edits.read("discussion", source), source);
  edits.save("question", source, source);
  assert.equal(edits.read("question", source), source);
  assert.equal(edits.read("question", source + " Why?"), source + " Why?");
});

test("removed details stay out of a changed draft or new excerpts", () => {
  const edits = createEdits();
  edits.save("question", source, "Ask the sample contact about SOL.");
  assert.equal(edits.read("question", source + " Why?"), "Contact [Email] about SOL. Why?");
  edits.clear();
  assert.equal(edits.read("question", source), source);
});

test("ordinary wording changes do not redact other drafts", () => {
  const edits = createEdits();
  edits.save("question", "Check SOL", "Check SOL volume");
  assert.equal(edits.read("question", source), source);
});

test("an exact prompt edit carries over only the labeled section", () => {
  const section = (approved) => editedSection(prompt, approved, label, source);
  assert.equal(section(prompt), source);
  assert.equal(section(prompt.replace(address, "[Email]")), "Contact [Email] about SOL.");
  // An unrelated change elsewhere leaves the section alone.
  assert.equal(section(prompt.replace("Your task", "Task")), source);
  assert.equal(section(prompt.replace(source, "")), "[Removed]");
  assert.equal(section(prompt.replace(source, source + " Why?")), source + " Why?");
  const last = label + source;
  assert.equal(editedSection(last, label + "Contact A", label, source), "Contact A");
});

test("an edit that cannot be located is reported instead of undone", () => {
  const named = prompt.replace(source, "Call Sam Rivers");
  const section = (approved) => editedSection(named, approved, label, "Call Sam Rivers");
  const hidden = named.replace("Sam Rivers", "[Name]");
  assert.equal(section(hidden), "Call [Name]");
  assert.equal(section(hidden.replace("SYNTHETIC", "Sample")), null);
  assert.equal(section(hidden.replace(label, "")), null);
  // The section itself is intact, so nothing was lost.
  assert.equal(section(named.replace(label, "")), "Call Sam Rivers");
});

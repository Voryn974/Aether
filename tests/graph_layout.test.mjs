// Run with Node 22.7+ using node --test tests/*.mjs.
import test from "node:test";
import assert from "node:assert/strict";
import { groupFor, layout, neighborhood, overviewEdges } from "../aether/ui/graph-layout.js";

const note = (id, links = [], backlinks = [], folder = "") => ({ id, links, backlinks, folder });
const sample = [
  note("a", ["b"], ["c"], "Ideas"),
  note("b", ["d"], ["a"], "Ideas/Math"),
  note("c", ["a"], ["e"], "Trips"),
  note("d", [], ["b"]),
  note("e", ["c"], []),
  note("f"),
];
test("local graph traverses both directions without following absent notes", () => {
  assert.equal(neighborhood(sample, "a", 0), sample);
  assert.deepEqual(neighborhood(sample, "a", 1), sample.slice(0, 3));
  assert.deepEqual(neighborhood(sample, "a", 2), sample.slice(0, 5));
  assert.deepEqual(neighborhood(sample, "f", 2), [sample[5]]);
  assert.equal(neighborhood(sample, "missing", 2), sample);
  assert.equal(layout(neighborhood(sample, "a", 1), "a").edges.length, 2);
});
test("folder colors, node degrees, pinned focus and repeatable positions", () => {
  const before = structuredClone(sample);
  const graph = layout(sample, "a");
  assert.equal(groupFor(sample[1]), "Ideas");
  assert.equal(graph.groups.length, 3);
  assert.equal(graph.index.get("a").degree, 2);
  assert.equal(graph.index.get("f").degree, 0);
  assert.equal(graph.index.get("a").x, 0);
  assert.equal(graph.index.get("a").y, 0);
  assert.deepEqual(layout(sample, "a").nodes, graph.nodes);
  assert.deepEqual(sample, before);
  assert.equal(layout([]).nodes.length, 0);
  assert.equal(layout([note("a", ["a", "b"])]).edges.length, 0);
});
test("dense overview stays bounded without discarding links or inventing paths", () => {
  const size = 2000;
  const notes = Array.from({ length: size }, (_, i) =>
    note(
      String(i),
      Array.from({ length: 96 }, (_, j) => String((i + 1 + j) % size)),
      [],
      "Files/" + i,
    ),
  );
  const graph = layout(notes);
  assert.equal(graph.nodes.length, size);
  assert.equal(graph.edges.length, 96 * size);
  assert.ok(graph.springs.length <= overviewEdges);
  assert.ok(graph.nodes.every((n) => Number.isFinite(n.x) && Number.isFinite(n.y) && n.degree === 192));
});

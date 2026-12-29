import test from "node:test";
import assert from "node:assert/strict";
import { imageTokens, pinImages, stripImageInputs } from "../aether/ui/image-leases.js";

test("a queued render maps its own immutable pixels and releases them once", async () => {
  const log = [];
  const mock = async (action, body) => {
    assert.equal(action, "image-lease");
    log.push(body.action);
    if (body.action === "pin")
      return { lease: "batch1", tokens: body.tokens.map((id) => "pinned-" + id) };
    assert.equal(body.lease, "batch1");
    return { available: true };
  };
  const source = {
    initImage: "source",
    strength: 0.6,
    edit: { mask: "mask", guides: [{ image: "pose" }, { image: "depth" }] },
    steps: 8,
    confirmUnknown: true,
  };
  const lease = await pinImages(mock, source);
  const queued = lease.map(source);
  source.edit.guides[0].image = "replacement";
  assert.deepEqual(imageTokens(queued), [
    "pinned-source",
    "pinned-mask",
    "pinned-pose",
    "pinned-depth",
  ]);
  assert.throws(() => lease.map(source), /changed/);
  assert.deepEqual(stripImageInputs(queued), { steps: 8 });
  assert.equal(await lease.available(), true);
  await lease.release();
  await lease.release();
  assert.equal(await lease.available(), false);
  assert.throws(() => lease.map({}), /changed/);
  assert.deepEqual(log, ["pin", "check", "release"]);
});

test("text-only batches do not use the bridge", async () => {
  const lease = await pinImages(() => assert.fail());
  assert.deepEqual(lease.map({ steps: 24 }), { steps: 24 });
  assert.equal(await lease.available(), true);
  await lease.release();
});

import assert from "node:assert/strict";
import test from "node:test";
import { amounts, cardRows, vramLine } from "../aether/ui/device-plan.js";

const gib = 2 ** 30;
const empty = { name: "GPU", unified: false, asleep: false, total: null, used: null };

test("amounts share a unit where they can", () => {
  assert.equal(amounts(11.2 * gib, 32 * gib), "11.2 of 32 GiB");
  assert.equal(amounts(0, 16 * gib), "0 MiB of 16 GiB");
  assert.equal(amounts(512 * 2 ** 20, 11.5 * gib), "512 MiB of 11.5 GiB");
  assert.equal(amounts(null, 8 * gib), "8 GiB total");
});

test("the collapsed line follows the largest card and never invents a share", () => {
  const large = { ...empty, total: 16 * gib, used: 4 * gib };
  const small = { ...empty, total: 8 * gib, used: 8 * gib };
  assert.deepEqual(vramLine([small, large]), { text: "4.0 of 16 GiB", share: 0.25 });
  assert.deepEqual(vramLine([{ ...large, used: null }]), { text: "16 GiB total", share: null });
  assert.equal(vramLine([{ ...empty, unified: true, used: gib }]).text, "Shared with RAM");
  assert.equal(vramLine([{ ...empty, unified: true }, { ...empty, asleep: true }]).text, "Asleep");
  assert.equal(vramLine([empty]).text, "Not reported");
  assert.deepEqual(vramLine([]), { text: "Not reported", share: null });
});

test("details keep zero readings and mark missing ones", () => {
  const rows = Object.fromEntries(
    cardRows({ ...empty, total: 8 * gib, used: gib, usage: 0, fanRpm: 0, powerPercent: 41.6 }),
  );
  assert.equal(rows["GPU usage"], "0%");
  assert.equal(rows.Fan, "0 RPM");
  assert.equal(rows.Power, "42% of limit");
  assert.equal(rows.Temperature, null);
  assert.ok(!("GPU clock" in rows));
  assert.deepEqual(cardRows({ ...empty, asleep: true }), [["Status", "Asleep to save power"]]);
  assert.equal(cardRows({ ...empty, unified: true, used: gib })[1][1], "1.0 GiB");
});

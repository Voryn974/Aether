import test from "node:test";
import assert from "node:assert/strict";
import { ImageQueue, estimateRemaining, workKey, BATCH_LIMIT } from "../aether/ui/image-queue.js";

const tick = () => new Promise((resolve) => setImmediate(resolve));

function review(name, count = 1) {
  let released = 0;
  return {
    target: { provider: "diffusion", model: name },
    note: { labels: ["CPU"] },
    runs: Array.from({ length: count }, (_, id) => ({
      prompt: name + id,
      options: { width: 512, height: 512, steps: 8, seed: id },
    })),
    lease: {
      async available() {
        return !released;
      },
      map: (input) => structuredClone(input),
      async release() {
        released++;
      },
      get released() {
        return released;
      },
    },
  };
}

function harness(options = {}) {
  const history = [],
    waiting = [],
    images = [],
    errors = [];
  const q = new ImageQueue({
    ...options,
    render(target, prompt, options, control, progress) {
      history.push([target.model, prompt, options.seed]);
      progress({ message: "Sampling", progress: 0.5 });
      return new Promise((resolve, reject) => waiting.push({ resolve, reject, control }));
    },
    receive(request) {
      images.push(request.prompt);
    },
    stop(control) {
      control.stop = true;
    },
    changed() {},
    finished() {},
    failed(error) {
      errors.push(error.message);
    },
  });
  const finish = async (failure) => {
    const worker = waiting.shift();
    assert.ok(worker);
    if (failure) worker.reject(new Error(failure));
    else worker.resolve("blob");
    await tick();
  };
  return { q, finish, history, waiting, images, errors };
}

test("serial batches freeze prompts and seeds, respect pause between takes, and can reorder", async () => {
  const { q, finish, history, waiting, images } = harness();
  const batch = review("A", 3);
  const a = q.enqueue(batch);
  const b = q.enqueue(review("B"));
  const c = q.enqueue(review("C"));
  batch.runs[1].prompt = "changed";
  batch.runs[1].options.seed = 1234;
  batch.target.model = "different";
  await tick();
  assert.equal(waiting.length, 1);
  assert.match(a.control.message, /Iteration 1 of 3/);
  q.pause(true);
  q.move(c, -1);
  await finish();
  assert.deepEqual(q.waiting, [a, c, b]);
  assert.equal(waiting.length, 0);
  assert.equal(a.index, 1);
  q.remove(b);
  assert.equal(b.lease.released, 1);
  q.pause(false);
  await tick();
  assert.deepEqual(history[1], ["A", "A1", 1]);
  await finish();
  await finish();
  assert.equal(c.control.stop, false);
  await finish();
  assert.equal(batch.lease.released, 1);
  assert.deepEqual(images, ["A0", "A1", "A2", "C0"]);
  assert.equal(q.count, 0);
});

test("a failed batch stops the lane, releases on dismissal, and never repeats completed takes", async () => {
  const { q, finish, history, images, errors } = harness();
  const a = q.enqueue(review("A", 2));
  const b = q.enqueue(review("B"));
  await tick();
  await finish();
  await finish("Out of memory");
  assert.deepEqual(errors, ["Out of memory"]);
  assert.equal(q.current, null);
  assert.equal(q.paused, true);
  assert.equal(q.retry(a, false), false);
  assert.equal(q.retry(a, true), true);
  assert.equal(q.retry(a, true), false);
  q.move(a, -1);
  q.pause(false);
  await tick();
  await finish();
  assert.deepEqual(
    history.map((h) => h[1]),
    ["A0", "A1", "A1", "B0"],
  );
  b.control.stop = true;
  await finish();
  assert.deepEqual(images, ["A0", "A1"]);
  assert.equal(b.reason, "Stopped");
  q.remove(b);
  assert.equal(b.lease.released, 1);
});

test("clearing or locking purges pending pixels and ignores output from the old session", async () => {
  const { q, finish, images, errors } = harness();
  const a = q.enqueue(review("A"));
  const b = q.enqueue(review("B"));
  await tick();
  q.clear();
  assert.ok(a.control.stop);
  assert.equal(a.lease.released, 1);
  assert.equal(b.lease.released, 1);
  const newEntry = q.enqueue(review("C"));
  await finish();
  assert.equal(q.current, newEntry);
  await finish();
  assert.deepEqual(images, ["C0"]);
  assert.deepEqual(errors, []);
  assert.equal(q.interrupted.length, 0);
  q.clear();
  assert.equal(q.timings.size, 0);
});

test("no cloud, no unbounded queues, no stale inputs", async () => {
  const { q, history, errors } = harness();
  const cloud = review("Cloud");
  cloud.target.provider = "openai";
  assert.throws(() => q.enqueue(cloud), /local/);
  const stale = review("A");
  stale.lease.available = async () => false;
  const bad = q.enqueue(stale);
  for (let i = 1; i < BATCH_LIMIT; i++) q.enqueue(review("B"));
  assert.throws(() => q.enqueue(review("C")), /six/);
  await tick();
  assert.match(errors[0], /expired/);
  assert.deepEqual(history, []);
  assert.equal(q.retry(bad, false), false);
  q.clear();
  assert.equal(stale.lease.released, 1);
});

test("time estimates require a matching observed device and workload without recording prompts", async () => {
  const { q } = harness();
  q.pause(true);
  const entry = q.enqueue(review("A", 3));
  const key = workKey(entry.target, entry.runs[0].options);
  assert.equal(estimateRemaining([entry], q.timings), null);
  q.timings.set(key, 12300);
  assert.equal(estimateRemaining([entry], q.timings), 36900);
  entry.index = 1;
  assert.equal(estimateRemaining([entry], q.timings), 24600);
  entry.runs[2].options.compute = { device: "cpu" };
  assert.equal(estimateRemaining([entry], q.timings), null);
  q.clear();
});

test("a late image lease cannot dispatch after clear", async () => {
  const { q, history } = harness();
  const batch = review("A");
  let answer;
  batch.lease.available = () =>
    new Promise((resolve) => {
      answer = resolve;
    });
  q.enqueue(batch);
  q.clear();
  answer(true);
  await tick();
  assert.deepEqual(history, []);
  assert.equal(batch.lease.released, 1);
});
test("gallery capacity pauses between takes and keeps the remaining work until an explicit resume", async () => {
  let room = true;
  const { q, finish, images, waiting } = harness({ room: () => room });
  const a = q.enqueue(review("A", 2));
  q.enqueue(review("B"));
  await tick();
  room = false;
  await finish();
  assert.equal(q.paused, true);
  assert.equal(a.index, 1);
  assert.equal(q.current, null);
  assert.equal(waiting.length, 0);
  q.pause(false);
  assert.equal(q.paused, true);
  room = true;
  assert.equal(q.current, null);
  q.pause(false);
  await tick();
  await finish();
  await finish();
  assert.deepEqual(images, ["A0", "A1", "B0"]);
});

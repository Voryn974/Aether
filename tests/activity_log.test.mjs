import { test } from "node:test";
import assert from "node:assert/strict";
import { activityLog, operation, duration, outcomeFor } from "../aether/ui/activity-log.js";

test("monitor records only known metadata and keeps blind identities private", () => {
  assert.equal(operation("mail address", "generate", "chat"), null);
  assert.equal(operation("inbox", "inbox-sync"), null);
  assert.equal(operation("studio", "generate", "user text"), null);
  assert.equal(operation("library", "chat-check").title, "Chat benchmark");
  assert.equal(operation("library", "check-copies").route, "Local");
  const label = operation("committee", "generate", "chat", true);
  assert.deepEqual(label, { area: "Committee", title: "Writing a response", route: "Cloud" });
  const log = activityLog(() => {});
  log.start({ ...label, prompt: "private", key: "secret", source: "account", model: "hidden" });
  assert.doesNotMatch(JSON.stringify(log.running()), /private|secret|account|hidden/);
});

test("each operation ends once despite cancellation, late responses and session changes", () => {
  let stamp = 100,
    updates = 0;
  const log = activityLog(
    () => updates++,
    () => ++stamp,
  );
  const first = log.start({ roleId: 1, state: "Awaiting approval" });
  const second = log.start({ roleId: 2 });
  first.stage("Working");
  first.finish("Stopped");
  first.finish("Completed");
  first.stage("Working");
  assert.deepEqual(
    log.recent().map((r) => r.state),
    ["Stopped"],
  );
  assert.equal(log.recent()[0].ended, 103);
  assert.equal(updates, 4);
  log.clear(true);
  assert.equal(log.running().length, 1);
  log.clear();
  const third = log.start({ roleId: 2 });
  second.finish("Completed");
  assert.equal(log.recent().length, 0);
  assert.equal(log.running()[0].id, third.id);
});

test("recent work is bounded and deleting a role also forgets its records", () => {
  const log = activityLog(() => {});
  for (let roleId = 0; roleId < 80; roleId++) log.start({ roleId }).finish("Completed");
  assert.equal(log.recent().length, 40);
  assert.equal(log.recent().at(-1).roleId, 40);
  const active = log.start({ roleId: 46 });
  log.forget(46);
  active.finish("Failed");
  assert.equal(log.running().length, 0);
  assert.equal(log.recent().length, 39);
  assert.ok(log.recent().every((r) => r.roleId !== 46));
});

test("mixed market or model outcomes cannot silently look complete", () => {
  const errors = [{ message: "No bars available" }];
  assert.equal(outcomeFor({ errors, snapshots: [] }), "Failed");
  assert.equal(outcomeFor({ errors, snapshots: [{}] }), "Check result");
  assert.equal(outcomeFor({ warnings: ["News unavailable"] }), "Check result");
  assert.equal(outcomeFor({ answers: [{ error: "stopped" }, { text: "OK" }] }), "Check result");
  assert.equal(outcomeFor({ answers: [{ error: "stopped" }] }), "Failed");
  assert.equal(outcomeFor({ cancelled: true }), "Cancelled");
  assert.equal(outcomeFor({ text: "answered" }), "Completed");
});

test("duration tolerates a local clock adjustment", () => {
  assert.equal(duration(-500), "0s");
  assert.equal(duration(2300), "2s");
  assert.equal(duration(65000), "1m 05s");
  assert.equal(duration(5670000), "1h 34m");
});

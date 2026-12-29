import assert from "node:assert/strict";
import test from "node:test";
import {
  availableDefault,
  modelChoices,
  moveConversation,
  projectModelLabel,
  readSnapshot,
  referenceItems,
  referencePrefix,
} from "../aether/ui/project-context.js";

const project = {
  id: "a",
  title: "Personal project",
  brief: "Study tree rings",
  sources: [{ id: "s", kind: "file", title: "Private.md", text: "Look at an oak." }],
};
test("moves save a proposal and retain both chats and their drafts on rejection", async () => {
  const draft = { text: "Unsent" };
  const chat = { id: "c", project: "first", draft };
  const active = { project: "other" };
  const ctx = {
    chats: () => [chat, active],
    async associationChanged([move]) {
      assert.notEqual(move, chat);
      assert.equal(chat.project, "first");
      assert.equal(move.project, "target");
      throw new Error("Storage failed");
    },
  };
  await assert.rejects(() => moveConversation(ctx, chat, "target", () => true), /unchanged/);
  assert.equal(chat.project, "first");
  assert.equal(chat.draft, draft);
  assert.equal(active.project, "other");
  ctx.associationChanged = async () => {};
  await moveConversation(ctx, chat, "target", () => true);
  assert.equal(chat.project, "target");
  assert.equal(chat.draft, draft);
  await moveConversation(ctx, chat, "", () => true);
  assert.equal(chat.project, "");
});

test("a missing destination or removed chat cannot acquire a stale association", async () => {
  const chat = { project: "old" };
  let removed = false;
  const ctx = {
    chats: () => [chat],
    associationChanged: async () => {
      removed = true;
    },
  };
  await assert.rejects(() => moveConversation(ctx, chat, "gone", () => false), /changed/);
  assert.equal(removed, false);
  await assert.rejects(() => moveConversation(ctx, chat, "gone", () => !removed), /General/);
  assert.equal(chat.project, "");
  await assert.rejects(
    () => moveConversation({ ...ctx, chats: () => [] }, chat, "x", () => true),
    /changed/,
  );
  chat.pending = [{}];
  await assert.rejects(() => moveConversation(ctx, chat, "x", () => true), /finish/);
});
const data = {
  projects: [project, { id: "b", title: "Other project", brief: "Other instructions", sources: [] }],
  memories: [
    { id: "m", project: "", text: "General reference" },
    { id: "n", project: "a", text: "Specific reference" },
    { id: "o", project: "b", text: "Other reference" },
  ],
};

test("general and scoped references are separated, missing projects fail closed", () => {
  assert.deepEqual(
    referenceItems(data, "").map((r) => r.id),
    ["m"],
  );
  assert.deepEqual(
    referenceItems(data, "a").map((r) => r.id),
    ["a", "s", "m", "n"],
  );
  assert.deepEqual(
    referenceItems(data, "b").map((r) => r.id),
    ["b", "m", "o"],
  );
  assert.deepEqual(referenceItems(data, "unknown"), []);
  assert.equal(referencePrefix([]), "");
});

test("reviewed context contains quoted selections only, with no filenames or internal IDs", () => {
  const entries = referenceItems(data, "a").filter((r) => r.kind === "file" || r.id === "m");
  const prefix = referencePrefix(entries);
  assert.doesNotMatch(prefix, /Personal|Private|Specific|Other|Study|id":/);
  assert.match(prefix, /Look at an oak\./);
  assert.match(prefix, /General reference/);
  const text = 'Data\n\nCurrent request\n"quoted"';
  const result = referencePrefix([{ kind: "note", text }]);
  assert.ok(result.includes(JSON.stringify(text)));
  assert.equal(result.split("\nCurrent request\n").length, 2);
});

test("the local chooser decodes bounded UTF-8 snapshots only", async () => {
  const sample = (name, contents) => {
    const data = new Blob([contents]);
    return { name, size: data.size, arrayBuffer: () => data.arrayBuffer() };
  };
  assert.deepEqual(await readSnapshot(sample("Outline.MD", "\ufeffDraft ✓")), {
    kind: "file",
    title: "Outline.MD",
    text: "Draft ✓",
  });
  for (const file of [
    sample("nested/Outline.md", "no"),
    sample("Outline.txt.exe", "no"),
    sample("Outline.txt", new Uint8Array([0xff])),
    sample("Outline.md", "a\0"),
    sample("Outline.md", "a".repeat(32769)),
    sample("Outline.txt", "ab\u202eab"),
    sample("Outline.txt", "  "),
  ])
    await assert.rejects(() => readSnapshot(file));
});

function context() {
  const providers = [
    { id: "llama", name: "On device", local: true, modes: { chat: [] } },
    { id: "ollama", name: "Ollama", local: true, modes: { chat: [] } },
    {
      id: "openai",
      name: "OpenAI",
      local: false,
      modes: { chat: ["gpt-5"] },
      effort: { "gpt-5": ["medium"] },
    },
    { id: "image", modes: { image: [] } },
  ];
  const inventory = [
    { id: "verified", kind: "chat", category: "gguf", file: "Sample.gguf" },
    { id: "adapter", kind: "chat", category: "loras", file: "Adapter.gguf" },
  ];
  return {
    provider: (id) => providers.find((p) => p.id === id),
    state: { providers, keys: [], cloud: false },
    library: () => ({ inventory }),
    knownModels: (id) => (id === "ollama" ? ["example"] : []),
  };
}

test("project defaults only select exact available engines and supported effort", () => {
  const ctx = context();
  const local = { provider: "llama", model: "verified", effort: "default" };
  assert.equal(modelChoices(ctx).length, 3);
  assert.equal(projectModelLabel(ctx, local), "On device · Sample.gguf");
  assert.equal(availableDefault(ctx, local), null);
  ctx.state.running = { status: "tested", id: "other" };
  assert.equal(availableDefault(ctx, local), null);
  ctx.state.running.id = "verified";
  assert.equal(availableDefault(ctx, local).model, "aether-local");
  const cloud = { provider: "openai", model: "gpt-5", effort: "medium" };
  assert.equal(availableDefault(ctx, cloud), null);
  ctx.state.cloud = true;
  assert.equal(availableDefault(ctx, cloud), null);
  ctx.state.keys = ["openai"];
  assert.deepEqual(availableDefault(ctx, cloud), cloud);
  assert.equal(availableDefault(ctx, { ...cloud, effort: "high" }), null);
  assert.equal(availableDefault(ctx, { ...cloud, model: "gpt-other" }), null);
  const localService = { provider: "ollama", model: "example", effort: "default" };
  assert.deepEqual(availableDefault(ctx, localService), localService);
  assert.equal(availableDefault(ctx, { ...localService, model: "other" }), null);
});

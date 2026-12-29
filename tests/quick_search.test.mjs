import assert from "node:assert/strict";
import test from "node:test";

import { displayRows, findChats, findCommands, moveSelection } from "../aether/ui/quick-search.js";

test("actions prefer exact names, prefix hits, substrings and split search terms", () => {
  const rows = [
    { title: "Open assistant" },
    { title: "Assistant actions", detail: "Window settings", keywords: "global floating" },
    { title: "Assistant" },
    { title: "Studio" },
  ];
  assert.deepEqual(findCommands(rows, "ASSISTANT"), [rows[2], rows[1], rows[0]]);
  assert.deepEqual(findCommands(rows, "  window    floating "), [rows[1]]);
  assert.deepEqual(findCommands(rows, "[a-z]"), []);
  assert.deepEqual(findCommands(rows, ""), rows);
});

test("chat search uses visible recent turns and drafts without reading attachments", () => {
  const earlier = { visiblePrompt: "Bring climbing gear", answers: [{ text: "Route alpha" }] };
  const recent = {
    visiblePrompt: "Map the other route",
    answers: [{ text: "Check the railway timetable." }],
    get prompt() {
      throw Error("Do not read raw attachments");
    },
  };
  const current = { name: "Weekend", turns: [earlier, recent] };
  const parked = { name: "Draft", draft: { text: "Reserve seats" }, turns: [] };
  const chats = [current, parked];
  assert.deepEqual(findChats(chats, current, "Morning fog", ""), []);
  assert.equal(findChats(chats, current, "", "route")[0].turn, recent);
  assert.equal(findChats(chats, current, "", "RAILWAY")[0].turn, recent);
  assert.equal(findChats(chats, current, "", "climbing")[0].turn, earlier);
  assert.equal(findChats(chats, current, "", "Seats")[0].chat, parked);
  assert.equal(findChats(chats, current, "Morning fog", "fog")[0].chat, current);
  assert.equal(findChats(chats, null, "Morning fog", "fog")[0].chat, null);
});

test("rewritten first drafts match only the current text, even with a stale cached title", () => {
  const chat = { name: "Draft · Old contents", turns: [] };
  const revised = "Revised sentence";
  assert.deepEqual(findChats([chat], chat, revised, "old"), []);
  assert.deepEqual(findChats([chat], chat, "", "contents"), []);
  assert.equal(findChats([chat], chat, revised, "revised")[0].title, "Draft · " + revised);
  chat.draft = { text: revised };
  assert.deepEqual(findChats([chat], null, "", "old"), []);
  assert.equal(findChats([chat], null, "", "sentence")[0].title, "Draft · " + revised);
  chat.draft = {
    text: "",
    attachment: {
      name: "first.txt",
      get text() {
        throw Error("Never search attachment contents");
      },
    },
  };
  assert.equal(findChats([chat], null, "", "first.txt")[0].title, "Draft · first.txt");
  assert.deepEqual(findChats([chat], chat, "", "first.txt", "second.txt"), []);
  assert.equal(findChats([chat], chat, "", "second.txt", "second.txt")[0].title, "Draft · second.txt");
});

test("search result labels are bounded plain strings and only carry the given opener", () => {
  const open = () => {};
  const row = { title: "Title\u202e", detail: "  First\nsecond", open, private: "excluded" };
  assert.deepEqual(displayRows("Projects", [row, {}, null, { title: "No callback" }]), [
    { title: "Title", detail: "First second", group: "Projects", open },
  ]);
  assert.equal(displayRows("Local", Array(50).fill(row)).length, 12);
  assert.equal(displayRows("Local", [{ ...row, title: "x".repeat(500) }])[0].title.length, 180);
});

test("keyboard selection wraps, jumps to endpoints and tolerates empty searches", () => {
  assert.equal(moveSelection("ArrowUp", 0, 3), 2);
  assert.equal(moveSelection("ArrowDown", 2, 3), 0);
  assert.equal(moveSelection("Home", 2, 3), 0);
  assert.equal(moveSelection("End", 0, 3), 2);
  assert.equal(moveSelection("ArrowDown", 0, 0), -1);
});

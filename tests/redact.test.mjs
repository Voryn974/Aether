import assert from "node:assert/strict";
import test from "node:test";
import { suggestRedactions } from "../aether/ui/redact.js";

test("the local preview is explicit and deterministic", () => {
  const original =
    "Contact name+label@example.test or +1 (202) 555-0116. ID 123-45-6789. Card 0000 0000 0000 0000.";
  const proposed = suggestRedactions(original);
  assert.deepEqual(proposed.counts, { Email: 1, Phone: 1, ID: 1, "Card number": 1 });
  assert.equal(proposed.text, "Contact [Email] or [Phone]. ID [ID]. Card [Card number].");
  assert.equal(suggestRedactions(proposed.text).text, proposed.text);
  assert.match(original, /@example.test/);
});

test("credentials are masked in ordinary and quoted fields", () => {
  const json = JSON.stringify({
    password: "fake \u0022quoted\u0022 text",
    user: "test@example.test",
    api_key: "synthetic",
  });
  const result = suggestRedactions(json);
  assert.deepEqual(JSON.parse(result.text), {
    password: "[Credential]",
    user: "[Email]",
    api_key: "[Credential]",
  });
  const review = suggestRedactions(
    "Authorization: Bearer simulated-token\nsecret=fictional\nfrom 192.0.2.8",
  );
  assert.deepEqual(review.counts, { Credential: 2, "IP address": 1 });
  assert.ok(!review.text.includes("fictional"));
});

test("plaintext prose and dates are preserved", () => {
  const sample = "Basic settings at 2026-12-29 05:58 UTC. Protein 54 g. <script>hello</script>";
  assert.deepEqual(suggestRedactions(sample), { text: sample, counts: {} });
  assert.equal(suggestRedactions("202.555.0116.").text, "[Phone].");
});

test("long and malformed input is bounded", () => {
  for (const token of ["a", "1", "a-", ".", "password=", '\\"']) {
    const input = token.repeat(Math.floor(32768 / token.length));
    assert.equal(typeof suggestRedactions(input).text, "string");
  }
  assert.throws(() => suggestRedactions("a".repeat(32769)));
  assert.throws(() => suggestRedactions(null));
});

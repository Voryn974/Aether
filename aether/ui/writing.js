import { makeEffort } from "./effort.js";
import { promptLimit } from "./chat-limits.js";
// A single-use, context-free writing request shared by Inbox and Obsidian.
// Prompts are ordinary text. There are no model actions or implicit attachments.
import {
  $,
  make,
  box,
  stack,
  para,
  field,
  btn,
  select,
  editArea,
  modal,
  closeModal,
  hint,
  toast,
  problem,
  commitButton,
} from "./kit.js";
import { getMembers, approveMembers, createRun } from "./members.js";

export function initWriting(ctx) {
  let lastKey = "",
    pending = null,
    version = 0;
  function clearSession() {
    version++;
    pending?.stop(true);
    pending = null;
    lastKey = "";
  }
  async function ask({ title, prompt, finish, valid, changed }) {
    if (pending) return toast("Wait for the current request or stop it first.");
    const mine = ++version;
    const current = () => version === mine && valid();
    const editor = editArea(
      prompt,
      "Review and shorten the request…",
      Math.max(32768, prompt.length),
      11,
    );
    editor.id = "write-exact";
    const picker = box("stack");
    const details = hint("");
    const button = btn("Generate", "sparkle", submit, "primary");
    button.id = "write-go";
    button.disabled = true;
    const effort = makeEffort(ctx, {});
    effort.root.hidden = true;
    const preview = make("pre");
    const combined = make(
      "details",
      "",
      make("summary", "", "Preview with custom instructions"),
      preview,
    );
    const body = stack(
      picker,
      effort.root,
      field("Message and context", editor),
      combined,
      details,
      hint(
        "Review private details and remove anything the model should not see. Nothing is sent to your contacts.",
      ),
    );
    function present() {
      if (current()) modal(title, body, [btn("Cancel", null, closeModal), button], "wide");
    }
    let choice,
      members = [];
    const target = () => members.find((m) => m.key === choice?.value);
    function update() {
      const selected = target();
      const max = promptLimit(selected);
      preview.textContent = ctx.prepare(editor.value, "chat", !selected?.local);
      combined.hidden = preview.textContent === editor.value.trim();
      const over = preview.textContent.length > max;
      button.disabled = !selected || !editor.value.trim() || over;
      details.classList.toggle("warn", over);
      const part =
        preview.textContent.length.toLocaleString() + " / " + max.toLocaleString() + " characters";
      details.textContent =
        part +
        (over
          ? " · Shorten the text first."
          : selected?.local
            ? " · Local model"
            : selected
              ? " · Cloud approval required"
              : "");
      button.firstChild?.nextSibling &&
        (button.lastChild.textContent =
          selected && !selected.local ? "Review cloud request" : "Generate");
    }
    editor.oninput = update;
    let rev = 0;
    async function populate() {
      const id = ++rev;
      button.disabled = true;
      picker.replaceChildren(hint("Checking available chat models…"));
      const results = await getMembers(ctx, true);
      if (id !== rev || !current() || !picker.isConnected) return;
      members = results.filter((m) => m.ready);
      const previous = members.find((m) => m.key === lastKey);
      const preferred =
        previous ||
        members.find((m) => m.id && m.id === ctx.state.running?.id) ||
        members.find((m) => m.local);
      choice = select(
        [
          ["", "Choose a model"],
          ...members.map((m) => [m.key, (m.local ? "Local · " : "Cloud · ") + m.title]),
        ],
        preferred?.key || "",
      );
      choice.id = "write-model";
      choice.onchange = () => {
        const m = target();
        effort.set(m?.provider, m?.model);
        effort.root.hidden = !m || m.local;
        update();
      };
      const scan = (providerId) =>
        commitButton(
          "Scan " + ctx.provider(providerId).name,
          "refresh",
          async () => {
            const found = await ctx.scan(providerId);
            if (!current() || !picker.isConnected) return;
            await populate();
            if (!found.length) toast("No loaded models were found.");
          },
          "subtle",
        );
      const tools = box(
        "row wrap writing-actions",
        scan("ollama"),
        scan("lmstudio"),
        btn("Model library", "cube", () => ctx.go("library"), "subtle"),
        btn("Privacy & keys", "shield", () => ctx.go("privacy"), "subtle"),
      );
      picker.replaceChildren(field("Write with", choice), tools);
      if (!members.length)
        picker.append(
          para("Add a downloaded chat model, scan a local engine or connect an AI provider."),
        );
      choice.onchange();
    }
    async function submit() {
      const model = target(),
        text = editor.value.trim();
      if (!model || !text || button.disabled) return;
      button.disabled = true;
      try {
        const request = await approveMembers(
          ctx,
          [{ ...model, effort: effort.value() }],
          text,
          "auto",
          current,
        );
        if (!current()) return;
        if (!request || request.remove) {
          if (ctx.active() === ctx.root.id && !$("dialog").open) present();
          return;
        }
        // Cloud review closes before native approval returns. A newer dialog may now be open.
        if (body.isConnected) closeModal();
        lastKey = model.key;
        const run = createRun(ctx);
        pending = run;
        changed?.();
        await run.execute(request, (_, answer) => {
          if (!current() || run.stopped) return;
          if (answer.error || !answer.text) return toast(answer.error || "No text returned.");
          finish(answer.text, model.title, answer.truncated === true);
        });
      } catch (e) {
        if (current()) problem(e);
      } finally {
        if (mine === version) {
          pending = null;
          update();
          changed?.();
        }
      }
    }
    present();
    await populate();
  }
  return {
    ask,
    clearSession,
    get busy() {
      return !!pending;
    },
    stop() {
      pending?.stop();
    },
  };
}

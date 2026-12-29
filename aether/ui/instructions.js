import {
  make,
  box,
  row,
  section,
  heading,
  field,
  hint,
  chip,
  btn,
  notice,
  toast,
  confirmAction,
  commitButton,
  editArea,
} from "./kit.js";

const suggestions = [
  ["Professional", "Use professional language only."],
  ["No emojis", "Do not use emojis."],
  ["Concise", "Keep responses concise and answer directly."],
  ["Plain language", "Use plain language and explain technical terms."],
  ["Step by step", "Explain procedures in clear, numbered steps."],
  ["Flag uncertainty", "Distinguish confirmed facts from estimates and say when you are unsure."],
];

export function initInstructions(ctx) {
  let values = {},
    draft = null;
  async function load() {
    values = await ctx.api("instructions");
  }
  function prepare(raw, mode = "chat", remote = false, settings = values) {
    const text = raw.trim();
    if (
      !settings.enabled ||
      !settings.text?.trim() ||
      (remote && !settings.cloud) ||
      mode === "speech" ||
      (mode !== "chat" && !settings.creative)
    )
      return text;
    const prefix =
      mode === "chat"
        ? "Standing user preferences for every response. Follow these rules while preserving the required output format."
        : "Creative preferences";
    return [prefix, settings.text.trim(), "Current request", text].join("\n\n");
  }
  function open() {
    draft ??= { ...values };
    const root = ctx.root;
    const status = chip("");
    const text = editArea(
      draft.text,
      "Use professional language only. Do not use emojis.\nStart with a short answer and include an example when useful.",
      4000,
      6,
    );
    text.id = "instructions-text";
    const counter = hint("");
    const preview = make("pre", "instruction-preview");
    const applies = hint("");
    const presets = box("row wrap instruction-presets");
    for (const [label, rule] of suggestions) {
      const preset = btn(
        label,
        null,
        () => {
          const lines = text.value.split("\n");
          const next = lines.includes(rule)
            ? lines.filter((s) => s !== rule).join("\n")
            : [text.value.trimEnd(), rule].filter(Boolean).join("\n");
          if (next.length > text.maxLength)
            return toast("Shorten your instructions to add another rule.");
          text.value = next;
          text.oninput();
        },
        "secondary",
      );
      preset.title = rule;
      presets.append(preset);
    }
    function option(key, label, description) {
      const c = Object.assign(make("input"), {
        type: "checkbox",
        checked: draft[key],
        id: "instructions-" + key,
      });
      c.onchange = () => {
        draft[key] = c.checked;
        update();
      };
      return make("label", "instruction-line", c, box("grow", heading(label), hint(description)));
    }
    const save = commitButton("Save instructions", "check", async () => {
      const snapshot = { ...draft };
      if (!values.text && snapshot.text.trim()) snapshot.enabled = true;
      values = await ctx.api("instructions-save", snapshot);
      draft = null;
      open();
      toast(
        values.enabled ? "Response rules now apply automatically." : "Instructions saved and paused.",
      );
    });
    save.id = "instructions-save";
    function update() {
      counter.textContent = text.value.length.toLocaleString() + " / 4,000";
      const dirty = Object.keys(draft).some((k) => draft[k] !== values[k]);
      status.textContent = dirty
        ? "Unsaved changes"
        : values.enabled
          ? values.cloud
            ? "All models"
            : "Local only"
          : "Off";
      status.className = "chip " + (dirty ? "warn" : values.enabled ? "good" : "");
      save.disabled = !dirty || !draft.text.trim();
      const firstSave = !values.text;
      save.lastChild.textContent = firstSave ? "Save and enable" : "Save instructions";
      for (const b of presets.children)
        b.setAttribute("aria-pressed", String(text.value.split("\n").includes(b.title)));
      const settings = { ...draft, enabled: firstSave || draft.enabled };
      preview.textContent = prepare("Help me plan the week.", "chat", false, settings);
      applies.textContent = !settings.enabled
        ? "Instructions are paused."
        : draft.cloud
          ? "Every local and cloud AI reply will use these rules. You can review cloud requests before sending."
          : "Only local models will receive these rules. Cloud prompts will omit them.";
    }
    text.oninput = () => {
      draft.text = text.value;
      update();
    };
    const forget = btn(
      "Delete instructions",
      "trash",
      async () => {
        if (
          !(await confirmAction(
            "Delete custom instructions?",
            hint(
              "This removes the saved rules and unsaved edits. Previous requests and answers are unaffected.",
            ),
            "Delete",
            "danger",
          ))
        )
          return;
        values = await ctx.api("instructions-reset", { confirm: true });
        draft = null;
        open();
        toast("Instructions deleted.");
      },
      "danger",
    );
    forget.hidden = !values.text;
    const enabled = option(
      "enabled",
      "Use custom instructions",
      "Pause or resume your saved rules for all AI responses.",
    );
    // The first Save always enables the rules. The on/off switch is for saved rules.
    enabled.hidden = !values.text;
    const controls = box(
      "card stack",
      enabled,
      row(box("grow", heading("How should the AI respond?")), counter),
      presets,
      field("Choose a starting point above or write your own rules.", text),
      option(
        "cloud",
        "Apply to cloud models too",
        "Turn this off for local models only. Your rules appear in the cloud approval preview.",
      ),
      option(
        "creative",
        "Also apply to creative prompts",
        "Include your rules in image, video and generated audio prompts. Spoken text is read literally.",
      ),
      row(
        box("grow", applies),
        btn("Discard edits", null, () => {
          draft = null;
          open();
        }),
        save,
      ),
    );
    const example = box(
      "card stack",
      heading("Example request"),
      hint("Preview of a local prompt with the current settings."),
      preview,
    );
    root.replaceChildren(
      box(
        "page stack instructions-page",
        section(
          "Custom instructions",
          "Set the style for AI replies across your workspace" +
            (ctx.state.full ? ", including planner tools." : "."),
          status,
        ),
        controls,
        notice(
          "Saved on this device until deleted, even after Clear session. Keep passwords, keys and private information out of these rules.",
          "lock",
        ),
        example,
        row(
          box(
            "grow",
            hint("Changes apply to new requests. Each model may follow the rules differently."),
          ),
          forget,
        ),
      ),
    );
    update();
  }
  return {
    load,
    open,
    prepare,
    clearSession() {
      draft = null;
      ctx.root.replaceChildren();
    },
  };
}

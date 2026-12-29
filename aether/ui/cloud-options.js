import {
  make,
  box,
  row,
  stack,
  field,
  hint,
  input,
  select,
  toast,
  confirmAction,
  commitButton,
} from "./kit.js";

export function cloudOptions(ctx, provider, redraw) {
  const name = provider.name,
    id = provider.id;
  const model = Object.assign(input("Exact chat model ID"), { maxLength: 128, id: "cloud-id-" + id });
  const list = select(provider.modes.chat);
  list.setAttribute("aria-label", name + " registered models");
  const update = async (action, body) => {
    await ctx.api(action, { provider: id, ...body });
    await redraw();
    const panel = document.getElementById("cloud-options-" + id);
    if (panel) panel.open = true;
  };
  const add = commitButton(
    "Add model",
    "plus",
    async () => {
      if (!model.value.trim()) return toast("Enter the exact API model ID.");
      await update("cloud-model-add", { model: model.value.trim() });
      toast("Model added for this session. The provider checks access at request time.");
    },
    "secondary",
  );
  const refresh = commitButton(
    "Refresh from provider",
    "refresh",
    async () => {
      const ok = await confirmAction(
        "List available models?",
        hint(
          "Use your session key for a read-only request to " +
            name +
            ". No prompts, messages or instructions are included.",
        ),
        "Refresh list",
      );
      if (!ok) return;
      const control = {};
      const result = await ctx.job("cloud-model-list", { provider: id, confirm: id }, control);
      if (ctx.active() !== "privacy") return;
      await redraw();
      const panel = document.getElementById("cloud-options-" + id);
      if (panel) panel.open = true;
      toast("Provider returned " + result.found + " candidate chat models.");
    },
    "secondary",
  );
  const reset = commitButton(
    "Restore defaults",
    "undo",
    () => update("cloud-model-reset", {}),
    "subtle",
  );
  const panel = make(
    "details",
    "cloud-models",
    make("summary", "", name + " chat models · " + provider.modes.chat.length),
    stack(
      row(list, reset),
      box("row wrap", refresh),
      row(box("grow", field("Add by API model ID", model)), add),
      hint(
        "Available in every chat model selector for this session. Built-in IDs are suggestions. Availability, reasoning support and prices depend on your provider account.",
      ),
    ),
  );
  panel.id = "cloud-options-" + id;
  return panel;
}

import {
  make,
  box,
  row,
  stack,
  field,
  hint,
  input,
  select,
  options,
  toast,
  confirmAction,
} from "./kit.js";
import { permissionButton } from "./privacy.js";

export function cloudOptions(ctx, { name, id }) {
  const model = Object.assign(input("Exact chat model ID"), { maxLength: 128, id: "cloud-id-" + id });
  const list = select([]);
  list.setAttribute("aria-label", name + " registered models");
  const title = make("summary");
  function refreshList() {
    const models = ctx.provider(id).modes.chat;
    options(list, models, list.value);
    title.textContent = name + " chat models · " + models.length;
  }
  const update = async (action, body) => {
    try {
      await ctx.api(action, { provider: id, ...body });
    } finally {
      await ctx.refresh();
      if (panel.isConnected) refreshList();
    }
  };
  const add = permissionButton(
    "Add model",
    async () => {
      const value = model.value.trim();
      if (!value) return toast("Enter the exact API model ID.");
      await update("cloud-model-add", { model: value });
      if (!panel.isConnected) return;
      if (model.value.trim() === value) model.value = "";
      toast("Model added for this session. The provider checks access at request time.");
    },
    "secondary",
    "plus",
  );
  const refresh = permissionButton(
    "Refresh from provider",
    async () => {
      const ok = await confirmAction(
        "List available models?",
        box(
          "permission-review",
          hint(
            "Use your session key for a read-only request to " +
              name +
              ". No prompts, messages or instructions are included.",
          ),
        ),
        "Refresh list",
      );
      if (!ok || !panel.isConnected || !ctx.state.cloud || !ctx.state.keys.includes(id)) return;
      const control = {};
      const result = await ctx.job("cloud-model-list", { provider: id, confirm: id }, control);
      await ctx.refresh();
      if (!panel.isConnected) return;
      refreshList();
      toast("Provider returned " + result.found + " candidate chat models.");
    },
    "secondary",
    "refresh",
  );
  const reset = permissionButton(
    "Restore defaults",
    () => update("cloud-model-reset", {}),
    "subtle",
    "undo",
  );
  const panel = make(
    "details",
    "cloud-models",
    title,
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
  refreshList();
  return { panel, refreshList };
}

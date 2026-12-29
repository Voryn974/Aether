import { $, box, btn, heading, hint, input, make, row, stack, tool } from "./kit.js";
import { palette, starters } from "./theme-model.js";

const format = "aether-theme-v1";
const nameRule = /^[\p{L}\p{N}_ .'()-]{1,32}$/u;

function thumbnail(settings) {
  const { effective } = palette(settings);
  const preview = box("theme-sample", box("sample-bar"), box("sample-pane"), box("sample-accent"));
  preview.style.setProperty("--sample-bg", effective.canvasColor);
  preview.style.setProperty("--sample-bar", effective.sidebarColor);
  preview.style.setProperty("--sample-card", effective.panelColor);
  preview.style.setProperty("--sample-accent", effective.accent);
  preview.dataset.sample = settings.background;
  preview.setAttribute("aria-hidden", "true");
  return preview;
}

export function initPresets(ctx) {
  const cards = box("theme-cards");
  const list = stack();
  const label = input("Name this theme");
  label.id = "theme-name";
  label.maxLength = 32;
  label.setAttribute("aria-label", "New theme name");
  const status = hint();
  status.id = "theme-status";
  status.setAttribute("role", "status");
  document.querySelector("#appearance .look-actions").before(status);
  const message = (text) => {
    status.textContent = text;
    status.hidden = !text;
  };
  function use(settings) {
    // A style never contains a file. The current image remains available to
    // reselect during this edit, until a different wallpaper is saved.
    ctx.edit(settings);
  }
  const add = btn(
    "Add",
    "plus",
    () => {
      const name = label.value.trim();
      const { presets } = ctx.current();
      if (!nameRule.test(name))
        return message("Use up to 32 letters, numbers, spaces or simple punctuation.");
      if (presets.some((p) => p.name.toLowerCase() === name.toLowerCase()))
        return message("That name is in use. Choose a different one or replace the saved theme.");
      if (presets.length >= 8) return message("Remove a theme to make room for another.");
      ctx.edit({ presets: [...presets, { name, settings: ctx.snapshot() }] });
      label.value = "";
      message("Theme added. Save changes to keep it.");
    },
    "secondary",
  );
  add.id = "theme-add";
  label.onkeydown = (event) => {
    if (event.key === "Enter" && !event.isComposing) {
      event.preventDefault();
      add.click();
    }
  };

  function savedRow(preset) {
    const { name, settings } = preset;
    const load = btn(
      null,
      null,
      () => {
        use(settings);
        message("Previewing " + name + ".");
      },
      "theme-load",
    );
    load.append(thumbnail(settings), make("span", "truncate", name));
    load.title = "Preview " + name;
    const replace = tool("Replace " + name + " with current settings", "refresh", () => {
      const presets = ctx
        .current()
        .presets.map((p) => (p === preset ? { name, settings: ctx.snapshot() } : p));
      ctx.edit({ presets });
      message("Updated " + name + ". Undo restores the previous settings.");
    });
    const remove = tool("Delete " + name, "trash", () => {
      ctx.edit({ presets: ctx.current().presets.filter((p) => p !== preset) });
      message("Removed " + name + ". Undo restores the theme.");
    });
    return box("row theme-saved", load, replace, remove);
  }

  const preview = stack();
  preview.id = "theme-import-preview";
  const file = Object.assign(make("input"), {
    type: "file",
    id: "theme-file",
    accept: "application/json,.json",
    hidden: true,
  });
  const choose = btn("Import JSON", "folder", () => file.click(), "secondary");
  choose.id = "theme-import";
  let reading = 0;
  // Import and export both pass through the same native schema. Never apply
  // imported fields before validation and an explicit preview action.
  file.onchange = async () => {
    const local = file.files[0];
    file.value = "";
    if (!local) return;
    const ticket = ++reading;
    const version = ctx.revision();
    const valid = () => ticket === reading && version === ctx.revision() && ctx.current();
    preview.replaceChildren();
    try {
      if (!/\.json$/i.test(local.name) || !local.size || local.size > 4096)
        throw Error("Choose an Aether theme JSON file up to 4 KiB.");
      const text = await local.text();
      if (!valid()) return;
      const theme = await ctx.api("appearance-theme", { document: text });
      if (!valid()) return;
      const animated = theme.animation !== "none" || (theme.motion && !ctx.current().motion);
      const apply = btn(
        animated ? "Preview with motion" : "Preview theme",
        "check",
        () => {
          use(theme);
          preview.replaceChildren();
          message("Preview applied. Save changes to keep it.");
        },
        "primary",
      );
      apply.id = "theme-preview-accept";
      message("");
      preview.replaceChildren(
        row(
          thumbnail(theme),
          hint([theme.mode, theme.background, theme.font, theme.fontSize + " px"].join(" · ")),
        ),
        ...(animated
          ? [
              hint(
                theme.animation !== "none"
                  ? "This theme includes an animated background."
                  : "This theme turns on the animated assistant orb.",
              ),
            ]
          : []),
        row(
          btn("Dismiss", null, () => preview.replaceChildren(), "subtle"),
          apply,
        ),
      );
      preview.scrollIntoView({ block: "nearest" });
    } catch (error) {
      if (valid())
        message(error.name === "Error" ? error.message : "Could not read the selected theme.");
    }
  };

  const share = btn(
    "Export JSON",
    "download",
    async () => {
      const version = ctx.revision();
      share.disabled = true;
      try {
        const document = JSON.stringify({ format, ...ctx.snapshot() });
        const theme = await ctx.api("appearance-theme", { document });
        if (version !== ctx.revision() || !ctx.current()) return;
        const data = JSON.stringify({ format, ...theme }, null, 2);
        const link = make("a");
        const url = URL.createObjectURL(new Blob([data], { type: "application/json" }));
        link.href = url;
        link.download = "Aether theme.json";
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 60000);
      } catch {
        if (version === ctx.revision()) message("Could not prepare this theme for export.");
      } finally {
        share.disabled = false;
      }
    },
    "secondary",
  );
  share.id = "theme-export";

  $("look-saved").append(
    box("look-group", heading("Starting points"), cards),
    box(
      "look-group",
      heading("My themes"),
      row(label, add),
      list,
      hint("Keep up to eight themes. Save changes to store edits, including additions and deletions."),
    ),
    box(
      "look-group",
      heading("Share this look"),
      hint(
        "Saved themes and exports omit your local picture and use Plain in its place. JSON files also omit theme names and your saved collection.",
      ),
      box("row theme-transfer", choose, share),
      file,
      preview,
    ),
  );

  let lastPresets;
  function refresh(theme) {
    message("");
    if (theme.presets === lastPresets) return;
    lastPresets = theme.presets;
    list.replaceChildren(...theme.presets.map(savedRow));
    list.hidden = !theme.presets.length;
    add.disabled = theme.presets.length >= 8;
  }
  function clear() {
    reading++;
    label.value = file.value = "";
    message("");
    list.replaceChildren();
    preview.replaceChildren();
    lastPresets = undefined;
  }
  function open() {
    clear();
    cards.replaceChildren(
      ...starters.map(({ name, ...values }) => {
        const settings = { ...ctx.defaults(), ...values };
        const card = btn(
          null,
          null,
          () => {
            use({ ...settings, image: ctx.current().image, presets: ctx.current().presets });
            message("Previewing " + name + ".");
          },
          "theme-card",
        );
        card.append(thumbnail(settings), name);
        return card;
      }),
    );
  }
  return { refresh, clear, open };
}

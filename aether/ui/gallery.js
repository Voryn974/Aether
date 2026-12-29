import {
  $,
  box,
  btn,
  closeModal,
  confirmAction,
  field,
  format,
  heading,
  hint,
  input,
  make,
  modal,
  row,
  spacer,
  stack,
  toast,
  tool,
} from "./kit.js";
import { filterGallery, galleryBytes, galleryLimit, presetFor } from "./gallery-plan.js";

function title(item) {
  const kind = { image: "Image", audio: "Sound", speech: "Speech", video: "Video" }[item.mode];
  return kind + " · Take " + item.take;
}

function picture(item) {
  const img = make("img");
  img.alt = title(item);
  img.src = item.url;
  return img;
}

function label(item) {
  return item.note?.model || item.model || item.provider;
}

function caption(item) {
  const options = item.settings;
  const meta = options
    ? options.width +
      " × " +
      options.height +
      (options.edit?.finishOnly
        ? " · Finish"
        : " · Seed " + options.seed + " · " + options.steps + " steps · CFG " + options.cfg)
    : item.mime + " · " + format(item.size);
  return box("gallery-caption", make("strong", "", title(item)), hint(label(item)), hint(meta));
}

function favorite(item, changed) {
  const name = (item.favorite ? "Unfavorite " : "Favorite ") + title(item);
  const toggle = tool(name, "heart", () => {
    item.favorite = !item.favorite;
    changed();
  });
  toggle.classList.add("gallery-heart");
  toggle.setAttribute("aria-pressed", String(!!item.favorite));
  return toggle;
}

export function initGallery({ items, show, save, drop, refresh, restore, api, current }) {
  function browse(initial) {
    const search = input("Search by prompt, seed or model…");
    search.id = "gallery-search";
    search.setAttribute("aria-label", "Search gallery");
    search.maxLength = 120;
    const filter = make("select");
    filter.setAttribute("aria-label", "Media type");
    for (const [type, name] of [
      ["", "All media"],
      ["image", "Images"],
      ["video", "Video"],
      ["audio", "Sound"],
      ["speech", "Speech"],
    ])
      filter.append(new Option(name, type));
    const selected = new Set();
    if (initial) {
      selected.add(initial);
      filter.value = "image";
    }
    const count = hint();
    count.setAttribute("role", "status");
    const grid = box("gallery-grid");
    const favorites = btn(
      "Favorites",
      "heart",
      () => {
        favorites.setAttribute(
          "aria-pressed",
          String(favorites.getAttribute("aria-pressed") !== "true"),
        );
        draw();
      },
      "secondary gallery-heart",
    );
    favorites.setAttribute("aria-pressed", "false");
    const compare = btn(
      "Compare images",
      "compare",
      () => compareView([...selected], () => browse()),
      "primary",
    );
    const selection = hint();
    const clear = btn(
      "Clear selection",
      null,
      () => {
        selected.clear();
        draw();
      },
      "subtle",
    );
    const body = box(
      "gallery-area stack",
      box("row wrap gallery-search", search, filter, favorites),
      count,
      grid,
      hint(galleryLimit),
    );
    function draw() {
      const all = items();
      const shown = filterGallery(all, {
        query: search.value,
        mode: filter.value,
        favorites: favorites.getAttribute("aria-pressed") === "true",
      });
      count.textContent =
        shown.length +
        " of " +
        all.length +
        " outputs · " +
        format(galleryBytes(all)) +
        " in this session";
      compare.disabled = selected.size !== 2;
      clear.hidden = !selected.size;
      selection.textContent = selected.size + " / 2 images";
      grid.replaceChildren();
      if (!shown.length)
        grid.append(
          hint(all.length ? "No matching outputs." : "Generate an image, speech, sound or video first."),
        );
      for (const item of shown) {
        const view = btn(
          title(item),
          null,
          () => {
            closeModal();
            show(item);
          },
          "gallery-open",
        );
        view.prepend(item.mode === "image" ? picture(item) : box("gallery-media", item.mime));
        const thumb = box("gallery-cell stack", view, hint(label(item)));
        if (item.mode === "image") {
          const check = input("", "", "checkbox");
          check.checked = selected.has(item);
          check.disabled = !check.checked && selected.size === 2;
          check.setAttribute("aria-label", "Compare " + title(item));
          check.onchange = () => {
            if (check.checked) selected.add(item);
            else selected.delete(item);
            draw();
            grid
              .querySelector('[aria-label="' + check.getAttribute("aria-label") + '"]')
              ?.focus({ preventScroll: true });
          };
          thumb.append(make("label", "gallery-check", check, "Compare"));
        }
        const remove = tool("Discard " + title(item), "trash", async () => {
          const ok = await confirmAction(
            "Discard this output?",
            stack(
              caption(item),
              hint("This removes it from the session. Files you already saved stay on disk."),
            ),
            "Discard",
            "danger",
          );
          if (!current() || $("dialog").open) return;
          if (ok) {
            selected.delete(item);
            drop(item);
          }
          present();
        });
        thumb.append(
          row(
            favorite(item, () => {
              refresh();
              draw();
            }),
            spacer(),
            tool("Save " + title(item), "download", () => save(item)),
            remove,
          ),
        );
        grid.append(thumb);
      }
    }
    search.oninput = filter.onchange = draw;
    function present() {
      modal("Session gallery", body, [selection, clear, spacer(), compare], "wide studio-library");
      draw();
      search.focus();
    }
    present();
  }

  function compareView(pair, back) {
    if (pair.length !== 2 || pair.some((item) => item.mode !== "image" || !items().includes(item)))
      return;
    const stage = box("gallery-stage");
    const info = box("gallery-pair");
    const slider = input("", "", "range");
    slider.min = 0;
    slider.max = 100;
    slider.value = 50;
    slider.setAttribute("aria-label", "Reveal first image");
    const reading = make("span");
    const controls = box("row gallery-divider", slider, reading);
    let split = false;
    const toggle = btn("Wipe", "compare", () => {
      split = !split;
      draw();
    });
    const swap = btn(
      "Swap sides",
      "refresh",
      () => {
        pair.reverse();
        draw();
      },
      "subtle",
    );
    slider.oninput = () => {
      stage.style.setProperty("--reveal", slider.value + "%");
      reading.textContent = slider.value + "%";
    };
    function draw() {
      stage.classList.toggle("wipe", split);
      stage.replaceChildren(...pair.map(picture));
      controls.hidden = !split;
      toggle.lastChild.textContent = split ? "Side by side" : "Wipe";
      info.replaceChildren(
        ...pair.map((item) =>
          stack(
            caption(item),
            make(
              "details",
              "gallery-text",
              make("summary", "", "Prompt and controls"),
              make("pre", "", item.raw || "Finish image"),
              ...(item.note?.labels || []).map((line) => hint(line)),
            ),
            row(
              favorite(item, () => {
                refresh();
                draw();
              }),
              btn("Save as…", "download", () => save(item), "subtle"),
              btn(
                "Open",
                null,
                () => {
                  closeModal();
                  show(item);
                },
                "subtle",
              ),
            ),
          ),
        ),
      );
      slider.oninput();
    }
    modal(
      "Compare images",
      box("gallery-area stack", stage, controls, info),
      [btn("Gallery", "back", back, "subtle"), spacer(), swap, toggle],
      "wide studio-library",
    );
    draw();
  }

  async function presets(item = null) {
    const host = stack(hint("Reading your local image presets…"));
    const visible = () => current() && host.isConnected && $("dialog").open;
    modal(item ? "Save image preset" : "Image presets", host);
    let data;
    try {
      data = await api("image-presets");
    } catch (error) {
      if (visible()) host.replaceChildren(hint(error.message));
      return;
    }
    if (!visible()) return;
    const where = hint(
      data.protected
        ? "Saved in this protected profile. Backups include these presets."
        : "Available this session. Use a protected profile to keep presets after closing.",
    );
    const info = hint(
      "Includes the checkpoint, seed, sampler and available LoRAs and VAE. Images, guide controls, workflows and device settings stay out.",
    );
    const cancel = btn("Cancel", null, closeModal);
    const change = async (command) => {
      if (!visible() || host.inert) return;
      host.inert = true;
      const buttons = [...$("dialogactions").querySelectorAll("button:not(:disabled)")];
      buttons.forEach((button) => (button.disabled = true));
      try {
        const next = await api("image-preset-change", {
          ...command,
          confirm: true,
          revision: data.revision,
        });
        if (visible()) {
          data = next;
          closeModal();
          toast(command.save ? "Image preset saved." : "Image preset removed.");
        }
      } catch (error) {
        if (visible()) {
          const status = $("dialog-status");
          status.hidden = false;
          status.textContent = error.message;
        }
      } finally {
        host.inert = false;
        buttons.forEach((button) => (button.disabled = false));
      }
    };
    if (item) {
      const name = input("For example, Ink study");
      name.id = "preset-name";
      name.maxLength = 64;
      const text = input("", "", "checkbox");
      text.id = "preset-text";
      const saveBtn = btn(
        "Save preset",
        "check",
        () => change({ save: presetFor(item, name.value, text.checked) }),
        "primary",
      );
      const preview = make(
        "pre",
        "gallery-text",
        item.raw,
        item.settings.negative ? "\n\nNegative prompt\n" + item.settings.negative : "",
      );
      preview.hidden = true;
      text.onchange = () => {
        preview.hidden = !text.checked;
      };
      name.oninput = () => {
        saveBtn.disabled = !name.value.trim() || data.items.length >= 16;
      };
      name.oninput();
      host.replaceChildren(
        caption(item),
        field("Preset name", name),
        make("label", "gallery-check", text, "Include prompt and negative prompt"),
        preview,
        info,
        where,
        hint(
          data.items.length >= 16
            ? "Remove an existing preset first."
            : data.items.length + " / 16 presets",
        ),
      );
      modal("Save image preset", host, [cancel, saveBtn]);
      name.focus();
      return;
    }
    const list = box("preset-list stack");
    if (!data.items.length)
      list.append(
        hint(
          "Render a local image using the starter controls, then choose Save preset beneath its preview.",
        ),
      );
    for (const entry of data.items) {
      const opts = entry.settings;
      const local =
        entry.provider === "comfy"
          ? "ComfyUI · " + (entry.comfyDesktop ? "8000" : "8188")
          : "On this device";
      const apply = btn("Apply", "sliders", async () => {
        if (!visible()) return;
        closeModal();
        await restore({ ...entry, preset: true }, false);
      });
      const remove = tool("Delete preset " + entry.name, "trash", () => {
        if (!visible()) return;
        host.replaceChildren(
          heading("Remove " + entry.name + "?"),
          hint("This removes the saved settings. It leaves all your existing images and files alone."),
        );
        modal("Delete preset", host, [
          btn("Back", "back", () => presets()),
          btn("Delete", "trash", () => change({ remove: entry.name }), "danger"),
        ]);
      });
      const controls = make(
        "details",
        "gallery-text",
        make(
          "summary",
          "",
          opts.width +
            " × " +
            opts.height +
            " · " +
            opts.steps +
            " steps · " +
            (opts.loras?.length || 0) +
            " LoRAs",
        ),
        hint("Checkpoint · " + entry.model),
        hint("Seed " + opts.seed + " · CFG " + opts.cfg),
        entry.raw !== null
          ? make("pre", "", entry.raw, opts.negative ? "\nNegative prompt\n" + opts.negative : "")
          : hint("Your current prompt stays in place."),
      );
      list.append(
        box(
          "preset-item stack",
          row(box("grow", heading(entry.name), hint(local)), apply, remove),
          controls,
        ),
      );
    }
    host.replaceChildren(where, list, info);
    modal("Image presets", host);
  }

  function tools(image) {
    const top = box("row wrap gallery-tools");
    if (items().length)
      top.append(btn("Gallery (" + items().length + ")", "stack", () => browse(), "subtle"));
    if (image) top.append(btn("Presets", "sliders", () => presets(), "subtle"));
    return top.children.length ? top : null;
  }
  function actions(item) {
    const buttons = [favorite(item, refresh)];
    if (item.mode === "image" && items().filter((r) => r.mode === "image").length > 1)
      buttons.push(btn("Compare", "compare", () => browse(item), "subtle"));
    if (item.settings && !item.settings.edit?.finishOnly)
      buttons.push(btn("Save preset", "stack", () => presets(item), "subtle"));
    return buttons;
  }
  return { tools, actions };
}

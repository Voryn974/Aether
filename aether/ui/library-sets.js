import {
  box,
  chip,
  commitButton,
  confirmAction,
  field,
  format,
  heading,
  hint,
  input,
  make,
  notice,
  para,
  row,
  select,
  spacer,
  stack,
  toast,
  tool,
} from "./kit.js";
import { filePath, fileSets, resolveOffers, setStatus } from "./file-sets.js";

export function setupPanel(set, extras, library, ctx) {
  const hardware = library.hardware;
  const status = setStatus(set, library.inventory, extras);
  const picker = select(
    fileSets.map((item) => [item.id, item.name]),
    set.id,
  );
  picker.name = "fileSet";
  picker.onchange = () => ctx.selectSet(picker.value);
  picker.disabled = ctx.busy;
  const list = box("stack setup-list");
  const files = status.rows;
  const setType = set.mode === "audio" ? "Sound" : set.mode === "video" ? "Video" : "Image";
  const source = set.comfy || !hardware.sd_cli ? "ComfyUI" : "On-device or ComfyUI";
  const result = box(
    "stack model-setup",
    box(
      "card stack",
      row(heading("Choose a starter"), spacer(), chip(setType), chip(source)),
      field("Model and supporting files", picker),
      para(set.note),
    ),
    row(
      heading("Files"),
      spacer(),
      chip(
        status.ready + " / " + status.required + " required installed",
        status.ready === status.required ? "good" : "",
      ),
    ),
    list,
  );
  for (const part of files) {
    const folder = filePath(hardware, part.category);
    const saved = part.installed;
    const file = saved?.local_name || part.file.split("/").pop();
    const path = saved?.path || folder;
    const name = heading(part.role);
    const controls = box("row wrap");
    if (part.optional) {
      const check = input("", "", "checkbox");
      check.checked = part.selected;
      check.disabled = ctx.busy;
      check.onchange = () => {
        if (check.checked) extras.add(part.file);
        else extras.delete(part.file);
        ctx.redraw();
      };
      controls.append(make("label", "row setup-choice", check, name, hint("Optional")));
    } else controls.append(name);
    controls.append(
      spacer(),
      hint(format(saved?.size || part.size)),
      saved ? chip("Installed", "good") : chip(part.selected ? "Needed" : "Skipped"),
    );
    list.append(
      box(
        "card stack setup-file",
        controls,
        box(
          "row",
          box("grow", make("code", "", part.category + "/" + file), hint(part.repo)),
          tool(
            saved ? "Copy path for " + part.role : "Copy destination folder for " + part.role,
            "copy",
            () => ctx.copy(path),
          ),
        ),
        saved ? null : hint("Saved in " + folder),
      ),
    );
  }
  const pending = status.missing.length;
  const next = pending
    ? commitButton("Review downloads", "download", () => ctx.review(status.missing))
    : commitButton("Use in studio", "shapes", () =>
        ctx.use(files.filter((part) => part.selected).map((part) => part.installed)),
      );
  next.disabled = ctx.busy || (pending > 0 && ctx.locked);
  result.append(
    box(
      "card stack",
      box(
        "row wrap",
        box(
          "grow",
          heading(pending ? "About " + format(status.remaining) + " to download" : "Files ready"),
          hint(
            pending
              ? "Check current sizes, fit and licenses before downloading."
              : "Review the selected files in Studio before generating.",
          ),
        ),
        next,
      ),
      pending && ctx.locked
        ? notice("Downloads are locked for this session. Restart normally to download models.", "lock")
        : null,
      pending && hardware.disk < status.remaining + 268435456
        ? notice(
            "These files may exceed the available disk space. Free space or choose a smaller starter.",
            "chip",
          )
        : null,
      source === "ComfyUI"
        ? hint(
            "Share Aether’s model folders with ComfyUI, then select the service in Studio. See Tips for the setup steps.",
          )
        : null,
    ),
  );
  return result;
}

// Only lookup calls run before the exact files, hashes and destinations have
// been reviewed. Downloads share one stop control and have no silent retries.
export async function installFiles(missing, ctx, control) {
  const repos = [...new Set(missing.map((item) => item.repo))];
  const active = () => !control.stop && ctx.live() && !ctx.state.locked;
  const accepted = await confirmAction(
    "Check files on Hugging Face?",
    stack(
      para(
        "Request file details from these public repositories. Hardware information stays on this device.",
      ),
      ...repos.map((repo) => make("code", "", repo)),
      hint(
        ctx.state.downloads
          ? "You’ll review the exact files before download."
          : "This enables model downloads for this session. You’ll review the exact files next.",
      ),
    ),
    ctx.state.downloads ? "Check files" : "Enable & check",
  );
  if (!accepted || !active() || !ctx.visible()) return;
  if (!ctx.state.downloads) await ctx.enable();
  const offers = [];
  const collect = async (action, body, index, total) => {
    control.id = null;
    const prefix =
      (action === "lookup" ? "Repository " : "File ") + (index + 1) + " of " + total + " · ";
    const report = ({ message, progress }) =>
      control.update?.({
        message: prefix + message,
        progress: (index + (progress || 0)) / total,
      });
    report({ message: "Starting…" });
    return ctx.job(action, body, control, report);
  };
  for (const [index, repo] of repos.entries()) {
    if (!active() || !ctx.visible() || !ctx.state.downloads) return;
    const answer = await collect("lookup", { repo }, index, repos.length);
    offers.push(...answer.files);
  }
  if (!active() || !ctx.visible() || !ctx.state.downloads) return;
  const files = resolveOffers(missing, offers);
  if (!files.length) return toast("All selected files are already installed.");
  const bytes = files.reduce((size, item) => size + item.size, 0);
  if (ctx.hardware.disk < bytes + 268435456)
    throw Error("Free enough space for " + format(bytes) + " plus a 256 MiB reserve.");
  const details = files.map((item) =>
    box(
      "card stack setup-review",
      heading(item.file),
      hint(item.repo + " · " + format(item.size)),
      row(ctx.fitTag(item), hint(item.fit.reason)),
      hint("License · " + item.license),
      make("code", "", "https://huggingface.co/" + item.repo + "/tree/" + item.revision),
      hint("Destination"),
      make("code", "", filePath(ctx.hardware, item.category, item.local_name)),
      ctx.details(item),
    ),
  );
  const confirm = await confirmAction(
    "Download selected files?",
    stack(
      para("Confirm the publisher, license and destination for each file."),
      ...details,
      notice(
        "Each file is verified separately. Checksums confirm the file matches its publisher. Only use publishers you trust. Stopping keeps finished files.",
        "shield",
      ),
    ),
    "Download " + format(bytes),
  );
  if (!confirm || !ctx.visible()) return;
  for (const [index, item] of files.entries()) {
    if (!active() || !ctx.state.downloads) return;
    await collect("download", { id: item.id, confirm: item.id }, index, files.length);
  }
  if (active()) toast("Downloads verified. You can use the selected files in Studio.");
}

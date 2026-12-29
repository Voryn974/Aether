import {
  box,
  btn,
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

export function downloadRequest(item) {
  const request = { id: item.id, confirm: item.id };
  if (item.received) request.resume = item.received;
  return request;
}

export function savedProgress(item) {
  if (!item.received || item.damaged) return null;
  const progress = make("progress");
  progress.value = item.received / item.size;
  progress.setAttribute("aria-label", "Saved download progress for " + item.file);
  const remaining = item.size - item.received;
  return stack(
    progress,
    hint(
      format(item.received) +
        " of " +
        format(item.size) +
        " saved · " +
        (remaining ? format(remaining) + " remaining" : "Awaiting verification"),
    ),
  );
}

export function pausedDownloads(partials, ctx) {
  const list = stack(
    row(heading("Paused downloads"), chip(String(partials.length))),
    hint(
      ctx.locked
        ? "Downloads are locked for this session. You can still discard saved files."
        : "Resume checks the original revision with your approval. Discard removes only the saved download.",
    ),
  );
  for (const item of partials) {
    const remove = btn("Discard", "trash", () => ctx.discard(item), "subtle");
    const resume = btn("Review resume", "download", () => ctx.resume(item));
    remove.disabled = ctx.busy;
    resume.disabled = ctx.busy || ctx.locked;
    list.append(
      box(
        "card stack setup-review",
        box("filename", item.damaged ? "Incomplete download record" : item.file),
        item.damaged
          ? hint(format(item.received) + " · Cannot resume · " + item.id.slice(0, 12))
          : hint(item.repo + " · Revision " + item.revision.slice(0, 12)),
        savedProgress(item),
        item.damaged ? null : ctx.details(item),
        row(remove, spacer(), item.damaged ? null : resume),
      ),
    );
  }
  return list;
}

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
  // Before a live lookup we only know that a candidate exists. A changed
  // revision may need a full download, so do not promise exact savings yet.
  const paused = (part) =>
    !part.installed &&
    library.partials?.some(
      (entry) =>
        !entry.damaged &&
        entry.repo.toLowerCase() === part.repo.toLowerCase() &&
        entry.file === part.file &&
        entry.category === part.category,
    );
  const hasPaused = status.missing.some(paused);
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
      saved
        ? chip("Installed", "good")
        : chip(!part.selected ? "Skipped" : paused(part) ? "Paused" : "Needed"),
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
          heading(
            pending
              ? hasPaused
                ? "Check saved progress"
                : "About " + format(status.remaining) + " to download"
              : "Files ready",
          ),
          hint(
            hasPaused
              ? "Review matching revisions to resume. Installed lists all paused files."
              : pending
                ? "Check current sizes, fit and licenses before downloading."
                : "Review the selected files in Studio before generating.",
          ),
        ),
        next,
      ),
      pending && ctx.locked
        ? notice("Downloads are locked for this session. Restart normally to download models.", "lock")
        : null,
      pending && !hasPaused && hardware.disk < status.remaining + 268435456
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
  const bytes = files.reduce((size, item) => size + item.size - (item.received || 0), 0);
  const resuming = files.some((item) => item.received);
  if (ctx.hardware.disk < bytes + 268435456)
    throw Error("Free enough space for " + format(bytes) + " plus a 256 MiB reserve.");
  const details = files.map((item) =>
    box(
      "card stack setup-review",
      heading(item.file),
      hint(item.repo + " · " + format(item.size)),
      savedProgress(item),
      row(ctx.fitTag(item), hint(item.fit.reason)),
      hint("License · " + item.license),
      make("code", "", "https://huggingface.co/" + item.repo + "/tree/" + item.revision),
      hint("Destination"),
      make("code", "", filePath(ctx.hardware, item.category, item.local_name)),
      ctx.details(item),
    ),
  );
  const confirm = await confirmAction(
    resuming ? "Resume selected downloads?" : "Download selected files?",
    stack(
      para("Confirm the publisher, license and destination for each file."),
      ...details,
      notice(
        "Only use publishers you trust. Aether checks the full SHA-256 of every file. Stop keeps completed files and resumable progress in Installed.",
        "shield",
      ),
    ),
    bytes === 0 ? "Verify and install" : (resuming ? "Resume " : "Download ") + format(bytes),
  );
  if (!confirm || !ctx.visible()) return;
  for (const [index, item] of files.entries()) {
    if (!active() || !ctx.state.downloads) return;
    await collect("download", downloadRequest(item), index, files.length);
  }
  if (active()) toast("Downloads verified. You can use the selected files in Studio.");
}

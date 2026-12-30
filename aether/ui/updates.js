import {
  box,
  btn,
  chip,
  confirmAction,
  format,
  heading,
  hint,
  make,
  modal,
  notice,
  para,
  problem,
  row,
  stack,
  toast,
} from "./kit.js";

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// What Install does differs by system, so say it before the download starts.
const steps = {
  windows:
    "Aether closes, Windows Setup replaces this version in the same folder, and the new version opens.",
  macos:
    "Aether closes and opens the disk image. Drag the app to Applications and choose Replace. macOS runs its usual checks when you open it.",
  portable:
    "Aether unpacks the new version in a separate folder beside this one, closes and opens it. This copy stays in place until you delete it.",
  deb: "Aether shows one command to run in a terminal. Installing a system package needs your administrator password.",
};

export function initUpdates(ctx) {
  let view = null,
    task = null,
    note = "",
    command = "";
  const shown = () => view?.isConnected && document.getElementById("dialog").open;

  async function run(action, body, label) {
    if (task) return null;
    task = { label, message: label, progress: 0, id: null };
    note = "";
    draw();
    try {
      const { id } = await ctx.api(action, body);
      task.id = id;
      for (;;) {
        const reply = await ctx.api("status", { id });
        if (reply.status === "error") throw Error(reply.message);
        if (reply.status === "done") return reply.result;
        task.message = reply.message;
        task.progress = reply.progress;
        progress();
        await wait(300);
      }
    } finally {
      task = null;
    }
  }

  // Keep the result in the dialog. A toast could disappear before it is read.
  async function attempt(action, body, label) {
    try {
      return await run(action, body, label);
    } catch (error) {
      note = error.message;
      return null;
    } finally {
      await draw();
    }
  }

  function progress() {
    if (!shown() || !task) return;
    const bar = view.querySelector("progress");
    if (!bar) return;
    bar.value = task.progress;
    const line = view.querySelector(".update-message");
    if (line.textContent !== task.message) line.textContent = task.message;
  }

  function working() {
    const bar = make("progress");
    bar.max = 1;
    bar.value = task.progress;
    bar.setAttribute("aria-label", task.label);
    const stop = btn("Stop", "stop", async () => {
      stop.disabled = true;
      if (task?.id) await ctx.api("cancel", { id: task.id }).catch(problem);
    });
    return stack(bar, row(make("div", "hint update-message grow", task.message), stop));
  }

  async function install(found) {
    const reply = await attempt(
      "update-prepare",
      { version: found.version, confirm: true },
      "Preparing the update…",
    );
    if (!reply) return;
    if (!reply.quit) {
      command = reply.command;
      return draw();
    }
    try {
      await ctx.api("update-quit", { confirm: true });
    } catch (error) {
      note = error.message;
      await draw();
    }
  }

  async function review(state, found) {
    if (state.kind === "deb") return install(found);
    const approved = await confirmAction(
      "Install Aether " + found.version + "?",
      stack(
        para(steps[state.kind]),
        para(
          "Your saved work stays where it is, outside the application. Unsent drafts and unsaved replies in this window will be lost.",
        ),
        hint(ctx.closingNotice()),
        hint(
          ctx.isProtected()
            ? "To be able to return to this version later, save a backup in Profiles first."
            : "To be able to return to this version later, close Aether and copy your Standard data first.",
        ),
      ),
      "Close and install",
    );
    await open();
    if (approved) await install(found);
  }

  function offer(state) {
    const { found } = state;
    const items = [heading("Aether " + found.version + " is available")];
    const manual = () =>
      row(
        make("code", "grow", state.page),
        btn("Copy address", "copy", () => ctx.copy(state.page)),
      );
    if (!state.trusted || !state.kind) {
      items.push(
        para(
          state.trusted
            ? "This copy was built from source or moved out of its installer’s folder, so update it the way you installed it."
            : "This version cannot verify updates by itself. Download the new version from the release page and check it as described in the installation guide.",
        ),
        manual(),
      );
    } else if (!found.signed) {
      items.push(
        notice(
          "This release has no signature Aether trusts, so it cannot be installed from here. The release may still be in preparation. Check again later.",
          "shield",
          "warn",
        ),
      );
    } else if (command) {
      items.push(
        para("The package is verified. Close Aether, then run this in a terminal:"),
        row(make("code", "grow", command), btn("Copy command", "copy", () => ctx.copy(command))),
      );
    } else {
      items.push(
        para(steps[state.kind]),
        hint(
          "Signed by the Aether release key · " +
            format(found.size) +
            (found.ready
              ? " · Downloaded"
              : found.received
                ? " · " + format(found.received) + " saved"
                : ""),
        ),
      );
      if (task) items.push(working());
      else {
        const body = { version: found.version, confirm: true };
        const main = found.ready
          ? btn(
              state.kind === "deb" ? "Show the command" : "Install…",
              "check",
              () => review(state, found),
              "primary",
            )
          : btn(
              found.received ? "Resume download" : "Download update",
              "download",
              () => attempt("update-download", body, "Downloading the update…"),
              "primary",
            );
        main.id = "update-next";
        main.disabled = state.locked && !found.ready;
        items.push(
          row(
            main,
            found.ready || found.received
              ? btn(
                "Discard download",
                "trash",
                async () => {
                  try {
                    await ctx.api("update-discard", { confirm: true });
                    note = "";
                  } catch (error) {
                    note = error.message;
                  }
                  await draw();
                },
                "subtle",
              )
              : null,
          ),
        );
      }
    }
    if (found.notes.length) {
      const list = make("details", "release-entry", make("summary", "", "What changes"));
      for (const part of found.notes)
        list.append(
          heading(part.label),
          make("ul", "", ...part.items.map((item) => make("li", "", item))),
        );
      items.push(list);
    }
    return stack(...items.filter(Boolean));
  }

  function automatic(state) {
    const box_ = make("input");
    box_.type = "checkbox";
    box_.id = "update-auto";
    box_.checked = state.auto;
    box_.onchange = async () => {
      box_.disabled = true;
      try {
        await ctx.api("update-auto", { enabled: box_.checked, confirm: true });
      } catch (error) {
        box_.checked = !box_.checked;
        note = error.message;
        await draw();
      } finally {
        box_.disabled = false;
      }
    };
    return stack(
      make("label", "row update-auto", box_, make("span", "", "Check when Aether opens, at most once a day")),
      hint(
        "This is off unless you turn it on, and applies to every profile on this device. It only looks for a new version. Downloading and installing always wait for you.",
      ),
    );
  }

  async function draw() {
    if (!shown()) return;
    const target = view;
    const state = await ctx.api("update-state");
    if (!shown() || view !== target) return;
    const focused = target.contains(document.activeElement) ? document.activeElement.id : "";
    const parts = [];
    if (state.found) parts.push(offer(state));
    else if (task) parts.push(working());
    else if (state.checked)
      parts.push(
        para(
          "No newer version was found. Last checked " +
            new Date(state.checked * 1000).toLocaleString() +
            ".",
        ),
      );
    else parts.push(para("Aether has not checked for updates on this device yet."));
    if (note) {
      const message = notice(note, "help", "warn");
      message.setAttribute("role", "alert");
      parts.push(message);
    }
    const check = btn("Check now", "refresh", look, state.found ? "secondary" : "primary");
    check.id = "update-check";
    check.disabled = Boolean(task) || state.locked;
    parts.push(
      row(check, state.locked ? hint("External access is locked until you restart Aether.") : null),
      hint(
        "Checking asks GitHub for the list of public Aether releases. GitHub can see your IP address, the time and that the request came from Aether. It is not sent your version, edition, profile or anything you wrote. A download also shows which package you chose.",
      ),
      automatic(state),
    );
    target.replaceChildren(...parts);
    if (focused) document.getElementById(focused)?.focus();
  }

  async function look() {
    command = "";
    await attempt("update-check", { confirm: true }, "Checking for updates…");
    await mark();
  }

  async function mark() {
    const { found } = await ctx.api("update-state");
    const button = document.getElementById("guide");
    button.classList.toggle("has-update", Boolean(found));
    button.title = found ? "Aether " + found.version + " is available" : "";
    return found;
  }

  async function open() {
    view = box("stack updates");
    view.setAttribute("aria-live", "polite");
    modal("Updates", stack(chip(ctx.label()), view), [
      btn("What’s new", "book", ctx.changes),
      btn("Done", null, ctx.close, "primary"),
    ]);
    await draw();
  }

  // Runs only when the saved choice is on, the day has passed and access is not locked.
  async function startup() {
    try {
      const state = await ctx.api("update-state");
      if (!state.due) return;
      await run("update-check", { scheduled: true }, "Checking for updates…");
      const found = await mark();
      await draw();
      if (found && !document.getElementById("dialog").open)
        toast("Aether " + found.version + " is available. Open Getting started → Updates.");
    } catch {
      // Being offline at startup is normal. The next check in Updates explains a failure.
    }
  }

  return { open, startup };
}

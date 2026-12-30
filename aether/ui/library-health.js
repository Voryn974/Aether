// Local model checks and review dialogs live only in this session.
import {
  $,
  box,
  btn,
  chip,
  closeModal,
  commitButton,
  confirmAction,
  field,
  format,
  heading,
  hint,
  input,
  make,
  modal,
  notice,
  options,
  para,
  row,
  select,
  spacer,
  stack,
  toast,
  tool,
} from "./kit.js";
import { answerFor, limitLabel } from "./chat-limits.js";
import { chatFit, installedChats, storagePlan, suggestions } from "./library-plan.js";

const seconds = (value) => (value < 0.01 ? "<0.01" : value.toFixed(2)) + " s";
const nameOf = (item) => item.name || item.file;
const fullName = (item) =>
  item.file + " · " + item.repo + (item.revision ? " · " + item.revision.slice(0, 8) : "");
const done = () => btn("Done", null, closeModal);
const panel = (...children) => box("card stack library-summary", ...children);
const wrap = (...children) => box("row wrap", ...children);
const section = (label, detail, ...actions) =>
  wrap(box("grow", heading(label), hint(detail)), ...actions);
const rate = (measurement) => measurement.tokensPerSecond.toFixed(2) + " tokens/s";

function fitMessage(item, library) {
  switch (chatFit(item, library)) {
    case "engine":
      return "The managed llama.cpp runtime is unavailable.";
    case "memory":
      return "This check is above the current RAM budget. Try a smaller GGUF or free memory.";
    case "unknown":
      return "Memory information is unavailable. Refresh your hardware.";
    case "running":
      return "Ready to check the running model.";
    default:
      return "Estimated RAM " + format(item.chatBytes) + " · Budget " + format(library.resources.budget);
  }
}

function answerPlan(plan, files) {
  let text;
  if (!plan.sequential) {
    const large = files.filter((item) => plan.tooLarge.includes(item.id)).map(nameOf);
    text = notice(
      "Exceeds the current RAM budget even one at a time. Remove " +
        large.join(", ") +
        " or free memory.",
      "chip",
      "warn",
    );
  } else if (plan.reuse) text = notice("This model is already loaded. Committee can reuse it.", "check");
  else if (plan.parallel)
    text = notice(
      files.length === 1
        ? "This selection fits the estimated budget."
        : "These models fit the estimate for a simultaneous round.",
      "check",
    );
  else
    text = notice(
      "Choose a consecutive run. These models fit individually but exceed the simultaneous " +
        (files.length > plan.limit ? "worker limit." : "RAM budget."),
      "chip",
      "warn",
    );
  return stack(
    text,
    hint(
      format(plan.needed) +
        " total estimated RAM · " +
        format(plan.budget) +
        " budget · " +
        plan.limit +
        " worker slots",
    ),
    plan.release
      ? hint(
          "A local model is already loaded. Committee will ask before releasing it. Unload it to measure the budget again.",
        )
      : null,
  );
}

export function initLibraryHealth(ctx) {
  let current = null,
    generation = 0;
  const verified = new Map();
  let times = [];
  const recommendations = () => suggestions(ctx.library());

  function clearSession() {
    generation++;
    if (current) ctx.stop(current.control);
    current = null;
    times = [];
    verified.clear();
  }

  function progress(task) {
    const cancel = btn("Cancel check", "stop", () => {
      ctx.stop(task.control);
      cancel.disabled = true;
      task.message.textContent = "Stopping…";
    });
    cancel.disabled = !!task.control.stop;
    modal(
      task.title,
      stack(
        heading(task.name),
        task.message,
        task.bar,
        hint("Hide to keep working. Return to Model library to review progress or cancel."),
      ),
      [btn("Hide", null, closeModal), cancel],
    );
  }

  async function run(title, name, action, request) {
    if (current || ctx.busy()) return toast("Wait for the current model operation.");
    const task = { title, name, control: {}, message: para("Starting…"), bar: make("progress") };
    current = task;
    task.message.setAttribute("role", "status");
    task.bar.setAttribute("aria-label", title);
    progress(task);
    ctx.redraw();
    let result, error;
    try {
      result = await ctx.job(action, request, task.control, (update) => {
        if (!task.control.stop) {
          task.message.textContent = update.message;
          task.bar.value = update.progress;
        }
      });
      if (task !== current || task.control.stop) return;
      if (action === "chat-check") {
        times = [{ ...result, name }, ...times].slice(0, 12);
      } else {
        for (const [key, stamp] of Object.entries(result.verified)) verified.set(key, stamp);
      }
    } catch (issue) {
      error = issue.message;
    } finally {
      if (task === current) {
        try {
          await ctx.refresh();
        } finally {
          if (task === current) {
            current = null;
            ctx.redraw();
            const visible = task.message.isConnected && $("dialog").open;
            if (visible) closeModal();
            if (task.control.stop) toast("Check canceled.");
            else if (error) toast(error);
            else if (!visible)
              toast(
                action === "chat-check"
                  ? "Chat speed measured · " + rate(result)
                  : "File comparison complete.",
              );
            else if (action === "chat-check") compare();
            else storageDetails();
          }
        }
      }
    }
  }

  function status() {
    if (!current) return null;
    return wrap(
      chip(current.title, "good"),
      hint(current.name),
      spacer(),
      btn("View progress", "right", () => {
        if (current) progress(current);
      }),
    );
  }

  async function unload(id) {
    const item = ctx.library().inventory.find((row) => row.id === id);
    if (ctx.busy() || current) return toast("Finish the current operation first.");
    const ticket = generation;
    const approved = await confirmAction(
      "Unload chat model?",
      stack(
        heading(item ? fullName(item) : "Current model"),
        para("Stop the local llama.cpp process. Your installed file and chats stay in place."),
      ),
      "Unload",
    );
    if (!approved || ticket !== generation) return;
    await ctx.api("stop", { expected: id });
    await ctx.refresh();
    ctx.redraw();
    toast("Chat model unloaded.");
  }

  // The library lists every supported context with its estimate for this file.
  function limitFields(item) {
    const { choices } = item.limits;
    const label = (n, initial) => [String(n), n.toLocaleString() + (n === initial ? " · Default" : "")];
    const context = select(
      choices.map((choice) => label(choice.context, 2048)),
      String(item.limits.context),
    );
    const answer = select([]);
    context.name = "chatContext";
    answer.name = "chatAnswer";
    const detail = hint("");
    detail.setAttribute("role", "status");
    const chosen = () => choices.find((choice) => choice.context === Number(context.value));
    function update(wanted) {
      const { answers, bytes } = chosen();
      const { resources, hardware } = ctx.library();
      const budget = resources.budget;
      const known = Number.isFinite(hardware.available);
      options(
        answer,
        answers.map((n) => label(n, 512)),
        String(answerFor(chosen(), wanted)),
      );
      const over = known && bytes > budget;
      detail.textContent =
        "Answers up to " +
        Number(answer.value).toLocaleString() +
        " tokens · Estimated RAM " +
        format(bytes) +
        " · " +
        (known ? "Budget " + format(budget) : "Available memory could not be measured") +
        (!over
          ? ""
          : context.value === "2048"
            ? ". Free memory first."
            : ". Choose a shorter context or free memory first.");
      detail.classList.toggle("warn", over);
    }
    // Remember the preferred answer length while comparing contexts.
    let wanted = item.limits.answer;
    context.onchange = () => update(wanted);
    answer.onchange = () => update((wanted = Number(answer.value)));
    update(wanted);
    return {
      node: stack(
        wrap(
          box("grow", field("Context tokens", context)),
          box("grow", field("Answer tokens, up to", answer)),
        ),
        detail,
        hint(
          choices.length > 1
            ? "Context holds the prompt, recent messages and answer. Longer settings use more memory and can take longer to answer."
            : "This file does not list support for a longer context.",
        ),
      ),
      async save() {
        const next = { context: Number(context.value), answer: Number(answer.value) };
        if (next.context === item.limits.context && next.answer === item.limits.answer) return;
        await ctx.api("chat-limits", { id: item.id, ...next });
        await ctx.refresh();
      },
    };
  }

  function limitsDialog(item) {
    if (ctx.busy() || current) return toast("Finish the current operation first.");
    const fields = limitFields(item);
    const ticket = generation;
    const save = commitButton("Save", "check", async () => {
      await fields.save();
      if (ticket !== generation) return;
      // A slow save must not close a dialog opened in the meantime.
      if (fields.node.isConnected) closeModal();
      ctx.redraw();
      toast("Saved for this model’s next start.");
    });
    modal("Context and answer length", stack(heading(fullName(item)), fields.node), [
      btn("Cancel", null, closeModal),
      save,
    ]);
  }

  function compare() {
    const history = stack(
      hint(
        "Latest 12 checks, sorted by effective output rate. Each sample uses the same fixed prompt. Response lengths can vary.",
      ),
    );
    for (const check of times.slice().sort((a, b) => b.tokensPerSecond - a.tokensPerSecond)) {
      history.append(
        box(
          "library-history stack",
          wrap(box("grow filename", check.name), chip(rate(check), "good")),
          hint(
            check.tokens +
              " output tokens in " +
              seconds(check.requestSeconds) +
              " · " +
              (check.reused
                ? "Already loaded"
                : "Verify + load " + seconds(check.loadSeconds) + " · Unloaded"),
          ),
        ),
      );
    }
    history.append(
      hint(
        "Timing includes local request overhead and prompt processing. The output rate excludes model loading and shutdown. A check measures this machine at that moment.",
      ),
    );
    modal(
      "Chat speed comparison",
      history,
      [
        btn(
          "Clear results",
          "trash",
          () => {
            times = [];
            closeModal();
            ctx.redraw();
          },
          "subtle",
        ),
        btn("Check another", "refresh", () => checkDialog()),
        done(),
      ],
      "wide",
    );
  }

  function checkDialog(id) {
    if (current) return progress(current);
    const library = ctx.library();
    const files = installedChats(library);
    if (!files.length) return toast("Install a standalone chat GGUF first.");
    const running = library.running?.id;
    const selectFile = select(
      files.map((item) => [item.id, fullName(item)]),
      id || running,
    );
    selectFile.name = "chatCheck";
    const body = stack(field("Installed chat model", selectFile));
    const detail = stack();
    const choose = () => files.find((item) => item.id === selectFile.value);
    const accept = btn(
      "Run chat check",
      "play",
      () => {
        const item = choose();
        const reuse = running === item.id;
        run("Checking chat speed", fullName(item), "chat-check", {
          id: item.id,
          reuse,
          confirm: item.id + (reuse ? ":running" : ":temporary"),
        });
      },
      "primary",
    );
    function update() {
      const item = choose();
      const reuse = running === item.id;
      const conflict = running && !reuse;
      const allowed = !conflict && ["fits", "running"].includes(chatFit(item, library));
      accept.disabled = !allowed || ctx.busy();
      detail.replaceChildren(
        make("div", allowed ? "good" : "warn", fitMessage(item, library)),
        conflict
          ? section(
              "Different model loaded",
              "Unload it first, or select the running model.",
              btn("Unload model", "stop", () => unload(running)),
            )
          : para(
              reuse
                ? "The current model stays loaded after the check."
                : "Aether verifies the file, starts llama.cpp, runs its one-token test and unloads it after this check.",
            ),
        hint(
          "Fixed local prompt · Up to " +
            library.resources.check.tokens +
            " output tokens · " +
            item.limits.context.toLocaleString() +
            "-token context",
        ),
        make("pre", "", library.resources.check.prompt),
        notice(
          "No personal prompts, chat history or instructions are used. The reply is discarded. Check only models from trusted publishers.",
          "shield",
        ),
      );
    }
    selectFile.onchange = update;
    update();
    body.append(detail);
    modal("Check chat speed", body, [btn("Cancel", null, closeModal), accept]);
  }

  function planDialog() {
    const library = ctx.library();
    const files = installedChats(library);
    if (!files.length) return toast("Install one or more chat GGUFs to plan a round.");
    const choices = box("library-choices");
    const result = stack();
    const checks = files.map((entry, i) => {
      const inputBox = input("", "", "checkbox");
      inputBox.checked = i < 2;
      choices.append(
        make(
          "label",
          "row",
          inputBox,
          box(
            "grow",
            make("strong", "filename", fullName(entry)),
            hint(format(entry.chatBytes) + " estimated RAM · " + limitLabel(entry.limits)),
          ),
        ),
      );
      return { inputBox, entry };
    });
    let revision = 0;
    const measure = commitButton("Check fit", "chip", async () => {
      const ticket = ++revision;
      const items = checks.filter(({ inputBox }) => inputBox.checked).map(({ entry }) => entry);
      if (!items.length) return toast("Choose at least one model.");
      const response = await ctx.api("committee-plan", { ids: items.map((item) => item.id) });
      if (ticket === revision && result.isConnected) result.replaceChildren(answerPlan(response, items));
    });
    for (const { inputBox } of checks)
      inputBox.onchange = () => {
        revision++;
        result.replaceChildren();
      };
    modal(
      "Plan a committee",
      stack(
        hint(
          "Check installed GGUFs against live CPU and RAM limits. This estimate uses one CPU worker per model. It does not start a model or change your Committee selection.",
        ),
        choices,
        result,
        !library.hardware.llama_server
          ? notice("Install llama.cpp before running these models.", "chip", "warn")
          : null,
      ),
      [done(), btn("Open Committee", "committee", () => ctx.go("committee")), measure],
      "wide",
    );
    measure.click();
  }

  function devices() {
    const library = ctx.library();
    const { resources, hardware, running } = library;
    const choices = recommendations();
    const installed = installedChats(library);
    const check = btn("Check chat speed", "clock", () => checkDialog());
    check.disabled = !!current || !installed.length || !hardware.llama_server;
    const plan = btn("Plan a committee", "committee", planDialog);
    plan.disabled = !installed.length;
    const out = panel(
      section(
        "Local chat",
        format(resources.budget) +
          " usable RAM budget · " +
          resources.slots +
          (resources.slots === 1 ? " worker slot · up to " : " worker slots · up to ") +
          resources.threads +
          (resources.threads === 1 ? " thread for one model" : " threads for one model"),
        check,
        plan,
      ),
    );
    out.append(
      hint(
        !hardware.llama_server
          ? "The managed chat runtime is unavailable. Check the chat engine below."
          : installed.length
            ? "Committee reserves 20% of free RAM or 512 MiB, whichever is greater. Start a check to measure one GGUF locally."
            : "Install a chat GGUF to measure its speed or compare several models for Committee.",
      ),
    );
    if (running || times.length)
      out.append(
        wrap(
          running ? btn("Unload model", "stop", () => unload(running.id)) : null,
          times.length ? btn("Compare checks (" + times.length + ")", "chart", compare) : null,
          times.length ? hint("Latest · " + rate(times[0])) : null,
        ),
      );
    if (choices.length) {
      const list = box("resource-suggestions");
      for (const { item, label, image } of choices) {
        const button = btn(
          item.installed ? "Show installed" : image ? "View file set" : "Browse example",
          "right",
          () => ctx.show(item, image),
          "subtle",
        );
        const card = box(
          "suggestion stack",
          hint(label),
          make("strong", "filename", nameOf(item)),
          hint(
            format(item.size) +
              " file" +
              (item.chatBytes ? " · ~" + format(item.chatBytes) + " RAM" : " · 512 px estimate"),
          ),
          button,
        );
        card.title = item.fit?.reason || "";
        list.append(card);
      }
      out.append(
        list,
        hint(
          "Suggestions use installed sizes or one catalog example plus current free resources. Review the exact variant. Larger files do not guarantee better answers.",
        ),
      );
    } else
      out.append(
        hint("No sample fits the measured limits. Check the engine, free disk or available memory."),
      );
    return out;
  }

  function storage(plan) {
    const info =
      format(plan.bytes) +
      " managed · " +
      format(plan.paused) +
      " paused · " +
      format(ctx.library().hardware.disk) +
      " free";
    return panel(
      section("Storage & dependencies", info, btn("Review storage", "folder", storageDetails)),
      plan.duplicates.length
        ? hint(
            plan.duplicates.length +
              " matching file groups · " +
              format(plan.confirmed) +
              " verified duplicate size eligible for review",
          )
        : null,
    );
  }

  function annotate(card, item, plan) {
    const impact = plan.impacts.get(item.id);
    if (!impact) return;
    const notes = impact.sets.map(
      (set) => set.name + " · " + set.role + (set.optional ? " (optional)" : ""),
    );
    if (impact.copies)
      notes.push((impact.verified ? "Verified copies" : "Matching records") + " · " + impact.copies);
    if (impact.refs.committees) notes.push("Saved committees · " + impact.refs.committees);
    if (impact.refs.projects) notes.push("Project defaults · " + impact.refs.projects);
    if (item.shared) notes.push("Shared link · protected");
    if (notes.length) card.append(hint(notes.join("  /  ")));
  }

  function storageDetails() {
    const plan = storagePlan(ctx.library(), verified);
    const summary = stack(
      hint("Managed file sizes · " + format(plan.bytes) + " · Paused data " + format(plan.paused)),
      wrap(...plan.categories.map((category) => chip(category.name + " · " + format(category.bytes)))),
      hint(
        "Figures count managed files at their logical size. Other files, filesystem compression and shared blocks can affect free space.",
      ),
    );
    if (plan.shared)
      summary.append(
        notice(plan.shared + " linked records excluded from removal and duplicate checks.", "shield"),
      );
    const protectedFiles = ctx.library().inventory.filter((item) => plan.impacts.get(item.id).block);
    if (protectedFiles.length) {
      const list = make(
        "details",
        "params",
        make("summary", "", "Protected files · " + protectedFiles.length),
      );
      for (const item of protectedFiles) {
        const { block, refs } = plan.impacts.get(item.id);
        list.append(
          stack(
            make("strong", "filename", fullName(item)),
            hint(block),
            refs.committees ? hint("Saved committees · " + refs.committees) : null,
            refs.projects ? hint("Project defaults · " + refs.projects) : null,
          ),
        );
      }
      summary.append(list);
    }
    if (plan.bundles.length) summary.append(heading("Known file sets"));
    for (const bundle of plan.bundles) {
      const message = bundle.missing.length
        ? "Missing " + bundle.missing.join(", ") + " · ~" + format(bundle.missingBytes) + " to complete"
        : "All " + bundle.required + " required files installed";
      summary.append(
        section(
          bundle.name,
          message + (bundle.optional ? " · " + bundle.optional + " optional" : ""),
          btn(
            "View set",
            "right",
            () => {
              closeModal();
              ctx.showSet(bundle.id);
            },
            "subtle",
          ),
        ),
      );
    }
    summary.append(
      heading("Possible duplicates"),
      hint(
        plan.duplicates.length
          ? "Matching index digests suggest copies. Verify reads each file locally and compares its SHA-256. No files are removed automatically."
          : "No managed files with matching sizes and digests were found.",
      ),
    );
    for (const group of plan.duplicates) {
      const entry = stack(
        wrap(
          chip(group.checked ? "Verified" : "Unverified", group.checked ? "good" : "warn"),
          hint("Potential saving · " + format(group.reclaim)),
        ),
      );
      for (const item of group.files)
        entry.append(
          wrap(
            box("grow filename", fullName(item)),
            btn(
              "Show file",
              "right",
              () => {
                closeModal();
                ctx.show(item, false);
              },
              "subtle",
            ),
          ),
        );
      const verify = btn("Verify copies", "check", () =>
        run("Verifying copies", group.files.length + " managed files", "check-copies", {
          ids: group.files.map((file) => file.id),
          confirm: group.files[0].sha256,
        }),
      );
      verify.disabled = !!current || ctx.busy() || group.files.length > 64;
      entry.append(
        group.files.length > 64
          ? hint("Reduce this group to 64 or fewer copies before verification.")
          : wrap(verify),
      );
      summary.append(entry);
    }
    if (plan.duplicates.length)
      summary.append(
        hint(
          "Up to " +
            format(plan.potential) +
            " across matching records. This estimate keeps one copy and excludes running files, known references and file sets. Review external workflows before removing a file in Installed.",
        ),
      );
    modal("Storage review", summary, [done()], "wide");
  }

  async function remove(item) {
    if (ctx.busy() || current) return toast("Wait for the active library check or transfer.");
    // Recheck dependencies and the presence of verified peers before offering
    // deletion. Removal rechecks the whole reviewed inventory, including peers.
    const ticket = generation;
    const state = await ctx.api("library");
    if (ticket !== generation || !ctx.active() || $("dialog").open) return;
    const live = state.inventory.find((entry) => entry.id === item.id);
    if (!live || live.stamp !== item.stamp)
      return toast("File changed. Refresh the library and review again.");
    const impact = storagePlan(state, verified).impacts.get(item.id);
    if (!impact || impact.block) return toast(impact?.block || "Refresh the library before removal.");
    const body = stack(
      heading(fullName(item)),
      hint(item.path),
      para(
        item.source === "local"
          ? "This deletes only Aether’s copy. Your original file stays in place."
          : "This deletes one downloaded file and its library record.",
      ),
      hint("File size · " + format(item.size) + " · Other files will stay in place."),
    );
    for (const set of impact.sets)
      body.append(
        set.breaksSet
          ? notice(
              set.name + " needs this " + set.role + ". Removing it leaves the file set incomplete.",
              "folder",
              "warn",
            )
          : hint(set.name + " · " + set.role + (set.optional ? " (optional)" : "")),
      );
    if (impact.copies)
      body.append(
        hint(
          impact.verified
            ? "Other verified copies exist. Each has a different file path."
            : "Other records list this digest. Verify copies in Review storage before relying on them.",
        ),
      );
    body.append(
      hint(
        "Check external apps, other profiles and custom workflows first. Aether cannot see their dependencies.",
      ),
    );
    const approved = await confirmAction(
      "Remove model file?",
      body,
      impact.breaks.length ? "Remove required file" : "Remove",
      "danger",
    );
    if (!approved || ticket !== generation) return;
    await ctx.api("remove", {
      id: item.id,
      confirm: item.id,
      stamp: item.stamp,
      revision: state.resources.revision,
    });
    if (ticket !== generation) return;
    verified.delete(item.id);
    await ctx.removed(item);
  }

  return {
    devices,
    storage,
    annotate,
    remove,
    status,
    clearSession,
    checkDialog,
    limitFields,
    limitsDialog,
    plan: () => storagePlan(ctx.library(), verified),
    busy: () => !!current,
  };
}

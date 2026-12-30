// The picker is the only active surface while the native host is locked.
import { api } from "./desktop-api.js";
import { transcripts } from "./transcripts.js";
import { icon } from "./icons.js";
import {
  $,
  make,
  box,
  row,
  stack,
  para,
  hint,
  heading,
  btn,
  field,
  input,
  select,
  group,
  toast,
  problem,
  modal,
  closeModal,
  confirmAction,
  commitButton,
  notice,
} from "./kit.js";

let state, refreshStatus, openProjects;
const hasPlanner = () => !!$("rail");
const protectedItems = () =>
  "Settings, projects, saved chats, Committee groups, Studio presets, instructions" +
  (hasPlanner() ? ", the paper journal and planner records" : " and the paper journal");
function password(id, placeholder = "At least 12 characters") {
  const control = input(placeholder, "", "password");
  Object.assign(control, { id, minLength: 12, maxLength: 256, required: true });
  return control;
}
function checkbox(id, label, explanation) {
  const control = input("", "", "checkbox");
  control.id = id;
  const node = make(
    "label",
    "profile-choice",
    control,
    make("span", "", label, make("span", "hint", explanation)),
  );
  return { control, node };
}

function choose() {
  return new Promise((resolve) => {
    const dialog = make("dialog");
    dialog.id = "profile-picker";
    dialog.setAttribute("aria-labelledby", "picker-title");
    dialog.oncancel = (e) => e.preventDefault();
    document.body.append(dialog);
    const usable = state.choices.filter((x) => x.available);
    const tabs = [
      ...(usable.length ? [["unlock", "Unlock", "lock"]] : []),
      ["create", "Create", "plus"],
      ["restore", "Restore", "refresh"],
    ];
    let busy = false;
    function draw(mode) {
      if (busy) return;
      const creating = mode === "create",
        restoring = mode === "restore";
      const mark = make("img");
      Object.assign(mark, { width: 42, height: 42, src: "mark.svg", alt: "" });
      const title = make("h1", "", "Aether");
      title.id = "picker-title";
      const status = hint("Choose a workspace on this device.");
      const brand = row(mark, stack(title, status));
      brand.classList.add("profile-mark");
      const menu = group(tabs, mode, draw);
      const label = input("Profile name");
      Object.assign(label, { id: "profile-label", maxLength: 32, required: true });
      const selected = select(usable.map((item) => [item.id, item.label]));
      selected.id = "profile-choice";
      const secret = password(
        "profile-secret",
        creating ? "At least 12 characters" : "Enter your password",
      );
      const repeat = password("profile-repeat", "Repeat the password");
      const copy = checkbox(
        "profile-copy",
        "Copy from Standard",
        "Copy settings, instructions, Committee groups and the paper journal" +
          (hasPlanner()
            ? " along with planner records."
            : ". To include planner records, create the profile in Full.") +
          " Standard keeps the unencrypted originals. Chats, projects, memories and Studio presets stay out of this copy.",
      );
      const warning = box("bad");
      warning.id = "profile-problem";
      warning.setAttribute("role", "alert");
      warning.hidden = true;
      const primary = btn(
        creating ? "Create & open" : restoring ? "Choose backup & restore" : "Unlock profile",
        restoring ? "folder" : "arrow",
        null,
        "primary",
      );
      primary.id = "profile-submit";
      primary.type = "submit";
      const action = creating ? "profile-create" : restoring ? "profile-restore" : "profile-unlock";
      const checkHelp =
        "A backup check needs only the password. Restore creates a separate profile.";
      const feedback = hint(checkHelp);
      feedback.id = "profile-verification";
      feedback.setAttribute("role", "status");
      const check = btn("Check backup", "check", () => {
        if (secret.reportValidity()) void submit("profile-check-backup");
      });
      check.id = "profile-check";
      check.setAttribute("aria-describedby", feedback.id);
      if (restoring) {
        secret.oninput = () => {
          feedback.textContent = checkHelp;
          warning.hidden = true;
        };
      }
      async function submit(request) {
        if (busy) return;
        const checking = request === "profile-check-backup";
        const payload = { confirm: true };
        feedback.textContent = checkHelp;
        warning.hidden = true;
        busy = true;
        const controls = dialog.querySelectorAll("input,select,button");
        controls.forEach((c) => (c.disabled = true));
        try {
          if (request !== "profile-standard") payload.password = secret.value;
          if (request === "profile-create") {
            if (secret.value !== repeat.value) throw Error("The passwords do not match.");
            payload.copyStandard = copy.control.checked;
          }
          if (request === "profile-create" || request === "profile-restore")
            payload.label = label.value.trim();
          if (request === "profile-unlock") payload.id = selected.value;
          const next = await api(request, payload);
          if (next.cancelled) return;
          if (checking) {
            if (!next.verified) throw Error("The backup check did not finish.");
            feedback.textContent =
              "Password and archive verified. No profile created. Restore checks the file again.";
            return;
          }
          state = next;
          dialog.close();
          dialog.remove();
          resolve();
        } catch (error) {
          warning.textContent = error.message;
          warning.hidden = false;
        } finally {
          delete payload.password;
          secret.value = repeat.value = "";
          controls.forEach((c) => (c.disabled = false));
          busy = false;
          if (dialog.open) secret.focus();
        }
      }
      const form = make(
        "form",
        "stack",
        creating || restoring
          ? stack(field("New profile name", label), hint("This name is visible on the lock screen."))
          : field("Protected profile", selected),
        field(restoring ? "Backup password" : "Password", secret),
        creating ? field("Confirm password", repeat) : null,
        creating ? copy.node : null,
        creating ? hint("Keep the password safe. There is no account recovery.") : null,
        restoring ? feedback : null,
        warning,
        restoring ? box("row wrap", check, primary) : primary,
      );
      form.autocomplete = "off";
      form.onsubmit = (e) => {
        e.preventDefault();
        void submit(action);
      };
      const standard = btn(
        "Open Standard · unprotected",
        "arrow",
        () => submit("profile-standard"),
        "secondary profile-standard",
      );
      standard.id = "profile-standard";
      const missing =
        state.choices.length > usable.length
          ? hint("A profile or its folder could not be read. Check folder access or restore a backup.")
          : null;
      dialog.replaceChildren(stack(brand, menu, form, missing, box("profile-separator", standard)));
      if (!dialog.open) dialog.showModal();
      (creating || restoring ? label : secret).focus();
      dialog.scrollTop = 0;
    }
    draw(tabs[0][0]);
    document.documentElement.dataset.ready = "locked";
    api("profile-ready").catch(problem);
  });
}

async function lock() {
  await transcripts.flush();
  await api("profile-lock", { confirm: true });
}
function closingNotice() {
  return state.protected
    ? "Saved chats, projects and approved memories remain in your protected profile."
    : "Standard will lose its projects, notes, file snapshots, approved memories and Studio presets. Export each project first to keep selected records. Save chat text and General memories separately.";
}
async function switchProfile() {
  const approved = await confirmAction(
    "Close this session?",
    stack(
      para(
        "Aether will stop active jobs and disconnect accounts. Unsent drafts and unsaved replies will be lost.",
      ),
      hint(closingNotice()),
    ),
    "Close & switch",
  );
  if (approved) await lock();
}

function changePassword() {
  const old = password("profile-old", "Current password");
  const next = password("profile-new");
  const repeat = password("profile-confirm", "Repeat the new password");
  const change = commitButton("Change password", "key", async () => {
    if (![old, next, repeat].every((c) => c.reportValidity())) return;
    if (next.value !== repeat.value) throw Error("The new passwords do not match.");
    try {
      await api("profile-password", { old: old.value, password: next.value, confirm: true });
      closeModal();
      toast("Password changed. Existing backups still use their previous passwords.");
    } finally {
      old.value = next.value = repeat.value = "";
    }
  });
  modal(
    "Change profile password",
    stack(
      field("Current password", old),
      field("New password", next),
      field("Confirm new password", repeat),
      hint(
        "Keep the new password safe. Aether cannot recover a forgotten password. Existing backups keep the password used when they were created.",
      ),
    ),
    [btn("Back", null, open), change],
  );
  old.focus();
}

function sync() {
  const text = state.protected ? state.label : "Standard";
  for (const el of [$("profiles"), $("rail-profiles")].filter(Boolean)) {
    el.title = "Profiles · " + text + (state.protected ? " · Ctrl / ⌘ + L to lock" : "");
    el.hidden = !state.enabled;
    el.onclick = open;
  }
  $("profiles").querySelector(".profile-active")?.remove();
  if (state.protected) $("profiles").append(make("span", "profile-active truncate", text));
  $("chat-list-label").textContent = transcripts.enabled ? "Chats · saving on" : "Session chats";
  refreshStatus?.();
}

async function manage() {
  const transfer = box(
    "row wrap",
    box(
      "grow",
      hint(
        "Move just one project in a password-protected file. In Projects choose Open transfer or select a project to export.",
      ),
    ),
    btn("Go to Projects", "folder", () => {
      closeModal();
      openProjects?.();
    }),
  );
  const badge = row(
    box("profile-symbol", icon("lock", 22)),
    stack(
      heading(state.label),
      hint(state.protected ? "Encrypted on this device" : "Unprotected local workspace"),
    ),
  );
  badge.classList.add("profile-mark");
  if (!state.protected) {
    modal(
      "Profiles",
      stack(
        badge,
        para(
          "Create a password-protected workspace or unlock a saved one. You can return to Standard at any time.",
        ),
        hint(
          protectedItems() +
            " can be stored in each protected profile. Your model library is shared across profiles.",
        ),
        notice("Standard is unencrypted. Chats, drafts, projects, memories and Studio presets last for this session."),
        transfer,
      ),
      [btn("Done", null, closeModal), commitButton("Create, restore or switch", "lock", switchProfile)],
    );
    return;
  }
  const setting = state.options;
  const minutes = select(
    [1, 5, 15, 30, 60].map((m) => [String(m), m === 1 ? "1 minute" : m + " minutes"]),
    String(setting.minutes),
  );
  minutes.id = "profile-minutes";
  const days = select(
    [1, 7, 30, 90, 365, 0].map((n) => [
      String(n),
      n === 0 ? "Until I delete" : n === 1 ? "1 day" : n + " days",
    ]),
    String(setting.days),
  );
  days.id = "profile-days";
  const record = checkbox(
    "profile-history",
    "Save new Assistant conversations",
    "Store typed questions, completed replies and model names. The app excludes drafts and attached files. Replies can quote shared context.",
  );
  record.control.checked = setting.history;
  const count = hint();
  count.id = "profile-count";
  count.textContent = "Checking saved chats…";
  const actions = box("row");
  const backup = commitButton(
    "Save backup",
    "download",
    async () => {
      await transcripts.flush();
      const result = await api("profile-backup", { confirm: true });
      if (!result.cancelled) toast("Encrypted backup saved. Keep your profile password safe.");
    },
    "secondary",
  );
  const erase = commitButton(
    "Erase saved chats",
    null,
    async () => {
      const yes = await confirmAction(
        "Erase saved chats?",
        stack(
          para(
            "This removes the entire saved chat history in this profile. Open conversations stay in this session until you lock or clear it.",
          ),
          hint(
            "Earlier backup files are unchanged. New replies can still be saved while saving is enabled.",
          ),
        ),
        "Erase saved chats",
        "danger",
      );
      if (yes) {
        await transcripts.erase();
        toast("Saved chats erased.");
      }
      await manage();
    },
    "danger",
  );
  erase.disabled = true;
  actions.append(backup, btn("Change password", "key", changePassword), erase);
  const content = stack(
    badge,
    box(
      "stack profile-group",
      record.node,
      box("profile-grid", field("Lock after inactivity", minutes), field("Keep saved chats", days)),
      count,
      hint(
        "Turning saving off hides old chats on the next unlock. Shorter retention removes older turns immediately.",
      ),
    ),
    actions,
    transfer,
    hint(
      "A backup contains the entire protected profile, including saved Studio prompts and any planner records from Full. API keys, external folders and model files stay separate.",
    ),
    hint(
      "Ctrl / ⌘ + L locks immediately and discards unsaved work. Automatic lock uses the same behavior.",
    ),
  );
  content.classList.add("profile-manage");
  const save = commitButton("Apply settings", null, async () => {
    const options = {
      minutes: Number(minutes.value),
      days: Number(days.value),
      history: record.control.checked,
    };
    if (options.days && (!setting.days || options.days < setting.days)) {
      const yes = await confirmAction(
        "Shorten retention?",
        para("Older saved turns will be removed now. This cannot be undone."),
        "Apply & remove older turns",
        "danger",
      );
      if (!yes) return manage();
    }
    state = await transcripts.change(options);
    sync();
    closeModal();
    toast("Profile updated. Unlock again to reload any previously hidden conversations.");
  });
  modal(
    "Profiles",
    content,
    [commitButton("Lock or switch", "lock", switchProfile, "secondary"), save],
    "wide",
  );
  await transcripts.flush();
  const result = await api("chat-history", { summary: true });
  count.textContent =
    result.count +
    " saved " +
    (result.count === 1 ? "chat" : "chats") +
    (result.unreadable ? " · " + result.unreadable + " can’t be shown by this version" : "") +
    " · " +
    (result.enabled ? "Currently saving" : "Saving off until enabled");
  erase.disabled = !result.count;
}
function open() {
  manage().catch(problem);
}
export const profiles = {
  async enter() {
    state = await api("profile-state");
    if (state.locked) await choose();
  },
  async init(refresh, visitProjects) {
    refreshStatus = refresh;
    openProjects = visitProjects;
    const records = state.protected ? await transcripts.load() : [];
    sync();
    document.addEventListener("keydown", (event) => {
      if (
        state.protected &&
        (event.ctrlKey || event.metaKey) &&
        event.key.toLowerCase() === "l" &&
        !event.altKey &&
        !event.shiftKey
      ) {
        event.preventDefault();
        if (!event.repeat) lock().catch(problem);
      }
    });
    return records;
  },
  open,
  closingNotice,
  get protected() {
    return state.protected;
  },
};

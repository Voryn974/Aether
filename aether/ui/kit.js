import { icon } from "./icons.js";

const $ = (id) => document.getElementById(id);
const make = (tag, cls = "", ...children) => {
  const x = document.createElement(tag);
  if (cls) x.className = cls;
  x.append(...children.filter((c) => c !== null && c !== undefined));
  return x;
};
const box = (cls, ...items) => make("div", cls, ...items);
const row = (...items) => box("row", ...items);
const stack = (...items) => box("stack", ...items);
const para = (...items) => make("p", "", ...items);
const hint = (...items) => make("div", "hint", ...items);
const heading = (text) => make("h3", "", text);
const title = (text) => box("smalltitle", text);
const chip = (text, cls = "") => make("span", "chip " + cls, text);
const spacer = () => box("spacer");
function btn(label, glyph, onclick, cls = "secondary") {
  const x = make("button", cls, glyph ? icon(glyph, cls === "icon" ? 17 : 16) : null, label || null);
  x.type = "button";
  x.onclick = onclick;
  return x;
}
function tool(label, glyph, onclick) {
  const x = btn("", glyph, onclick, "icon");
  x.title = label;
  x.setAttribute("aria-label", label);
  return x;
}
function field(label, control) {
  return make("label", "field", make("span", "", label), control);
}
function input(placeholder = "", value = "", type = "text") {
  const x = make("input");
  x.type = type;
  x.placeholder = placeholder;
  x.value = value;
  x.autocomplete = "off";
  x.spellcheck = false;
  return x;
}
function options(menuElement, items, value) {
  menuElement.replaceChildren(
    ...items.map((item) =>
      Array.isArray(item) ? new Option(item[1], item[0]) : new Option(item, item),
    ),
  );
  if (value !== undefined && Array.from(menuElement.options).some((i) => i.value === value))
    menuElement.value = value;
  return menuElement;
}
function select(items, value) {
  return options(make("select"), items, value);
}
function format(n) {
  if (!Number.isFinite(n) || n <= 0) return n === 0 ? "0 B" : "Unknown";
  const i = Math.min(Math.floor(Math.log(n) / Math.log(1024)), 4);
  return Number((n / 1024 ** i).toFixed(1)) + " " + ["B", "KiB", "MiB", "GiB", "TiB"][i];
}
function group(items, active, change) {
  const bar = box("tabs");
  for (const [id, label, glyph] of items) {
    const b = btn(label, glyph, () => change(id), active === id ? "chosen" : "");
    b.setAttribute("aria-pressed", active === id);
    bar.append(b);
  }
  return bar;
}
function section(headingText, description, action = null) {
  return box("pagehead", box("grow", make("h2", "", headingText), para(description)), action);
}
function notice(text, glyph = "shield", cls = "") {
  return box("notice " + cls, icon(glyph), box("grow", text));
}
// Every tool that shows a model reply uses this when a length limit ended it early.
// Only downloaded models have an answer length the user can raise.
const longerAnswers = (provider) =>
  provider === "llama"
    ? " You can also allow longer answers for this model in Model library → Installed → Context and answer length."
    : "";
function cutOffNotice(
  provider = "",
  text = "This reply was cut off at the length limit and is incomplete.",
) {
  return notice(text + longerAnswers(provider), "help", "warn truncated");
}
const cutOffMark = "[This reply was cut off at the length limit and is incomplete.]";
let toastTimer;
function toast(message) {
  clearTimeout(toastTimer);
  const dest = $("dialog").open ? $("dialog-status") : $("toast");
  $("toast").hidden = true;
  dest.textContent = message;
  dest.hidden = false;
  toastTimer = setTimeout(() => (dest.hidden = true), 4700);
}
function problem(e) {
  toast(e?.message || "This action could not be completed.");
}
// Native close events arrive asynchronously. Settle the actual dialog now so
// a late event from a picker can never decide a newer confirmation.
let pendingConfirmation = null;
function finishConfirmation(accepted) {
  const resolve = pendingConfirmation;
  pendingConfirmation = null;
  resolve?.(accepted === true);
}
function closeModal(accepted = false) {
  if ($("dialog").open) $("dialog").close();
  finishConfirmation(accepted);
}
function modal(label, body, actions = [], cls = "") {
  finishConfirmation(false);
  const d = $("dialog");
  $("dialog-status").hidden = true;
  d.className = cls;
  $("dialogtitle").textContent = label;
  $("dialogbody").replaceChildren(body);
  actions = actions.filter(Boolean);
  $("dialogactions").replaceChildren(...actions);
  $("dialogactions").hidden = !actions.length;
  if (!d.open) d.showModal();
  $("dialogbody").scrollTop = 0;
}
function confirmAction(label, body, accept, style = "primary") {
  return new Promise((resolve) => {
    const yes = btn(
      accept,
      null,
      () => {
        if (pendingConfirmation === resolve) closeModal(true);
      },
      style,
    );
    modal(label, body, [btn("Cancel", null, closeModal), yes]);
    pendingConfirmation = resolve;
  });
}
$("close").onclick = closeModal;
$("dialog").onclick = (e) => {
  if (e.target === $("dialog")) {
    const r = e.target.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom)
      closeModal();
  }
};
$("dialog").addEventListener("cancel", (event) => {
  event.preventDefault();
  closeModal();
});
$("dialog").addEventListener("close", () => {
  if (!$("dialog").open) {
    finishConfirmation(false);
    $("dialogbody").replaceChildren();
    $("dialogactions").replaceChildren();
  }
});

export {
  $,
  make,
  box,
  row,
  stack,
  para,
  hint,
  heading,
  title,
  chip,
  spacer,
  btn,
  tool,
  field,
  input,
  options,
  select,
  format,
  group,
  section,
  notice,
  cutOffNotice,
  cutOffMark,
  longerAnswers,
  toast,
  problem,
  modal,
  closeModal,
  confirmAction,
};

// Ignore repeat activations while a dialog action is waiting on local storage.
export function commitButton(label, glyph, action, cls = "primary") {
  const save = btn(
    label,
    glyph,
    async () => {
      if (save.disabled) return;
      save.disabled = true;
      try {
        await action();
      } catch (error) {
        problem(error);
      } finally {
        save.disabled = false;
      }
    },
    cls,
  );
  return save;
}
export function numberField(value, min = 0, max = 100000, step = 1) {
  const control = input("", value, "number");
  Object.assign(control, { min, max, step, required: true });
  return control;
}
export function editArea(value, placeholder = "", max = 2000, rows = 3) {
  const el = make("textarea");
  Object.assign(el, { value, placeholder, maxLength: max, rows, spellcheck: false });
  return el;
}
export function requireValid(...controls) {
  return controls.flat().every((c) => c.reportValidity());
}

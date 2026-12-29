import { make, box, row, hint, input, spacer, heading } from "./kit.js";

// Effort controls reasoning only. A missing capability never changes output length
// or silently switches provider. The default delegates the choice to each API.
export function makeEffort(ctx, { provider, model, initial = "default", onChange } = {}) {
  const slider = input("", "0", "range");
  slider.className = "effort-slider";
  slider.setAttribute("aria-label", "Reasoning effort");
  const label = make("span", "effort-current");
  const details = hint("");
  const root = box("effort-control", row(heading("Effort"), spacer(), label), slider, details);
  let levels = ["default"];
  slider.min = "0";
  slider.step = "1";
  function update(emit) {
    const value = levels[+slider.value] || "default";
    label.textContent = value[0].toUpperCase() + value.slice(1);
    slider.setAttribute("aria-valuetext", label.textContent);
    if (emit) onChange?.(value);
  }
  function set(id, name, preferred) {
    const target = ctx.provider(id);
    const valid = target?.effort?.[name] || [];
    levels = ["default", ...valid];
    slider.max = String(Math.max(valid.length, 1));
    slider.disabled = !valid.length;
    slider.value = String(Math.max(0, levels.indexOf(preferred || "default")));
    root.classList.toggle("effort-fixed", !valid.length);
    details.textContent = valid.length
      ? "Higher effort may take longer and cost more. Support depends on the selected model."
      : target?.local
        ? "This local engine controls reasoning."
        : name
          ? "This model uses the provider default."
          : "Select a model to check available effort levels.";
    update(false);
    return root;
  }
  set(provider, model, initial);
  slider.oninput = () => update(true);
  slider.onchange = () => update(true);
  return { root, set, value: () => levels[Number(slider.value)] || "default" };
}

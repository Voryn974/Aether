import { $, box, btn, field, heading, hint, input, make, row, select, tool } from "./kit.js";
import { fonts, motionReason, palette } from "./theme-model.js";
import { initPresets } from "./theme-presets.js";

const roles = {
  accent: ["Primary accent", "--accent"],
  secondAccent: ["Secondary accent", "--pick-secondary"],
  canvasColor: ["Background", "--pick-canvas"],
  sidebarColor: ["Sidebar", "--pick-side"],
  panelColor: ["Panels", "--pick-panel"],
  fieldColor: ["Input fields", "--pick-field"],
  textColor: ["Main text", "--pick-text"],
  mutedColor: ["Secondary text", "--pick-muted"],
  borderColor: ["Borders", "--pick-edge"],
};
const roleName = (key) =>
  roles[key]?.[0] || (key === "panelAlpha" ? "Panel opacity" : "Sidebar opacity");

export function initThemeRenderer(root) {
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let active;
  function motion() {
    if (!active) return;
    const reason = motionReason(active, {
      reduced: reduced.matches,
      hidden: document.hidden,
      pixels: innerWidth * innerHeight * devicePixelRatio ** 2,
    });
    root.dataset.wallMotion = reason ? "none" : active.animation;
    const info = $("theme-motion-note");
    if (info)
      info.textContent =
        reason ||
        (active.animation === "none"
          ? "Background motion is off. It follows your system’s reduced-motion setting."
          : "Motion pauses when hidden or when reduced motion is on.");
  }
  reduced.addEventListener("change", motion);
  document.addEventListener("visibilitychange", motion);
  window.addEventListener("resize", motion);

  return (theme) => {
    active = theme;
    const colors = palette(theme);
    const { effective } = colors;
    for (const [key, [, variable]] of Object.entries(roles))
      root.style.setProperty(variable, effective[key]);
    root.toggleAttribute("data-theme-colors", colors.custom);
    root.toggleAttribute("data-theme-radius", theme.radius !== 16);
    root.toggleAttribute(
      "data-theme-type",
      theme.font !== "manrope" || theme.fontSize !== 14 || theme.leading !== 155,
    );
    root.dataset.themeSpacing = theme.spacing;
    root.dataset.wallFit = theme.wallFit;
    const variables = {
      "--theme-font": fonts[theme.font],
      "--theme-size": theme.fontSize + "px",
      "--theme-leading": theme.leading / 100,
      "--theme-radius": theme.radius + "px",
      "--theme-inner": Math.round(theme.radius * 0.65) + "px",
      "--theme-panels": effective.panelAlpha + "%",
      "--theme-sidebar": effective.sidebarAlpha + "%",
      "--wall-x": theme.wallX + "%",
      "--wall-y": theme.wallY + "%",
      "--wall-scale": theme.wallZoom / 100,
      "--wall-filter":
        "blur(" +
        theme.blur +
        "px)" +
        (theme.brightness === 100 ? "" : " brightness(" + theme.brightness + "%)") +
        (theme.saturation === 100 ? "" : " saturate(" + theme.saturation + "%)"),
      "--wall-vignette": theme.vignette / 100,
      "--wall-duration": 3600 / theme.speed + "s",
    };
    for (const [property, value] of Object.entries(variables)) root.style.setProperty(property, value);
    motion();
    return colors;
  };
}

function initTabs() {
  const names = {
    theme: "Theme",
    colors: "Colors",
    layout: "Layout",
    backdrop: "Backdrop",
    saved: "Saved",
  };
  const tabs = Object.keys(names);
  const selectTab = (value) => {
    for (const id of tabs) {
      const tab = $("tab-" + id);
      tab.setAttribute("aria-selected", String(id === value));
      tab.tabIndex = id === value ? 0 : -1;
      $("look-" + id).hidden = id !== value;
    }
    document.querySelector(".look-body").scrollTop = 0;
  };
  for (const [index, id] of tabs.entries()) {
    const tab = btn(
      names[id],
      null,
      () => {
        selectTab(id);
        tab.focus();
      },
      "look-tab",
    );
    tab.id = "tab-" + id;
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-controls", "look-" + id);
    tab.onkeydown = (event) => {
      if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const offset = event.key === "ArrowRight" ? 1 : -1;
      const next =
        event.key === "Home"
          ? tabs[0]
          : event.key === "End"
            ? tabs.at(-1)
            : tabs[(index + offset + tabs.length) % tabs.length];
      selectTab(next);
      $("tab-" + next).focus();
    };
    $("look-tabs").append(tab);
  }
  return () => selectTab("theme");
}

export function initThemeControls(ctx) {
  const home = initTabs();
  const presets = initPresets(ctx);
  const updates = [];
  const group = (name, ...children) => box("look-group", heading(name), ...children);

  function slider(key, title, min, max, unit = "%", step = 1) {
    const range = Object.assign(make("input"), { type: "range", id: "theme-" + key, min, max, step });
    const display = make("output");
    display.setAttribute("for", range.id);
    range.oninput = () => ctx.edit({ [key]: range.valueAsNumber }, key);
    range.onchange = ctx.end;
    updates.push((theme) => {
      range.value = theme[key];
      display.value = theme[key] + unit;
      range.setAttribute("aria-valuetext", display.value);
    });
    return make("label", "adjust", title, range, display);
  }
  function menu(key, title, choices) {
    const control = select(choices);
    control.id = "theme-" + key;
    control.onchange = () => ctx.edit({ [key]: control.value });
    updates.push((theme) => (control.value = theme[key]));
    return field(title, control);
  }
  function color(key) {
    const name = roleName(key);
    const picker = input("", "#ffffff", "color");
    picker.id = "pick-" + key;
    picker.setAttribute("aria-label", name + " picker");
    picker.oninput = () => ctx.edit({ [key]: picker.value }, key);
    picker.onchange = ctx.end;
    const hex = input("#RRGGBB");
    hex.id = "hex-" + key;
    hex.maxLength = 7;
    hex.setAttribute("aria-label", name + " hexadecimal value");
    const reset = tool("Reset " + name.toLowerCase(), "undo", () =>
      ctx.edit({ [key]: ctx.defaults()[key] }),
    );
    const dot = make("label", "theme-dot", picker);
    const label = make("span", "", name);
    const control = box("theme-color", dot, label, hex, reset);
    const valid = () => /^#?[a-f0-9]{6}$/i.test(hex.value);
    hex.oninput = () => {
      if (valid()) ctx.edit({ [key]: "#" + hex.value.slice(-6).toLowerCase() }, "hex-" + key);
    };
    hex.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        hex.blur();
      }
    };
    hex.onblur = () => {
      ctx.end();
      if (!ctx.current()) return;
      if (!valid()) ctx.note("Use six figures, such as #48B49C. The previous color was kept.");
      hex.value = picker.value.toUpperCase();
    };
    updates.push((theme, result) => {
      const actual = result.effective[key];
      picker.value = theme[key] || actual;
      if (document.activeElement !== hex) hex.value = picker.value.toUpperCase();
      dot.style.setProperty("--picked", picker.value);
      reset.disabled = theme[key] === ctx.defaults()[key];
      label.classList.toggle("adjusted", result.changed.includes(key));
      control.title = "Displayed color " + actual.toUpperCase();
    });
    return control;
  }

  const badge = box("theme-ratio");
  const corrections = hint();
  $("look-colors").append(
    box(
      "look-group",
      row(heading("Contrast protection"), badge),
      hint(
        "Aether keeps your original picks and adjusts the displayed shades for the selected mode. Reset a color to follow the theme.",
      ),
      corrections,
    ),
    group("Highlights", color("accent"), color("secondAccent")),
    group(
      "Surfaces",
      color("canvasColor"),
      color("sidebarColor"),
      color("panelColor"),
      color("fieldColor"),
    ),
    group("Text & edges", color("textColor"), color("mutedColor"), color("borderColor")),
  );
  const opacityInfo = hint();
  $("look-layout").append(
    box(
      "look-group",
      box(
        "theme-type-sample",
        make("strong", "", "A quiet workspace"),
        make(
          "p",
          "",
          "A preview of your font size and line spacing. Change them to suit the way you read.",
        ),
      ),
    ),
    group(
      "Typography",
      menu("font", "Typeface", [
        ["manrope", "Manrope · Built in"],
        ["system", "System sans serif"],
        ["serif", "Serif"],
        ["mono", "Monospace"],
      ]),
      slider("fontSize", "Text size", 12, 18, " px"),
      slider("leading", "Line spacing", 125, 200),
    ),
    group(
      "Shape & spacing",
      menu("spacing", "Density", [
        ["compact", "Compact"],
        ["regular", "Comfortable"],
        ["airy", "Spacious"],
      ]),
      slider("radius", "Corner radius", 0, 28, " px"),
    ),
    group(
      "Surface opacity",
      slider("panelAlpha", "Panels", 65, 100),
      slider("sidebarAlpha", "Sidebar", 65, 100),
      opacityInfo,
    ),
  );

  const notice = hint("Choose a visible background in Theme to preview these effects.");
  const note = hint();
  note.id = "theme-motion-note";
  $("look-backdrop").append(
    box("look-group", notice, box("theme-wall-preview", box("theme-wall-image"))),
    group(
      "Position",
      menu("wallFit", "Sizing", [
        ["cover", "Fill window"],
        ["contain", "Fit entire image"],
        ["stretch", "Stretch to window"],
      ]),
      slider("wallZoom", "Zoom", 100, 180),
      slider("wallX", "Horizontal", 0, 100),
      slider("wallY", "Vertical", 0, 100),
    ),
    group(
      "Image effects",
      slider("strength", "Strength", 0, 100),
      slider("blur", "Blur", 0, 24, " px"),
      slider("brightness", "Brightness", 40, 150),
      slider("saturation", "Saturation", 0, 180),
      slider("vignette", "Vignette", 0, 85),
    ),
    group(
      "Motion",
      menu("animation", "Background animation", [
        ["none", "Off"],
        ["drift", "Gentle drift"],
        ["pan", "Slow pan"],
        ["breathe", "Breathing zoom"],
      ]),
      slider("speed", "Speed", 25, 200),
      note,
    ),
  );
  return {
    open() {
      home();
      presets.open();
    },
    close: presets.clear,
    refresh(theme, colors) {
      for (const update of updates) update(theme, colors);
      badge.textContent = colors.ratio.toFixed(1) + "∶1";
      corrections.hidden = !colors.changed.length;
      corrections.textContent = colors.changed.length
        ? "Adjusted · " + colors.changed.map(roleName).join(", ")
        : "";
      const { panelAlpha, sidebarAlpha } = colors.effective;
      opacityInfo.textContent = colors.changed.some((key) => key.endsWith("Alpha"))
        ? "For readability, panels display at " +
          panelAlpha +
          "% and the sidebar at " +
          sidebarAlpha +
          "%."
        : "Opacity affects the surfaces behind text. Dialogs stay solid.";
      notice.hidden =
        theme.background !== "plain" && theme.mode !== "transparent" && theme.strength > 0;
      $("theme-speed").disabled = theme.animation === "none";
      presets.refresh(theme);
    },
  };
}

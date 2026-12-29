// Color math, transfer rules and bounded edit history. No DOM or network access.
const dark = {
  canvasColor: "#0b0c11",
  panelColor: "#181a24",
  sidebarColor: "#101117",
  fieldColor: "#0e1016",
  textColor: "#f4f5fb",
  mutedColor: "#a0a3b4",
  borderColor: "#30333f",
  secondAccent: "#8bc6ff",
};
const light = {
  canvasColor: "#f1f3fa",
  panelColor: "#ffffff",
  sidebarColor: "#f7f8fd",
  fieldColor: "#f6f7fc",
  textColor: "#191c30",
  mutedColor: "#515872",
  borderColor: "#c9cedd",
  secondAccent: "#245e9d",
};
const black = "#000000";
const white = "#ffffff";
const channels = (hex) =>
  hex
    .slice(1)
    .match(/../g)
    .map((value) => parseInt(value, 16));

export function luminance(hex) {
  return channels(hex).reduce((sum, channel, i) => {
    const c = channel / 255;
    const linear = c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    return sum + [0.2126, 0.7152, 0.0722][i] * linear;
  }, 0);
}

export function contrast(a, b) {
  const l = luminance(a),
    r = luminance(b);
  return (Math.max(l, r) + 0.05) / (Math.min(l, r) + 0.05);
}

function mix(hex, target, fraction) {
  const end = channels(target);
  return (
    "#" +
    channels(hex)
      .map((value, i) =>
        Math.round(value + (end[i] - value) * fraction)
          .toString(16)
          .padStart(2, "0"),
      )
      .join("")
  );
}

function adjust(hex, target, passes) {
  if (passes(hex)) return hex;
  let low = 0,
    high = 1;
  for (let i = 0; i < 10; i++) {
    const middle = (low + high) / 2;
    if (passes(mix(hex, target, middle))) high = middle;
    else low = middle;
  }
  return mix(hex, target, high);
}

export function palette(theme) {
  // Keep the mode's foreground direction and retain each requested hue as
  // far as possible. Store original picks so changing modes remains reversible.
  const pale = theme.mode === "light";
  const target = pale ? black : white;
  const surface = pale ? white : black;
  const defaults = pale ? light : dark;
  const effective = { accent: theme.accent.toLowerCase() };
  const changed = [];
  for (const key of Object.keys(defaults)) effective[key] = (theme[key] || defaults[key]).toLowerCase();

  const surfaces = [];
  for (const key of ["canvasColor", "fieldColor", "sidebarColor", "panelColor"]) {
    const color = effective[key];
    effective[key] = adjust(color, surface, (value) => contrast(value, target) >= 7);
    if (effective[key] !== color) changed.push(key);
    surfaces.push(effective[key]);
  }

  // Account for the worst contrasting desktop pixel behind each translucent
  // panel. Raise the requested opacity only if no readable foreground exists.
  for (const [color, key] of [
    ["panelColor", "panelAlpha"],
    ["sidebarColor", "sidebarAlpha"],
  ]) {
    let alpha = theme[key];
    const composite = () => mix(target, effective[color], alpha / 100);
    while (alpha < 100 && contrast(composite(), target) < 4.65) alpha++;
    effective[key] = alpha;
    if (alpha !== theme[key]) changed.push(key);
    surfaces.push(composite());
  }
  const hardest = surfaces.reduce((a, b) => (contrast(a, target) < contrast(b, target) ? a : b));
  for (const key of ["textColor", "mutedColor", "accent", "secondAccent", "borderColor"]) {
    if (key === "borderColor" && !theme[key]) continue;
    const color = effective[key];
    const threshold = key === "borderColor" ? 3 : 4.5;
    effective[key] = adjust(
      color,
      target,
      (value) =>
        (pale ? luminance(value) < luminance(hardest) : luminance(value) > luminance(hardest)) &&
        contrast(value, hardest) >= threshold,
    );
    if (effective[key] !== color && theme[key]) changed.push(key);
  }
  return {
    effective,
    changed,
    ratio: contrast(effective.textColor, hardest),
    surfaces,
    custom:
      Object.keys(defaults).some((key) => theme[key]) ||
      theme.panelAlpha !== 95 ||
      theme.sidebarAlpha !== 92,
  };
}

export const fonts = {
  manrope: "Manrope, system-ui, sans-serif",
  system: "system-ui, sans-serif",
  serif: "Georgia, 'Times New Roman', serif",
  mono: "ui-monospace, 'SFMono-Regular', Consolas, monospace",
};

export const starters = [
  { name: "Alpine", mode: "dark", background: "alpine", accent: "#a79bff" },
  {
    name: "Tidepool",
    mode: "dark",
    background: "silk",
    accent: "#71dfc0",
    secondAccent: "#85e1fa",
    canvasColor: "#061816",
    sidebarColor: "#0b211e",
    panelColor: "#102925",
    fieldColor: "#081b19",
    strength: 53,
    radius: 20,
  },
  {
    name: "Parchment",
    mode: "light",
    background: "plain",
    accent: "#894c29",
    canvasColor: "#f5efdf",
    sidebarColor: "#f0e5cd",
    panelColor: "#fffaf0",
    fieldColor: "#fbf3e5",
    textColor: "#342821",
    mutedColor: "#6c5543",
    secondAccent: "#704539",
    font: "serif",
    leading: 175,
    radius: 9,
  },
  {
    name: "Afterglow",
    mode: "dark",
    background: "dusk",
    accent: "#f6ad99",
    canvasColor: "#1a1021",
    sidebarColor: "#22142c",
    panelColor: "#281b31",
    fieldColor: "#160e1c",
    secondAccent: "#f39ad9",
    vignette: 45,
    strength: 62,
  },
];

export function expand(settings, extraDefaults) {
  const { theme, presets = [], ...base } = settings;
  return { ...base, ...extraDefaults, ...theme, presets };
}

const pick = (values, keys) => Object.fromEntries(Object.keys(keys).map((key) => [key, values[key]]));

export function pack(values, baseDefaults, extraDefaults) {
  const settings = pick(values, baseDefaults);
  if (settings.background !== "custom") settings.image = "";
  if (values.presets.length || Object.keys(extraDefaults).some((k) => values[k] !== extraDefaults[k])) {
    settings.theme = pick(values, extraDefaults);
    settings.presets = values.presets;
  }
  return settings;
}

// Use an allowlist when constructing a share file, even if the editor later
// gains temporary UI fields. The desktop independently validates this object.
export function portable(values, baseDefaults, extraDefaults) {
  const base = { ...baseDefaults };
  delete base.image;
  const settings = { ...pick(values, base), ...pick(values, extraDefaults) };
  if (settings.background === "custom") settings.background = "plain";
  return settings;
}

export function editHistory() {
  const past = [],
    future = [];
  let lastControl = "";
  function remember(stack, value) {
    stack.push(value);
    if (stack.length > 30) stack.shift();
    // Repeated sliders share the same raster string. Keep at most one previous
    // image per stack so replacing several 10 MiB wallpapers remains bounded.
    if (value.image) {
      const last = stack.findLastIndex((e) => e.image && e.image !== value.image);
      if (last >= 0) stack.splice(0, last + 1);
    }
  }
  return {
    record(previous, control = "") {
      if (!control || control !== lastControl) remember(past, previous);
      lastControl = control;
      future.length = 0;
    },
    end() {
      lastControl = "";
    },
    move(current, redo = false) {
      const source = redo ? future : past;
      if (!source.length) return current;
      remember(redo ? past : future, current);
      lastControl = "";
      return source.pop();
    },
    clear() {
      lastControl = "";
      past.length = future.length = 0;
    },
    canUndo: () => !!past.length,
    canRedo: () => !!future.length,
  };
}

export function motionReason(theme, { reduced, hidden, pixels }) {
  if (theme.animation === "none") return "";
  if (reduced) return "Your system prefers reduced motion.";
  if (hidden) return "The window is hidden.";
  if (theme.mode === "transparent" || theme.background === "plain" || !theme.strength)
    return "Select a visible background to animate it.";
  if (theme.blur > 12) return "Reduce image blur to 12 px or less to animate.";
  if (pixels > 9000000) return "Motion pauses above nine million display pixels to save power.";
  return "";
}

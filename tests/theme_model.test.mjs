import assert from "node:assert/strict";
import test from "node:test";
import {
  contrast,
  editHistory,
  expand,
  motionReason,
  pack,
  palette,
  portable,
  starters,
} from "../aether/ui/theme-model.js";

const basic = Object.freeze({
  mode: "dark",
  accent: "#a79bff",
  opacity: 65,
  strength: 80,
  background: "alpine",
  blur: 0,
  motion: true,
  image: "",
});
const extra = Object.freeze({
  panelAlpha: 95,
  sidebarAlpha: 92,
  font: "manrope",
  radius: 16,
  animation: "none",
  canvasColor: "",
  panelColor: "",
  fieldColor: "",
  sidebarColor: "",
  textColor: "",
  borderColor: "",
  mutedColor: "",
  secondAccent: "",
});
const defaults = expand(basic, extra);

test("unmodified legacy settings retain their shape and get in-memory defaults", () => {
  assert.equal(defaults.animation, "none");
  assert.deepEqual(defaults.presets, []);
  assert.deepEqual(pack(defaults, basic, extra), basic);
  const values = { ...defaults, radius: 0, sidebarAlpha: 100 };
  const saved = pack(values, basic, extra);
  assert.equal(saved.theme.radius, 0);
  assert.equal(saved.theme.sidebarAlpha, 100);
  assert.deepEqual(expand(saved, extra), values);
});

test("share and preset fields exclude active custom rasters, labels and future application fields", () => {
  const active = {
    ...defaults,
    background: "custom",
    image: "private",
    font: "mono",
    presets: [{ name: "private" }],
    path: "private",
    prompt: "private",
    preview: "private",
  };
  const shared = portable(active, basic, extra);
  assert.equal(shared.background, "plain");
  assert.equal(shared.font, "mono");
  assert.equal("image" in shared || "presets" in shared, false);
  assert.equal(JSON.stringify(shared).includes("private"), false);
  const saved = pack(active, basic, extra);
  assert.equal(saved.image, "private");
  assert.equal("path" in saved, false);
  assert.equal(pack({ ...active, background: "alpine" }, basic, extra).image, "");
});

test("light and dark starters preserve the requested hues and leave original picks untouched", () => {
  assert.equal(starters.length, 4);
  for (const s of starters) {
    const settings = Object.freeze({ ...defaults, ...s });
    const { effective, ratio } = palette(settings);
    assert.equal(effective.accent, settings.accent);
    assert.ok(ratio >= 4.5);
  }
  assert.equal(palette(defaults).custom, false);
  assert.equal(contrast("#000000", "#ffffff"), 21);
  assert.equal(contrast("#000000", "#000000"), 1);
  assert.equal(palette({ ...defaults, mode: "light" }).effective.textColor, "#191c30");
});

test("guarded text, accent and border colors survive extreme color and transparency combinations", () => {
  const extremes = ["#000000", "#ffffff", "#0000ff", "#ff0000", "#00ff00", "#787878", "#ffd62a"];
  // The same input can be valid in one mode and completely unreadable in another.
  for (const mode of ["dark", "light", "semi", "transparent"])
    for (const panelColor of extremes)
      for (const textColor of extremes)
        for (const alpha of [65, 81, 100]) {
          const state = Object.freeze({
            ...defaults,
            mode,
            textColor,
            accent: textColor,
            secondAccent: textColor,
            borderColor: textColor,
            mutedColor: textColor,
            panelColor,
            sidebarColor: panelColor,
            fieldColor: panelColor,
            canvasColor: textColor,
            panelAlpha: alpha,
            sidebarAlpha: alpha,
          });
          const { effective, surfaces, ratio } = palette(state);
          assert.equal(surfaces.length, 6);
          assert.ok(effective.panelAlpha >= alpha && effective.sidebarAlpha >= alpha);
          assert.ok(ratio >= 4.5);
          for (const color of surfaces) {
            for (const key of ["textColor", "mutedColor", "accent", "secondAccent"])
              assert.ok(contrast(effective[key], color) >= 4.5);
            assert.ok(contrast(effective.borderColor, color) >= 3);
          }
        }
});

test("motion is opt-in and pauses on user preference, hidden windows, heavy filters and large displays", () => {
  const state = { ...defaults, animation: "pan" };
  const active = { reduced: false, hidden: false, pixels: 3840 * 2160 };
  assert.equal(motionReason(state, active), "");
  assert.equal(motionReason(defaults, { reduced: true }), "");
  for (const props of [{ hidden: true }, { reduced: true }, { pixels: 9_000_001 }])
    assert.ok(motionReason(state, { ...active, ...props }));
  for (const props of [{ mode: "transparent" }, { blur: 13 }, { strength: 0 }, { background: "plain" }])
    assert.ok(motionReason({ ...state, ...props }, active));
});

test("coalesced slider gestures, redo invalidation, history limits and released raster history", () => {
  const history = editHistory();
  let state = defaults;
  const edit = (props, group) => {
    history.record(state, group);
    state = { ...state, ...props };
  };
  edit({ radius: 7 }, "radius");
  edit({ radius: 12 }, "radius");
  history.end();
  edit({ radius: 0 }, "radius");
  state = history.move(state);
  assert.equal(state.radius, 12);
  state = history.move(state);
  assert.equal(state.radius, 16);
  assert.equal(history.canUndo(), false);
  state = history.move(state, true);
  assert.equal(state.radius, 12);
  edit({ radius: 5 });
  assert.equal(history.canRedo(), false);
  for (let n = 0; n < 50; n++) edit({ strength: n });
  let count = 0;
  while (history.canUndo()) {
    state = history.move(state);
    count++;
  }
  assert.equal(count, 30);
  history.clear();
  assert.equal(history.canRedo(), false);
  edit({ image: "first" });
  edit({ image: "second" });
  edit({ image: "third" });
  state = history.move(state);
  assert.equal(state.image, "second");
  assert.equal(history.canUndo(), false);
  history.clear();
  assert.equal(history.canRedo(), false);
});

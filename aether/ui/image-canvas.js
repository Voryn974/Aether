// Session-local drawing surfaces. Only a flattened PNG leaves the canvas.
import {
  box,
  btn,
  closeModal,
  commitButton,
  field,
  hint,
  input,
  make,
  modal,
  select,
  spacer,
  stack,
  toast,
} from "./kit.js";

const clamp = (n, max) => Math.max(0, Math.min(max, n));

function canvas(width, height) {
  return Object.assign(make("canvas"), { width, height });
}

function surface(width, height, label) {
  const view = canvas(width, height);
  view.tabIndex = 0;
  view.setAttribute("aria-label", label);
  view.className = "edit-canvas";
  const frame = box("edit-frame", view);
  const zoom = select(
    [
      ["1", "Fit"],
      ["2", "2×"],
      ["3", "3×"],
    ],
    "1",
  );
  zoom.setAttribute("aria-label", "Canvas zoom");
  const resize = () => {
    // Size against the containing frame. Its height is independent of the
    // canvas, so resizing never feeds back into the dialog's layout.
    const scale = Number(zoom.value) * 100;
    view.style.width = "min(" + scale + "cqw, " + (scale * width) / height + "cqh)";
  };
  zoom.onchange = resize;
  resize();
  return { view, frame, zoom };
}

function wire(view, { start, move, stop, key }) {
  function position(event) {
    const r = view.getBoundingClientRect();
    return [
      clamp(((event.clientX - r.x) * view.width) / r.width, view.width),
      clamp(((event.clientY - r.y) * view.height) / r.height, view.height),
    ];
  }
  let active = null;
  view.onpointerdown = (e) => {
    if (active !== null || e.button !== 0) return;
    e.preventDefault();
    view.focus({ preventScroll: true });
    active = e.pointerId;
    if (view.hasPointerCapture(e.pointerId) || e.isTrusted) view.setPointerCapture(e.pointerId);
    start(position(e));
  };
  view.onpointermove = (e) => {
    if (active === null || active === e.pointerId) move(position(e), active !== null);
  };
  view.onpointerup =
    view.onpointercancel =
    view.onlostpointercapture =
      (e) => {
        if (active === e.pointerId) {
          active = null;
          stop();
        }
      };
  view.onkeydown = (e) => {
    const changes = {
      ArrowLeft: [-1, 0],
      ArrowRight: [1, 0],
      ArrowUp: [0, -1],
      ArrowDown: [0, 1],
      " ": [0, 0],
    };
    if (!Object.hasOwn(changes, e.key) || active !== null) return;
    e.preventDefault();
    key(...changes[e.key].map((v) => v * (e.shiftKey ? 16 : 2)));
  };
}

function range(title, initial, low, high, changed) {
  const slider = Object.assign(input("", "", "range"), {
    min: low,
    max: high,
    step: 1,
    value: initial,
  });
  const label = make("span", "", title + " · " + initial + " px");
  slider.oninput = () => {
    label.textContent = title + " · " + slider.value + " px";
    changed(slider.valueAsNumber);
  };
  return field(label, slider);
}

function circle(ctx, x, y, r, fill) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  if (fill) {
    ctx.fillStyle = fill;
    ctx.fill();
  } else ctx.stroke();
}

function stroke(ctx, [x, y], [u, v], colour, size) {
  ctx.strokeStyle = colour;
  ctx.lineCap = "round";
  ctx.lineWidth = size;
  ctx.beginPath();
  ctx.moveTo(x, y);
  ctx.lineTo(u, v);
  ctx.stroke();
}

function show(title, stage, tools, description, controls, save) {
  const header = box("row wrap edit-canvas-tools", ...tools, spacer(), stage.zoom);
  const body = stack(header, stage.frame, controls, hint(description));
  body.classList.add("edit-canvas-body");
  modal(title, body, [btn("Cancel", null, closeModal), save], "edit-board");
  stage.view.focus();
}

export function paintMask(source, recipe, apply) {
  const ratio =
    Math.min(1536, Math.max(512, Math.max(source.width, source.height))) /
    Math.max(source.width, source.height);
  const w = Math.max(1, Math.round(source.width * ratio)),
    h = Math.max(1, Math.round(source.height * ratio));
  const stage = surface(w, h, "Paint mask. Arrow keys move, Space paints.");
  const layer = canvas(w, h),
    tint = canvas(w, h);
  const ink = layer.getContext("2d"),
    overlay = tint.getContext("2d");
  const view = stage.view.getContext("2d");
  const base = make("img");
  const history = structuredClone(recipe?.strokes || []);
  const redo = [];
  let size = Math.max(10, Math.round(Math.min(w, h) * 0.1));
  let soften = recipe?.soften ?? 4;
  let erase = false,
    cursor = [w / 2, h / 2],
    active = null;
  const brush = btn("Brush", "edit", () => pick(false), "size-option");
  const rubber = btn("Erase", null, () => pick(true), "size-option");
  const undo = btn(
    "Undo",
    "undo",
    () => {
      redo.push(history.pop());
      rebuild();
    },
    "subtle",
  );
  const again = btn(
    "Redo",
    null,
    () => {
      history.push(redo.pop());
      rebuild();
    },
    "subtle",
  );
  const reset = btn(
    "Clear",
    "trash",
    () => {
      add({ clear: true });
      rebuild();
    },
    "subtle",
  );
  const invert = Object.assign(input("", "", "checkbox"), { checked: recipe?.invert || false });
  invert.onchange = preview;
  function pick(value) {
    erase = value;
    brush.setAttribute("aria-pressed", String(!erase));
    rubber.setAttribute("aria-pressed", String(erase));
    preview();
  }
  function add(action) {
    if (history.length >= 160) {
      toast("Use Undo before adding another stroke.");
      return false;
    }
    history.push(action);
    redo.length = 0;
    return true;
  }
  function mark(action, from, to) {
    ink.globalCompositeOperation = action.erase ? "destination-out" : "source-over";
    if (from === to) circle(ink, ...to, action.size / 2, "white");
    else stroke(ink, from, to, "white", action.size);
  }
  function rebuild() {
    ink.clearRect(0, 0, w, h);
    for (const entry of history) {
      if (entry.clear) {
        ink.clearRect(0, 0, w, h);
        continue;
      }
      for (let i = 0; i < entry.points.length; i++)
        mark(entry, entry.points[i - 1] || entry.points[i], entry.points[i]);
    }
    preview();
  }
  function alpha(ctx, soft) {
    ctx.clearRect(0, 0, w, h);
    ctx.save();
    if (invert.checked) {
      ctx.fillStyle = "white";
      ctx.fillRect(0, 0, w, h);
      ctx.globalCompositeOperation = "destination-out";
    }
    if (soft && soften) ctx.filter = "blur(" + soften + "px)";
    ctx.drawImage(layer, 0, 0);
    ctx.restore();
  }
  function preview() {
    undo.disabled = history.length === 0;
    reset.disabled = undo.disabled;
    again.disabled = redo.length === 0;
    view.clearRect(0, 0, w, h);
    if (base.naturalWidth) view.drawImage(base, 0, 0, w, h);
    alpha(overlay, !active);
    overlay.save();
    overlay.globalCompositeOperation = "source-in";
    overlay.fillStyle = "#a477ff";
    overlay.fillRect(0, 0, w, h);
    overlay.restore();
    view.globalAlpha = 0.67;
    view.drawImage(tint, 0, 0);
    view.globalAlpha = 1;
    view.strokeStyle = "#111827";
    view.lineWidth = 3;
    circle(view, ...cursor, size / 2);
    view.strokeStyle = "white";
    view.lineWidth = 1;
    circle(view, ...cursor, size / 2);
  }
  function start(point) {
    const action = { size, erase, points: [point] };
    if (!add(action)) return;
    active = action;
    cursor = point;
    mark(action, point, point);
    preview();
  }
  function stop() {
    active = null;
    preview();
  }
  wire(stage.view, {
    start,
    stop,
    move(point, down) {
      cursor = point;
      if (down && active && active.points.length < 1500) {
        mark(active, active.points.at(-1), point);
        active.points.push(point);
      }
      preview();
    },
    key(dx, dy) {
      if (!dx && !dy) {
        start(cursor);
        stop();
        return;
      }
      cursor = [clamp(cursor[0] + dx, w), clamp(cursor[1] + dy, h)];
      preview();
    },
  });
  const save = commitButton("Use mask", "check", async () => {
    const result = canvas(w, h);
    const ctx = result.getContext("2d");
    alpha(ctx, true);
    const pixels = ctx.getImageData(0, 0, w, h).data;
    if (!pixels.some((value, i) => i % 4 === 3 && value > 0))
      return toast("Paint the area you want to edit.");
    ctx.globalCompositeOperation = "destination-over";
    ctx.fillStyle = "black";
    ctx.fillRect(0, 0, w, h);
    await apply(result, { strokes: structuredClone(history), soften, invert: invert.checked });
  });
  save.id = "studio-use-mask";
  const controls = box(
    "edit-brush-controls",
    range("Brush size", size, 2, Math.max(size, Math.min(420, Math.round(Math.min(w, h) / 2))), (v) => {
      size = v;
      preview();
    }),
    range("Feather", soften, 0, 32, (v) => {
      soften = v;
      preview();
    }),
    make("label", "row", invert, "Invert"),
  );
  base.onload = preview;
  base.src = source.url;
  show(
    "Paint an edit mask",
    stage,
    [brush, rubber, undo, again, reset],
    "Purple marks what will change. Drag to paint or use the arrow keys and Space. Hold Shift for larger moves.",
    controls,
    save,
  );
  pick(false);
  rebuild();
}

// Standard 18-point pose map. Edit joints directly, with no camera, analysis
// service, downloaded detectors or custom pose-estimation nodes.
const joints = [
  "Nose",
  "Neck",
  "Right shoulder",
  "Right elbow",
  "Right wrist",
  "Left shoulder",
  "Left elbow",
  "Left wrist",
  "Right hip",
  "Right knee",
  "Right ankle",
  "Left hip",
  "Left knee",
  "Left ankle",
  "Right eye",
  "Left eye",
  "Right ear",
  "Left ear",
];
const bones = [
  [1, 2],
  [1, 5],
  [2, 3],
  [3, 4],
  [5, 6],
  [6, 7],
  [1, 8],
  [8, 9],
  [9, 10],
  [1, 11],
  [11, 12],
  [12, 13],
  [1, 0],
  [0, 14],
  [14, 16],
  [0, 15],
  [15, 17],
];
function pose(name) {
  const body = [
    [256, 58],
    [256, 114],
    [193, 118],
    [170, 195],
    [162, 265],
    [319, 118],
    [342, 195],
    [350, 265],
    [215, 269],
    [206, 366],
    [194, 466],
    [297, 269],
    [306, 366],
    [318, 466],
    [242, 48],
    [270, 48],
    [221, 59],
    [291, 59],
  ];
  if (name === "Reach") {
    body[6] = [369, 85];
    body[7] = [428, 36];
    body[3] = [158, 182];
    body[4] = [212, 240];
  }
  if (name === "Stride") {
    body[9] = [151, 349];
    body[10] = [113, 448];
    body[12] = [359, 354];
    body[13] = [416, 459];
    body[3] = [144, 167];
    body[4] = [84, 120];
    body[6] = [395, 191];
    body[7] = [345, 262];
  }
  if (name === "Seated") {
    body[9] = [134, 278];
    body[10] = [110, 386];
    body[12] = [345, 271];
    body[13] = [365, 392];
    body[4] = [159, 261];
    body[7] = [329, 253];
  }
  return body;
}

export function drawPose(recipe, apply) {
  const stage = surface(512, 512, "Pose guide. Drag joints, or select a joint and use the arrow keys.");
  const map = canvas(512, 512);
  const view = stage.view.getContext("2d");
  const points = structuredClone(recipe?.points || pose("Stand"));
  const joint = select(
    joints.map((name, i) => [String(i), name]),
    "7",
  );
  const back = [],
    forward = [];
  const undo = btn(
    "Undo",
    "undo",
    () => {
      forward.push(points.slice());
      replace(back.pop());
    },
    "subtle",
  );
  const again = btn(
    "Redo",
    null,
    () => {
      back.push(points.slice());
      replace(forward.pop());
    },
    "subtle",
  );
  function replace(next) {
    points.splice(0, points.length, ...next);
    draw();
  }
  function remember() {
    back.push(points.slice());
    if (back.length > 100) back.shift();
    forward.length = 0;
  }
  function draw() {
    undo.disabled = !back.length;
    again.disabled = !forward.length;
    const ctx = map.getContext("2d");
    ctx.fillStyle = "black";
    ctx.fillRect(0, 0, 512, 512);
    bones.forEach(([i, j], n) => stroke(ctx, points[i], points[j], "hsl(" + 20 * n + " 100% 32%)", 8));
    points.forEach(([x, y], i) => circle(ctx, x, y, 5, "hsl(" + 20 * i + " 100% 50%)"));
    view.drawImage(map, 0, 0);
    view.lineWidth = 2;
    view.strokeStyle = "white";
    circle(view, ...points[joint.value], 11);
  }
  const change = (p) => {
    points[joint.value] = p;
    draw();
  };
  wire(stage.view, {
    start([x, y]) {
      const distance = points.map(([u, v]) => Math.hypot(x - u, y - v));
      joint.value = String(distance.indexOf(Math.min(...distance)));
      remember();
      change([x, y]);
    },
    move(point, down) {
      if (down) change(point);
    },
    stop: draw,
    key(dx, dy) {
      const [x, y] = points[joint.value];
      remember();
      change([clamp(x + dx, 511), clamp(y + dy, 511)]);
    },
  });
  joint.onchange = () => {
    draw();
    stage.view.focus();
  };
  const presets = ["Stand", "Reach", "Stride", "Seated"].map((name) =>
    btn(
      name,
      null,
      () => {
        remember();
        replace(pose(name));
      },
      "size-option",
    ),
  );
  const save = commitButton("Use pose", "check", () => apply(map, { points: structuredClone(points) }));
  save.id = "studio-use-pose";
  show(
    "Draw a pose",
    stage,
    [...presets, undo, again],
    "Drag a joint or use the arrow keys. An OpenPose-compatible ControlNet follows this guide. No camera or pose detector is used.",
    box("row wrap", field("Selected joint", joint), spacer(), hint("512 × 512 · OpenPose guide")),
    save,
  );
  draw();
}

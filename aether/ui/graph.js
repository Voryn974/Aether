// Canvas displays only the Markdown index, never note bodies or executable content.
import { box, make, btn, tool, input, select, hint, toast } from "./kit.js";
import { groupFor, layout, neighborhood } from "./graph-layout.js";

const palettes = {
  dark: ["#a89aff", "#5dd9e4", "#f4b177", "#7cdbac", "#ed92bf", "#8cbdff", "#f9d36d"],
  light: ["#6754bb", "#007888", "#ab580e", "#147748", "#ab3475", "#295da3", "#96660d"],
};
const clamp = (v, min, max) => Math.min(max, Math.max(min, v));
const identifier = (n) => [n.folder, n.title].filter(Boolean).join("/");
const matches = (n, q) =>
  !q || [identifier(n), ...n.tags.map((t) => "#" + t)].some((v) => v.toLocaleLowerCase().includes(q));
const short = (str, length) => (str.length > length ? str.slice(0, length - 1) + "…" : str);
export function graphView({ onRead, onLink, onInclude, example = false }) {
  const canvas = make("canvas", "graph-canvas");
  canvas.setAttribute(
    "aria-label",
    "Linked notes. Arrow keys move the highlight. Enter opens the note. Use plus and minus to zoom.",
  );
  canvas.tabIndex = 0;
  const ctx = canvas.getContext("2d", { alpha: true });
  const search = input("Find a note, folder or #tag", "", "search");
  search.id = "graph-search";
  search.setAttribute("aria-label", "Find a graph node");
  search.maxLength = 256;
  const results = box("graph-matches");
  results.hidden = true;
  const mode = select(
    [
      ["0", "Entire vault"],
      ["1", "Direct links"],
      ["2", "Two hops"],
    ],
    "0",
  );
  mode.id = "graph-depth";
  mode.setAttribute("aria-label", "Graph neighborhood");
  const tally = hint("");
  tally.classList.add("graph-tally");
  const legend = box("graph-legend");
  const hoverText = hint("");
  hoverText.classList.add("graph-hint");
  const linksOnly = Object.assign(make("input"), { type: "checkbox" });
  linksOnly.id = "graph-linked";
  const linkBtn = btn("Link notes", "link", () => toggleLink(), "secondary");
  linkBtn.id = "graph-link";
  const choose = btn("Include", "plus", () => onInclude?.(current), "secondary");
  choose.id = "graph-include";
  const zoomLabel = btn("100%", null, () => fit(), "graph-zoom");
  zoomLabel.title = "Fit all visible notes";
  const reset = tool("Reset layout", "refresh", () => rebuild());
  const expand = tool("Expand graph", "expand", () => wide());
  expand.id = "graph-expand";
  const zoomTools = box(
    "graph-zoomtools",
    tool("Zoom out", "minus", () => zoomAt(0.8)),
    zoomLabel,
    tool("Zoom in", "plus", () => zoomAt(1.25)),
    reset,
    expand,
  );
  const surface = box("graph-viewport", canvas, tally, zoomTools);
  const connection = box("graph-connecting");
  connection.hidden = true;
  const top = box(
    "graph-toolbar",
    box("graph-search", search, results),
    mode,
    make("label", "graph-checkbox", linksOnly, "Linked only"),
  );
  const bottom = box(
    "graph-options",
    legend,
    example ? null : box("row graph-actions", choose, linkBtn),
  );
  const root = box("card graph-card", top, connection, surface, bottom, hoverText);
  root.id = "vault-graph";
  let notes = [],
    current = "",
    picked = new Set(),
    focus = "",
    linkFrom = "",
    query = "",
    graph = layout([]),
    mask = null;
  let width = 0,
    height = 0,
    scale = 1,
    startScale = 1,
    offsetX = 0,
    offsetY = 0;
  let drag = null,
    frame = 0,
    hover = "",
    pendingFit = false,
    disposed = false;
  const viewX = (node) => node.x * scale + offsetX;
  const viewY = (node) => node.y * scale + offsetY;
  const colors = () => palettes[document.documentElement.dataset.mode === "light" ? "light" : "dark"];
  const color = (node) => colors()[node.group.id % colors().length];
  const point = (event) => {
    const rect = canvas.getBoundingClientRect();
    return { x: event.clientX - rect.left, y: event.clientY - rect.top };
  };
  function schedule() {
    if (disposed || frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      if (root.isConnected && root.offsetWidth) draw();
    });
  }
  function fit() {
    if (!width || !height) {
      pendingFit = true;
      return;
    }
    let loX = Infinity,
      loY = Infinity,
      hiX = -Infinity,
      hiY = -Infinity;
    for (const n of graph.nodes) {
      loX = Math.min(loX, n.x);
      loY = Math.min(loY, n.y);
      hiX = Math.max(hiX, n.x);
      hiY = Math.max(hiY, n.y);
    }
    if (!graph.nodes.length) loX = loY = hiX = hiY = 0;
    const pad = Math.min(84, width * 0.155);
    scale = startScale = clamp(
      Math.min((width - 2 * pad) / (hiX - loX || 1), (height - 120) / (hiY - loY || 1)),
      0.006,
      1.2,
    );
    offsetX = width / 2 - ((loX + hiX) * scale) / 2;
    offsetY = (height - 14) / 2 - ((loY + hiY) * scale) / 2;
    pendingFit = false;
    schedule();
  }
  function zoomAt(multiplier, x = width / 2, y = height / 2) {
    const next = clamp(scale * multiplier, startScale * 0.35, Math.max(3.4, startScale * 5));
    offsetX = x - ((x - offsetX) * next) / scale;
    offsetY = y - ((y - offsetY) * next) / scale;
    scale = next;
    schedule();
  }
  function wide(yes = !root.classList.contains("graph-wide")) {
    root.classList.toggle("graph-wide", yes);
    expand.title = yes ? "Close expanded graph" : "Expand graph";
    expand.setAttribute("aria-label", expand.title);
    if (yes) canvas.focus({ preventScroll: true });
    else expand.focus({ preventScroll: true });
    pendingFit = true;
    schedule();
  }
  function instructions() {
    if (linkFrom)
      hoverText.textContent = "Choose another node to review a link. Press Escape to cancel.";
    else if (hover && graph.index.has(hover)) {
      const n = graph.index.get(hover).note;
      hoverText.textContent =
        identifier(n) + " · " + n.links.length + " outgoing · " + n.backlinks.length + " incoming";
    } else
      hoverText.textContent =
        "Select a note to read it. Drag a node to move it or the background to pan. Scroll to zoom.";
  }
  function toggleLink(id = "") {
    if (linkFrom || !current) {
      linkFrom = "";
    } else linkFrom = id || current;
    linkBtn.classList.toggle("primary", !!linkFrom);
    linkBtn.lastChild.textContent = linkFrom ? "Cancel link" : "Link notes";
    connection.hidden = !linkFrom;
    const from = graph.index.get(linkFrom)?.note;
    if (from)
      connection.replaceChildren(
        make("strong", "", short(from.title, 52)),
        make("span", "", "Select a destination note"),
        tool("Cancel linking", "close", () => toggleLink()),
      );
    surface.classList.toggle("graph-linking", !!linkFrom);
    instructions();
    schedule();
  }
  function rebuild() {
    const subset = neighborhood(notes, current, +mode.value);
    focus = +mode.value ? current : "";
    graph = layout(
      subset.filter((n) => !linksOnly.checked || n.links.length || n.backlinks.length),
      focus,
    );
    hover = "";
    drag = null;
    if (linkFrom && !graph.index.has(linkFrom)) toggleLink();
    tally.textContent =
      graph.nodes.length.toLocaleString() +
      " notes  ·  " +
      graph.edges.length.toLocaleString() +
      " links";
    tally.title =
      graph.edges.length > graph.springs.length
        ? "Dense overview shows a sample of lines. Select a note to see all its links."
        : "";
    legend.replaceChildren();
    const groups = [...graph.groups].sort((a, b) => b.size - a.size);
    for (const group of groups.slice(0, 4)) {
      const dot = make("i");
      dot.style.backgroundColor = colors()[group.id % colors().length];
      const name = make("span", "", dot, short(group.name, 20));
      name.title = group.name + " · " + group.size + " notes";
      legend.append(name);
    }
    if (groups.length > 4) legend.append(make("span", "", "+" + (groups.length - 4)));
    updateControls();
    searchResults(false);
    fit();
  }
  function updateControls() {
    linkBtn.disabled = !current || notes.length < 2 || !graph.index.has(current);
    choose.disabled = !current || !graph.index.has(current);
    choose.setAttribute("aria-pressed", String(picked.has(current)));
    choose.lastChild.textContent = picked.has(current) ? "Included" : "Include";
    instructions();
    schedule();
  }
  function activate(id, reveal = false) {
    if (!id || !graph.index.has(id)) return;
    if (linkFrom) {
      if (linkFrom === id) return toast("Choose a different note.");
      const from = linkFrom;
      toggleLink();
      onLink?.(from, id);
      return;
    }
    if (reveal) {
      const node = graph.index.get(id);
      scale = Math.max(scale, 0.78);
      offsetX = width / 2 - node.x * scale;
      offsetY = height / 2 - node.y * scale;
    }
    hover = "";
    onRead(id);
    if (root.classList.contains("graph-wide")) wide(false);
    schedule();
  }
  function searchResults(open) {
    query = search.value.trim().toLocaleLowerCase();
    mask = query
      ? new Set(graph.nodes.filter((n) => matches(n.note, query)).map((n) => n.note.id))
      : null;
    results.replaceChildren();
    if (open && mask) {
      for (const id of [...mask].slice(0, 32)) {
        const n = graph.index.get(id).note;
        const b = btn(
          "",
          "file",
          () => {
            results.hidden = true;
            search.value = query = "";
            mask = null;
            activate(id, true);
          },
          "graph-match",
        );
        b.append(box("grow", make("strong", "", n.title), hint(groupFor(n))));
        results.append(b);
      }
      if (mask.size > 32) results.append(hint("Showing 32 of " + mask.size + " matches."));
      if (!mask.size) results.append(hint("No matches in this view."));
    }
    results.hidden = !open || !query;
    schedule();
  }
  search.oninput = search.onfocus = () => searchResults(true);
  search.onkeydown = (e) => {
    if (e.key === "Enter" || e.key === "ArrowDown") {
      const first = results.querySelector("button");
      if (first) {
        e.preventDefault();
        if (e.key === "Enter") first.click();
        else first.focus();
      }
    }
  };
  top.onfocusout = (e) => {
    if (!top.contains(e.relatedTarget)) results.hidden = true;
  };
  root.onkeydown = (e) => {
    if (e.key !== "Escape") return;
    if (!results.hidden) {
      search.value = "";
      searchResults(false);
    } else if (linkFrom) toggleLink();
    else if (root.classList.contains("graph-wide")) wide(false);
  };
  linksOnly.onchange = mode.onchange = rebuild;
  function hit(x, y) {
    let d = 16,
      found = "";
    for (const n of graph.nodes) {
      const distance = Math.hypot(viewX(n) - x, viewY(n) - y);
      if (distance < d) {
        d = distance;
        found = n.note.id;
      }
    }
    return found;
  }
  canvas.onpointerdown = (e) => {
    if (e.button !== 0 || drag) return;
    const { x, y } = point(e);
    drag = { x, y, offsetX, offsetY, id: hit(x, y), pointer: e.pointerId, moved: false };
    canvas.setPointerCapture(e.pointerId);
    canvas.focus({ preventScroll: true });
    surface.classList.add("graph-dragging");
  };
  canvas.onpointermove = (e) => {
    const { x, y } = point(e);
    if (!drag) {
      const id = hit(x, y);
      if (hover !== id) {
        hover = id;
        surface.classList.toggle("graph-hover", !!hover);
        instructions();
        schedule();
      }
      return;
    }
    if (drag.pointer !== e.pointerId) return;
    if (!drag.moved && Math.hypot(x - drag.x, y - drag.y) < 4) return;
    drag.moved = true;
    const node = graph.index.get(drag.id);
    if (node) {
      node.x = (x - offsetX) / scale;
      node.y = (y - offsetY) / scale;
    } else {
      offsetX = drag.offsetX + x - drag.x;
      offsetY = drag.offsetY + y - drag.y;
    }
    schedule();
  };
  canvas.onpointerup = (e) => {
    if (!drag || drag.pointer !== e.pointerId) return;
    const { moved, id } = drag;
    drag = null;
    canvas.releasePointerCapture(e.pointerId);
    surface.classList.remove("graph-dragging");
    if (!moved && id) {
      if (e.shiftKey && !example && !linkFrom) onInclude(id);
      else activate(id);
    }
  };
  canvas.onlostpointercapture = canvas.onpointercancel = () => {
    drag = null;
    surface.classList.remove("graph-dragging");
  };
  canvas.onpointerleave = () => {
    if (drag) return;
    hover = "";
    instructions();
    schedule();
  };
  canvas.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      const { x, y } = point(e);
      zoomAt(Math.exp(-clamp(e.deltaY, -120, 120) * 0.0025), x, y);
    },
    { passive: false },
  );
  canvas.onkeydown = (e) => {
    if (e.key.startsWith("Arrow")) {
      const nodes = graph.nodes;
      if (!nodes.length) return;
      const d = ["ArrowLeft", "ArrowUp"].includes(e.key) ? -1 : 1;
      const i = nodes.findIndex((n) => n.note.id === (hover || current));
      const n = nodes[(Math.max(0, i) + d + nodes.length) % nodes.length];
      hover = n.note.id;
      if (viewX(n) < 30 || viewX(n) > width - 30 || viewY(n) < 40 || viewY(n) > height - 60) {
        offsetX = width / 2 - n.x * scale;
        offsetY = height / 2 - n.y * scale;
      }
      instructions();
      schedule();
    } else if (e.key === "Enter" || e.key === " ") activate(hover || current);
    else if (e.key === "+" || e.key === "=") zoomAt(1.25);
    else if (e.key === "-") zoomAt(0.8);
    else if (e.key === "0") fit();
    else return;
    e.preventDefault();
  };

  function draw() {
    if (pendingFit) fit();
    if (!width || !height) return;
    const light = document.documentElement.dataset.mode === "light";
    ctx.clearRect(0, 0, width, height);
    zoomLabel.textContent = Math.round((scale / startScale) * 100) + "%";
    zoomLabel.setAttribute("aria-label", "Fit graph · " + zoomLabel.textContent);
    if (!graph.nodes.length) {
      ctx.fillStyle = light ? "#4e5873" : "#c4c7e4";
      ctx.textAlign = "center";
      ctx.font = "500 14px Manrope, sans-serif";
      ctx.fillText(
        linksOnly.checked ? "No linked notes in this view." : "No notes to show yet.",
        width / 2,
        height / 2,
      );
      return;
    }
    const key = linkFrom || hover || current;
    const focusNote = graph.index.get(key)?.note;
    const related = new Set(focusNote ? [...focusNote.links, ...focusNote.backlinks] : []);
    for (const node of graph.nodes) {
      node.px = viewX(node);
      node.py = viewY(node);
      node.pr = clamp(node.radius * Math.pow(scale, 0.42), 2.3, 16);
    }
    ctx.lineCap = "round";
    // Batch faint background lines, then paint all edges of the focus note
    // with arrowheads. A dense graph never hides the actual selected links.
    ctx.lineWidth = graph.nodes.length > 450 ? 0.65 : 1;
    ctx.strokeStyle = light ? "#7f8bb2" : "#9bafd5";
    ctx.globalAlpha = mask ? 0.1 : graph.nodes.length > 200 ? 0.13 : 0.29;
    ctx.beginPath();
    for (const [a, b] of graph.springs) {
      if (a.note.id === key || b.note.id === key) continue;
      ctx.moveTo(a.px, a.py);
      ctx.lineTo(b.px, b.py);
    }
    ctx.stroke();
    ctx.globalAlpha = 1;
    function arrow(a, b) {
      if (!a || !b) return;
      const vx = b.px - a.px,
        vy = b.py - a.py,
        dist = Math.hypot(vx, vy);
      if (dist <= a.pr + b.pr + 3) return;
      const dx = vx / dist,
        dy = vy / dist;
      const x = b.px - dx * (b.pr + 5),
        y = b.py - dy * (b.pr + 5);
      ctx.strokeStyle = ctx.fillStyle = color(b);
      ctx.lineWidth = 1.45;
      ctx.globalAlpha = 0.74;
      ctx.beginPath();
      ctx.moveTo(a.px + dx * (a.pr + 4), a.py + dy * (a.pr + 4));
      ctx.lineTo(x, y);
      ctx.stroke();
      if (dist > 40) {
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.lineTo(x - 7 * dx - 3.2 * dy, y - 7 * dy + 3.2 * dx);
        ctx.lineTo(x - 7 * dx + 3.2 * dy, y - 7 * dy - 3.2 * dx);
        ctx.closePath();
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    }
    if (focusNote) {
      const n = graph.index.get(key);
      for (const id of focusNote.links) arrow(n, graph.index.get(id));
      for (const id of focusNote.backlinks) arrow(graph.index.get(id), n);
    }
    const captions = [];
    for (const n of graph.nodes) {
      const x = n.px,
        y = n.py,
        id = n.note.id;
      if (x < -18 || x > width + 18 || y < -18 || y > height + 18) continue;
      const selected = id === current,
        pointed = id === hover,
        marked = picked.has(id);
      const main = selected || pointed || id === linkFrom;
      const bright = main || marked || related.has(id) || mask?.has(id);
      const r = n.pr + (main ? 2 : 0);
      const ink = color(n);
      ctx.globalAlpha = mask && !mask.has(id) && !main ? 0.22 : hover && !bright ? 0.46 : 1;
      if (main || (bright && graph.nodes.length < 160)) {
        ctx.shadowColor = ink;
        ctx.shadowBlur = main ? 18 : 8;
      }
      ctx.beginPath();
      ctx.fillStyle = ink;
      ctx.arc(x, y, r, 0, 2 * Math.PI);
      ctx.fill();
      ctx.shadowBlur = 0;
      if (main || marked) {
        ctx.beginPath();
        ctx.strokeStyle = marked ? (light ? "#077951" : "#67efbd") : ink;
        ctx.lineWidth = marked ? 2.2 : 1.45;
        ctx.arc(x, y, r + 4, 0, 2 * Math.PI);
        ctx.stroke();
        if (selected) {
          ctx.beginPath();
          ctx.fillStyle = light ? "#fff" : "#16182a";
          ctx.arc(x, y, r * 0.42, 0, 2 * Math.PI);
          ctx.fill();
        }
      }
      ctx.globalAlpha = 1;
      if (
        main ||
        marked ||
        mask?.has(id) ||
        (!mask && (!hover || related.has(id)) && (scale > 0.34 || n.degree >= 5))
      ) {
        const weight = (pointed ? 50000 : 0) + (selected ? 20000 : 0) + (bright ? 5000 : 0) + n.degree;
        captions.push({ n, x, y: y + r + 13, weight, main });
      }
    }
    const used = [];
    for (const { n, x, y, main } of captions.sort((a, b) => b.weight - a.weight).slice(0, 125)) {
      const label = short(n.note.title, main ? 36 : 21);
      ctx.font = main ? "700 13px Manrope, sans-serif" : "550 11.5px Manrope, sans-serif";
      const w = Math.min(width - 12, ctx.measureText(label).width + 14);
      const left = clamp(x - w / 2, 5, width - w - 5);
      const captionTop = clamp(y - 6, 5, height - 25);
      if (
        !main &&
        used.some(
          (b) => b.x < left + w && b.right > left && b.top < captionTop + 19 && b.bottom > captionTop,
        )
      )
        continue;
      used.push({ x: left, right: left + w, top: captionTop, bottom: captionTop + 19 });
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.lineWidth = 4;
      ctx.lineJoin = "round";
      ctx.strokeStyle = light ? "#f6f8ff" : "#141829";
      ctx.fillStyle = light ? (main ? "#10162b" : "#454e6c") : main ? "#ffffff" : "#c3cbea";
      ctx.strokeText(label, left + w / 2, captionTop + 9, w - 10);
      ctx.fillText(label, left + w / 2, captionTop + 9, w - 10);
    }
  }
  const resize = new ResizeObserver(() => {
    const w = surface.clientWidth,
      h = surface.clientHeight;
    if (!w || !h) return;
    width = w;
    height = h;
    const ratio = clamp(window.devicePixelRatio || 1, 1, 2);
    canvas.width = Math.round(w * ratio);
    canvas.height = Math.round(h * ratio);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    fit();
  });
  resize.observe(surface);
  const theme = new MutationObserver(() => {
    if (root.offsetWidth) rebuild();
  });
  theme.observe(document.documentElement, { attributes: true, attributeFilter: ["data-mode"] });
  function update(next, id, include = new Set()) {
    picked = include;
    const changed = next !== notes;
    notes = next;
    const previous = current;
    current = id || "";
    if (changed || (+mode.value && focus !== current)) rebuild();
    else {
      const n = graph.index.get(current);
      if (
        n &&
        current !== previous &&
        width &&
        (viewX(n) < 0 || viewX(n) > width || viewY(n) < 0 || viewY(n) > height)
      ) {
        offsetX = width / 2 - n.x * scale;
        offsetY = height / 2 - n.y * scale;
      }
      updateControls();
    }
  }
  function destroy() {
    disposed = true;
    resize.disconnect();
    theme.disconnect();
    cancelAnimationFrame(frame);
    notes = [];
    picked = new Set();
    graph = layout([]);
    canvas.width = canvas.height = 1;
    root.remove();
  }
  return { root, update, destroy };
}

// An optional, clearly labelled example. No files, index entries or AI calls.
export function exampleNotes() {
  const topics = [
    [
      "Projects",
      "Alpine field guide",
      "Collect a route, a field recording and one photo essay per valley.",
      [1, 2, 4, 7, 10, 13],
    ],
    [
      "Routes",
      "Ridge walk",
      "Start above the forest before dawn. Mark the saddle on the map.",
      [2, 3, 9, 15],
    ],
    ["Routes", "Trail map", "Add the bridge and the summit overlook.", [3, 4, 8]],
    ["Routes", "Glacier lake", "The footbridge crosses the river below the lake.", [6, 10]],
    [
      "Projects",
      "Packing list",
      "Pack the camera, a compass and a windscreen for the recorder.",
      [5, 6],
    ],
    ["Projects", "Camera kit", "A small prime lens and two spare batteries.", [7, 11]],
    ["Projects", "Field audio", "Make a minute of room tone at every stop.", [12, 13]],
    ["Light", "Blue hour", "Look for cool reflections and shapes against the sky.", [8, 9, 11]],
    ["Light", "Reflections", "Try a still lake before the breeze picks up.", [10]],
    ["Light", "First light", "Scouting notes for an early start.", [11]],
    ["Ecology", "Tree line", "Compare lowland and alpine plant life on both slopes.", [14, 15]],
    ["Light", "Photo essay", "A sequence of close details and wide landscapes.", [0]],
    ["Ecology", "Bird calls", "Listen for overlapping song at sunrise.", [9, 14]],
    ["Projects", "Sound journal", "Pair each recording with a map reference.", [12]],
    ["Ecology", "Pine forest", "Observe changes in the canopy along the path.", [15]],
    ["Ecology", "Wildflowers", "Record flower color, location and habitat.", []],
  ];
  const notes = topics.map(([folder, title, text, edges], i) => ({
    id: String(i),
    folder,
    title,
    text,
    tags: [],
    links: edges.map(String),
    backlinks: [],
  }));
  for (const note of notes) for (const id of note.links) notes[+id].backlinks.push(note.id);
  return notes;
}

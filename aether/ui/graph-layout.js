// A local, bounded layout for indexed Markdown notes. All coordinates are in
// graph space. Zoom, panning, selection and text are handled by the view.
const golden = Math.PI * (3 - Math.sqrt(5));
export const overviewEdges = 8000;

export function groupFor(note) {
  return note.folder.split("/")[0] || "Vault root";
}

export function neighborhood(notes, focus, depth) {
  if (depth === 0 || !focus) return notes;
  const index = new Map(notes.map((n) => [n.id, n]));
  if (!index.has(focus)) return notes;
  let layer = new Set([focus]);
  const seen = new Set(layer);
  for (let level = 0; level < depth; level++) {
    const next = new Set();
    for (const id of layer) {
      const note = index.get(id);
      if (!note) continue;
      for (const neighbor of [...note.links, ...note.backlinks]) {
        if (!seen.has(neighbor)) next.add(neighbor);
        seen.add(neighbor);
      }
    }
    layer = next;
  }
  return notes.filter((n) => seen.has(n.id));
}

export function layout(notes, focus = "") {
  const groups = new Map();
  const nodes = notes.map((note) => {
    const name = groupFor(note);
    if (!groups.has(name)) groups.set(name, { name, id: groups.size, size: 0 });
    const group = groups.get(name);
    group.size++;
    return { note, group, degree: 0, x: 0, y: 0, dx: 0, dy: 0 };
  });
  const index = new Map(nodes.map((n) => [n.note.id, n]));
  const edges = [];
  for (const node of nodes) {
    for (const id of node.note.links) {
      const target = index.get(id);
      if (!target || target === node) continue;
      edges.push([node, target]);
      node.degree++;
      target.degree++;
    }
  }
  const center = index.get(focus);
  const size = nodes.length;
  const radius = Math.max(96, Math.sqrt(size) * 74);
  const ranked = [...nodes].sort((a, b) => b.degree - a.degree);
  const groupRanks = new Map([...groups.values()].sort((a, b) => b.size - a.size).map((g, i) => [g, i]));
  const progress = new Map();
  for (const [i, n] of ranked.entries()) {
    const g = n.group;
    const cluster = groupRanks.get(g);
    const count = progress.get(g) || 0;
    progress.set(g, count + 1);
    const clustered = !focus && groups.size > 1 && groups.size <= 14;
    const orbit = (cluster * 2 * Math.PI) / groups.size - Math.PI / 2;
    const distance = clustered ? radius * 0.64 : 0;
    n.cx = Math.cos(orbit) * distance;
    n.cy = Math.sin(orbit) * distance * 0.78;
    const r = Math.sqrt((clustered ? count : i) + 0.28) * 82;
    n.x = n.cx + Math.cos(i * golden) * r * 1.18;
    n.y = n.cy + Math.sin(i * golden) * r * 0.85;
    n.radius = 4.4 + Math.min(7.5, Math.sqrt(n.degree) * 1.65);
  }
  if (center) center.x = center.y = 0;
  // Sample uniformly on very dense graphs. The full adjacency lists still
  // back selections, neighborhood expansion, degree counts and note links.
  const stride = Math.max(1, Math.ceil(edges.length / overviewEdges));
  const springs = edges.filter((_, i) => i % stride === 0);
  const passes = size <= 140 ? 80 : size <= 650 ? 32 : 16;
  for (let pass = 0; pass < passes; pass++) {
    const grid = new Map();
    for (const n of nodes) {
      n.dx = (n.cx - n.x) * 0.016;
      n.dy = (n.cy - n.y) * 0.019;
      // Local repulsion via a spatial hash keeps the common case linear.
      const col = Math.floor(n.x / 165),
        row = Math.floor(n.y / 165),
        key = col * 65536 + row;
      for (let a = -1; a <= 1; a++)
        for (let b = -1; b <= 1; b++) {
          const nearby = grid.get(key + a * 65536 + b);
          if (!nearby) continue;
          for (const other of nearby) {
            const dx = n.x - other.x,
              dy = n.y - other.y;
            const d2 = dx * dx + dy * dy;
            if (d2 >= 165 * 165) continue;
            const d = Math.sqrt(d2) || 1;
            const f = ((165 - d) * 0.1) / d;
            n.dx += f * dx;
            n.dy += f * dy;
            other.dx -= f * dx;
            other.dy -= f * dy;
          }
        }
      if (!grid.has(key)) grid.set(key, []);
      grid.get(key).push(n);
    }
    for (const [a, b] of springs) {
      const x = a.x - b.x,
        y = a.y - b.y;
      const d = Math.hypot(x, y) || 1;
      const f = ((d - 114) * 0.09) / d;
      a.dx -= x * f;
      a.dy -= y * f;
      b.dx += x * f;
      b.dy += y * f;
    }
    const cool = 1 - (0.75 * pass) / passes;
    for (const n of nodes) {
      if (n === center) continue;
      const scale = cool / Math.max(1, Math.sqrt(n.degree) * 0.53);
      n.x += Math.max(-20, Math.min(20, n.dx * scale));
      n.y += Math.max(-20, Math.min(20, n.dy * scale));
    }
  }
  // Leave horizontal space for captions in a landscape pane.
  for (const node of nodes) node.x *= 1.32;
  return { nodes, index, groups: [...groups.values()], edges, springs };
}

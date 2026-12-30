// Work out menu order and visibility without touching the page. A menu's
// defaults are a list of { id, hidden, locked } in the standard order.

// Saved names this edition does not have are skipped here and kept by pack.
export function arrange(defaults, saved) {
  const known = new Map(defaults.map((item) => [item.id, item]));
  const items = (saved?.order || [])
    .filter((id) => known.has(id))
    .map((id) => ({ id, hidden: !known.get(id).locked && saved.hidden.includes(id) }));
  // A page added since the menu was saved goes after its usual neighbor.
  defaults.forEach((item, index) => {
    if (items.some((entry) => entry.id === item.id)) return;
    const before = index ? items.findIndex((entry) => entry.id === defaults[index - 1].id) : -1;
    items.splice(before + 1, 0, { id: item.id, hidden: !!item.hidden });
  });
  return items;
}

export function move(items, id, to) {
  const from = items.findIndex((item) => item.id === id);
  if (from < 0) return items;
  const next = items.slice();
  const [item] = next.splice(from, 1);
  next.splice(Math.max(0, Math.min(next.length, to)), 0, item);
  return next;
}

const same = (a, b) =>
  a.length === b.length && a.every((item, i) => item.id === b[i].id && item.hidden === b[i].hidden);

// Returns null for a standard menu, so later changes to the defaults still apply.
export function pack(defaults, items, saved) {
  const extra = (saved?.order || []).filter((id) => !defaults.some((item) => item.id === id));
  if (!extra.length && same(items, arrange(defaults))) return null;
  const unseen = extra.filter((id) => saved.hidden.includes(id));
  return {
    order: [...items.map((item) => item.id), ...extra],
    hidden: [...items.filter((item) => item.hidden).map((item) => item.id), ...unseen],
  };
}

import { fileSets, matchFile } from "./file-sets.js";

export function installedChats(library) {
  return library.inventory.filter((item) => item.kind === "chat" && item.category === "gguf");
}

export function chatFit(item, library) {
  const { hardware, resources, running } = library;
  if (!hardware.llama_server) return "engine";
  if (running?.status === "tested" && running.id === item.id) return "running";
  if (!Number.isSafeInteger(item.chatBytes) || !Number.isFinite(resources?.budget)) return "unknown";
  if (item.chatBytes > resources.budget) return "memory";
  if (!item.installed && !(hardware.disk >= item.size + resources.reserve)) return "disk";
  return "fits";
}

// Use actual installed sizes first. A publisher example is only a suggestion,
// never a download offer. Prefer fewer bytes when RAM is scarce.
export function suggestions(library) {
  const installed = installedChats(library);
  const examples = library.catalog.filter(
    (row) =>
      row.category === "gguf" &&
      !installed.some(
        (item) =>
          item.repo?.toLowerCase() === row.repo?.toLowerCase() && item.file === row.suggested_file,
      ),
  );
  const eligible = (items) =>
    items.filter((item) => ["fits", "running"].includes(chatFit(item, library)));
  const rows = [];
  const ready = eligible(installed).sort((a, b) => a.size - b.size);
  const options = eligible(examples).sort((a, b) => a.size - b.size);
  if (ready.length) {
    const current = ready.find((item) => item.id === library.running?.id);
    rows.push({ label: current ? "Already loaded" : "Installed chat", item: current || ready[0] });
  }
  if (options.length && !ready.length) rows.push({ label: "Smallest chat sample", item: options[0] });
  const largest = [...ready, ...options].sort((a, b) => b.size - a.size)[0];
  if (largest && largest !== rows[0].item) rows.push({ label: "Larger chat option", item: largest });
  if (library.hardware.sd_cli) {
    const sample = library.catalog.find(
      (row) => row.repo === "stable-diffusion-v1-5/stable-diffusion-v1-5",
    );
    const found =
      sample &&
      library.inventory.find(
        (item) => item.repo === sample.repo && item.file === sample.suggested_file && !item.comfy_only,
      );
    if ((found || sample)?.fit?.level === "likely")
      rows.push({ label: "Image starter", item: found || sample, image: true });
  }
  return rows;
}

// A set can have multiple revisions of one file installed. Only the final
// match for a required role breaks a complete set when it is removed.
export function dependencies(inventory, sets = fileSets) {
  const byId = new Map(inventory.map((item) => [item.id, []]));
  const bundles = [];
  for (const set of sets) {
    const parts = set.files.map((file) => ({
      file,
      matches: inventory.filter((item) => !!matchFile([item], file)),
    }));
    if (!parts.some((part) => part.matches.length)) continue;
    const required = parts.filter((part) => !part.file.optional);
    const missing = required.filter((part) => !part.matches.length);
    for (const { file, matches } of parts) {
      for (const item of matches)
        byId.get(item.id).push({
          id: set.id,
          name: set.name,
          role: file.role,
          optional: !!file.optional,
          breaksSet: !file.optional && !missing.length && matches.length === 1,
        });
    }
    bundles.push({
      id: set.id,
      name: set.name,
      required: required.length,
      missing: missing.map((item) => item.file.role),
      missingBytes: missing.reduce((n, { file }) => n + file.size, 0),
      optional: parts.filter((part) => part.file.optional && part.matches.length).length,
    });
  }
  return { byId, bundles };
}

export function storagePlan(library, verified = new Map(), sets = fileSets) {
  const { inventory, partials = [], resources, running } = library;
  const { byId, bundles } = dependencies(inventory, sets);
  const impacts = new Map(),
    groups = new Map(),
    categories = new Map();
  let bytes = 0,
    shared = 0;
  for (const item of inventory) {
    const { id, category, size } = item;
    const linked = byId.get(id);
    const breaks = linked.filter((entry) => entry.breaksSet);
    const refs = resources?.references?.[id] || {};
    let block = "";
    if (running?.id === id) block = "Unload the active model first.";
    else if (item.shared) block = "Shared file or metadata link. Keep it in place.";
    else if (!item.stamp) block = "File information changed. Refresh the library.";
    else if (refs.committees || refs.projects)
      block = "Remove this model from saved committees and project defaults first.";
    else if (breaks.length > 1) block = "Multiple file sets depend on this copy.";
    impacts.set(id, { block, sets: linked, breaks, refs });
    if (item.shared) shared++;
    bytes += size;
    const usage = categories.get(category) || { name: category, bytes: 0, count: 0 };
    usage.bytes += size;
    usage.count++;
    categories.set(category, usage);
    if (!item.stamp || item.shared || !/^[a-f0-9]{64}$/.test(item.sha256)) continue;
    const key = item.sha256 + "/" + size;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(item);
  }
  const duplicates = [];
  let potential = 0,
    confirmed = 0;
  for (const files of groups.values()) {
    if (files.length < 2) continue;
    const checked = files.every((item) => item.stamp === verified.get(item.id));
    const choices = files.filter((item) => {
      const impact = impacts.get(item.id);
      return !impact.block && !impact.sets.length;
    });
    const reclaim = files[0].size * Math.min(files.length - 1, choices.length);
    for (const item of files) {
      const impact = impacts.get(item.id);
      impact.copies = files.length;
      impact.verified = checked;
    }
    potential += reclaim;
    if (checked) confirmed += reclaim;
    duplicates.push({ files, checked, reclaim });
  }
  return {
    bytes,
    shared,
    bundles,
    impacts,
    duplicates,
    potential,
    confirmed,
    paused: partials.reduce((n, item) => n + (item.received || 0), 0),
    categories: [...categories.values()].sort((a, b) => b.bytes - a.bytes),
  };
}

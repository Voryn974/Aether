// Live readings for the sidebar. Polling is slow while the widget is collapsed
// and stops while it is out of sight. Values the system does not report are
// named as such. Nothing is retained beyond the latest reading.
import { amounts, cardRows, known, mainCard, vramLine, whole } from "./device-plan.js";
import { $, box, make } from "./kit.js";

const slow = 10000;
const fast = 2000;
function table(rows) {
  const list = make("dl");
  for (const [label] of rows) list.append(make("dt", "", label), make("dd"));
  return list;
}

// Rebuild only when a card or row comes or goes. Otherwise change the values
// in place, so selected text and a screen reader keep their position.
function fill(root, sections) {
  const shape = JSON.stringify(sections.map(([name, rows]) => [name, rows.map(([label]) => label)]));
  if (root.dataset.shape !== shape) {
    root.replaceChildren(...sections.flatMap(([name, rows]) => [make("h4", "", name), table(rows)]));
    root.dataset.shape = shape;
  }
  const values = sections.flatMap(([, rows]) => rows.map(([, value]) => value));
  root.querySelectorAll("dd").forEach((cell, i) => {
    const text = values[i] ?? "Not reported";
    if (cell.textContent !== text) cell.textContent = text;
    cell.className = values[i] === null ? "device-missing" : "";
  });
}

function say(root, text) {
  delete root.dataset.shape;
  root.replaceChildren(box("device-missing", text));
}

function meter(text, bar, line) {
  text.textContent = line.text;
  bar.hidden = line.share === null;
  bar.value = line.share ?? 0;
}

export function initDevice({ api }) {
  const root = $("device");
  const toggle = $("device-toggle");
  const details = $("device-details");
  let open = false;
  let reveal = false;
  let timer = 0;
  let running = false;
  let again = false;
  let last = 0;
  let failures = 0;
  const visible = () => !document.hidden && root.offsetWidth > 0;

  function draw(reading) {
    const { ram, cpu, gpus } = reading;
    meter($("memory"), $("ram"), { text: amounts(ram.used, ram.total), share: ram.used / ram.total });
    meter($("vram-text"), $("vram"), vramLine(gpus));
    $("vram-text").title = mainCard(gpus)?.name || "";
    if (!open) return;
    const sections = [["Processor", [["CPU usage", known(cpu) ? whole("%")(cpu) : null]]]];
    for (const gpu of gpus) sections.push([gpu.name, cardRows(gpu)]);
    if (!gpus.length) sections.push(["Graphics", [["Graphics card", null]]]);
    fill(details, sections);
    // The sidebar scrolls. Bring the new details into view once.
    if (reveal) root.scrollIntoView({ block: "nearest" });
    reveal = false;
  }

  function fail() {
    // One busy moment is not worth a flicker. Stale numbers are.
    if (++failures < 3 && last) return;
    for (const [text, bar] of [
      ["memory", "ram"],
      ["vram-text", "vram"],
    ])
      meter($(text), $(bar), { text: "Unavailable", share: null });
    say(details, "Readings are unavailable. Aether keeps trying.");
  }

  async function read() {
    clearTimeout(timer);
    if (running) {
      again = true;
      return;
    }
    if (visible()) {
      running = true;
      const detail = open;
      try {
        const reading = await api("device", { detail });
        // A light reading that finishes after expanding has no details.
        if (detail === open) draw(reading);
        failures = 0;
        last = Date.now();
      } catch {
        fail();
      }
      running = false;
    }
    const wait = again ? 0 : open ? fast : slow;
    again = false;
    clearTimeout(timer);
    timer = setTimeout(read, wait);
  }

  toggle.onclick = () => {
    open = reveal = !open;
    toggle.setAttribute("aria-expanded", open);
    details.hidden = $("device-hardware").hidden = !open;
    if (open) say(details, "Reading…");
    read();
  };
  // Catch up right away when the sidebar or the window comes back.
  const wake = () => {
    if (visible() && Date.now() - last > (open ? fast : slow)) read();
  };
  new ResizeObserver(wake).observe(root);
  document.addEventListener("visibilitychange", wake);
  read();
}

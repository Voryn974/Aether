// Regenerate the README's illustrated help from the same offline sources as the app.
// Run with Node 24 or newer. This script never reads a user profile or contacts a server.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { fileSets, setStatus } from "../aether/ui/file-sets.js";
import { folders } from "../aether/ui/tip-plan.js";
import { topics } from "../aether/ui/tip-topics.js";

const readme = new URL("../README.md", import.meta.url);
const full = existsSync(new URL("../aether/ui/daily-tips.js", import.meta.url));
const daily = full ? (await import("../aether/ui/daily-tips.js")).dailyTopics : {};
const lines = [];
const add = (...items) => lines.push(...items, "");
const covered = new Set();
const code = (text) => "`" + text + "`";
function topic(key, open = false) {
  const [heading, ...steps] = topics[key] || daily[key];
  if (covered.has(key)) throw Error("Duplicate help section " + key);
  covered.add(key);
  if (open) add("### " + heading);
  else add("<details>", "<summary>" + heading.replaceAll("&", "&amp;") + "</summary>");
  add(...steps.map((text, index) => index + 1 + ". " + text));
  if (!open) add("</details>");
}

function size(bytes) {
  return bytes >= 1024 ** 3
    ? (bytes / 1024 ** 3).toFixed(1) + " GiB"
    : (bytes / 1024 ** 2).toFixed(1) + " MiB";
}

add("<!-- tips:start -->", "<!-- Generated with node scripts/update_guide.mjs -->");
add("## Assistant and model setup");
topic("chat", true);
add(
  "Keep **Model downloads** off after installation if you want to stay local. " +
    "The [model guide](docs/models.md) covers hardware estimates and moving a library to a disconnected computer.",
);
for (const key of [
  "chatReady",
  "projects",
  "voice",
  "runtimes",
  "cloud",
  "instructions",
  "library",
  "hardware",
  "installed",
])
  topic(key);

add("## Create studio");
add(
  "Describe a scene or add a starting image. Use the built-in controls for local images, or connect a separate trusted ComfyUI installation. The starters build the workflow for you.",
);
add(
  "![Image prompt, starting image and settings in Create studio](docs/screenshots/studio-controls.png)",
);
topic("sets", true);
topic("images", true);
add("### Required files and optional extras");
add(
  "Choose **one** starter. The table counts required files only. Leave room for working files and review the live download size. Expand a starter below the table to see each file’s path in the publisher’s repository and its destination folder on your computer.",
);
add(
  "| Starter | Required | Approx. size | Local engine |",
  "| --- | ---: | ---: | --- |",
  ...fileSets.map((set) => {
    const status = setStatus(set, []);
    return [
      "",
      set.name,
      status.required,
      size(status.remaining),
      set.comfy ? "ComfyUI" : "On-device or ComfyUI",
      "",
    ]
      .join(" | ")
      .trim();
  }),
);
for (const set of fileSets) {
  add("<details>", "<summary>" + set.name + "</summary>");
  add(set.note);
  add(
    "| Component | Publisher repository | Publisher file | Aether folder | Size |",
    "| --- | --- | --- | --- | ---: |",
    ...set.files.map((f) => {
      const component = f.role + (f.optional ? " (optional)" : " (required)");
      const publisher = "[" + f.repo + "](https://huggingface.co/" + f.repo + ")";
      return ["", component, publisher, code(f.file), code(f.category + "/"), size(f.size), ""]
        .join(" | ")
        .trim();
    }),
  );
  add("</details>");
}
add("### Where the files go");
add(
  "Use **Tips → Model folders on this device** in Assistant, Model library or Create studio to copy the actual paths. " +
    "The default library is " +
    code("~/.aether/models") +
    " on macOS and Linux or " +
    code("%USERPROFILE%\\.aether\\models") +
    " on Windows.",
);
add(
  "| Folder | Contents |",
  "| --- | --- |",
  ...folders.map(([dir, text]) => "| " + code(dir + "/") + " | " + text + " |"),
);
add(
  "Each downloaded filename includes a 16-character identifier. For example, the T5 Base encoder " +
    code("model.safetensors") +
    " is saved as " +
    code("text_encoders/t5-base-<id>.safetensors") +
    ". Keep the generated names and " +
    code(".index/") +
    " intact. " +
    "Use **Installed → File details** to find a saved file. To [share the folders with ComfyUI](docs/models.md#connect-the-library-to-comfyui), use the generated " +
    code("aether_paths.yaml") +
    " and restart the service.",
);
add("### Studio controls");
for (const key of [
  "reference",
  "comfy",
  "loras",
  "turbo",
  "zimage",
  "flux",
  "lcm",
  "advanced",
  "imageQueue",
  "training",
  "speech",
  "audio",
  "video",
  "cloudMedia",
])
  topic(key);
add(
  "See the [Studio walkthrough](docs/studio.md), [queue and gallery](docs/studio.md#manage-the-image-queue), [image editing](docs/image-edits.md), [CPU and GPU settings](docs/render-devices.md), [local LoRA training](docs/training.md) and [media guide](docs/generation.md).",
);
add("## Tips for the other pages");
for (const key of [
  "guide",
  "committee",
  "agents",
  "canvas",
  "agentActivity",
  "inbox",
  "vault",
  "graph",
  "market",
  "paper",
  "practice",
  "usage",
  "machine",
  "privacy",
  "appearance",
])
  topic(key);
if (full) {
  add("<!-- full:start -->", "### Full edition");
  for (const key of Object.keys(daily)) topic(key);
  lines.push("<!-- full:end -->");
} else lines.push("");
for (const key of Object.keys(topics)) if (!covered.has(key)) throw Error("Missing help section " + key);
lines.push("<!-- tips:end -->");
export const guide = lines.join("\n");
if (import.meta.main) {
  const previous = readFileSync(readme, "utf8");
  const block = /<!-- tips:start -->[\s\S]*?<!-- tips:end -->/g;
  if (previous.match(block)?.length !== 1) throw Error("Expected one Tips section in README.md");
  const next = previous.replace(block, () => guide);
  if (process.argv.includes("--check")) {
    if (previous !== next) throw Error("Run node scripts/update_guide.mjs to sync README.md");
  } else if (previous !== next) writeFileSync(readme, next);
}

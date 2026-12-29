// Only page, tab and model state choose help. No prompts, drafts, notes,
// chat transcripts, addresses or provider credentials are read.
export function tipPlan({
  page,
  tab,
  connected,
  service,
  mode,
  profile,
  source,
  advanced,
  custom,
  queue,
  addons,
  set,
  filter,
}) {
  if (page === "chat")
    return connected
      ? ["chatReady", "chat", "voice", "runtimes", "cloud", "instructions", "projects"]
      : ["chat", "voice", "runtimes", "cloud", "instructions", "projects"];
  if (page === "projects") return ["projects", "chatReady", "instructions"];
  if (page === "library") {
    if (tab === "device") return ["hardware", "comfy", "library"];
    if (tab === "installed") return ["installed", "chat", "images", "comfy"];
    if (tab === "loras") return ["loras", "sets", "training"];
    if (tab === "sets")
      return unique(["sets", setHelp(set), ["sd15", "sdxl"].includes(set) && "lcm", "comfy", "loras"]);
    if (filter === "chat") return ["chat", "runtimes", "library"];
    if (filter === "image") return ["images", "sets", "turbo", "zimage", "flux", "loras"];
    if (filter === "audio" || filter === "video") return [filter, "sets", "comfy"];
    return ["library", "chat", "sets", "loras", "hardware"];
  }
  if (page === "studio") {
    if (queue && mode === "image" && service !== "cloud")
      return ["imageQueue", "reference", "advanced", "images", "loras", "comfy"];
    if (service === "cloud") return ["cloudMedia", "cloud", "instructions", "imageQueue"];
    if (mode === "speech") return ["speech", "cloudMedia"];
    if (mode === "audio" || mode === "video") return [mode, "sets", "comfy"];
    if (custom) return ["advanced", "comfy", "images", "imageQueue"];
    const focus = addons
      ? "loras"
      : source
        ? "reference"
        : profile || (service === "comfy" && !connected ? "comfy" : advanced ? "advanced" : "images");
    return unique([
      focus,
      profile,
      "images",
      "reference",
      "imageQueue",
      "sets",
      "loras",
      "advanced",
      "comfy",
      "training",
      "lcm",
      "turbo",
      "zimage",
      "flux",
    ]);
  }
  if (page === "privacy") return ["privacy", "cloud", "appearance"];
  if (page === "market") return tab === "paper" ? ["paper", "market"] : ["market", "paper"];
  if (page === "agents") return unique([tab, "agents", "canvas", "agentActivity"]);
  if (page === "usage") return tab === "machine" ? ["machine", "usage"] : ["usage", "machine"];
  if (page === "vault") return tab === "graph" ? ["graph", "vault"] : ["vault", "graph"];
  if (page === "meals") return unique([tab, "meals", "recipes", "groceries", "pantry", "food"]);
  if (page === "insights") return unique([tab, "insights", "recovery", "sources"]);
  if (page === "today") return ["today", "calendar", "food", "appearance"];
  if (page === "instructions") return ["instructions", "cloud", "privacy"];
  if (page === "inbox") return ["inbox", "instructions", "privacy"];
  if (page === "committee") return ["committee", "chat", "cloud"];
  if (page === "workouts") return ["workouts", "insights", "sources"];
  return [page];
}

const unique = (items) => [...new Set(items.filter(Boolean))];

export function setHelp(id) {
  if (id === "sd-turbo" || id === "sdxl-turbo") return "turbo";
  if (id === "dev" || id === "schnell") return "flux";
  if (["zimage", "video", "audio"].includes(id)) return id;
  return "images";
}

export const folders = [
  ["gguf", "Chat models. Use Download and Start & test so Aether can verify and register the file."],
  [
    "checkpoints",
    "Complete image or audio models. Use Download or Import checkpoint for supported local SD files.",
  ],
  [
    "loras",
    "Optional image adapters. Match the checkpoint family. You can import a trusted .safetensors file here.",
  ],
  [
    "vae",
    "Decoders. A complete checkpoint usually includes one. Use the specified VAE for split models.",
  ],
  [
    "diffusion_models",
    "Separate Z-Image or Wan model weights. These need the matching encoder and decoder.",
  ],
  ["text_encoders", "Qwen, T5 or UMT5 weights used by the corresponding media starter."],
  ["clip_vision", "Image encoders for compatible external workflows."],
  ["controlnet", "Control weights for compatible external workflows."],
];

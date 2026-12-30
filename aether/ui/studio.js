// Studio keeps drafts, wildcard lists and a bounded gallery only for this session.
import {
  $,
  box,
  make,
  row,
  stack,
  para,
  hint,
  heading,
  chip,
  spacer,
  btn,
  tool,
  field,
  input,
  format,
  group,
  section,
  notice,
  toast,
  problem,
  modal,
  closeModal,
  confirmAction,
  editArea,
  numberField,
} from "./kit.js";
import { icon } from "./icons.js";
import { releaseApprovals } from "./sharing.js";
import { fileSets, setFor } from "./file-sets.js";
import {
  addLora,
  componentsPanel,
  devicePanel,
  imageSettings,
  labelsFor,
  menu,
  promptField,
} from "./studio-controls.js";
import {
  COMPUTE_DEFAULTS,
  imagePlan,
  samplerSettings,
  starterLists,
  workflowModel,
} from "./studio-plan.js";
import { advancedDevice, describeCompute } from "./studio-device.js";
import { initRenderCheck } from "./render-check.js";
import {
  checkDecoder,
  checkLoras,
  checkpointProblem,
  isFlux,
  namedLoras,
  selectProfile,
  turboLabel,
  verifiedFlux,
  verifiedTurbo,
  verifiedZImage,
} from "./studio-families.js";
import {
  connectPanel,
  simplePresets,
  turboPresets,
  viewSwitch,
  zImagePreset,
} from "./studio-presets.js";
import { pickedSource, sourceLabel, sourcePanel, sourceReview } from "./studio-source.js";
import { pickSource, prepareSource } from "./studio-raster.js";
import { initImageEdits } from "./image-edit.js";
import { studioQueue } from "./studio-queue.js";
import { galleryRoom, galleryLimit } from "./gallery-plan.js";
import { initGallery } from "./gallery.js";
import { finishRun } from "./image-edit-plan.js";

const mediaNames = { image: "Image", speech: "Speech", video: "Video", audio: "Sound" };
const examples = {
  image: "Describe a scene, style and lighting…",
  speech: "Write the words to read aloud…",
  video: "Describe the scene and camera movement…",
  audio: "Describe a sound or atmosphere…",
};
const extensions = {
  "image/png": "png",
  "image/jpeg": "jpg",
  "image/webp": "webp",
  "audio/wav": "wav",
  "audio/mpeg": "mp3",
  "audio/flac": "flac",
  "video/mp4": "mp4",
  "video/webm": "webm",
};
const emptyComponents = { loras: [], vae: [] };
const loraFull = "LoRA imported. Remove an active LoRA to add another.";

function defaultDraft(provider) {
  return {
    provider,
    prompt: "",
    negative: "",
    width: 512,
    height: 512,
    steps: 24,
    cfg: 7,
    seed: -1,
    strength: 0.65,
    iterations: 1,
    vary: "seed",
    end: 12,
  };
}

function selectProvider(draft, next) {
  if (next === draft.provider) return;
  draft.previousModels = { ...draft.previousModels, [draft.provider]: draft.model };
  draft.provider = next;
  draft.model = draft.previousModels[next] || "";
  draft.voice = "";
}

function limit(provider, mode) {
  if (provider === "diffusion") return 4096;
  return mode === "speech" || mode === "video" ? 4000 : 32768;
}

function saveMedia(item) {
  const link = make("a");
  link.href = item.url;
  link.download = "Aether." + extensions[item.mime];
  link.click();
}

function summary(settings) {
  if (settings.edit?.finishOnly)
    return "Finish only · " + settings.width + " × " + settings.height + " before scaling";
  return (
    settings.width +
    " × " +
    settings.height +
    " · Seed " +
    settings.seed +
    " · " +
    settings.steps +
    " steps · CFG " +
    settings.cfg
  );
}

async function review(target, runs, note, source, editPreview, action) {
  const detail = stack(heading(note.model), ...note.labels.map((label) => hint(label)));
  detail.classList.add("studio-review");
  if (note.fit) detail.append(hint(note.fit));
  detail.append(hint(galleryLimit));
  detail.append(
    hint(
      action === "Retry remaining"
        ? "Only unfinished images will run again. Check these settings and inputs before retrying."
        : "Approved local batches run one at a time, even after you leave Studio. Each keeps its own reviewed prompt, settings and input copies until finished or removed.",
    ),
  );
  if (source && runs[0].options.initImage)
    detail.append(sourceReview(source, target.provider === "comfy", runs.length));
  if (editPreview) detail.append(editPreview);
  let guidePermit;
  if (runs[0].options.edit?.guides) {
    guidePermit = input("", "", "checkbox");
    guidePermit.name = "confirmGuides";
    detail.append(
      make(
        "label",
        "studio-unknown",
        guidePermit,
        "I checked the reference images, guide types and local ControlNet model cards. An unknown family may fail or give poor results.",
      ),
    );
  }
  let permit;
  if (note.unknown) {
    permit = input("", "", "checkbox");
    permit.name = "confirmUnknown";
    detail.append(
      make(
        "label",
        "studio-unknown",
        permit,
        "I checked the model cards and accept this run with unknown LoRA compatibility. It may fail or give poor results.",
      ),
    );
  }
  if (runs.length > 1)
    detail.append(
      para("Render " + runs.length + " images one at a time. Stop cancels the remaining iterations."),
    );
  if (note.custom)
    detail.append(
      hint("Custom workflow. The settings below include overrides from the graph."),
      ...runs[0].workflowReview.labels.map((text) => hint(text)),
      make(
        "details",
        "",
        make("summary", "", "Review original workflow JSON"),
        make("pre", "", JSON.stringify(runs[0].options.workflow, null, 2)),
      ),
    );
  for (const [index, run] of runs.entries()) {
    const options = run.options;
    detail.append(
      hint((runs.length > 1 ? "Image " + (index + 1) + " · " : "") + summary(options)),
      make("pre", "", run.prompt),
    );
    const negative = run.workflowReview?.negative ?? options.negative;
    if (negative) detail.append(hint("Negative prompt"), make("pre", "", negative));
  }
  const direct = target.provider === "diffusion";
  detail.append(
    notice(
      direct
        ? "Only load trusted weights. Prompts and images use temporary files. CPU renders can take several minutes."
        : "Your local ComfyUI server receives the workflow and prompts. It keeps its own history and files. Stopping here may leave a submitted job running.",
      "shield",
    ),
  );
  const accepted = confirmAction(
    direct ? "Render on this device?" : "Render with ComfyUI?",
    detail,
    action || (direct ? "Render locally" : "Send to ComfyUI"),
  );
  const checks = [permit, guidePermit].filter(Boolean);
  if (checks.length) {
    const submit = $("dialogactions").querySelector(".primary");
    submit.disabled = true;
    for (const check of checks)
      check.onchange = () => (submit.disabled = checks.some((v) => !v.checked));
  }
  if (!(await accepted) || checks.some((v) => !v.checked)) return false;
  if (permit) for (const run of runs) run.options.confirmUnknown = true;
  if (guidePermit) for (const run of runs) run.options.edit.confirmGuides = true;
  return true;
}

export function initStudio(ctx) {
  const { root, state, api, active, provider, job, prepare, authorize, library, hardware } = ctx;
  let mode = "image";
  let drafts = {},
    templates = {},
    components = {},
    takeNumbers = {},
    selected = {};
  let results = [];
  let mediaJob = null;
  let training;
  const checks = initRenderCheck(
    ctx,
    () => mediaJob || queue.busy || queue.preparing || training?.busy(),
    draw,
  );
  let session = 0;
  let opening = 0;
  let sourceEpoch = 0;
  let changingSource = false;
  let connectionError = "";
  let comfyDesktop = false;
  let serviceVersion = 0;
  const edits = initImageEdits({
    api,
    draw,
    route,
    busy: () => !!mediaJob || changingSource,
    visible: () => active() === "studio" && mode === "image",
  });

  const queue = studioQueue(ctx, {
    edits,
    review,
    remember,
    room: () => galleryRoom(results),
    ready: (target) =>
      active() === "studio" &&
      mode === "image" &&
      !mediaJob &&
      !training?.busy() &&
      !checks.busy() &&
      !changingSource &&
      !edits.busy() &&
      (target.provider !== "comfy" || !!target.comfyDesktop === comfyDesktop),
    changed: () => {
      if (active() === "studio") {
        drawOutputs();
        ctx.updateTips();
      }
    },
  });

  const collection = initGallery({
    api,
    restore,
    items: () => results,
    show: (item) => {
      if (!results.includes(item)) return;
      selected[item.mode] = item.take;
      if (mode !== item.mode) return open(item.mode);
      drawOutputs();
      root.querySelector(".preview")?.scrollIntoView({ block: "nearest" });
    },
    save: saveMedia,
    drop,
    refresh: drawOutputs,
    current: () => active() === "studio",
  });

  function drop(item) {
    results = results.filter((other) => other !== item);
    URL.revokeObjectURL(item.url);
    drawOutputs();
  }

  function serviceLabel() {
    return "ComfyUI · 127.0.0.1:" + (comfyDesktop ? "8000" : "8188");
  }

  function route(engine) {
    return engine === "comfy" && comfyDesktop ? { comfyDesktop: true } : {};
  }

  function selectService(value) {
    if (mediaJob || queue.busy || queue.preparing || training?.busy()) {
      toast("Finish the queue or training job before switching services.");
      draw();
      return;
    }
    comfyDesktop = value === "desktop" && !state.isolated;
    serviceVersion++;
    connectionError = "";
    edits.reset(true);
    delete components.comfy;
    training?.clearSession();
    training = undefined;
    for (const draft of Object.values(drafts)) {
      if (draft.provider === "comfy") draft.model = "";
      if (draft.previousModels) delete draft.previousModels.comfy;
      // File handles refer to a single server. Keep the user's prompt and
      // pending library choice, but never reuse another server's selections.
      if (draft.comfy) {
        draft.comfy.loras = [];
        draft.comfy.vae = "";
      }
    }
    draw();
  }

  function serviceField() {
    const options = [["standard", "Standard · 127.0.0.1:8188"]];
    if (!state.isolated) options.push(["desktop", "Desktop · 127.0.0.1:8000"]);
    const choice = menu(options, comfyDesktop ? "desktop" : "standard", selectService);
    choice.name = "comfyService";
    choice.disabled = !!mediaJob || queue.busy || state.isolated;
    return field("Local ComfyUI service", choice);
  }

  function clearSource(inputOnly = false) {
    sourceEpoch++;
    changingSource = false;
    if (inputOnly) edits.changeSource();
    else {
      queue.clear();
      edits.reset(true);
    }
    if (drafts.image?.source) {
      URL.revokeObjectURL(drafts.image.source.url);
      delete drafts.image.source;
    }
    if (active() === "studio") draw();
    else root.replaceChildren();
  }

  async function chooseSource(draft, from) {
    if (changingSource) return;
    if (mediaJob) return toast("Wait for the render to finish before changing the starting image.");
    const ticket = ++sourceEpoch;
    changingSource = true;
    let result;
    try {
      result = from
        ? await prepareSource(
            api,
            new File([from.data], "image." + extensions[from.mime], { type: from.mime }),
          )
        : await pickSource(api);
    } finally {
      if (ticket === sourceEpoch) changingSource = false;
    }
    if (result.cancelled) return;
    if (ticket !== sourceEpoch || drafts.image !== draft) {
      await api("image-source-clear", { token: result.token });
      return;
    }
    if (draft.source) URL.revokeObjectURL(draft.source.url);
    edits.changeSource();
    draft.source = pickedSource(result);
    if (active() === "studio") draw();
  }

  async function discardSource(draft) {
    const source = draft.source;
    if (!source || mediaJob || changingSource) return;
    const ticket = ++sourceEpoch;
    changingSource = true;
    try {
      await api("image-source-clear", { token: source.token });
      if (drafts.image?.source === source) clearSource(true);
    } finally {
      if (ticket === sourceEpoch) changingSource = false;
    }
  }

  function clearSession() {
    session++;
    checks.clear();
    opening++;
    comfyDesktop = false;
    serviceVersion++;
    connectionError = "";
    clearSource();
    training?.clearSession();
    training = undefined;
    if (mediaJob) ctx.stop(mediaJob);
    mediaJob = null;
    for (const item of results) URL.revokeObjectURL(item.url);
    results = [];
    drafts = {};
    components = {};
    templates = {};
    takeNumbers = {};
    selected = {};
    mode = "image";
    root.replaceChildren();
  }

  async function refreshComponents(engine) {
    const epoch = session;
    const version = serviceVersion;
    const data = await api("image-components", { provider: engine, ...route(engine) });
    if (epoch === session && (engine !== "comfy" || version === serviceVersion))
      components[engine] = data;
  }

  async function open(which) {
    const ticket = ++opening;
    if (which) mode = which;
    root.replaceChildren(box("page", hint("Opening Create studio…")));
    if (!library()) await hardware();
    if (ticket !== opening || active() !== "studio") return;
    const incoming = await api("templates");
    if (ticket !== opening || active() !== "studio") return;
    templates = incoming;
    // Only inspect the native renderer when opening its image controls.
    const imageProvider = drafts.image?.provider || suggestedProvider();
    if (mode !== "image" || imageProvider !== "diffusion" || mediaJob) return draw();
    root.replaceChildren(
      box("page stack", header(), hint("Checking local render devices and components…")),
    );
    try {
      await refreshComponents("diffusion");
    } catch (e) {
      if (ticket !== opening || active() !== "studio") return;
      components.diffusion = emptyComponents;
      toast(e.message);
    }
    if (ticket === opening && active() === "studio") draw();
  }

  function draftInfo(which) {
    const draft = drafts[which];
    const engine = draft?.provider || (which === "image" && library() ? suggestedProvider() : "system");
    return {
      text: draft?.prompt || "",
      busy: !!mediaJob || !!training?.busy() || changingSource || edits.busy(),
      blocked:
        which === "image" && draft && edits.finish(draft)
          ? "Finish only does not use a prompt. In Create studio, select Whole image, Inpaint or Outpaint first."
          : "",
      limit: limit(engine, which),
    };
  }

  function suggestedProvider() {
    return !library().hardware.sd_cli || components.comfy?.checkpoints?.length ? "comfy" : "diffusion";
  }

  function applyComponent(draft, category, id) {
    if (category === "checkpoints") {
      draft.model = id;
      return true;
    }
    draft.adapters = true;
    if (category === "loras") return addLora(draft, id);
    samplerSettings(draft).vae = id;
    return true;
  }

  function matchDownload(draft) {
    const item = draft.pending;
    if (!item || draft.provider !== "comfy" || draft.workflow) return;
    const found = components.comfy?.[item.category]?.find((entry) => entry.label === item.name);
    if (!found) return;
    if (item.extras) {
      const addOns = item.extras.map((file) =>
        components.comfy[file.category]?.find((component) => component.label === file.name),
      );
      const missing = item.extras.find((_, i) => !addOns[i]);
      item.missing = missing?.name;
      if (missing) return;
      draft.model = found.id;
      selectProfile(draft, components.comfy);
      configureSet(
        draft,
        item.extras.map((file, i) => ({ category: file.category, id: addOns[i].id })),
      );
    }
    if (item.checkpoint) {
      const match = components.comfy.checkpoints.find((entry) => entry.label === item.checkpoint);
      if (!match) return;
      draft.model = match.id;
    }
    delete draft.pending;
    if (!applyComponent(draft, item.category, found.id)) toast(loraFull);
    else toast("Selected " + found.label + " in ComfyUI.");
  }

  function configureSet(draft, extras) {
    const prefs = samplerSettings(draft);
    prefs.loras = [];
    prefs.vae = "";
    for (const part of extras) applyComponent(draft, part.category, part.id);
  }

  async function useSet([main, ...others], comfyOnly) {
    if (!main || mediaJob || changingSource)
      return toast("Finish the current Studio action before loading a set.");
    const key = ["audio", "video"].includes(main.kind) ? main.kind : "image";
    const previous = drafts[key];
    const selectedEngine =
      comfyOnly || !library().hardware.sd_cli || previous?.provider === "comfy" ? "comfy" : "diffusion";
    if (previous?.workflow && selectedEngine === "comfy") {
      if (
        !(await confirmAction(
          "Use the starter workflow?",
          para("This replaces your custom workflow for this media type. Your prompt stays in Studio."),
          "Use starter",
        ))
      )
        return;
      if (previous !== drafts[key]) return;
      previous.workflow = "";
    }
    if (key !== "image") return use(main);
    const draft = (drafts.image ??= defaultDraft(selectedEngine));
    selectProvider(draft, selectedEngine);
    delete draft.pending;
    // Z-Image resolves its required decoder and encoder as one verified unit.
    const extras = main.zImage ? [] : others;
    if (selectedEngine === "comfy") {
      draft.pending = {
        category: "checkpoints",
        name: main.local_name,
        extras: extras.map((file) => ({ category: file.category, name: file.local_name })),
      };
      matchDownload(draft);
    } else {
      draft.model = main.id;
      configureSet(draft, extras);
    }
    return ctx.go("studio", "image");
  }

  function use(item) {
    if (item.kind === "audio" || item.kind === "video") {
      drafts[item.kind] = { ...defaultDraft("comfy"), prompt: drafts[item.kind]?.prompt || "" };
      toast("Check the ComfyUI workflow uses " + item.local_name + " and its required components.");
      return ctx.go("studio", item.kind);
    }
    const draft = (drafts.image ??= defaultDraft(suggestedProvider()));
    const preferComfy =
      draft.provider === "comfy" || !library().hardware.sd_cli || item.comfy_only || isFlux(item.family);
    selectProvider(draft, preferComfy ? "comfy" : "diffusion");
    delete draft.pending;
    if (preferComfy) {
      draft.pending = { category: item.category, name: item.local_name };
      matchDownload(draft);
    } else if (!applyComponent(draft, item.category, item.id)) toast(loraFull);
    return ctx.go("studio", "image");
  }

  async function train(draft) {
    if (queue.busy || queue.preparing || mediaJob)
      return toast("Finish the image queue before training.");
    const epoch = session;
    const { initTraining } = await import("./training.js");
    if (session !== epoch || active() !== "studio" || queue.busy || mediaJob) return;
    training ??= initTraining({
      ...ctx,
      comfyDesktop,
      localService: serviceLabel(),
      refreshStudio: async (item) => {
        const started = session;
        await hardware();
        if (started !== session || active() !== "studio") return;
        let message = "LoRA imported. Choose a matching checkpoint and select it in Studio.";
        if (item && drafts.image?.provider === "comfy") {
          drafts.image.pending = { category: "loras", name: item.label, checkpoint: item.checkpoint };
          message = "LoRA imported. Connect this library and scan ComfyUI to select it.";
        } else if (item?.model && library().hardware.sd_cli) {
          const image = { ...(drafts.image ?? defaultDraft("diffusion")) };
          selectProvider(image, "diffusion");
          if (item.model) image.model = item.model;
          image.adapters = true;
          if (addLora(image, item.id)) {
            drafts.image = image;
            message = "LoRA imported. Review the selected checkpoint and adapter.";
          } else message = loraFull;
        }
        await open("image");
        if (started === session && active() === "studio") toast(message);
      },
    });
    training.open(draft.model);
  }

  async function refresh(draft) {
    const epoch = session;
    const engine = draft.provider;
    const version = serviceVersion;
    if (engine === "diffusion") await hardware();
    if (epoch !== session) return;
    try {
      await refreshComponents(engine);
      if (engine === "comfy" && version !== serviceVersion) return;
      if (epoch !== session || active() !== "studio" || draft.provider !== engine) return;
      if (engine === "comfy") {
        connectionError = "";
        matchDownload(draft);
      }
    } catch (error) {
      if (epoch !== session || (engine === "comfy" && version !== serviceVersion)) return;
      delete components[engine];
      if (engine === "comfy")
        connectionError = error.message + " Start " + serviceLabel() + " and reconnect.";
      else problem(error);
    }
    if (epoch === session && active() === "studio") draw();
  }

  async function importFile(draft, category) {
    const epoch = session;
    const result = await api("image-import", { confirm: true, category });
    if (epoch !== session || result.cancelled) return;
    await refreshComponents("diffusion");
    if (epoch !== session || active() !== "studio" || draft.provider !== "diffusion") return;
    if (category === "vae") samplerSettings(draft).vae = result.id;
    if (category === "loras" && !addLora(draft, result.id)) toast(loraFull);
    else toast("Imported " + result.label + " on this device.");
    draw();
  }

  function workflowEditor(draft) {
    const edit = editArea(
      draft.workflow || JSON.stringify(templates[mode].workflow, null, 2),
      "Paste a ComfyUI API-format workflow",
      98304,
      16,
    );
    edit.className = "code";
    const file = input("", "", "file");
    file.accept = ".json";
    file.hidden = true;
    file.onchange = async () => {
      const f = file.files[0];
      if (!f) return;
      if (f.size > 98304) return toast("Choose a workflow under 96 KiB.");
      edit.value = await f.text();
    };
    const reset = btn("Use starter", "refresh", async () => {
      const current = await api("templates");
      if (!edit.isConnected) return;
      templates = current;
      edit.value = JSON.stringify(templates[mode].workflow, null, 2);
    });
    const apply = btn(
      "Apply workflow",
      "check",
      () => {
        try {
          if (edit.value.length > 98304) throw Error();
          const data = JSON.parse(edit.value);
          if (!data || Array.isArray(data) || typeof data !== "object") throw Error();
          draft.workflow =
            JSON.stringify(data) === JSON.stringify(templates[mode].workflow) ? "" : edit.value;
        } catch {
          return toast("Use a JSON object up to 96 KiB.");
        }
        closeModal();
        draw();
      },
      "primary",
    );
    modal(
      "ComfyUI workflow",
      stack(
        para(templates[mode].help),
        hint(
          "Use API-format JSON with {{prompt}} in CLIPTextEncode. Only supported built-in nodes are accepted. Literal values override the controls.",
        ),
        row(
          reset,
          file,
          btn("Import JSON", "file", () => file.click()),
        ),
        edit,
      ),
      [btn("Cancel", null, closeModal), apply],
      "wide",
    );
  }

  async function restore(item, variation) {
    const previous = drafts.image;
    const revision = session;
    const valid = () =>
      revision === session && active() === "studio" && mode === "image" && drafts.image === previous;
    if (changingSource || edits.busy() || queue.preparing)
      return toast("Wait for the starting image to finish loading.");
    if (mediaJob) return toast("Wait for the current render before reusing settings.");
    if (item.settings.edit?.finishOnly) return toast("Choose Use as input to finish an image again.");
    if (previous?.workflow && item.provider === "comfy") {
      const replace = await confirmAction(
        "Replace your custom workflow?",
        para(
          "Applying these settings clears the current image workflow and restores the starter controls.",
        ),
        "Use starter",
      );
      if (!replace || !valid()) return;
    }
    if (
      (item.settings.edit || edits.hasChanges()) &&
      !(await confirmAction(
        "Restore generation settings only?",
        para(
          "Review the source again. Drawn masks, guides, LoRA timing and finishing controls will be reset.",
        ),
        "Restore settings",
      ))
    )
      return;
    if (!valid()) return;
    if (item.provider === "diffusion" && !library().inventory.some((i) => i.id === item.model))
      return toast("That checkpoint is no longer installed.");
    if (item.provider === "comfy" && item.comfyDesktop !== comfyDesktop)
      return toast("Switch to the original ComfyUI service and scan it before reusing settings.");
    if (item.provider === "comfy" && !components.comfy?.checkpoints?.some((x) => x.id === item.model))
      return toast("Scan ComfyUI for that checkpoint first.");
    if (
      item.provider === "comfy" &&
      (item.settings.fluxVariant || "") !== verifiedFlux(components.comfy, item.model)
    )
      return toast("The checkpoint profile changed. Reconnect ComfyUI and review its settings.");
    if (!!item.settings.zImage !== verifiedZImage(components[item.provider], item.model))
      return toast("The Z-Image files changed. Reconnect and review the model.");
    if ((item.turboVariant || "") !== verifiedTurbo(components[item.provider], item.model))
      return toast("The Turbo checkpoint changed. Reconnect and review the model.");
    const available = components[item.provider];
    if (
      item.settings.loras?.some((lora) => !available?.loras?.some((entry) => entry.id === lora.id)) ||
      (item.settings.vae && !available?.vae?.some((entry) => entry.id === item.settings.vae))
    )
      return toast("A selected LoRA or VAE is missing. Refresh the component list and check the files.");
    const source = drafts.image?.source;
    if (
      item.preset &&
      item.raw !== null &&
      (drafts.image?.prompt || drafts.image?.negative) &&
      !(await confirmAction(
        "Replace the current image prompt?",
        stack(
          hint("Applying this preset also replaces the negative prompt."),
          make("pre", "", item.raw),
        ),
        "Apply preset",
      ))
    )
      return;
    if (!valid()) return;
    if (!item.preset && source?.token !== item.settings.initImage) {
      const accepted = await confirmAction(
        "Restore settings without the original image?",
        para(
          item.settings.initImage
            ? "The original starting image has been removed. Review the current image or add a new one before rendering."
            : "This take used a prompt only. Restoring it removes the current starting image.",
        ),
        "Restore settings",
      );
      if (!accepted || !valid()) return;
      if (!item.settings.initImage) await discardSource(drafts.image);
      if (!valid()) return;
    }
    const {
      width,
      height,
      steps,
      cfg,
      seed,
      negative,
      loras,
      vae,
      sampler,
      scheduler,
      clipSkip,
      tile,
      vaeTiling,
    } = item.settings;
    const draft = {
      ...defaultDraft(item.provider),
      model: item.model,
      source: drafts.image?.source,
      strength: item.settings.strength ?? 0.65,
      fluxVariant: item.settings.fluxVariant,
      turboVariant: item.turboVariant,
      zImage: !!item.settings.zImage,
      fluxGuidance: item.settings.fluxGuidance,
      advanced: true,
      workflow: item.provider === "comfy" ? "" : drafts.image?.workflow,
      previousModels: drafts.image?.previousModels,
      prompt: item.raw ?? drafts.image?.prompt ?? "",
      width,
      height,
      steps,
      cfg,
      device: item.settings.device,
      compute: item.settings.compute ? { ...COMPUTE_DEFAULTS, ...item.settings.compute } : undefined,
      advancedDevice: !!item.settings.compute,
      seed: variation ? -1 : seed,
      negative: item.preset && item.raw === null ? drafts.image?.negative || "" : negative,
      params: true,
      adapters: !!(loras || vae),
      lists: drafts.image?.lists,
    };
    Object.assign(samplerSettings(draft), {
      loras: loras?.map((v) => ({ ...v })) || [],
      vae: vae || "",
      sampler: sampler || "",
      scheduler: scheduler || "",
      clipSkip: clipSkip || 0,
      tile: tile || "",
      vaeTiling: !!vaeTiling,
    });
    edits.reset();
    drafts.image = draft;
    draw();
    root.querySelector(".studioform").scrollIntoView({ block: "start" });
    toast(
      variation
        ? "Restored the image settings with a fresh random seed."
        : item.preset
          ? "Preset applied. Review the inputs and device before rendering."
          : "Restored the prompt, checkpoint and seed.",
    );
  }

  function preview(item) {
    const tag = item.mime.split("/")[0];
    const player = make(tag === "image" ? "img" : tag);
    const caption = hint(item.raw);
    player.controls = true;
    player.alt = "Generated result";
    player.src = item.url;
    player.onerror = () =>
      (caption.textContent = "Preview is unavailable. Save the file to open it in a compatible player.");
    const settings = item.settings;
    const actions = box("row wrap studio-take-actions");
    if (settings && !settings.edit?.finishOnly)
      actions.append(
        btn("Reuse settings", "sliders", () => restore(item, false), "subtle"),
        btn("New seed", "refresh", () => restore(item, true), "subtle"),
      );
    const draft = drafts.image;
    if (
      item.mode === "image" &&
      draft &&
      (draft.provider === "diffusion" || (draft.provider === "comfy" && !draft.workflow))
    )
      actions.append(btn("Use as input", "image", () => chooseSource(draft, item), "subtle"));
    if (item.mode === "image")
      actions.append(
        btn("Use as background", "palette", () => ctx.appearance.fromImage(item.data), "subtle"),
      );
    actions.append(
      spacer(),
      ...collection.actions(item),
      tool("Discard this output", "trash", () => drop(item)),
    );
    const facts = item.note
      ? make(
          "details",
          "studio-facts",
          make("summary", "", settings ? summary(settings) : "Prompt details"),
          stack(
            hint(item.note.model),
            ...item.note.labels.map((v) => hint(v)),
            make("pre", "", item.prompt),
            settings?.negative ? hint("Negative prompt") : null,
            settings?.negative ? make("pre", "", settings.negative) : null,
          ),
        )
      : hint(item.mime + " · " + format(item.size));
    return box(
      "preview stack",
      box("display", player),
      box(
        "studio-info stack",
        row(
          box(
            "grow",
            heading(provider(item.provider).name),
            settings ? hint(item.note.labels[0]) : null,
            caption,
          ),
          btn("Save as…", "download", () => saveMedia(item)),
        ),
        facts,
        actions,
      ),
    );
  }

  function syncControls() {
    const submit = root.querySelector("button[name=generate]");
    if (!submit) return;
    const canQueue = submit.dataset.queue === "yes";
    const busy = queue.busy && !canQueue;
    const full = canQueue && queue.full;
    submit.disabled = submit.dataset.blocked === "yes" || busy || full;
    submit.lastChild.textContent = busy
      ? "Finish image queue first"
      : full
        ? "Image queue full"
        : queue.busy
          ? "Add to queue"
          : submit.dataset.label;
    const service = root.querySelector("[name=comfyService]");
    if (service) service.disabled = !!mediaJob || queue.busy || state.isolated;
  }

  function drawOutputs() {
    const display = root.querySelector(".outputs");
    if (!display) return;
    display.replaceChildren();
    syncControls();
    const toolbar = collection.tools(mode === "image");
    if (toolbar) display.append(toolbar);
    const panel = queue.panel();
    if (panel) display.append(panel);
    if (!galleryRoom(results))
      display.append(notice("Gallery full. Save and remove an output before generating more.", "image"));
    const takes = results.filter((r) => r.mode === mode);
    const output = takes.find((item) => item.take === selected[mode]) || takes[0];
    if (mediaJob) display.append(ctx.meter(mediaJob));
    if (output) display.append(preview(output));
    else
      display.append(
        box(
          "empty canvas",
          box("mediaicon", icon(ctx.kindInfo[mode][1], 40)),
          heading(mediaNames[mode] + " preview"),
          para("Your result will appear here."),
        ),
      );
    if (takes.length > 1) {
      const gallery = box("studio-gallery");
      gallery.setAttribute("aria-label", "Recent outputs");
      const recent = takes.slice(0, 6);
      if (!recent.includes(output)) recent[recent.length - 1] = output;
      for (const item of recent) {
        const button = btn(
          "Take " + item.take,
          null,
          () => {
            selected[mode] = item.take;
            drawOutputs();
            root.querySelector(".studio-gallery [aria-pressed=true]")?.focus();
          },
          "studio-take",
        );
        button.setAttribute("aria-pressed", String(item === output));
        button.title = item.settings ? summary(item.settings) : "Take " + item.take;
        if (mode === "image") {
          const image = make("img");
          image.alt = "";
          image.src = item.url;
          button.prepend(image);
        }
        gallery.append(button);
      }
      display.append(gallery, hint(galleryLimit));
    }
  }

  function remember(request, target, note, kind, data) {
    if (!Object.hasOwn(extensions, data.type))
      throw Error("This media format cannot be opened in the studio.");
    const take = (takeNumbers[kind] = (takeNumbers[kind] || 0) + 1);
    results.unshift({
      mode: kind,
      provider: target.provider,
      comfyDesktop: !!target.comfyDesktop,
      take,
      model: target.model,
      turboVariant: note?.turboVariant,
      settings: note && !note.custom && provider(target.provider).local ? request.options : null,
      note,
      prompt: request.prompt,
      raw: request.raw,
      mime: data.type,
      data,
      url: URL.createObjectURL(data),
      size: data.size,
    });
    selected[kind] = take;
  }

  function plan(draft, target) {
    const engine = target.provider;
    if (mode === "image" && edits.finish(draft)) {
      target.model = "image-finish";
      const runs = [finishRun(draft)];
      const labels = [serviceLabel(), ...edits.plan(draft, null, runs)];
      return { runs, note: { model: "Finish starting image", labels } };
    }
    const raw = draft.prompt.trim();
    if (!raw) throw Error("Enter a prompt first.");
    if (mode === "image") {
      if (engine === "comfy") {
        const workflow = draft.workflow ? JSON.parse(draft.workflow) : templates.image.workflow;
        target.model = workflowModel(workflow, target.model);
        if (draft.workflow) {
          const checkpoint = components.comfy?.checkpoints?.find((entry) => entry.id === target.model);
          const issue = checkpointProblem(checkpoint, engine, true);
          if (issue) throw Error(issue);
        }
      }
      const installed = components[engine] || emptyComponents;
      const runs = imagePlan(
        draft,
        draft.lists ?? starterLists(),
        installed,
        prepare,
        templates.image.workflow,
      );
      const chosen =
        engine === "diffusion" ? library().inventory.find((f) => f.id === target.model) : null;
      if (engine === "diffusion" && !chosen)
        throw Error("Install a full image checkpoint in Model library first.");
      const options = runs[0].options;
      const matches = checkLoras(installed, target.model, options.loras);
      const note = {
        model: chosen?.file || (target.model === "workflow" ? "Custom workflow" : target.model),
        labels: [
          ...labelsFor(options, namedLoras(installed, library().inventory)),
          ...matches.map((pair) => pair.summary),
          ...(options.vae ? [checkDecoder(installed, target.model, options.vae).summary] : []),
          ...describeCompute(options.compute, installed),
        ],
        unknown: matches.some((pair) => pair.status === "Unknown"),
        custom: engine === "comfy" && !!draft.workflow,
        fit: chosen?.fit?.reason
          ? "Library default · " +
            chosen.fit.reason +
            " Actual memory use with custom settings or split devices is unknown."
          : "",
      };
      if (options.zImage) {
        const entry = installed.checkpoints.find((x) => x.id === target.model);
        note.labels.push("Z-Image Turbo · RES multistep · Shift 3");
        note.labels.push(...entry.files.map((file) => "Required · " + file));
      }
      if (draft.turboVariant && !note.custom && provider(engine).local) {
        note.turboVariant = draft.turboVariant;
        note.labels.push(turboLabel(draft.turboVariant) + " checkpoint");
      }
      if (options.initImage) note.labels.push(sourceLabel(draft.source, options.strength));
      note.labels.push(
        ...edits.plan(draft, installed.checkpoints?.find((v) => v.id === target.model)?.family, runs),
      );
      if (engine === "comfy") note.labels.unshift("Device managed by " + serviceLabel());
      return { runs, note };
    }
    const prompt = prepare(raw, mode, !provider(engine).local);
    if (prompt.length > limit(engine, mode))
      throw Error(
        "Shorten the prompt or custom instructions to fit " +
          limit(engine, mode).toLocaleString() +
          " characters.",
      );
    const options = {};
    if (mode === "speech") options.voice = draft.voice;
    if (engine === "comfy") {
      const { width, height, steps, cfg, seed, negative } = draft;
      const workflow = draft.workflow ? JSON.parse(draft.workflow) : templates[mode].workflow;
      Object.assign(options, { width, height, steps, cfg, seed, negative, workflow });
    }
    return { runs: [{ raw, prompt, options }], note: null };
  }

  async function createMedia(draft) {
    if (mediaJob || queue.preparing) return;
    if (!galleryRoom(results)) return toast("Save and remove gallery outputs before generating more.");
    if (training?.busy()) return toast("Finish training before rendering.");
    if (checks.busy()) return toast("Finish or cancel the render check first.");
    if ((changingSource || edits.busy()) && mode === "image")
      return toast("Wait for the starting image to finish loading.");
    const epoch = session,
      requestedMode = mode;
    const p = provider(draft.provider);
    const target = { provider: p.id, model: draft.model, prepared: true, ...route(p.id) };
    let batch;
    try {
      batch = plan(draft, target);
      if (p.id === "comfy" && batch.note?.unknown) {
        // Large ComfyUI installations are scanned with a metadata budget.
        // Resolve the actual selection before showing a compatibility warning.
        const form = root.querySelector(".studioform");
        const submit = form.querySelector("button[name=generate]");
        form.inert = true;
        const label = submit.lastChild;
        label.textContent = "Checking LoRA compatibility…";
        try {
          const checked = await api("image-compatibility", {
            provider: "comfy",
            ...route("comfy"),
            model: target.model,
            loras: batch.runs[0].options.loras.map((v) => v.id),
          });
          if (session !== epoch || !form.isConnected || active() !== "studio") return;
          for (const category of ["checkpoints", "loras"]) {
            const current = components.comfy[category];
            components.comfy[category] = current.map(
              (entry) => checked[category].find((v) => v.id === entry.id) || entry,
            );
          }
          draw();
          batch = plan(draft, target);
        } finally {
          label.textContent = "Generate image";
          form.inert = false;
        }
      }
    } catch (error) {
      return problem(error);
    }
    const { runs, note } = batch;
    if (p.local && requestedMode === "image" && note) return queue.submit(target, batch, draft);
    if (queue.busy) return toast("Finish the local image queue first.");
    if (p.id === "comfy" && !note) {
      const request = runs[0];
      if (
        !(await confirmAction(
          "Send " + mediaNames[requestedMode].toLowerCase() + " workflow?",
          stack(
            heading(serviceLabel()),
            para("ComfyUI keeps its own history and saved outputs."),
            make("pre", "", request.prompt),
            request.options.negative ? para("Negative prompt · " + request.options.negative) : null,
            make(
              "details",
              "meta",
              make("summary", "", "Workflow and settings"),
              make("pre", "", JSON.stringify(request.options, null, 2)),
            ),
          ),
          "Send to ComfyUI",
        ))
      )
        return;
    }
    if (p.id === "comfy" && !!target.comfyDesktop !== comfyDesktop) return;
    if (session !== epoch || mediaJob || active() !== "studio" || mode !== requestedMode) return;
    const ctrl = {
      mode: requestedMode,
      message: p.local ? "Starting…" : "Waiting for cloud approval…",
    };
    mediaJob = ctrl;
    draw();
    root.querySelector(".meter")?.scrollIntoView({ block: "nearest" });
    let shared = [];
    try {
      shared = p.local
        ? []
        : await authorize(
            [target],
            runs[0].prompt,
            requestedMode,
            "studio-" + requestedMode,
            runs[0].options.voice,
          );
      if (!shared || ctrl.stop || epoch !== session || active() !== "studio" || mode !== requestedMode)
        return;
      if (!p.local) runs[0].prompt = shared[0].prompt;
      for (const [i, request] of runs.entries()) {
        if (epoch !== session || ctrl.stop) return;
        const device = p.id === "diffusion" ? note.labels[0] + " · " : "";
        const prefix =
          device + (runs.length > 1 ? "Iteration " + (i + 1) + " of " + runs.length + " · " : "");
        ctrl.id = null;
        const report = ({ message, progress }) => {
          ctrl.update?.({ message: prefix + message, progress: (i + progress) / runs.length });
        };
        report({ message: "Starting…", progress: 0 });
        const data = await job(
          "generate",
          {
            ...target,
            mode: requestedMode,
            prompt: request.prompt,
            ...shared[i],
            options: request.options,
            confirm: p.id === "diffusion" ? target.model : target.comfyDesktop ? "comfy-desktop" : p.id,
          },
          ctrl,
          report,
        );
        if (epoch !== session || ctrl.stop) return;
        remember(request, target, note, requestedMode, data);
        if (i + 1 < runs.length) drawOutputs();
      }
      toast(runs.length > 1 ? runs.length + " images ready." : mediaNames[requestedMode] + " ready.");
    } catch (error) {
      if (epoch === session && !ctrl.stop) problem(error);
    } finally {
      if (shared?.length) await releaseApprovals(ctx, shared);
      if (epoch === session) {
        mediaJob = null;
        if (active() === "studio") draw();
      }
    }
  }

  function header() {
    const tabs = group(
      Object.keys(mediaNames).map((id) => [id, mediaNames[id], ctx.kindInfo[id][1]]),
      mode,
      (id) => {
        if (id === mode) return;
        if (id === "image") return open(id);
        opening++;
        mode = id;
        draw();
      },
    );
    return section("Create studio", "Generate media locally or with a cloud API.", tabs);
  }

  function draw() {
    if (!templates.image) return;
    const supported = state.providers.filter((p) => p.modes[mode]);
    const image = mode === "image";
    const draft = (drafts[mode] ??= defaultDraft(image ? suggestedProvider() : supported[0].id));
    const p = provider(draft.provider);
    const direct = p.id === "diffusion";
    const comfy = p.id === "comfy";
    const custom = comfy && !!draft.workflow;
    const finish = image && edits.finish(draft);
    const available = components[p.id] || emptyComponents;
    const engine = menu(
      supported.map((x) => [
        x.id,
        x.id === "diffusion" ? x.name : x.name + (x.local ? " · Local" : " · Cloud"),
      ]),
      p.id,
      (value) => {
        selectProvider(draft, value);
        if (value === "diffusion") return open("image");
        draw();
      },
    );
    const models = direct
      ? library()
          .inventory.filter(
            (i) =>
              i.kind === "image" &&
              i.category === "checkpoints" &&
              !i.comfy_only &&
              !checkpointProblem(i, "diffusion"),
          )
          .map((i) => [i.id, i.file])
      : comfy && image
        ? (available.checkpoints || [])
            .filter((entry) => entry.family !== "split")
            .map((entry) => ({ ...entry, unsupported: !!checkpointProblem(entry) }))
            .sort((a, b) => Number(a.unsupported) - Number(b.unsupported))
            .map(({ id, label, unsupported, zImage }) => [
              id,
              unsupported ? label + " · Unsupported" : zImage ? "Z-Image Turbo · " + label : label,
            ])
        : p.modes[mode].length
          ? p.modes[mode]
          : ctx.knownModels(p.id);
    const stale =
      image &&
      p.local &&
      draft.model &&
      !models.some((m) => (Array.isArray(m) ? m[0] : m) === draft.model);
    const choices = stale ? [...models, [draft.model, "Unavailable"]] : models;
    const model = menu(choices.length ? choices : [["", "Connect first"]], draft.model, (v) => {
      draft.model = v;
      if (image && p.local) draw();
    });
    draft.model = model.value;
    if (image) selectProfile(draft, available);
    const selectedCheckpoint = available.checkpoints?.find((entry) => entry.id === draft.model);
    const base = selectedCheckpoint?.family;
    const flux = image && isFlux(base);
    const issue = image && p.local && checkpointProblem(selectedCheckpoint, p.id, custom);
    const cloudLocked = !p.local && (!state.cloud || !state.keys.includes(p.id));
    const fields = box("studio-source", field("Provider", engine));
    const form = box("stack studioform");
    if (image && p.local) form.append(viewSwitch(draft, base, draw));
    form.append(fields);
    if (comfy) form.append(serviceField());
    if (comfy && image && !finish) {
      const scan = tool("Scan ComfyUI for checkpoints, LoRAs and VAEs", "refresh", async () => {
        scan.disabled = true;
        try {
          await refresh(draft);
        } finally {
          scan.disabled = false;
        }
      });
      fields.append(box("row scan", field("Checkpoint", model), scan));
      if (!models.length || connectionError) {
        form.append(
          connectPanel(
            components.comfy,
            connectionError,
            () => refresh(draft),
            ctx.browseImages,
            serviceLabel(),
          ),
        );
      } else
        form.append(
          hint(
            "Device managed by ComfyUI · " +
              models.length +
              (models.length === 1 ? " checkpoint" : " checkpoints"),
          ),
        );
      if (ctx.comfySetup) form.append(ctx.comfySetup(comfyDesktop));
      if (draft.pending) {
        const pending = draft.pending;
        form.append(
          box(
            "row studio-pending",
            hint(
              (custom ? "Restore the starter to select " : "Connect this library and scan to select ") +
                (pending.missing || pending.name),
            ),
            tool("Dismiss pending model", "close", () => {
              delete draft.pending;
              draw();
            }),
          ),
        );
      }
    } else if (direct && (!library().hardware.sd_cli || !models.length)) {
      form.append(
        notice(
          !library().hardware.sd_cli
            ? "Install the on-device image engine or choose ComfyUI."
            : "Add a full SD 1.5 or SDXL checkpoint to render on this device.",
          "image",
        ),
        row(
          btn("Browse models", "cube", ctx.browseImages),
          btn(
            "Use ComfyUI",
            "link",
            () => {
              selectProvider(draft, "comfy");
              draw();
            },
            "subtle",
          ),
        ),
      );
    } else if (!comfy) fields.append(field(direct ? "Checkpoint" : "Model", model));
    if (!finish && stale && (comfy || models.length))
      form.append(hint("The selected checkpoint is unavailable. Refresh or choose another checkpoint."));
    if (!finish && issue) form.append(notice(issue, "cube"));
    const compute = direct ? advancedDevice(draft, components.diffusion, library().hardware) : null;
    if (direct) {
      const check = checks.studio(draft, components.diffusion);
      form.append(
        devicePanel(
          draft,
          components.diffusion,
          () => refresh(draft),
          library().hardware.sd_cli,
          () => {
            compute.update();
            check.update();
          },
        ),
        check.panel,
      );
    }
    const submit = btn(
      finish ? "Finish image" : "Generate " + mediaNames[mode].toLowerCase(),
      "sparkle",
      () => createMedia(draft),
      "primary",
    );
    submit.name = "generate";
    submit.dataset.label = submit.lastChild.textContent;
    submit.dataset.queue = image && p.local ? "yes" : "no";
    const disabled =
      !!mediaJob ||
      (!finish && !!issue) ||
      cloudLocked ||
      (!finish && !!stale) ||
      (direct && (!library().hardware.sd_cli || !models.length)) ||
      (comfy && image && !finish && ((!custom && !model.value) || !!draft.pending));
    submit.dataset.blocked = disabled ? "yes" : "no";
    submit.disabled = disabled;
    if (cloudLocked)
      form.append(
        btn(state.locked ? "Cloud access is locked" : "Set up in Privacy & keys", "lock", () =>
          ctx.go("privacy"),
        ),
      );
    if (mode === "speech") {
      const voice = menu(p.voices, draft.voice, (v) => (draft.voice = v));
      draft.voice = voice.value;
      form.append(field("Voice", voice));
      if (p.id === "system")
        form.append(
          hint(
            model.value === "say"
              ? "Uses your Mac’s local voice."
              : "Install eSpeak NG on this device to use local speech.",
          ),
        );
    }

    const prompt = editArea(draft.prompt, examples[mode], limit(p.id, mode), mode === "speech" ? 7 : 4);
    prompt.id = "studio-prompt";
    const scriptPreview = make("pre", "instruction-preview");
    const combined = make(
      "details",
      "model-request",
      make(
        "summary",
        "",
        image ? "Template with custom instructions" : "Preview with custom instructions",
      ),
      scriptPreview,
    );
    prompt.oninput = () => {
      draft.prompt = prompt.value;
      scriptPreview.textContent = prepare(draft.prompt, mode, !p.local);
      combined.hidden = scriptPreview.textContent === draft.prompt.trim();
      combined.classList.toggle("warn", scriptPreview.textContent.length > prompt.maxLength);
    };
    prompt.oninput();
    if (!finish)
      form.append(
        image
          ? promptField(draft, "Prompt", prompt)
          : field(mode === "speech" ? "Script" : "Prompt", prompt),
        combined,
      );

    if (p.local && image) {
      const conflictHint = hint();
      conflictHint.classList.add("warn");
      conflictHint.setAttribute("role", "status");
      if (!custom) {
        const source = sourcePanel(
          draft,
          !!mediaJob,
          () => chooseSource(draft),
          () => discardSource(draft),
          draw,
          finish,
        );
        if (!draft.source) source.append(submit);
        form.append(source);
        if (comfy) form.append(edits.panel(draft));
        if (draft.source) form.append(submit);
        form.append(conflictHint);
        if (!finish && draft.zImage) form.append(zImagePreset(draft, draw));
        else if (!finish && draft.turboVariant) form.append(turboPresets(draft, draw, form));
        else if (!finish && !draft.advanced)
          form.append(simplePresets(draft, available, library().inventory, draw));
      } else if (draft.source)
        form.append(hint("Starting image is inactive while using a custom workflow."));
      if (!finish) form.append(...imageSettings(draft, base));
      if (!custom && !finish)
        form.append(
          componentsPanel(draft, namedLoras(available, library().inventory), {
            path: library().hardware.root,
            browseLoras: ctx.browseLoras || ctx.browseImages,
            getDecoder:
              !draft.turboVariant && ["sd15", "sdxl"].includes(base) ? () => ctx.showSet(base) : null,
            compatibility(conflict) {
              submit.dataset.blocked = disabled || conflict ? "yes" : "no";
              submit.disabled = disabled || !!conflict || queue.full;
              submit.title = conflict ? conflict.summary : "";
              conflictHint.hidden = !conflict;
              conflictHint.textContent = conflict
                ? conflict.summary + ". Review LoRAs & VAE below."
                : "";
            },
            train: () => train(draft),
            refresh: () => refresh(draft),
            importFile: (category) => importFile(draft, category),
            changed: compute?.update,
            prompt,
          }),
        );
      if (compute && draft.advanced) form.append(compute.panel);
    } else if (image && draft.source) {
      form.append(hint("Text only. Your starting image stays on this device."));
    } else if (comfy) {
      const negative = input("What to avoid…", draft.negative);
      negative.oninput = () => (draft.negative = negative.value);
      const seed = numberField(draft.seed, -1, 4294967295);
      seed.oninput = () => (draft.seed = seed.valueAsNumber);
      form.append(
        make(
          "details",
          "params",
          make("summary", "", "Generation settings"),
          stack(field("Negative prompt", negative), field("Seed (−1 random)", seed)),
        ),
      );
    }
    if (comfy && !finish && (!image || custom || (draft.advanced && !flux && !draft.zImage))) {
      form.append(
        row(
          flux || draft.zImage
            ? null
            : btn("Workflow JSON", "code", () => workflowEditor(draft), "subtle"),
          custom
            ? btn(
                "Restore starter",
                "refresh",
                () => {
                  draft.workflow = "";
                  matchDownload(draft);
                  draw();
                },
                "subtle",
              )
            : chip("Starter"),
        ),
        custom && image
          ? hint(
              "The custom graph controls sampling and model components. Restore the starter for LoRA controls and iterations.",
            )
          : hint(templates[mode].help),
      );
    }
    if (!submit.parentElement) form.append(submit);
    if (comfy && (mode === "audio" || mode === "video"))
      form.append(btn("Get model files", "download", () => ctx.showSet(mode), "subtle"));
    if (comfy) form.append(hint("ComfyUI keeps its own history and output files."));
    if (direct)
      form.append(hint("Large renders can take minutes. Stop chat models first to free memory."));
    root.replaceChildren(box("page stack", header(), box("studiogrid", form, box("stack outputs"))));
    drawOutputs();
    ctx.updateTips();
  }

  function tipContext() {
    const draft = drafts[mode];
    if (!draft || !library()) return { mode };
    const name = draft.provider;
    const service = provider(name)?.local ? name : "cloud";
    const image = mode === "image";
    const connection = service === "comfy";
    const info = { mode, service, connected: !!draft.model, queue: queue.busy };
    if (connection) info.port = comfyDesktop ? 8000 : 8188;
    if (service === "cloud") return info;
    if (!image) return { ...info, starter: fileSets.find((item) => item.id === mode) };
    const entry = components[name]?.checkpoints?.find((item) => item.id === draft.model);
    const file = library().inventory.find((item) =>
      connection ? item.local_name === (draft.pending?.name || entry?.label) : item.id === draft.model,
    );
    const starter = setFor(file);
    const profile = draft.zImage
      ? "zimage"
      : draft.fluxVariant
        ? "flux"
        : draft.turboVariant
          ? "turbo"
          : "";
    return {
      ...info,
      starter,
      profile,
      connected: !draft.pending && !!entry,
      custom: connection && !!draft.workflow,
      advanced: draft.advanced,
      source: !!draft.source,
      addons: !!root.querySelector(".adapters[open]"),
    };
  }
  return {
    open,
    draw,
    clearSession,
    clearSource,
    draftInfo,
    use,
    useSet,
    tipContext,
    hardwareCheck: checks.hardware,
  };
}

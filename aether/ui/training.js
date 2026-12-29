import {
  $,
  make,
  box,
  row,
  stack,
  para,
  hint,
  heading,
  chip,
  btn,
  commitButton,
  field,
  input,
  select,
  numberField,
  notice,
  toast,
  modal,
  closeModal,
  requireValid,
} from "./kit.js";

const defaults = {
  name: "MyAdapter",
  checkpoint: "",
  folder: "",
  caption: "",
  resolution: 512,
  steps: 16,
  rank: 4,
  rate: 0.0001,
  seed: 7,
  precision: "bf16",
};

function overview(plan) {
  const details = [
    ["Checkpoint", plan.checkpoint],
    ["Dataset", "All supported images in input/" + plan.folder],
    ["Caption", plan.caption],
    [
      "Training",
      plan.steps +
        (plan.steps === 1 ? " step" : " steps") +
        " · Rank " +
        plan.rank +
        " · " +
        plan.precision.toUpperCase(),
    ],
    ["Crop", plan.resolution + " × " + plan.resolution + " · Center"],
    ["Optimizer", "AdamW · Learning rate " + plan.rate + " · Seed " + plan.seed],
    ["Save to", "output/Aether_" + plan.name + "_*.safetensors"],
  ];
  return make(
    "dl",
    "train-card train-summary",
    ...details.flatMap(([key, value]) => [make("dt", "", key), make("dd", "", value)]),
  );
}

// Training is an explicit local workflow. Opening or restoring a draft never
// contacts ComfyUI. Re-open the dialog to follow a hidden job.
export function initTraining(ctx) {
  const { localService, comfyDesktop } = ctx;
  let form = { ...defaults },
    inputs = null,
    task = null,
    outcome = null,
    panel = null,
    epoch = 0;

  function current() {
    return panel?.isConnected && $("dialog").open;
  }

  function show(title, contents, actions) {
    panel = contents;
    modal(title, contents, [ctx.trainingTips(), ...actions], "wide studio-train");
  }

  function intro() {
    const step = (index, text) => box("train-step", make("span", "", index), para(text));
    show(
      "Train a LoRA",
      stack(
        row(chip("Local fine-tuning"), hint(localService)),
        heading("Teach a checkpoint a new subject or style"),
        para("Train a separate adapter on your own images. The original checkpoint stays unchanged."),
        box(
          "stack train-card",
          step(
            "1",
            "Start a trusted ComfyUI installation with built-in LoRA training. Disable API and custom nodes.",
          ),
          step(
            "2",
            "Put a full SD 1.5 or SDXL checkpoint in models/checkpoints. Use a .safetensors file.",
          ),
          step(
            "3",
            "Create a folder such as input/MySet in ComfyUI. Add a few small PNG, JPEG or WebP images you have permission to train on.",
          ),
        ),
        hint(
          "Aether checks supported nodes and lists folders and checkpoints. You’ll review the run before training.",
        ),
      ),
      [btn("Close", null, closeModal), btn("Scan local trainer", "scan", () => begin(), "primary")],
    );
  }

  function configure() {
    if (!inputs.checkpoints.length || !inputs.folders.length) {
      show(
        "Set up training inputs",
        stack(
          heading(inputs.checkpoints.length ? "Add a dataset" : "Add a full checkpoint"),
          para(
            "ComfyUI needs a .safetensors checkpoint in models/checkpoints and a folder like input/MySet with your training images.",
          ),
          hint(
            "Use short English file and folder names without nested paths. Scan again after adding the files.",
          ),
        ),
        [btn("Setup guide", "back", intro), btn("Scan again", "refresh", () => begin(), "primary")],
      );
      return;
    }
    const name = input("e.g. SkyStudy", form.name);
    Object.assign(name, {
      maxLength: 32,
      required: true,
      pattern: "[A-Za-z0-9][A-Za-z0-9_\\-]{0,31}",
      title: "Use 1–32 letters or numbers, with optional dashes and underscores.",
    });
    const caption = input("e.g. sky-study, pastel clouds at dusk", form.caption);
    Object.assign(caption, { maxLength: 500, required: true });
    const pick = (label, values, chosen) => {
      const menu = select([["", label], ...values], chosen);
      menu.required = true;
      return menu;
    };
    const controls = {
      checkpoint: pick("Choose checkpoint", inputs.checkpoints, form.checkpoint),
      folder: pick("Choose input folder", inputs.folders, form.folder),
      name,
      caption,
      resolution: select(
        [256, 384, 512, 768, 1024].map((n) => [String(n), n + " × " + n]),
        String(form.resolution),
      ),
      steps: numberField(form.steps, 1, 5000),
      rank: select([1, 2, 4, 8, 16, 32].map(String), String(form.rank)),
      rate: numberField(form.rate, 0.000001, 0.001, 0.000001),
      precision: select(
        [
          ["bf16", "BF16"],
          ["fp32", "FP32"],
        ],
        form.precision,
      ),
      seed: numberField(form.seed, 0, 4294967295),
    };
    for (const [key, control] of Object.entries(controls)) control.name = key;
    function readInputs() {
      form = Object.fromEntries(
        Object.entries(controls).map(([key, element]) => [
          key,
          typeof defaults[key] === "number" ? Number(element.value) : element.value.trim(),
        ]),
      );
    }
    function reviewInputs() {
      if (!requireValid(Object.values(controls))) return;
      if (!caption.value.trim() || /[:/\\<>{}]/u.test(caption.value.normalize("NFKC"))) {
        caption.focus();
        return toast("Enter a caption without paths, colons or model directives.");
      }
      readInputs();
      review();
    }
    show(
      "Train a LoRA",
      stack(
        row(chip("Local trainer"), hint(localService)),
        field("Base checkpoint", controls.checkpoint),
        box("pair", field("Dataset in ComfyUI input", controls.folder), field("Adapter name", name)),
        field("Shared caption for every image", caption),
        hint(
          "Include a distinctive word you’ll reuse in prompts. Images are center-cropped to a square.",
        ),
        box(
          "train-inputs",
          field("Resolution", controls.resolution),
          field("Training steps", controls.steps),
          field("Rank", controls.rank),
          field("Learning rate", controls.rate),
          field("Precision", controls.precision),
          field("Seed", controls.seed),
        ),
        hint(
          "Try 256 × 256, rank 2 and one step to check compatibility. BF16 needs hardware support. FP32 uses more memory and can fail on CPU.",
        ),
      ),
      [
        btn("Rescan", "refresh", () => {
          readInputs();
          begin();
        }),
        btn("Review training", "right", reviewInputs, "primary"),
      ],
    );
  }

  function review() {
    const rights = input("", "", "checkbox");
    const approve = btn(
      "Start training",
      "play",
      () => {
        if (rights.checked && current()) begin({ ...form });
      },
      "primary",
    );
    approve.disabled = true;
    rights.onchange = () => {
      approve.disabled = !rights.checked;
    };
    show(
      "Review LoRA training",
      stack(
        row(chip("One run"), hint(localService)),
        overview(form),
        notice(
          "ComfyUI reads the entire selected folder and keeps its history and output. Training can take hours and use substantial memory.",
          "chip",
        ),
        hint(
          "Aether sends these settings to the local trainer. Stop a running job inside ComfyUI. Closing this dialog only hides progress.",
        ),
        make(
          "label",
          "train-rights",
          rights,
          "I checked this folder and have permission to train on these images.",
        ),
      ),
      [btn("Edit settings", "back", configure), approve],
    );
  }

  function monitor(work) {
    const meter = make("progress");
    meter.setAttribute("aria-label", "Checking the local trainer");
    const label = make("strong");
    const stop = btn(
      work.plan ? "Cancel if queued" : "Stop scan",
      "stop",
      () => {
        stop.disabled = true;
        ctx.stop(work.control);
      },
      "danger",
    );
    stop.disabled = !!work.control.stop;
    work.render = () => {
      label.textContent = work.message;
      if (work.fraction) meter.value = work.fraction;
      else meter.removeAttribute("value");
      meter.setAttribute("aria-label", work.message);
    };
    work.render();
    show(
      work.plan ? "Training LoRA" : "Scanning local trainer",
      stack(
        row(chip(work.plan?.name || "Local scan"), hint(localService)),
        box("stack train-card", label, meter),
        work.plan
          ? hint(
              "Cancel if queued stops monitoring and asks ComfyUI to remove this pending job. Use ComfyUI to see individual steps or stop an active run.",
            )
          : null,
        hint("You can hide this panel and reopen it with Train LoRA."),
      ),
      [stop, btn("Hide", null, closeModal)],
    );
  }

  async function begin(plan = null) {
    if (task) return;
    const work = { control: {}, plan, message: "Connecting to local trainer…" };
    task = work;
    if (!plan) inputs = null;
    outcome = null;
    monitor(work);
    try {
      const response = await ctx.job(
        plan ? "training-run" : "training-scan",
        {
          ...(comfyDesktop ? { confirm: "comfy-desktop", comfyDesktop: true } : { confirm: true }),
          ...(plan ? { settings: plan } : {}),
        },
        work.control,
        ({ progress, message }) => {
          work.fraction = progress;
          work.message = message;
          work.render();
        },
      );
      if (task !== work) return;
      if (plan) outcome = { plan, prefix: response.prefix };
      else inputs = response;
    } catch (error) {
      if (task !== work) return;
      outcome = {
        plan,
        error: work.control.stop
          ? plan
            ? "Monitoring stopped. Check ComfyUI for running work."
            : "Local scan stopped."
          : error.message || "Check your local trainer.",
      };
    } finally {
      if (task === work) {
        task = null;
        if (current()) display();
        else if (!$("dialog").open) toast("Open Train LoRA to review the result.");
      }
    }
  }

  function result() {
    const { error, plan, prefix } = outcome;
    const edit = () => {
      outcome = null;
      display();
    };
    if (error) {
      show(
        plan ? "Check training status" : "Check local trainer",
        stack(
          notice(error, "help"),
          hint(
            plan
              ? "Review the ComfyUI queue before submitting another run. Aether does not retry jobs automatically."
              : "Start " + localService + " with the built-in training nodes enabled.",
          ),
        ),
        [btn("Close", null, closeModal), btn(plan ? "Edit settings" : "Setup guide", "back", edit)],
      );
      return;
    }
    show(
      "Training complete",
      stack(
        row(chip("Saved by ComfyUI", "good"), hint(localService)),
        heading("Your new LoRA"),
        box(
          "stack train-card",
          hint("In the ComfyUI output folder, choose the .safetensors file starting with"),
          make("code", "", prefix),
        ),
        para(
          "Choose this file to copy it to the Aether library. Use the same checkpoint and include the caption’s trigger word when you generate.",
        ),
        hint("Base checkpoint · " + plan.checkpoint),
        hint("Training caption · " + plan.caption),
      ),
      [btn("New run", "refresh", edit), commitButton("Import LoRA…", "file", importFile)],
    );
  }

  async function importFile() {
    const token = epoch;
    const saved = outcome;
    const { prefix, plan } = saved;
    const item = await ctx.api("image-import", { confirm: true, category: "loras" });
    if (token !== epoch || item.cancelled || outcome !== saved) return;
    const match = ctx
      .library()
      ?.inventory.find(
        (m) => m.kind === "image" && m.category === "checkpoints" && m.local_name === plan.checkpoint,
      );
    const trained = item.label.startsWith(prefix + "_");
    if (current()) closeModal();
    outcome = null;
    await ctx.refreshStudio(
      trained
        ? { id: item.id, label: item.label, checkpoint: plan.checkpoint, model: match?.id }
        : undefined,
    );
  }

  function display() {
    if (task) monitor(task);
    else if (outcome) result();
    else if (inputs) configure();
    else intro();
  }

  return {
    busy: () => !!task,
    open(modelId) {
      if (!task && !outcome) {
        const checkpoint = ctx.library()?.inventory.find((m) => m.id === modelId);
        form.checkpoint = checkpoint?.local_name || modelId || form.checkpoint;
      }
      display();
    },
    clearSession() {
      epoch++;
      if (task) ctx.stop(task.control);
      if (current()) closeModal();
      form = { ...defaults };
      task = inputs = outcome = panel = null;
    },
  };
}

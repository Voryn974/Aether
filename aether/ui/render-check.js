// A fixed, private workload shared by Hardware and the on-device Studio controls.
import {
  $,
  box,
  btn,
  closeModal,
  commitButton,
  field,
  heading,
  hint,
  make,
  modal,
  notice,
  para,
  row,
  select,
  stack,
  toast,
} from "./kit.js";
import { MAX_TAKES, renderDevices } from "./studio-plan.js";

const SIZES = [256, 384, 512, 768, 1024];
const dimensions = (n) => n + " × " + n;
const rate = (n) => (n < 0.01 ? "<0.01" : n.toFixed(2));
const seconds = (n) => rate(n) + " s";

function platform(hw) {
  if (hw.os === "Darwin")
    return "The bundled engine requires Apple silicon and macOS 26 or later for CPU and Metal.";
  if (hw.os === "Windows" || hw.os === "Linux")
    return (
      hw.os +
      " " +
      (hw.arch || "") +
      " · Bundled GPU rendering needs a compatible Vulkan driver and loader."
    );
  return "GPU options depend on the installed engine and graphics driver.";
}

function measured(result, peers) {
  const { size, totalSeconds, renderSeconds, verifySeconds, stepsPerSecond, imagesPerMinute } =
    result;
  const next = SIZES[SIZES.indexOf(size) - 1];
  const count = Math.min(MAX_TAKES, Math.floor(imagesPerMinute));
  const tip =
    count === 0
      ? "Allow over a minute for one check." +
        (next ? " For quicker previews, test " + dimensions(next) + "." : "")
      : "At this pace, allow about a minute for up to " +
        count +
        (count === 1 ? " image" : " images") +
        " in sequence at the same settings.";
  const fastest =
    peers.length > 1 ? peers.reduce((a, b) => (a.totalSeconds < b.totalSeconds ? a : b)) : null;
  return box(
    "card stack",
    heading("Render completed · " + seconds(totalSeconds)),
    hint(
      "Checkpoint verification " + seconds(verifySeconds) + " · Render " + seconds(renderSeconds),
    ),
    para(rate(stepsPerSecond) + " effective steps/s · " + rate(imagesPerMinute) + " checks/min"),
    hint(
      "Render time includes startup, model loading, two steps and PNG validation. Checks per minute include checkpoint verification.",
    ),
    fastest &&
      hint(
        "Shortest check for this model and size this session · " +
          fastest.label +
          " · " +
          seconds(fastest.totalSeconds),
      ),
    para("Studio renders one image at a time. " + tip),
    hint(
      "This verifies one render with the requested backend and resolution. It does not measure GPU utilization or guarantee other workloads.",
    ),
    make("details", "params", make("summary", "", "Output SHA-256"), hint(result.sha256)),
  );
}

export function initRenderCheck(ctx, busy, redraw) {
  let history = [],
    current = null,
    epoch = 0;
  let hardwareUpdate, hardwareButton, studioUpdate;

  function clear() {
    epoch++;
    if (current) ctx.stop(current.control);
    history = [];
    current = hardwareUpdate = hardwareButton = studioUpdate = null;
  }

  function status() {
    hardwareUpdate?.();
    studioUpdate?.();
  }

  function progress(task) {
    const stop = btn("Cancel check", "stop", () => {
      ctx.stop(task.control);
      stop.disabled = true;
      task.message.textContent = "Stopping…";
    });
    stop.disabled = !!task.control.stop;
    modal(
      "Checking render speed",
      stack(
        heading(task.label + " · " + dimensions(task.size)),
        hint(task.checkpoint),
        task.message,
        hint(
          "If you close this window, the check continues. Open Check render speed again to cancel.",
        ),
      ),
      [btn("Hide", null, closeModal), stop],
    );
  }

  async function run(view, task) {
    if (current || busy()) return toast("Finish the active job first.");
    const { model, device, size } = task;
    task.control = {};
    task.message = para("Starting…");
    task.message.setAttribute("role", "status");
    current = task;
    progress(task);
    status();
    let error = "";
    try {
      const result = await ctx.job(
        "render-check",
        {
          model,
          device,
          size,
          confirm: model + ":" + device + ":" + size,
        },
        task.control,
        (update) => {
          if (!task.control.stop) task.message.textContent = update.message;
        },
      );
      if (current !== task || task.control.stop) return;
      history = [
        { ...result, label: task.label },
        ...history.filter((r) => r.model !== model || r.device !== device || r.size !== size),
      ].slice(0, 12);
    } catch (e) {
      error = e.message;
    } finally {
      if (current === task) {
        current = null;
        status();
        if (task.control.stop) error = "Check cancelled. No new measurement recorded.";
        // The user can hide a running check and reopen it in a different view.
        // Never apply the result to a detached or superseded Studio draft.
        if ($("dialog").open && task.message.isConnected)
          review(
            view.button.isConnected && ctx.active() === view.screen
              ? view
              : { ...view, draft: null },
            task,
            error,
          );
        else if (!$("dialog").open) toast(error || "Render check complete. Review it in Hardware.");
      }
    }
  }

  function review(view, previous = {}, error = "") {
    const { devices, models, draft } = view;
    const model = select(
      models.map((m) => [m.id, m.label]),
      previous.model || draft?.model,
    );
    model.name = "checkModel";
    model.disabled = !!draft;
    const choices = devices.map((d) => [d.id, d.label]);
    const initial = previous.device || draft?.device || "cpu";
    if (!devices.some((d) => d.id === initial))
      choices.unshift(["", "Unavailable · choose a device"]);
    const device = select(choices, initial);
    device.name = "checkDevice";
    const size = select(
      SIZES.map((n) => [String(n), dimensions(n)]),
      String(previous.size || 256),
    );
    size.name = "checkSize";
    const details = stack();
    const go = btn(
      "Run local check",
      "chip",
      () =>
        run(view, {
          model: model.value,
          checkpoint: model.selectedOptions[0].textContent,
          device: device.value,
          label: device.selectedOptions[0].textContent,
          size: Number(size.value),
        }),
      "primary",
    );
    const update = () => {
      go.disabled = !device.value || !model.value;
      const peers = history.filter(
        (r) =>
          r.model === model.value &&
          r.size === Number(size.value) &&
          devices.some((d) => d.id === r.device),
      );
      const last = peers.find((r) => r.device === device.value);
      details.replaceChildren();
      if (!last) return;
      details.append(measured(last, peers));
      if (draft)
        details.append(
          btn("Use this device and size", "chip", () => {
            if (busy() || current) return toast("Finish the active job first.");
            Object.assign(draft, { device: last.device, width: last.size, height: last.size });
            closeModal();
            redraw();
            toast("Device and size applied. Other settings and stage overrides are unchanged.");
          }),
        );
    };
    model.onchange = device.onchange = size.onchange = update;
    update();
    modal(
      "Check render speed",
      stack(
        error ? notice(error, "chip") : null,
        field("Installed checkpoint", model),
        field("Render device", device),
        !devices.some((d) => d.gpu)
          ? hint("No compatible GPU listed. " + platform(ctx.library().hardware))
          : null,
        field("Test resolution", size),
        details,
        hint(
          "One temporary local image · Euler / Simple · 2 steps · CFG 1 · Seed 42 · Automatic device settings",
        ),
        hint(
          "Fixed prompt “Blue mountains above a still lake, early morning light, watercolor”. Your draft and images stay out of this check. No uploads or downloads.",
        ),
        hint(
          "Allow seconds to several minutes. The engine stops after 30 minutes, plus verification time. Cancel at any time. Only results from this session are shown.",
        ),
      ),
      [btn("Close", null, closeModal), go],
    );
    if (!draft) model.focus();
  }

  function focusHardwareCheck() {
    if (ctx.active() !== "library" || !hardwareButton?.isConnected || hardwareButton.disabled) return;
    const dialog = $("dialog");
    const active = document.activeElement;
    if (!dialog.open && (active === document.body || dialog.contains(active))) hardwareButton.focus();
  }

  // Hardware can repaint from a newer inventory while the local scan is running.
  // The open dialog owns the response, even if the original button is replaced.
  async function scanHardware() {
    const ticket = epoch;
    const dialog = $("dialog");
    const pending = para("Reading local checkpoints and render devices…");
    pending.setAttribute("role", "status");
    modal("Check render speed", pending, [btn("Close", null, closeModal)]);
    const ownsDialog = () =>
      ticket === epoch && ctx.active() === "library" && dialog.open && pending.isConnected;
    function returnFocus() {
      if (dialog.open) return; // A queued close from an earlier dialog.
      dialog.removeEventListener("close", returnFocus);
      if (ticket === epoch) focusHardwareCheck();
    }
    dialog.addEventListener("close", returnFocus);
    try {
      const data = await ctx.api("image-components", { provider: "diffusion" });
      if (!ownsDialog()) return null;
      // A completed import can switch the library to Installed during a scan.
      if (!hardwareButton?.isConnected || hardwareButton.disabled) {
        pending.textContent = "The model library changed. Reopen Hardware and try again.";
        return null;
      }
      return data;
    } catch (error) {
      if (ownsDialog()) pending.textContent = error.message || "Could not read local devices.";
      return null;
    }
  }

  function trigger(draft, available) {
    const summary = hint();
    const latest = () =>
      draft
        ? history.find((r) => r.model === draft.model && r.device === (draft.device || "cpu"))
        : history[0];
    const makeButton = draft ? commitButton : btn;
    const button = makeButton(
      "Check render speed",
      "clock",
      async () => {
        if (!button.isConnected || $("dialog").open) return;
        if (current) return progress(current);
        if (busy()) return toast("Finish the active job first.");
        const ticket = epoch;
        const screen = ctx.active();
        const data = draft
          ? available || (await ctx.api("image-components", { provider: "diffusion" }))
          : await scanHardware();
        if (!data || ticket !== epoch || screen !== ctx.active()) return;
        if (draft && (!button.isConnected || $("dialog").open)) return;
        const models = data.checkpoints || [];
        if (!models.length || (draft && !models.some((m) => m.id === draft.model))) {
          modal(
            "Check render speed",
            para("Install and select a complete SD checkpoint first."),
            [btn("Close", null, closeModal), btn("Browse models", "cube", ctx.browseImages)],
          );
          return $("close").focus();
        }
        const previous = draft
          ? latest()
          : history.find((r) => models.some((m) => m.id === r.model));
        review({ devices: renderDevices(data), models, draft, button, screen }, previous || {});
      },
      "secondary",
    );
    const update = () => {
      const last = latest();
      button.disabled = !current && !ctx.library()?.hardware.sd_cli;
      summary.textContent = current
        ? "Running · Open to cancel"
        : last
          ? "Last check · " +
            last.label +
            " · " +
            dimensions(last.size) +
            " · " +
            seconds(last.totalSeconds)
          : "";
      summary.hidden = !summary.textContent;
    };
    if (draft) studioUpdate = update;
    else {
      // A dismissed scan can return focus before the refreshed panel is attached.
      if (hardwareButton === document.activeElement)
        queueMicrotask(() => {
          if (hardwareButton === button) focusHardwareCheck();
        });
      hardwareButton = button;
      hardwareUpdate = update;
    }
    update();
    return { panel: row(button, summary), update };
  }

  function hardware() {
    return box(
      "card stack",
      heading("On-device render check"),
      hint(
        "Measure one image with an installed checkpoint on your CPU or GPU. " +
          platform(ctx.library().hardware),
      ),
      trigger().panel,
    );
  }

  return { hardware, studio: trigger, clear, busy: () => !!current };
}

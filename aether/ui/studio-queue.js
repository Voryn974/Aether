import {
  box,
  btn,
  chip,
  format,
  heading,
  hint,
  make,
  problem,
  row,
  spacer,
  toast,
  tool,
} from "./kit.js";
import { estimateRemaining, ImageQueue } from "./image-queue.js";
import { pinImages } from "./image-leases.js";

// Retain a preview handle independent of the editable draft. The raster itself
// is the same cleaned blob. Removing the draft can revoke its own URL safely.
function capture(source, inputs) {
  const urls = [];
  let bytes = 0;
  function snapshot(item) {
    if (!item) return null;
    const url = URL.createObjectURL(item.blob);
    urls.push(url);
    bytes += item.blob.size;
    return { url, width: item.width, height: item.height };
  }
  return {
    source: snapshot(source),
    inputs: inputs.map(snapshot),
    bytes,
    release() {
      for (const url of urls.splice(0)) URL.revokeObjectURL(url);
    },
  };
}

function duration(ms) {
  if (ms < 60000) return Math.ceil(ms / 1000) + " sec";
  if (ms < 3600000) return Math.ceil(ms / 60000) + " min";
  return (ms / 3600000).toFixed(1) + " hr";
}

export function studioQueue(ctx, { review, edits, remember, ready, changed, room }) {
  let revision = 0;
  let checking = false;
  let pinning = false;
  const queue = new ImageQueue({
    room,
    render: (target, prompt, options, control, report) =>
      ctx.job(
        "generate",
        {
          ...target,
          mode: "image",
          prompt,
          options,
          confirm:
            target.provider === "diffusion"
              ? target.model
              : target.comfyDesktop
                ? "comfy-desktop"
                : "comfy",
        },
        control,
        report,
      ),
    receive: (request, target, note, data) => remember(request, target, note, "image", data),
    stop: ctx.stop,
    changed,
    finished(entry) {
      toast(entry.runs.length === 1 ? "Image ready." : entry.runs.length + " images ready.");
    },
    failed: problem,
  });

  async function submit(target, batch, draft) {
    if (checking || !ready(target)) return;
    if (queue.full) return toast("Finish or remove a batch before adding another.");
    checking = true;
    const mine = revision;
    const { runs, note } = structuredClone(batch);
    let proof, lease;
    try {
      proof = capture(runs[0].options.initImage ? draft.source : null, edits.inputs(runs));
      const action = queue.count ? "Add to queue" : "";
      if (!(await review(target, runs, note, proof.source, edits.review(runs, proof.inputs), action)))
        return;
      if (mine !== revision || !ready(target)) return;
      pinning = true;
      changed();
      lease = await pinImages(ctx.api, runs[0].options);
      if (mine === revision) pinning = false;
      if (mine !== revision || !ready(target)) return;
      queue.enqueue({ target, runs, note, proof, lease });
      proof = lease = null; // Ownership transferred to the queue.
      ctx.root.querySelector(".studio-queue")?.scrollIntoView({ block: "nearest" });
    } catch (error) {
      if (mine === revision) problem(error);
    } finally {
      proof?.release();
      if (lease) await lease.release().catch(() => {});
      if (mine === revision) {
        checking = false;
        pinning = false;
        changed();
      }
    }
  }

  async function retry(entry) {
    if (checking || queue.full) return;
    const { target, note, proof, index, lease } = entry;
    if (!ready(target))
      return toast("Return to Image and finish other Studio operations before retrying.");
    const mine = revision;
    checking = true;
    try {
      if (!(await lease.available())) {
        if (revision === mine) {
          queue.remove(entry);
          toast("The input expired. Prepare a new render.");
        }
        return;
      }
      if (
        revision !== mine ||
        !ready(target) ||
        !queue.interrupted.includes(entry) ||
        document.querySelector("dialog[open]")
      )
        return;
      const remaining = entry.runs.slice(index);
      const approved = await review(
        target,
        remaining,
        note,
        proof.source,
        edits.review(remaining, proof.inputs),
        "Retry remaining",
      );
      if (!approved || mine !== revision || !ready(target)) return;
      if (!queue.retry(entry, true)) return toast("This batch changed. Check the queue again.");
      if (queue.paused) toast("Review the order and choose Resume queue when ready.");
    } catch (error) {
      if (revision === mine) problem(error);
    } finally {
      if (revision === mine) checking = false;
    }
  }

  function card(entry, status, position = -1) {
    const { id, index, runs, note, proof } = entry;
    const job = box("studio-job stack");
    job.dataset.batch = id;
    const first = runs[index] || runs[0];
    const excerpt = first.raw?.replace(/\s+/g, " ").trim().slice(0, 96);
    const label = "#" + id + " · " + (excerpt || note.model);
    const remaining = runs.length - index;
    const fact = remaining + (remaining === 1 ? " image" : " images") + " left";
    const caption = make("strong", "queue-model", label);
    caption.title = label;
    job.append(
      row(caption, spacer(), chip(status)),
      hint(
        fact +
          (proof.bytes ? " · " + format(proof.bytes) + " inputs" : "") +
          (index ? " · " + index + " ready" : ""),
      ),
    );
    const details = make(
      "details",
      "queue-details",
      make(
        "summary",
        "",
        first.options.width +
          " × " +
          first.options.height +
          (first.options.steps ? " · " + first.options.steps + " steps" : "") +
          " · Details",
      ),
      hint(note.model),
      ...note.labels.map((description) => hint(description)),
      note.fit ? hint(note.fit) : null,
      ...runs.slice(index).map((run) => make("pre", "", run.prompt || "Finish starting image")),
    );
    job.append(details);
    if (entry.control) {
      const meter = ctx.meter(entry.control);
      if (Number.isFinite(entry.control.progress))
        meter.querySelector("progress").value = entry.control.progress;
      job.append(meter);
    } else {
      const controls = box("row wrap queue-actions");
      if (position >= 0) {
        const move = (by) => {
          queue.move(entry, by);
          const parent = ctx.root.querySelector('[data-batch="' + id + '"]');
          parent?.querySelector("button:not(:disabled)")?.focus({ preventScroll: true });
        };
        const up = btn("Earlier", null, () => move(-1), "subtle");
        const down = btn("Later", null, () => move(1), "subtle");
        up.disabled = !position;
        down.disabled = position === queue.waiting.length - 1;
        controls.append(up, down);
      } else {
        if (entry.reason !== "Stopped") job.append(hint(entry.reason));
        const again = btn("Review retry", "refresh", () => retry(entry), "subtle");
        again.disabled = queue.full;
        controls.append(again);
      }
      controls.append(
        spacer(),
        tool("Remove batch " + id, "trash", () => queue.remove(entry)),
      );
      job.append(controls);
    }
    return job;
  }

  function panel() {
    if (!queue.count && !queue.interrupted.length && !pinning) return null;
    const area = box("studio-queue stack");
    area.setAttribute("aria-label", "Local image queue");
    area.setAttribute("role", "region");
    const title = heading("Image queue");
    const header = row(title, spacer());
    if (queue.count) {
      header.append(
        chip(queue.count + " / 6"),
        btn(
          queue.paused ? "Resume queue" : "Pause queue",
          queue.paused ? "play" : "pause",
          () => {
            if (queue.paused && !room()) return toast("Save and remove an output before resuming.");
            queue.pause(!queue.paused);
          },
          "subtle",
        ),
      );
    }
    area.append(header);
    if (pinning) area.append(box("meter stack", hint("Preparing the reviewed image inputs…")));
    if (queue.current || queue.waiting.length) {
      const entries = [queue.current, ...queue.waiting].filter(Boolean);
      const estimate = estimateRemaining(entries, queue.timings);
      const status = queue.paused
        ? queue.current
          ? "Pausing after this image"
          : "Paused"
        : estimate
          ? "About " + duration(estimate) + " left at the last matching speed"
          : "One image at a time · Timing needs a matching render";
      const live = hint(
        !room() && queue.paused
          ? "Gallery full. Save and remove an output, then choose Resume queue."
          : status,
      );
      live.setAttribute("role", "status");
      area.append(live);
      if (queue.current) area.append(card(queue.current, "Rendering"));
      queue.waiting.forEach((entry, i) => area.append(card(entry, "Waiting", i)));
    }
    if (queue.interrupted.length) {
      area.append(
        hint(
          "Review to retry unfinished images. The three latest stopped or failed batches keep their inputs here until removed or cleared.",
        ),
      );
      for (const entry of queue.interrupted)
        area.append(card(entry, entry.reason === "Stopped" ? "Stopped" : "Failed"));
    }
    return area;
  }

  return {
    submit,
    panel,
    clear() {
      revision++;
      pinning = false;
      checking = false;
      queue.clear();
    },
    get busy() {
      return !!queue.count;
    },
    get full() {
      return queue.full;
    },
    get preparing() {
      return checking;
    },
    get active() {
      return !!queue.current;
    },
  };
}

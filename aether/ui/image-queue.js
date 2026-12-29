// One lane for explicitly reviewed local images. No grant, credential or timer
// survives a profile change. A paused batch returns to the front after the
// current take, without repeating images that already reached the gallery.
export const BATCH_LIMIT = 6;
export const RETRY_LIMIT = 3;
const localRenderers = new Set(["diffusion", "comfy"]);

export function workKey(target, options) {
  return JSON.stringify([
    target.provider,
    target.model,
    !!target.comfyDesktop,
    options.width,
    options.height,
    options.steps,
    options.sampler,
    options.strength,
    options.compute,
    !!options.edit?.finishOnly,
    options.edit?.scale,
    options.edit?.guides?.length,
    options.loras?.length,
  ]);
}

export function estimateRemaining(entries, timings) {
  let count = 0,
    estimate = 0;
  for (const job of entries) {
    for (const take of job.runs.slice(job.index)) {
      const observed = timings.get(workKey(job.target, take.options));
      if (!observed || job.note.custom) return null;
      count++;
      const fraction = job.control && take === job.runs[job.index] ? job.fraction : 0;
      estimate += observed * (1 - fraction);
    }
  }
  return count ? Math.max(1000, Math.round(estimate)) : null;
}

function dispose(entry) {
  entry.lease.release().catch(() => {});
  entry.proof?.release();
}

export class ImageQueue {
  constructor({
    render,
    receive,
    stop,
    changed,
    finished,
    failed,
    room = () => true,
    clock = () => performance.now(),
  }) {
    this.room = room;
    Object.assign(this, { render, receive, stop, changed, finished, failed, clock });
    this.waiting = [];
    this.interrupted = [];
    this.current = null;
    this.paused = false;
    this.timings = new Map();
    this.serial = 0;
  }

  get count() {
    return this.waiting.length + (this.current ? 1 : 0);
  }

  get full() {
    return this.count >= BATCH_LIMIT;
  }

  enqueue({ target, runs, note, lease, proof }) {
    if (!localRenderers.has(target.provider) || target.approval || !runs?.length || !note)
      throw Error("Only approved local image batches can join the queue.");
    if (this.full) throw Error("The queue holds six batches. Finish or remove a batch first.");
    const entry = {
      ...structuredClone({ target, runs, note }),
      id: ++this.serial,
      lease,
      proof,
      index: 0,
      fraction: 0,
      control: null,
      reason: "",
    };
    this.waiting.push(entry);
    this.pump();
    return entry;
  }

  pause(value) {
    this.paused = !!value;
    this.pump();
  }

  move(entry, direction) {
    const i = this.waiting.indexOf(entry);
    const j = i + direction;
    if (i < 0 || ![-1, 1].includes(direction) || j < 0 || j >= this.waiting.length) return;
    [this.waiting[i], this.waiting[j]] = [this.waiting[j], this.waiting[i]];
    this.changed();
  }

  remove(entry) {
    for (const group of [this.waiting, this.interrupted]) {
      const i = group.indexOf(entry);
      if (i < 0) continue;
      group.splice(i, 1);
      dispose(entry);
      if (!this.count) this.paused = false;
      this.changed();
      return;
    }
  }

  // Only invoked after a new review of the exact remaining requests.
  retry(entry, reviewed) {
    const i = this.interrupted.indexOf(entry);
    if (i < 0 || !reviewed || this.full) return false;
    this.interrupted.splice(i, 1);
    entry.reason = "";
    entry.fraction = 0;
    this.waiting.push(entry);
    this.pump();
    return true;
  }

  clear() {
    const entries = this.waiting.concat(this.interrupted);
    if (this.current) {
      this.stop(this.current.control);
      entries.push(this.current);
    }
    this.waiting = [];
    this.interrupted = [];
    this.current = null;
    this.paused = false;
    this.serial = 0;
    this.timings.clear();
    for (const entry of entries) dispose(entry);
    this.changed();
  }

  pump() {
    if (!this.current && this.waiting.length && !this.room()) this.paused = true;
    if (this.current || this.paused || !this.waiting.length) {
      this.changed();
      return;
    }
    const entry = this.waiting.shift();
    this.current = entry;
    entry.control = { mode: "image", message: "Preparing local image…", stop: false };
    this.changed();
    void this.perform(entry);
  }

  async perform(entry) {
    const { control, lease, runs, target, note } = entry;
    let error;
    try {
      while (entry.index < runs.length && !control.stop) {
        const available = await lease.available();
        if (this.current !== entry || control.stop || this.paused) break;
        if (!available) throw Error("The starting image or guide expired. Prepare a new render.");
        const request = runs[entry.index];
        const options = lease.map(request.options);
        const started = this.clock();
        control.id = null;
        const report = ({ message, progress }) => {
          if (this.current !== entry || control.stop) return;
          const prefix = target.provider === "diffusion" ? note.labels[0] + " · " : "";
          const iteration =
            runs.length > 1 ? "Iteration " + (entry.index + 1) + " of " + runs.length + " · " : "";
          if (Number.isFinite(progress)) entry.fraction = Math.max(0, Math.min(1, progress));
          control.progress = (entry.index + entry.fraction) / runs.length;
          control.message = prefix + iteration + message;
          control.update?.({ message: control.message, progress: control.progress });
        };
        report({ message: "Starting…", progress: 0 });
        const output = await this.render(target, request.prompt, options, control, report);
        if (this.current !== entry || control.stop) return;
        const key = workKey(target, options);
        const duration = Math.max(1, this.clock() - started);
        if (this.timings.size >= 32) this.timings.delete(this.timings.keys().next().value);
        this.timings.set(key, duration);
        this.receive(request, target, note, output);
        entry.index++;
        entry.fraction = 0;
        if (entry.index < runs.length && !this.room()) this.paused = true;
        if (this.paused) break;
        if (entry.index < runs.length) this.changed();
      }
    } catch (problem) {
      error = problem;
    } finally {
      // Clearing or locking destroys the old queue even if a late job resolves.
      if (this.current === entry) {
        this.current = null;
        entry.control = null;
        if (control.stop || error) {
          entry.reason = control.stop ? "Stopped" : error.message || "Rendering failed";
          this.interrupted.unshift(entry);
          if (this.interrupted.length > RETRY_LIMIT) dispose(this.interrupted.pop());
          // A failed local service should not consume the entire queue.
          this.paused = this.waiting.length > 0;
          if (!control.stop) this.failed(error);
        } else if (entry.index < runs.length) {
          this.waiting.unshift(entry);
        } else {
          dispose(entry);
          this.finished(entry);
          if (!this.waiting.length) this.paused = false;
        }
        this.pump();
      }
    }
  }
}

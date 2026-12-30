// Chat-capable models only. No automatic discovery of local HTTP services.
import { make, box, row, stack, para, hint, chip, format, notice, confirmAction } from "./kit.js";
import { releaseApprovals } from "./sharing.js";
import { limitLabel, promptLimit } from "./chat-limits.js";

export async function getMembers(ctx, extras = false) {
  await ctx.refresh();
  const { inventory, hardware } = await ctx.api("library");
  const members = [];
  for (const entry of inventory) {
    if (entry.kind !== "chat" || entry.category !== "gguf") continue;
    const file = entry.file.split("/").pop();
    members.push({
      key: entry.id,
      id: entry.id,
      provider: "llama",
      model: "aether-local",
      name: file,
      title: file + " · Downloaded",
      detail:
        (entry.repo || "Local GGUF") +
        " · " +
        format(entry.size) +
        (entry.limits ? " · " + limitLabel(entry.limits) : ""),
      promptLimit: entry.limits?.prompt,
      ready: !!hardware.llama_server || ctx.state.running?.id === entry.id,
      local: true,
    });
  }
  for (const p of ctx.state.providers) {
    if (!p.modes.chat || p.id === "llama") continue;
    if (p.local ? !extras : !ctx.state.cloud || !ctx.state.keys.includes(p.id)) continue;
    for (const model of p.local ? ctx.knownModels(p.id) : p.modes.chat) {
      members.push({
        key: p.id + "/" + model,
        provider: p.id,
        model,
        local: p.local,
        title: model + " · " + p.name,
        name: model,
        detail: p.name,
        ready: true,
      });
    }
  }
  return members;
}

export function planText(plan, strategy = "auto") {
  if (plan.reuse) return "Uses your running local model.";
  const count = Object.keys(plan.needs).length;
  const need = "About " + format(plan.needed) + " needed · " + format(plan.budget) + " RAM budget";
  if (plan.tooLarge.length) return need + " · " + plan.tooLarge.length + " over budget";
  if (plan.parallel && count > 1 && strategy === "sequential") return need + " · One at a time";
  if (!plan.parallel && count > plan.limit)
    return (
      need + " · " + plan.limit + " concurrent worker" + (plan.limit === 1 ? "" : "s") + " available"
    );
  return need + (count > 1 ? (plan.parallel ? " · Can run together" : " · Run one at a time") : "");
}

// Review the entire set first. If any confirmation is declined nothing gets sent.
export async function approveMembers(
  ctx,
  members,
  prompt,
  strategy,
  valid = () => true,
  prompts = null,
  { allowRemoval = false, feature = ctx.root?.id, estimate, edited } = {},
) {
  if (!members.length || !prompt.trim()) throw Error("Choose a model and enter a prompt.");
  if (prompt.length > 32768 || members.some((m) => prompts?.get(m.key)?.length > 32768))
    throw Error("Shorten the prompt to 32,768 characters.");
  if (members.some((m) => !m.ready))
    throw Error("Install llama-server or use the desktop build with local engines.");
  const prepared = new Map(
    members.map((m) => [m.key, ctx.prepare(prompts?.get(m.key) || prompt, "chat", !m.local)]),
  );
  const over = members.find((m) => prepared.get(m.key).length > promptLimit(m));
  if (over)
    throw Error(
      "Shorten the prompt or custom instructions to fit " +
        promptLimit(over).toLocaleString() +
        " characters.",
    );
  const locals = members.filter((m) => m.id);
  const cloud = members
    .filter((m) => !m.local)
    .map((m) => ({ ...m, prepared: true, perPrompt: prompts ? prepared.get(m.key) : null }));
  const ids = locals.map((m) => m.id);
  let ticket;
  if (ids.length) {
    const plan = await ctx.api("committee-plan", { ids });
    if (!valid()) return null;
    const tooLarge = locals.filter((m) => plan.tooLarge.includes(m.id));
    if (tooLarge.length && plan.release) {
      const release = await confirmAction(
        "Recheck memory without the active model?",
        stack(
          para(
            "The active model uses some of the memory these selections need. Stop it to measure the available RAM again.",
          ),
          hint("No prompt will be sent yet. Restart the current model from Model library if needed."),
        ),
        "Stop active model and recheck",
      );
      if (!release || !valid()) return null;
      await ctx.api("stop", { expected: plan.release });
      await ctx.refresh();
      return valid()
        ? approveMembers(ctx, members, prompt, strategy, valid, prompts, {
            allowRemoval,
            feature,
            estimate,
            edited,
          })
        : null;
    }
    if (tooLarge.length) {
      // Only the initial Committee picker owns a mutable set of members.
      // All other callers retain the user's draft, roles and model choices.
      const accepted = await confirmAction(
        "Some models exceed available memory",
        stack(
          para(
            "Even running one at a time would exceed the current RAM budget of " +
              format(plan.budget) +
              ".",
          ),
          ...tooLarge.map((m) => row(box("grow", m.name), chip(format(plan.needs[m.id]), "warn"))),
          hint(
            allowRemoval
              ? "Free memory and try again, or remove these models and review the remaining selection."
              : "Choose a smaller model or free memory and try again. Your selection is unchanged.",
          ),
        ),
        allowRemoval ? "Remove from selection" : "Back to model selection",
      );
      if (allowRemoval && accepted && valid()) return { remove: plan.tooLarge };
      return null;
    }
    const mustQueue = !plan.parallel && ids.length > 1;
    const sequential = (strategy === "sequential" || mustQueue) && ids.length > 1;
    const intro = mustQueue
      ? notice(
          "These models exceed the available RAM or CPU capacity together. Run them consecutively to load one model at a time.",
          "chip",
          "warn",
        )
      : para(
          plan.reuse
            ? "Use the active model without previous chat turns."
            : sequential
              ? "Load and unload each model in order."
              : "Start temporary CPU workers for the selected local models.",
        );
    const accepted = await confirmAction(
      mustQueue ? "Models won’t fit together" : "Run local models?",
      stack(
        intro,
        hint(planText(plan, strategy)),
        ...locals.map((m) =>
          row(
            box("grow", m.name, plan.limits?.[m.id] ? hint(limitLabel(plan.limits[m.id])) : null),
            chip(format(plan.needs[m.id])),
          ),
        ),
        plan.release
          ? notice(
              "This will stop your current local model. You can restart it later in Model library.",
              "cube",
              "warn",
            )
          : null,
        hint("Only load models from sources you trust. Hardware fit is an estimate."),
        make(
          "details",
          "",
          make("summary", "", "Review exact prompt"),
          ...(prompts
            ? locals.map((m) => stack(hint(m.name), make("pre", "", prepared.get(m.key))))
            : [make("pre", "", prepared.get(locals[0].key))]),
        ),
      ),
      sequential ? "Run consecutively" : "Run locally",
    );
    if (!accepted || !valid()) return null;
    ticket = {
      ids,
      release: plan.release,
      strategy: sequential ? "sequential" : "parallel",
      confirm: ids,
      prompt: prepared.get(locals[0].key),
    };
    if (prompts)
      ticket.memberPrompts = Object.fromEntries(locals.map((m) => [m.id, prepared.get(m.key)]));
  }
  if (!valid()) return null;
  const reviews = new Map();
  if (cloud.length) {
    const approved = await ctx.authorize(
      cloud,
      prepared.get(cloud[0].key),
      "chat",
      feature,
      undefined,
      estimate || edited ? { estimate, edited, valid } : undefined,
    );
    if (!approved) return null;
    if (!valid()) {
      await releaseApprovals(ctx, approved);
      return null;
    }
    cloud.forEach(({ key }, index) => {
      const { prompt, ...grant } = approved[index];
      prepared.set(key, prompt);
      reviews.set(key, grant);
    });
  }
  return { members, ticket, prompt, prompts: prepared, reviews };
}

// The desktop refuses a parallel run when memory drops after its approval.
const outgrown = /no longer fit together/;

export function createRun(ctx, { queueInstead } = {}) {
  const controls = new Set();
  let stopped = false,
    cleared = false,
    settle = null;
  function stop(forget = false) {
    stopped = true;
    cleared = forget === true;
    settle?.(false);
    for (const control of controls) ctx.stop(control);
  }
  async function execute({ members, ticket, prompt, prompts, reviews }, finished, progress) {
    const queue = members.filter((m) => !m.id),
      downloaded = members.filter((m) => m.id);
    async function local() {
      let started = Date.now(),
        ctrl = {};
      let result, error;
      async function attempt(request) {
        error = "";
        controls.add(ctrl);
        try {
          result = await ctx.job("committee-run", request, ctrl, (r) =>
            progress?.(downloaded, r.message),
          );
        } catch (e) {
          error = e.message;
        } finally {
          controls.delete(ctrl);
        }
      }
      try {
        await attempt(ticket);
        if (!stopped && queueInstead && ticket.strategy === "parallel" && outgrown.test(error)) {
          // No model has started. Ask before changing the approved schedule.
          progress?.(downloaded, "Waiting for your choice…");
          const accepted = await new Promise((resolve) => {
            settle = resolve;
            queueInstead(resolve);
          });
          settle = null;
          if (accepted && !stopped) {
            started = Date.now();
            ctrl = {};
            progress?.(downloaded, "Starting one at a time…");
            await attempt({ ...ticket, strategy: "sequential" });
          } else error = "Not run. There was not enough free memory to run these models together.";
        }
      } finally {
        for (const m of downloaded) {
          const answer = result?.answers.find((a) => a.id === m.id) || {
            error: error || "Model did not answer.",
          };
          if (!cleared) {
            ctx.track(
              {
                provider: "llama",
                mode: "chat",
                model: "aether-local",
                label: m.name,
                prompt: prompts?.get(m.key) || prompt,
              },
              answer,
              ctrl,
              started,
            );
            if (!stopped) finished(m, answer);
          }
        }
        await ctx.refresh().catch(() => {});
      }
    }
    async function worker() {
      while (!stopped && queue.length) {
        const m = queue.shift(),
          ctrl = {};
        controls.add(ctrl);
        let answer;
        try {
          answer = await ctx.job(
            "generate",
            {
              mode: "chat",
              provider: m.provider,
              model: m.model,
              prompt: prompts?.get(m.key) || prompt,
              ...reviews?.get(m.key),
              prepared: true,
              effort: m.effort,
              confirm: m.provider,
            },
            ctrl,
            (r) => progress?.([m], r.message, r.chunk),
          );
        } catch (e) {
          answer = { error: e.message };
        } finally {
          controls.delete(ctrl);
        }
        if (!stopped) finished(m, answer);
      }
    }
    const work = ticket ? [local()] : [];
    const count = Math.min(4, queue.length);
    for (let i = 0; i < count; i++) work.push(worker());
    await Promise.all(work);
    if (stopped && reviews?.size) await releaseApprovals(ctx, [...reviews.values()]);
  }
  return {
    stop,
    execute,
    get stopped() {
      return stopped;
    },
  };
}

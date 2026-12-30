// A user approves a single frozen plan. Only its fixed list of roles can run.
// Feed content and AI output never choose a route, invoke tools or start a new round.
import { createRun } from "./members.js";
import { promptLimit } from "./chat-limits.js";
import { approveRound, releaseApprovals } from "./sharing.js";
import { chooseHeadlines } from "./research-plan.js";
import {
  observations,
  evidenceText,
  roleFacts,
  rolePreamble,
  rolePrompt,
  responseRoom,
  late,
  checkReadings,
  questionLabel,
  contextLabel,
} from "./research-data.js";
import { paperScenario } from "./scenario.js";
import { editedSection, lostEdit, withoutFlagged } from "./review-edits.js";

export async function localReview(ctx, assignments) {
  const downloads = new Map();
  for (const { model } of assignments) if (model.id) downloads.set(model.id, model);
  if (!downloads.size) return null;
  const plan = await ctx.api("committee-plan", { ids: [...downloads.keys()] });
  const tooLarge = plan.tooLarge.map((id) => downloads.get(id).name);
  if (tooLarge.length)
    throw Error(
      "Over the available RAM budget: " +
        tooLarge.join(", ") +
        ". Stop any active model, free memory or select smaller models.",
    );
  return {
    release: plan.release,
    reuse: plan.reuse,
    downloads: [...downloads.values()],
    peak: Math.max(...Object.values(plan.needs)),
    budget: plan.budget,
  };
}

export function researchJob(ctx, round, current, edits, repaint) {
  const plan = round.plan;
  const runner = createRun(ctx);
  const reads = new Set();
  let forgotten = false,
    lost = false;
  const cloud = plan.assignments.filter((a) => !a.model.local);
  const allowed = () =>
    (plan.demo || ctx.state.markets) &&
    cloud.every(({ model }) => ctx.state.cloud && ctx.state.keys.includes(model.provider));
  const ensure = () => {
    if (!current() || runner.stopped) throw Error("Stopped.");
    if (!allowed()) throw Error("Permissions changed. Review a new round to continue.");
  };
  function stop(forget = false) {
    forgotten ||= forget;
    runner.stop(forget);
    for (const control of reads) ctx.stop(control);
  }
  async function read(action, options) {
    ensure();
    const control = {};
    reads.add(control);
    try {
      const result = await ctx.job(action, options, control);
      ensure();
      return result;
    } finally {
      reads.delete(control);
    }
  }
  async function gather() {
    const { symbols, interval, sentiment, proxy } = plan;
    if (plan.demo) {
      const snapshots = [];
      for (const symbol of symbols) {
        ensure();
        const sample = await ctx.api("market-sample", { symbol, interval });
        snapshots.push(...sample.snapshots);
      }
      return observations({ snapshots, errors: [], warnings: [] }, plan, []);
    }
    const options = { symbols, interval, sentiment, confirm: true, proxy };
    const data = await read("market-fetch", options);
    let titles = [];
    const usable = data.snapshots.filter((q) => !q.synthetic && !late(q));
    if (plan.news && usable.length) {
      round.status = "Checking dated CoinDesk headlines…";
      repaint();
      try {
        const feed = await read("market-news", { confirm: true, proxy });
        titles = chooseHeadlines(
          feed.items,
          usable.map((q) => q.symbol),
        );
      } catch (error) {
        ensure();
        data.warnings.push(error.message);
      }
    }
    return observations(data, plan, titles);
  }
  // Recheck a downloaded model just before each launch. Never stop a different
  // foreground worker if the selection changed after the review.
  async function ticket(model, prompt) {
    if (!model.id) return undefined;
    const ids = [model.id];
    const check = await ctx.api("committee-plan", { ids });
    ensure();
    if (check.release && check.release !== plan.memory?.release)
      throw Error("The running model changed. Review the team again.");
    if (!check.sequential) throw Error("Free memory dropped. Select a smaller model or try again.");
    return { ids, prompt, confirm: ids, release: check.release, strategy: "sequential" };
  }
  // Later roles, retries and follow-ups start from the wording just reviewed.
  function keepEdits(sent, approved) {
    // Clear session forgets edits too, even with a review still closing.
    if (forgotten) return;
    const carry = (label, value) => {
      const text = editedSection(sent, approved, label, value);
      if (text === null) lost = true;
      return text ?? withoutFlagged(value);
    };
    const question = plan.question;
    plan.question = carry(questionLabel, question);
    if (plan.question !== question) edits.save("question", question, plan.question);
    if (!plan.context) return;
    const context = carry(contextLabel, plan.context);
    if (context !== plan.context) edits.save("discussion", plan.discussion, context);
    plan.context = context;
  }
  async function start() {
    ensure();
    const approvals =
      !plan.reviewCloud && cloud.length
        ? await approveRound(
            ctx,
            cloud.map(({ role, model }) => ({
              role,
              model,
              prefix: ctx.prepare(rolePreamble(role, plan), "chat", true),
            })),
          )
        : new Map();
    try {
      await run(approvals);
    } finally {
      await releaseApprovals(ctx, [...approvals.values()]);
    }
  }
  async function run(approvals) {
    ensure();
    round.evidence = await gather();
    ensure();
    const anchor = round.evidence.snapshots[0];
    if (!anchor)
      throw Error(
        "No current price data. No models were called. Check the connection or try the practice option.",
      );
    const scenario = paperScenario(anchor);
    round.packet = evidenceText(round.evidence, plan, scenario);
    const facts = roleFacts(round.evidence, plan, scenario);
    const before = [];
    const steps = plan.assignments.map(({ role, model }) => {
      // Independent first reads limit anchoring and cross-provider sharing.
      // The two reviewers can compare every available specialist's answer.
      const peers = ["Skeptic", "Chief"].includes(role[0]) ? before.slice() : [];
      const fact = facts[role[0]];
      const compose = (earlier) =>
        ctx.prepare(rolePrompt(role, plan, round.packet, earlier, fact), "chat", !model.local);
      // Compose again at each turn, because reviewing an earlier role’s exact
      // prompt can shorten or redact the question for the roles after it.
      const prompt = (posts, called = " Remaining roles were stopped.") => {
        const room = responseRoom(compose, peers, promptLimit(model));
        if (!room)
          throw Error(
            role[0] +
              " needs more space. Shorten the question, prior context or custom instructions, or choose another model." +
              called,
          );
        return posts ? room(posts) : null;
      };
      prompt(null, " No models were called.");
      before.push(role[0]);
      return { role, model, prompt, fact };
    });
    for (const [i, step] of steps.entries()) {
      ensure();
      const { role, model } = step;
      round.status = role[0] + " is reviewing the evidence · " + (i + 1) + " of " + steps.length;
      round.active = role[0];
      repaint();
      let prompt = step.prompt(round.posts);
      let grant = approvals.get(role[0]);
      if (!model.local && plan.reviewCloud) {
        const accepted = await ctx.authorize([{ ...model, prepared: true }], prompt, "chat", "market", undefined, {
          edited: keepEdits,
        });
        // Stop may arrive while the approval crosses the desktop bridge.
        // Include the grant in start()'s cleanup before checking this round.
        if (accepted?.length) approvals.set(role[0], { approval: accepted[0].approval });
        ensure();
        if (!accepted)
          throw Error(
            "Cloud request declined. Remaining roles were stopped." + (lost ? " " + lostEdit : ""),
          );
        grant = accepted[0];
        prompt = grant.prompt;
      }
      const local = await ticket(model, prompt);
      ensure();
      const request = {
        members: [model],
        ticket: local,
        prompt,
        prompts: new Map([[model.key, prompt]]),
        reviews: grant ? new Map([[model.key, grant]]) : null,
      };
      let answer;
      await runner.execute(request, (_, value) => {
        answer = value;
      });
      ensure();
      if (!answer?.text?.trim())
        throw Error(role[0] + " · " + (answer?.error || "The model returned no answer."));
      round.posts.push({
        role: role[0],
        icon: role[2],
        fact: step.fact,
        model: model.title,
        provider: model.provider,
        effort: model.effort,
        text: answer.text,
        truncated: answer.truncated === true,
        checks: checkReadings(answer.text, round.evidence, plan, scenario),
      });
      if (lost) throw Error(lostEdit + " No further roles will be called.");
    }
  }
  return { start, stop, allowed };
}

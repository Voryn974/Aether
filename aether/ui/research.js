// Prompt-first desk. The chart tools and user-approved research share one set
// of model assignments, but the prompt route never consumes imported data.
import {
  $,
  make,
  box,
  stack,
  row,
  hint,
  heading,
  chip,
  btn,
  tool,
  select,
  toast,
  confirmAction,
  editArea,
  notice,
  problem,
  closeModal,
  cutOffNotice,
  cutOffMark,
} from "./kit.js";
import { icon } from "./icons.js";
import { roles, disclosure } from "./desk.js";
import { addressedRole } from "./research-plan.js";
import { reviewResearch } from "./research-review.js";
import { localReview, researchJob } from "./research-run.js";
import { late } from "./research-data.js";
import { createEdits } from "./review-edits.js";
import { scenarioCard } from "./scenario.js";

const examples = [
  [
    "Find volume spikes",
    "Compare BTC, ETH and SOL on hourly bars. Flag volume above 2× normal. What could explain the largest move?",
  ],
  [
    "Compare two assets",
    "Compare Bitcoin and Ethereum on daily bars. Where do price, news and sentiment disagree?",
  ],
  [
    "Challenge a thesis",
    "Is the recent move in Solana supported by volume? Identify the strongest counterargument.",
  ],
];
const amount = (n) =>
  Number.isFinite(n) ? n.toLocaleString("en-US", { maximumSignificantDigits: 7 }) : "—";
const stamp = (s) => s.slice(0, 16).replace("T", " ") + " UTC";
const effort = (value) => (value && value !== "default" ? " · " + value + " effort" : "");

function replyText(post) {
  const observation = post.fact ? "Snapshot · " + post.fact + "\n\n" : "";
  return observation + aiText(post);
}
function aiText(post) {
  const text = post.text + (post.truncated ? "\n\n" + cutOffMark : "");
  return post.checks?.length
    ? "Possible discrepancy with the snapshot. " + post.checks.join(" ") + "\n\n" + text
    : text;
}
function report(round) {
  const { plan, posts, packet } = round;
  return [
    disclosure,
    plan.question,
    plan.context,
    packet,
    ...posts.map((p) => p.role + " · " + p.model + effort(p.effort) + "\n" + replyText(p)),
    round.error,
  ]
    .filter(Boolean)
    .join("\n\n");
}
function evidenceView(round, inspect, busy) {
  const { snapshots, headlines, warnings, sentiment } = round.evidence;
  const markets = box("mr-markets");
  const maximum = Math.max(round.plan.threshold, ...snapshots.map((s) => s.volumeRatio || 0));
  for (const quote of snapshots) {
    const ratio = quote.volumeRatio;
    const flag = Number.isFinite(ratio) && ratio >= round.plan.threshold;
    const vol = Number.isFinite(ratio) ? ratio.toFixed(2) + "× vol" : "Volume gap";
    const graph = make("progress");
    graph.max = maximum;
    graph.value = ratio || 0;
    graph.setAttribute("aria-label", quote.symbol + " volume compared to prior 20 bars");
    const change = Number.isFinite(quote.changePct)
      ? (quote.changePct > 0 ? "+" : "") + quote.changePct.toFixed(2) + "%"
      : "—";
    const tile = btn(
      "",
      null,
      () => inspect(round, quote.symbol),
      "mr-asset" + (flag ? " flagged" : ""),
    );
    tile.disabled = busy;
    tile.title = "Open the " + quote.pair + " chart";
    tile.append(
      row(heading(quote.symbol), chip(late(quote) ? "Stale" : vol, flag || late(quote) ? "warn" : "")),
      row(
        make("strong", "", "$" + amount(quote.close)),
        make("span", quote.changePct > 0 ? "good" : quote.changePct < 0 ? "bad" : "", change),
      ),
      graph,
      hint(stamp(quote.asOf)),
    );
    markets.append(tile);
  }
  const data = box(
    "card stack mr-evidence",
    box(
      "row wrap",
      heading(round.plan.demo ? "Synthetic practice prices" : "Coinbase Exchange"),
      chip(round.plan.interval + " · alert at " + round.plan.threshold + "×"),
    ),
    markets,
    snapshots.length
      ? hint(
          "Last completed close · USD · volume vs previous 20 periods. Open a card for candles and the paper journal.",
        )
      : null,
  );
  if (sentiment)
    data.append(
      box(
        "mr-mood",
        icon("wave", 17),
        heading("Crypto Fear & Greed"),
        chip(sentiment.value + " / 100 · " + sentiment.label, sentiment.stale ? "warn" : ""),
        hint(sentiment.source + " · " + stamp(sentiment.asOf) + (sentiment.stale ? " · Stale" : "")),
      ),
    );
  if (headlines.length) {
    const list = make(
      "details",
      "mr-more",
      make(
        "summary",
        "",
        "CoinDesk · " +
          headlines.length +
          " matching " +
          (headlines.length === 1 ? "headline" : "headlines"),
      ),
    );
    list.open = true;
    for (const item of headlines)
      list.append(box("mr-story", hint(item.date), make("span", "", item.title)));
    data.append(list);
  }
  for (const message of warnings) data.append(hint(make("span", "warn", message)));
  return data;
}
export function initResearch(ctx, desk, { defaults, visible, inspect }) {
  let root,
    view,
    generation = 0,
    active = null,
    waiting = false,
    rounds = [],
    draft = "",
    pinnedAudience = false,
    audience = "all";
  let freshness;
  const edits = createEdits();
  const connected = () => visible() && root?.isConnected;
  function cancel(forget = false) {
    const task = active;
    if (!task) return;
    active = null;
    task.job.stop(forget);
    if (task.waitingForCloud && $("dialog").open && !forget) closeModal();
    if (forget) return;
    task.round.error = "Stopped. No further roles will be called.";
    task.round.status = "";
    task.round.active = "";
    draft = task.round.plan.question;
    if (connected()) paint();
  }
  function leave() {
    generation++;
    clearTimeout(freshness);
    waiting = false;
    cancel();
  }
  function clear() {
    generation++;
    clearTimeout(freshness);
    cancel(true);
    edits.clear();
    rounds = [];
    draft = "";
    audience = "all";
    pinnedAudience = false;
    waiting = false;
    view = root = null;
  }
  function checkPermissions() {
    if (active && !active.job.allowed()) cancel();
    if (connected() && view) roster();
  }
  function focus(target, question = null) {
    if (active || waiting || !connected()) return;
    audience = target;
    pinnedAudience = target !== "all";
    if (question !== null) draft = question;
    view.audience.value = audience;
    view.text.value = draft;
    view.text.focus();
    view.text.setSelectionRange(draft.length, draft.length);
    ctx.root.scrollTop = 0;
  }
  async function reset() {
    if (active || waiting) return;
    if (
      !(await confirmAction(
        "Start a new research thread?",
        hint(
          "Remove this desk conversation and its draft. Paper journal entries and saved reports stay on disk.",
        ),
        "New thread",
      )) ||
      !connected()
    )
      return;
    edits.clear();
    rounds = [];
    draft = "";
    audience = "all";
    paint();
    focus("all");
  }
  async function prepare(editTeam = false, editing = null) {
    if (!connected() || active || waiting || $("dialog").open) return;
    if (!editTeam && !draft.trim()) {
      view.text.focus();
      return toast("Write a question or choose an example.");
    }
    const visit = generation;
    const valid = () => visit === generation && connected() && !active;
    waiting = true;
    controls();
    try {
      await desk.refreshModels();
      if (!valid() || $("dialog").open) return;
      const models = desk.team();
      const assignments = roles
        .map((role, i) => ({ role, model: models[i] }))
        .filter(({ role }) => audience === "all" || audience === role[0]);
      if (editTeam || assignments.some((item) => !item.model)) {
        desk.modelDialog(() => {
          if (!valid()) return;
          roster();
          if (!editTeam || editing) {
            if (roles.some((role, i) => (audience === "all" || audience === role[0]) && !desk.team()[i]))
              return toast("Choose a model for each requested role, then review the question.");
            prepare(false, editing);
          }
        });
        return;
      }
      const memory = await localReview(ctx, assignments);
      if (!valid() || $("dialog").open) return;
      reviewResearch(ctx, {
        question: draft.trim(),
        defaults: defaults(),
        rounds,
        memory,
        assignments,
        editing,
        edits,
        revise: (options) => prepare(true, options),
        run: (plan) => {
          if (valid()) start(plan);
        },
      });
    } catch (error) {
      if (valid()) problem(error);
    } finally {
      if (visit === generation) {
        waiting = false;
        controls();
        roster();
      }
    }
  }
  async function start(plan) {
    const visit = generation;
    const valid = () => visit === generation && connected();
    if (plan.enableMarket) {
      waiting = true;
      controls();
      try {
        await ctx.enableMarket();
      } catch (error) {
        if (valid()) problem(error);
        return;
      } finally {
        if (valid()) {
          waiting = false;
          controls();
        }
      }
    }
    if (!valid() || active) return;
    const round = {
      plan,
      posts: [],
      status: plan.demo ? "Preparing the practice snapshot…" : "Checking completed Coinbase candles…",
      active: "",
    };
    // A failed lookup should never evict an answer. Retain at most six
    // answered rounds, plus the latest attempt while it has no replies.
    rounds = [...rounds.filter((r) => r.posts.length).slice(-6), round];
    draft = "";
    const task = { round, waitingForCloud: false };
    const tools = {
      ...ctx,
      authorize: async (...args) => {
        task.waitingForCloud = true;
        try {
          return await ctx.authorize(...args);
        } finally {
          task.waitingForCloud = false;
        }
      },
    };
    const current = () => valid() && active === task;
    task.job = researchJob(tools, round, current, edits, () => {
      if (current()) paint();
    });
    active = task;
    paint();
    try {
      await task.job.start();
    } catch (error) {
      if (current()) {
        round.error = error.message;
        draft = plan.question;
      }
    } finally {
      if (current()) {
        active = null;
        round.status = "";
        round.active = "";
        paint();
      }
    }
  }
  function controls() {
    if (!view) return;
    const busy = !!active || waiting;
    for (const el of [view.text, view.ask, view.assign, view.audience, view.reset]) el.disabled = busy;
    view.stop.hidden = !active;
    view.ask.hidden = !!active;
    view.reset.hidden = !rounds.length && !draft;
    view.ask.lastChild.textContent = waiting
      ? "Checking models…"
      : rounds.some((r) => r.posts.length)
        ? "Review follow-up"
        : "Review research";
    view.status.hidden = !active;
    view.status.textContent = active?.round.status || "";
  }
  function roster() {
    const team = desk.team();
    view.roles.replaceChildren(
      ...roles.map(([name, job, glyph], i) => {
        const model = team[i];
        const done = active?.round.posts.some((p) => p.role === name);
        const live = active?.round.active === name;
        const item = btn(
          "",
          null,
          () => (model ? focus(name) : prepare(true)),
          "mr-role" + (live ? " active" : ""),
        );
        item.disabled = !!active || waiting;
        item.title = model ? "Ask " + name + " directly" : "Choose a model for " + name;
        item.append(
          box("mr-icon", icon(done ? "check" : glyph, 18)),
          box(
            "grow",
            heading(name),
            hint(job),
            box(
              "mr-assignment truncate",
              live ? "Working…" : model ? model.name + effort(model.effort) : "Choose model",
            ),
          ),
        );
        return item;
      }),
    );
    const count = team.filter(Boolean).length;
    view.count.textContent = count
      ? count + " of 6 assigned"
      : "Choose one model or mix local and cloud";
  }
  function bubble(post, latest) {
    const response = box("desk-text", post.text);
    const tools = box(
      "row",
      latest && !active
        ? tool("Ask " + post.role + " a follow-up", "chat", () => focus(post.role))
        : null,
      !active && !post.checks?.length
        ? ctx.linked("Market · " + post.role, () => replyText(post), {
            node: response,
            disclosure,
            compact: true,
          })
        : null,
      tool("Copy " + post.role + " response", "copy", () =>
        ctx.copy(disclosure + "\n\n" + replyText(post)),
      ),
    );
    return box(
      "mr-post" + (post.role === "Chief" ? " mr-chief" : ""),
      box(
        "row",
        box("mr-icon", icon(post.icon, 17)),
        box("grow", heading(post.role), hint(post.model + effort(post.effort))),
        tools,
      ),
      box("mr-fact", make("strong", "", "Snapshot"), make("span", "", post.fact)),
      post.checks?.length
        ? notice(
            "Possible discrepancy with the snapshot. " +
              post.checks.join(" ") +
              " This reply is excluded from AI handoffs.",
            "shield",
            "warn",
          )
        : null,
      response,
      post.truncated ? cutOffNotice(post.provider) : null,
    );
  }
  function result(round, latest) {
    const block = box(
      "stack mr-round",
      box(
        "mr-user",
        heading(round.plan.context ? "Your feedback" : "Your question"),
        make("p", "", round.plan.question),
      ),
    );
    if (round.evidence) block.append(evidenceView(round, inspect, !!active));
    if (round.posts.length) {
      const actions = box(
        "row wrap",
        !active && !round.posts.some((post) => post.checks?.length)
          ? ctx.linked("Market research", () => report(round), { disclosure })
          : null,
        tool("Copy report", "copy", () => ctx.copy(report(round))),
        btn("Save report", "book", () => ctx.saveNote(report(round), "Market research"), "subtle"),
      );
      block.append(
        box(
          "card stack mr-transcript",
          box(
            "row wrap",
            heading("Desk discussion"),
            chip(round.posts.length + " of " + round.plan.assignments.length),
            actions,
          ),
          ...round.posts.map((post) => bubble(post, latest)),
          round.packet
            ? make(
                "details",
                "mr-more",
                make("summary", "", "Evidence shared with the team"),
                make("pre", "mr-quoted", round.packet),
              )
            : null,
        ),
      );
    }
    if (round.error) block.append(notice(round.error, "shield", "warn"));
    if (latest && !active && round.evidence?.snapshots.length) {
      const top = round.evidence.snapshots[0];
      block.append(scenarioCard(top, (scenario) => inspect(round, top.symbol, scenario)));
      if (round.posts.length)
        block.append(
          box(
            "row wrap mr-next",
            hint("Feedback starts a new round after your review."),
            btn("Ask a follow-up", "chat", () => focus("all"), "primary"),
          ),
        );
    }
    return block;
  }
  function paint() {
    if (!connected()) return;
    if (rounds.length > 6 && rounds.at(-1).posts.length) rounds = rounds.slice(-6);
    const prior = rounds.some((r) => r.posts.length);
    view.title.textContent = prior ? "Follow up with the desk" : "Ask the research team";
    view.text.placeholder = prior
      ? "What should the team revisit or challenge?"
      : "Compare BTC, ETH and SOL. Is unusual volume backed by the news?";
    view.text.value = draft;
    view.audience.value = audience;
    view.examples.hidden = rounds.length > 0;
    view.team.open = !rounds.length || !!active;
    const latest = rounds.at(-1);
    view.results.replaceChildren();
    if (latest) view.results.append(result(latest, true));
    for (const r of rounds.slice(0, -1).reverse()) {
      const previous = make(
        "details",
        "card mr-previous",
        make("summary", "truncate", "Earlier round · " + r.plan.question),
      );
      previous.addEventListener("toggle", () => {
        if (previous.open && previous.childElementCount === 1) previous.append(result(r, false));
      });
      view.results.append(previous);
    }
    controls();
    roster();
    clearTimeout(freshness);
    if (latest && !latest.plan.demo && latest.evidence?.snapshots.length && !active) {
      const quote = latest.evidence.snapshots[0];
      const until = Date.parse(quote.asOf) + (quote.interval === "1d" ? 86400000 : 3600000) - Date.now();
      if (until > 0)
        freshness = setTimeout(() => {
          if (!connected() || active) return;
          const old = view.results.querySelector(".mr-round");
          if (old) old.replaceWith(result(latest, true));
        }, until + 80);
    }
  }
  function open(host) {
    generation++;
    root = host;
    const title = heading("");
    const text = editArea(draft, "", 1400, 3);
    text.id = "mr-question";
    text.setAttribute("aria-label", "Market research question or feedback");
    text.oninput = () => {
      draft = text.value;
      if (!pinnedAudience) {
        audience = addressedRole(draft) || "all";
        view.audience.value = audience;
      }
      controls();
    };
    text.onkeydown = (e) => {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !e.isComposing) {
        e.preventDefault();
        prepare();
      }
    };
    const audienceMenu = select(
      [["all", "All six roles"], ...roles.map((r) => [r[0], "Ask " + r[0]])],
      audience,
    );
    audienceMenu.id = "mr-audience";
    audienceMenu.setAttribute("aria-label", "Choose a research role");
    audienceMenu.onchange = () => {
      audience = audienceMenu.value;
      pinnedAudience = true;
    };
    const ask = btn("Review research", "arrow", () => prepare(), "primary");
    ask.id = "mr-review";
    const assign = btn("Assign models", "sliders", () => prepare(true));
    assign.id = "mr-assign";
    const fresh = btn("New thread", "plus", reset, "subtle");
    fresh.id = "mr-reset";
    const stop = btn("Stop research", "stop", () => cancel(), "danger");
    stop.id = "mr-stop";
    const status = box("mr-pending");
    status.setAttribute("role", "status");
    const samples = box(
      "mr-examples",
      ...examples.map(([label, phrase]) => btn(label, null, () => focus("all", phrase), "subtle")),
    );
    const cards = box("mr-roster");
    const count = hint("");
    const team = make("details", "card mr-team", make("summary", "", "Research roles"), cards);
    view = {
      title,
      text,
      audience: audienceMenu,
      ask,
      assign,
      reset: fresh,
      stop,
      examples: samples,
      status,
      roles: cards,
      team,
      count,
      results: stack(),
    };
    root.replaceChildren(
      box(
        "card stack mr-composer",
        box("row wrap", box("grow", title), fresh),
        text,
        samples,
        box("row wrap mr-bar", audienceMenu, assign, box("grow", count), stop, ask),
        status,
      ),
      team,
      view.results,
      box(
        "mr-footer",
        icon("shield", 16),
        hint(
          "Approve each round before it runs. Research stays in this session unless you save a report or simulation.",
        ),
      ),
    );
    paint();
  }
  return {
    open,
    leave,
    clear,
    checkPermissions,
    get question() {
      return draft;
    },
    get busy() {
      return !!active || waiting;
    },
  };
}

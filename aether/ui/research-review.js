// One approval covers exactly one round. No market endpoint ever sees the prompt.
import {
  make,
  box,
  stack,
  hint,
  heading,
  chip,
  btn,
  field,
  select,
  input,
  notice,
  toast,
  modal,
  closeModal,
  numberField,
  format,
} from "./kit.js";
import { disclosure } from "./desk.js";
import { rolePrompt, followContext } from "./research-data.js";
import { proposePlan } from "./research-plan.js";
import { permission, reviewText } from "./sharing.js";

function tick(label, checked, id) {
  const control = input("", "", "checkbox");
  control.id = id;
  control.checked = checked;
  return { control, root: make("label", "mr-tick", control, box("grow", label)) };
}

export function reviewResearch(
  ctx,
  { question, defaults, rounds, assignments, memory, run, revise, editing, edits },
) {
  const prior = rounds.filter((r) => r.posts.length);
  const previous = prior.at(-1)?.plan;
  const last = rounds.at(-1);
  // A retry can restore controls, never a past approval or permission grant.
  if (!editing && last?.error && question === last.plan.question) editing = last.plan.options;
  const marketEnabled = ctx.state.markets;
  const suggestion = proposePlan(
    question,
    previous
      ? {
          ...defaults,
          watchlist: previous.symbols,
          interval: previous.interval,
          threshold: previous.threshold,
          news: previous.news,
          sentiment: previous.sentiment,
          followUp: true,
        }
      : defaults,
  );
  const offline = ctx.state.locked || ctx.state.isolated || suggestion.offline;
  // Keep edits when the model picker is reopened. Cloud consent always resets.
  if (editing) Object.assign(suggestion, editing);
  const cloud = assignments.filter((a) => !a.model.local);
  if (cloud.length) permission(ctx, "market");
  if (suggestion.offline && cloud.length)
    return toast("Your question asks for offline research. Assign local models to these roles.");
  const preference =
    editing?.demo ??
    (/\b(?:practice|synthetic|demo)\b/i.test(question) ||
      (previous?.demo && !/\b(?:live|real|public|current)\b/i.test(question)));
  const source = select(
    [
      ...(!offline ? [["public", "Public prices · Coinbase Exchange"]] : []),
      ["demo", "Practice data · fictional prices"],
    ],
    offline || preference ? "demo" : "public",
  );
  source.id = "mr-source";
  const interval = select(
    [
      ["1h", "Hourly"],
      ["1d", "Daily"],
    ],
    suggestion.interval,
  );
  interval.id = "mr-interval";
  const threshold = numberField(suggestion.threshold, 1, 100, 0.1);
  threshold.id = "mr-threshold";
  const markets = box("mk-choices");
  const checks = [...new Set([...suggestion.symbols, ...defaults.symbols])].map((symbol) => {
    const pick = input("", symbol, "checkbox");
    pick.checked = suggestion.symbols.includes(symbol);
    markets.append(make("label", "mk-choice", pick, symbol));
    return pick;
  });
  markets.id = "mr-symbols";
  const news = tick("Match dated news from CoinDesk", suggestion.news, "mr-news");
  const sentiment = tick(
    "Include the crypto Fear & Greed Index from Alternative.me",
    suggestion.sentiment,
    "mr-sentiment",
  );
  const proxy = tick(
    "Use my system’s HTTP proxy for these public feeds",
    editing?.proxy ?? previous?.proxy ?? false,
    "mr-proxy",
  );
  const network = stack(
    news.root,
    sentiment.root,
    make(
      "details",
      "mr-more",
      make("summary", "", "Connection settings"),
      proxy.root,
      hint(
        "Optional HTTP CONNECT proxy without authentication. It can see the public destination hosts. Only use a proxy you trust.",
      ),
    ),
    hint(
      "Coinbase receives the chosen USD pairs, interval and time range. The feeds can see your IP address. They never receive your prompt or AI keys.",
    ),
  );
  const discussion = followContext(rounds, assignments.length === 1 ? assignments[0].role[0] : "Chief");
  const include = tick(
    "Include these earlier questions and AI excerpts",
    editing?.include ?? true,
    "mr-context",
  );
  // Reopening with another team starts from the last reviewed wording. A local
  // team keeps it too, so moving back to a cloud model cannot restore the text.
  const savedQuestion = edits.read("question", question);
  const savedContext = discussion && edits.read("discussion", discussion);
  const questionReview =
    cloud.length || savedQuestion !== question
      ? reviewText(question, {
          label: "Research question",
          limit: 1400,
          text: savedQuestion,
          changed: update,
        })
      : null;
  const priorReview =
    discussion && (cloud.length || savedContext !== discussion)
      ? reviewText(discussion, {
          label: "Discussion excerpts",
          limit: 2400,
          text: savedContext,
          changed: update,
        })
      : null;
  const context = discussion
    ? stack(include.root, priorReview?.root ?? make("pre", "mr-quoted", discussion))
    : null;
  const reviewedQuestion = () => questionReview?.read() ?? question;
  const reviewedContext = () => (include.control.checked ? (priorReview?.read() ?? discussion) : "");
  const manual = tick(
    "Show the exact prompt before each cloud call",
    editing?.manual ?? false,
    "mr-each",
  );
  const share = tick(
    "Allow this round’s cloud requests, including excerpts of earlier local or cloud replies",
    false,
    "mr-share",
  );
  const review = box("mr-order");
  assignments.forEach(({ role, model }) => {
    const effort = model.effort !== "default" ? " · " + model.effort + " effort" : "";
    review.append(
      heading(role[0]),
      box(
        "mr-model",
        model.title + effort,
        model.local ? null : hint(ctx.state.cloudHosts[model.provider]),
      ),
      chip(model.local ? "Local" : "Cloud", model.local ? "" : "warn"),
    );
  });
  const notes = stack();
  const preview = make("details", "mr-more");
  function options() {
    return {
      symbols: checks.filter((c) => c.checked).map((c) => c.value),
      demo: source.value === "demo",
      interval: interval.value,
      threshold: threshold.valueAsNumber,
      news: news.control.checked,
      sentiment: sentiment.control.checked,
      proxy: proxy.control.checked,
      include: include.control.checked,
      manual: manual.control.checked,
    };
  }
  const action = btn(
    "Approve & run",
    "play",
    () => {
      if (!action.closest("dialog[open]")) return;
      if (marketEnabled !== ctx.state.markets) {
        closeModal();
        return toast("Market data permissions changed. Review the plan again.");
      }
      const settings = options();
      const { symbols, demo } = settings;
      if (symbols.length < 1 || symbols.length > 6) return toast("Choose one to six USD markets.");
      if (!threshold.reportValidity()) return;
      if (!demo && (ctx.state.locked || ctx.state.isolated || offline))
        return toast("Market data is locked.");
      if (cloud.length && !manual.control.checked && !share.control.checked)
        return toast("Approve the listed cloud handoffs or choose to review each call.");
      if (cloud.some((a) => !ctx.state.cloud || !ctx.state.keys.includes(a.model.provider)))
        return toast("Cloud permissions changed. Reconnect the chosen models.");
      const plan = {
        question: reviewedQuestion(),
        options: settings,
        context: reviewedContext(),
        discussion,
        symbols,
        interval: interval.value,
        threshold: threshold.valueAsNumber,
        demo,
        sentiment: !demo && sentiment.control.checked,
        news: !demo && news.control.checked,
        proxy: !demo && proxy.control.checked,
        reviewCloud: manual.control.checked,
        enableMarket: !demo && !marketEnabled,
        memory,
        assignments,
      };
      closeModal();
      run(plan);
    },
    "primary",
  );
  action.id = "mr-approve";
  const change = btn(
    "Edit team",
    "sliders",
    () => {
      closeModal();
      revise(options());
    },
    "subtle",
  );
  function update() {
    const demo = source.value === "demo";
    if (questionReview) edits.save("question", question, questionReview.read());
    if (priorReview) edits.save("discussion", discussion, priorReview.read());
    if (priorReview) priorReview.root.hidden = !include.control.checked;
    action.disabled = !!(
      (questionReview && !questionReview.ready()) ||
      (priorReview && include.control.checked && !priorReview.ready())
    );
    // Finish or discard an open edit first, so changing the team cannot drop it.
    change.disabled = action.disabled;
    network.hidden = demo;
    notes.replaceChildren(
      demo
        ? notice("Practice data is synthetic. No prices, news or sentiment will be fetched.", "chart")
        : marketEnabled
          ? hint("One refresh for this round. No automatic repeat.")
          : notice(
              "Approval will turn on Market data for this session and fetch these sources once. Manage access in Privacy & keys.",
              "shield",
              "warn",
            ),
    );
    share.root.hidden = manual.control.checked;
    action.lastChild.textContent = !demo && !marketEnabled ? "Enable data & run" : "Approve & run";
    preview.replaceChildren(
      make("summary", "", "Review model instructions"),
      hint(
        "Each role receives the approved snapshot and a short reading from it. The first four work independently. The Skeptic and Chief also see up to 480 characters from each earlier reply in this round.",
      ),
      ...assignments.map(({ role, model }) =>
        stack(
          heading(role[0] + " · " + model.title),
          make(
            "pre",
            "mr-quoted",
            ctx.prepare(
              rolePrompt(
                role,
                { question: reviewedQuestion(), context: reviewedContext() },
                demo ? "[Practice observations]" : "[Approved public observations]",
              ),
              "chat",
              !model.local,
            ),
          ),
        ),
      ),
    );
  }
  source.onchange = manual.control.onchange = include.control.onchange = update;
  update();
  const body = stack(
    questionReview
      ? stack(
          heading("Question for this round"),
          questionReview.root,
          hint(
            "Edits change this round’s text for every role and stay if you change the team. Check the markets and data sources below separately.",
          ),
        )
      : make("p", "mr-question-copy", question),
    box(
      "row wrap",
      chip(assignments.length + (assignments.length === 1 ? " role" : " roles")),
      chip(
        cloud.length ? cloud.length + " cloud · charges may apply" : "Local AI",
        cloud.length ? "warn" : "good",
      ),
      hint("One round · ranked by volume, highest first"),
    ),
    context,
    ...suggestion.warnings.map((text) => notice(text, "help", "warn")),
    heading("USD markets · up to six"),
    markets,
    box(
      "mr-options",
      field("Data source", source),
      field("Candles", interval),
      field("Volume alert (×)", threshold),
    ),
    network,
    notes,
    box(
      "row wrap",
      heading(
        "Up to " +
          assignments.length +
          " model " +
          (assignments.length === 1 ? "call" : "calls") +
          " in order",
      ),
      change,
    ),
    review,
    memory
      ? hint(
          memory.reuse
            ? "Use the already running local model, without chat history."
            : "Downloaded models run one at a time. Estimated peak " +
                format(memory.peak) +
                " of " +
                format(memory.budget) +
                " available for models. Only run trusted weights.",
        )
      : null,
    memory?.release
      ? notice(
          "This will stop your active local model. Restart it later in Model library.",
          "cube",
          "warn",
        )
      : null,
    preview,
    cloud.length
      ? stack(
          notice(
            "Up to " +
              cloud.length +
              " cloud " +
              (cloud.length === 1 ? "call" : "calls") +
              " may be billed. The listed providers receive your question, approved context, applicable custom instructions, market evidence and prior role excerpts. Providers may retain requests.",
            "cloud",
            "warn",
          ),
          hint(
            "With one-round approval, the Skeptic and Chief receive up to 480 characters per earlier reply, including local replies. Review each call to edit the final prompt, instructions and new excerpts.",
          ),
          manual.root,
          share.root,
        )
      : hint(
          "Only the selected local models receive your question. Check whether any external local server uses cloud routing.",
        ),
    notice(disclosure + " This approval cannot open or close a trade.", "shield", "warn"),
  );
  modal(
    "Review research plan",
    body,
    [btn("Cancel", null, closeModal), action],
    "desk-dialog mr-review",
  );
}

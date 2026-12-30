import { makeEffort } from "./effort.js";
import {
  make,
  box,
  row,
  stack,
  title,
  heading,
  para,
  hint,
  spacer,
  btn,
  tool,
  input,
  select,
  field,
  notice,
  section,
  editArea,
  toast,
  problem,
  modal,
  closeModal,
  cutOffNotice,
} from "./kit.js";
import { icon } from "./icons.js";
import { getMembers, planText, approveMembers, createRun } from "./members.js";
import { promptLimit } from "./chat-limits.js";
import { releaseApprovals } from "./sharing.js";

import { initBudget } from "./budget.js";
import { initReview } from "./committee-review.js";
import { maxDebates } from "./committee-plan.js";
import {
  addReview,
  blindOrder,
  groupEditor,
  analysisInstruction,
  synthesisInstruction,
  evidenceRule,
  excerpts,
  secondRound,
} from "./rounds.js";

export function initCommittee(ctx) {
  const budget = initBudget(ctx);
  const review = initReview(ctx);
  const efforts = new Map();
  let blind = false,
    conceal = false,
    summary = "",
    analysisSource = "";
  const page = ctx.root;
  let generation = 0,
    revision = 0,
    picks = null,
    members = [],
    cards = [],
    question = "",
    asked = "",
    finalText = "",
    finalCut = false,
    summaryCut = false,
    chosen = "",
    mode = "auto",
    run = null,
    lowMemory = null,
    busy = false;
  const selected = () => members.filter((m) => picks?.has(m.key));
  function clearSession() {
    generation++;
    revision++;
    budget.clearSession();
    review.clear();
    efforts.clear();
    blind = conceal = false;
    summary = analysisSource = "";
    run?.stop(true);
    run = lowMemory = null;
    busy = false;
    mode = "auto";
    picks = null;
    members = [];
    cards = [];
    question = asked = chosen = finalText = "";
    page.replaceChildren();
  }
  async function open() {
    if (busy) return;
    const id = ++generation;
    const models = await getMembers(ctx);
    if (id !== generation || ctx.active() !== "committee") return;
    members = models;
    for (const m of members) m.effort = efforts.get(m.key) || "default";
    if (picks === null || (!picks.size && !cards.length)) {
      picks = new Set();
      const providers = new Set();
      for (const member of members) {
        if (member.ready && (member.local || !providers.has(member.provider))) picks.add(member.key);
        providers.add(member.provider);
      }
    } else picks = new Set(selected().map((m) => m.key));
    draw();
  }
  function modelMenu(update) {
    const drop = box("cm-menu stack");
    drop.id = "cm-menu";
    drop.popover = "auto";
    drop.setAttribute("role", "group");
    drop.setAttribute("aria-label", "Committee membership");
    const search = input("Search models and providers…");
    search.type = "search";
    search.setAttribute("aria-label", "Search models and providers");
    const list = box("cm-options");
    const setAll = (filter) => {
      picks = new Set(members.filter((m) => m.ready && filter(m)).map((m) => m.key));
      drawRows();
      update();
    };
    function drawRows() {
      list.replaceChildren();
      const phrase = search.value.toLowerCase().trim();
      const hits = members.filter((m) => (m.title + " " + m.detail).toLowerCase().includes(phrase));
      for (const local of [true, false]) {
        const choices = hits.filter((m) => m.local === local);
        if (!choices.length) continue;
        list.append(title(local ? "Downloaded chat models" : "Connected cloud models"));
        for (const m of choices) {
          const check = Object.assign(make("input"), {
            type: "checkbox",
            checked: picks.has(m.key),
            disabled: !m.ready,
          });
          check.onchange = () => {
            check.checked ? picks.add(m.key) : picks.delete(m.key);
            update();
          };
          list.append(
            make(
              "label",
              "cm-choice",
              check,
              icon(m.local ? "cube" : "cloud", 17),
              box(
                "grow",
                make("strong", "", m.name),
                hint(m.ready ? m.detail : "Install llama-server first"),
              ),
            ),
          );
        }
      }
      if (!hits.length)
        list.append(
          hint(
            members.length
              ? "No matching models."
              : "Download a chat model or add a cloud provider first.",
          ),
        );
    }
    search.oninput = drawRows;
    drop.append(
      search,
      box(
        "row wrap",
        btn("Select all", null, () => setAll(() => true), "subtle"),
        btn("Local only", null, () => setAll((m) => m.local), "subtle"),
        btn("Clear", null, () => setAll(() => false), "subtle"),
      ),
      list,
      row(
        btn(
          "Model library",
          "cube",
          () => {
            drop.hidePopover();
            ctx.go("library");
          },
          "subtle",
        ),
        btn(
          "Privacy & keys",
          "shield",
          () => {
            drop.hidePopover();
            ctx.go("privacy");
          },
          "subtle",
        ),
        btn("Done", "check", () => drop.hidePopover(), "primary"),
      ),
    );
    const toggle = btn("Models", "down", () => {
      search.value = "";
      drawRows();
      const r = toggle.getBoundingClientRect();
      drop.style.left = Math.max(12, Math.min(r.left, window.innerWidth - 458)) + "px";
      drop.style.top = Math.max(12, Math.min(r.bottom + 7, window.innerHeight - 402)) + "px";
      drop.style.maxHeight = window.innerHeight - parseFloat(drop.style.top) - 14 + "px";
      drop.showPopover();
      search.focus();
    });
    toggle.id = "cm-select";
    toggle.setAttribute("aria-controls", drop.id);
    toggle.setAttribute("aria-expanded", "false");
    toggle.disabled = busy;
    drop.ontoggle = () => toggle.setAttribute("aria-expanded", String(drop.matches(":popover-open")));
    return { toggle, drop };
  }
  function draw() {
    const reviewing = busy && !run;
    const chips = box("cm-chips");
    const details = box("cm-plan hint");
    const prompt = editArea(question, "Ask the same question across models…", 32768, 4);
    prompt.id = "cm-prompt";
    prompt.setAttribute("aria-label", "Committee prompt");
    prompt.disabled = busy;
    const strategy = select(
      [
        ["auto", "Together if possible"],
        ["sequential", "Consecutively"],
      ],
      mode,
    );
    strategy.setAttribute("aria-label", "Local model scheduling");
    strategy.disabled = busy;
    strategy.onchange = () => {
      mode = strategy.value;
      update();
    };
    const runBtn = btn("Ask committee", "send", () => launch(selected(), question.trim()), "primary");
    runBtn.id = "cm-start";
    if (reviewing) runBtn.textContent = "Reviewing request…";
    const stop = btn(
      "Stop",
      "stop",
      () => {
        if (!run) {
          // Approval is still in flight. Invalidate it before unlocking the editor.
          ++generation;
          busy = false;
          draw();
          return;
        }
        run.stop();
        stop.disabled = true;
        stop.textContent = "Stopping…";
      },
      "danger",
    );
    stop.id = "cm-stop";
    const { toggle, drop } = modelMenu(update);
    const effortPanel = make("details", "cm-effort");
    const effortTitle = make("summary", "", "Reasoning effort by model");
    const levels = box("cm-efforts");
    effortPanel.append(effortTitle, levels);
    const lengthWarning = hint("");
    const estimate = box("cm-cost");
    lengthWarning.classList.add("warn");
    function enable() {
      const targets = selected(),
        text = question.trim();
      // A round has just two prompt variants, even with many cloud members.
      const smallest = targets.filter((m) => m.local).sort((a, b) => promptLimit(a) - promptLimit(b))[0];
      const sample = [smallest, targets.find((m) => !m.local)];
      const over = sample.find((m) => m && ctx.prepare(text, "chat", !m.local).length > promptLimit(m));
      lengthWarning.hidden = !over;
      lengthWarning.textContent = over
        ? "Shorten the question or custom instructions to fit " +
          promptLimit(over).toLocaleString() +
          " characters."
        : "";
      runBtn.disabled = busy || !text || !targets.length || !!over;
      const expanded = estimate.querySelector("details")?.open;
      estimate.hidden = busy || !text || !targets.some((m) => !m.local);
      if (!estimate.hidden) {
        const prompt = ctx.prepare(text, "chat", true);
        const quote = budget.preview(
          targets.map((member) => ({ member, prompt })),
          true,
        );
        estimate.replaceChildren(quote.node);
        if (expanded) estimate.querySelector("details").open = true;
      } else estimate.replaceChildren();
    }
    prompt.oninput = () => {
      question = prompt.value;
      enable();
    };
    prompt.onkeydown = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
        e.preventDefault();
        runBtn.click();
      }
    };
    async function update() {
      const id = ++revision;
      const targets = selected();
      const ids = targets.filter((m) => m.local).map((m) => m.id);
      strategy.hidden = ids.length < 2;
      toggle.replaceChildren(
        icon("committee", 17),
        targets.length + " model" + (targets.length === 1 ? "" : "s"),
        icon("down", 16),
      );
      const cloud = targets.length - ids.length;
      effortPanel.hidden = !cloud;
      levels.replaceChildren(
        ...targets
          .filter((m) => !m.local)
          .map((m) => {
            const control = makeEffort(ctx, {
              provider: m.provider,
              model: m.model,
              initial: m.effort,
              onChange: (value) => {
                m.effort = value;
                efforts.set(m.key, value);
              },
            });
            if (busy) control.root.querySelector("input").disabled = true;
            return stack(hint(m.title), control.root);
          }),
      );
      const accessNote = cloud ? cloud + " cloud · Approval required" : "Local only";
      chips.replaceChildren(
        ...targets.map((m) => {
          const button = btn(
            "",
            null,
            () => {
              picks.delete(m.key);
              update();
            },
            "cm-chip",
          );
          button.append(
            icon(m.local ? "cube" : "cloud", 14),
            make("span", "truncate", m.name),
            icon("close", 13),
          );
          button.title = "Remove " + m.title;
          button.disabled = busy;
          return button;
        }),
      );
      chips.hidden = !targets.length;
      details.classList.remove("warn");
      details.textContent = targets.length ? accessNote : "Choose at least one model.";
      enable();
      if (!ids.length || busy) return;
      try {
        const plan = await ctx.api("committee-plan", { ids });
        if (id !== revision) return;
        details.textContent = planText(plan, mode) + " · " + accessNote;
        details.classList.toggle("warn", !plan.parallel);
      } catch (e) {
        if (id === revision) details.textContent = e.message;
      }
    }
    const reset = btn(
      "New round",
      "plus",
      () => {
        if (busy) return;
        cards = [];
        review.clear();
        question = asked = chosen = finalText = summary = analysisSource = "";
        conceal = false;
        draw();
        page.querySelector("#cm-prompt")?.focus();
      },
      "secondary",
    );
    reset.disabled = busy;
    const group = btn("Groups", "stack", () =>
      groupEditor(ctx, members, picks, (ids) => {
        picks = ids;
        draw();
      }),
    );
    group.id = "cm-groups";
    const cap = budget.button(draw);
    group.disabled = cap.disabled = busy;
    const hide = Object.assign(make("input"), {
      id: "cm-blind",
      type: "checkbox",
      checked: blind,
      disabled: busy || !!cards.length,
    });
    hide.onchange = () => {
      blind = hide.checked;
    };
    const blindLabel = make("label", "cm-include", hide, "Blind comparison");
    const noteButton = btn("Obsidian note", "crystal", () => ctx.addNote(prompt), "subtle");
    noteButton.id = "cm-note";
    noteButton.disabled = busy;
    blindLabel.title = "Shuffle and hide model identities until you choose a response or reveal them.";
    const panel = box(
      "card stack cm-compose",
      box("row wrap", toggle, group, cap, spacer(), strategy),
      drop,
      chips,
      effortPanel,
      prompt,
      lengthWarning,
      estimate,
      box("row wrap", blindLabel, noteButton, spacer(), hint(budget.summary())),
      box("row wrap", details, run ? stop : runBtn, reviewing ? stop : null),
    );
    const content = box(
      "page stack cm-page",
      section(
        "Committee",
        "Compare independent answers and refine the strongest ideas.",
        cards.length ? reset : null,
      ),
      panel,
    );
    if (!members.some((m) => m.ready)) {
      content.append(
        box(
          "cm-setup",
          box(
            "card stack",
            icon("cube", 22),
            heading("Run on this device"),
            para("Add a GGUF chat model. Aether checks your available memory before each round."),
            btn("Model library", "arrow", () => ctx.go("library")),
          ),
          box(
            "card stack",
            icon("cloud", 22),
            heading("Invite cloud models"),
            para(
              "Connect accounts in Privacy & keys. You review the prompt and recipients before every request.",
            ),
            btn("Privacy & keys", "arrow", () => ctx.go("privacy")),
          ),
        ),
      );
    }
    if (lowMemory) content.append(lowMemory);
    const area = box("stack");
    content.append(area);
    page.replaceChildren(content);
    function answers() {
      area.replaceChildren();
      if (!cards.length) return;
      const board = review.view(cards, conceal, busy, answers);
      const included = () => cards.filter((c) => c.text && c.include);
      const refine = btn(
        "Combine & refine",
        "sparkle",
        () => combine(included(), false, board.reviewText),
        "primary",
      );
      refine.id = "cm-combine";
      const compare = btn("Agreements & differences", "compare", () =>
        combine(included(), true, board.reviewText),
      );
      compare.id = "cm-analyze";
      const second = btn("Second round", "committee", () =>
        secondRound(ctx, members, picks, asked, included(), finalText, launch, {
          budget,
          reviewText: board.reviewText,
        }),
      );
      second.id = "cm-second";
      const passCount = new Set(cards.filter((c) => c.phase === "debate").map((c) => c.round)).size;
      const debate = btn(
        passCount === maxDebates ? "Debate complete" : passCount ? "Debate again" : "Debate",
        "bubble",
        () =>
          secondRound(ctx, members, picks, asked, included(), finalText, launch, {
            budget,
            reviewText: board.reviewText,
            debate: passCount + 1,
          }),
      );
      debate.id = "cm-debate";
      debate.title = passCount + " of " + maxDebates + " debate passes used for this question.";
      const reveal = btn("Reveal models", "stack", () => {
        conceal = false;
        answers();
      });
      reveal.disabled = busy;
      const count = hint("");
      function sync() {
        count.textContent = included().length + " included";
        refine.disabled = busy || !included().length || !members.some((m) => m.ready);
        compare.disabled = refine.disabled || included().length < 2;
        second.disabled = refine.disabled || cards.some((item) => item.role);
        debate.disabled = refine.disabled || passCount >= maxDebates;
        board.update();
      }
      const grid = box("cm-grid");
      for (const [index, item] of cards.entries()) {
        const { m } = item;
        const check = Object.assign(make("input"), {
          type: "checkbox",
          checked: !!item.include,
          disabled: busy,
        });
        check.onchange = () => {
          item.include = check.checked;
          sync();
        };
        const use = btn(
          chosen === item.key ? "Chosen" : "Choose",
          "check",
          () => {
            finalText = item.text;
            finalCut = item.truncated;
            chosen = item.key;
            conceal = false;
            answers();
            page.querySelector("#cm-final").focus();
          },
          chosen === item.key ? "primary" : "secondary",
        );
        use.disabled = busy;
        const name = conceal
          ? box("grow", heading("Response " + (index + 1)), hint("Identity hidden"))
          : box(
              "grow",
              heading(m.name),
              hint(
                "Response " +
                  item.number +
                  " · " +
                  (item.role
                    ? (item.debate ? "Debate pass " + item.debate : "Round " + item.round) +
                      " · " +
                      item.role
                    : m.local
                      ? "Downloaded · Local"
                      : m.detail + " · Cloud"),
              ),
            );
        if (!conceal) name.title = m.title;
        const text = item.error
          ? box("bad", conceal ? "No response. Reveal models for details." : item.error)
          : item.text
            ? box("cm-answer", item.text)
            : box("waiting", item.status || "Waiting…");
        const card = box(
          "card stack cm-card",
          row(
            icon(conceal ? "bubble" : m.local ? "cube" : "cloud", 19),
            name,
            item.text && !busy
              ? ctx.linked("Committee response", () => item.text, { node: text, compact: true })
              : null,
            item.text ? tool("Copy response", "copy", () => ctx.copy(item.text)) : null,
          ),
          text,
          item.truncated ? cutOffNotice(conceal ? "" : m.provider) : null,
          item.text
            ? box(
                "row wrap cm-card-actions",
                make("label", "cm-include", check, "Include"),
                spacer(),
                ...board.controls(item),
                use,
              )
            : null,
        );
        card.classList.toggle("cm-selected", chosen === item.key);
        grid.append(card);
        item.node = text;
      }
      const promptDetail = make(
        "details",
        "cm-question",
        make("summary", "", "Last question"),
        make("pre", "", asked),
      );
      if (asked !== question.trim()) area.append(promptDetail);
      const controls = conceal
        ? [hint("Shuffled · A reply may identify its author"), reveal]
        : [count, compare, second, debate, refine];
      area.append(box("row wrap", heading("Responses"), spacer(), ...controls));
      area.append(board.board);
      if (summary) {
        const comparison = box("cm-answer", summary);
        area.append(
          box(
            "card stack cm-analysis",
            row(
              heading("Agreements & differences"),
              spacer(),
              ctx.linked("Committee comparison", () => summary, { node: comparison }),
              tool("Copy comparison", "copy", () => ctx.copy(summary)),
            ),
            hint(
              "Compared by " + analysisSource + ". Shared claims still need independent verification.",
            ),
            comparison,
            summaryCut ? cutOffNotice() : null,
          ),
        );
      }
      area.append(grid);
      sync();
      if (chosen) {
        const final = editArea(finalText, "Your answer…", 65536, 7);
        final.id = "cm-final";
        final.disabled = busy;
        const copy = btn("Copy", "copy", () => ctx.copy(final.value));
        const linked = ctx.linked("Committee answer", () => final.value, { node: final });
        const draft = btn("Use in chat", "arrow", () => ctx.useDraft(final.value), "primary");
        const email = btn("Email draft", "mail", () =>
          ctx.toEmailDraft(final.value, "Committee", !!finalCut),
        );
        const note = ctx.saveNote
          ? btn("Save to Obsidian", "book", () => ctx.saveNote(final.value, "Committee answer"))
          : null;
        final.oninput = () => {
          finalText = final.value;
          email.disabled =
            draft.disabled =
            copy.disabled =
            linked.disabled =
              busy || !final.value.trim();
          if (note) note.disabled = copy.disabled;
        };
        final.oninput();
        area.append(
          box(
            "card stack cm-result",
            field(chosen === "combined" ? "Refined answer" : "Chosen answer", final),
            finalCut
              ? cutOffNotice(
                  "",
                  "The model’s reply was cut off at the length limit. Complete this answer before you use it.",
                )
              : null,
            box("row wrap", hint("Editable · Session only"), spacer(), linked, email, note, copy, draft),
          ),
        );
      }
    }
    answers();
    update();
    if (reviewing) {
      content.setAttribute("aria-busy", "true");
      for (const control of content.querySelectorAll("button, input, select, textarea"))
        if (control !== stop) control.disabled = true;
    }
  }

  function combine(selection, analysis, reviewText) {
    const text = [
      analysis ? analysisInstruction : synthesisInstruction,
      evidenceRule,
      excerpts(asked, selection),
    ].join("\n\n");
    const editor = editArea(text, "Refinement prompt", Math.max(text.length, 32768), 10);
    const ready = members.filter((m) => m.ready);
    const choice = select(
      ready.map((m) => [m.key, m.title]),
      ready.find((m) => m.local)?.key,
    );
    const meta = hint("");
    const estimate = box("cm-cost");
    const effort = makeEffort(ctx, {});
    const chosenModel = () => ready.find((m) => m.key === choice.value);
    const go = btn(
      analysis ? "Compare answers" : "Refine answer",
      "sparkle",
      () => {
        const target = chosenModel();
        closeModal();
        launch(
          [{ ...target, effort: effort.value() }],
          editor.value.trim(),
          analysis ? "analysis" : "refine",
          present,
        );
      },
      "primary",
    );
    const update = () => {
      const m = chosenModel();
      const max = promptLimit(m);
      const prompt = ctx.prepare(editor.value.trim(), "chat", !m.local);
      const size = prompt.length;
      estimate.replaceChildren(budget.preview([{ member: m, prompt }], false).node);
      go.disabled = !editor.value.trim() || size > max;
      meta.textContent =
        size.toLocaleString() +
        " / " +
        max.toLocaleString() +
        " characters including any custom instructions. " +
        (size > max
          ? "Shorten the text first."
          : m.local
            ? "Local model."
            : "You’ll confirm before sending.");
      meta.classList.toggle("warn", go.disabled);
    };
    choice.onchange = () => {
      const m = chosenModel();
      effort.set(m.provider, m.model, m.effort);
      effort.root.hidden = m.local;
      update();
    };
    choice.onchange();
    editor.oninput = update;
    function present() {
      modal(
        analysis ? "Agreements & differences" : "Combine & refine",
        stack(
          field(analysis ? "Compare with" : "Refine with", choice),
          effort.root,
          field("Edit context", editor),
          addReview(reviewText, editor, update),
          meta,
          estimate,
        ),
        [btn("Cancel", null, closeModal), go],
        "wide",
      );
      update();
      choice.focus();
    }
    present();
  }

  // Shown in the page instead of a dialog, so the choice survives navigation
  // and never competes with another review.
  function offerQueue(resolve) {
    const decide = (accepted) => {
      lowMemory?.remove();
      lowMemory = null;
      resolve(accepted);
      page.querySelector("#cm-stop")?.focus();
    };
    const queue = btn("Run one at a time", "chip", () => decide(true), "primary");
    queue.id = "cm-queue";
    const skip = btn("Skip downloaded models", null, () => decide(false));
    skip.id = "cm-queue-skip";
    lowMemory = box(
      "card stack cm-low",
      notice(
        "There is no longer enough free memory to run these models together. Run them one at a time instead? Your question stays the same.",
        "chip",
        "warn",
      ),
      box("row wrap", queue, skip),
    );
    lowMemory.setAttribute("role", "alert");
    page.querySelector(".cm-compose")?.after(lowMemory);
    if (ctx.active() === "committee") lowMemory.scrollIntoView({ block: "nearest" });
    else toast("Committee needs a choice before the downloaded models can run.");
  }

  async function launch(targets, prompt, action = "first", back = null, prompts = null, roles = null) {
    const start = action === "first",
      refining = action === "refine" || action === "analysis";
    if (busy) return;
    busy = true;
    const mine = ++generation;
    const priceEpoch = budget.priceEpoch;
    const valid = () =>
      mine === generation &&
      ctx.active() === "committee" &&
      priceEpoch === budget.priceEpoch &&
      !document.querySelector("dialog[open]");
    let approved = false;
    let held = [];
    try {
      // Freeze selection, rates and all editors before an asynchronous plan or
      // grant request. A newer dialog always takes priority over this review.
      draw();
      if (new Set(targets.map((m) => m.key)).size !== targets.length)
        throw Error("Choose each model once per round.");
      const costs = targets.map((member) => ({
        member,
        prompt: ctx.prepare(prompts?.get(member.key) || prompt, "chat", !member.local),
      }));
      if (!(await budget.approve(costs, start)) || !valid()) return;
      const request = await approveMembers(ctx, targets, prompt, mode, valid, prompts, {
        allowRemoval: start,
        estimate: (calls) => budget.preview(calls, start),
      });
      if (request?.reviews) held = [...request.reviews.values()];
      if (!request || !valid()) return;
      if (request.remove) {
        request.remove.forEach((id) => picks.delete(id));
        return;
      }
      // A one-send edit can change the estimated token cost after the first check.
      const edited = costs.map(({ member }) => ({ member, prompt: request.prompts.get(member.key) }));
      if (
        edited.some((item, i) => item.prompt !== costs[i].prompt) &&
        (!(await budget.approve(edited, start)) || !valid())
      ) {
        return;
      }
      budget.commit(start);
      approved = true;
      const round = start ? 1 : cards.at(-1).round + 1;
      const debate = action === "debate" ? (cards.at(-1)?.debate || 0) + 1 : 0;
      const next = targets.map((m) => ({
        m,
        include: false,
        phase: action,
        round,
        debate,
        key: round + "/" + m.key,
        role: roles?.get(m.key),
      }));
      if (start) {
        review.clear();
        conceal = blind;
        cards = conceal ? blindOrder(next.slice()) : next;
        asked = prompt;
        chosen = finalText = summary = analysisSource = "";
        finalCut = summaryCut = false;
      } else if (action === "second" || action === "debate") {
        cards.push(...next);
      }
      cards.forEach((card, index) => (card.number = index + 1));
      run = createRun(ctx, { queueInstead: offerQueue });
      draw();
      await run.execute(
        request,
        (m, res) => {
          if (mine !== generation) return;
          if (refining) {
            if (res.error || !res.text) return toast(res.error || "No text returned.");
            if (action === "analysis") {
              summary = res.text;
              summaryCut = res.truncated === true;
              analysisSource = m.title;
            } else {
              chosen = "combined";
              finalText = res.text;
              finalCut = res.truncated === true;
            }
          } else {
            const item = next.find((c) => c.m.key === m.key);
            item.text = res.text;
            item.truncated = res.truncated === true;
            item.include = !!item.text;
            item.error = res.error || (!item.text ? "No text returned." : "");
            if (item.node && !conceal) {
              item.node.textContent = item.text || item.error;
              item.node.className = item.error ? "bad" : "cm-answer";
              if (item.truncated) item.node.after(cutOffNotice(m.provider));
            }
          }
        },
        (group, message) => {
          if (refining || conceal || mine !== generation) return;
          for (const m of group) {
            const item = next.find((c) => c.m.key === m.key);
            if (item?.node && !item.text) item.node.textContent = message;
          }
        },
      );
      // Each submitted call consumed its grant. On Stop the runner released
      // the queued grants. Keep the fallback below for interrupted approval.
      held = [];
    } catch (e) {
      if (mine === generation) problem(e);
    } finally {
      if (held.length) await releaseApprovals(ctx, held);
      if (mine === generation) {
        if (run?.stopped)
          for (const item of cards) if (!item.text && !item.error) item.error = "Stopped.";
        run = lowMemory = null;
        busy = false;
        draw();
        if (!approved && valid()) back?.();
        if (refining && approved && valid())
          page
            .querySelector(action === "analysis" ? ".cm-analysis" : "#cm-final")
            ?.scrollIntoView({ block: "nearest" });
      }
    }
  }
  return {
    open,
    clearSession,
    clearPrices: budget.clearPrices,
    draftInfo: () => ({ text: question, busy }),
  };
}

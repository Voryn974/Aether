// Session-only reader annotations. There are no model calls, remote links,
// profile writes or automatic votes in this panel.
import {
  box,
  btn,
  chip,
  closeModal,
  confirmAction,
  editArea,
  field,
  heading,
  hint,
  input,
  make,
  modal,
  row,
  select,
  spacer,
  stack,
  title,
  toast,
  tool,
} from "./kit.js";
import {
  balance,
  citations,
  claimError,
  consensus,
  label,
  maxClaims,
  passages,
  rank,
  reviewContext,
  stances,
  verdicts,
} from "./committee-plan.js";

const scale = ["1", "2", "3", "4", "5"];
const wrap = (...items) => box("row wrap", ...items);
const cancel = () => btn("Cancel", null, closeModal);
const visible = (card) => card.include && !!card.text;

function selectedPassage(card) {
  const selection = window.getSelection();
  if (
    selection &&
    !selection.isCollapsed &&
    card.node?.contains(selection?.anchorNode) &&
    card.node?.contains(selection?.focusNode)
  ) {
    const text = selection.toString().trim();
    if (text.length <= 500 && card.text.includes(text)) return text;
  }
  return "";
}

function readExcerpt(cards, card, quote) {
  for (const entry of cards) {
    if (entry.node?.querySelector("mark")) entry.node.textContent = entry.text;
  }
  const index = card.text.indexOf(quote);
  if (index < 0 || !card.node?.isConnected) return;
  const mark = make("mark", "", quote);
  card.node.replaceChildren(card.text.slice(0, index), mark, card.text.slice(index + quote.length));
  card.node.tabIndex = -1;
  card.node.focus({ preventScroll: true });
  mark.scrollIntoView({ block: "center" });
}

function positions(claim, cards, weights) {
  const { status, totals, total } = consensus(claim, cards, weights);
  const bar = box("cm-votes");
  bar.setAttribute("aria-hidden", "true");
  for (const [key, score] of Object.entries(totals)) {
    if (!score) continue;
    const item = make("span", "cm-vote-" + key);
    item.style.flexGrow = String(score);
    bar.append(item);
  }
  return stack(
    wrap(chip(status, status === "Disagreement" ? "warn" : ""), hint(total + " weighted points")),
    bar,
    hint(balance(totals)),
  );
}

// A stance always points to an exact substring of an immutable response.
// The reader can quote without asserting a position.
function linkEditor(card, name, initial, update) {
  const stance = select([["", "No link"], ...Object.entries(stances)], initial?.stance || "");
  stance.className = "cm-stance";
  stance.setAttribute("aria-label", "Position for " + name);
  const extra = stack();
  const root = stack(
    wrap(box("grow filename", name, card.include ? null : hint("Excluded response")), stance),
    extra,
  );
  root.classList.add("cm-link-row");
  let quote = initial?.quote || "";
  function populate() {
    extra.replaceChildren();
    extra.hidden = !stance.value;
    if (!stance.value) {
      update(null);
      return;
    }
    const excerpts = passages(card.text);
    if (!quote) quote = excerpts[0] || "";
    const text = editArea(quote, "Exact words from this response", 500, 2);
    text.className = "cm-quote";
    const source = select(
      [
        ["", "Choose a passage…"],
        ...excerpts.map((s, i) => [String(i), s.length > 86 ? s.slice(0, 86) + "…" : s]),
      ],
      "",
    );
    source.setAttribute("aria-label", "Passages in " + name);
    function changed() {
      quote = text.value.trim();
      text.setCustomValidity(quote && card.text.includes(quote) ? "" : "Quote the response exactly.");
      update({ stance: stance.value, quote });
    }
    source.onchange = () => {
      if (source.value !== "") {
        text.value = excerpts[Number(source.value)];
        changed();
      }
    };
    text.oninput = () => {
      source.value = "";
      changed();
    };
    extra.append(
      source,
      field("Exact excerpt", text),
      make(
        "details",
        "cm-original",
        make("summary", "", "Read the response"),
        make("pre", "", card.text),
      ),
    );
    changed();
  }
  stance.onchange = populate;
  populate();
  return root;
}

export function initReview(ctx) {
  const ratings = new Map();
  const weights = new Map();
  let claims = [],
    expanded = false,
    revision = 0;
  function clear() {
    revision++;
    claims = [];
    expanded = false;
    ratings.clear();
    weights.clear();
  }

  function view(cards, hidden, busy, repaint) {
    const mine = revision;
    const ready = cards.filter((card) => card.text);
    const board = make("details", "card cm-board");
    board.id = "cm-review";
    board.open = expanded;
    const active = () => mine === revision && !busy && board.isConnected && ctx.active() === "committee";
    board.ontoggle = () => {
      if (active()) expanded = board.open;
    };
    const name = (card) => label(card, hidden);
    const reviewText = () => reviewContext(cards, claims, ratings, weights);
    const changed = () => {
      expanded = true;
      closeModal();
      repaint();
      const header = ctx.root.querySelector("#cm-review summary");
      header?.focus({ preventScroll: true });
      header?.scrollIntoView({ block: "nearest" });
    };

    function rate(card) {
      const entry = ratings.get(card.key);
      const rating = select(
        [["", "Unrated"], ...scale.map((n) => [n, n + " / 5"])],
        String(entry?.score || ""),
      );
      rating.id = "cm-rating";
      const weight = select(
        scale.map((n) => [n, n + "×"]),
        String(weights.get(card.m.key) || 1),
      );
      weight.id = "cm-weight";
      const note = editArea(entry?.note || "", "What was useful or missing?", 600, 3);
      note.id = "cm-feedback";
      const impact = hint("");
      function show() {
        impact.textContent = rating.value
          ? "Priority " + Number(rating.value) * Number(weight.value) + " / 25 · Rating × weight"
          : "Unrated responses stay out of the ranking.";
      }
      rating.onchange = weight.onchange = show;
      show();
      const save = btn(
        "Save review",
        "check",
        () => {
          if (!active()) return;
          const score = Number(rating.value);
          const text = note.value.trim();
          if (score || text) ratings.set(card.key, { score, note: text });
          else ratings.delete(card.key);
          weights.set(card.m.key, Number(weight.value));
          changed();
        },
        "primary",
      );
      modal(
        "Review response",
        stack(
          heading(name(card)),
          box("cm-original cm-quote-preview", card.text),
          box("pair", field("Your rating", rating), field("Model weight", weight)),
          impact,
          hint(
            "Weight applies to this model across all passes of this question. It changes your rankings and claim totals only.",
          ),
          field("Private feedback", note),
          hint("Your note stays in this session and never enters a model prompt."),
        ),
        [cancel(), save],
        "wide",
      );
      rating.focus({ preventScroll: true });
    }

    function editClaim(seed, existing = null, passage = "") {
      if (!existing && claims.length >= maxClaims)
        return toast("Review up to " + maxClaims + " claims per question.");
      const initial =
        existing?.links ||
        new Map([
          [
            seed.key,
            {
              stance: "reference",
              quote: passage || selectedPassage(seed) || passages(seed.text)[0] || "",
            },
          ],
        ]);
      const links = new Map();
      const text = editArea(
        existing?.text || initial.get(seed.key).quote,
        "One claim or open question",
        500,
        2,
      );
      text.id = "cm-claim";
      const location = input("Publication, note, page or URL", existing?.location);
      location.id = "cm-source";
      location.maxLength = 500;
      const excerpt = editArea(existing?.excerpt || "", "Exact reference passage", 900, 3);
      excerpt.id = "cm-excerpt";
      const verdict = select(Object.entries(verdicts), existing?.verdict || "unverified");
      verdict.id = "cm-verdict";
      const reset = () => {
        verdict.value = "unverified";
      };
      text.oninput = location.oninput = excerpt.oninput = reset;
      const suggested = stack();
      const options = new Set();
      const positions = stack();
      for (const card of ready) {
        if (!card.include && !initial.has(card.key) && card !== seed) continue;
        positions.append(
          linkEditor(card, name(card), initial.get(card.key), (link) => {
            if (link) links.set(card.key, link);
            else links.delete(card.key);
          }),
        );
        if (card.include && options.size < 4)
          for (const url of citations(card.text)) if (options.size < 4) options.add(url);
      }
      if (options.size) {
        const source = select(
          [["", "Use a citation mentioned in a response…"], ...[...options].map((url) => [url, url])],
          "",
        );
        source.id = "cm-cited";
        source.onchange = () => {
          if (source.value) {
            location.value = source.value;
            reset();
          }
        };
        suggested.append(field("Suggested references · Unverified", source));
      }
      const save = btn(
        "Save claim",
        "check",
        () => {
          if (!active()) return;
          const origin = existing?.origin || seed.key;
          const draft = {
            text: text.value.trim(),
            location: location.value.trim(),
            excerpt: excerpt.value.trim(),
            verdict: verdict.value,
            links,
            origin: links.has(origin) ? origin : links.keys().next().value,
          };
          const problem = claimError(draft, cards);
          if (problem) return toast(problem);
          if (existing) claims[claims.indexOf(existing)] = draft;
          else claims.push(draft);
          changed();
        },
        "primary",
      );
      const remove = existing
        ? btn(
            "Remove claim",
            "trash",
            async () => {
              if (!active()) return;
              const accepted = await confirmAction(
                "Remove this claim?",
                stack(heading(existing.text), hint("The original responses stay in this discussion.")),
                "Remove claim",
                "danger",
              );
              if (!active()) return;
              if (!accepted) return show();
              claims = claims.filter((item) => item !== existing);
              changed();
            },
            "danger",
          )
        : null;
      const body = stack(
        field("Claim under review", text),
        hint(
          "Start unverified. Link exact passages below, then record what an independent source says if you checked one.",
        ),
        title("Response evidence"),
        positions,
        title("Independent source"),
        hint(
          "References are plain text. Aether never opens or verifies them. Editing the claim or reference resets your check.",
        ),
        suggested.childElementCount ? suggested : null,
        field("Source reference", location),
        field("Source excerpt", excerpt),
        field("Your source check", verdict),
      );
      function show() {
        modal(existing ? "Review claim" : "Add claim", body, [remove, cancel(), save], "wide");
        text.focus({ preventScroll: true });
      }
      show();
    }

    function evidence(claim, latest) {
      const status = chip(verdicts[claim.verdict], claim.verdict === "supports" ? "good" : "warn");
      const links = stack();
      for (const card of ready) {
        const quote = claim.links.get(card.key);
        if (!quote) continue;
        const read = btn(name(card), "link", () => readExcerpt(cards, card, quote.quote), "subtle");
        links.append(
          stack(
            wrap(
              read,
              chip(stances[quote.stance]),
              !card.include
                ? chip("Excluded")
                : latest.get(card.m.key) !== card
                  ? chip("Earlier reply")
                  : null,
            ),
            make("blockquote", "", quote.quote),
          ),
        );
      }
      if (claim.location || claim.excerpt)
        links.append(
          stack(
            title("Independent source"),
            claim.location
              ? row(
                  box("grow filename", claim.location),
                  tool("Copy source reference", "copy", () => ctx.copy(claim.location)),
                )
              : null,
            claim.excerpt ? make("blockquote", "", claim.excerpt) : null,
          ),
        );
      return box(
        "cm-claim-card stack",
        wrap(
          status,
          spacer(),
          btn("Review claim", "edit", () => editClaim(null, claim), "subtle"),
        ),
        heading(claim.text),
        positions(claim, cards, weights),
        make(
          "details",
          "cm-evidence",
          make("summary", "", "Linked passages · " + claim.links.size),
          links,
        ),
      );
    }

    function update() {
      board.hidden = busy || !ready.length;
      if (board.hidden) return;
      const eligible = ready.filter(visible);
      const latest = new Map(eligible.map((card) => [card.m.key, card]));
      const results = rank(cards, ratings, weights);
      const pending = claims.filter((c) => c.verdict === "unverified").length;
      const summary = make(
        "summary",
        "",
        "Review board",
        make(
          "span",
          "hint",
          results.length + " rated · " + claims.length + (claims.length === 1 ? " claim" : " claims"),
        ),
        pending ? chip(pending + " unverified", "warn") : null,
      );
      const rows = stack();
      for (const { card, place, points, rating, weight } of results) {
        const meter = make("meter");
        meter.min = 0;
        meter.max = 25;
        meter.value = points;
        meter.setAttribute("aria-label", "Weighted priority for " + name(card));
        const jump = btn(
          name(card),
          "arrow",
          () => {
            card.node.tabIndex = -1;
            card.node.focus({ preventScroll: true });
            card.node.scrollIntoView({ block: "center" });
          },
          "subtle cm-jump",
        );
        rows.append(
          box(
            "row cm-rank",
            chip("#" + place),
            box("grow filename", jump, meter),
            hint(rating + " × " + weight + " = " + points),
            tool("Review " + label(card, true), "edit", () => rate(card)),
          ),
        );
      }
      const add = btn("Add claim", "plus", () => editClaim(eligible[0]));
      add.disabled = !eligible.length || claims.length >= maxClaims;
      add.id = "cm-add-claim";
      const boardBody = box(
        "stack cm-board-body",
        wrap(title("Weighted ranking"), spacer(), add),
        results.length
          ? rows
          : hint("Use Review on a response to rate it. Flag a passage to compare specific claims."),
        hint(
          "Priority = your rating × model weight. Ties share a rank. Only included replies count. Your private notes are never shared.",
        ),
        claims.length ? title("Consensus & disagreement") : null,
        claims.length
          ? hint(
              "Each model counts once, using its latest included response. Consensus needs two or more models and full agreement. It does not verify a fact.",
            )
          : null,
        ...claims.map((claim) => evidence(claim, latest)),
      );
      board.replaceChildren(summary, boardBody);
    }

    function controls(card) {
      const rating = ratings.get(card.key);
      const weight = weights.get(card.m.key) || 1;
      const title = rating?.score
        ? rating.score + "/5 · " + weight + "×"
        : rating?.note
          ? "Review · Note"
          : "Review";
      const edit = btn(title, "sliders", () => rate(card), "subtle cm-rate");
      edit.setAttribute("aria-label", "Review " + label(card, true));
      if (rating?.note) edit.title = "Edit rating and private feedback";
      let passage = "";
      const flag = tool("Flag claim in " + label(card, true), "book", () => {
        editClaim(card, null, passage);
        passage = "";
      });
      flag.onpointerdown = () => {
        passage = selectedPassage(card);
      };
      flag.classList.add("cm-flag");
      edit.disabled = flag.disabled = busy;
      return [edit, flag];
    }

    return { board, controls, update, reviewText };
  }
  return { clear, view };
}

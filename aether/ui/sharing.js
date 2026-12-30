// All outgoing model prompts, including applied instructions, are shown here.
// Edits affect only the approved copy. Local models and saved drafts keep theirs.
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
  editArea,
  notice,
  toast,
  problem,
  confirmAction,
} from "./kit.js";
import { suggestRedactions } from "./redact.js";

const warning =
  "This local check can miss names, addresses and other private details. Review the entire text.";

// Pass text to start from an earlier edit of the same original.
export function reviewText(
  original,
  { label = "Prompt", limit = 32768, text = original, changed = () => {} } = {},
) {
  let current = text,
    pending = false;
  const exact = make("pre", "shared-exact", current);
  const editor = stack();
  const bar = box("row wrap shared-actions");
  const root = box("shared-text stack", exact, bar, editor);
  exact.setAttribute("aria-label", label);
  function show(text) {
    current = text;
    exact.textContent = current;
    pending = false;
    exact.hidden = false;
    editor.hidden = true;
    editor.replaceChildren();
    bar.hidden = false;
    undo.hidden = current === original;
    changed();
  }
  function hold(...parts) {
    pending = true;
    bar.hidden = true;
    editor.hidden = false;
    editor.replaceChildren(...parts);
    changed();
  }
  const edit = btn(
    "Edit text",
    "edit",
    () => {
      const input = editArea(current, label, limit, 7);
      input.setAttribute("aria-label", "Edit " + label.toLowerCase());
      const use = btn("Review edits", "check", () => show(input.value.trim()));
      input.oninput = () => (use.disabled = !input.value.trim() || input.value.length > limit);
      input.oninput();
      exact.hidden = true;
      hold(
        input,
        box(
          "row wrap",
          use,
          btn("Cancel edit", null, () => show(current), "subtle"),
        ),
      );
      input.focus();
    },
    "subtle",
  );
  const check = btn(
    "Check sensitive data",
    "shield",
    () => {
      const result = suggestRedactions(current);
      const found = Object.entries(result.counts);
      if (!found.length) return toast("No matching patterns found. " + warning);
      const use = btn("Apply redactions", "check", () => show(result.text));
      use.disabled = result.text.length > limit;
      hold(
        heading("Suggested redactions"),
        box("row wrap", ...found.map(([name, count]) => chip(name + " · " + count, "warn"))),
        make("pre", "shared-suggestion", result.text),
        hint(
          use.disabled
            ? "This result is too long. Keep the current text and edit it manually."
            : warning,
        ),
        box(
          "row wrap",
          use,
          btn("Keep current text", null, () => show(current), "subtle"),
        ),
      );
      use.focus();
    },
    "subtle",
  );
  const undo = btn("Restore original", "undo", () => show(original), "subtle");
  bar.append(check, edit, undo);
  undo.hidden = current === original;
  editor.hidden = true;
  return {
    root,
    read: () => current,
    ready: () => !pending && !!current.trim() && current.length <= limit,
  };
}

// Shown read-only and in full. These are the exact messages covered by the approval.
function earlierReview(items, source) {
  if (!items.length) return hint(
      "No earlier messages will be sent. Only recent replies from this model can be included. In reopened chats, questions you edited during a cloud review and older saves are left out.",
    );
  const list = box(
    "shared-text shared-history stack",
    heading("Earlier messages · " + items.length),
    hint("Sent exactly as shown. To leave them out, cancel and turn off Cloud context."),
    ...items.map(({ role, content }) => {
      const label = role === "user" ? "You" : source;
      const text = make("pre", "shared-earlier", content);
      text.setAttribute("aria-label", "Earlier message · " + label);
      return stack(hint(label), text);
    }),
  );
  list.setAttribute("role", "group");
  list.setAttribute("aria-label", "Earlier messages to send");
  return list;
}

function recipient(target, mode, voice = "") {
  return {
    provider: target.provider,
    model: target.model,
    effort: mode === "chat" ? target.effort || "default" : "default",
    voice: mode === "speech" ? voice : "",
    mode,
  };
}

export function permission(ctx, feature) {
  const item = ctx.state.features?.find((f) => f.id === feature);
  if (!item || !ctx.state.cloud || ctx.state.locked)
    throw Error("Cloud access is off. Check Privacy & keys.");
  if (item.blocked) throw Error("Cloud access for " + item.label + " is blocked in Privacy & keys.");
  return item.label;
}

export async function reviewCloud(
  ctx,
  targets,
  prompt,
  mode,
  feature,
  voice,
  { estimate, edited, valid = () => true } = {},
) {
  const cloud = targets.filter((t) => !ctx.provider(t.provider)?.local);
  if (!cloud.length) return [];
  try {
    const label = permission(ctx, feature);
    const limit = mode === "speech" || mode === "video" ? 4000 : 32768;
    const grouped = new Map();
    const entries = cloud.map((target) => {
      const text = (target.perPrompt || prompt).trim();
      const model = recipient(target, mode, voice);
      // Set only while Cloud context is on. Different histories need their own review.
      const { earlier } = target;
      // Attribute each reply to the model that wrote it, even when the text matches.
      const key = JSON.stringify([text, earlier, earlier?.length ? [target.provider, target.model] : ""]);
      if (!grouped.has(key))
        grouped.set(key, {
          labels: [],
          history: earlier ? earlierReview(earlier, target.model) : null,
          review: reviewText(text, { limit, changed: ready }),
        });
      const group = grouped.get(key);
      group.labels.push(
        row(
          chip(ctx.provider(target.provider).name, "warn"),
          box(
            "grow shared-model",
            model.model +
              (model.voice ? " · " + model.voice : "") +
              (model.effort !== "default" ? " · " + model.effort + " effort" : ""),
            hint(ctx.state.cloudHosts[target.provider]),
          ),
        ),
      );
      return { model, text, earlier, review: group.review };
    });
    const preview = feature === "committee" && estimate ? box("shared-estimate") : null;
    const detail = box(
      "stack sharing-review",
      para(
        label +
          (entries.some(({ earlier }) => earlier?.length)
            ? " · Only the earlier messages, text and generation settings below go to the listed APIs. The rest of your chat history stays here."
            : " · Only the text and generation settings below go to the listed APIs. Your chat history stays here."),
      ),
      hint("Edits affect this send only. Review details yourself even after a local check."),
      ...[...grouped.values()].map(({ labels, history, review }) =>
        stack(...labels, history, history && heading("New message"), review.root),
      ),
      preview,
      mode === "video" ? para("One 3-second, 360p landscape video with generated audio.") : null,
      notice(
        "Provider charges and retention policies apply. Stopping a request may not prevent billing or remove data already sent.",
        "cloud",
        "warn",
      ),
    );
    function ready() {
      if (!detail.isConnected) return;
      const accept = $("dialogactions").querySelector(".primary");
      if (!accept) return;
      accept.disabled = true;
      if (entries.some(({ review }) => !review.ready())) {
        preview?.replaceChildren(hint("Review your edits to recalculate the estimate."));
        return;
      }
      if (preview) {
        const price = estimate(
          entries.map(({ review }, index) => ({
            member: cloud[index],
            prompt: review.read(),
          })),
        );
        preview.replaceChildren(price.node);
        if (price.blocked) return;
      }
      accept.disabled = false;
    }
    const accepted = confirmAction("Send to cloud?", detail, "Send once");
    ready();
    const agreed = await accepted;
    // Callers can keep the settled text even if this send was canceled.
    for (const { text, review } of entries) edited?.(text, review.read());
    if (!agreed || !valid() || entries.some(({ review }) => !review.ready())) return null;
    const issued = [];
    try {
      for (const { model, earlier, review } of entries) {
        if (!valid()) {
          await releaseApprovals(ctx, issued);
          return null;
        }
        const prompt = review.read();
        const { approvals } = await ctx.api("cloud-approve", {
          feature,
          round: false,
          recipients: [{ ...model, prompt, ...(earlier?.length ? { earlier } : {}) }],
          confirm: true,
        });
        issued.push({ prompt, feature, approval: approvals[0], ...(earlier?.length ? { earlier } : {}) });
      }
      return issued;
    } catch (err) {
      if (issued.length) await releaseApprovals(ctx, issued);
      throw err;
    }
  } catch (error) {
    // A caller may be restoring its editor after a declined or blocked review.
    if (valid()) setTimeout(() => problem(error), 0);
    return null;
  }
}

// The user approved a fixed sequence of roles, including the disclosed public
// observations and peer excerpts which will become available during the run.
export async function approveRound(ctx, assignments) {
  permission(ctx, "market");
  const recipients = assignments.map(({ role, model, prefix }) => ({
    ...recipient(model, "chat"),
    role: role[0],
    prefix,
  }));
  const { approvals } = await ctx.api("cloud-approve", {
    feature: "market",
    recipients,
    round: true,
    confirm: true,
  });
  return new Map(
    recipients.map(({ role }, index) => [role, { feature: "market", role, approval: approvals[index] }]),
  );
}

export async function releaseApprovals(ctx, entries) {
  const approvals = entries.map((v) => v.approval);
  if (approvals.length) await ctx.api("cloud-release", { approvals }).catch(() => {});
}

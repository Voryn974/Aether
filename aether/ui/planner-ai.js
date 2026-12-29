import { makeEffort } from "./effort.js";
import { releaseApprovals } from "./sharing.js";
import { approveMembers, createRun, getMembers, promptLimit } from "./members.js";
// Only an explicit submit sends the displayed request to one chosen provider.
// Model output is never a command. Select known fields and review them before writing.
import {
  $,
  make,
  box,
  row,
  stack,
  hint,
  heading,
  chip,
  btn,
  field,
  select,
  options,
  notice,
  toast,
  modal,
  closeModal,
  commitButton,
  editArea,
  numberField,
} from "./kit.js";
import { slots, capitalize, pretty, shift, round } from "./dates.js";

export function modelForm(
  ctx,
  {
    title,
    body,
    prompt,
    review,
    feature,
    structured = true,
    action = "Generate draft",
    onCancel = closeModal,
  },
) {
  const providers = ctx.state.providers.filter((p) => p.modes.chat);
  const initial = ctx.selected().find((t) => ctx.provider(t.provider)?.local);
  const which = select(
    providers.map((p) => [p.id, p.name + (p.local ? " · Local" : " · Cloud")]),
    initial?.provider || "llama",
  );
  const model = select([]);
  const config = box("stack");
  which.id = "draft-provider";
  model.id = "draft-model";
  let generation = 0;
  let installed = null;
  let available = false;
  const selections = new Map();
  const info = stack();
  const preview = make("pre");
  const warning = hint("");
  warning.classList.add("warn");
  const limitMessage = () =>
    "Shorten the request or custom instructions to fit " +
    promptLimit(which.value).toLocaleString() +
    " characters.";
  const request = make("details", "model-request", make("summary", "", "Review exact prompt"), preview);
  const build = () => {
    warning.hidden = true;
    try {
      preview.textContent = ctx.prepare(prompt(), "chat", !ctx.provider(which.value)?.local);
      if (preview.textContent.length > promptLimit(which.value)) {
        warning.textContent = limitMessage();
        warning.hidden = false;
      }
    } catch (e) {
      preview.textContent = e.message;
    }
    submit.disabled = !available || !warning.hidden;
  };
  const effort = makeEffort(ctx, {});
  const content = stack(
    body,
    make("hr"),
    field("Provider", which),
    config,
    effort.root,
    info,
    warning,
    request,
  );
  model.onchange = () => {
    selections.set(which.value, model.value);
    effort.set(which.value, model.value);
    build();
  };
  content.oninput = build;
  const submit = commitButton(action, "sparkle", async () => {
    if (!available) return toast("Select an available model.");
    const raw = prompt();
    const id = which.value;
    const p = ctx.provider(id);
    const target = { provider: id, model: model.value, effort: effort.value(), prepared: true };
    if (!p || !target.model) return toast("Select an available model.");
    const text = ctx.prepare(raw, "chat", !p.local);
    if (text.length > promptLimit(id)) return toast(limitMessage());
    const d = $("dialog");
    // A different downloaded model runs in a temporary worker. Only the
    // already-tested foreground worker can use the direct streaming route.
    const chosen = id === "llama" ? installed?.find((m) => m.id === target.model) : null;
    let approvedLocal = null;
    if (chosen) {
      const valid = () => !ctx.root.hidden && ctx.isCurrent();
      try {
        approvedLocal = await approveMembers(ctx, [chosen], raw, "auto", valid);
      } catch (error) {
        if (valid()) {
          present();
          toast(error.message);
        }
        return;
      }
      if (!valid()) return;
      if (!approvedLocal) return present();
      approvedLocal.ticket.structured = structured;
    }
    if (!p.local) {
      const approved = await ctx.authorize(
        [target],
        text,
        "chat",
        typeof feature === "function" ? feature() : feature,
      );
      // Returning to the same page still starts a different planner view.
      if (ctx.root.hidden || !ctx.canOpen()) {
        if (approved) await releaseApprovals(ctx, approved);
        return;
      }
      if (!approved) return present();
      Object.assign(target, approved[0]);
    }
    const controller = {};
    const temporary = approvedLocal ? createRun(ctx) : null;
    const pending = box("waiting", "Writing a draft with " + p.name + "…");
    let running = true;
    const isCurrent = () => !controller.stop && d.open && pending.isConnected && !ctx.root.hidden;
    const stop = () => {
      if (running && !controller.stop) {
        ctx.stop(controller);
        temporary?.stop(true);
      }
      if (pending.isConnected) closeModal();
    };
    modal(title, stack(pending, hint("No planner records change until you review and save.")), [
      btn("Stop", "stop", stop),
    ]);
    const cancel = () => {
      if (!isCurrent()) stop();
    };
    d.addEventListener("cancel", stop);
    d.addEventListener("close", cancel);
    const changes = new MutationObserver(cancel);
    changes.observe($("dialogbody"), { childList: true });
    try {
      let answer;
      if (temporary) {
        await temporary.execute(
          approvedLocal,
          (_, response) => {
            answer = response;
          },
          (_, message) => {
            if (isCurrent() && message) pending.textContent = message;
          },
        );
        if (!isCurrent()) return;
        if (!answer?.text) throw Error(answer?.error || "The local model did not return a draft.");
      } else {
        answer = await ctx.job(
          "generate",
          { prompt: text, ...target, mode: "chat", confirm: id, structured },
          controller,
        );
      }
      running = false;
      changes.disconnect();
      // Food reviews may perform more local lookups. Keep ownership of this
      // exact dialog until those finish so Stop or Escape also cancel review.
      if (isCurrent())
        return await review(
          answer.text,
          p.name + " · " + (chosen?.name || ctx.labelModel(target)),
          present,
          isCurrent,
        );
    } catch (e) {
      if (isCurrent()) {
        present();
        toast(e.message);
      }
    } finally {
      d.removeEventListener("cancel", stop);
      d.removeEventListener("close", cancel);
      changes.disconnect();
      // A failed job submission can leave its single-use approval unconsumed.
      if (running && target.approval) await releaseApprovals(ctx, [target]);
    }
  });
  submit.id = "draft-go";
  function populate() {
    const p = ctx.provider(which.value),
      mine = ++generation;
    config.replaceChildren();
    info.replaceChildren();
    const access = p.local || (ctx.state.cloud && ctx.state.keys.includes(p.id));
    const running = ctx.state.running?.status === "tested" ? ctx.state.running.id : "";
    const temporaryOptions = (installed || []).filter((m) => m.id !== running);
    const models =
      p.id === "llama"
        ? [...(running ? ["aether-local"] : []), ...temporaryOptions.map((m) => m.id)]
        : p.local
          ? ctx.knownModels(p.id)
          : p.modes.chat;
    available = access && models.length > 0;
    submit.disabled = !available;
    effort.root.hidden = p.local || submit.disabled;
    if (!access) {
      info.append(
        row(
          hint(
            ctx.state.locked
              ? "Cloud access is locked."
              : "Enable Cloud APIs and add a session key first.",
          ),
          btn("Privacy & keys", "shield", () => ctx.go("privacy"), "subtle"),
        ),
      );
      return;
    }
    if (p.id === "llama" && !models.length) {
      info.append(
        row(
          hint(
            installed === null
              ? "Checking installed chat models…"
              : "Download a chat GGUF or choose another provider.",
          ),
          btn("Model library", "cube", () => ctx.go("library"), "subtle"),
        ),
      );
      return;
    }
    const line = row();
    if (models.length) {
      options(
        model,
        models.map((m) => {
          if (p.id !== "llama") return [m, ctx.labelModel({ provider: p.id, model: m })];
          const active = m === "aether-local";
          const entry = installed?.find((item) => item.id === (active ? running : m));
          return [
            m,
            (entry?.name || ctx.labelModel({ provider: p.id, model: m })) +
              (active ? " · Active" : " · Temporary"),
          ];
        }),
        selections.get(p.id) ?? (initial?.provider === p.id ? initial.model : undefined),
      );
      line.append(box("grow", field("Model", model)));
      effort.set(p.id, model.value);
    }
    if (p.local && p.id !== "llama") {
      line.append(
        commitButton(
          models.length ? "Refresh" : "Scan local models",
          "refresh",
          async () => {
            const found = await ctx.scan(p.id);
            if (generation !== mine) return;
            populate();
            if (!found.length) toast("Load a chat model in " + p.name + " first.");
          },
          "secondary",
        ),
      );
    }
    config.append(line);
    info.append(
      hint(
        p.local
          ? "This uses the selected local engine. Review the prompt below."
          : "Aether will ask before sending the displayed prompt to " +
              p.name +
              ". API charges may apply.",
      ),
    );
  }
  which.onchange = () => {
    populate();
    build();
  };
  function present() {
    // The library lookup can finish while the confirmation hides this form.
    // Keep the user's GGUF choice if a review is cancelled or retried.
    if (which.value === "llama") populate();
    modal(title, content, [btn("Cancel", null, onCancel), submit], "wide");
    build();
  }
  if (which.value !== "llama") populate();
  present();
  getMembers(ctx)
    .then((members) => {
      installed = members.filter((m) => m.id && m.ready);
      if (content.isConnected && which.value === "llama") {
        populate();
        build();
      }
    })
    .catch(() => {
      installed = [];
      if (content.isConnected && which.value === "llama") {
        populate();
        build();
        toast("Unable to check the local model library.");
      }
    });
}

export function listFromModel(text, limit = 12) {
  const clean = String(text)
    .trim()
    .replace(/^```(?:json)?\s*/i, "")
    .replace(/\s*```$/, "");
  const invalid = Error(
    "The model didn’t return a usable list. Try a shorter request or a different model.",
  );
  if (clean.length > 50000) throw invalid;
  let list;
  try {
    list = JSON.parse(clean);
  } catch {
    throw invalid;
  }
  if (Array.isArray(list?.items)) list = list.items;
  if (!Array.isArray(list)) list = [list];
  if (
    !list.length ||
    list.length > limit ||
    list.some((i) => !i || Array.isArray(i) || typeof i !== "object")
  )
    throw invalid;
  return list;
}
export function plain(value, limit = 180) {
  if (
    typeof value !== "string" ||
    !value.trim() ||
    value.length > limit ||
    /[\u0000-\u0008\u000b-\u001f\u007f-\u009f]/.test(value)
  )
    throw Error("An expected field is missing or invalid. Try a different model.");
  return value.trim();
}
export function nutritionFromModel(item) {
  const nutrient = (key, max) => {
    const v = item[key];
    if (!Number.isFinite(v) || v < 0 || v > max)
      throw Error("Unusable nutrient values. Try another model or enter them by hand.");
    return key === "kcal" ? Math.round(v) : round(v);
  };
  return {
    name: plain(item.name),
    kcal: nutrient("kcal", 100000),
    protein: nutrient("protein", 10000),
    carbs: nutrient("carbs", 10000),
    fat: nutrient("fat", 10000),
  };
}

export function suggestMeals(ctx, { day, slot }) {
  const format = select(
    [...slots.map((s) => [s, capitalize(s)]), ["day", "Breakfast, lunch and dinner"]],
    slot,
  );
  const span = select([
    ["1", "One day"],
    ["3", "Three days"],
    ["7", "Seven days"],
  ]);
  const instructions = editArea(
    "",
    "Foods you enjoy, time available, budget and ingredients to avoid…",
    800,
  );
  const servings = numberField(1, 0.25, 100, 0.25);
  const body = stack(
    hint("Starting " + pretty(day) + ". Add preferences only if you want this model to see them."),
    box("pair", field("Meals", format), field("Duration", span)),
    field("Servings per meal", servings),
    field("Preferences and exclusions", instructions),
    hint("Try one meal at a time for smaller local models. Longer plans need more output tokens."),
  );
  const layout = () => {
    const result = [];
    for (let i = 0; i < Number(span.value); i++)
      for (const s of format.value === "day" ? slots.slice(0, 3) : [format.value])
        result.push({ day: shift(day, i), slot: s });
    return result;
  };
  modelForm(ctx, {
    title: "Plan with AI",
    feature: "nutrition",
    body,
    structured: "meal",
    prompt: () => {
      if (!servings.checkValidity()) throw Error("Choose between 0.25 and 100 servings.");
      return [
        "Draft meals in the listed order. Return only a JSON object with an items array containing one object per meal.",
        'Use {"name":"...", "kcal":0, "protein":0, "carbs":0, "fat":0, "ingredients":["amount food"], "instructions":"..."}.',
        "For each recipe include 3 to 6 ingredients only. Keep instructions under 40 words. Give estimated total calories and grams of each macro per ONE serving. Give ingredient quantities and brief safe preparation instructions for ONE serving.",
        "Meals in order: " +
          layout()
            .map((m) => m.slot)
            .join(", ") +
          ".",
        "Preferences and exclusions: " + (instructions.value.trim() || "None supplied."),
      ].join("\n");
    },
    review: (text, source, back) => {
      const needed = layout();
      const values = listFromModel(text, 21);
      if (values.length !== needed.length)
        throw Error("Incomplete plan. Try fewer meals or a different model.");
      const panel = stack(
        notice(
          "Check allergies, ingredient amounts, cooking safety and nutrition estimates. These drafts will be added alongside your existing plan.",
          "shield",
          "warn",
        ),
      );
      const meals = values.map((v, index) => {
        const selected = Object.assign(make("input"), { type: "checkbox", checked: true });
        const m = {
          ...needed[index],
          kind: "meal",
          ...nutritionFromModel(v),
          servings: servings.valueAsNumber,
          ingredients: plain(
            Array.isArray(v.ingredients)
              ? v.ingredients.map((i) => plain(i, 250)).join("\n")
              : v.ingredients,
            6000,
          ),
          instructions: plain(v.instructions, 8000),
          source: ("AI estimate · " + source).slice(0, 500),
        };
        panel.append(
          box(
            "card stack",
            make("label", "row", selected, box("grow", heading(m.name)), chip(capitalize(m.slot))),
            hint(
              pretty(m.day) +
                " · " +
                m.servings +
                (m.servings === 1 ? " serving · " : " servings · ") +
                m.kcal +
                " kcal per serving",
            ),
            hint("Protein " + m.protein + " g · Carbs " + m.carbs + " g · Fat " + m.fat + " g"),
            make("pre", "", m.ingredients),
            make("p", "", m.instructions),
          ),
        );
        return { m, selected };
      });
      modal(
        "Review suggested meals",
        panel,
        [
          btn("Back", null, back),
          commitButton("Add selected", "check", async () => {
            const chosen = meals.filter((v) => v.selected.checked).map((v) => v.m);
            if (!chosen.length) return toast("Choose at least one meal.");
            await ctx.save(chosen);
            closeModal();
            toast("Added " + chosen.length + " to your meal plan.");
          }),
        ],
        "wide",
      );
    },
  });
}

// The renderer receives only a transcript for review or a matching local chat question.
// Audio capture, permission and wake filtering stay on the native side.
import {
  $,
  box,
  btn,
  closeModal,
  field,
  hint,
  input,
  make,
  modal,
  row,
  select,
  spacer,
  stack,
  cutOffNotice,
} from "./kit.js";
import { icon } from "./icons.js";

export function initVoice(ctx) {
  let dismiss;
  const cancel = () => dismiss?.();
  window.addEventListener("aether-voice-stop", cancel);
  window.addEventListener("aether-expired", cancel);
  window.addEventListener("pagehide", cancel);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) cancel();
  });
  $("assistant-voice").onclick = open;
  return { cancel };

  function open() {
    cancel();
    const dialog = $("dialog");
    const draft = $("prompt");
    const original = draft.value;
    const context = ctx.context();
    const mode = select([
      ["dictate", "Push to talk"],
      ["chat", "Hands-free"],
      ["wake", "Wake phrase"],
    ]);
    mode.id = "voice-mode";
    const phrase = input("Wake phrase", "Hey Aether");
    phrase.id = "voice-phrase";
    phrase.maxLength = 48;
    const phraseField = field("Start each question with", phrase);
    const system = ctx.provider("system");
    const voiceNames = {
      default: "System voice",
      "en-us": "English (US)",
      "en-gb": "English (UK)",
      fr: "French",
      de: "German",
      es: "Spanish",
      it: "Italian",
    };
    const speaker = select([["", "Off"], ...system.voices.map((id) => [id, voiceNames[id] || id])]);
    speaker.id = "voice-speaker";
    const speakerField = field("Read replies aloud", speaker);
    const summary = hint();
    const localModel = box("voice-model");
    const choose = btn(
      "Select model",
      "cube",
      () => {
        cancel();
        ctx.picker(false);
      },
      "subtle",
    );
    const problem = box("bad");
    problem.setAttribute("role", "alert");
    const setup = make(
      "details",
      "voice-setup",
      make("summary", "", "Set up local recognition"),
      hint(
        "Start whisper.cpp’s whisper-server with a speech model on this device. Replace the model path below.",
      ),
      make("code", "", "whisper-server --host 127.0.0.1 --port 8178 -m /path/to/ggml-base.en.bin"),
      hint(
        "Aether checks the server with one second of silence. Only continue if you trust the program on this port.",
      ),
      hint(
        "For spoken replies, use the installed macOS system voice or install eSpeak NG on Windows or Linux.",
      ),
    );
    const settings = stack(
      box("voice-options", field("Mode", mode), speakerField),
      phraseField,
      summary,
      row(localModel, choose),
      setup,
    );
    const indicator = box("voice-indicator", icon("mic", 22));
    const status = make("strong", "", "Microphone off");
    status.id = "voice-status";
    status.setAttribute("role", "status");
    const level = make("progress", "voice-meter");
    level.setAttribute("aria-label", "Microphone level");
    level.max = 100;
    level.value = 0;
    const elapsed = box("hint voice-elapsed");
    const signal = box("voice-signal", indicator, box("grow", status, level), elapsed);
    const question = box("voice-question");
    const reply = box("voice-reply");
    const transcript = box("voice-turn", question, reply);
    transcript.hidden = true;
    // Outside the scrolling transcript, so a long reply cannot push it out of view.
    const cutOff = box("voice-cut-off");
    cutOff.setAttribute("role", "status");
    const instructions = hint();
    const live = stack(signal, instructions, transcript, cutOff);
    live.hidden = true;
    const root = box(
      "stack voice-panel",
      settings,
      live,
      problem,
      hint("Local recognition · 127.0.0.1:8178 · Up to 10 minutes per session"),
    );
    const tips = ctx.tips.dialogButton("Voice assistant", ["voice"]);
    const end = btn("Cancel", null, cancel);
    const enable = btn("Enable voice", "mic", begin, "primary");
    enable.id = "voice-enable";
    const hold = btn("Hold to talk", "mic", null, "primary");
    hold.id = "voice-hold";
    const once = btn("Record once", null, () => {
      if (session?.capture) finish();
      else startRecording("once");
    });
    once.id = "voice-once";
    hold.hidden = once.hidden = true;

    let session = null;
    const observer = new MutationObserver(() => {
      if (!dialog.open || !root.isConnected) dismiss?.();
    });
    observer.observe(dialog, {
      attributes: true,
      attributeFilter: ["open"],
      childList: true,
      subtree: true,
    });
    dismiss = () => {
      observer.disconnect();
      dismiss = null;
      stopSession();
      if (root.isConnected && dialog.open) closeModal();
    };
    const alive = (s) =>
      s && s === session && root.isConnected && dialog.open && ctx.context().active && !document.hidden;
    function stopSession() {
      const s = session;
      session = null;
      if (!s) return;
      clearTimeout(s.timer);
      if (s.control) ctx.stop(s.control);
      s.stopPlayback?.();
      if (s.id) ctx.api("voice", { action: "cancel", id: s.id }).catch(() => {});
    }

    function configure() {
      const chat = mode.value !== "dictate";
      const wake = mode.value === "wake";
      speakerField.hidden = !chat;
      phraseField.hidden = !wake;
      localModel.parentElement.hidden = !chat;
      localModel.textContent = context.model
        ? "Local model · " + context.model
        : "One local chat model required";
      choose.hidden = !!context.model;
      summary.textContent = !chat
        ? "Hold to dictate or record once. Review the transcript in your draft before sending."
        : (wake
            ? "Say the phrase and your question together. All detected clips go to the local recognizer. Only matches go to chat."
            : "Each spoken question goes straight to local chat. Pause briefly to send. Listening resumes after each reply.") +
          (speaker.value ? " Local speech reads up to 4,000 characters per reply." : "");
      problem.textContent = ctx.state.isolated
        ? "This sandbox cannot reach your local speech server."
        : chat && context.draft
          ? "Send or clear your draft, attachment and any pending project references before voice chat."
          : chat && (context.moving || context.pending)
            ? context.moving
              ? "Wait for this chat to finish moving, then reopen Voice."
              : "Wait for the current reply, then reopen Voice."
            : wake && !phrase.value.trim()
              ? "Enter your wake phrase."
              : "";
      problem.hidden = !problem.textContent;
      enable.disabled = !problem.hidden || (chat && !context.model);
      enable.replaceChildren(icon("mic", 16), chat ? "Start voice chat" : "Enable microphone");
    }
    mode.onchange = phrase.oninput = speaker.onchange = configure;
    configure();
    modal("Voice assistant", root, [tips, spacer(), end, once, hold, enable], "wide voice-dialog");

    function report(label, listening = false) {
      // Repeated meter updates must not repeat the screen reader announcement.
      if (status.textContent !== label) status.textContent = label;
      signal.classList.toggle("listening", listening);
      level.hidden = !listening;
      if (!listening) elapsed.textContent = "";
    }
    function failed(s, error) {
      if (!alive(s)) return;
      const focused = document.activeElement;
      const returnFocus = focused === hold || focused === once || focused === document.body;
      stopSession();
      configure();
      problem.textContent = error.message || "Voice stopped. Check your local setup.";
      problem.hidden = false;
      settings.hidden = enable.hidden = tips.hidden = tips.disabled = false;
      hold.hidden = once.hidden = live.hidden = true;
      end.textContent = "Cancel";
      if (returnFocus) (enable.disabled ? end : enable).focus({ preventScroll: true });
      problem.scrollIntoView({ block: "nearest" });
    }
    async function begin() {
      if (session || enable.disabled) return;
      // Keep live capture status visible instead of letting inline help cover it.
      if (tips.getAttribute("aria-expanded") === "true") $("tips-close").click();
      tips.hidden = tips.disabled = true;
      const s = {
        mode: mode.value,
        phrase: mode.value === "wake" ? phrase.value.trim() : "",
      };
      session = s;
      settings.hidden = enable.hidden = problem.hidden = transcript.hidden = true;
      live.hidden = false;
      instructions.textContent = "Allow microphone access in the native prompt to continue.";
      end.textContent = "End session";
      report("Checking whisper-server…");
      try {
        const result = await ctx.api("voice", {
          action: "open",
          mode: s.mode,
          phrase: s.phrase,
        });
        if (!alive(s)) {
          ctx.api("voice", { action: "cancel", id: result.id }).catch(() => {});
          return;
        }
        s.id = result.id;
        poll(s);
      } catch (error) {
        failed(s, error);
      }
    }

    async function poll(s) {
      if (!alive(s)) return;
      try {
        const update = await ctx.api("voice", { action: "status", id: s.id });
        if (!alive(s)) return;
        if (update.phase === "transcript") {
          s.capture = null;
          if (s.mode === "dictate" && update.text) {
            const next = original + (original && !/\s$/.test(original) ? " " : "") + update.text;
            if (draft.value !== original || next.length > draft.maxLength)
              throw Error("The draft changed or is too long. The transcript was discarded.");
            cancel();
            draft.value = next;
            draft.oninput();
            draft.focus();
            return;
          }
          if (update.text) ask(s, update.text);
          else if (s.mode === "dictate") throw Error("No words recognized. Try again.");
          else report(s.phrase ? "Waiting for your phrase…" : "No words recognized");
        } else if (!s.control && !s.stopPlayback && !s.transition) {
          if (update.phase === "consent" || update.phase === "permission")
            report("Waiting for microphone permission…");
          if (update.phase === "ready") {
            if (s.mode === "dictate") {
              report("Ready to dictate");
              instructions.textContent =
                "Hold to talk and release to finish, or choose Record once. Up to 30 seconds.";
              hold.hidden = once.hidden = hold.disabled = once.disabled = false;
              once.textContent = "Record once";
            } else startRecording("auto");
          }
          if (update.phase === "listening") {
            report(s.phrase ? "Listening for “" + s.phrase + "”" : "Listening", true);
            level.value = update.level;
            elapsed.textContent = update.seconds + "s";
          }
          if (update.phase === "recognizing") {
            report("Transcribing locally…");
            hold.hidden = once.hidden = true;
          }
        }
        if (alive(s)) s.timer = setTimeout(() => poll(s), 165);
      } catch (error) {
        failed(s, error);
      }
    }
    async function startRecording(kind) {
      const s = session;
      if (!alive(s) || s.capture || s.transition || s.control || s.stopPlayback) return;
      s.capture = kind;
      s.transition = true;
      s.released = false;
      instructions.textContent =
        kind === "auto"
          ? (s.phrase
              ? "Say the phrase and your question together."
              : "Pause to send. The microphone waits while Aether replies.") +
            " Up to 30 seconds per question."
          : "Release or finish to add this clip to your draft. End session to discard.";
      if (kind === "once") {
        hold.disabled = true;
        once.textContent = "Finish";
      } else once.disabled = true;
      try {
        await ctx.api("voice", { action: "start", id: s.id });
        if (!alive(s)) return;
        s.transition = false;
        report("Listening", true);
        if (s.released) finish();
      } catch (error) {
        failed(s, error);
      }
    }
    async function finish() {
      const s = session;
      if (!alive(s) || !s.capture || s.mode !== "dictate") return;
      s.released = true;
      if (s.transition) return;
      s.transition = true;
      try {
        await ctx.api("voice", { action: "finish", id: s.id });
        if (!alive(s)) return;
        s.transition = false;
        hold.hidden = once.hidden = true;
        report("Transcribing locally…");
      } catch (error) {
        failed(s, error);
      }
    }
    hold.onpointerdown = (e) => {
      if (e.button !== 0 || !e.isPrimary) return;
      hold.setPointerCapture(e.pointerId);
      startRecording("hold");
    };
    hold.onpointerup =
      hold.onlostpointercapture =
      hold.onblur =
        () => {
          if (session?.capture === "hold" && !session.released) finish();
        };
    hold.onpointercancel = cancel;
    hold.onkeydown = (e) => {
      if (e.key !== " " && e.key !== "Enter") return;
      e.preventDefault();
      if (!e.repeat) startRecording("hold");
    };
    hold.onkeyup = (e) => {
      if (e.key === " " || e.key === "Enter") finish();
    };

    async function ask(s, text) {
      s.control = {};
      report("Thinking locally…");
      instructions.textContent = "Microphone off · " + context.model;
      question.textContent = text;
      reply.textContent = "";
      cutOff.replaceChildren();
      transcript.hidden = false;
      try {
        const answer = await ctx.send({
          text,
          identity: context.identity,
          control: s.control,
        });
        if (!alive(s)) return;
        if (!answer) throw Error("Voice chat stopped. Check the reply in Assistant.");
        reply.textContent = answer;
        if (s.control.truncated) cutOff.append(cutOffNotice());
        if (speaker.value) {
          report("Reading aloud…");
          s.control = {};
          const blob = await ctx.job(
            "generate",
            {
              provider: "system",
              model: system.modes.speech[0],
              mode: "speech",
              prepared: true,
              prompt: answer.slice(0, 4000),
              options: { voice: speaker.value },
            },
            s.control,
          );
          if (!alive(s)) return;
          await play(s, blob);
        }
        if (!alive(s)) return;
        s.control = null;
      } catch (error) {
        failed(s, error);
      }
    }
    function play(s, blob) {
      return new Promise((resolve, reject) => {
        const url = URL.createObjectURL(blob);
        const player = new Audio(url);
        function done(error) {
          if (!s.stopPlayback) return;
          s.stopPlayback = null;
          player.onended = player.onerror = null;
          player.pause();
          player.removeAttribute("src");
          URL.revokeObjectURL(url);
          if (error)
            reject(Error("Cannot play speech. Check your audio output or turn off Read replies aloud."));
          else resolve();
        }
        player.onended = s.stopPlayback = () => done(false);
        player.onerror = () => done(true);
        player.play().catch(() => done(true));
      });
    }
  }
}

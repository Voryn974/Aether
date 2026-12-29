// Credentials are submitted once to the local desktop. Only opaque connection
// handles are used for subsequent refreshes. No content is sent to an AI here.
import {
  make,
  box,
  row,
  stack,
  heading,
  hint,
  para,
  btn,
  field,
  select,
  input,
  modal,
  closeModal,
  notice,
  confirmAction,
  toast,
  commitButton,
} from "./kit.js";

export const services = {
  gmail: [
    "Gmail",
    "Google OAuth access token with gmail.readonly. Fetches the recent Inbox list, then one detail request per message.",
  ],
  outlook: [
    "Outlook",
    "Microsoft Graph delegated Mail.Read access token. Reads your Inbox as plain text.",
  ],
  whatsapp: [
    "WhatsApp Business",
    "For a WhatsApp Business sender connected to Twilio. Personal WhatsApp accounts do not have this inbox API.",
  ],
  sms: ["SMS", "For an SMS number on Twilio. Only incoming text messages are shown."],
  slack: [
    "Slack",
    "Use a Slack app token with history access to a channel the app has joined. Up to 15 messages per refresh.",
  ],
  discord: [
    "Discord",
    "Use an authorized bot with View Channel, Read Message History and Message Content permissions. Never paste a user token.",
  ],
};
export function initSources(ctx, callbacks) {
  let sources = [],
    timer = null,
    version = 0;
  const live = (s) => version === s.version && sources.includes(s) && s.connected;
  function stopTimer() {
    if (timer !== null) clearInterval(timer);
    timer = null;
  }
  function arm() {
    stopTimer();
    if (!sources.some((s) => s.connected && s.interval)) return;
    timer = setInterval(() => {
      for (const s of sources)
        if (live(s) && s.interval && !s.busy && !s.paused && s.due <= Date.now()) refresh(s, false);
    }, 2000);
  }
  function endConnections() {
    if (!sources.some((s) => s.connected)) return;
    version++;
    stopTimer();
    for (const s of sources) {
      s.connected = false;
      s.busy = false;
      s.problem = "";
    }
    callbacks.changed();
  }
  function clearSession() {
    version++;
    stopTimer();
    sources = [];
  }
  async function refresh(s, manual) {
    if (!live(s) || s.busy) return;
    s.problem = "";
    s.busy = true;
    callbacks.changed();
    try {
      const body = { connection: s.connection, manual };
      const { id, after } = await ctx.api("inbox-poll", body);
      if (!live(s)) return;
      if (after) {
        s.due = Date.now() + after * 1000;
        if (manual) toast("Next " + s.label + " refresh available in " + after + " seconds.");
        return;
      }
      s.due = Date.now() + s.interval * 1000;
      while (live(s)) {
        const result = await ctx.api("inbox-status", { connection: s.connection, id });
        if (!live(s)) return;
        if (result.status === "error") throw Error(result.message);
        if (result.status === "done") {
          s.checked = new Date();
          s.warnings = result.result.warnings;
          s.paused = false;
          callbacks.messages(s, result.result.messages);
          return;
        }
        await new Promise((done) => setTimeout(done, 450));
      }
    } catch (e) {
      if (live(s)) {
        s.paused = true;
        s.problem = e.message;
      }
    } finally {
      if (live(s)) {
        s.busy = false;
        callbacks.changed();
      }
    }
  }
  function refreshAll() {
    for (const s of sources) if (live(s)) refresh(s, true);
  }
  function connect(preferred = "gmail") {
    if (!ctx.state.inbox) {
      modal(
        "Inbox connections",
        stack(
          para(
            ctx.state.locked
              ? "This session is locked offline. Local draft tools remain available."
              : "Turn on Inbox connections in Privacy & keys, then choose which accounts to connect.",
          ),
          notice("Inbox uses read-only APIs. Connecting an account does not enable cloud AI."),
        ),
        [
          btn("Cancel", null, closeModal),
          btn("Privacy & keys", "shield", () => ctx.go("privacy"), "primary"),
        ],
      );
      return;
    }
    const provider = select(
      Object.entries(services).map(([id, v]) => [id, v[0]]),
      preferred,
    );
    provider.id = "in-service";
    const details = box("stack");
    const alias = Object.assign(input("Optional name for this account"), {
      id: "in-alias",
      maxLength: 40,
    });
    const interval = select(
      [
        ["60", "Every minute"],
        ["120", "Every 2 minutes"],
        ["300", "Every 5 minutes"],
        ["600", "Every 10 minutes"],
        ["0", "Manual only"],
      ],
      "120",
    );
    interval.id = "in-interval";
    const count = select(["5", "10", "15", "30"], "10");
    count.id = "in-count";
    let secret, channel, number, key;
    function fields() {
      const service = provider.value,
        twilio = service === "whatsapp" || service === "sms";
      secret = Object.assign(input(twilio ? "Key secret" : "Token only", "", "password"), {
        id: "in-token",
        maxLength: 8192,
        required: true,
      });
      channel = Object.assign(
        input(twilio ? "AC…" : service === "slack" ? "Channel ID" : "Numeric channel ID"),
        { id: "in-channel", maxLength: 50 },
      );
      key = Object.assign(input("SK…", "", "password"), { id: "in-key", maxLength: 34 });
      number = Object.assign(input("Optional, including +country code"), {
        id: "in-number",
        maxLength: 16,
      });
      details.replaceChildren(hint(services[service][1]));
      if (twilio) {
        details.append(
          hint("Use a restricted Twilio API key with twilio/messaging/messages/list."),
          box("pair", field("Account SID", channel), field("Receiving number", number)),
          field("API key SID", key),
          hint("Leaving the number blank retrieves an account-wide page before filtering locally."),
        );
      } else if (["slack", "discord"].includes(service)) details.append(field("Channel ID", channel));
      details.append(
        field(twilio ? "API key secret" : service === "discord" ? "Bot token" : "Access token", secret),
      );
      count.lastElementChild.disabled = service === "slack";
      if (count.selectedOptions[0]?.disabled) count.value = "15";
    }
    provider.onchange = fields;
    fields();
    const consent = Object.assign(make("input"), { type: "checkbox", id: "in-allow" });
    provider.onchange = () => {
      fields();
      consent.checked = false;
    };
    for (const control of [count, interval])
      control.onchange = () => {
        consent.checked = false;
      };
    details.oninput = () => {
      consent.checked = false;
    };
    const connectBtn = commitButton("Connect & refresh", "refresh", async () => {
      if (!consent.checked) return toast("Review and allow the read-only connection first.");
      const service = provider.value;
      const token = secret.value.trim();
      if (!token) return toast("Enter a short-lived access token or key.");
      const which = version;
      const config = {
        service,
        confirm: service,
        token: key.value ? key.value.trim() + ":" + token : token,
        channel: [channel.value.trim(), number.value.trim()].filter(Boolean).join(" "),
        interval: Number(interval.value),
        limit: Number(count.value),
      };
      secret.value = key.value = "";
      provider.disabled = interval.disabled = count.disabled = consent.disabled = true;
      try {
        const result = await ctx.api("inbox-connect", config);
        if (which !== version || !connectBtn.isConnected || !ctx.state.inbox) {
          await ctx.api("inbox-disconnect", { connection: result.connection }).catch(() => {});
          return;
        }
        const s = {
          ...result,
          label: alias.value.trim() || services[service][0],
          version,
          connected: true,
          paused: false,
          checked: null,
          problem: "",
          warnings: [],
          due: Date.now(),
          busy: false,
        };
        sources.push(s);
        arm();
        closeModal();
        callbacks.added(s);
        refresh(s, true);
      } finally {
        provider.disabled = interval.disabled = count.disabled = consent.disabled = false;
      }
    });
    connectBtn.id = "in-connect";
    modal(
      "Connect a source",
      stack(
        field("Service", provider),
        details,
        field("Account label", alias),
        box("pair", field("Refresh", interval), field("Recent messages", count)),
        hint(
          "Use only an account you’re authorized to access. Credentials stay in memory until disconnection or expiry. No attachments or background service.",
        ),
        make(
          "label",
          "in-consent",
          consent,
          "Allow the selected service to refresh at this interval while Aether is open, including on other tabs.",
        ),
      ),
      [btn("Cancel", null, closeModal), connectBtn],
      "wide",
    );
  }

  async function remove(s) {
    const approved = await confirmAction(
      "Remove " + s.label + "?",
      para(
        "This disconnects the source and clears its messages and related drafts from this session. Your account is unaffected.",
      ),
      "Remove source",
      "danger",
    );
    if (!approved) return manage();
    if (live(s)) await ctx.api("inbox-disconnect", { connection: s.connection });
    sources = sources.filter((x) => x !== s);
    arm();
    callbacks.removed(s);
    manage();
  }
  function status(s) {
    if (!s.connected) return "Disconnected";
    if (s.busy) return "Refreshing…";
    if (s.problem) return "Paused · " + s.problem;
    return (
      (s.checked
        ? "Checked " + s.checked.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
        : "Awaiting first refresh") +
      (s.interval ? " · Every " + s.interval / 60 + " min" : " · Manual only")
    );
  }
  function manage() {
    const panel = stack();
    for (const s of sources) {
      const check = btn(
        "Refresh",
        "refresh",
        async () => {
          closeModal();
          await refresh(s, true);
        },
        "subtle",
      );
      check.disabled = s.busy || !live(s);
      panel.append(
        box(
          "card stack",
          row(box("grow", heading(s.label), hint(services[s.service][0] + " · " + status(s))), check),
          ...s.warnings.map((w) => hint(w)),
          row(
            hint("Latest " + s.limit + " requested"),
            btn("Remove", "trash", () => remove(s), "danger"),
          ),
        ),
      );
    }
    if (!sources.length)
      panel.append(para("Connect an email account, workspace channel or WhatsApp Business number."));
    panel.append(
      hint(
        "Aether refreshes while open. Errors pause automatic refresh. You can retry or remove a source and reconnect with a new token.",
      ),
    );
    modal(
      "Inbox sources",
      panel,
      [btn("Done", null, closeModal), btn("Connect source", "plus", () => connect(), "primary")],
      "wide",
    );
  }
  return {
    get all() {
      return sources;
    },
    connect,
    manage,
    refreshAll,
    clearSession,
    endConnections,
    status,
  };
}

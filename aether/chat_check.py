"""A reproducible, user-approved GGUF timing check on the managed local runtime."""

from __future__ import annotations

import math
import time

from . import committee, models
from .genio import Call

PROMPT = (
    "Write a short paragraph explaining how a tree grows from a seed. "
    "Use clear sentences and include the roles of water, sunlight and roots."
)
MAX_TOKENS = 48


def _check(hub, uid, reuse):
    item, path = hub._installed(uid)
    if item.category != "gguf" or item.kind != "chat":
        raise ValueError("Choose a standalone, installed chat GGUF.")
    running = hub.running()
    if reuse:
        if not running or running["status"] != "tested" or running["id"] != uid:
            raise ValueError("The active model changed. Review your selection again.")
    else:
        if running:
            raise ValueError("Unload the active model or check that model instead.")
        if hub.chat_limits(item, path)["bytes"] > committee.budget()[1]:
            raise ValueError("This check exceeds available RAM. Free memory or try a smaller file.")


def _measure(hub, uid, reuse, report, cancelled):
    models._cancel(cancelled)
    _check(hub, uid, reuse)
    opened = False
    start = time.perf_counter()
    try:
        if not reuse:
            report(0, "Verifying the installed GGUF…")

            def verified(percent):
                if percent == 100:
                    report(0.45, "Loading the model and checking local inference…")
                else:
                    report(percent * 0.0045, f"Verifying the model · {percent}%")

            hub.start(uid, cancelled, verified)
            opened = True
        models._cancel(cancelled)
        report(0.6, "Timing the local sample…")
        call = Call("llama", hub.local_key(), cancelled=cancelled)
        body = {
            "model": models._MODEL,
            "messages": [{"role": "user", "content": PROMPT}],
            "stream": False,
            "temperature": 0,
            "max_tokens": MAX_TOKENS,
        }
        ready = time.perf_counter()
        result = call.send("/v1/chat/completions", body, timeout=120, limit=64 * 1024)
        end = time.perf_counter()
        models._cancel(cancelled)
        usage = result.get("usage")
        tokens = usage.get("completion_tokens") if isinstance(usage, dict) else None
        choices = result.get("choices")
        if (
            not isinstance(choices, list)
            or len(choices) != 1
            or not isinstance(choices[0], dict)
            or not isinstance(choices[0].get("message"), dict)
            or type(tokens) is not int
            or not 1 <= tokens <= MAX_TOKENS
        ):
            raise ValueError("The local runtime did not report a valid completion token count.")
        elapsed = end - ready
        if elapsed <= 0 or ready < start or not math.isfinite(end - start):
            raise ValueError("No reliable timing was available. Try the check again.")
        # Do not put generated text, credentials or other provider fields into Jobs.
        return {
            "id": uid,
            "reused": reuse,
            "loadSeconds": 0 if reuse else ready - start,
            "requestSeconds": elapsed,
            "tokens": tokens,
            "tokensPerSecond": tokens / elapsed,
        }
    finally:
        # Leave a pre-existing assistant model loaded, including on cancellation.
        if opened and (hub.running() or {}).get("id") == uid:
            hub.stop()


def submit(hub, jobs, payload):
    uid, reuse = payload.get("id"), payload.get("reuse")
    if (
        set(payload) != {"id", "reuse", "confirm"}
        or not isinstance(uid, str)
        or not models._SHA.fullmatch(uid)
        or type(reuse) is not bool
        or payload["confirm"] != uid + (":running" if reuse else ":temporary")
    ):
        raise ValueError("Review the installed model and its load policy first.")
    if any(jobs.active(name) for name in ("runtime", "committee", "chat", "media", "download")):
        raise ValueError("Finish the active model, chat or transfer before checking chat speed.")
    _check(hub, uid, reuse)

    def check(report, cancelled):
        return _measure(hub, uid, reuse, report, cancelled)

    return jobs.submit("runtime", "", check)

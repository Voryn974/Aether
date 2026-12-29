"""Session cloud policy. A review authorizes one model call per approved recipient."""

from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass

from .edition import FULL
from .genio import CLOUD_HOSTS
from .validation import field, flag

# These labels also identify the source of an outbound request in the monitor.
FEATURES = {
    "chat": ("Assistant", "chat"),
    "committee": ("Committee", "chat"),
    "agents": ("Agents", "chat"),
    "inbox": ("Inbox drafts", "chat"),
    "vault": ("Obsidian writing", "chat"),
    "market": ("Market desk", "chat"),
    "studio-image": ("Studio images", "image"),
    "studio-speech": ("Studio speech", "speech"),
    "studio-video": ("Studio video", "video"),
    "provider-models": ("Provider model lists", "models"),
}
if FULL:
    FEATURES.update(
        {
            "planner": ("Calendar & planning", "chat"),
            "nutrition": ("Nutrition & meal plans", "chat"),
            "workouts": ("Workouts", "chat"),
            "journal": ("Journal", "chat"),
        }
    )

_ROLES = ("Scout", "News", "Sentiment", "Charts", "Skeptic", "Chief")
_REVIEW = "Cloud approval changed or expired. Review this request again."


def key_value(key):
    if (
        not isinstance(key, str)
        or not 1 <= len(key) <= 2048
        or not key.isascii()
        or not key.isprintable()
        or " " in key
    ):
        raise ValueError("Please check the API key.")
    return key


@dataclass(frozen=True)
class Grant:
    provider: str
    feature: str
    mode: str
    model: str
    effort: str
    voice: str
    role: str
    prefix_length: int
    digest: bytes
    expires: float


class CloudReviews:
    """Called under the workspace lock. Never store prompt text or API keys here."""

    def __init__(self):
        self.blocked = set()
        self._grants = {}

    def features(self):
        return [
            {"id": name, "label": label, "blocked": name in self.blocked}
            for name, (label, _) in FEATURES.items()
        ]

    def require(self, feature, mode):
        if not isinstance(feature, str) or feature not in FEATURES or FEATURES[feature][1] != mode:
            raise ValueError("Choose a supported cloud feature.")
        label = FEATURES[feature][0]
        if feature in self.blocked:
            raise ValueError(f"Cloud access for {label} is blocked in Privacy & keys.")
        return label

    def change(self, fields):
        if set(fields) != {"feature", "allow", "confirm"} or fields["confirm"] is not True:
            raise ValueError("Confirm the feature permission.")
        feature = field(fields, "feature")
        if feature not in FEATURES:
            raise ValueError("Choose a supported cloud feature.")
        if flag(fields, "allow"):
            self.blocked.discard(feature)
        else:
            self.blocked.add(feature)
            self.invalidate(feature=feature)
        return FEATURES[feature][0]

    def invalidate(self, *, feature=None, provider=None):
        for token, grant in list(self._grants.items()):
            if (feature is None or feature == grant.feature) and (
                provider is None or provider == grant.provider
            ):
                del self._grants[token]

    def prune(self):
        now = time.monotonic()
        self._grants = {k: g for k, g in self._grants.items() if g.expires > now}

    def approve(self, data, providers, keys):
        """Approve a literal prompt or one explicitly bounded Market desk round.

        A round runs once in a fixed role order. Future prices and earlier model
        opinions do not yet exist, so that separate option binds recipients and
        settings, never a reusable exemption to an entire feature.
        """
        if (
            set(data) != {"feature", "recipients", "round", "confirm"}
            or data["confirm"] is not True
        ):
            raise ValueError("Confirm the cloud recipients first.")
        feature = field(data, "feature")
        recipients = data["recipients"]
        batch = flag(data, "round")
        if (
            (batch and feature != "market")
            or not isinstance(recipients, list)
            or not 1 <= len(recipients) <= (6 if batch else 1)
        ):
            raise ValueError("Review the cloud recipients first.")
        self.prune()
        if len(self._grants) + len(recipients) > 64:
            raise ValueError("Too many pending approvals. Wait or clear this session.")
        expires = time.monotonic() + (1800 if batch else 600)
        grants = {}
        previous_role = -1
        for row in recipients:
            required = {"provider", "mode", "model", "effort", "voice"}
            required.update(("role", "prefix") if batch else ("prompt",))
            if not isinstance(row, dict) or set(row) != required:
                raise ValueError("Review the cloud model and settings.")
            mode = field(row, "mode")
            self.require(feature, mode)
            provider = field(row, "provider")
            model = field(row, "model")
            if provider not in CLOUD_HOSTS or provider not in keys:
                raise ValueError("Connect a cloud API key first.")
            info = providers[provider]
            if model not in info["modes"].get(mode, ()):
                raise ValueError("Choose a listed cloud model.")
            effort, voice = row["effort"], row["voice"]
            if effort != "default" and (
                mode != "chat" or effort not in info.get("effort", {}).get(model, ())
            ):
                raise ValueError("Review the selected reasoning effort.")
            if (mode == "speech" and voice not in info["voices"]) or (
                mode != "speech" and voice != ""
            ):
                raise ValueError("Review the selected voice.")
            role, prefix_length = "", 0
            if batch:
                role = field(row, "role")
                if role not in _ROLES or _ROLES.index(role) <= previous_role:
                    raise ValueError("Review each market role in order once.")
                previous_role = _ROLES.index(role)
                prompt = field(row, "prefix", 10000)
                if f"You are the {role} on a market research team.\n" not in prompt:
                    raise ValueError("Review the role and research question.")
                prefix_length = len(prompt)
            else:
                prompt = field(row, "prompt", 4000 if mode in ("video", "speech") else 32768)
            digest = hashlib.sha256(prompt.encode()).digest()
            grants[secrets.token_urlsafe(24)] = Grant(
                provider, feature, mode, model, effort, voice, role, prefix_length, digest, expires
            )
        self._grants.update(grants)
        return {"approvals": list(grants)}

    def release(self, fields):
        ids = fields.get("approvals")
        if (
            set(fields) != {"approvals"}
            or not isinstance(ids, list)
            or len(ids) > 64
            or not all(isinstance(key, str) for key in ids)
        ):
            raise ValueError("Choose the approvals to release.")
        for key in ids:
            self._grants.pop(key, None)
        return {}

    def consume(self, data, request):
        feature = data.get("feature")
        label = self.require(feature, request["mode"])
        token = data.get("approval")
        grant = self._grants.pop(token, None) if isinstance(token, str) else None
        options = request["options"]
        if (
            not grant
            or grant.expires <= time.monotonic()
            or grant.feature != feature
            or grant.mode != request["mode"]
            or grant.provider != request["provider"]
            or grant.model != request["model"]
            or grant.effort != options.get("effort", "default")
            or grant.voice != options.get("voice", "")
            or grant.role != data.get("role", "")
        ):
            raise ValueError(_REVIEW)
        prompt = request["prompt"]
        if grant.role:
            # Only the live evidence and inter-role responses are still unknown.
            if not prompt.startswith("\n\n", grant.prefix_length):
                raise ValueError(_REVIEW)
            prompt = prompt[: grant.prefix_length]
        if grant.digest != hashlib.sha256(prompt.encode()).digest():
            raise ValueError(_REVIEW)
        return label

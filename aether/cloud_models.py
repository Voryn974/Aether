"""Cloud chat model IDs, opt-in discovery and reasoning effort.

An ID can select a model, never an endpoint. New model versions do not need a
desktop update. The provider ultimately determines availability for each key.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from .genio import MIB, Call, GenerationError

_LIST_PATHS = {
    "openai": "/v1/models",
    "anthropic": "/v1/models?limit=1000",
    "gemini": "/v1beta/models?pageSize=1000",
}
_ID_PREFIXES = {
    "openai": r"(?:gpt-[a-z0-9]+|o[1-9][0-9]*)",
    "anthropic": r"claude-[a-z0-9]+",
    "gemini": r"gemini-[a-z0-9]+",
}
# Listing APIs may also include speech, images, realtime sessions or tool-only
# models. Their specialized routes have separate validation in generation.py.
_NON_CHAT = re.compile(
    r"(?:^|[.-])(?:image|images|imagen|nano-banana|omni|video|audio|speech|tts|transcribe|"
    r"transcription|translate|realtime|live|embedding|embeddings|moderation|"
    r"deep-research|computer-use|search|instruct)(?:[.-]|$)"
)


def _is_chat_id(provider: str, model: str) -> bool:
    if not isinstance(provider, str) or not isinstance(model, str) or len(model) > 128:
        return False
    prefix = _ID_PREFIXES.get(provider)
    return (
        prefix is not None
        and re.fullmatch(prefix + r"(?:[.-][a-z0-9]+)*", model) is not None
        and not _NON_CHAT.search(model)
    )


def validate_chat_model(provider: str, model: str) -> None:
    """Apply identical syntax checks to provider listings and manual IDs."""
    if not _is_chat_id(provider, model):
        raise GenerationError("Enter a valid chat model ID for this provider.")


def _listed_model(provider: str, entry: dict) -> str | None:
    if provider == "gemini":
        methods = entry.get("supportedGenerationMethods")
        name = entry.get("name")
        if (
            isinstance(methods, list)
            and "generateContent" in methods
            and isinstance(name, str)
            and name.startswith("models/")
        ):
            return name.removeprefix("models/")
        return None
    if provider == "anthropic" and entry.get("lifecycle") == "retired":
        return None
    if provider == "openai" and entry.get("owned_by", "openai") not in (
        "openai",
        "system",
        "openai-internal",
        "openai-public",
    ):
        return None
    return entry.get("id")


def cloud_models(
    provider: str, api_key: str, cancelled: Callable[[], bool] = lambda: False
) -> list[str]:
    """Fetch one bounded page after consent, preserving the provider's order."""
    if not isinstance(provider, str) or provider not in _LIST_PATHS:
        raise GenerationError("Select a cloud chat provider.")
    call = Call(provider, api_key, cancelled=cancelled)
    page = call.send(_LIST_PATHS[provider], timeout=15, limit=4 * MIB)
    field = "models" if provider == "gemini" else "data"
    entries = page.get(field) if isinstance(page, dict) else None
    if not isinstance(entries, list):
        raise GenerationError("Could not read this provider's model list.")
    models: dict[str, None] = {}
    for entry in entries:
        call.check()
        if not isinstance(entry, dict):
            continue
        model = _listed_model(provider, entry)
        if model and _is_chat_id(provider, model):
            models[model] = None
            if len(models) == 512:
                break
    call.check()
    return list(models)


def effort_levels(provider: str, model: str) -> list[str]:
    """Candidate slider levels. Default always omits all tuning parameters."""
    if not _is_chat_id(provider, model):
        return []
    if provider == "openai":
        if re.match(r"gpt-[1-4](?:[.-]|o|$)|o1-(?:mini|preview)", model) or "-chat-" in model:
            return []
        if re.match(r"gpt-5-pro(?:-|$)", model):
            return ["high"]
        if re.match(r"gpt-5\.(?:2|4)-pro(?:-|$)", model):
            return ["medium", "high"]
    elif provider == "anthropic":
        if re.match(r"claude-(?:[1-3](?:[.-]|$)|instant|(?:opus|sonnet|haiku)-[1-3]-)", model):
            return []
        if re.match(r"claude-(?:opus|sonnet|haiku)-4(?:-|$)", model) and not (
            re.match(r"claude-(?:opus|sonnet)-4-(?:[6-9]|[1-9][0-9])(?:-|$)", model)
            or model.startswith("claude-opus-4-5")
        ):
            return []
    else:
        if re.match(r"gemini-[12](?:[.-]|$)", model):
            return []
        if model.startswith("gemini-3-pro-preview"):
            return ["low", "high"]
    return ["low", "medium", "high"]


def effort_options(provider: str, model: str, effort: str) -> dict:
    """Build only allowed fields from the level, never forward arbitrary options."""
    if effort == "default":
        return {}
    if effort not in effort_levels(provider, model):
        raise GenerationError("Choose Default or a supported effort level for this chat model.")
    if provider == "openai":
        return {"reasoning": {"effort": effort}}
    if provider == "anthropic":
        fields = {"output_config": {"effort": effort}}
        # Opus 4.5 accepts effort but predates adaptive thinking.
        if not model.startswith("claude-opus-4-5"):
            fields["thinking"] = {"type": "adaptive"}
        return fields
    return {"thinkingConfig": {"thinkingLevel": effort.upper()}}

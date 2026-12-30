"""Local and cloud text, image, video, audio and speech generation adapters.

The caller owns consent, key storage and job management. There is no automatic
fallback between providers. A cloud call never receives local history or graphs.
Its separate "earlier" field holds only messages the user approved for that call.
"""

from __future__ import annotations

import copy
import io
import re
import wave

from . import chat_limits, speech
from .cloud_models import cloud_models as cloud_models
from .cloud_models import effort_levels as effort_levels
from .cloud_models import effort_options, validate_chat_model
from .edition import FULL
from .genio import (
    CLOUD_HOSTS,
    MIB,
    Call,
    GenerationError,
    GenerationInputError,
    decode_base64,
    media,
)

_PROVIDERS = {
    "ollama": ("Ollama", {"chat": []}, []),
    "llama": ("llama.cpp", {"chat": ["aether-local"]}, []),
    "lmstudio": ("LM Studio", {"chat": []}, []),
    "comfy": ("ComfyUI", {"image": [], "audio": ["workflow"], "video": ["workflow"]}, []),
    "system": ("Local speech", {"speech": [speech.MODEL]}, speech.VOICES),
    "openai": (
        "OpenAI",
        {
            "chat": ["gpt-5-mini", "gpt-5.4-mini"],
            "image": ["gpt-image-2.6-flare", "gpt-image-2.6-sunburst"],
            "speech": ["gpt-audio-1.5"],
        },
        ["alloy", "ash", "ballad", "coral", "echo", "sage", "shimmer", "verse"],
    ),
    "anthropic": (
        "Claude",
        {"chat": ["claude-haiku-4-5", "claude-sonnet-4-6", "claude-sonnet-5-6"]},
        [],
    ),
    "gemini": (
        "Gemini",
        {
            "chat": ["gemini-3.5-flash-lite", "gemini-3.8-flash"],
            "image": ["gemini-3.1-flash-image", "gemini-3-pro-image"],
            "video": ["gemini-omni-1.2-flash"],
            "speech": ["gemini-3.8-flash-tts"],
        },
        ["Kore", "Puck", "Charon", "Aoede", "Zephyr", "Fenrir"],
    ),
}


def providers() -> list[dict]:
    """Static configuration. Empty model lists are supplied by discover()."""
    return [
        {
            "id": key,
            "name": name,
            "local": key not in CLOUD_HOSTS,
            "modes": copy.deepcopy(modes),
            "voices": list(voices),
        }
        for key, (name, modes, voices) in _PROVIDERS.items()
    ]


def templates(inventory: list[dict] | None = None) -> dict:
    from . import comfy

    return comfy.templates(inventory)


def comfy_components(image_index=None, selection=None, *, comfy_desktop=False) -> dict:
    """Only called when the user asks to scan the local ComfyUI library."""
    from . import comfy

    try:
        return comfy.components(Call("comfy", comfy_desktop=comfy_desktop), image_index, selection)
    except GenerationError:
        raise
    except (KeyError, ValueError, AttributeError, TypeError, IndexError, RecursionError):
        raise GenerationError("Could not read the ComfyUI image components.") from None


def _local_id(name) -> bool:
    return (
        isinstance(name, str)
        and len(name) <= 180
        and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._+@:/-]*", name) is not None
        and not any(x in name.lower() for x in ("cloud", "remote", "..", "//"))
    )


def _remote(meta: dict) -> bool:
    return any(
        meta.get(k)
        for k in ("cloud", "is_cloud", "remote", "remote_host", "remote_model", "is_remote")
    )


def _ollama_local(entry: dict) -> bool:
    details = entry.get("details") or {}
    return (
        not _remote(entry)
        and not _remote(details)
        and details.get("format") in {"gguf", "safetensors"}
        and all(_local_id(entry[k]) for k in ("name", "model") if entry.get(k))
    )


def _list_chat(call: Call) -> list[str]:
    if call.provider == "ollama":
        # Cloud aliases can look like installed names. Require materialized weights.
        return [
            m["name"]
            for m in call.send("/api/tags", timeout=4)["models"]
            if _local_id(m.get("name"))
            and _ollama_local(m)
            and isinstance(m.get("size"), int)
            and m["size"] >= MIB
        ]
    # Limit LM Studio to already-loaded local instances; do not trigger JIT loading.
    return [
        instance["id"]
        for m in call.send("/api/v1/models", timeout=4)["models"]
        if m.get("type") == "llm" and not _remote(m)
        for instance in m.get("loaded_instances", [])
        if _local_id(instance.get("id")) and not _remote(instance)
    ]


def discover(provider: str, *, comfy_desktop=False) -> list[str]:
    """Only enumerate local services after an explicit user action."""
    if not isinstance(provider, str) or provider not in _PROVIDERS or provider in CLOUD_HOSTS:
        raise GenerationError("Model discovery is available for local providers only.")
    call = Call(provider, comfy_desktop=comfy_desktop)
    try:
        if provider == "llama":
            # The app checks whether its private runtime is running separately.
            return ["aether-local"]
        if provider == "system":
            return [speech.MODEL] if speech.executable() else []
        if provider == "comfy":
            from . import comfy

            models = comfy.checkpoints(call)
        else:
            models = _list_chat(call)
        return sorted(set(models))[:512]
    except GenerationError:
        raise
    except (KeyError, ValueError, AttributeError, TypeError, IndexError, RecursionError):
        raise GenerationError("Could not read the local model list.") from None


def _text(value: str, response: dict | None = None, *, truncated=False) -> dict:
    if truncated and isinstance(value, str) and not value.strip():
        # Reasoning can use the whole allowance before any visible answer.
        raise GenerationError(
            "The model reached its length limit before writing an answer. "
            "Try a simpler prompt. For a cloud model, you can also lower the reasoning effort."
        )
    if not isinstance(value, str) or not value.strip() or len(value) > 524288:
        raise GenerationError("No usable text was returned. Try a shorter or different prompt.")
    # Never return the provider envelope or header information to the view.
    result = {"text": value}
    if truncated:
        result["truncated"] = True
    data = response or {}
    usage = data.get("usage") or data.get("usageMetadata")
    if isinstance(usage, dict):
        count_in = usage.get(
            "input_tokens", usage.get("prompt_tokens", usage.get("promptTokenCount"))
        )
        count_out = usage.get(
            "output_tokens", usage.get("completion_tokens", usage.get("candidatesTokenCount"))
        )
        if type(count_in) is int and type(usage.get("totalTokenCount")) is int:
            count_out = usage["totalTokenCount"] - count_in
        if all(type(n) is int and 0 <= n <= 100000000 for n in (count_in, count_out)):
            result["usage"] = {"input": count_in, "output": count_out}
    return result


def _local_chat(
    call: Call, model: str, prompt: str, history: list, *, structured=False, limits=None
) -> dict:
    if not _local_id(model):
        raise GenerationError("Select a locally installed model.")
    messages = []
    size = 0
    if not isinstance(history, list) or len(history) > 128:
        raise GenerationError("Invalid or oversized history. Start a new chat.")
    for item in history:
        if (
            not isinstance(item, dict)
            or item.get("role") not in ("user", "assistant")
            or not isinstance(item.get("content"), str)
        ):
            raise GenerationError("Only user and assistant text is accepted in local history.")
        size += len(item["content"])
        if size > 131072:
            raise GenerationError("History is too long. Start a new chat.")
        messages.append({"role": item["role"], "content": item["content"]})
    messages.append({"role": "user", "content": prompt})
    if call.provider in {"lmstudio", "ollama"} and model not in _list_chat(call):
        raise GenerationError("Model is not available locally. Load it and refresh the model list.")
    payload = {"model": model, "messages": messages, "stream": True}
    if call.provider == "ollama":
        payload["options"] = {"num_predict": 2048}
        if structured:
            payload["format"] = "json"
            payload["options"]["temperature"] = 0.1
        details = call.send("/api/show", {"model": model}, timeout=8)
        if not _ollama_local(details) or not details.get("model_info", {}).get(
            "general.architecture"
        ):
            raise GenerationError("Cannot confirm local Ollama weights. Cloud aliases are blocked.")
        result = call.send("/api/chat", payload, timeout=600)
        return _text(
            result["message"]["content"], result, truncated=result.get("done_reason") == "length"
        )
    if call.provider == "llama":
        payload["stream_options"] = {"include_usage": True}
        if structured:
            payload["response_format"] = {"type": "json_object"}
            if FULL and structured == "meal":
                # Only a built-in schema, never a user- or model-supplied grammar.
                from .meal_schema import meal_schema

                payload["response_format"]["schema"] = meal_schema()
            payload["temperature"] = 0.1
    payload["max_tokens"] = 2048
    timeout = 600
    if call.provider == "llama":
        limits = limits or chat_limits.DEFAULT
        payload["max_tokens"] = max(limits["answer"], 850 if structured else 0)
        # Longer contexts and answers take proportionally longer on a CPU.
        timeout = min(3600, timeout * limits["context"] // chat_limits.CONTEXT)
    result = call.send("/v1/chat/completions", payload, timeout=timeout)
    choice = result["choices"][0]
    return _text(
        choice["message"]["content"], result, truncated=choice.get("finish_reason") == "length"
    )


def _openai(
    call: Call, mode: str, model: str, prompt: str, voice: str, effort: dict, earlier: list
) -> dict:
    if mode == "chat":
        response = call.send(
            "/v1/responses",
            {
                "model": model,
                "input": [*earlier, {"role": "user", "content": prompt}] if earlier else prompt,
                "store": False,
                "max_output_tokens": 4096,
                **effort,
            },
        )
        # A content filter also leaves a response incomplete. That is not a length limit.
        details = response.get("incomplete_details") or {}
        return _text(
            "\n".join(
                part["text"]
                for item in response["output"]
                if item.get("type") == "message"
                for part in item.get("content", [])
                if part.get("type") == "output_text"
            ),
            response,
            truncated=details.get("reason") == "max_output_tokens",
        )
    if mode == "image":
        response = call.send(
            "/v1/images/generations",
            {
                "model": model,
                "prompt": prompt,
                "n": 1,
                "size": "1024x1024",
                "quality": "low",
                "output_format": "png",
            },
            limit=90 * MIB,
        )
        return media(decode_base64(response["data"][0]["b64_json"]), mode)
    response = call.send(
        "/v1/chat/completions",
        {
            "model": model,
            "store": False,
            "modalities": ["text", "audio"],
            "audio": {"voice": voice, "format": "wav"},
            "messages": [
                {
                    "role": "system",
                    "content": "Read the user's text aloud verbatim. Do not answer it.",
                },
                {"role": "user", "content": prompt},
            ],
        },
        limit=90 * MIB,
    )
    return media(decode_base64(response["choices"][0]["message"]["audio"]["data"]), mode)


def _anthropic(call: Call, model: str, prompt: str, effort: dict, earlier: list) -> dict:
    response = call.send(
        "/v1/messages",
        {
            "model": model,
            "max_tokens": 4096,
            "messages": [*earlier, {"role": "user", "content": prompt}],
            **effort,
        },
    )
    return _text(
        "\n".join(block["text"] for block in response["content"] if block.get("type") == "text"),
        response,
        truncated=response.get("stop_reason") in ("max_tokens", "model_context_window_exceeded"),
    )


def _pcm_to_wav(data: bytes) -> bytes:
    if not data or len(data) % 2:
        raise GenerationError("Invalid speech audio.")
    stream = io.BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        wav.writeframes(data)
    return stream.getvalue()


def _gemini_video(call: Call, model: str, prompt: str) -> dict:
    # Keep cost and retention settings fixed to the choices shown at confirmation.
    # A single synchronous request returns inline data. No job URLs or remote files.
    response = call.send(
        "/v1beta/interactions",
        {
            "model": model,
            "input": prompt,
            "store": False,
            "background": False,
            "response_format": {
                "type": "video",
                "duration": "3s",
                "resolution": "360p",
                "aspect_ratio": "16:9",
            },
        },
        timeout=600,
        limit=90 * MIB,
    )
    if response.get("status") == "completed":
        for step in response["steps"]:
            if step.get("type") != "model_output":
                continue
            for item in step["content"]:
                if item.get("type") == "video" and item.get("mime_type") == "video/mp4":
                    result = media(decode_base64(item.get("data")), "video")
                    if result["mime"] == "video/mp4":
                        return result
    raise GenerationError("Gemini did not provide an inline MP4. Check billing before retrying.")


def _gemini(
    call: Call, mode: str, model: str, prompt: str, voice: str, effort: dict, earlier: list
) -> dict:
    if mode == "video":
        return _gemini_video(call, model, prompt)
    config = {
        "chat": {"maxOutputTokens": 4096, **effort},
        "image": {"responseModalities": ["TEXT", "IMAGE"]},
        "speech": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
        },
    }[mode]
    response = call.send(
        f"/v1beta/models/{model}:generateContent",
        {
            "contents": [
                {
                    "role": "model" if item["role"] == "assistant" else "user",
                    "parts": [{"text": item["content"]}],
                }
                for item in (*earlier, {"role": "user", "content": prompt})
            ],
            "generationConfig": config,
        },
        limit=(4 if mode == "chat" else 90) * MIB,
    )
    candidate = response["candidates"][0]
    truncated = candidate.get("finishReason") == "MAX_TOKENS"
    # Gemini can omit the parts when reasoning uses the whole output allowance.
    if truncated:
        parts = (candidate.get("content") or {}).get("parts") or []
    else:
        parts = candidate["content"]["parts"]
    parts = [p for p in parts if not p.get("thought")]
    if mode == "chat":
        return _text(
            "\n".join(p["text"] for p in parts if "text" in p), response, truncated=truncated
        )
    for part in parts:
        inline = part.get("inlineData")
        if inline:
            data = decode_base64(inline["data"])
            mime = inline.get("mimeType", "").lower()
            if mode == "speech" and mime.startswith("audio/l16") and not data.startswith(b"RIFF"):
                if "rate=" in mime and "rate=24000" not in mime:
                    raise GenerationError("Unsupported speech sample rate.")
                data = _pcm_to_wav(data)
            return media(data, mode)
    raise GenerationError("The provider did not return media for this prompt.")


def generate(
    request: dict,
    api_key: str = "",
    progress=lambda fraction, message: None,
    cancelled=lambda: False,
    *,
    image_index=None,
    resolve_image=None,
) -> dict:
    """Perform one explicitly authorized request and return text or typed bytes."""
    if not isinstance(request, dict):
        raise GenerationError("Invalid generation request.")
    provider, mode = request.get("provider"), request.get("mode")
    if not isinstance(provider, str) or provider not in _PROVIDERS:
        raise GenerationError("Choose a generation provider.")
    name, modes, voices = _PROVIDERS[provider]
    if not isinstance(mode, str) or mode not in modes:
        raise GenerationError("This provider does not support that mode.")
    model, prompt, options = request.get("model"), request.get("prompt"), request.get("options", {})
    cloud_chat = provider in CLOUD_HOSTS and mode == "chat"
    if cloud_chat:
        validate_chat_model(provider, model)
    elif not isinstance(model, str) or (modes[mode] and model not in modes[mode]):
        raise GenerationError("Choose a supported model for this mode.")
    max_chars = 4000 if mode == "speech" or (provider == "gemini" and mode == "video") else 32768
    if (
        not isinstance(prompt, str)
        or not prompt.strip()
        or "\x00" in prompt
        or len(prompt) > max_chars
    ):
        raise GenerationError(f"Enter a prompt of 1–{max_chars:,} characters.")
    if not isinstance(options, dict):
        raise GenerationError("Invalid generation options.")
    level = options.get("effort", "default")
    if not cloud_chat and level != "default":
        raise GenerationError("Reasoning effort is available for cloud chat only.")
    effort = effort_options(provider, model, level) if cloud_chat else {}
    earlier = request.get("earlier", []) if cloud_chat else []
    voice = options.get("voice") or (voices[0] if voices else "")
    if mode == "speech" and voice not in voices:
        raise GenerationError("Choose a voice supported by this provider.")
    call = Call(
        provider, api_key, progress, cancelled, comfy_desktop=request.get("comfyDesktop", False)
    )
    call.check()
    progress(0.08, f"Preparing {name}…")
    try:
        if provider == "openai":
            result = _openai(call, mode, model, prompt, voice, effort, earlier)
        elif provider == "anthropic":
            result = _anthropic(call, model, prompt, effort, earlier)
        elif provider == "gemini":
            result = _gemini(call, mode, model, prompt, voice, effort, earlier)
        elif provider == "system":
            result = speech.synthesize(call, prompt, voice)
        elif provider == "comfy":
            from . import comfy

            result = comfy.generate(
                call,
                mode,
                model,
                prompt,
                options,
                image_index=image_index,
                resolve_image=resolve_image,
            )
        else:
            result = _local_chat(
                call,
                model,
                prompt,
                request.get("history", []),
                structured=request.get("structured", False),
                limits=request.get("limits"),
            )
        call.check()
        progress(1, "Complete")
        return result
    except GenerationInputError:
        if effort:
            raise GenerationError(
                "Provider rejected this request. The model may not support this effort. "
                "Choose Default or check your inputs. No automatic retry was made."
            ) from None
        raise
    except GenerationError:
        raise
    except (
        KeyError,
        ValueError,
        AttributeError,
        TypeError,
        IndexError,
        RecursionError,
        OverflowError,
    ):
        raise GenerationError(
            "Unexpected response. Check the model, inputs and service version."
        ) from None

"""Constrained ComfyUI API workflows for local media generation.

This is intentionally not a general graph runner. Build a fresh graph from
known node schemas, using typed edges and schema-specific data only.
"""

from __future__ import annotations

import re
import secrets
import time
from urllib.parse import urlencode

from .genio import MEDIA_LIMIT, Call, GenerationError, media


def _node(kind: str, **inputs) -> dict:
    return {"class_type": kind, "inputs": inputs}


def _base(checkpoint, encoder=None):
    graph = {
        "1": _node("CheckpointLoaderSimple", ckpt_name=checkpoint),
        "2": _node("CLIPTextEncode", text="{{prompt}}", clip=["1", 1]),
        "3": _node("CLIPTextEncode", text="{{negative}}", clip=["1", 1]),
        "5": _node(
            "KSampler",
            model=["1", 0],
            positive=["2", 0],
            negative=["3", 0],
            latent_image=["4", 0],
            seed="{{seed}}",
            steps="{{steps}}",
            cfg="{{cfg}}",
            sampler_name="euler",
            scheduler="normal",
            denoise=1,
        ),
        "6": _node("VAEDecode", samples=["5", 0], vae=["1", 2]),
    }
    if encoder:
        graph["8"] = encoder
        for clip in ("2", "3"):
            graph[clip]["inputs"]["clip"] = ["8", 0]
    return graph


def templates(inventory: list[dict] | None = None) -> dict:
    """Use the installed names of known model files, never a guessed local path."""
    installed = {
        (item["repo"], item["file"]): item["local_name"]
        for item in (inventory or [])
        if _weights(item.get("local_name"))
    }

    def wan(component, file):
        return installed.get(("Comfy-Org/Wan-2.1", f"split_files/{component}/{file}"), file)

    still = _base("{{model}}")
    still["4"] = _node("EmptyLatentImage", width="{{width}}", height="{{height}}", batch_size=1)
    still["7"] = _node("SaveImage", images=["6", 0], filename_prefix="aether")

    checkpoint = "stable-audio-open-1.0.safetensors"
    sound = _base(
        installed.get(("Comfy-Org/stable-audio-open-1.0", checkpoint), checkpoint),
        _node(
            "CLIPLoader",
            type="stable_audio",
            clip_name=installed.get(
                ("google-t5/t5-base", "model.safetensors"), "t5-base.safetensors"
            ),
        ),
    )
    sound["4"] = _node("EmptyLatentAudio", seconds=6, batch_size=1)
    sound["5"]["inputs"].update(
        steps=30, cfg=4.5, sampler_name="dpmpp_2m_sde", scheduler="exponential"
    )
    sound["6"]["class_type"] = "VAEDecodeAudio"
    sound["7"] = _node("SaveAudio", audio=["6", 0], filename_prefix="aether")

    film = _base(
        None,
        _node(
            "CLIPLoader",
            type="wan",
            clip_name=wan("text_encoders", "umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
        ),
    )
    film["1"] = _node(
        "UNETLoader",
        unet_name=wan("diffusion_models", "wan2.1_t2v_1.3B_fp16.safetensors"),
        weight_dtype="default",
    )
    film["4"] = _node("EmptyHunyuanLatentVideo", width=448, height=256, length=17, batch_size=1)
    film["5"]["inputs"].update(model=["10", 0], steps=24, cfg=5, scheduler="simple")
    film["6"]["inputs"]["vae"] = ["9", 0]
    film["7"] = _node(
        "SaveAnimatedWEBP",
        images=["6", 0],
        filename_prefix="aether",
        fps=8,
        quality=90,
        lossless=False,
        method="default",
    )
    film["9"] = _node("VAELoader", vae_name=wan("vae", "wan_2.1_vae.safetensors"))
    film["10"] = _node("ModelSamplingSD3", model=["1", 0], shift=8)
    return {
        "image": {
            "workflow": still,
            "help": "Select a full SD 1.5 or SDXL Safetensors checkpoint.",
        },
        "audio": {
            "workflow": sound,
            "help": (
                "Six-second FLAC. Match ckpt_name and clip_name to your installed Stable Audio Open 1.0 "
                "checkpoint and T5 Base text encoder."
            ),
        },
        "video": {
            "workflow": film,
            "help": (
                "17-frame animated WebP. Match unet_name, clip_name and vae_name to your installed "
                "Wan 2.1 T2V 1.3B, UMT5 XXL and Wan 2.1 VAE."
            ),
        },
    }


def _weights(name) -> bool:
    return (
        isinstance(name, str)
        and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.+ ()-]{0,180}\.safetensors", name) is not None
        and ".." not in name
        and not re.match(r"(?i)(?:con|prn|aux|nul|com[0-9]|lpt[0-9]) *\.", name)
    )


def _files(call: Call, kind: str, field: str) -> list[str]:
    info = call.send("/object_info/" + kind, timeout=6)[kind]
    if info.get("python_module", "nodes") != "nodes":
        raise GenerationError(
            "A custom loader is replacing a built-in node. Use a clean ComfyUI installation."
        )
    control = info["input"]["required"][field]
    if control[0] == "COMBO":
        candidates = control[1]["options"]
    else:
        candidates = control[0]
    if not isinstance(candidates, list):
        raise GenerationError("Could not list local Safetensors files.")
    return [item for item in candidates if _weights(item)]


def checkpoints(call: Call) -> list[str]:
    return _files(call, "CheckpointLoaderSimple", "ckpt_name")


def _integer(value, low, high, divisor=1):
    return type(value) is int and low <= value <= high and value % divisor == 0


def _number(value, low, high):
    return type(value) in (int, float) and low <= value <= high


def _options(model, prompt, options):
    seed = options.get("seed", -1)
    values = {
        "prompt": prompt,
        "model": model,
        "negative": options.get("negative", ""),
        "width": options.get("width", 512),
        "height": options.get("height", 512),
        "steps": options.get("steps", 24),
        "cfg": options.get("cfg", 7),
        "seed": seed,
    }
    if not _integer(seed, -1, 4294967295):
        raise GenerationError("Seed must be -1 (random) or an integer from 0 to 4294967295.")
    if seed == -1:
        values["seed"] = secrets.randbits(32)
    if not all(_integer(values[k], 256, 1536, 8) for k in ("width", "height")):
        raise GenerationError("Use dimensions between 256 and 1536 in multiples of 8.")
    if not _integer(values["steps"], 1, 100) or not _number(values["cfg"], 0, 30):
        raise GenerationError("Choose 1–100 steps and a guidance scale from 0 to 30.")
    if not isinstance(values["negative"], str) or len(values["negative"]) > 4096:
        raise GenerationError("Use a negative prompt of up to 4096 characters.")
    return values


# Class and output slot restrictions are intentionally narrower than permissive
# ComfyUI type coercion. Each edge points to an earlier stage, precluding cycles.
_MODE_LATENT = {
    "image": "EmptyLatentImage",
    "audio": "EmptyLatentAudio",
    "video": "EmptyHunyuanLatentVideo",
}
_OUTPUTS = {
    "image": ("SaveImage",),
    "audio": ("SaveAudio", "SaveAudioAdvanced"),
    "video": ("SaveAnimatedWEBP", "SaveVideo"),
}
_FILES = {
    "CLIPLoader": "clip_name",
    "CheckpointLoaderSimple": "ckpt_name",
    "VAELoader": "vae_name",
    "UNETLoader": "unet_name",
}


def _schema(mode):
    def choices(*values):
        return lambda x: isinstance(x, str) and x in values

    def dimension(n):
        return _integer(n, 256, 1536, 16 if mode == "video" else 8)

    def text(x):
        # Guard against model-file references interpreted by CLIP encoders.
        return (
            isinstance(x, str)
            and len(x) <= 32768
            and "\x00" not in x
            and not re.search(r"(?i)\b(?:embedding|lora)\s*:", x)
        )

    def prefix(x):
        return isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", x)

    def batch(n):
        return _integer(n, 1, 1)

    latent = _MODE_LATENT[mode]
    decode = "VAEDecodeAudio" if mode == "audio" else "VAEDecode"
    schema = {
        "CheckpointLoaderSimple": {"ckpt_name": _weights},
        "CLIPLoader": {
            "clip_name": _weights,
            "type": choices("stable_diffusion", "stable_audio", "wan"),
            "device?": choices("default", "cpu"),
        },
        "VAELoader": {"vae_name": _weights},
        "UNETLoader": {
            "unet_name": _weights,
            "weight_dtype": choices("default", "fp8_e4m3fn", "fp8_e5m2"),
        },
        "ModelSamplingSD3": {
            "model": {"UNETLoader": 0, "CheckpointLoaderSimple": 0},
            "shift": lambda x: _number(x, 0, 30),
        },
        "CLIPTextEncode": {"clip": {"CLIPLoader": 0, "CheckpointLoaderSimple": 1}, "text": text},
        "KSampler": {
            "model": {"CheckpointLoaderSimple": 0, "UNETLoader": 0, "ModelSamplingSD3": 0},
            "positive": {"CLIPTextEncode": 0},
            "negative": {"CLIPTextEncode": 0},
            "latent_image": {latent: 0},
            "seed": lambda n: _integer(n, 0, 4294967295),
            "steps": lambda n: _integer(n, 1, 100),
            "cfg": lambda x: _number(x, 0, 30),
            "sampler_name": choices(
                "euler",
                "euler_ancestral",
                "dpmpp_2m",
                "dpmpp_2m_sde",
                "dpmpp_sde",
                "heun",
                "ddim",
                "lms",
                "uni_pc",
            ),
            "scheduler": choices(
                "normal", "karras", "exponential", "simple", "sgm_uniform", "ddim_uniform", "beta"
            ),
            "denoise": lambda x: _number(x, 0, 1),
        },
        decode: {"samples": {"KSampler": 0}, "vae": {"CheckpointLoaderSimple": 2, "VAELoader": 0}},
    }
    if mode == "image":
        schema.update(
            {
                latent: {"width": dimension, "height": dimension, "batch_size": batch},
                "SaveImage": {"images": {decode: 0}, "filename_prefix": prefix},
            }
        )
    elif mode == "audio":
        schema.update(
            {
                latent: {"seconds": lambda x: _number(x, 1, 47.6), "batch_size": batch},
                "SaveAudio": {"audio": {decode: 0}, "filename_prefix": prefix},
                "SaveAudioAdvanced": {
                    "audio": {decode: 0},
                    "filename_prefix": prefix,
                    "format": choices("flac", "wav"),
                },
            }
        )
    elif mode == "video":

        def fps(x):
            return _number(x, 1, 60)

        schema.update(
            {
                latent: {
                    "width": dimension,
                    "height": dimension,
                    "batch_size": batch,
                    "length": lambda n: _integer(n, 5, 81) and n % 4 == 1,
                },
                "SaveAnimatedWEBP": {
                    "images": {decode: 0},
                    "filename_prefix": prefix,
                    "fps": fps,
                    "lossless": lambda x: type(x) is bool,
                    "quality": lambda n: _integer(n, 0, 100),
                    "method": choices("default", "fastest", "slowest"),
                },
                "CreateVideo": {"images": {decode: 0}, "fps": fps},
                "SaveVideo": {
                    "video": {"CreateVideo": 0},
                    "filename_prefix": prefix,
                    "format": choices("auto", "mp4", "webm"),
                    "codec": choices("auto", "h264", "av1"),
                },
            }
        )
    return schema


def _linked(value, allowed, graph):
    if type(value) is not list or len(value) != 2:
        return False
    key, slot = value
    if not isinstance(key, str) or not isinstance(graph.get(key), dict) or type(slot) is not int:
        return False
    kind = graph[key].get("class_type")
    return isinstance(kind, str) and allowed.get(kind) == slot


def _fill(key, value, values):
    if isinstance(value, str) and ("{{" in value or "}}" in value):
        if key == "text":
            allowed = ("prompt", "negative")
        elif key == "ckpt_name":
            allowed = ("model",)
        elif key in ("width", "height", "steps", "cfg", "seed"):
            allowed = (key,)
        else:
            allowed = ()
        for field in allowed:
            if value == "{{" + field + "}}":
                return values[field]
        raise GenerationError("Workflow placeholders must fill a whole matching input.")
    return value


def validate(mode, model, prompt, options):
    values = _options(model, prompt, options)
    raw = options.get("workflow")
    if raw is None and mode == "image":
        raw = templates()["image"]["workflow"]
    if not isinstance(raw, dict) or not 1 <= len(raw) <= 20:
        raise GenerationError("Use a supported ComfyUI API workflow with up to 20 nodes.")
    schema = _schema(mode)
    graph, outputs, positive, sampler = {}, [], [], []
    prefix = "aether_" + secrets.token_hex(12)
    for key, node in raw.items():
        if (
            not isinstance(key, str)
            or not re.fullmatch("[0-9]{1,8}", key)
            or not isinstance(node, dict)
            or node.keys() - {"class_type", "inputs", "_meta"}
        ):
            raise GenerationError("Expected a ComfyUI API graph with numeric node IDs.")
        kind, inputs = node.get("class_type"), node.get("inputs")
        if not isinstance(kind, str) or kind not in schema or not isinstance(inputs, dict):
            raise GenerationError(
                "Unsupported node. Use the built-in workflow template for this mode."
            )
        required = {k for k in schema[kind] if not k.endswith("?")}
        allowed = {k.rstrip("?"): rule for k, rule in schema[kind].items()}
        if not required <= inputs.keys() <= allowed.keys():
            raise GenerationError(f"Unexpected or missing inputs on {kind}.")
        clean = {}
        for field, raw_value in inputs.items():
            value = _fill(field, raw_value, values)
            rule = allowed[field]
            if not (_linked(value, rule, raw) if isinstance(rule, dict) else rule(value)):
                if field in _FILES.values():
                    raise GenerationError("Use a local .safetensors filename without folders.")
                raise GenerationError(f"Unsupported {kind} input ({field}).")
            clean[field] = prefix if field == "filename_prefix" else value
        if kind in _OUTPUTS[mode]:
            outputs.append(key)
        if kind == "KSampler":
            sampler.append(clean["positive"][0])
        if kind == "CLIPTextEncode" and inputs["text"] == "{{prompt}}":
            positive.append(key)
        if (
            kind == "EmptyHunyuanLatentVideo"
            and clean["width"] * clean["height"] * clean["length"] > 36_000_000
        ):
            raise GenerationError("Reduce the video dimensions or frame count.")
        graph[key] = _node(kind, **clean)
    if len(outputs) != 1 or len(sampler) != 1 or sampler != positive:
        raise GenerationError(
            "Use one output, one KSampler and {{prompt}} as the positive CLIP text."
        )
    seen = set()

    def walk(node_id):
        if node_id not in seen:
            seen.add(node_id)
            for value in graph[node_id]["inputs"].values():
                if isinstance(value, list):
                    walk(value[0])

    walk(outputs[0])
    if seen != graph.keys():
        raise GenerationError("Remove disconnected workflow nodes.")
    return graph, outputs[0], prefix


def _output(call, output, mode, prefix):
    for field in ("images", "videos", "audio", "gifs"):
        if not output.get(field):
            continue
        record = output[field][0]
        name = record.get("filename")
        if (
            record.get("type") != "output"
            or record.get("subfolder", "") != ""
            or not isinstance(name, str)
            or not re.fullmatch(prefix + r"_[0-9_]{1,30}\.(png|webp|flac|wav|mp3|mp4|webm)", name)
        ):
            raise GenerationError("ComfyUI returned an unexpected output path.")
        query = urlencode({"filename": name, "type": "output", "subfolder": ""})
        return media(call.send("/view?" + query, binary=True, limit=MEDIA_LIMIT, timeout=30), mode)
    raise GenerationError("No supported media in the ComfyUI output.")


def generate(call: Call, mode: str, model: str, prompt: str, options: dict) -> dict:
    graph, output_id, prefix = validate(mode, model, prompt, options)
    for node in graph.values():
        kind = node["class_type"]
        if kind in _FILES:
            field = _FILES[kind]
            if node["inputs"][field] not in _files(call, kind, field):
                raise GenerationError(
                    f"Check the installed {field} filename in ComfyUI and the workflow."
                )
    call.progress(0.15, "Sending workflow to ComfyUI…")
    result = call.send("/prompt", {"prompt": graph}, timeout=20)
    identifier = result.get("prompt_id")
    if not isinstance(identifier, str) or not re.fullmatch("[A-Za-z0-9_-]{1,80}", identifier):
        raise GenerationError("ComfyUI did not accept this workflow.")
    started = time.monotonic()
    call.progress(0.22, "Waiting for ComfyUI…")
    while time.monotonic() - started < 1800:
        call.check()
        history = call.send("/history/" + identifier, timeout=8).get(identifier)
        if history:
            status = history.get("status", {})
            if status.get("status_str") == "error" or status.get("completed") is False:
                raise GenerationError(
                    "ComfyUI could not complete the workflow. Check model requirements and memory."
                )
            call.progress(0.9, "Reading local output…")
            return _output(call, history["outputs"][output_id], mode, prefix)
        # Poll only our submission. Never interrupt unrelated ComfyUI jobs.
        for _ in range(6):
            call.check()
            time.sleep(0.15)
    raise GenerationError("Stopped waiting after 30 minutes. Check the ComfyUI queue.")

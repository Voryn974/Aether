"""Constrained ComfyUI API workflows for local media generation.

This is intentionally not a general graph runner. Build a fresh graph from
known node schemas, using typed edges and schema-specific data only.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import time
import unicodedata
from urllib.parse import urlencode

from . import image_options
from .genio import MEDIA_LIMIT, Call, ComfyImage, GenerationError, media
from .model_files import weights_name as _weights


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
            "help": "Select a full SD 1.x, SD 2.x or SDXL Safetensors checkpoint.",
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


def _builtin_inputs(call: Call, kind: str) -> dict:
    info = call.send("/api/object_info/" + kind, timeout=6)[kind]
    module = {
        "EmptySD3LatentImage": "comfy_extras.nodes_sd3",
        "FluxGuidance": "comfy_extras.nodes_flux",
        "ModelSamplingAuraFlow": "comfy_extras.nodes_model_advanced",
        "ImageCompositeMasked": "comfy_extras.nodes_mask",
        "ImageToMask": "comfy_extras.nodes_mask",
        "UpscaleModelLoader": "comfy_extras.nodes_upscale_model",
        "ImageUpscaleWithModel": "comfy_extras.nodes_upscale_model",
        "ImageSharpen": "comfy_extras.nodes_post_processing",
        "ImageBlur": "comfy_extras.nodes_post_processing",
        "ImageBlend": "comfy_extras.nodes_post_processing",
        "Canny": "comfy_extras.nodes_canny",
    }.get(kind, "nodes")
    if info.get("python_module") != module or info.get("api_node"):
        raise GenerationError(
            "Could not confirm a built-in node. Use a clean, current ComfyUI installation."
        )
    return info["input"]


def _builtin(call: Call, kind: str) -> dict:
    return _builtin_inputs(call, kind)["required"]


def _choices(control) -> list:
    if control[0] == "COMBO":
        candidates = control[1]["options"]
    else:
        candidates = control[0]
    if not isinstance(candidates, list):
        raise GenerationError("Could not list the local ComfyUI options.")
    return candidates


def _files(call: Call, kind: str, field: str) -> list[str]:
    return [item for item in _choices(_builtin(call, kind)[field]) if _weights(item)]


def checkpoints(call: Call) -> list[str]:
    return _files(call, "CheckpointLoaderSimple", "ckpt_name")


def _component_names(call, category):
    kind, field = {
        "loras": ("LoraLoader", "lora_name"),
        "vae": ("VAELoader", "vae_name"),
        "controlnet": ("ControlNetLoader", "control_net_name"),
        "upscale_models": ("UpscaleModelLoader", "model_name"),
    }[category]
    names = sorted(set(_files(call, kind, field)), key=str.casefold)
    if len(names) > 1024:
        raise GenerationError("Limit each ComfyUI component list to 1,024 files.")
    return {hashlib.sha256(f"comfy/{category}/{name}".encode()).hexdigest(): name for name in names}


def _reported_family(call, category, name, local, *, flux_variant=""):
    """Only inspect metadata for a name returned by the built-in model loader."""
    from .image_family import from_metadata

    query = urlencode({"filename": name})
    try:
        data = call.send(f"/api/view_metadata/{category}?{query}", timeout=2, limit=512 * 1024)
    except GenerationError:
        # ComfyUI reports 404 for valid weights that have no metadata.
        call.check()
        if flux_variant:
            raise GenerationError(
                "Cannot confirm this FLUX.1 checkpoint in ComfyUI. Scan again."
            ) from None
        return local
    if flux_variant and data.get("modelspec.architecture") != f"Flux.1-{flux_variant}":
        raise GenerationError(
            "ComfyUI returned a different FLUX.1 variant. Check the model folders."
        )
    reported = from_metadata(data)
    if reported == "unknown":
        return local
    if local == "flux" and reported in ("flux1", "flux2"):
        return reported
    if reported == "flux" and local in ("flux1", "flux2"):
        return local
    if local not in ("unknown", reported):
        return "conflict"
    return reported


_ZIMAGE_LOADERS = {
    "diffusion_models": ("UNETLoader", "unet_name"),
    "text_encoders": ("CLIPLoader", "clip_name"),
    "vae": ("VAELoader", "vae_name"),
}


def _zimage_files(files):
    return (
        isinstance(files, dict)
        and files.keys() == _ZIMAGE_LOADERS.keys()
        and all(_weights(name) for name in files.values())
    )


def _zimage_entry(call, image_index, models, selected=None):
    """Do not probe extra loaders until the complete managed set is installed."""
    if image_index is None or selected in models:
        return None
    files = image_index(query_zimage=True)
    if not _zimage_files(files):
        return None
    model = files["diffusion_models"]
    if model in models or selected not in (None, model):
        return None
    try:
        for category, (kind, field) in _ZIMAGE_LOADERS.items():
            if files[category] not in _files(call, kind, field):
                return None
    except (GenerationError, KeyError, TypeError, IndexError):
        # Older servers may only support the regular checkpoint starter.
        call.check()
        return None
    return {
        "id": model,
        "label": model,
        "family": "zimage",
        "zImage": True,
        "files": [files[key] for key in _ZIMAGE_LOADERS],
    }


def components(call: Call, image_index=None, selection=None) -> dict:
    """Scan local loaders, or refresh a specific selection before review or submission."""
    if selection is not None:
        model, ids = selection
        if (
            not _weights(model)
            or not isinstance(ids, list)
            or not 1 <= len(ids) <= 3
            or not all(isinstance(uid, str) and re.fullmatch("[a-f0-9]{64}", uid) for uid in ids)
            or len(set(ids)) != len(ids)
        ):
            raise GenerationError("Select a checkpoint and up to three different LoRAs.")
    models = sorted(set(checkpoints(call)), key=str.casefold)
    adapters = _component_names(call, "loras")
    zimage = _zimage_entry(call, image_index, models, model if selection is not None else None)
    if selection is not None:
        if (model not in models and not zimage) or any(uid not in adapters for uid in ids):
            raise GenerationError(
                "A component is unavailable. Scan ComfyUI and review your selection."
            )
        names = {
            "checkpoints": {} if zimage else {model: model},
            "loras": {uid: adapters[uid] for uid in ids},
        }
    else:
        names = {
            "checkpoints": {name: name for name in models[:512]},
            "loras": adapters,
            "vae": _component_names(call, "vae"),
        }
    local = {}
    if image_index is not None:
        library = image_index({category: set(group.values()) for category, group in names.items()})
        for category, entries in library.items():
            for entry in entries:
                local[category, entry["label"]] = entry
    # Keep a large library scan bounded. Always recheck the actual selections.
    budget, deadline = 12, time.monotonic() + 2
    result = {}
    for category, group in names.items():
        rows = []
        for uid, name in group.items():
            known = local.get((category, name), {})
            if known.get("kind") in ("audio", "video", "zimage") or known.get("family") == "split":
                if selection is not None:
                    raise GenerationError("Choose image weights for the selected workflow.")
                continue
            family = known.get("family", "unknown")
            if selection is not None or (
                family == "unknown" and budget and time.monotonic() < deadline
            ):
                family = _reported_family(call, category, name, family)
                budget -= 1
            entry = {"id": uid, "label": name, "family": family}
            if category != "checkpoints":
                entry["source"] = "comfy"
            elif family == "flux1" and known.get("fluxVariant"):
                entry["fluxVariant"] = known["fluxVariant"]
            elif known.get("turboVariant") and family == known.get("family"):
                entry["turboVariant"] = known["turboVariant"]
            rows.append(entry)
        result[category] = rows
    if zimage:
        result["checkpoints"].append(zimage)
    return result


def _integer(value, low, high, divisor=1):
    return type(value) is int and low <= value <= high and value % divisor == 0


def _number(value, low, high):
    return type(value) in (int, float) and low <= value <= high


def _options(model, prompt, options):
    seed = options.get("seed", -1)
    variant = options.get("fluxVariant")
    flux = isinstance(variant, str) and variant in image_options.FLUX_STEPS
    z_image = options.get("zImage") is True
    steps = image_options.FLUX_STEPS[variant] if flux else 24
    values = {
        "prompt": prompt,
        "model": model,
        "negative": options.get("negative", ""),
        "width": options.get("width", 512),
        "height": options.get("height", 512),
        "steps": options.get("steps", image_options.ZIMAGE_STEPS if z_image else steps),
        "cfg": options.get("cfg", 1 if flux or z_image else 7),
        "seed": seed,
    }
    if not _integer(seed, -1, 4294967295):
        raise GenerationError("Seed must be -1 (random) or an integer from 0 to 4294967295.")
    if seed == -1:
        values["seed"] = secrets.randbits(32)
    if not all(_integer(values[k], 256, 1536, 8) for k in ("width", "height")):
        raise GenerationError("Use dimensions between 256 and 1536 in multiples of 8.")
    if flux and (values["width"] % 16 or values["height"] % 16):
        raise GenerationError("Choose FLUX.1 dimensions in multiples of 16.")
    if z_image and (values["width"] % 16 or values["height"] % 16):
        raise GenerationError("Choose Z-Image Turbo dimensions in multiples of 16.")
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
            and not re.search(
                r"(?i)\b(?:embedding|lora|lyco|https?|ftp|file|smb)\s*:",
                unicodedata.normalize("NFKC", x),
            )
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
            "sampler_name": choices(*image_options.SAMPLERS, "dpmpp_sde", "ddim", "uni_pc"),
            "scheduler": choices(*image_options.SCHEDULERS, "ddim_uniform"),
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
    if image_options.IMAGE_FIELDS.intersection(options):
        image_options.parse(options, comfy=True)
        if mode != "image" or raw != templates()["image"]["workflow"]:
            raise GenerationError("Use the image starter for advanced generation settings.")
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
        if mode == "image" and kind == "CheckpointLoaderSimple" and clean["ckpt_name"] != model:
            raise GenerationError("The workflow checkpoint must match the selected image model.")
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


def _configure_starter(call, graph, controls, image_index):
    """Extend only the validated image starter with fixed, acyclic built-in nodes.

    Imported workflows never receive the ability to create adapter chains. Resolve
    each reference against a fresh list from the corresponding ComfyUI loader.
    """
    missing = "A component is unavailable. Scan ComfyUI again and review your selections."
    sampler = graph["5"]["inputs"]
    if controls.sampler:
        sampler["sampler_name"] = controls.sampler
    if controls.scheduler:
        sampler["scheduler"] = controls.scheduler
    clip = ["1", 1]
    if controls.loras:
        from .image_family import assess

        model = graph["1"]["inputs"]["ckpt_name"]
        selected = components(call, image_index, (model, [uid for uid, _ in controls.loras]))
        if controls.z_image != bool(selected["checkpoints"][0].get("zImage")):
            raise GenerationError("The selected starter changed. Scan ComfyUI again.")
        assess(
            selected["checkpoints"][0]["family"],
            [entry["family"] for entry in selected["loras"]],
            controls.confirm_unknown,
        )
        names = {entry["id"]: entry["label"] for entry in selected["loras"]}
        for index, (uid, weight) in enumerate(controls.loras, 8):
            key = str(index)
            if controls.z_image:
                graph[key] = _node(
                    "LoraLoaderModelOnly",
                    model=sampler["model"],
                    lora_name=names[uid],
                    strength_model=weight,
                )
                sampler["model"] = [key, 0]
                continue
            graph[key] = _node(
                "LoraLoader",
                model=sampler["model"],
                clip=clip,
                lora_name=names[uid],
                strength_model=weight,
                strength_clip=weight,
            )
            sampler["model"], clip = [key, 0], [key, 1]
    if controls.clip_skip:
        _builtin(call, "CLIPSetLastLayer")
        graph["11"] = _node("CLIPSetLastLayer", clip=clip, stop_at_clip_layer=-controls.clip_skip)
        clip = ["11", 0]
    for key in ("2", "3"):
        graph[key]["inputs"]["clip"] = clip
    decode = graph["6"]["inputs"]
    if controls.vae:
        names = _component_names(call, "vae")
        if controls.vae not in names:
            raise GenerationError(missing)
        graph["12"] = _node("VAELoader", vae_name=names[controls.vae])
        decode["vae"] = ["12", 0]
    if controls.vae_tiling:
        required = _builtin(call, "VAEDecodeTiled")
        defaults = {"tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}
        if set(required) - decode.keys() - defaults.keys():
            raise GenerationError("This ComfyUI version needs different tiled VAE inputs.")
        values = {key: value for key, value in defaults.items() if key in required}
        graph["6"] = _node("VAEDecodeTiled", **decode, **values)


def _check_image_files(call, graph, controls, image_index):
    """A shared loader can contain audio, video and transformer-only weights."""
    from .image_family import assess_decoder

    wanted = {"checkpoints": set(), "vae": set()}
    for node in graph.values():
        if node["class_type"] == "CheckpointLoaderSimple":
            wanted["checkpoints"].add(node["inputs"]["ckpt_name"])
        elif node["class_type"] == "VAELoader":
            wanted["vae"].add(node["inputs"]["vae_name"])
        elif node["class_type"] == "UNETLoader":
            wanted.setdefault("diffusion_models", set()).add(node["inputs"]["unet_name"])
        elif node["class_type"] == "CLIPLoader":
            wanted.setdefault("text_encoders", set()).add(node["inputs"]["clip_name"])
    variant = controls.flux_variant if controls else ""
    if variant:
        if image_index is None:
            raise GenerationError("Select a verified FLUX.1 download from Model library.")
        call.progress(0.1, "Checking the FLUX.1 checkpoint…")
        index = image_index(wanted, verify_flux=variant, cancelled=call.cancelled)
    else:
        index = image_index(wanted) if image_index is not None else {}
    for group in index.values():
        if any(
            entry.get("kind") in ("audio", "video", "zimage") or entry.get("family") == "split"
            for entry in group
        ):
            raise GenerationError("Choose an image checkpoint and compatible image decoder.")
    decoders = {row["label"]: row.get("family", "unknown") for row in index.get("vae", [])}
    known = {row["label"]: row for row in index.get("checkpoints", [])}
    family = "unknown"
    for name in wanted["checkpoints"]:
        local = known.get(name, {})
        family = local.get("family", "unknown")
        if variant and (local.get("fluxVariant") != variant or family != "flux1"):
            raise GenerationError(
                "Select the matching verified FLUX.1 FP8 download and scan ComfyUI again."
            )
        if local.get("turboVariant"):
            call.progress(0.1, "Checking the Turbo checkpoint…")
            image_index(
                {"checkpoints": {name}},
                verify_turbo=local["turboVariant"],
                cancelled=call.cancelled,
            )
        family = _reported_family(call, "checkpoints", name, family, flux_variant=variant)
        if family not in image_options.SD_CHECKPOINTS and not (variant and family == "flux1"):
            raise GenerationError(
                "Unsupported checkpoint. Choose SD 1.x, SD 2.x, SDXL or a verified FLUX.1 preset."
            )
    for name in wanted["vae"]:
        decoder = _reported_family(call, "vae", name, decoders.get(name, "unknown"))
        assess_decoder(family, decoder)
    return family


def _flux_starter(call, graph, controls):
    """Only add these built-in nodes after verifying the original image starter and weights."""
    sampler = graph["5"]["inputs"]
    sampler.update(sampler_name="euler", scheduler="simple", cfg=1)
    if not controls.init_image:
        # FLUX requires a 16-channel latent. VAEEncode supplies it for image-to-image.
        fields = _builtin(call, "EmptySD3LatentImage")
        if set(fields) != {"width", "height", "batch_size"}:
            raise GenerationError("This ComfyUI version needs different FLUX latent inputs.")
        graph["4"]["class_type"] = "EmptySD3LatentImage"
    if controls.flux_variant == "dev":
        fields = _builtin(call, "FluxGuidance")
        if set(fields) != {"conditioning", "guidance"}:
            raise GenerationError("This ComfyUI version needs different FLUX guidance inputs.")
        graph["15"] = _node(
            "FluxGuidance", conditioning=sampler["positive"], guidance=controls.flux_guidance
        )
        sampler["positive"] = ["15", 0]


def _zimage_starter(call, graph, controls, image_index):
    """Build a fixed three-file graph. No split loader can be supplied by the page."""
    if image_index is None:
        raise GenerationError("Install Z-Image Turbo from Model library and scan ComfyUI.")
    call.progress(0.1, "Checking the Z-Image Turbo files…")
    files = image_index(verify_zimage=True, cancelled=call.cancelled)
    if not _zimage_files(files) or files["diffusion_models"] != graph["1"]["inputs"]["ckpt_name"]:
        raise GenerationError("Select the complete verified Z-Image Turbo set and scan again.")
    _configure_starter(call, graph, controls, image_index)
    graph["1"] = _node("UNETLoader", unet_name=files["diffusion_models"], weight_dtype="default")
    graph["11"] = _node("CLIPLoader", clip_name=files["text_encoders"], type="lumina2")
    graph["12"] = _node("VAELoader", vae_name=files["vae"])
    graph["6"]["inputs"]["vae"] = ["12", 0]
    graph["2"]["inputs"]["clip"] = ["11", 0]
    graph["3"] = _node("ConditioningZeroOut", conditioning=["2", 0])
    sampler = graph["5"]["inputs"]
    graph["15"] = _node("ModelSamplingAuraFlow", model=sampler["model"], shift=3.0)
    sampler.update(
        model=["15", 0], sampler_name=image_options.ZIMAGE_SAMPLER, scheduler="simple", cfg=1
    )
    if not controls.init_image:
        graph["4"]["class_type"] = "EmptySD3LatentImage"

    # Check server support and all three filenames before any starting image upload.
    choices = {
        "unet_name",
        "weight_dtype",
        "clip_name",
        "type",
        "vae_name",
        "lora_name",
        "sampler_name",
        "scheduler",
    }
    for key, node in graph.items():
        if key == "4" and controls.init_image:
            continue  # Replaced and checked by _initial_image.
        fields = _builtin(call, node["class_type"])
        inputs = node["inputs"]
        if fields.keys() != inputs.keys() or any(
            inputs[name] not in _choices(fields[name]) for name in inputs.keys() & choices
        ):
            raise GenerationError(
                "Check the Z-Image Turbo files and node support in ComfyUI, then scan again."
            )


def _upload(call, upload):
    record = call.send("/api/upload/image", upload, timeout=20, limit=16 * 1024)
    if (
        record.get("name") != upload.filename
        or record.get("subfolder") != ""
        or record.get("type") != "input"
    ):
        raise GenerationError("ComfyUI returned an unexpected input path. Check its input folder.")


def _initial_image(call, graph, controls, resolve_image):
    """Replace only the starter's empty latent, after all other checks pass."""
    upload = ComfyImage(controls.initial_png(resolve_image))
    for kind, fields in (
        ("LoadImage", {"image"}),
        ("ImageScale", {"image", "upscale_method", "width", "height", "crop"}),
        ("VAEEncode", {"pixels", "vae"}),
    ):
        if set(_builtin(call, kind)) != fields:
            raise GenerationError("This ComfyUI version needs different image-to-image inputs.")
    call.progress(0.12, "Sending the starting image to local ComfyUI…")
    _upload(call, upload)
    size = graph["4"]["inputs"]
    graph["13"] = _node("LoadImage", image=upload.filename)
    graph["14"] = _node(
        "ImageScale",
        image=["13", 0],
        upscale_method="bicubic",
        width=size["width"],
        height=size["height"],
        crop="disabled",
    )
    graph["4"] = _node("VAEEncode", pixels=["14", 0], vae=graph["6"]["inputs"]["vae"])
    graph["5"]["inputs"]["denoise"] = controls.strength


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
        return media(
            call.send("/api/view?" + query, binary=True, limit=MEDIA_LIMIT, timeout=30), mode
        )
    raise GenerationError("No supported media in the ComfyUI output.")


def generate(
    call: Call,
    mode: str,
    model: str,
    prompt: str,
    options: dict,
    *,
    image_index=None,
    resolve_image=None,
) -> dict:
    controls = None
    if image_options.IMAGE_FIELDS.intersection(options):
        controls = image_options.parse(options, comfy=True)
    finish = bool(controls and controls.edit and controls.edit.finish_only)
    family = "unknown"
    if finish:
        if mode != "image" or model != "image-finish":
            raise GenerationError("Choose Finish only for a local starting image.")
        prefix = "aether_" + secrets.token_hex(12)
        output_id = "7"
        graph = {output_id: _node("SaveImage", filename_prefix=prefix)}
    else:
        graph, output_id, prefix = validate(mode, model, prompt, options)
    if controls and controls.z_image:
        _zimage_starter(call, graph, controls, image_index)
    elif not finish:
        for node in graph.values():
            kind = node["class_type"]
            if kind in _FILES:
                field = _FILES[kind]
                if node["inputs"][field] not in _files(call, kind, field):
                    raise GenerationError(
                        f"Check the installed {field} filename in ComfyUI and the workflow."
                    )
        if controls:
            _configure_starter(call, graph, controls, image_index)
        if mode == "image":
            family = _check_image_files(call, graph, controls, image_index)
            if controls and controls.flux_variant:
                _flux_starter(call, graph, controls)
    if controls and controls.edit:
        from .comfy_edits import apply_edits

        apply_edits(call, graph, controls, options, family, resolve_image)
    elif controls and controls.init_image:
        _initial_image(call, graph, controls, resolve_image)
    call.progress(0.15, "Sending workflow to ComfyUI…")
    result = call.send("/api/prompt", {"prompt": graph}, timeout=20)
    identifier = result.get("prompt_id")
    if not isinstance(identifier, str) or not re.fullmatch("[A-Za-z0-9_-]{1,80}", identifier):
        raise GenerationError("ComfyUI did not accept this workflow.")
    started = time.monotonic()
    call.progress(0.22, "Waiting for ComfyUI…")
    while time.monotonic() - started < 1800:
        call.check()
        history = call.send("/api/history/" + identifier, timeout=8).get(identifier)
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

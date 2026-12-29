"""One reviewed LoRA run through a trusted local ComfyUI installation.

This is separate from workflow import. The caller never supplies nodes, links,
output filenames, file paths, initial adapter files or remote destinations.
"""

from __future__ import annotations

import re
import secrets
import time
import unicodedata

from .genio import Call, GenerationError
from .model_files import weights_name

_FIELDS = {
    "checkpoint",
    "folder",
    "name",
    "caption",
    "resolution",
    "steps",
    "rank",
    "rate",
    "precision",
    "seed",
}
_MAX_SECONDS = 6 * 60 * 60


def _folder(name) -> bool:
    """Limit the service's dataset menu to a single portable directory name."""
    return (
        isinstance(name, str)
        and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_ .()+-]{0,79}", name) is not None
        and not name.endswith((" ", "."))
        and ".." not in name
        and weights_name(name + ".safetensors")
    )


def _validate(data):
    if not isinstance(data, dict) or data.keys() != _FIELDS:
        raise GenerationError("Review all LoRA training settings.")
    if not _folder(data["folder"]) or not weights_name(data["checkpoint"]):
        raise GenerationError("Choose a dataset and a SafeTensors checkpoint from the local list.")
    if not isinstance(data["name"], str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", data["name"]
    ):
        raise GenerationError(
            "Use a short adapter name with letters, numbers, dashes or underscores."
        )
    caption = data["caption"]
    if (
        not isinstance(caption, str)
        or not 1 <= len(caption) <= 500
        or not caption.strip()
        or not caption.isprintable()
        or re.search(r"[:/\\<>{}]", unicodedata.normalize("NFKC", caption))
    ):
        raise GenerationError("Use a single plain caption without paths or model directives.")
    if (
        type(data["resolution"]) is not int
        or data["resolution"] not in (256, 384, 512, 768, 1024)
        or type(data["rank"]) is not int
        or data["rank"] not in (1, 2, 4, 8, 16, 32)
        or data["precision"] not in ("bf16", "fp32")
    ):
        raise GenerationError("Choose a listed resolution, precision and rank.")
    if type(data["steps"]) is not int or not 1 <= data["steps"] <= 5000:
        raise GenerationError("Choose 1–5,000 training steps.")
    if type(data["seed"]) is not int or not 0 <= data["seed"] <= 4294967295:
        raise GenerationError("Use an integer seed from 0 to 4294967295.")
    if type(data["rate"]) not in (int, float) or not 0.000001 <= data["rate"] <= 0.001:
        raise GenerationError("Use a learning rate from 0.000001 to 0.001.")
    return data.copy()


def submit(jobs, action, payload, *, comfy_desktop=False):
    consent = payload.get("confirm")
    if (
        action not in ("training-scan", "training-run")
        or type(comfy_desktop) is not bool
        or (consent != "comfy-desktop" if comfy_desktop else consent is not True)
        or payload.keys() != ({"confirm"} if action == "training-scan" else {"confirm", "settings"})
    ):
        raise GenerationError("Confirm the local trainer request first.")
    plan = None if action == "training-scan" else _validate(payload["settings"])

    def work(progress, cancelled):
        call = Call("comfy", progress=progress, cancelled=cancelled, comfy_desktop=comfy_desktop)
        return scan(call) if plan is None else run(call, plan)

    # Training and image generation share one media slot.
    return jobs.submit("media", "", work)


# Check each built-in's advertised module before every run. The service itself
# is a trust boundary. These declarations do not authenticate another process.
_NODES = {
    "CheckpointLoaderSimple": "nodes",
    "LoadImageDataSetFromFolder": "comfy_extras.nodes_dataset",
    "ImageScale": "nodes",
    "MakeTrainingDataset": "comfy_extras.nodes_dataset",
    "TrainLoraNode": "comfy_extras.nodes_train",
    "SaveLoRA": "comfy_extras.nodes_train",
}


def _options(control):
    choices = control[1]["options"] if control[0] == "COMBO" else control[0]
    if not isinstance(choices, list) or not all(isinstance(s, str) for s in choices):
        raise ValueError
    return choices


def scan(call: Call) -> dict:
    if call.provider != "comfy" or call.key or call.worker:
        raise GenerationError("Only the local ComfyUI trainer is supported.")
    inputs = {}
    for index, (node, module) in enumerate(_NODES.items()):
        call.progress(index / len(_NODES), f"Checking {node}…")
        raw = call.send("/api/object_info/" + node, timeout=6, limit=1 << 20)
        if not isinstance(raw.get(node), dict) or raw[node].get("python_module") != module:
            raise GenerationError(
                "Use a clean version of ComfyUI with built-in LoRA training nodes."
            )
        inputs[node] = raw[node].get("input")
    try:
        checkpoints = _options(inputs["CheckpointLoaderSimple"]["required"]["ckpt_name"])
        folders = _options(inputs["LoadImageDataSetFromFolder"]["required"]["folder"])
        trainer = inputs["TrainLoraNode"]["required"]
        if (
            "LoRA" not in _options(trainer["algorithm"])
            or "[None]" not in _options(trainer["existing_lora"])
            or not {"bf16", "fp32"}.issubset(_options(trainer["training_dtype"]))
            or not {"bf16", "fp32"}.issubset(_options(trainer["lora_dtype"]))
            or "texts" not in inputs["MakeTrainingDataset"]["optional"]
            or "prefix" not in inputs["SaveLoRA"]["required"]
        ):
            raise ValueError
        return {
            "checkpoints": sorted(set(filter(weights_name, checkpoints)))[:1000],
            "folders": sorted(set(filter(_folder, folders)))[:1000],
        }
    except (KeyError, IndexError, TypeError, ValueError):
        raise GenerationError("Update ComfyUI to a compatible built-in LoRA trainer.") from None


def _node(kind, **inputs):
    return {"class_type": kind, "inputs": inputs}


def _graph(plan, prefix):
    return {
        "1": _node("CheckpointLoaderSimple", ckpt_name=plan["checkpoint"]),
        "2": _node("LoadImageDataSetFromFolder", folder=plan["folder"]),
        "3": _node(
            "ImageScale",
            image=["2", 0],
            width=plan["resolution"],
            height=plan["resolution"],
            upscale_method="bicubic",
            crop="center",
        ),
        "4": _node(
            "MakeTrainingDataset",
            images=["3", 0],
            vae=["1", 2],
            clip=["1", 1],
            texts=plan["caption"],
        ),
        "5": _node(
            "TrainLoraNode",
            model=["1", 0],
            latents=["4", 0],
            positive=["4", 1],
            batch_size=1,
            grad_accumulation_steps=1,
            steps=plan["steps"],
            learning_rate=plan["rate"],
            rank=plan["rank"],
            optimizer="AdamW",
            loss_function="MSE",
            seed=plan["seed"],
            training_dtype=plan["precision"],
            lora_dtype=plan["precision"],
            quantized_backward=False,
            algorithm="LoRA",
            gradient_checkpointing=True,
            checkpoint_depth=1,
            offloading=False,
            existing_lora="[None]",
            bucket_mode=False,
            bypass_mode=False,
        ),
        "6": _node("SaveLoRA", lora=["5", 0], prefix=prefix, steps=["5", 2]),
    }


def run(call: Call, settings: dict) -> dict:
    plan = _validate(settings)
    choices = scan(call)
    if plan["checkpoint"] not in choices["checkpoints"] or plan["folder"] not in choices["folders"]:
        raise GenerationError("The local training inputs changed. Scan and review them again.")
    prefix = f"Aether_{plan['name']}_{secrets.token_hex(6)}"
    call.progress(0, "Submitting one local training run…")
    response = call.send("/api/prompt", {"prompt": _graph(plan, prefix)}, timeout=20)
    uid = response.get("prompt_id")
    if not isinstance(uid, str) or not re.fullmatch("[A-Za-z0-9_-]{1,80}", uid):
        raise GenerationError("Check the local ComfyUI queue before retrying this run.")

    started = time.monotonic()
    try:
        while (elapsed := int(time.monotonic() - started)) < _MAX_SECONDS:
            call.check()
            call.progress(0, f"Waiting for ComfyUI · {elapsed // 60}:{elapsed % 60:02d}")
            record = call.send("/api/history/" + uid, timeout=8, limit=1 << 20).get(uid)
            if record is not None:
                status = record.get("status") if isinstance(record, dict) else None
                if (
                    not isinstance(status, dict)
                    or status.get("status_str") != "success"
                    or status.get("completed") is not True
                ):
                    raise GenerationError(
                        "ComfyUI did not finish training. Check its queue, input images, "
                        "available memory and support for the selected precision."
                    )
                call.progress(1, "Training complete")
                return {"prefix": prefix}
            for _ in range(10 if elapsed < 60 else 30):
                call.check()
                time.sleep(0.15)
        raise GenerationError("Stopped waiting after six hours. Check the ComfyUI queue.")
    finally:
        if call.cancelled():
            # Only delete our own pending request. /interrupt can abort another
            # user's running work, so running jobs must be stopped inside ComfyUI.
            try:
                Call("comfy", comfy_desktop=call.comfy_desktop).send(
                    "/api/queue", {"delete": [uid]}, timeout=3, limit=4096, binary=True
                )
            except GenerationError:
                pass

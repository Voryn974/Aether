"""Compile reviewed image edits from fixed built-in ComfyUI nodes.

No server-supplied graph, local path, user node or workflow fragment is accepted.
Build the complete edit and validate server capabilities before sending any pixels.
"""

from __future__ import annotations

import time
from dataclasses import replace

from .comfy import _builtin_inputs, _choices, _component_names, _node, _reported_family, _upload
from .genio import Call, ComfyImage, GenerationError

_SD = {"sd15", "sd2", "sdxl", "unknown"}


def scan(call: Call) -> dict:
    """Optional loaders. Only contact the selected loopback service on request."""
    result = {"controlnet": [], "upscale_models": []}
    connected = False
    for category, entries in result.items():
        try:
            names = _component_names(call, category)
            connected = True
        except (GenerationError, KeyError, IndexError, TypeError):
            call.check()
            continue
        deadline = time.monotonic() + 1
        for uid, name in names.items():
            entry = {"id": uid, "label": name}
            if category == "controlnet":
                entry["family"] = "unknown"
                if len(entries) < 8 and time.monotonic() < deadline:
                    entry["family"] = _reported_family(call, category, name, "unknown")
            entries.append(entry)
    if not connected:
        raise GenerationError(
            "Could not scan edit models. Check the selected ComfyUI service and try again."
        )
    return result


def _require_nodes(call, graph):
    # Check the actual server, including optional mask inputs and choices that
    # differ across ComfyUI versions. A partial upgrade fails before any upload.
    choices = {
        "upscale_method",
        "crop",
        "blend_mode",
        "channel",
        "sampler_name",
        "scheduler",
        "add_noise",
        "return_with_leftover_noise",
        "model_name",
        "control_net_name",
    }
    schema = {}
    for node in graph.values():
        kind = node["class_type"]
        try:
            if kind not in schema:
                schema[kind] = _builtin_inputs(call, kind)
            required = schema[kind]["required"]
            fields = {**required, **schema[kind].get("optional", {})}
            values = node["inputs"]
            if not required.keys() <= values.keys() <= fields.keys() or any(
                values[key] not in _choices(fields[key]) for key in values.keys() & choices
            ):
                raise ValueError
        except (KeyError, IndexError, TypeError, ValueError):
            call.check()
            raise GenerationError(
                f"Check the built-in {kind} node and settings on the selected ComfyUI service."
            ) from None


class _EditGraph:
    def __init__(self, call, graph, controls, options, resolve_image):
        self.call = call
        self.graph = graph
        self.controls = controls
        self.edit = controls.edit
        self.width, self.height = options.get("width", 512), options.get("height", 512)
        self.resolve = resolve_image
        self.pending = []
        self.next_id = 20

    def add(self, kind, **inputs):
        # Starter IDs are below 20. Return a reference to output zero of the
        # new node. No caller can supply an ID, class name or edge.
        key = str(self.next_id)
        self.next_id += 1
        self.graph[key] = _node(kind, **inputs)
        return [key, 0]

    def size(self, image, method="bicubic"):
        return self.add(
            "ImageScale",
            image=image,
            upscale_method=method,
            width=self.width,
            height=self.height,
            crop="disabled",
        )

    def image(self, token):
        selected = replace(self.controls, init_image=token)
        upload = ComfyImage(selected.initial_png(self.resolve))
        self.pending.append(upload)
        return self.size(self.add("LoadImage", image=upload.filename))

    def prepare_source(self):
        if not self.controls.init_image:
            return None, None
        source = self.image(self.controls.init_image)
        mask = None
        if self.edit.mask:
            mask = self.add("ImageToMask", image=self.image(self.edit.mask), channel="red")
        if self.edit.expand:
            left, top, right, bottom, feather = self.edit.expand
            source = self.add(
                "ImagePadForOutpaint",
                image=source,
                left=left,
                top=top,
                right=right,
                bottom=bottom,
                feathering=feather,
            )
            mask = [source[0], 1]
            self.width += left + right
            self.height += top + bottom
        if not self.edit.finish_only:
            # VAEEncode preserves low-denoise detail. The latent mask limits
            # diffusion. A final composite protects the unmasked source pixels.
            latent = self.add("VAEEncode", pixels=source, vae=self.graph["6"]["inputs"]["vae"])
            if mask:
                latent = self.add("SetLatentNoiseMask", samples=latent, mask=mask)
            del self.graph["4"]
            self.graph["5"]["inputs"].update(latent_image=latent, denoise=self.controls.strength)
        return source, mask

    def guides(self, family):
        if not self.edit.guides:
            return []
        names = _component_names(self.call, "controlnet")
        known = set()
        if family != "unknown":
            known.add(family)
        refs = []
        for guide in self.edit.guides:
            if guide.model not in names:
                raise GenerationError("A selected ControlNet is no longer available. Scan again.")
            name = names[guide.model]
            match = _reported_family(self.call, "controlnet", name, "unknown")
            if match != "unknown":
                known.add(match)
            if len(known) > 1 or not known <= _SD:
                raise GenerationError(
                    "Choose ControlNets and a Stable Diffusion checkpoint in the same family."
                )
            image = self.image(guide.image)
            if guide.kind == "canny":
                image = self.add("Canny", image=image, low_threshold=0.4, high_threshold=0.8)
            model = self.add("ControlNetLoader", control_net_name=name)
            refs.append(
                dict(
                    control_net=model,
                    image=image,
                    strength=guide.strength,
                    start_percent=guide.start,
                    end_percent=guide.end,
                )
            )
        return refs

    def condition(self, positive, negative, guides):
        for inputs in guides:
            positive = self.add(
                "ControlNetApplyAdvanced", positive=positive, negative=negative, **inputs
            )
            negative = [positive[0], 1]
        return positive, negative

    def timed_sampling(self, guides):
        """Switch adapter stacks at exact step boundaries without adding fresh noise."""
        sampler = self.graph.pop("5")["inputs"]
        steps = sampler["steps"]
        # KSampler's partial-denoise schedule uses the last N of floor(N / strength) steps.
        total = int(steps / sampler["denoise"])
        offset = total - steps
        starts = {uid: (a, b) for uid, a, b in self.edit.timings}
        cuts = sorted({0, steps, *(cut for pair in starts.values() for cut in pair)})
        names = {
            uid: self.graph.pop(str(i))["inputs"]["lora_name"]
            for i, (uid, _) in enumerate(self.controls.loras, 8)
        }
        self.graph.pop("11", None)
        prompt, negative = [self.graph.pop(key)["inputs"]["text"] for key in ("2", "3")]
        stacks = {}
        latent = sampler["latent_image"]
        for lower, upper in zip(cuts, cuts[1:]):
            active = tuple(
                (uid, weight)
                for uid, weight in self.controls.loras
                if uid not in starts or starts[uid][0] <= lower < starts[uid][1]
            )
            if active not in stacks:
                model, clip = ["1", 0], ["1", 1]
                for uid, weight in active:
                    model = self.add(
                        "LoraLoader",
                        model=model,
                        clip=clip,
                        lora_name=names[uid],
                        strength_model=weight,
                        strength_clip=weight,
                    )
                    clip = [model[0], 1]
                if self.controls.clip_skip:
                    clip = self.add(
                        "CLIPSetLastLayer", clip=clip, stop_at_clip_layer=-self.controls.clip_skip
                    )
                pos, neg = self.condition(
                    self.add("CLIPTextEncode", clip=clip, text=prompt),
                    self.add("CLIPTextEncode", clip=clip, text=negative),
                    guides,
                )
                stacks[active] = (model, pos, neg)
            model, pos, neg = stacks[active]
            latent = self.add(
                "KSamplerAdvanced",
                model=model,
                positive=pos,
                negative=neg,
                latent_image=latent,
                add_noise="enable" if lower == 0 else "disable",
                noise_seed=sampler["seed"],
                steps=total,
                cfg=sampler["cfg"],
                sampler_name="euler",
                scheduler=sampler["scheduler"],
                start_at_step=offset + lower,
                end_at_step=offset + upper,
                return_with_leftover_noise="disable" if upper == steps else "enable",
            )
        self.graph["6"]["inputs"]["samples"] = latent

    def finish(self, image):
        if self.edit.clean:
            smooth = self.add("ImageBlur", image=image, blur_radius=2, sigma=1.2)
            image = self.add(
                "ImageBlend",
                image1=image,
                image2=smooth,
                blend_factor=self.edit.clean,
                blend_mode="normal",
            )
        if self.edit.upscaler:
            names = _component_names(self.call, "upscale_models")
            if self.edit.upscaler not in names:
                raise GenerationError(
                    "The selected upscaler is unavailable. Scan edit models again."
                )
            model = self.add("UpscaleModelLoader", model_name=names[self.edit.upscaler])
            image = self.add("ImageUpscaleWithModel", upscale_model=model, image=image)
        if self.edit.scale != 1 or self.edit.upscaler:
            self.width = int(self.width * self.edit.scale)
            self.height = int(self.height * self.edit.scale)
            image = self.size(image, "lanczos")
        if self.edit.sharp:
            image = self.add(
                "ImageSharpen", image=image, sharpen_radius=1, sigma=0.8, alpha=self.edit.sharp
            )
        return image

    def build(self, family):
        source, mask = self.prepare_source()
        image = source
        if not self.edit.finish_only:
            guides = self.guides(family)
            if self.edit.timings:
                self.timed_sampling(guides)
            elif guides:
                sampler = self.graph["5"]["inputs"]
                sampler["positive"], sampler["negative"] = self.condition(
                    sampler["positive"], sampler["negative"], guides
                )
            image = ["6", 0]
            if mask:
                image = self.add(
                    "ImageCompositeMasked",
                    destination=source,
                    source=image,
                    x=0,
                    y=0,
                    resize_source=False,
                    mask=mask,
                )
        self.graph["7"]["inputs"]["images"] = self.finish(image)
        _require_nodes(self.call, self.graph)
        for n, upload in enumerate(self.pending, 1):
            self.call.check()
            self.call.progress(0.12, f"Sending local image {n} of {len(self.pending)} to ComfyUI…")
            _upload(self.call, upload)


def apply_edits(call, graph, controls, options, family, resolve_image):
    _EditGraph(call, graph, controls, options, resolve_image).build(family)

"""Reviewed Z-Image Turbo weights for the built-in ComfyUI workflow."""

from typing import NamedTuple

REPO = "Comfy-Org/Z-Image-Turbo"


class Part(NamedTuple):
    file: str
    size: int
    sha256: str


# The repository also contains quantized alternatives and an optional adapter.
# Each loader gets one reviewed artifact, identified by its full LFS digest.
PARTS = {
    "diffusion_models": Part(
        "split_files/diffusion_models/z_image_turbo_bf16.safetensors",
        12_309_866_400,
        "2407613050b809ffdff18a4ac99af83ea6b95443ecebdf80e064a79c825574a6",
    ),
    "text_encoders": Part(
        "split_files/text_encoders/qwen_3_4b.safetensors",
        8_044_982_048,
        "6c671498573ac2f7a5501502ccce8d2b08ea6ca2f661c458e708f36b36edfc5a",
    ),
    "vae": Part(
        "split_files/vae/ae.safetensors",
        335_304_388,
        "afc8e28272cd15db3919bacdb6918ce9c1ed22e96cb12c4d5ed0fba823529e38",
    ),
}
TOTAL_SIZE = sum(part.size for part in PARTS.values())

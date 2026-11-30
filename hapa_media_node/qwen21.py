"""Qwen 2.1 capability contract for the existing media station (MFLUX 0.21)."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import shutil
import time
from pathlib import Path
from threading import Event
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MODEL = "qwen-image-2.1"
REVISION = "b3179ad355be050328e483a9dfdd9e60cd62adfa"


class Qwen21Options(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    output_mode: Literal["rgba", "rgb"] = "rgba"
    scheduler: Literal["linear", "viggle_turbo"] = "linear"
    use_kv_cache: bool = True
    use_step_cache: bool = False
    step_cache_threshold: float = Field(default=0.12, gt=0, le=1)
    step_cache_ratio: float = Field(default=0, ge=0, lt=1)
    output_resolution: int = Field(default=1024, ge=256)
    auto_mask: str | None = None
    enhance_prompt: bool = False
    verify: bool = False
    verify_retries: int = Field(default=0, ge=0, le=3)

    @model_validator(mode="after")
    def validate_combinations(self):
        if self.output_resolution % 32:
            raise ValueError("output_resolution must be a multiple of 32")
        if self.use_step_cache and not self.use_kv_cache:
            raise ValueError("edit step cache requires prefix KV cache")
        if self.verify_retries and not self.verify:
            raise ValueError("verify_retries requires verify")
        if self.auto_mask is not None and not self.auto_mask.strip():
            raise ValueError("auto_mask must name an object")
        return self


def reference_pipeline(mode: str, options: Qwen21Options) -> bool:
    return mode != "txt2img" or options.output_mode == "rgba"


def runtime_settings(settings, *, rgb: bool = False) -> tuple[Path, str]:
    receipt = settings.storage_dir / "qwen21-runtime.json"
    configured = json.loads(receipt.read_text()) if receipt.is_file() else {}
    binary = os.environ.get("HAPA_MEDIA_NODE_QWEN21_BIN") or configured.get("mflux_bin") or settings.mflux_bin
    checkpoint = os.environ.get("HAPA_MEDIA_NODE_QWEN21_MODEL_PATH") or configured.get("checkpoint") or ""
    if rgb:
        checkpoint = (os.environ.get("HAPA_MEDIA_NODE_QWEN21_RGB_MODEL_PATH")
                      or os.environ.get("HAPA_MEDIA_NODE_QWEN21_MODEL_PATH")
                      or configured.get("rgb_checkpoint") or checkpoint)
    return Path(binary), checkpoint


def runtime_configured(settings, *, rgb: bool = False) -> bool:
    try:
        binary, checkpoint = runtime_settings(settings, rgb=rgb)
        tool = "mflux-generate-qwen-2.1" if rgb else "mflux-generate-qwen-2.1-edit"
        return (binary.is_absolute() and binary.with_name(tool).is_file()
                and bool(checkpoint) and (Path(checkpoint) / "transformer" / "config.json").is_file())
    except (OSError, ValueError, TypeError):
        return False


def validate_request(*, mode, options, steps, width, height, guidance,
                     negative_prompt, lora_paths, lora_style, image_strength=None):
    if mode not in {"txt2img", "img2img", "fill"}:
        raise ValueError("Qwen 2.1 supports txt2img, img2img and fill")
    if mode != "txt2img" and options.output_mode == "rgb":
        raise ValueError("Qwen reference editing produces native RGBA; use output_mode rgba")
    if steps < 2:
        raise ValueError("Qwen 2.1 requires at least two steps")
    if any(v is not None and v % 32 for v in (width, height)):
        raise ValueError("Qwen 2.1 dimensions must be multiples of 32")
    if guidance is not None and (not 1 <= guidance < float("inf")):
        raise ValueError("Qwen 2.1 guidance must be finite and at least 1")
    if guidance is not None and guidance > 1 and negative_prompt is None:
        raise ValueError("guidance greater than 1 requires a negative prompt")
    if lora_style:
        raise ValueError("Qwen 2.1 requires explicit LoRA paths, not named styles")
    if image_strength is not None and not 0 < image_strength <= 1:
        raise ValueError("Qwen edit strength must be in (0, 1]")
    if mode == "txt2img" and (options.auto_mask or options.enhance_prompt or options.verify
                              or image_strength is not None):
        raise ValueError("masking, strength, enhancement and verification require a reference")
    edit = reference_pipeline(mode, options)
    if edit and options.scheduler != "linear":
        raise ValueError("MFLUX 0.21.0 edit CLI ignores scheduler; Viggle Turbo is restricted to RGB txt2img")
    if edit and options.step_cache_ratio:
        raise ValueError("reference/RGBA pipeline uses use_step_cache and step_cache_threshold")
    if not edit and (options.use_step_cache or not options.use_kv_cache):
        raise ValueError("RGB T2I uses step_cache_ratio; its prefix KV cache cannot be disabled")
    if options.scheduler == "viggle_turbo" and (steps != 6 or not lora_paths):
        raise ValueError("Viggle Turbo requires six steps and an explicit compatible LoRA")


def build_command(settings, *, mode, prompt, negative_prompt, model, base_model,
                  lora_style, lora_paths, lora_scales, steps, seed, width, height,
                  quantize, guidance, low_ram, output_path, image_path=None,
                  image_paths=None, masked_image_path=None, image_strength=None,
                  qwen21=None, **unused):
    options = Qwen21Options.model_validate(qwen21 or {})
    validate_request(mode=mode, options=options, steps=steps, width=width, height=height,
                     guidance=guidance, negative_prompt=negative_prompt, lora_paths=lora_paths,
                     lora_style=lora_style, image_strength=image_strength)
    if base_model or low_ram:
        raise ValueError("Qwen 2.1 uses its configured checkpoint; base_model and low_ram are unsupported")
    edit = reference_pipeline(mode, options)
    executable = "mflux-generate-qwen-2.1-edit" if edit else "mflux-generate-qwen-2.1"
    base, checkpoint = runtime_settings(settings, rgb=not edit)
    tool = base.with_name(executable)
    if not tool.is_absolute() or not tool.is_file():
        raise ValueError("Configure HAPA_MEDIA_NODE_QWEN21_BIN to the isolated MFLUX 0.21.0 executable")
    if not checkpoint or not Path(checkpoint).is_dir():
        raise ValueError("Configure HAPA_MEDIA_NODE_QWEN21_MODEL_PATH to a prepared local checkpoint; jobs never download")
    refs = list(image_paths or ([] if image_path is None else [image_path]))
    if mode != "txt2img" and not refs:
        raise ValueError("Qwen editing requires references")
    if len(refs) > 10:
        raise ValueError("Qwen 2.1 supports at most ten references")
    if mode == "fill" and masked_image_path is None:
        raise ValueError("Qwen fill requires an explicit mask")
    cmd = [str(tool), "--model", checkpoint, "--base-model", MODEL,
           "--prompt", prompt, "--steps", str(steps), "--output", str(output_path), "--make-conf"]
    for flag, value in (("--seed", seed), ("--width", width), ("--height", height),
                        ("--quantize", quantize), ("--guidance", guidance),
                        ("--negative-prompt", negative_prompt)):
        if value is not None:
            cmd += [flag, str(value)]
    if lora_paths:
        if any(not Path(p).is_file() for p in lora_paths):
            raise ValueError("Qwen jobs require locally prepared LoRA files")
        cmd += ["--lora-paths", *map(str, lora_paths)]
    if lora_scales:
        cmd += ["--lora-scales", *map(str, lora_scales)]
    if edit:
        cmd += ["--output-resolution", str(options.output_resolution),
                "--use-kv-cache" if options.use_kv_cache else "--no-use-kv-cache"]
        if refs:
            cmd += ["--image-paths", *map(str, refs)]
        if masked_image_path:
            cmd += ["--mask-image", str(masked_image_path)]
        elif options.auto_mask:
            cmd += ["--auto-mask", options.auto_mask]
        if image_strength is not None:
            cmd += ["--strength", str(image_strength)]
        if options.use_step_cache:
            cmd += ["--use-step-cache", "--step-cache-threshold", str(options.step_cache_threshold)]
        if options.enhance_prompt:
            cmd += ["--enhance-prompt"]
        if options.verify:
            cmd += ["--verify", "--verify-retries", str(options.verify_retries)]
    else:
        cmd += ["--scheduler", options.scheduler]
        # The official CLI accepts only 0 < ratio < 1 when this flag is present.
        # Omitting the flag selects its disabled-cache default.
        if options.step_cache_ratio:
            cmd += ["--step-cache-ratio", str(options.step_cache_ratio)]
    return cmd


def preserve_inputs(storage_root: Path, paths: list[Path], role: str) -> list[dict]:
    records = []
    for index, source in enumerate(paths):
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        destination = storage_root / "inputs" / f"{digest}{source.suffix.lower()}"
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.exists():
            shutil.copyfile(source, destination)
        records.append({"role": role, "index": index, "sha256": digest,
                        "path": str(destination.relative_to(storage_root))})
    return records


def runtime_provenance(cmd: list[str]) -> dict:
    checkpoint = Path(cmd[cmd.index("--model") + 1]).resolve()
    env_root = Path(cmd[0]).parent.parent
    packages = {}
    for site in env_root.glob("lib/python*/site-packages"):
        for distribution in importlib.metadata.distributions(path=[str(site)]):
            name = distribution.metadata.get("Name", "").lower()
            if name in {"mflux", "mlx", "mlx-metal", "pillow", "transformers", "numpy"}:
                packages[name] = distribution.version
    revision = checkpoint.name if checkpoint.parent.name == "snapshots" else None
    receipt = checkpoint / "hapa-model-receipt.json"
    source = json.loads(receipt.read_text()) if receipt.is_file() else None
    loras = []
    if "--lora-paths" in cmd:
        for value in cmd[cmd.index("--lora-paths") + 1:]:
            if value.startswith("--"):
                break
            path = Path(value).resolve()
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            loras.append({"path": str(path), "sha256": digest})
    return {"packages": packages, "checkpoint": str(checkpoint), "revision": revision,
            "source_receipt": source, "loras": loras, "offline": True,
            "component_config_sha256": {str(p.relative_to(checkpoint)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in checkpoint.glob("*/config.json")}}


def run_generate(cmd):
    from .h3.process import child_environment, run_owned
    if os.environ.get("HAPA_QWEN21_ROLE") == "backend":
        raise RuntimeError("Qwen backend cannot recursively launch another backend")
    env = child_environment()
    env.update(HAPA_QWEN21_ROLE="backend", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
               HF_HUB_DISABLE_IMPLICIT_TOKEN="1", HF_HUB_DISABLE_TELEMETRY="1")
    chunks = []
    started = time.monotonic()
    try:
        run_owned(cmd, cwd=Path.cwd(), timeout=3600, cancel=Event(), on_output=chunks.append,
                  environment=env)
    except (RuntimeError, TimeoutError) as exc:
        raise RuntimeError(f"{exc}\n{''.join(chunks)[-16000:]}") from exc
    return {"stdout": "".join(chunks), "stderr": "", "wall_seconds": time.monotonic() - started}

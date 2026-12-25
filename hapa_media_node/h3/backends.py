from __future__ import annotations

import json
import hashlib
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Callable, Protocol

from .contract import H3Job
from .process import run_owned


@dataclass
class GenerationContext:
    directory: Path
    output: Path
    inputs: dict[str, Path]
    cancel: Event
    log: Callable[[str], None]
    stage: Callable[[str], None]
    lease_fd: int | None = None


class Backend(Protocol):
    name: str
    def doctor(self) -> dict: ...
    def validate(self, job: H3Job) -> None: ...
    def describe(self, job: H3Job) -> dict: ...
    def generate(self, job: H3Job, context: GenerationContext) -> None: ...


class BackendRegistry:
    def __init__(self, backends: list[Backend]):
        self.backends = {b.name: b for b in backends}
        if len(self.backends) != len(backends):
            raise ValueError("Duplicate backend registration")

    def resolve(self, name: str) -> Backend:
        try:
            return self.backends[name]
        except KeyError:
            raise ValueError(f"Backend {name!r} is unavailable; installed: {', '.join(self.backends)}") from None


class VpipeBackend:
    name = "vpipe"

    def __init__(self, workspace: Path, binary: Path, revision: str = "unknown"):
        self.workspace, self.binary, self.revision = workspace, binary, revision

    def acceleration_profile(self, job: H3Job, verify: bool = False) -> dict:
        if job.acceleration == "none":
            return {}
        try:
            receipt = json.loads((self.workspace / "hapa-acceleration.json").read_text())
            profile = receipt["profiles"][job.acceleration]
            path = Path(profile["path"])
            expected = job.acceleration_steps
            partition = "fl2va" if job.acceleration.startswith("pi-") else "ref2va"
            if not (profile["verified"] and profile["partition"] == partition
                    and profile["steps"] == expected and path.is_absolute()
                    and path.is_file() and path.stat().st_size == profile["size"]):
                raise ValueError("Invalid or unavailable acceleration adapter")
            if verify:
                digest = hashlib.sha256()
                with path.open("rb") as source:
                    for block in iter(lambda: source.read(8 * 1024 * 1024), b""):
                        digest.update(block)
                if digest.hexdigest() != profile["sha256"]:
                    raise ValueError("Acceleration adapter checksum mismatch")
            if partition == "fl2va":
                base = profile["base"]
                base_path = Path(base["path"])
                if not (base["verified"] and base_path.is_absolute() and base_path.is_file()
                        and base_path.stat().st_size == base["size"]):
                    raise ValueError("Pruned pi-H3 base is unavailable")
                if verify:
                    digest = hashlib.sha256()
                    with base_path.open("rb") as source:
                        for block in iter(lambda: source.read(8 * 1024 * 1024), b""):
                            digest.update(block)
                    if digest.hexdigest() != base["sha256"]:
                        raise ValueError("Pruned pi-H3 base checksum mismatch")
            return profile
        except (OSError, KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{job.acceleration} is not prepared: {error}") from error

    def doctor(self):
        receipt = self.workspace / "hapa-models.json"
        try:
            models = json.loads(receipt.read_text())
        except (OSError, ValueError):
            models = {}
        if not isinstance(models, dict):
            models = {}
        problems = []
        if not self.binary.is_file() or not os.access(self.binary, os.X_OK):
            problems.append("VPIPE executable missing; run the documented backend build")
        ready = {}
        for mode, key in (("fl2va", "Comfy-Org/MiniMax-H3-FL2VA"), ("ref2va", "Comfy-Org/MiniMax-H3-Ref2VA")):
            record = models.get(mode, {})
            try:
                files = record.get("files", [])
                ready[mode] = bool(record.get("verified") and files and all(
                    (self.workspace / f["path"]).is_file() and (self.workspace / f["path"]).stat().st_size == f["size"]
                    for f in files))
            except (OSError, KeyError, TypeError, AttributeError):
                ready[mode] = False
            if not ready[mode]:
                problems.append(f"{mode} model preparation/verification is incomplete")
        disk_root = self.workspace
        while not disk_root.exists():
            disk_root = disk_root.parent
        return {"ok": not problems, "backend": self.name, "revision": self.revision,
                "binary": str(self.binary), "workspace": str(self.workspace), "models": ready,
                "problems": problems, "free_disk_bytes": shutil.disk_usage(disk_root).free}

    def describe(self, job: H3Job):
        partition = "ref2va" if job.mode == "reference" else "fl2va"
        model = "Comfy-Org/MiniMax-H3-Ref2VA" if partition == "ref2va" else "Comfy-Org/MiniMax-H3-FL2VA"
        try:
            receipt = json.loads((self.workspace / "hapa-models.json").read_text()).get(partition, {})
        except (OSError, ValueError, AttributeError):
            receipt = {}
        if not isinstance(receipt, dict):
            receipt = {}
        description = {"backend": self.name, "backend_revision": self.revision, "model": model, "evidence_kind": "model-inference",
                "model_revision": receipt.get("source_revision"), "partition": partition,
                "precision": "bf16", "upstream": "https://github.com/tgo-app-dev/vpipe",
                "model_upstream": "https://huggingface.co/Comfy-Org/MiniMax-H3"}
        # Keep baseline descriptions compatible with previously accepted jobs.
        if job.acceleration != "none":
            description["acceleration"] = self.acceleration_profile(job)
            if job.acceleration.startswith("pi-"):
                base = description["acceleration"]["base"]
                description.update(component_model=model, model="Comfy-Org/MiniMax-H3-FL2VA-pruned-int8-convrot",
                                   model_revision=base["revision"], precision="int8-convrot+bf16-adapter")
        if job.attention != "exact":
            description["attention"] = job.attention
        return description

    def validate(self, job: H3Job):
        doctor = self.doctor()
        partition = self.describe(job)["partition"]
        if not doctor["models"][partition] or not self.binary.is_file() or not os.access(self.binary, os.X_OK):
            raise RuntimeError("Backend not ready: " + "; ".join(doctor["problems"]))
        self.acceleration_profile(job, verify=True)

    def pipeline(self, job: H3Job, context: GenerationContext) -> dict:
        stages = []

        def port(src="", oport=0):
            return {"src": src, "oport": oport}

        def add(name, kind, config, inputs=()):
            stages.append({"id": name, "type": kind, "config": config, "iports": list(inputs)})

        description = self.describe(job)
        add("model", "model-select", {"hf_dir": description.get("component_model", description["model"])})
        add("prompt", "text-prompt", {"text": job.prompt})
        model_config = {"video_shift": 12.0, "audio_shift": 3.0,
            "condition_timestep": 1.0, "condition_audio_timestep": 1.0, "audio_seconds": 0.0}
        profile = self.acceleration_profile(job)
        if profile:
            model_config.update(lora=profile["path"], lora_scale=1.0,
                                video_shift=profile["video_shift"], audio_shift=profile["audio_shift"])
        add("h3", "minimax-h3-model-config", model_config)
        inputs = [port() for _ in range(10)]
        inputs[2], inputs[9] = port("model"), port("h3")
        if job.mode == "reference":
            add("conditioning", "video-ref-encoder", {
                "references": [str(context.inputs[str(r.asset_id)]) for r in job.references],
                "frames": job.frames, "reference_image_short_edge": job.reference_image_short_edge,
                "reference_video_short_edge": 768, "reference_video_max_pixels": 1032192,
                "unload_when_idle": "always"}, [port("prompt"), port("model")])
            inputs[7], inputs[8] = port("conditioning", 1), port("conditioning", 2)
        else:
            add("conditioning", "diffusion-conditioner", {"unload_when_idle": "always"},
                [port("prompt"), port(), port("model")])
            for name, asset, index in (("first", job.first_frame, 5), ("last", job.last_frame, 6)):
                if asset:
                    add(name, "load-image", {"url": str(context.inputs[str(asset.asset_id)])})
                    add(name + "-size", "image-resample", {"width": job.width, "height": job.height,
                        "fit": "pad" if job.acceleration.startswith("pi-") else "crop", "algorithm": "lanczos"}, [port(name)])
                    add(name + "-latent", "vae-encode", {"unload_when_idle": "always"},
                        [port(name + "-size"), port("model")])
                    inputs[index] = port(name + "-latent")
        inputs[0] = port("conditioning")
        generation_config = {"width": job.width, "height": job.height, "frames": job.frames,
            "fps": job.fps, "steps": job.steps, "seed": job.seed, "i8_gemm": False,
            "unload_when_idle": "always"}
        if profile.get("base"):
            generation_config["dit_dir"] = profile["base"]["path"]
        if job.attention == "sol-conservative":
            generation_config.update(sol_attn=True, sol_tau=1.0, sol_dense_steps=2, sol_dense_layers=2)
        add("generate", "generate-video", generation_config, inputs)
        add("decode-video", "vae-decode", {}, [port("generate"), port("model")])
        add("encode-video", "rgb-to-video", {"fps": job.fps}, [port("decode-video")])
        if job.audio:
            add("decode-audio", "audio-vae-decode", {}, [port("generate", 1), port("model")])
        add("save", "save-video", {"output_url": str(context.output), "enable_video": True,
            "enable_audio": job.audio}, [port("encode-video")] + ([port("decode-audio")] if job.audio else []))
        return {"id": "hapa-h3-" + context.directory.name, "stages": stages, "subpipelines": []}

    def generate(self, job: H3Job, context: GenerationContext):
        self.validate(job)
        pipeline_file = context.directory / "execution.vpipeline"
        pipeline_file.write_text(json.dumps(self.pipeline(job, context), indent=2))
        context.stage("generating")
        run_owned([str(self.binary), "--memory-cap-mb", "262144", "--wired-pool-mb", "196608",
                   "--config", '{"pool":{"num_workers":8}}', "--launch", str(pipeline_file)],
                  cwd=self.workspace, timeout=14400, cancel=context.cancel, on_output=context.log,
                  pass_fds=() if context.lease_fd is None else (context.lease_fd,))


def default_registry() -> BackendRegistry:
    workspace = Path(os.environ.get("HAPA_H3_VPIPE_WORKSPACE", "~/.hapa/media/h3/vpipe")).expanduser().resolve()
    binary = Path(os.environ.get("HAPA_H3_VPIPE_BIN", "~/.hapa/media/h3/backend/bin/vpipe")).expanduser().resolve()
    return BackendRegistry([VpipeBackend(workspace, binary, os.environ.get("HAPA_H3_VPIPE_REVISION", "unknown"))])

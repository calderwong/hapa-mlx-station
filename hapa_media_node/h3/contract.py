from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

CONTRACT = "hapa.media.h3.job.v1"
PRESETS = {
    "draft": {"width": 512, "height": 288, "frames": 39, "steps": 4},
    "balanced": {"width": 960, "height": 544, "frames": 124, "steps": 8},
    "quality": {"width": 1344, "height": 768, "frames": 124, "steps": 16},
}


class InputAsset(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    asset_id: UUID
    kind: Literal["image", "video", "audio"]


class H3Job(BaseModel):
    """API, CLI, browser and graph nodes all submit this exact document.

    Seeds resolve once at acceptance; references are immutable local assets.
    Width/height/frames are explicit: we never silently round output geometry.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)
    contract_version: Literal["hapa.media.h3.job.v1"] = CONTRACT
    prompt: str = Field(min_length=1, max_length=16000)
    backend: str = Field(default="vpipe", pattern=r"^[a-z][a-z0-9_-]{0,31}$")
    preset: Literal["draft", "balanced", "quality"] = "balanced"
    first_frame: InputAsset | None = None
    last_frame: InputAsset | None = None
    references: list[InputAsset] = Field(default_factory=list, max_length=12)
    width: int | None = Field(default=None, ge=256, le=1920, strict=True)
    height: int | None = Field(default=None, ge=256, le=1920, strict=True)
    frames: int | None = Field(default=None, ge=5, le=345, strict=True)
    fps: Literal[24] = 24
    steps: int | None = Field(default=None, ge=1, le=50, strict=True)
    seed: int | None = Field(default=None, ge=0, le=2147483647, strict=True)
    audio: bool = True
    acceleration: Literal["none", "ref-turbo4", "ref-turbo8", "pi-h3-2step-dwd", "pi-h3-4step-dwd"] = "none"
    attention: Literal["exact", "sol-conservative"] = "exact"
    reference_image_short_edge: int = Field(default=1024, ge=256, le=2048, strict=True)
    parent_job_id: UUID | None = None

    @model_validator(mode="after")
    def constraints(self):
        if not self.prompt.strip():
            raise ValueError("prompt must contain non-whitespace text")
        if self.reference_image_short_edge % 32:
            raise ValueError("reference_image_short_edge must be a multiple of 32")
        if self.acceleration != "none":
            if self.acceleration.startswith("ref-") and not self.references:
                raise ValueError("Ref2VA Turbo requires reference conditioning")
            if self.acceleration.startswith("pi-") and self.references:
                raise ValueError("pi-H3 supports text or first/last frames, not references")
            expected_steps = self.acceleration_steps
            if self.steps is not None and self.steps != expected_steps:
                raise ValueError(f"{self.acceleration} requires {expected_steps} steps")
        for name in ("first_frame", "last_frame"):
            frame = getattr(self, name)
            if frame and frame.kind != "image":
                raise ValueError(f"{name} must be an image")
        if self.references and (self.first_frame or self.last_frame):
            raise ValueError("Keyframe anchoring and reference conditioning are separate H3 modes")
        if self.references:
            counts = {kind: sum(r.kind == kind for r in self.references) for kind in ("image", "video", "audio")}
            if counts["image"] > 9 or counts["video"] > 3 or counts["audio"] > 3:
                raise ValueError("References allow at most 9 images, 3 videos, 3 audio, 12 total")
            if not counts["image"] and not counts["video"]:
                raise ValueError("Reference conditioning requires an image or video")
        values = PRESETS[self.preset] | {k: getattr(self, k) for k in PRESETS[self.preset] if getattr(self, k) is not None}
        if values["width"] % 32 or values["height"] % 32:
            raise ValueError("width and height must be multiples of 32")
        if values["width"] * values["height"] > 1920 * 1088:
            raise ValueError("output exceeds the node's 2,088,960 pixel admission limit")
        if (values["frames"] - 5) % 17:
            raise ValueError("frames must be 5 + 17*n (39, 56, 124, ...); Hapa does not silently round")
        return self

    @property
    def acceleration_steps(self):
        return {"none": None, "ref-turbo4": 4, "ref-turbo8": 8,
                "pi-h3-2step-dwd": 2, "pi-h3-4step-dwd": 4}[self.acceleration]

    @property
    def mode(self):
        return "reference" if self.references else "keyframes" if self.first_frame or self.last_frame else "text"

    def resolved(self, seed: int) -> "H3Job":
        values = self.model_dump(mode="json")
        for key, value in PRESETS[self.preset].items():
            if values[key] is None:
                values[key] = value
        if self.acceleration != "none":
            values["steps"] = self.acceleration_steps
        if values["seed"] is None:
            values["seed"] = seed
        return H3Job.model_validate(values)

    def inputs(self):
        return [v for v in (self.first_frame, self.last_frame) if v] + list(self.references)

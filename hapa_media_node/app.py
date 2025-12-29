from __future__ import annotations

import base64
import binascii
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .auth import env_truthy, verify_request_token
from .config import Settings, load_settings
from .db import get_asset, get_task, init_db, mark_running_tasks_as_queued, utc_now_iso
from .db import create_task as db_create_task
from .worker import ALLOWED_QUANTIZE, DEFAULT_STEPS, TaskWorker


_B64_ALLOWED = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=")
_B64_WS = {" ", "\t", "\r", "\n"}


class ImageGenerationRequest(BaseModel):
    mode: str = Field(default="txt2img")
    prompt: str
    negative_prompt: Optional[str] = None
    model: str
    base_model: Optional[str] = None
    lora_style: Optional[str] = None
    lora_paths: Optional[list[str]] = None
    lora_scales: Optional[list[float]] = None
    image_base64: Optional[str] = None
    masked_image_base64: Optional[str] = None
    depth_image_base64: Optional[str] = None
    controlnet_image_base64: Optional[str] = None
    redux_images_base64: Optional[list[str]] = None
    image_strength: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    controlnet_strength: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    redux_image_strengths: Optional[list[float]] = None
    steps: Optional[int] = Field(default=None, ge=1)
    seed: Optional[int] = None
    width: Optional[int] = Field(default=None, ge=256)
    height: Optional[int] = Field(default=None, ge=256)
    quantize: Optional[int] = Field(default=8)
    guidance: Optional[float] = None
    low_ram: bool = False


def _require_auth(request: Request) -> None:
    settings: Settings = request.app.state.settings
    allow_query_token = env_truthy(os.environ.get("HAPA_MEDIA_NODE_ALLOW_QUERY_TOKEN")) or env_truthy(
        os.environ.get("HAPA_MEDIA_ALLOW_QUERY_TOKEN")
    )
    verify_request_token(request, settings.token, allow_query_token=allow_query_token)


def _validate_model_request(model: str, base_model: Optional[str]) -> None:
    model = model.strip()
    if model in {"schnell", "dev", "krea-dev", "fibo", "z-image-turbo"}:
        return

    if not base_model:
        raise HTTPException(
            status_code=400,
            detail="base_model is required when using third-party models or local paths",
        )


def _validate_quantize(quantize: Optional[int]) -> None:
    if quantize is None:
        return
    if quantize not in ALLOWED_QUANTIZE:
        raise HTTPException(status_code=400, detail=f"Invalid quantize value: {quantize}")


def _normalize_loras(
    lora_paths: Optional[list[str]],
    lora_scales: Optional[list[float]],
) -> tuple[Optional[list[str]], Optional[list[float]]]:
    if lora_paths is None:
        if lora_scales is not None:
            raise HTTPException(status_code=400, detail="lora_paths is required when lora_scales is provided")
        return None, None

    lora_paths = [p.strip() for p in lora_paths if str(p).strip()]
    if not lora_paths:
        return None, None

    if lora_scales is None:
        return lora_paths, None

    if not lora_scales:
        return lora_paths, None

    if len(lora_scales) == 1 and len(lora_paths) > 1:
        lora_scales = [float(lora_scales[0])] * len(lora_paths)
    elif len(lora_scales) != len(lora_paths):
        raise HTTPException(status_code=400, detail="lora_scales must have length 1 or match lora_paths length")

    return lora_paths, [float(s) for s in lora_scales]


def _guess_image_ext(mime: Optional[str], payload: bytes) -> str:
    if mime == "image/png":
        return ".png"
    if mime in {"image/jpg", "image/jpeg"}:
        return ".jpg"
    if mime == "image/webp":
        return ".webp"
    if payload.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if payload.startswith(b"\xff\xd8"):
        return ".jpg"
    if payload.startswith(b"RIFF") and payload[8:12] == b"WEBP":
        return ".webp"
    return ".img"


def _write_base64_image_to_tmp(storage_dir: Path, value: str, *, prefix: str) -> str:
    value = value or ""
    if not value:
        raise HTTPException(status_code=400, detail=f"Missing {prefix} image")

    mime: Optional[str] = None
    if value.startswith("data:"):
        header, b64 = value.split(",", 1)
        if header.startswith("data:"):
            mime = header[5:].split(";", 1)[0]
        value = b64

    for ch in value:
        if ch in _B64_ALLOWED:
            continue
        if ch in _B64_WS:
            continue
        raise HTTPException(status_code=400, detail=f"Invalid base64 for {prefix} image")

    try:
        payload = base64.b64decode(value, validate=False)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=400, detail=f"Invalid base64 for {prefix} image")

    if not payload:
        raise HTTPException(status_code=400, detail=f"Invalid base64 for {prefix} image")

    ext = _guess_image_ext(mime, payload)

    tmp_dir = (storage_dir / "tmp" / "inputs").resolve()
    tmp_dir.mkdir(parents=True, exist_ok=True)

    out_abs = (tmp_dir / f"{prefix}_{uuid.uuid4().hex}{ext}").resolve()
    storage_root = storage_dir.resolve()
    try:
        out_abs.relative_to(storage_root)
    except ValueError:
        raise HTTPException(status_code=500, detail="Invalid temp path")

    out_abs.write_bytes(payload)
    del payload

    return str(out_abs.relative_to(storage_root))


def _safe_unlink_tmp(storage_dir: Path, rel_path: str) -> None:
    if not rel_path:
        return

    storage_root = storage_dir.resolve()
    tmp_root = (storage_root / "tmp").resolve()
    p = Path(rel_path)
    abs_path = p if p.is_absolute() else (storage_root / p)
    abs_path = abs_path.resolve()

    try:
        abs_path.relative_to(tmp_root)
    except ValueError:
        return

    try:
        if abs_path.exists():
            abs_path.unlink()
    except Exception:
        return


@asynccontextmanager
async def _lifespan(app: FastAPI):
    settings = load_settings()

    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    settings.artifacts_dir.mkdir(parents=True, exist_ok=True)
    init_db(settings.db_path)

    requeued = mark_running_tasks_as_queued(settings.db_path)

    app.state.settings = settings
    app.state.worker = TaskWorker(settings)
    app.state.worker.start()

    if settings.token_is_generated:
        print(f"[hapa-media-node] Generated token: {settings.token}")
    if requeued:
        print(f"[hapa-media-node] Re-queued running tasks after restart: {requeued}")

    yield

    app.state.worker.stop()


def create_app() -> FastAPI:
    app = FastAPI(lifespan=_lifespan)

    index_path = Path(__file__).parent / "web" / "index.html"

    @app.get("/")
    def get_index():
        return FileResponse(index_path)

    @app.get("/health")
    def get_health(request: Request):
        settings: Settings = request.app.state.settings
        return {
            "ok": True,
            "service": settings.service_name,
            "api_version": settings.api_version,
            "time": utc_now_iso(),
        }

    @app.get("/capabilities", dependencies=[Depends(_require_auth)])
    def get_capabilities(request: Request):
        settings: Settings = request.app.state.settings
        return {
            "api_version": settings.api_version,
            "time": utc_now_iso(),
            "service": settings.service_name,
            "modalities": {
                "image": {
                    "engines": ["mflux"],
                    "models": ["schnell", "dev", "krea-dev", "z-image-turbo", "fibo"],
                    "modes": ["txt2img", "img2img", "fill", "depth", "controlnet", "redux", "upscale"],
                    "features": [
                        "txt2img",
                        "img2img",
                        "fill",
                        "depth",
                        "controlnet",
                        "redux",
                        "upscale",
                        "base64_inputs",
                        "negative_prompt",
                        "lora",
                        "quantize",
                        "base_model",
                        "third_party_models",
                        "guidance",
                        "low_ram",
                        "metadata",
                    ],
                    "input_fields_base64": [
                        "image_base64",
                        "masked_image_base64",
                        "depth_image_base64",
                        "controlnet_image_base64",
                        "redux_images_base64",
                    ],
                    "mode_inputs_base64": {
                        "txt2img": {"required": [], "optional": []},
                        "img2img": {"required": ["image_base64"], "optional": []},
                        "fill": {
                            "required": ["image_base64", "masked_image_base64"],
                            "optional": [],
                        },
                        "depth": {"required": ["image_base64"], "optional": ["depth_image_base64"]},
                        "controlnet": {"required": ["controlnet_image_base64"], "optional": []},
                        "redux": {"required": ["redux_images_base64"], "optional": []},
                        "upscale": {"required": ["controlnet_image_base64"], "optional": []},
                    },
                    "lora_fields": ["lora_style", "lora_paths", "lora_scales"],
                    "allowed_quantize": sorted(ALLOWED_QUANTIZE),
                    "default_steps": DEFAULT_STEPS,
                    "third_party_model_support": {
                        "supported": True,
                        "requires_base_model": True,
                    },
                }
            },
        }

    @app.post("/v1/images/generations", dependencies=[Depends(_require_auth)], status_code=202)
    def post_image_generation(body: ImageGenerationRequest, request: Request):
        settings: Settings = request.app.state.settings

        mode = (body.mode or "txt2img").strip()
        if mode not in {"txt2img", "img2img", "fill", "depth", "controlnet", "redux", "upscale"}:
            raise HTTPException(status_code=400, detail=f"Unsupported mode: {mode}")

        prompt = body.prompt.strip()
        negative_prompt = body.negative_prompt.strip() if body.negative_prompt else None
        model = body.model.strip()
        base_model = body.base_model.strip() if body.base_model else None

        lora_style = body.lora_style.strip() if body.lora_style else None
        lora_paths, lora_scales = _normalize_loras(body.lora_paths, body.lora_scales)

        if not prompt:
            raise HTTPException(status_code=400, detail="Prompt is required")
        if not model:
            raise HTTPException(status_code=400, detail="Model is required")

        _validate_model_request(model, base_model)
        _validate_quantize(body.quantize)

        steps = body.steps if body.steps is not None else DEFAULT_STEPS.get(model, 4)

        width = body.width
        height = body.height
        if mode == "txt2img":
            width = 1024 if width is None else width
            height = 1024 if height is None else height

        tmp_paths: list[str] = []

        req = {
            "mode": mode,
            "prompt": prompt,
            "negative_prompt": negative_prompt,
            "model": model,
            "base_model": base_model,
            "lora_style": lora_style,
            "lora_paths": lora_paths,
            "lora_scales": lora_scales,
            "steps": steps,
            "seed": body.seed,
            "quantize": body.quantize,
            "guidance": body.guidance,
            "low_ram": body.low_ram,
        }

        if width is not None:
            req["width"] = width
        if height is not None:
            req["height"] = height

        try:
            if mode == "img2img":
                if not body.image_base64:
                    raise HTTPException(status_code=400, detail="image_base64 is required for img2img")
                rel = _write_base64_image_to_tmp(settings.storage_dir, body.image_base64, prefix="image")
                tmp_paths.append(rel)
                req["image_path"] = rel
                body.image_base64 = None
                if body.image_strength is not None:
                    req["image_strength"] = body.image_strength

            if mode == "fill":
                if not body.image_base64:
                    raise HTTPException(status_code=400, detail="image_base64 is required for fill")
                if not body.masked_image_base64:
                    raise HTTPException(status_code=400, detail="masked_image_base64 is required for fill")
                image_rel = _write_base64_image_to_tmp(settings.storage_dir, body.image_base64, prefix="image")
                tmp_paths.append(image_rel)
                mask_rel = _write_base64_image_to_tmp(settings.storage_dir, body.masked_image_base64, prefix="mask")
                tmp_paths.append(mask_rel)
                req["image_path"] = image_rel
                req["masked_image_path"] = mask_rel
                body.image_base64 = None
                body.masked_image_base64 = None

            if mode == "depth":
                if not body.image_base64:
                    raise HTTPException(status_code=400, detail="image_base64 is required for depth")
                image_rel = _write_base64_image_to_tmp(settings.storage_dir, body.image_base64, prefix="image")
                tmp_paths.append(image_rel)
                req["image_path"] = image_rel
                body.image_base64 = None
                if body.depth_image_base64:
                    depth_rel = _write_base64_image_to_tmp(settings.storage_dir, body.depth_image_base64, prefix="depth")
                    tmp_paths.append(depth_rel)
                    req["depth_image_path"] = depth_rel
                    body.depth_image_base64 = None

            if mode in {"controlnet", "upscale"}:
                if not body.controlnet_image_base64:
                    raise HTTPException(status_code=400, detail="controlnet_image_base64 is required")
                ctrl_rel = _write_base64_image_to_tmp(settings.storage_dir, body.controlnet_image_base64, prefix="control")
                tmp_paths.append(ctrl_rel)
                req["controlnet_image_path"] = ctrl_rel
                body.controlnet_image_base64 = None
                if body.controlnet_strength is not None:
                    req["controlnet_strength"] = body.controlnet_strength

            if mode == "redux":
                images = body.redux_images_base64 or []
                if not images:
                    raise HTTPException(status_code=400, detail="redux_images_base64 is required")
                redux_paths: list[str] = []
                for idx, img in enumerate(images):
                    rel = _write_base64_image_to_tmp(settings.storage_dir, img, prefix=f"redux_{idx}")
                    tmp_paths.append(rel)
                    redux_paths.append(rel)
                req["redux_image_paths"] = redux_paths
                body.redux_images_base64 = None
                if body.redux_image_strengths is not None:
                    req["redux_image_strengths"] = [float(s) for s in body.redux_image_strengths]
        except HTTPException:
            for rel in tmp_paths:
                _safe_unlink_tmp(settings.storage_dir, rel)
            raise

        task_id = str(uuid.uuid4())
        try:
            db_create_task(settings.db_path, task_id=task_id, task_type="image.generate", request=req)
        except Exception as exc:
            for rel in tmp_paths:
                _safe_unlink_tmp(settings.storage_dir, rel)
            raise HTTPException(status_code=500, detail="Failed to enqueue task") from exc

        return {
            "api_version": settings.api_version,
            "time": utc_now_iso(),
            "task_id": task_id,
        }

    @app.get("/v1/tasks/{task_id}", dependencies=[Depends(_require_auth)])
    def get_task_status(task_id: str, request: Request):
        settings: Settings = request.app.state.settings
        task = get_task(settings.db_path, task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")

        result = None
        asset_id = task.get("result_asset_id")
        if asset_id:
            result = {
                "asset_id": asset_id,
                "download_url": f"/v1/assets/{asset_id}/download",
            }

        return {
            "api_version": settings.api_version,
            "time": utc_now_iso(),
            "task_id": task["task_id"],
            "status": task["status"],
            "stage": task["stage"],
            "progress": task["progress"],
            "error": task["error"],
            "result": result,
        }

    @app.get("/v1/assets/{asset_id}", dependencies=[Depends(_require_auth)])
    def get_asset_metadata(asset_id: str, request: Request):
        settings: Settings = request.app.state.settings
        asset = get_asset(settings.db_path, asset_id)
        if not asset:
            raise HTTPException(status_code=404, detail="Asset not found")

        return {
            "api_version": settings.api_version,
            "time": utc_now_iso(),
            "asset_id": asset["asset_id"],
            "type": asset["type"],
            "path": asset["path"],
            "created_at": asset["created_at"],
            "metadata": asset["metadata"],
        }

    @app.get("/v1/assets/{asset_id}/download", dependencies=[Depends(_require_auth)])
    def download_asset(asset_id: str, request: Request):
        settings: Settings = request.app.state.settings
        asset = get_asset(settings.db_path, asset_id)
        if not asset:
            raise HTTPException(status_code=404, detail="Asset not found")

        stored = Path(asset["path"])
        abs_path = stored if stored.is_absolute() else (settings.storage_dir / stored)
        abs_path = abs_path.resolve()

        storage_root = settings.storage_dir.resolve()
        try:
            abs_path.relative_to(storage_root)
        except ValueError:
            raise HTTPException(status_code=500, detail="Invalid asset path")

        if not abs_path.exists():
            raise HTTPException(status_code=404, detail="Asset file missing")

        return FileResponse(path=abs_path, media_type=asset["type"], filename=abs_path.name)

    return app

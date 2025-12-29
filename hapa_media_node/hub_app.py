from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

import anyio
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse

from .auth import env_truthy, verify_request_token
from .db import utc_now_iso
from .hub_config import HubNode, HubSettings, load_hub_settings


def _require_auth(request: Request) -> None:
    settings: HubSettings = request.app.state.settings
    allow_query_token = env_truthy(os.environ.get("HAPA_MEDIA_HUB_ALLOW_QUERY_TOKEN")) or env_truthy(
        os.environ.get("HAPA_MEDIA_ALLOW_QUERY_TOKEN")
    )
    verify_request_token(request, settings.token, allow_query_token=allow_query_token)


def _parse_composite_id(value: str) -> tuple[str, str]:
    value = (value or "").strip()
    if not value or ":" not in value:
        raise HTTPException(status_code=400, detail="Invalid id")

    node_id, inner = value.split(":", 1)
    node_id = node_id.strip()
    inner = inner.strip()
    if not node_id or not inner:
        raise HTTPException(status_code=400, detail="Invalid id")
    return node_id, inner


def _node_by_id(settings: HubSettings, node_id: str) -> HubNode:
    for n in settings.nodes:
        if n.node_id == node_id:
            return n
    raise HTTPException(status_code=404, detail="Unknown node")


def _http_json(
    method: str,
    url: str,
    *,
    token: str,
    body: Optional[bytes],
    content_type: Optional[str] = None,
    timeout_seconds: float = 30.0,
) -> tuple[int, dict[str, Any]]:
    headers: dict[str, str] = {"Authorization": f"Bearer {token}"}
    if body is not None:
        headers["Content-Type"] = content_type or "application/json"

    req = urllib.request.Request(url=url, method=method, data=body, headers=headers)

    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as res:
            raw = res.read()
            data = json.loads(raw.decode("utf-8")) if raw else {}
            return int(res.status), data
    except urllib.error.HTTPError as exc:
        raw = exc.read() if hasattr(exc, "read") else b""
        text = raw.decode("utf-8", errors="replace")
        detail: Any = text
        try:
            parsed = json.loads(text) if text else {}
            if isinstance(parsed, dict) and "detail" in parsed:
                detail = parsed["detail"]
            else:
                detail = parsed
        except Exception:
            detail = text

        raise HTTPException(status_code=int(exc.code), detail=detail)
    except urllib.error.URLError as exc:
        raise HTTPException(status_code=503, detail=f"Node unavailable: {exc}")


def _http_stream(
    url: str,
    *,
    token: str,
    timeout_seconds: float = 30.0,
) -> tuple[Any, str, dict[str, str]]:
    headers: dict[str, str] = {"Authorization": f"Bearer {token}"}
    req = urllib.request.Request(url=url, method="GET", headers=headers)

    try:
        res = urllib.request.urlopen(req, timeout=timeout_seconds)
    except urllib.error.HTTPError as exc:
        raw = exc.read() if hasattr(exc, "read") else b""
        text = raw.decode("utf-8", errors="replace")
        raise HTTPException(status_code=int(exc.code), detail=text)
    except urllib.error.URLError as exc:
        raise HTTPException(status_code=503, detail=f"Node unavailable: {exc}")

    content_type = str(res.headers.get("Content-Type") or "application/octet-stream")
    extra_headers: dict[str, str] = {}

    cd = res.headers.get("Content-Disposition")
    if cd:
        extra_headers["Content-Disposition"] = str(cd)

    return res, content_type, extra_headers


def _get_node_caps(app: FastAPI, node: HubNode) -> tuple[bool, Optional[dict[str, Any]], Optional[Any]]:
    now = time.time()
    ttl = float(app.state.caps_ttl_seconds)

    with app.state.caps_lock:
        cached = app.state.caps_cache.get(node.node_id)
        if cached is not None:
            age = now - float(cached.get("time") or 0.0)
            if age >= 0.0 and age < ttl:
                return bool(cached.get("ok")), cached.get("capabilities"), cached.get("error")

    try:
        _, caps = _http_json(
            "GET",
            node.base_url + "/capabilities",
            token=node.token,
            body=None,
            timeout_seconds=float(app.state.node_timeout_seconds),
        )
        record: dict[str, Any] = {"time": now, "ok": True, "capabilities": caps, "error": None}
    except HTTPException as exc:
        record = {"time": now, "ok": False, "capabilities": None, "error": exc.detail}

    with app.state.caps_lock:
        app.state.caps_cache[node.node_id] = record

    return bool(record.get("ok")), record.get("capabilities"), record.get("error")


def _mark_node_unhealthy(app: FastAPI, node: HubNode, error: Any) -> None:
    now = time.time()
    record: dict[str, Any] = {"time": now, "ok": False, "capabilities": None, "error": error}
    with app.state.caps_lock:
        app.state.caps_cache[node.node_id] = record


def _eligible_nodes_for_mode(app: FastAPI, mode: str) -> list[HubNode]:
    settings: HubSettings = app.state.settings
    mode = (mode or "txt2img").strip() or "txt2img"

    eligible: list[HubNode] = []
    supported_modes: set[str] = set()

    for node in settings.nodes:
        ok, caps, _ = _get_node_caps(app, node)
        if not ok or not caps:
            continue
        image = ((caps.get("modalities") or {}).get("image") or {})
        modes = image.get("modes") or []
        if isinstance(modes, list):
            supported_modes.update([str(m) for m in modes])
            if mode in modes:
                eligible.append(node)

    if not eligible:
        if supported_modes and mode not in supported_modes:
            raise HTTPException(status_code=400, detail=f"Unsupported mode: {mode}")
        raise HTTPException(status_code=503, detail="No eligible nodes available")

    return eligible


def _choose_node(app: FastAPI, mode: str) -> HubNode:
    eligible = _eligible_nodes_for_mode(app, mode)

    if len(eligible) == 1:
        return eligible[0]

    with app.state.rr_lock:
        idx = app.state.rr_index % len(eligible)
        app.state.rr_index += 1

    return eligible[idx]


@asynccontextmanager
async def _lifespan(app: FastAPI):
    settings = load_hub_settings()
    app.state.settings = settings
    app.state.rr_index = 0
    app.state.rr_lock = threading.Lock()

    app.state.node_timeout_seconds = float(os.environ.get("HAPA_MEDIA_HUB_NODE_TIMEOUT_SECONDS", "30"))
    app.state.caps_ttl_seconds = float(os.environ.get("HAPA_MEDIA_HUB_CAPS_TTL_SECONDS", "5"))
    app.state.caps_cache = {}
    app.state.caps_lock = threading.Lock()

    if settings.token_is_generated:
        print(f"[hapa-media-hub] Generated token: {settings.token}")

    yield


def create_app() -> FastAPI:
    app = FastAPI(lifespan=_lifespan)

    index_path = Path(__file__).parent / "web" / "index.html"

    @app.get("/")
    def get_index():
        return FileResponse(index_path)

    @app.get("/health")
    def get_health(request: Request):
        settings: HubSettings = request.app.state.settings
        return {
            "ok": True,
            "service": settings.service_name,
            "api_version": settings.api_version,
            "time": utc_now_iso(),
        }

    @app.get("/capabilities", dependencies=[Depends(_require_auth)])
    def get_capabilities(request: Request):
        settings: HubSettings = request.app.state.settings
        engines: set[str] = set()
        models: set[str] = set()
        modes: set[str] = set()
        features: set[str] = set()
        input_fields_base64: set[str] = set()

        nodes: dict[str, Any] = {}
        for node in settings.nodes:
            ok, caps, error = _get_node_caps(request.app, node)
            if ok and caps:
                nodes[node.node_id] = {"ok": True, "capabilities": caps}

                image = ((caps.get("modalities") or {}).get("image") or {})
                if isinstance(image, dict):
                    for v in list(image.get("engines") or []):
                        engines.add(str(v))
                    for v in list(image.get("models") or []):
                        models.add(str(v))
                    for v in list(image.get("modes") or []):
                        modes.add(str(v))
                    for v in list(image.get("features") or []):
                        features.add(str(v))
                    for v in list(image.get("input_fields_base64") or []):
                        input_fields_base64.add(str(v))
            else:
                nodes[node.node_id] = {"ok": False, "error": error}

        return {
            "api_version": settings.api_version,
            "time": utc_now_iso(),
            "service": settings.service_name,
            "modalities": {
                "image": {
                    "engines": sorted(engines),
                    "models": sorted(models),
                    "modes": sorted(modes),
                    "features": sorted(features),
                    "input_fields_base64": sorted(input_fields_base64),
                }
            },
            "nodes": nodes,
        }

    @app.post("/v1/images/generations", dependencies=[Depends(_require_auth)], status_code=202)
    async def post_image_generation(request: Request):
        raw = await request.body()

        mode = "txt2img"
        payload: Any = None
        try:
            payload = json.loads(raw) if raw else {}
            mode = str(payload.get("mode") or "txt2img").strip() or "txt2img"
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid JSON")
        finally:
            if isinstance(payload, dict):
                payload.clear()

        try:
            eligible = await anyio.to_thread.run_sync(_eligible_nodes_for_mode, request.app, mode)

            if len(eligible) == 1:
                attempt_nodes = eligible
            else:
                with request.app.state.rr_lock:
                    idx = request.app.state.rr_index % len(eligible)
                    request.app.state.rr_index += 1
                attempt_nodes = eligible[idx:] + eligible[:idx]

            for i, node in enumerate(attempt_nodes):

                def _call_node() -> dict[str, Any]:
                    _, data = _http_json(
                        "POST",
                        node.base_url + "/v1/images/generations",
                        token=node.token,
                        body=raw,
                        content_type=request.headers.get("content-type"),
                        timeout_seconds=float(request.app.state.node_timeout_seconds),
                    )
                    return data

                try:
                    data = await anyio.to_thread.run_sync(_call_node)
                    task_id = data.get("task_id")
                    if not task_id:
                        raise HTTPException(status_code=502, detail="Node response missing task_id")

                    return {
                        "api_version": "v1",
                        "time": utc_now_iso(),
                        "task_id": f"{node.node_id}:{task_id}",
                    }
                except HTTPException as exc:
                    retryable = int(exc.status_code) >= 500
                    if not retryable or i == (len(attempt_nodes) - 1):
                        raise
                    await anyio.to_thread.run_sync(_mark_node_unhealthy, request.app, node, exc.detail)
                except Exception as exc:
                    if i == (len(attempt_nodes) - 1):
                        raise HTTPException(status_code=502, detail=str(exc))
                    await anyio.to_thread.run_sync(_mark_node_unhealthy, request.app, node, str(exc))

            raise HTTPException(status_code=503, detail="No eligible nodes available")
        finally:
            del raw

    @app.get("/v1/tasks/{task_id}", dependencies=[Depends(_require_auth)])
    def get_task_status(task_id: str, request: Request):
        settings: HubSettings = request.app.state.settings
        node_id, inner = _parse_composite_id(task_id)
        node = _node_by_id(settings, node_id)

        _, data = _http_json(
            "GET",
            node.base_url + f"/v1/tasks/{inner}",
            token=node.token,
            body=None,
            timeout_seconds=float(request.app.state.node_timeout_seconds),
        )

        result = data.get("result")
        if isinstance(result, dict):
            asset_id = result.get("asset_id")
            if asset_id:
                result["asset_id"] = f"{node_id}:{asset_id}"
                result["download_url"] = f"/v1/assets/{node_id}:{asset_id}/download"

        data["task_id"] = f"{node_id}:{data.get('task_id') or inner}"
        return data

    @app.get("/v1/assets/{asset_id}", dependencies=[Depends(_require_auth)])
    def get_asset_metadata(asset_id: str, request: Request):
        settings: HubSettings = request.app.state.settings
        node_id, inner = _parse_composite_id(asset_id)
        node = _node_by_id(settings, node_id)

        _, data = _http_json(
            "GET",
            node.base_url + f"/v1/assets/{inner}",
            token=node.token,
            body=None,
            timeout_seconds=float(request.app.state.node_timeout_seconds),
        )
        data["asset_id"] = f"{node_id}:{data.get('asset_id') or inner}"
        return data

    @app.get("/v1/assets/{asset_id}/download", dependencies=[Depends(_require_auth)])
    def download_asset(asset_id: str, request: Request):
        settings: HubSettings = request.app.state.settings
        node_id, inner = _parse_composite_id(asset_id)
        node = _node_by_id(settings, node_id)

        res, content_type, extra_headers = _http_stream(
            node.base_url + f"/v1/assets/{inner}/download",
            token=node.token,
            timeout_seconds=float(request.app.state.node_timeout_seconds),
        )

        def _iter_chunks():
            try:
                while True:
                    chunk = res.read(1024 * 256)
                    if not chunk:
                        break
                    yield chunk
            finally:
                try:
                    res.close()
                except Exception:
                    pass

        return StreamingResponse(_iter_chunks(), media_type=content_type, headers=extra_headers)

    return app

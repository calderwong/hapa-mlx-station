from __future__ import annotations

import asyncio
import hmac
import json
import secrets
import tempfile
import time
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import ValidationError

from .contract import CONTRACT, H3Job, PRESETS
from .service import ServiceError

PREFIX = "/v1/media/h3"
COOKIE = "hapa_h3_session"
STATIC = Path(__file__).parent / "web"


def service(request):
    return request.app.state.h3


def authority(request: Request):
    settings = service(request).settings
    host = request.headers.get("host", "")
    allowed = {f"127.0.0.1:{settings.port}", f"[::1]:{settings.port}"}
    if request.client is None or request.client.host not in {"127.0.0.1", "::1"} or host not in allowed:
        raise ServiceError("loopback_required", "Use this service on its configured literal loopback address", 403)
    return "http://" + host


def browser_intent(request: Request):
    origin = authority(request)
    if request.headers.get("origin") != origin or request.headers.get("sec-fetch-site") != "same-origin":
        raise ServiceError("same_origin_required", "This browser action requires the first-party origin", 403)


def sessions(request):
    if not hasattr(request.app.state, "h3_sessions"):
        request.app.state.h3_sessions = {}
    store = request.app.state.h3_sessions
    for ident, value in list(store.items()):
        if value["expires"] <= time.monotonic():
            store.pop(ident, None)
    return store


def authenticated(request: Request):
    authority(request)
    expected = service(request).settings.token
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer ") and hmac.compare_digest(auth[7:], expected):
        return
    session = sessions(request).get(request.cookies.get(COOKIE))
    if not session:
        raise ServiceError("auth_required", "Authentication required before dispatch", 401)
    if request.method not in {"GET", "HEAD"}:
        browser_intent(request)
        if not hmac.compare_digest(request.headers.get("x-hapa-csrf", ""), session["csrf"]):
            raise ServiceError("csrf_required", "Browser request lacks its session CSRF token", 403)


async def read_bounded(request: Request, limit=65536):
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            raise ServiceError("body_too_large", "Request exceeds its byte limit", 413)
    return bytes(body)


def install_routes(app):
    @app.exception_handler(ServiceError)
    async def service_error(_request, error):
        return JSONResponse({"ok": False, "error": {"code": error.code, "message": str(error)}}, status_code=error.status)

    @app.get("/media/h3")
    def ui():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/media/h3/static/{name}")
    def static(name: str):
        if name not in {"app.js", "style.css", "hapa-neon.css", "hapa-card.css", "hapa-transitions.css"}:
            raise ServiceError("not_found", "Static asset not found", 404)
        return FileResponse(STATIC / name)

    @app.post(PREFIX + "/session")
    async def session(request: Request):
        browser_intent(request)
        if request.headers.get("x-hapa-intent") != "first-party-ui" or await read_bounded(request, 0):
            raise ServiceError("intent_required", "Session bootstrap requires an empty first-party request", 403)
        store = sessions(request)
        ident = request.cookies.get(COOKIE)
        if ident not in store:
            if len(store) >= 32:
                raise ServiceError("session_limit", "Browser session limit reached", 429)
            ident = secrets.token_urlsafe(32)
            store[ident] = {"csrf": secrets.token_urlsafe(24), "expires": time.monotonic() + 3600}
        remaining = max(1, int(store[ident]["expires"] - time.monotonic()))
        response = JSONResponse({"ok": True, "csrf": store[ident]["csrf"], "expires_in": remaining})
        response.set_cookie(COOKIE, ident, max_age=remaining, httponly=True, samesite="strict", path="/")
        response.headers["Cache-Control"] = "no-store"
        return response

    router = APIRouter(prefix=PREFIX, dependencies=[Depends(authenticated)])

    @router.get("/doctor")
    def doctor(request: Request):
        return service(request).doctor()

    @router.get("/schema")
    def schema():
        return {"contract_version": CONTRACT, "job_schema": H3Job.model_json_schema(), "presets": PRESETS,
                "input_limits": {"bytes": 512 * 1024**2, "duration_seconds": 60},
                "modes": ["text", "keyframes", "reference"]}

    @router.get("/node")
    def node():
        return {"contract_version": "hapa.pipeline.node.v1", "id": "hapa.media.h3", "owner": "hapa-media-node",
                "label": "MiniMax H3", "inputs": {"job": {"schema_url": PREFIX + "/schema"}},
                "invoke": {"method": "POST", "path": PREFIX + "/jobs", "idempotency_header": "Idempotency-Key"},
                "observe": {"method": "GET", "path": PREFIX + "/jobs/{job_id}"},
                "cancel": {"method": "POST", "path": PREFIX + "/jobs/{job_id}/cancel"},
                "outputs": {"artifact": {"contract_version": "hapa.media.artifact.v1", "kind": "video"}},
                "terminal_statuses": ["succeeded", "failed", "cancelled", "interrupted"]}

    @router.post("/inputs", status_code=201)
    async def upload(request: Request, kind: str = Query(pattern="^(image|video|audio)$")):
        svc = service(request)
        length = request.headers.get("content-length")
        if length and int(length) > 512 * 1024**2:
            raise ServiceError("input_size", "Input exceeds 512 MiB", 413)
        if not hasattr(request.app.state, "h3_uploads"):
            request.app.state.h3_uploads = asyncio.Semaphore(2)
        async with request.app.state.h3_uploads:
            with tempfile.TemporaryDirectory(prefix="upload-", dir=svc.root) as directory:
                path = Path(directory) / "input"
                size = 0
                with path.open("wb") as target:
                    async for chunk in request.stream():
                        size += len(chunk)
                        if size > 512 * 1024**2:
                            raise ServiceError("input_size", "Input exceeds 512 MiB", 413)
                        target.write(chunk)
                return await asyncio.to_thread(svc.import_file, path, kind)

    async def parse_job(request):
        try:
            return H3Job.model_validate_json(await read_bounded(request))
        except ValidationError as error:
            raise ServiceError("invalid_job", str(error), 422) from error

    model_schema = H3Job.model_json_schema()
    definitions = model_schema.pop("$defs", {})
    def inline_schema(value):
        # OpenAPI's document root differs from the standalone JSON Schema root.
        if isinstance(value, list):
            return [inline_schema(item) for item in value]
        if isinstance(value, dict):
            if "$ref" in value:
                return inline_schema(definitions[value["$ref"].rsplit("/", 1)[-1]])
            return {key: inline_schema(item) for key, item in value.items()}
        return value
    body_schema = {"requestBody": {"required": True, "content": {"application/json": {"schema": inline_schema(model_schema)}}}}

    @router.post("/validate", openapi_extra=body_schema)
    async def validate(request: Request):
        return await asyncio.to_thread(service(request).submit, await parse_job(request), None, True)

    @router.post("/jobs", status_code=202, openapi_extra=body_schema)
    async def submit(request: Request):
        job = await parse_job(request)
        return await asyncio.to_thread(service(request).submit, job, request.headers.get("idempotency-key"))

    @router.get("/jobs")
    def list_jobs(request: Request, limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0)):
        return service(request).list(limit, offset)

    @router.get("/jobs/{ident}")
    def get_job(ident: UUID, request: Request):
        return service(request).get(str(ident))

    @router.post("/jobs/{ident}/cancel")
    def cancel(ident: UUID, request: Request):
        return service(request).cancel(str(ident))

    @router.get("/jobs/{ident}/events")
    def events(ident: UUID, request: Request, after: int = Query(default=0, ge=0)):
        return {"events": service(request).events(str(ident), after)}

    @router.get("/jobs/{ident}/log")
    def log(ident: UUID, request: Request):
        svc = service(request)
        svc.get(str(ident))
        path = svc.root / str(ident) / "backend.log"
        if not path.is_file():
            return PlainTextResponse("No backend output yet.")
        with path.open("rb") as source:
            source.seek(max(0, path.stat().st_size - 65536))
            return PlainTextResponse(source.read().decode("utf-8", errors="replace"))

    @router.get("/assets/{ident}/download")
    def download(ident: UUID, request: Request):
        path, record = service(request).asset_path(str(ident))
        return FileResponse(path, media_type=record["type"], filename=path.name)

    @router.get("/assets/{ident}")
    def asset(ident: UUID, request: Request):
        _, record = service(request).asset_path(str(ident))
        return record

    @router.get("/jobs/{ident}/handoff")
    def handoff(ident: UUID, request: Request):
        record = service(request).get(str(ident))
        if not record["artifact"]:
            raise ServiceError("artifact_not_ready", "This job has no completed artifact", 409)
        origin = authority(request)
        artifact = record["artifact"]
        return {"contract_version": "hapa.media.handoff.v1", "artifact": artifact,
                "source_node": {"id": "hapa.media.h3", "base_url": origin},
                "media_url": origin + artifact["download_url"], "authentication": "local-session-or-bearer",
                "clip": {"src": origin + artifact["download_url"], "start_frame": 0,
                         "duration_in_frames": artifact["frames"], "fps": artifact["fps"]},
                "reference_input": {"asset_id": artifact["asset_id"], "kind": "video"}}

    @router.get("/docs")
    def docs():
        return PlainTextResponse((Path(__file__).parents[2] / "docs/h3/README.md").read_text())

    app.include_router(router)

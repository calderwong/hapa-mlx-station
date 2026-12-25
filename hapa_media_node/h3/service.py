from __future__ import annotations

import fcntl
import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from PIL import Image

from ..config import Settings
from ..db import create_asset, get_asset, init_db, utc_now_iso
from .backends import BackendRegistry, GenerationContext, default_registry
from .contract import CONTRACT, H3Job, InputAsset, PRESETS
from .process import Cancelled, capture, run_owned

TERMINAL = {"succeeded", "failed", "cancelled", "interrupted"}


class ServiceError(Exception):
    def __init__(self, code: str, message: str, status=400):
        super().__init__(message)
        self.code, self.status = code, status


def digest_file(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def probe(path: Path):
    binary = shutil.which("ffprobe")
    if not binary:
        raise ServiceError("ffprobe_missing", "Install FFmpeg before using media jobs", 503)
    try:
        return json.loads(capture([binary, "-v", "error", "-protocol_whitelist", "file,pipe", "-show_format",
                                  "-show_streams", "-of", "json", str(path)], cwd=path.parent))
    except (RuntimeError, ValueError, TimeoutError) as e:
        raise ServiceError("invalid_media", "Media could not be decoded by ffprobe") from e


class H3Service:
    def __init__(self, settings: Settings, registry: BackendRegistry | None = None):
        if os.environ.get("HAPA_H3_ROLE") == "backend":
            raise RuntimeError("Backend processes cannot start the Hapa service")
        self.settings = settings
        self.root = settings.storage_dir / "h3"
        self.root.mkdir(parents=True, exist_ok=True)
        # Optional mounted media store; metadata and queue stay in the local root.
        self.media_root = Path(os.environ["HAPA_H3_MEDIA_ROOT"]).resolve() if os.environ.get("HAPA_H3_MEDIA_ROOT") else None
        self.media_mount = Path(os.environ["HAPA_H3_MEDIA_MOUNT"]).resolve() if os.environ.get("HAPA_H3_MEDIA_MOUNT") else None
        self.require_media_store()
        self.artifacts = self.media_root / "artifacts" if self.media_root else settings.artifacts_dir
        self.artifacts.mkdir(parents=True, exist_ok=True)
        settings.artifacts_dir.mkdir(parents=True, exist_ok=True)
        init_db(settings.db_path)
        self.database = self.root / "jobs.sqlite3"
        self.registry = registry or default_registry()
        self.stop_event = threading.Event()
        self.cancel_event = threading.Event()
        self.mutex = threading.RLock()
        self.active_id = None
        self.worker = None
        self.lock_file = None
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, key TEXT UNIQUE, digest TEXT NOT NULL,
                    request TEXT NOT NULL, execution TEXT NOT NULL, status TEXT NOT NULL,
                    stage TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    started_at TEXT, finished_at TEXT, error TEXT, artifact TEXT
                );
                CREATE TABLE IF NOT EXISTS events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL, time TEXT NOT NULL,
                    status TEXT NOT NULL, stage TEXT NOT NULL
                );
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.database, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def require_media_store(self):
        if self.media_root and (not self.media_mount or not self.media_mount.is_mount()
                or not self.media_root.is_relative_to(self.media_mount)
                or not self.media_root.is_dir()):
            raise ServiceError("media_store_unavailable", "Configured mounted media store is unavailable; no local fallback", 503)

    def recorded_path(self, path):
        return str(path.relative_to(self.settings.storage_dir)) if path.is_relative_to(self.settings.storage_dir) else str(path)

    def start(self):
        self.lock_file = (self.root / "worker.lock").open("a+")
        try:
            fcntl.flock(self.lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.lock_file.close()
            self.lock_file = None
            raise RuntimeError("An H3 worker already owns this storage root") from None
        with self.connect() as db:
            rows = db.execute("SELECT id FROM jobs WHERE status IN ('running','cancelling')").fetchall()
        for row in rows:
            self.transition(row["id"], "interrupted", "interrupted", error={
                "code": "service_restarted", "message": "Service stopped during this job; reuse explicitly to retry"})
        self.worker = threading.Thread(target=self.run, name="hapa-h3-worker", daemon=False)
        self.worker.start()

    def close(self):
        with self.mutex:
            self.stop_event.set()
            self.cancel_event.set()
        if self.worker:
            self.worker.join(timeout=45)
            if self.worker.is_alive():
                raise RuntimeError("H3 worker cleanup did not finish; retain lock and inspect process ownership")
        if self.lock_file:
            fcntl.flock(self.lock_file, fcntl.LOCK_UN)
            self.lock_file.close()
            self.lock_file = None

    def doctor(self):
        backends = [b.doctor() for b in self.registry.backends.values()]
        tools = {k: shutil.which(k) for k in ("ffmpeg", "ffprobe")}
        worker_ready = bool(self.worker and self.worker.is_alive() and not self.stop_event.is_set())
        try:
            self.require_media_store()
            media_ready = True
        except ServiceError:
            media_ready = False
        return {"ok": worker_ready and media_ready and all(b["ok"] for b in backends) and all(tools.values()), "contract_version": CONTRACT,
                "backends": backends, "tools": tools, "queue_concurrency": 1,
                "worker_ready": worker_ready,
                "media_store_ready": media_ready,
                "storage_free_bytes": shutil.disk_usage(self.root).free,
                "presets": PRESETS, "generation_verified": self._has_real_generation()}

    def _has_real_generation(self):
        with self.connect() as db:
            return any(json.loads(row[0]).get("evidence_kind") == "model-inference"
                       for row in db.execute("SELECT execution FROM jobs WHERE status='succeeded'"))

    def import_file(self, path: Path, kind: str):
        """Accept only decoded media; publish a content-addressed immutable snapshot."""
        self.require_media_store()
        if path.stat().st_size > 512 * 1024 * 1024 or path.stat().st_size == 0:
            raise ServiceError("input_size", "Inputs must contain 1 byte through 512 MiB")
        info = {}
        if kind == "image":
            try:
                with Image.open(path) as im:
                    if im.format not in {"PNG", "JPEG", "WEBP"} or getattr(im, "n_frames", 1) != 1:
                        raise ValueError("Only still PNG, JPEG and WebP inputs are supported")
                    if im.width * im.height > 32_000_000 or min(im.size) < 32:
                        raise ValueError("Image dimensions exceed the admission limits")
                    info = {"width": im.width, "height": im.height}
                    suffix, media_type = {"PNG": (".png", "image/png"), "JPEG": (".jpg", "image/jpeg"),
                                          "WEBP": (".webp", "image/webp")}[im.format]
                    im.verify()
            except Exception as e:
                raise ServiceError("invalid_image", str(e)) from e
        elif kind in {"video", "audio"}:
            info = probe(path)
            streams = info.get("streams", [])
            videos = [s for s in streams if s.get("codec_type") == "video"]
            audios = [s for s in streams if s.get("codec_type") == "audio"]
            if (kind == "video" and not videos) or (kind == "audio" and (not audios or videos)):
                raise ServiceError("input_kind", "The decoded media does not match the requested input kind")
            duration = float(info.get("format", {}).get("duration", 0))
            if not 0 < duration <= 60:
                raise ServiceError("input_duration", "Reference media must be between 0 and 60 seconds")
            if any(s.get("width", 0) * s.get("height", 0) > 4096 * 2160 for s in videos):
                raise ServiceError("input_dimensions", "Reference video exceeds the 4K admission limit")
            fmt = info.get("format", {}).get("format_name", "")
            if kind == "video" and "mp4" not in fmt and "matroska" not in fmt:
                raise ServiceError("input_container", "Use MP4/MOV or WebM/MKV video")
            suffix, media_type = ((".mp4", "video/mp4") if "mp4" in fmt else (".mkv", "video/x-matroska")) if kind == "video" else (".audio", "application/octet-stream")
        else:
            raise ServiceError("input_kind", "Input kind must be image, video or audio")
        sha = digest_file(path)
        asset_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "hapa.media.input.v1/" + kind + "/" + sha))
        target = self.artifacts / (asset_id + suffix)
        metadata = {"contract_version": "hapa.media.input.v1", "sha256": sha, "kind": kind,
                    "bytes": path.stat().st_size, "probe": info, "origin": "local-import"}
        with self.mutex:
            existing = get_asset(self.settings.db_path, asset_id)
            if existing:
                existing_path, _ = self.asset_path(asset_id)
                if digest_file(existing_path) != sha:
                    raise ServiceError("input_changed", "Stored input digest mismatch", 409)
                return {"asset_id": asset_id, "kind": kind, "metadata": existing["metadata"]}
            shutil.copyfile(path, target)
            target.chmod(0o400)
            create_asset(self.settings.db_path, asset_id=asset_id, asset_type=media_type,
                         path=self.recorded_path(target), metadata=metadata)
        return {"asset_id": asset_id, "kind": kind, "metadata": metadata}

    def asset_path(self, asset_id: str):
        record = get_asset(self.settings.db_path, str(uuid.UUID(asset_id)))
        if not record:
            raise ServiceError("asset_not_found", "Media asset not found", 404)
        path = (self.settings.storage_dir / record["path"]).resolve()
        if self.media_root and path.is_relative_to(self.media_root):
            self.require_media_store()
        allowed = path.is_relative_to(self.settings.artifacts_dir.resolve()) or path.is_relative_to(self.artifacts.resolve())
        if not allowed or not path.is_file():
            raise ServiceError("asset_unavailable", "Artifact is missing or outside its owning store", 404)
        return path, record

    def validate_inputs(self, job: H3Job):
        inputs = {}
        for item in job.inputs():
            path, record = self.asset_path(str(item.asset_id))
            kind = record["metadata"].get("kind") or record["type"].split("/")[0]
            if kind != item.kind:
                raise ServiceError("input_kind", "Input asset kind does not match its recorded type")
            expected = record["metadata"].get("sha256")
            if expected and digest_file(path) != expected:
                raise ServiceError("input_changed", "An input changed after import; reimport before generation", 409)
            inputs[str(item.asset_id)] = path
        return inputs

    def submit(self, request: H3Job, key: str | None = None, dry_run=False):
        self.require_media_store()
        if key is not None and (not 1 <= len(key) <= 128 or not key.isascii()):
            raise ServiceError("idempotency_key", "Idempotency-Key must be 1–128 ASCII characters")
        raw = request.model_dump(mode="json")
        digest = hashlib.sha256(json.dumps(raw, sort_keys=True).encode()).hexdigest()
        # Resolve idempotency before checking current backend readiness.
        with self.mutex, self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if key:
                old = db.execute("SELECT * FROM jobs WHERE key=?", (key,)).fetchone()
                if old:
                    if old["digest"] != digest:
                        raise ServiceError("idempotency_conflict", "Key was used for a different request", 409)
                    return self.public(old)
            try:
                backend = self.registry.resolve(request.backend)
            except ValueError as e:
                raise ServiceError("backend_unavailable", str(e), 422) from e
            job = request.resolved(secrets.randbelow(2147483648))
            self.validate_inputs(job)
            if job.parent_job_id:
                self.get(str(job.parent_job_id))
            execution = backend.describe(job)
            if dry_run:
                return {"ok": True, "dry_run": True, "request": job.model_dump(mode="json"),
                        "execution": execution, "backend_health": backend.doctor()}
            try:
                backend.validate(job)
            except RuntimeError as error:
                raise ServiceError("backend_not_ready", str(error), 503) from error
            if not shutil.which("ffprobe") or not shutil.which("ffmpeg"):
                raise ServiceError("media_tools_missing", "FFmpeg and ffprobe are required", 503)
            if shutil.disk_usage(self.media_root or self.root).free < 10 * 1024**3:
                raise ServiceError("disk_space", "At least 10 GiB free is required before dispatch", 507)
            queued = db.execute("SELECT count(*) FROM jobs WHERE status NOT IN ('succeeded','failed','cancelled','interrupted')").fetchone()[0]
            if queued >= 32:
                raise ServiceError("queue_full", "H3 queue has reached its 32-job admission limit", 429)
            ident, now = str(uuid.uuid4()), utc_now_iso()
            db.execute("INSERT INTO jobs(id,key,digest,request,execution,status,stage,created_at,updated_at) VALUES(?,?,?,?,?,'queued','queued',?,?)",
                       (ident, key, digest, json.dumps(job.model_dump(mode="json")), json.dumps(execution), now, now))
            db.execute("INSERT INTO events(job_id,time,status,stage) VALUES(?,?,'queued','queued')", (ident, now))
            db.commit()
        return self.get(ident)

    @staticmethod
    def public(row):
        record = dict(row)
        for key in ("request", "execution", "error", "artifact"):
            record[key] = json.loads(record[key]) if record[key] else None
        record.pop("digest", None)
        record.pop("key", None)
        record["progress"] = 1.0 if record["status"] == "succeeded" else None
        record["job_id"] = record.pop("id")
        record["contract_version"] = CONTRACT
        return record

    def get(self, ident):
        with self.connect() as db:
            row = db.execute("SELECT * FROM jobs WHERE id=?", (ident,)).fetchone()
        if not row:
            raise ServiceError("job_not_found", "Job not found", 404)
        return self.public(row)

    def list(self, limit=50, offset=0):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ? OFFSET ?", (limit, offset)).fetchall()
            total = db.execute("SELECT count(*) FROM jobs").fetchone()[0]
        return {"jobs": [self.public(row) for row in rows], "total": total}

    def events(self, ident, after=0):
        self.get(ident)
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM events WHERE job_id=? AND seq>? ORDER BY seq LIMIT 200", (ident, after))]

    def transition(self, ident, status, stage, *, error=None, artifact=None):
        with self.mutex, self.connect() as db:
            current = db.execute("SELECT status FROM jobs WHERE id=?", (ident,)).fetchone()[0]
            if current in TERMINAL:
                return
            now = utc_now_iso()
            db.execute("UPDATE jobs SET status=?,stage=?,updated_at=?,error=?,artifact=COALESCE(?,artifact),finished_at=? WHERE id=?",
                       (status, stage, now, json.dumps(error) if error else None, json.dumps(artifact) if artifact else None,
                        now if status in TERMINAL else None, ident))
            db.execute("INSERT INTO events(job_id,time,status,stage) VALUES(?,?,?,?)", (ident, now, status, stage))

    def cancel(self, ident):
        with self.mutex:
            job = self.get(ident)
            if job["status"] == "queued":
                self.transition(ident, "cancelled", "cancelled")
            elif job["status"] not in TERMINAL:
                self.transition(ident, "cancelling", "cancelling")
                if self.active_id == ident:
                    self.cancel_event.set()
            return self.get(ident)

    def claim(self):
        with self.mutex, self.connect() as db:
            if self.stop_event.is_set():
                return None
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
            if not row:
                return None
            now = utc_now_iso()
            db.execute("UPDATE jobs SET status='running',stage='preparing',started_at=?,updated_at=? WHERE id=?", (now, now, row["id"]))
            db.execute("INSERT INTO events(job_id,time,status,stage) VALUES(?,?,'running','preparing')", (row["id"], now))
            self.active_id = row["id"]
            self.cancel_event.clear()
            return self.public(row)

    def run(self):
        while not self.stop_event.is_set():
            record = self.claim()
            if record is None:
                self.stop_event.wait(0.25)
                continue
            ident = record["job_id"]
            directory = self.root / ident
            workdir = self.media_root / "jobs" / ident if self.media_root else directory
            output = workdir / "output.partial.mp4"
            try:
                self.require_media_store()
                directory.mkdir(mode=0o700, exist_ok=True)
                workdir.mkdir(mode=0o700, parents=True, exist_ok=True)
                job = H3Job.model_validate(record["request"])
                backend = self.registry.resolve(job.backend)
                if backend.describe(job) != record["execution"]:
                    raise ServiceError("backend_changed", "Backend/model revision changed after acceptance; reuse to create a new job")
                inputs = self.validate_inputs(job)
                (directory / "request.json").write_text(json.dumps(record, indent=2))
                with (directory / "backend.log").open("w") as log:
                    def write_log(text):
                        log.write(text)
                        log.flush()
                    def stage(value):
                        with self.mutex:
                            if self.get(ident)["status"] == "running":
                                self.transition(ident, "running", value)
                    context = GenerationContext(workdir, output, inputs, self.cancel_event, write_log, stage,
                                                self.lock_file.fileno() if self.lock_file else None)
                    backend.generate(job, context)
                if self.cancel_event.is_set():
                    raise Cancelled()
                stage("verifying")
                self.publish(ident, job, record["execution"], output)
            except Cancelled:
                self.transition(ident, "interrupted" if self.stop_event.is_set() else "cancelled", "interrupted" if self.stop_event.is_set() else "cancelled")
            except Exception as e:
                self.transition(ident, "failed", "failed", error={"code": getattr(e, "code", "generation_failed"), "message": str(e)[:2000]})
            finally:
                output.unlink(missing_ok=True)
                with self.mutex:
                    self.active_id = None

    def publish(self, ident: str, job: H3Job, execution: dict, output: Path):
        self.require_media_store()
        if not output.is_file() or output.stat().st_size == 0:
            raise ServiceError("missing_output", "Backend exited without a video")
        info = probe(output)
        videos = [s for s in info["streams"] if s.get("codec_type") == "video"]
        audios = [s for s in info["streams"] if s.get("codec_type") == "audio"]
        if not videos or (job.audio and not audios):
            raise ServiceError("invalid_output", "Output lacks requested video/audio streams")
        video = videos[0]
        if video.get("width") != job.width or video.get("height") != job.height:
            raise ServiceError("output_dimensions", "Backend returned different dimensions")
        duration = float(info["format"].get("duration", 0))
        if abs(duration - job.frames / job.fps) > 0.3:
            raise ServiceError("output_duration", "Backend returned a different duration")
        numerator, denominator = video.get("avg_frame_rate", "0/1").split("/")
        if not float(denominator) or abs(float(numerator) / float(denominator) - job.fps) > 0.01:
            raise ServiceError("output_fps", "Backend returned a different frame rate")
        if video.get("nb_frames") and int(video["nb_frames"]) != job.frames:
            raise ServiceError("output_frames", "Backend returned a different frame count")
        run_owned([shutil.which("ffmpeg"), "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file,pipe",
                   "-i", str(output), "-f", "null", "-"], cwd=output.parent, timeout=120,
                  cancel=self.cancel_event, on_output=lambda _: None)
        sha, asset_id = digest_file(output), str(uuid.uuid4())
        target = self.artifacts / (asset_id + ".mp4")
        sources = []
        for item in job.inputs():
            path, asset = self.asset_path(str(item.asset_id))
            sources.append(item.model_dump(mode="json") | {"sha256": digest_file(path)})
        artifact = {"contract_version": "hapa.media.artifact.v1", "artifact_id": asset_id, "asset_id": asset_id,
                    "uri": f"hapa://media/assets/{asset_id}", "kind": "video", "mime_type": "video/mp4",
                    "download_url": f"/v1/media/h3/assets/{asset_id}/download",
                    "station_download_url": f"/v1/media/h3/assets/{asset_id}/download" if self.media_root else f"/v1/assets/{asset_id}/download", "sha256": sha,
                    "bytes": output.stat().st_size, "width": job.width, "height": job.height,
                    "frames": job.frames, "fps": job.fps, "duration_seconds": duration,
                    "audio": bool(audios), "created_at": utc_now_iso(), "producer": "hapa-media-node/h3",
                    "job_id": ident, "request": job.model_dump(mode="json"), "execution": execution,
                    "lineage": {"parent_job_id": str(job.parent_job_id) if job.parent_job_id else None, "inputs": sources},
                    "custody": "station-external-artifact" if self.media_root else "station-local-artifact", "probe": info}
        with self.mutex:
            if self.cancel_event.is_set():
                raise Cancelled()
            os.replace(output, target)
            target.chmod(0o400)
            try:
                create_asset(self.settings.db_path, asset_id=asset_id, asset_type="video/mp4",
                             path=self.recorded_path(target), metadata=artifact)
            except Exception:
                target.unlink(missing_ok=True)
                raise
            (self.root / ident / "artifact.json").write_text(json.dumps(artifact, indent=2))
            self.transition(ident, "succeeded", "complete", artifact=artifact)
        return artifact

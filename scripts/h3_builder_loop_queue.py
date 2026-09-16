#!/usr/bin/env python3
"""Queue missing Hapa Avatar Builder image loops through the local H3 station.

The queue publishes through Avatar Builder's existing Echo Reference Loop Runs
contract. A completed job is attached by the immutable
``sourceImageRunId + sourceJobId`` pair; no Builder source store is rewritten.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sys
from typing import Any, Iterator
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
import h3_card_loops as card_loops


SCHEMA = "hapa.avatar-builder.local-h3-loop-queue.v1"
EVENT_SCHEMA = "hapa.avatar-builder.local-h3-loop-queue-event.v1"
PROVIDER = "hapa-media-node/local-minimax-h3"
MODEL = "Comfy-Org/MiniMax-H3-FL2VA"
QUEUE_TERMINAL = {"completed", "failed", "needs_motion_review", "superseded"}


def text(value: Any) -> str:
    return str(value or "").strip()


def list_value(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def strip_digest(value: Any) -> str:
    return text(value).removeprefix("sha256:")


def prefixed_digest(path: Path) -> str:
    return "sha256:" + card_loops.digest(path)


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def json_hash(value: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical_json(value).encode()).hexdigest()


def is_inside(parent: Path, candidate: Path) -> bool:
    try:
        candidate.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def append_event(manifest_path: Path, manifest: dict[str, Any], event_type: str,
                 job_id: str = "", details: dict[str, Any] | None = None) -> None:
    event = {
        "schemaVersion": EVENT_SCHEMA,
        "eventId": str(uuid.uuid4()),
        "at": card_loops.iso_now(),
        "runId": manifest["runId"],
        "jobId": job_id,
        "type": event_type,
        "details": details or {},
    }
    events_path = manifest_path.parent / "queue-events.ndjson"
    with events_path.open("a", encoding="utf-8") as output:
        output.write(json.dumps(event, ensure_ascii=False) + "\n")


@contextmanager
def exclusive_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError(f"Another local H3 queue worker owns {path}") from error
        try:
            yield
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def manifest_files(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    return sorted(path for path in root.glob("*/manifest.json") if path.is_file())


def completed_loop_keys(loop_runs_root: Path, exclude: Path | None = None) -> set[tuple[str, str]]:
    completed: set[tuple[str, str]] = set()
    for path in manifest_files(loop_runs_root):
        if exclude and path.resolve() == exclude.resolve():
            continue
        try:
            manifest = read_json(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        source_run_id = text(manifest.get("sourceImageRunId"))
        if not source_run_id:
            continue
        for job in list_value(manifest.get("jobs")):
            output = Path(text(job.get("outputPath"))).expanduser()
            if text(job.get("status")) == "completed" and output.is_file():
                completed.add((source_run_id, text(job.get("sourceJobId"))))
    return completed


def image_manifests(image_runs_root: Path) -> list[tuple[Path, dict[str, Any]]]:
    manifests = []
    for path in manifest_files(image_runs_root):
        try:
            manifest = read_json(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if text(manifest.get("runId")):
            manifests.append((path, manifest))
    return manifests


def source_manifest(image_runs_root: Path, run_id: str = "") -> tuple[Path, dict[str, Any]]:
    candidates = image_manifests(image_runs_root)
    if run_id:
        for path, manifest in candidates:
            if text(manifest.get("runId")) == run_id:
                return path, manifest
        raise ValueError(f"Avatar Builder image run not found: {run_id}")
    if not candidates:
        raise ValueError(f"No Avatar Builder image manifests found below {image_runs_root}")
    return max(candidates, key=lambda item: (
        text(item[1].get("updatedAt") or item[1].get("finishedAt") or item[1].get("createdAt")),
        item[0].stat().st_mtime,
    ))


def completed_image_jobs(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    return [job for job in list_value(manifest.get("jobs"))
            if text(job.get("status")) == "completed" and text(job.get("outputPath"))]


def scan_inventory(image_runs_root: Path, loop_runs_root: Path) -> dict[str, Any]:
    loop_keys = completed_loop_keys(loop_runs_root)
    runs = []
    for path, manifest in image_manifests(image_runs_root):
        run_id = text(manifest.get("runId"))
        images = completed_image_jobs(manifest)
        attached = [job for job in images if (run_id, text(job.get("id"))) in loop_keys]
        runs.append({
            "runId": run_id,
            "manifest": str(path),
            "completedImages": len(images),
            "attachedLoops": len(attached),
            "missingLoops": len(images) - len(attached),
            "provider": text(manifest.get("provider")),
            "mode": text(manifest.get("mode")),
        })
    runs.sort(key=lambda item: (item["missingLoops"], item["runId"]), reverse=True)
    return {
        "ok": True,
        "schemaVersion": "hapa.avatar-builder.local-h3-loop-inventory.v1",
        "imageRunsRoot": str(image_runs_root),
        "loopRunsRoot": str(loop_runs_root),
        "runs": runs,
        "totals": {
            "completedImages": sum(item["completedImages"] for item in runs),
            "attachedLoops": sum(item["attachedLoops"] for item in runs),
            "missingLoops": sum(item["missingLoops"] for item in runs),
        },
    }


def source_prompt(job: dict[str, Any]) -> str:
    return text(job.get("generationPrompt") or job.get("sourcePrompt") or job.get("prompt")
                or job.get("revisedPrompt") or job.get("originalPrompt"))


def automatic_motion(job: dict[str, Any]) -> str:
    searchable = " ".join([
        text(job.get("cardTitle")), text(job.get("referenceTitle")),
        text(job.get("reviewPrompt")), source_prompt(job),
    ]).lower()
    if any(word in searchable for word in ("rain", "water", "river", "ocean", "sea", "harbor", "mist")):
        return (
            "Water, rain, mist, and reflections already present form one unmistakable scene-wide cycle: a broad "
            "ripple or weather front travels across at least one third of the visible surface while existing hair, "
            "cloth, flame, or small floating details move several visible pixels along the same flow"
        )
    if any(word in searchable for word in ("tree", "forest", "leaf", "leaves", "foliage", "branch", "garden")):
        return (
            "A broad gust travels through the entire visible canopy or foliage mass from one side to the other, "
            "flexing major branches and moving leaf clusters in a readable wave; an existing light patch, loose "
            "cloth edge, feather, or particle trail crosses a clearly visible part of the scene"
        )
    if any(word in searchable for word in ("fire", "flame", "ember", "candle", "lantern", "glow", "golden light")):
        return (
            "Existing flames, embers, or practical light complete one strong rise-and-fall cycle; a bright reflection "
            "or light band travels across at least one third of the largest already-lit surface while existing smoke, "
            "hair, or fabric moves visibly"
        )
    if any(word in searchable for word in ("cloud", "sky", "wind", "storm", "banner", "flag", "cape", "robe")):
        return (
            "One clear wind cycle crosses the full composition: the largest existing cloud, banner, cape, robe, or "
            "hair mass travels roughly five percent of the frame width and returns while existing glints or particles "
            "trace the same direction"
        )
    return (
        "The largest already-visible environmental, fabric, hair, smoke, or particle element moves roughly five "
        "percent of the frame width in one readable cycle; one existing light or reflection travels across at least "
        "one third of its current surface. Do not invent a new mover"
    )


def motion_for_job(job: dict[str, Any], motion_specs: dict[str, Any]) -> tuple[str, str]:
    keys = [
        text(job.get("id")), text(job.get("cardId")), text(job.get("referenceId")),
        text(job.get("referenceTitle")), text(job.get("cardTitle")),
    ]
    for key in keys:
        spec = motion_specs.get(key)
        if isinstance(spec, dict):
            spec = spec.get("motion")
        if text(spec):
            return text(spec), key
    return automatic_motion(job), "automatic-scene-vocabulary"


def queue_job(source: dict[str, Any], source_run: dict[str, Any], config: dict[str, Any],
              motion_specs: dict[str, Any]) -> dict[str, Any]:
    image = Path(text(source.get("outputPath"))).expanduser().resolve()
    if not image.is_file():
        raise ValueError(f"Completed image job is missing its file: {image}")
    expected = strip_digest(source.get("outputSha256") or source.get("outputHash"))
    actual = card_loops.digest(image)
    if expected and expected != actual:
        raise ValueError(f"Source image digest changed for {source.get('id')}")
    width, height = card_loops.source_dimensions(image)
    canvas_width, canvas_height = card_loops.resolve_canvas(width, height, int(config["shortEdge"]))
    source_job_id = text(source.get("id"))
    card_id = text(source.get("cardId") or source.get("referenceId") or source_job_id)
    card_title = text(source.get("cardTitle") or source.get("referenceTitle") or card_id)
    summary = text(source.get("reviewPrompt") or source.get("memoryHook") or source.get("referenceTitle"))
    motion, motion_key = motion_for_job(source, motion_specs)
    stable_offset = int(hashlib.sha256(source_job_id.encode()).hexdigest()[:8], 16) % 1_000_000
    entry = {
        "card": {
            "id": f"builder-image:{source_run['runId']}:{source_job_id}",
            "revision_id": "sha256:" + actual,
            "title": card_title,
            "summary": summary[:1200],
        },
        "source": {
            "path": str(image),
            "sha256": actual,
            "width": width,
            "height": height,
            "origin": "hapa-avatar-builder/echo-reference-image-run",
            "source_job_id": source_job_id,
            "source_prompt": source_prompt(source),
        },
        "request": {
            "contract_version": "hapa.media.h3.job.v1",
            "prompt": card_loops.compile_prompt(
                {"id": card_id, "title": card_title, "summary": summary}, motion, source_prompt(source),
            ),
            "backend": "vpipe",
            "width": canvas_width,
            "height": canvas_height,
            "frames": 124,
            "fps": 24,
            "steps": int(config["steps"]),
            "seed": int(config["seed"]) + stable_offset,
            "audio": False,
            "references": [],
        },
        "loop": {
            "operation": "card-loop",
            "anchor": "first-frame",
            "duration_policy": "exact-five-source-conformed",
            "loop_finish": "source-overlay-fade",
            "prompt_version": card_loops.PROMPT_VERSION,
            "motion": motion,
        },
    }
    identity = json_hash({
        "sourceImageRunId": source_run["runId"], "sourceJobId": source_job_id,
        "sourceSha256": actual, "config": config, "motion": motion,
    })[7:23]
    return {
        "id": f"local-h3-loop:{identity}",
        "sourceRunId": source_run["runId"],
        "sourceJobId": source_job_id,
        "sourceImagePath": str(image),
        "sourceImageSha256": "sha256:" + actual,
        "songId": text(source.get("songId")),
        "songTitle": text(source.get("songTitle")),
        "trackNumber": int(source.get("trackNumber") or 0),
        "cardId": card_id,
        "cardTitle": card_title,
        "referenceId": text(source.get("referenceId")),
        "referenceTitle": text(source.get("referenceTitle")),
        "prompt": entry["request"]["prompt"],
        "promptHash": json_hash(entry["request"]["prompt"]),
        "motion": motion,
        "motionSource": motion_key,
        "status": "queued",
        "attemptCount": 0,
        "outputPath": "",
        "outputSha256": "",
        "error": "",
        "feedback": None,
        "h3Entry": entry,
    }


def queue_counts(manifest: dict[str, Any]) -> dict[str, int]:
    counts = {name: 0 for name in ("queued", "running", "completed", "needs_motion_review", "failed", "superseded")}
    for job in list_value(manifest.get("jobs")):
        status = text(job.get("status"))
        counts[status] = counts.get(status, 0) + 1
    counts["total"] = len(list_value(manifest.get("jobs")))
    return counts


def refresh_state(manifest: dict[str, Any]) -> None:
    counts = queue_counts(manifest)
    if counts.get("running"):
        state = "running"
    elif counts.get("queued"):
        state = "queued"
    elif counts.get("needs_motion_review") or counts.get("failed"):
        state = "attention-required"
    else:
        state = "complete"
    manifest["state"] = state
    manifest["counts"] = counts
    manifest["updatedAt"] = card_loops.iso_now()
    if state == "complete" and not manifest.get("finishedAt"):
        manifest["finishedAt"] = manifest["updatedAt"]


def seed_queue(args: argparse.Namespace) -> tuple[Path, dict[str, Any]]:
    loop_root = args.loop_runs_root.expanduser().resolve()
    with exclusive_lock(loop_root / ".local-h3-worker.lock"):
        return _seed_queue_unlocked(args)


def _seed_queue_unlocked(args: argparse.Namespace) -> tuple[Path, dict[str, Any]]:
    image_root = args.image_runs_root.expanduser().resolve()
    loop_root = args.loop_runs_root.expanduser().resolve()
    source_path, source_run = source_manifest(image_root, args.source_run_id)
    source_run_id = text(source_run.get("runId"))
    config = {
        "shortEdge": args.short_edge,
        "steps": args.steps,
        "seed": args.seed,
        "minActivePixelFraction": args.min_active_pixel_fraction,
        "sourceAnchorMinimumSsim": args.source_anchor_minimum_ssim,
    }
    motion_specs_path = args.motion_specs.expanduser().resolve() if args.motion_specs else None
    motion_specs = read_json(motion_specs_path) if motion_specs_path else {}
    config["motionSpecsHash"] = prefixed_digest(motion_specs_path) if motion_specs_path else ""
    config_hash = json_hash(config)[7:19]
    run_id = args.run_id or f"local-h3-{card_loops.slug(source_run_id)[:72]}-{config_hash}"
    manifest_path = loop_root / run_id / "manifest.json"
    if not is_inside(loop_root, manifest_path):
        raise ValueError("Queue manifest escaped the Avatar Builder loop-runs root")
    completed_elsewhere = completed_loop_keys(loop_root, exclude=manifest_path)
    candidates = [job for job in completed_image_jobs(source_run)
                  if (source_run_id, text(job.get("id"))) not in completed_elsewhere]
    if args.limit:
        candidates = candidates[:args.limit]
    if manifest_path.exists():
        manifest = read_json(manifest_path)
        if manifest.get("schemaVersion") != SCHEMA:
            raise ValueError("Existing queue uses an unsupported schema")
        if text(manifest.get("sourceImageRunId")) != source_run_id or manifest.get("configuration") != config:
            raise ValueError("Existing queue source/configuration does not match this seed request")
    else:
        manifest = {
            "schemaVersion": SCHEMA,
            "runId": run_id,
            "provider": PROVIDER,
            "model": MODEL,
            "mode": "local-h3-missing-loop-queue",
            "state": "queued",
            "createdAt": card_loops.iso_now(),
            "updatedAt": card_loops.iso_now(),
            "sourceImageRunId": source_run_id,
            "sourceImageManifest": str(source_path),
            "sourceImageManifestHash": prefixed_digest(source_path),
            "configuration": config,
            "custody": {
                "sourceImagesUnchanged": True,
                "previewVisibility": "visible-before-review",
                "generatedOutputIsIdentityTruth": False,
                "humanReviewRequired": True,
                "publicActivation": False,
                "canonPromotion": False,
                "mint": False,
            },
            "jobs": [],
        }
    jobs_by_source = {text(job.get("sourceJobId")): job for job in manifest["jobs"]}
    added = 0
    for source in candidates:
        source_job_id = text(source.get("id"))
        if source_job_id in jobs_by_source:
            continue
        manifest["jobs"].append(queue_job(source, source_run, config, motion_specs))
        added += 1
    for job in manifest["jobs"]:
        if (source_run_id, text(job.get("sourceJobId"))) in completed_elsewhere and job.get("status") != "completed":
            job["status"] = "superseded"
            job["error"] = "Another Avatar Builder loop run now owns this source image binding."
    manifest["jobs"].sort(key=lambda job: (
        int(job.get("trackNumber") or 0), text(job.get("songTitle")), text(job.get("cardTitle")), text(job.get("id")),
    ))
    refresh_state(manifest)
    atomic_write_json(manifest_path, manifest)
    append_event(manifest_path, manifest, "queue.seeded", details={
        "eligibleMissingLoops": len(candidates), "added": added, "counts": manifest["counts"],
    })
    return manifest_path, manifest


def quality_gate(receipt: dict[str, Any], configuration: dict[str, Any]) -> dict[str, Any]:
    metrics = receipt.get("metrics") or {}
    probe = metrics.get("probe") or {}
    loop = metrics.get("loop") or {}
    motion = metrics.get("motion") or {}
    hard_failures = []
    if abs(float(probe.get("duration_seconds") or 0) - 5.0) > 0.011:
        hard_failures.append("delivery duration is not exactly five seconds")
    if int(probe.get("frames") or 0) != 120:
        hard_failures.append("delivery frame count is not 120")
    if int(probe.get("audio_streams") or 0) != 0:
        hard_failures.append("delivery contains audio")
    first_last = float(((loop.get("first_last") or {}).get("ssim")) or 0)
    minimum_ssim = float(configuration.get("sourceAnchorMinimumSsim") or 0.95)
    if first_last < minimum_ssim:
        hard_failures.append(f"first/last seam SSIM {first_last:.6f} is below {minimum_ssim:.6f}")
    active = float(motion.get("active_pixel_fraction_ge_0_5px") or 0)
    minimum_active = float(configuration.get("minActivePixelFraction") or 0.03)
    motion_passed = bool(motion.get("available")) and active >= minimum_active
    return {
        "technicalPassed": not hard_failures,
        "motionPassed": motion_passed,
        "publishable": not hard_failures and motion_passed,
        "hardFailures": hard_failures,
        "activePixelFractionGe0_5px": active,
        "minimumActivePixelFraction": minimum_active,
        "firstLastSsim": first_last,
        "minimumFirstLastSsim": minimum_ssim,
        "interpretation": "The gate screens for technical conformance and obvious temporal activity; human review still owns semantic and aesthetic acceptance.",
    }


def output_filename(job: dict[str, Any]) -> str:
    suffix = text(job.get("id")).split(":")[-1]
    return (
        f"{int(job.get('trackNumber') or 0):03d}-{card_loops.slug(text(job.get('songTitle')) or 'album')[:48]}--"
        f"{card_loops.slug(text(job.get('cardTitle')) or text(job.get('sourceJobId')))[:64]}--{suffix}--local-h3-loop.mp4"
    )


def publish_candidate(manifest_path: Path, manifest: dict[str, Any], job: dict[str, Any],
                      receipt: dict[str, Any], gate: dict[str, Any]) -> None:
    source = Path(receipt["delivery"]["path"])
    if not source.is_file() or card_loops.digest(source) != receipt["delivery"]["sha256"]:
        raise RuntimeError("Local H3 delivery changed before Builder publication")
    target = manifest_path.parent / "outputs" / output_filename(job)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and card_loops.digest(target) != card_loops.digest(source):
        raise RuntimeError(f"Refusing to overwrite a different Builder loop: {target}")
    if not target.exists():
        temporary = target.with_name(f"{target.name}.{os.getpid()}.tmp")
        shutil.copyfile(source, temporary)
        os.replace(temporary, target)
    job.update({
        "status": "completed",
        "outputPath": str(target),
        "outputSha256": prefixed_digest(target),
        "finishedAt": card_loops.iso_now(),
        "qualityGate": gate,
        "localH3": {
            "jobId": receipt.get("job_id"),
            "artifactId": (receipt.get("artifact") or {}).get("artifact_id"),
            "artifactSha256": (receipt.get("artifact") or {}).get("sha256"),
            "receiptKey": receipt.get("receipt_key"),
            "receiptPath": str(Path(receipt["bundle"]) / "generation.json"),
            "metricsPath": str(Path(receipt["bundle"]) / "metrics.json"),
            "backend": (receipt.get("request") or {}).get("backend"),
            "steps": (receipt.get("request") or {}).get("steps"),
            "seed": (receipt.get("request") or {}).get("seed"),
        },
        "custody": {
            "reviewStatus": "generated-candidate",
            "humanReviewRequired": True,
            "previewVisibility": "visible-before-review",
            "publicActivation": False,
            "canonPromotion": False,
            "mint": False,
        },
    })


def execute_queue(manifest_path: Path, base_url: str, timeout: float, max_jobs: int) -> dict[str, Any]:
    manifest_path = manifest_path.expanduser().resolve()
    if not manifest_path.is_file():
        raise ValueError(f"Queue manifest does not exist: {manifest_path}")
    completed_this_run = 0
    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    with exclusive_lock(manifest_path.parent.parent / ".local-h3-worker.lock"):
        manifest = read_json(manifest_path)
        if manifest.get("schemaVersion") != SCHEMA:
            raise ValueError("Unsupported Builder H3 queue schema")
        for job in manifest["jobs"]:
            if job.get("status") == "running":
                job["status"] = "queued"
                job["error"] = "Recovered after the prior queue worker exited before a terminal receipt."
                append_event(manifest_path, manifest, "job.recovered", text(job.get("id")))
        refresh_state(manifest)
        atomic_write_json(manifest_path, manifest)
        while max_jobs == 0 or completed_this_run < max_jobs:
            job = next((candidate for candidate in manifest["jobs"] if candidate.get("status") == "queued"), None)
            if not job:
                break
            lease_id = str(uuid.uuid4())
            job.update({
                "status": "running", "workerId": worker_id, "leaseId": lease_id,
                "startedAt": card_loops.iso_now(), "attemptCount": int(job.get("attemptCount") or 0) + 1,
                "error": "",
            })
            refresh_state(manifest)
            atomic_write_json(manifest_path, manifest)
            append_event(manifest_path, manifest, "job.claimed", job["id"], {"workerId": worker_id, "leaseId": lease_id})
            evidence_root = manifest_path.parent / "evidence" / job["id"].replace(":", "-")
            plan = {
                "schema_version": card_loops.SCHEMA,
                "created_at": card_loops.iso_now(),
                "run_id": f"{manifest['runId']}:{job['id']}",
                "source": {
                    "builder_image_run": manifest["sourceImageRunId"],
                    "builder_source_job": job["sourceJobId"],
                },
                "selection": {"requested": [job["sourceJobId"]], "missing_requested": [], "skipped": {}},
                "entries": [job["h3Entry"]],
            }
            try:
                catalog = card_loops.execute_plan(plan, evidence_root, base_url, timeout)
                receipt = next(record for record in catalog["records"]
                               if record.get("source", {}).get("source_job_id") == job["sourceJobId"])
                gate = quality_gate(receipt, manifest["configuration"])
                job["candidatePath"] = receipt["delivery"]["path"]
                job["qualityGate"] = gate
                job["localH3ReceiptPath"] = str(Path(receipt["bundle"]) / "generation.json")
                if gate["publishable"]:
                    publish_candidate(manifest_path, manifest, job, receipt, gate)
                    append_event(manifest_path, manifest, "job.completed", job["id"], {
                        "outputSha256": job["outputSha256"], "qualityGate": gate,
                    })
                elif gate["technicalPassed"]:
                    job["status"] = "needs_motion_review"
                    job["finishedAt"] = card_loops.iso_now()
                    append_event(manifest_path, manifest, "job.motion-held", job["id"], {"qualityGate": gate})
                else:
                    job["status"] = "failed"
                    job["finishedAt"] = card_loops.iso_now()
                    job["error"] = "; ".join(gate["hardFailures"])
                    append_event(manifest_path, manifest, "job.technical-failed", job["id"], {"qualityGate": gate})
            except Exception as error:
                job["status"] = "failed"
                job["finishedAt"] = card_loops.iso_now()
                job["error"] = str(error)[:1200]
                append_event(manifest_path, manifest, "job.failed", job["id"], {"error": job["error"]})
            finally:
                job.pop("leaseId", None)
                job.pop("workerId", None)
                refresh_state(manifest)
                atomic_write_json(manifest_path, manifest)
            completed_this_run += 1
    return manifest


def approve_motion_hold(manifest_path: Path, job_id: str) -> dict[str, Any]:
    manifest_path = manifest_path.expanduser().resolve()
    with exclusive_lock(manifest_path.parent.parent / ".local-h3-worker.lock"):
        manifest = read_json(manifest_path)
        job = next((item for item in manifest["jobs"] if text(item.get("id")) == job_id), None)
        if not job:
            raise ValueError(f"Queue job not found: {job_id}")
        if job.get("status") != "needs_motion_review":
            raise ValueError("Only a needs_motion_review job can receive explicit motion approval")
        receipt_path = Path(text(job.get("localH3ReceiptPath")))
        receipt = read_json(receipt_path)
        gate = job.get("qualityGate") or {}
        if not gate.get("technicalPassed"):
            raise ValueError("A technically failed loop cannot be approved for Builder attachment")
        publish_candidate(manifest_path, manifest, job, receipt, gate)
        job["feedback"] = {
            "decision": "approved-for-preview-after-motion-review",
            "decidedAt": card_loops.iso_now(),
            "authority": "explicit-local-operator-command",
        }
        refresh_state(manifest)
        atomic_write_json(manifest_path, manifest)
        append_event(manifest_path, manifest, "job.motion-approved", job["id"], {"outputSha256": job["outputSha256"]})
        return manifest


def retry_failed_jobs(manifest_path: Path, error_contains: str = "") -> dict[str, Any]:
    manifest_path = manifest_path.expanduser().resolve()
    with exclusive_lock(manifest_path.parent.parent / ".local-h3-worker.lock"):
        manifest = read_json(manifest_path)
        if manifest.get("schemaVersion") != SCHEMA:
            raise ValueError("Unsupported Builder H3 queue schema")
        retried = 0
        retried_at = card_loops.iso_now()
        for job in manifest.get("jobs", []):
            error = text(job.get("error"))
            if job.get("status") != "failed" or (error_contains and error_contains not in error):
                continue
            job.setdefault("retryHistory", []).append({
                "at": retried_at,
                "attemptCount": int(job.get("attemptCount") or 0),
                "error": error,
            })
            job["status"] = "queued"
            job["error"] = ""
            job.pop("finishedAt", None)
            retried += 1
        refresh_state(manifest)
        atomic_write_json(manifest_path, manifest)
        append_event(manifest_path, manifest, "queue.failed-retried", details={
            "retried": retried, "errorContains": error_contains,
        })
        return manifest


def public_status(manifest: dict[str, Any], manifest_path: Path) -> dict[str, Any]:
    counts = queue_counts(manifest)
    return {
        "ok": True,
        "schemaVersion": manifest.get("schemaVersion"),
        "runId": manifest.get("runId"),
        "state": manifest.get("state"),
        "sourceImageRunId": manifest.get("sourceImageRunId"),
        "manifest": str(manifest_path),
        "counts": counts,
        "configuration": manifest.get("configuration"),
        "jobs": [{
            "id": job.get("id"), "sourceJobId": job.get("sourceJobId"),
            "cardTitle": job.get("cardTitle"), "songTitle": job.get("songTitle"),
            "status": job.get("status"), "attemptCount": job.get("attemptCount"),
            "hasOutput": bool(job.get("outputPath")), "error": job.get("error", ""),
            "qualityGate": job.get("qualityGate"),
        } for job in manifest.get("jobs", [])],
    }


def default_builder_root() -> Path:
    return Path.home() / "Library" / "Application Support" / "hapa-avatar-builder"


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    commands = result.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("scan", help="Report image jobs that lack attached Builder loop runs")
    scan.add_argument("--image-runs-root", type=Path, default=default_builder_root() / "Echo Reference Image Runs")
    scan.add_argument("--loop-runs-root", type=Path, default=default_builder_root() / "Echo Reference Loop Runs")
    seed = commands.add_parser("seed", help="Create or extend a durable local-H3 missing-loop queue")
    seed.add_argument("--image-runs-root", type=Path, default=default_builder_root() / "Echo Reference Image Runs")
    seed.add_argument("--loop-runs-root", type=Path, default=default_builder_root() / "Echo Reference Loop Runs")
    seed.add_argument("--source-run-id", default="")
    seed.add_argument("--run-id", default="")
    seed.add_argument("--limit", type=int, default=0)
    seed.add_argument("--short-edge", type=int, default=512)
    seed.add_argument("--steps", type=int, default=8)
    seed.add_argument("--seed", type=int, default=314159)
    seed.add_argument("--min-active-pixel-fraction", type=float, default=0.03)
    seed.add_argument("--source-anchor-minimum-ssim", type=float, default=0.95)
    seed.add_argument("--motion-specs", type=Path)
    seed_all = commands.add_parser("seed-all", help="Create one queue for every image run with missing loops")
    seed_all.add_argument("--image-runs-root", type=Path, default=default_builder_root() / "Echo Reference Image Runs")
    seed_all.add_argument("--loop-runs-root", type=Path, default=default_builder_root() / "Echo Reference Loop Runs")
    seed_all.add_argument("--limit-per-run", type=int, default=0)
    seed_all.add_argument("--short-edge", type=int, default=512)
    seed_all.add_argument("--steps", type=int, default=8)
    seed_all.add_argument("--seed", type=int, default=314159)
    seed_all.add_argument("--min-active-pixel-fraction", type=float, default=0.03)
    seed_all.add_argument("--source-anchor-minimum-ssim", type=float, default=0.95)
    seed_all.add_argument("--motion-specs", type=Path)
    status = commands.add_parser("status", help="Read a queue without touching the H3 service")
    status.add_argument("manifest", type=Path)
    run = commands.add_parser("run", help="Claim and generate queued jobs sequentially")
    run.add_argument("manifest", type=Path)
    run.add_argument("--max-jobs", type=int, default=1, help="Zero drains the queue; default is one bounded job")
    run.add_argument("--base-url", default="http://127.0.0.1:8723")
    run.add_argument("--job-timeout", type=float, default=14430)
    work = commands.add_parser("work", help="Process queued jobs across all local-H3 Builder manifests")
    work.add_argument("--loop-runs-root", type=Path, default=default_builder_root() / "Echo Reference Loop Runs")
    work.add_argument("--max-jobs", type=int, default=1, help="Zero drains every queued local-H3 manifest")
    work.add_argument("--base-url", default="http://127.0.0.1:8723")
    work.add_argument("--job-timeout", type=float, default=14430)
    approve = commands.add_parser("approve-motion", help="Explicitly attach one technically valid low-motion candidate")
    approve.add_argument("manifest", type=Path)
    approve.add_argument("--job-id", required=True)
    retry = commands.add_parser("retry-failed", help="Return failed jobs to queued state with audit history")
    retry.add_argument("manifest", type=Path)
    retry.add_argument("--error-contains", default="")
    return result


def main() -> int:
    try:
        args = parser().parse_args()
        if args.command == "scan":
            value = scan_inventory(args.image_runs_root.expanduser().resolve(), args.loop_runs_root.expanduser().resolve())
        elif args.command in {"seed", "seed-all"}:
            limit = args.limit if args.command == "seed" else args.limit_per_run
            if limit < 0 or args.steps < 1 or args.short_edge < 128:
                raise ValueError("Limit, steps, or short edge is outside the allowed range")
            if not 0 <= args.min_active_pixel_fraction <= 1 or not 0 <= args.source_anchor_minimum_ssim <= 1:
                raise ValueError("Quality thresholds must be between zero and one")
            if args.command == "seed":
                path, manifest = seed_queue(args)
                value = public_status(manifest, path)
            else:
                seeded = []
                attached = completed_loop_keys(args.loop_runs_root.expanduser().resolve())
                for _, source in image_manifests(args.image_runs_root.expanduser().resolve()):
                    source_id = text(source.get("runId"))
                    if not any(
                        (source_id, text(job.get("id"))) not in attached
                        for job in completed_image_jobs(source)
                    ):
                        continue
                    child = argparse.Namespace(**vars(args))
                    child.source_run_id = source_id
                    child.run_id = ""
                    child.limit = args.limit_per_run
                    path, manifest = seed_queue(child)
                    if manifest.get("counts", {}).get("total"):
                        seeded.append(public_status(manifest, path))
                value = {"ok": True, "queues": seeded, "queueCount": len(seeded)}
        elif args.command == "status":
            path = args.manifest.expanduser().resolve()
            value = public_status(read_json(path), path)
        elif args.command in {"run", "work"}:
            if args.max_jobs < 0:
                raise ValueError("max-jobs must be zero or positive")
            if args.command == "run":
                path = args.manifest.expanduser().resolve()
                value = public_status(execute_queue(path, args.base_url, args.job_timeout, args.max_jobs), path)
            else:
                remaining = args.max_jobs
                worked = []
                root = args.loop_runs_root.expanduser().resolve()
                for path in manifest_files(root):
                    manifest = read_json(path)
                    if manifest.get("schemaVersion") != SCHEMA or not any(
                        job.get("status") == "queued" for job in manifest.get("jobs", [])
                    ):
                        continue
                    allowance = 0 if args.max_jobs == 0 else remaining
                    before_terminal = sum(1 for job in manifest.get("jobs", []) if job.get("status") in QUEUE_TERMINAL)
                    result = execute_queue(path, args.base_url, args.job_timeout, allowance)
                    worked.append(public_status(result, path))
                    if args.max_jobs:
                        after_terminal = sum(1 for job in result.get("jobs", []) if job.get("status") in QUEUE_TERMINAL)
                        remaining = max(0, remaining - max(0, after_terminal - before_terminal))
                        if not remaining:
                            break
                value = {"ok": True, "queues": worked, "queueCount": len(worked)}
        elif args.command == "approve-motion":
            path = args.manifest.expanduser().resolve()
            value = public_status(approve_motion_hold(path, args.job_id), path)
        else:
            path = args.manifest.expanduser().resolve()
            value = public_status(retry_failed_jobs(path, args.error_contains), path)
        print(json.dumps(value, indent=2, ensure_ascii=False))
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as error:
        print(json.dumps({"ok": False, "error": {"code": "h3_builder_loop_queue_error", "message": str(error)}}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

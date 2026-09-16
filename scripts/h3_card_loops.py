#!/usr/bin/env python3
"""Plan and render reproducible MiniMax H3 loops for Hapa Reference Cards.

The standalone runner keeps Avatar Builder read-only, imports immutable image
snapshots into the existing Hapa Media Node, uses the image as the FL2VA
opening anchor, and writes source-conformed review bundles outside the store.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hapa_media_node.h3.cli import Client
from hapa_media_node.h3.contract import H3Job


SCHEMA = "hapa.media.h3.card-loop-batch.v1"
RECEIPT_SCHEMA = "hapa.media.h3.card-loop-receipt.v1"
TERMINAL = {"succeeded", "failed", "cancelled", "interrupted"}
PROMPT_VERSION = "hapa-h3-card-loop-prompt.v2"
DEFAULT_MOTION = (
    "clearly visible but controlled movement in the existing fabric, hair, foliage, weather, reflections, "
    "particles, and practical light"
)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text())


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    os.replace(temporary, path)


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def slug(value: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    suffix = hashlib.sha256(value.encode()).hexdigest()[:10]
    return (clean[:100].rstrip("-") or "card") + "-" + suffix


def iso_now() -> str:
    return datetime.now().astimezone().isoformat()


def source_scene(source_prompt: str) -> str:
    """Retain concise visual facts from the image-generation receipt."""
    wanted = (
        "Interpretive source context:", "Subject:", "Dominant action:",
        "Environment:", "Supporting symbols:", "Resolved visual thesis:",
    )
    facts = []
    for line in source_prompt.splitlines():
        clean = line.strip()
        if clean.startswith(wanted):
            facts.append(clean)
    return " ".join(facts)[:1600]


def compile_prompt(
    card: dict[str, Any],
    motion: str = DEFAULT_MOTION,
    source_prompt: str = "",
) -> str:
    """Compile a timed living-card motion treatment for first-frame H3."""
    title = str(card.get("title") or card.get("id") or "Hapa Reference Card").strip()
    summary = str(card.get("summary") or card.get("publicContext") or "").strip()
    context = f"The artwork represents {title}."
    if summary:
        context += " Its existing visual meaning is: " + re.sub(r"\s+", " ", summary)[:420] + "."
    scene = source_scene(source_prompt)
    if scene:
        context += " Visual source facts: " + re.sub(r"\s+", " ", scene) + "."
    return (
        "Create one five-second living-card shot from the supplied artwork. Static locked camera and fixed "
        "framing for the entire shot. The supplied image is the exact opening anchor, not a request to freeze "
        "the scene. Preserve subject identity, face, anatomy, clothing, palette, symbols, background geometry, "
        "composition, and illustration style while allowing the existing scene to move.\n"
        "MOTION TIMELINE\n"
        "- 0.00-0.75 seconds: begin on the supplied artwork; motion becomes visibly readable.\n"
        f"- 0.75-3.25 seconds: {motion.strip().rstrip('.')}. Reach a clear living peak near 2.50 seconds. "
        "The movement must be visible at card-game scale, not merely imperceptible noise.\n"
        "- 3.25-5.00 seconds: smoothly ease the same motion down and settle close to the opening pose and "
        "lighting. A local source-anchor finish will close the final seam.\n"
        "Keep the main face, hands, body proportions, object count, and scene layout stable. No camera move, "
        "zoom, crop, cut, reframing, scene transition, new object, disappearing object, text mutation, symbol "
        "corruption, identity swap, anatomy warp, dialogue, speech, music, or permanent transformation. "
        "No ornamental border or typography should be invented. Silent shot.\n"
        + context
    )


def resolve_canvas(width: int, height: int, short_edge: int = 512, alignment: int = 32) -> tuple[int, int]:
    """Choose aligned dimensions while minimizing aspect error near a short edge."""
    if width < 1 or height < 1 or short_edge < alignment:
        raise ValueError("Source dimensions and short edge must be positive")
    ratio = width / height
    if width <= height:
        raw_w, raw_h = short_edge, short_edge / ratio
    else:
        raw_w, raw_h = short_edge * ratio, short_edge
    candidates: list[tuple[float, int, int]] = []
    base_w = max(alignment, round(raw_w / alignment) * alignment)
    base_h = max(alignment, round(raw_h / alignment) * alignment)
    for w in range(max(alignment, base_w - 2 * alignment), base_w + 3 * alignment, alignment):
        for h in range(max(alignment, base_h - 2 * alignment), base_h + 3 * alignment, alignment):
            aspect_error = abs(math.log((w / h) / ratio))
            edge_error = abs(min(w, h) - short_edge) / short_edge
            candidates.append((aspect_error * 8 + edge_error, w, h))
    _, resolved_w, resolved_h = min(candidates)
    return resolved_w, resolved_h


def source_dimensions(path: Path) -> tuple[int, int]:
    from PIL import Image
    with Image.open(path) as image:
        return image.size


def media_record(record: dict[str, Any]) -> tuple[str, str, Path, str, str] | None:
    card = record.get("card") or {}
    image = (record.get("artifacts") or {}).get("image") or {}
    card_id = str(card.get("id") or "").strip()
    revision = str(card.get("revisionId") or "").strip()
    raw_path = str(image.get("path") or image.get("sourcePath") or "").strip()
    sha256 = str(image.get("sha256") or "").replace("sha256:", "").strip()
    source_job_id = str((record.get("sourceBenchmark") or {}).get("jobId") or "").strip()
    if not card_id or not raw_path or not sha256:
        return None
    return card_id, revision, Path(raw_path).expanduser().resolve(), sha256, source_job_id


def build_plan(args: argparse.Namespace) -> dict[str, Any]:
    run = read_json(args.reference_run.expanduser().resolve())
    media = read_json(args.media_catalog.expanduser().resolve())
    cards = {str(card.get("id")): card for card in run.get("cards", []) if card.get("id")}
    source_manifest_path = getattr(args, "source_manifest", None)
    source_manifest = read_json(source_manifest_path.expanduser().resolve()) if source_manifest_path else {"jobs": []}
    source_jobs = {str(job.get("id")): job for job in source_manifest.get("jobs", []) if job.get("id")}
    motion_specs_path = getattr(args, "motion_specs", None)
    motion_specs = read_json(motion_specs_path.expanduser().resolve()) if motion_specs_path else {}
    requested = set(args.card_id or [])
    entries = []
    skipped = {"unknown_card": 0, "stale_revision": 0, "missing_file": 0, "digest_mismatch": 0}
    for record in media.get("records", []):
        parsed = media_record(record)
        if not parsed:
            continue
        card_id, revision, image, sha256, source_job_id = parsed
        if requested and card_id not in requested:
            continue
        card = cards.get(card_id)
        if not card:
            skipped["unknown_card"] += 1
            continue
        if revision and card.get("revisionId") and revision != card.get("revisionId"):
            skipped["stale_revision"] += 1
            continue
        if not image.is_file():
            skipped["missing_file"] += 1
            continue
        if digest(image) != sha256:
            skipped["digest_mismatch"] += 1
            continue
        source_w, source_h = source_dimensions(image)
        width, height = resolve_canvas(source_w, source_h, args.short_edge)
        source_job = source_jobs.get(source_job_id) or {}
        source_prompt = str(source_job.get("prompt") or source_job.get("revisedPrompt") or "")
        motion_spec = motion_specs.get(card_id) or {}
        if isinstance(motion_spec, str):
            motion_spec = {"motion": motion_spec}
        motion = str(motion_spec.get("motion") or args.motion)
        prompt = compile_prompt(card, motion, source_prompt)
        entry = {
            "card": {
                "id": card_id,
                "revision_id": str(card.get("revisionId") or revision),
                "title": str(card.get("title") or card_id),
                "summary": str(card.get("summary") or card.get("publicContext") or "")[:1200],
            },
            "source": {
                "path": str(image),
                "sha256": sha256,
                "width": source_w,
                "height": source_h,
                "origin": "hapa-avatar-builder/reference-atlas",
                "source_job_id": source_job_id,
                "source_prompt": source_prompt,
            },
            "request": {
                "contract_version": "hapa.media.h3.job.v1",
                "prompt": prompt,
                "backend": "vpipe",
                "width": width,
                "height": height,
                "frames": 124,
                "fps": 24,
                "steps": args.steps,
                "seed": args.seed + len(entries),
                "audio": False,
                "references": [],
            },
            "loop": {
                "operation": "card-loop",
                "anchor": args.anchor_mode,
                "duration_policy": "exact-five-source-conformed",
                "loop_finish": "source-overlay-fade",
                "prompt_version": PROMPT_VERSION,
                "motion": motion,
            },
        }
        entries.append(entry)
        if args.limit and len(entries) >= args.limit:
            break
    missing_requested = sorted(requested - {entry["card"]["id"] for entry in entries})
    plan = {
        "schema_version": SCHEMA,
        "created_at": iso_now(),
        "run_id": args.run_id or "h3-card-loop-" + datetime.now().strftime("%Y%m%d-%H%M%S"),
        "source": {
            "reference_run": str(args.reference_run.expanduser().resolve()),
            "reference_run_hash": digest(args.reference_run.expanduser().resolve()),
            "media_catalog": str(args.media_catalog.expanduser().resolve()),
            "media_catalog_hash": digest(args.media_catalog.expanduser().resolve()),
            "source_manifest": str(source_manifest_path.expanduser().resolve()) if source_manifest_path else "",
            "source_manifest_hash": digest(source_manifest_path.expanduser().resolve()) if source_manifest_path else "",
            "motion_specs": str(motion_specs_path.expanduser().resolve()) if motion_specs_path else "",
            "motion_specs_hash": digest(motion_specs_path.expanduser().resolve()) if motion_specs_path else "",
            "reference_cards": len(cards),
            "image_records": len(media.get("records", [])),
        },
        "selection": {"requested": sorted(requested), "missing_requested": missing_requested, "skipped": skipped},
        "entries": entries,
    }
    if missing_requested:
        raise ValueError("Requested cards are not eligible image-backed revisions: " + ", ".join(missing_requested))
    if not entries:
        raise ValueError("No eligible image-backed Reference Cards were selected")
    return plan


def run_command(argv: list[str], timeout: float = 300) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, check=False, timeout=timeout)


def ffprobe(path: Path) -> dict[str, Any]:
    binary = shutil.which("ffprobe")
    if not binary:
        raise RuntimeError("ffprobe is required")
    result = run_command([binary, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)])
    if result.returncode:
        raise RuntimeError(result.stderr[-2000:])
    return json.loads(result.stdout)


def extract_frame(video: Path, target: Path, last: bool = False) -> None:
    binary = shutil.which("ffmpeg")
    if not binary:
        raise RuntimeError("ffmpeg is required")
    frame_filter = "reverse" if last else "select=eq(n\\,0)"
    result = run_command([binary, "-hide_banner", "-loglevel", "error", "-i", str(video),
                          "-vf", frame_filter, "-vsync", "0", "-frames:v", "1", "-y", str(target)])
    if result.returncode or not target.is_file():
        raise RuntimeError("Could not extract loop endpoint: " + result.stderr[-2000:])


def make_poster(first: Path, target: Path) -> None:
    from PIL import Image
    with Image.open(first) as image:
        image.save(target, format="WEBP", quality=88, method=6)
    if not target.is_file() or target.stat().st_size == 0:
        raise RuntimeError("Could not make poster")


def make_preview(video: Path, target: Path) -> None:
    binary = shutil.which("ffmpeg")
    result = run_command([binary, "-hide_banner", "-loglevel", "error", "-stream_loop", "2", "-i", str(video),
                          "-map", "0:v:0", "-an", "-c", "copy", "-movflags", "+faststart", "-y", str(target)])
    if result.returncode or not target.is_file():
        raise RuntimeError("Could not make three-loop preview: " + result.stderr[-2000:])


def conform_loop(
    source: Path,
    model_video: Path,
    target: Path,
    width: int,
    height: int,
    duration: float = 5.0,
) -> dict[str, Any]:
    """Close the seam with the proven FAL-era source-overlay treatment."""
    binary = shutil.which("ffmpeg")
    if not binary:
        raise RuntimeError("ffmpeg is required")
    model_info = ffprobe(model_video)
    source_duration = float((model_info.get("format") or {}).get("duration") or 0)
    if source_duration <= 0:
        raise RuntimeError("Model artifact has no measurable duration")
    timing_scale = duration / source_duration if source_duration > duration + 0.01 else 1.0
    fps = 24
    anchor_fade = 0.25
    fade_out_start = duration - 0.5
    frames = round(duration * fps)
    filters = ";".join([
        f"[0:v]scale={width}:{height}:flags=lanczos,fps={fps},trim=duration={duration},setpts=PTS-STARTPTS[still]",
        (f"[1:v]setpts=PTS*{timing_scale:.9f},fps={fps},trim=duration={duration},setpts=PTS-STARTPTS,"
         f"format=yuva420p,fade=t=in:st=0:d={anchor_fade}:alpha=1,"
         f"fade=t=out:st={fade_out_start}:d={anchor_fade}:alpha=1[anim]"),
        "[still][anim]overlay=shortest=1:format=auto,format=yuv420p[out]",
    ])
    result = run_command([
        binary, "-hide_banner", "-loglevel", "error", "-loop", "1", "-i", str(source),
        "-i", str(model_video), "-filter_complex", filters, "-map", "[out]", "-an",
        "-r", str(fps), "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "15", "-threads", "2", "-movflags", "+faststart", "-y", str(target),
    ], timeout=900)
    if result.returncode or not target.is_file():
        raise RuntimeError("Could not conform source-anchored loop: " + result.stderr[-2000:])
    return {
        "schema_version": "hapa.media.h3.card-loop-conformance.v1",
        "source_duration_seconds": source_duration,
        "target_duration_seconds": duration,
        "timing_scale": timing_scale,
        "fps": fps,
        "target_frames": frames,
        "source_anchor_fade_seconds": anchor_fade,
        "source_anchor_end_hold_seconds": duration - fade_out_start - anchor_fade,
        "audio_removed": True,
        "video_reencoded": True,
        "encoder": "libx264 veryfast CRF 15",
    }


def similarity(left: Path, right: Path, width: int, height: int) -> dict[str, float | None]:
    binary = shutil.which("ffmpeg")
    filters = {
        "ssim": ("ssim", re.compile(r"All:([0-9.]+)")),
        "psnr": ("psnr", re.compile(r"average:([0-9.]+|inf)")),
    }
    values: dict[str, float | None] = {}
    for name, (metric, pattern) in filters.items():
        graph = (f"[0:v]scale={width}:{height}:flags=lanczos,format=yuv420p[a];"
                 f"[1:v]scale={width}:{height}:flags=lanczos,format=yuv420p[b];[a][b]{metric}")
        result = run_command([binary, "-hide_banner", "-i", str(left), "-i", str(right),
                              "-lavfi", graph, "-frames:v", "1", "-f", "null", "-"])
        match = pattern.search(result.stderr)
        raw = match.group(1) if match else None
        values[name] = math.inf if raw == "inf" else (float(raw) if raw else None)
    return values


def extract_middle(video: Path, target: Path, seconds: float = 2.5) -> None:
    binary = shutil.which("ffmpeg")
    if not binary:
        raise RuntimeError("ffmpeg is required")
    result = run_command([binary, "-hide_banner", "-loglevel", "error", "-ss", str(seconds),
                          "-i", str(video), "-frames:v", "1", "-y", str(target)])
    if result.returncode or not target.is_file():
        raise RuntimeError("Could not extract motion peak: " + result.stderr[-2000:])


def motion_diagnostics(video: Path) -> dict[str, Any]:
    """Measure framewise temporal change outside the source-overlay seam windows."""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return {"available": False, "reason": "OpenCV and NumPy are required"}
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise RuntimeError("Could not open conformed loop for motion analysis")
    fps = float(capture.get(cv2.CAP_PROP_FPS) or 24)
    frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    start_frame = max(1, round(fps * 0.30))
    end_frame = max(start_frame + 2, frame_count - round(fps * 0.55))
    prior = None
    flow_means: list[float] = []
    flow_medians: list[float] = []
    flow_p95s: list[float] = []
    active_fractions: list[float] = []
    luminance: list[float] = []
    index = 0
    scale_to_source = 1.0
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            if index < start_frame:
                index += 1
                continue
            if index > end_frame:
                break
            source_height, source_width = frame.shape[:2]
            analysis_width = min(240, source_width)
            analysis_height = max(2, round(source_height * analysis_width / source_width))
            scale_to_source = source_width / analysis_width
            gray = cv2.cvtColor(cv2.resize(frame, (analysis_width, analysis_height)), cv2.COLOR_BGR2GRAY)
            luminance.append(float(gray.mean() / 255.0))
            if prior is not None:
                flow = cv2.calcOpticalFlowFarneback(
                    prior, gray, None, 0.5, 3, 15, 2, 5, 1.1, 0,
                )
                magnitude = cv2.magnitude(flow[..., 0], flow[..., 1]) * scale_to_source
                flow_means.append(float(magnitude.mean()))
                flow_medians.append(float(np.median(magnitude)))
                flow_p95s.append(float(np.percentile(magnitude, 95)))
                active_fractions.append(float(np.mean(magnitude >= 0.5)))
            prior = gray
            index += 1
    finally:
        capture.release()
    if not flow_means:
        raise RuntimeError("Loop has too few frames for motion analysis")
    return {
        "available": True,
        "method": "Farneback dense optical flow at 240px analysis width, rescaled to output pixels",
        "analysis_window_frames": [start_frame, end_frame],
        "analysis_pairs": len(flow_means),
        "mean_flow_pixels_per_frame": float(np.mean(flow_means)),
        "median_flow_pixels_per_frame": float(np.mean(flow_medians)),
        "mean_p95_flow_pixels_per_frame": float(np.mean(flow_p95s)),
        "peak_mean_flow_pixels_per_frame": float(np.max(flow_means)),
        "active_pixel_fraction_ge_0_5px": float(np.mean(active_fractions)),
        "luminance_range": float(max(luminance) - min(luminance)) if luminance else 0.0,
        "interpretation": (
            "Optical flow estimates temporal visibility, not semantic correctness. High median flow may indicate "
            "camera drift; review the video and sampled frames before accepting a prompt."
        ),
    }


def validate_bundle(source: Path, video: Path, bundle: Path, width: int, height: int) -> dict[str, Any]:
    info = ffprobe(video)
    streams = info.get("streams", [])
    video_stream = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    if not video_stream:
        raise RuntimeError("Generated artifact has no video stream")
    first, middle, last = bundle / "first.png", bundle / "middle.png", bundle / "last.png"
    extract_frame(video, first)
    extract_middle(video, middle)
    extract_frame(video, last, last=True)
    make_poster(first, bundle / "poster.webp")
    make_preview(video, bundle / "loop-preview-3x.mp4")
    return {
        "schema_version": "hapa.media.h3.card-loop-metrics.v1",
        "validated_at": iso_now(),
        "probe": {
            "width": video_stream.get("width"),
            "height": video_stream.get("height"),
            "frames": int(video_stream.get("nb_frames") or 0),
            "fps": video_stream.get("avg_frame_rate"),
            "duration_seconds": float((info.get("format") or {}).get("duration") or 0),
            "audio_streams": sum(1 for stream in streams if stream.get("codec_type") == "audio"),
            "sha256": digest(video),
            "bytes": video.stat().st_size,
        },
        "loop": {
            "source_first": similarity(source, first, width, height),
            "source_middle": similarity(source, middle, width, height),
            "source_last": similarity(source, last, width, height),
            "first_middle": similarity(first, middle, width, height),
            "first_last": similarity(first, last, width, height),
        },
        "motion": motion_diagnostics(video),
        "interpretation": (
            "Endpoint values are seam diagnostics. First-to-middle change is a motion signal, not an identity "
            "or artistic-quality verdict; lower middle SSIM generally means more visible change."
        ),
    }


def conditioned_request(entry: dict[str, Any], imported: dict[str, Any]) -> dict[str, Any]:
    request = dict(entry["request"])
    request["first_frame"] = imported
    if entry["loop"].get("anchor") == "same-frame":
        request["last_frame"] = imported
    return H3Job.model_validate(request).model_dump(mode="json")


def load_receipts(root: Path) -> dict[str, Any]:
    catalog = root / "catalog.json"
    if not catalog.exists():
        return {"schema_version": "hapa.media.h3.card-loop-catalog.v1", "records": []}
    value = read_json(catalog)
    value.setdefault("records", [])
    return value


def receipt_key(entry: dict[str, Any]) -> str:
    raw = {
        "card": entry["card"], "source_sha256": entry["source"]["sha256"],
        "request": entry["request"], "loop": entry["loop"],
    }
    return hashlib.sha256(json.dumps(raw, sort_keys=True).encode()).hexdigest()


def submission_idempotency_key(run_id: str, receipt_digest: str) -> str:
    """Return a stable H3 API key that always fits the 128-ASCII contract."""
    raw = f"{run_id}:{receipt_digest}".encode("utf-8")
    return "h3-card-loop:" + hashlib.sha256(raw).hexdigest()


def frozen_plan_identity(plan: dict[str, Any]) -> dict[str, Any]:
    """Exclude the observational timestamp when checking retry compatibility."""
    return {key: value for key, value in plan.items() if key != "created_at"}


def execute_plan(plan: dict[str, Any], output: Path, base_url: str, timeout: float) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    frozen = output / "plan.json"
    if frozen.exists():
        existing_plan = read_json(frozen)
        if frozen_plan_identity(existing_plan) != frozen_plan_identity(plan):
            raise RuntimeError("Output directory contains a different frozen plan")
    if not frozen.exists():
        write_json(frozen, plan)
    catalog = load_receipts(output)
    existing = {record.get("receipt_key"): record for record in catalog["records"]}
    client = Client(base_url)
    active: str | None = None
    try:
        doctor = client.request("GET", "/doctor").json()
        write_json(output / "doctor-start.json", doctor)
        if not doctor.get("ok"):
            raise RuntimeError("Hapa H3 doctor is not ready")
        for index, entry in enumerate(plan["entries"], start=1):
            key = receipt_key(entry)
            if key in existing:
                print(json.dumps({"card": entry["card"]["id"], "status": "already-complete"}), flush=True)
                continue
            source = Path(entry["source"]["path"])
            if digest(source) != entry["source"]["sha256"]:
                raise RuntimeError("Source image changed: " + str(source))
            jobs = client.request("GET", "/jobs?limit=100").json()["jobs"]
            if any(job["status"] not in TERMINAL for job in jobs):
                raise RuntimeError("Another H3 job is active; this batch will not compete for Metal")
            imported = client.upload(source, "image")
            canonical = conditioned_request(entry, imported)
            bundle = output / slug(entry["card"]["id"])
            bundle.mkdir(parents=True, exist_ok=True)
            write_json(bundle / "request.json", canonical)
            idempotency = submission_idempotency_key(plan["run_id"], key)
            record = client.request("POST", "/jobs", json=canonical,
                                    headers={"Idempotency-Key": idempotency}).json()
            active = record["job_id"]
            print(json.dumps({"index": index, "total": len(plan["entries"]), "card": entry["card"]["id"],
                              "job_id": active, "status": record["status"]}), flush=True)
            deadline = time.monotonic() + timeout
            next_report = 0.0
            while record["status"] not in TERMINAL:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"Job {active} exceeded the observation timeout")
                if time.monotonic() >= next_report:
                    log = client.request("GET", f"/jobs/{active}/log").text
                    (bundle / "backend.log").write_text(log)
                    print(json.dumps({"job_id": active, "status": record["status"], "stage": record["stage"],
                                      "tail": log.splitlines()[-2:]}), flush=True)
                    next_report = time.monotonic() + 30
                write_json(bundle / "status.json", record)
                time.sleep(3)
                record = client.request("GET", f"/jobs/{active}").json()
            write_json(bundle / "job.json", record)
            (bundle / "backend.log").write_text(client.request("GET", f"/jobs/{active}/log").text)
            if record["status"] != "succeeded":
                raise RuntimeError(f"H3 job {active} ended {record['status']}: {record.get('error')}")
            model_video = bundle / "model-video.mp4"
            if model_video.exists():
                if digest(model_video) != record["artifact"]["sha256"]:
                    raise RuntimeError("Existing exported video does not match the Hapa artifact")
            else:
                client.export(record["artifact"], model_video)
            video = bundle / "video.mp4"
            conformance = conform_loop(
                source, model_video, video, canonical["width"], canonical["height"], duration=5.0,
            )
            write_json(bundle / "conformance.json", conformance)
            metrics = validate_bundle(source, video, bundle, canonical["width"], canonical["height"])
            write_json(bundle / "metrics.json", metrics)
            receipt = {
                "schema_version": RECEIPT_SCHEMA,
                "receipt_key": key,
                "created_at": iso_now(),
                "run_id": plan["run_id"],
                "card": entry["card"],
                "source": entry["source"],
                "loop": entry["loop"],
                "request": canonical,
                "job_id": record["job_id"],
                "artifact": record["artifact"],
                "delivery": {
                    "path": str(video),
                    "sha256": digest(video),
                    "bytes": video.stat().st_size,
                    "conformance": conformance,
                },
                "metrics": metrics,
                "bundle": str(bundle),
                "custody": {
                    "source_card_unchanged": True,
                    "generated_output_is_identity_truth": False,
                    "human_review_required": True,
                    "public_activation": False,
                    "canon_promotion": False,
                    "mint": False,
                },
            }
            write_json(bundle / "generation.json", receipt)
            catalog["records"].append(receipt)
            catalog["updated_at"] = iso_now()
            write_json(output / "catalog.json", catalog)
            existing[key] = receipt
            active = None
            print(json.dumps({"card": entry["card"]["id"], "status": "succeeded",
                              "job_id": record["job_id"], "bundle": str(bundle)}), flush=True)
        write_json(output / "doctor-end.json", client.request("GET", "/doctor").json())
        return catalog
    finally:
        if active:
            try:
                client.request("POST", f"/jobs/{active}/cancel")
            except Exception:
                pass
        client.http.close()


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    commands = result.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="Freeze eligible Avatar Builder cards and canonical H3 requests")
    plan.add_argument("--reference-run", type=Path, required=True)
    plan.add_argument("--media-catalog", type=Path, required=True)
    plan.add_argument("--source-manifest", type=Path,
                      help="Optional image-generation manifest supplying visual source prompts")
    plan.add_argument("--motion-specs", type=Path,
                      help="Optional JSON object mapping Card IDs to reviewed motion directions")
    plan.add_argument("--output", type=Path, required=True)
    plan.add_argument("--card-id", action="append", default=[])
    plan.add_argument("--limit", type=int, default=0)
    plan.add_argument("--short-edge", type=int, default=512)
    plan.add_argument("--steps", type=int, default=8)
    plan.add_argument("--seed", type=int, default=314159)
    plan.add_argument("--motion", default=DEFAULT_MOTION)
    plan.add_argument("--anchor-mode", choices=("first-frame", "same-frame"), default="first-frame",
                      help="First-frame leaves room for motion; same-frame is a conservative comparison mode")
    plan.add_argument("--run-id")
    run = commands.add_parser("run", help="Execute a frozen plan one H3 job at a time")
    run.add_argument("plan", type=Path)
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--base-url", default="http://127.0.0.1:8723")
    run.add_argument("--job-timeout", type=float, default=14430)
    return result


def main() -> int:
    try:
        args = parser().parse_args()
        if args.command == "plan":
            if args.limit < 0 or args.steps < 1 or args.short_edge < 128:
                raise ValueError("Limit, steps, or short edge is outside the allowed range")
            value = build_plan(args)
            write_json(args.output.expanduser().resolve(), value)
            print(json.dumps({"ok": True, "plan": str(args.output.expanduser().resolve()),
                              "cards": len(value["entries"]), "selection": value["selection"]}, indent=2))
        else:
            value = read_json(args.plan.expanduser().resolve())
            if value.get("schema_version") != SCHEMA:
                raise ValueError("Unsupported card-loop plan schema")
            catalog = execute_plan(value, args.output.expanduser().resolve(), args.base_url, args.job_timeout)
            print(json.dumps({"ok": True, "records": len(catalog["records"]),
                              "catalog": str(args.output.expanduser().resolve() / "catalog.json")}, indent=2))
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as error:
        print(json.dumps({"ok": False, "error": {"code": "h3_card_loop_error", "message": str(error)}}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

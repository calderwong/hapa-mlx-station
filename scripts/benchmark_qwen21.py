"""Offline official MFLUX baseline: one resident model, sequential measured cases.

Run with the isolated 0.21 runtime. Never downloads or invents quality scores.
Manifest cases contain generate_image kwargs plus id; optional backend='rgb'.
"""
from __future__ import annotations

import argparse
import gc
import hashlib
import importlib.metadata
import json
import os
import platform
import resource
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                  HF_HUB_DISABLE_IMPLICIT_TOKEN="1", HF_HUB_DISABLE_TELEMETRY="1")


def alpha_report(path: Path) -> dict:
    import numpy as np
    from PIL import Image, ImageDraw
    image = Image.open(path)
    if image.mode != "RGBA":
        return {"mode": image.mode, "has_alpha": False}
    array = np.asarray(image)
    alpha = array[:, :, 3]
    histogram = np.bincount(alpha.ravel(), minlength=256).tolist()
    stats = {"mode": image.mode, "has_alpha": True, "min": int(alpha.min()), "max": int(alpha.max()),
             "histogram": histogram, "near_transparent_fraction": float(np.mean(alpha < 32)),
             "near_opaque_fraction": float(np.mean(alpha > 223)),
             "partial_fraction": float(np.mean((alpha >= 32) & (alpha <= 223))),
             "straight_vs_premultiplied": "not established by histogram",
             "visual_quality": "not reviewed"}
    if np.any(alpha == 0):
        stats["rgb_under_zero_alpha_mean"] = array[:, :, :3][alpha == 0].mean(axis=0).tolist()
    size = (256, 256)
    tile = image.copy()
    tile.thumbnail(size)
    sheet = Image.new("RGB", (256 * 7, 286), "#1a1a1a")
    colors = [("white", "white"), ("black", "black"), ("gray", "#808080"),
              ("red", "red"), ("green", "#00ff00"), ("blue", "blue"), ("checker", "white")]
    for index, (label, color) in enumerate(colors):
        background = Image.new("RGBA", size, color)
        if label == "checker":
            draw = ImageDraw.Draw(background)
            for y in range(0, 256, 16):
                for x in range(0, 256, 16):
                    if (x // 16 + y // 16) % 2:
                        draw.rectangle((x, y, x + 15, y + 15), fill="#999999")
        background.alpha_composite(tile, ((256-tile.width)//2, (256-tile.height)//2))
        sheet.paste(background.convert("RGB"), (index * 256, 30))
        ImageDraw.Draw(sheet).text((index * 256 + 8, 8), label, fill="white")
    sheet.save(path.with_suffix(".composites.png"))
    image.getchannel("A").save(path.with_suffix(".alpha.png"))
    return stats


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--quantize", choices=["8", "none"], default="8")
    parser.add_argument("--save-model", type=Path)
    parser.add_argument("--lora", action="append", default=[])
    args = parser.parse_args()
    if not args.checkpoint.is_dir():
        parser.error("checkpoint must be prepared locally")
    args.output.mkdir(parents=True, exist_ok=False)
    cases = json.loads(args.manifest.read_text())
    if not isinstance(cases, list) or not 1 <= len(cases) <= 64:
        parser.error("manifest must contain 1..64 sequential cases")
    if len({case.get("id") for case in cases}) != len(cases):
        parser.error("case IDs must be unique")
    import mlx.core as mx
    from mflux.models.qwen21.variants.edit.qwen_image_21_edit import QwenImage21Edit
    from mflux.models.qwen21.variants.txt2img.qwen_image_21 import QwenImage21
    env = {"started_at": datetime.now(timezone.utc).isoformat(), "python": platform.python_version(), "platform": platform.platform(),
           "versions": {p: importlib.metadata.version(p) for p in ("mflux", "mlx", "mlx-metal", "pillow", "transformers")},
           "checkpoint": str(args.checkpoint.resolve()), "precision": args.quantize,
           "metal": dict(mx.device_info()), "offline": True,
           "method": "official Python API, one resident model; warm means same pipeline instance",
           "manifest_sha256": hashlib.sha256(args.manifest.read_bytes()).hexdigest()}
    receipt = args.checkpoint / "hapa-model-receipt.json"
    env["model_revision"] = args.checkpoint.name if args.checkpoint.parent.name == "snapshots" else None
    env["source_receipt"] = json.loads(receipt.read_text()) if receipt.is_file() else None
    env["loras"] = [{"path": str(Path(p).resolve()), "sha256": hashlib.file_digest(open(p, "rb"), "sha256").hexdigest()} for p in args.lora]
    (args.output / "environment.json").write_text(json.dumps(env, indent=2, default=str))
    (args.output / "manifest.json").write_text(json.dumps(cases, indent=2))
    model = None
    backend = None
    results = []
    for case in cases:
        case = dict(case)
        name = str(case.pop("id"))
        if not name or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in name):
            raise ValueError("case id must be a safe filename")
        requested_backend = case.pop("backend", "edit")
        if requested_backend not in {"edit", "rgb"}:
            raise ValueError("backend must be edit or rgb")
        record = {"id": name, "parameters": case, "backend": requested_backend, "status": "failed",
                  "quality": "not reviewed", "load_seconds": 0, "cold": model is None or backend != requested_backend}
        start = time.perf_counter()
        try:
            if record["cold"]:
                if model is not None:
                    del model
                    model = None
                    gc.collect()
                    mx.clear_cache()
                load_start = time.perf_counter()
                cls = QwenImage21 if requested_backend == "rgb" else QwenImage21Edit
                model = cls(model_path=str(args.checkpoint), quantize=None if args.quantize == "none" else 8,
                            lora_paths=args.lora or None)
                mx.eval(model.parameters())
                backend = requested_backend
                record["load_seconds"] = time.perf_counter() - load_start
            mx.reset_peak_memory()
            generation_start = time.perf_counter()
            image = model.generate_image(**case)
            output = args.output / f"{name}.png"
            image.save(output, export_json_metadata=True)
            record.update(status="executed", generation_seconds=time.perf_counter()-generation_start,
                          peak_mlx_bytes=mx.get_peak_memory(), active_mlx_bytes=mx.get_active_memory(),
                          process_peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                          output=str(output), alpha=alpha_report(output),
                          verification=getattr(image, "verification", None),
                          sha256=hashlib.sha256(output.read_bytes()).hexdigest())
            if case.get("mask_image") and case.get("image_paths"):
                import numpy as np
                from PIL import Image
                actual = np.asarray(image.image.convert("RGBA")).astype(float)
                source = np.asarray(Image.open(case["image_paths"][0]).convert("RGBA").resize(image.image.size, Image.Resampling.LANCZOS)).astype(float)
                mask = np.asarray(Image.open(case["mask_image"]).convert("L").resize(image.image.size, Image.Resampling.BILINEAR))
                if np.any(mask == 0):
                    record["preserved_region_mean_absolute_error"] = float(np.abs(actual-source)[mask==0].mean())
        except Exception:
            record["error"] = traceback.format_exc()
            (args.output / f"{name}.failure.txt").write_text(record["error"])
        record["total_seconds"] = time.perf_counter() - start
        results.append(record)
        with (args.output / "results.jsonl").open("a") as stream:
            stream.write(json.dumps(record, default=str) + "\n")
        print(json.dumps({k: record.get(k) for k in ("id", "status", "cold", "load_seconds", "generation_seconds", "total_seconds", "error")}), flush=True)
    if args.save_model and model is not None:
        if backend != "edit":
            raise ValueError("Complete Q8 export requires the edit pipeline")
        if args.save_model.exists():
            raise ValueError("save-model destination already exists")
        start = time.perf_counter()
        model.save_model(str(args.save_model))
        (args.save_model / "hapa-model-receipt.json").write_text(json.dumps({
            "source_checkpoint": str(args.checkpoint.resolve()), "revision": env["model_revision"],
            "versions": env["versions"], "precision": args.quantize,
            "export_api": "QwenImage21Edit.save_model"}, indent=2))
        (args.output / "save-model.json").write_text(json.dumps({"path": str(args.save_model), "seconds": time.perf_counter()-start}))
    lines = ["# Qwen 2.1 measured execution", "", "Visual acceptance is separate from execution.", "",
             "| Case | State | Cold | Load s | Generation s | MLX peak GB | Quality |",
             "|---|---|---|---:|---:|---:|---|"]
    for r in results:
        lines.append(f"| {r['id']} | {r['status']} | {r['cold']} | {r['load_seconds']:.3f} | {r.get('generation_seconds', 'not measured')} | {r.get('peak_mlx_bytes', 0)/1e9 if 'peak_mlx_bytes' in r else 'not measured'} | {r['quality']} |")
    (args.output / "report.md").write_text("\n".join(lines) + "\n")
    return 0 if all(r["status"] == "executed" for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())

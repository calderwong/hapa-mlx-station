from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from hapa_media_node.avatar_reference_selector import build_comic_panel_prompt, select_avatar_reference


def _tool(name: str) -> str:
    value = shutil.which(name)
    if not value:
        raise RuntimeError(f"required mflux tool not found: {name}")
    return value


def _run(command: list[str]) -> float:
    started = time.monotonic()
    subprocess.run(command, check=True)
    return time.monotonic() - started


def _variant(selection, number: int):
    values = [selection.selected, *selection.alternatives]
    index = max(1, int(number)) - 1
    if index >= len(values):
        raise RuntimeError(f"{selection.avatar_name} variant {number} is unavailable")
    return values[index]


def _write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="benchmarks/avatar_pair_comic_9panel.json")
    parser.add_argument("--avatar-builder-root", default=os.environ.get("HAPA_AVATAR_BUILDER_ROOT"))
    parser.add_argument("--fallback-media-roots", nargs="*", default=[])
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--force-scenes", action="store_true")
    parser.add_argument("--force-panels", action="store_true")
    parser.add_argument("--panels", nargs="*", default=[])
    args = parser.parse_args()

    if not args.avatar_builder_root:
        raise RuntimeError("--avatar-builder-root or HAPA_AVATAR_BUILDER_ROOT is required")
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    output_dir = Path(args.output_dir).expanduser().resolve()
    scene_dir = output_dir / "scenes"
    panel_dir = output_dir / "panels"
    manifest_dir = output_dir / "manifests"
    for value in (output_dir, scene_dir, panel_dir, manifest_dir):
        value.mkdir(parents=True, exist_ok=True)

    scene_tool = _tool("mflux-generate-flux2")
    edit_tool = _tool("mflux-generate-flux2-edit")
    settings = config["settings"]
    requested = set(args.panels)
    run_path = output_dir / "benchmark-run.json"
    prior_results: dict[str, dict[str, Any]] = {}
    if run_path.is_file():
        try:
            prior_payload = json.loads(run_path.read_text(encoding="utf-8"))
            prior_results = {
                str(item["panel_id"]): item
                for item in prior_payload.get("results", [])
                if isinstance(item, dict) and item.get("panel_id")
            }
        except (OSError, ValueError, TypeError):
            prior_results = {}
    results: list[dict[str, Any]] = []
    for panel in config["panels"]:
        if requested and panel["id"] not in requested:
            continue
        panel_id = panel["id"]
        scene_path = scene_dir / f"{panel_id}.png"
        output_path = panel_dir / f"{panel_id}.png"
        manifest_path = manifest_dir / f"{panel_id}.json"
        previous_manifest: dict[str, Any] = {}
        if manifest_path.is_file():
            try:
                previous_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError):
                previous_manifest = {}
        scene_seconds = float(previous_manifest.get("scene_seconds") or 0.0)
        if args.force or args.force_scenes or not scene_path.is_file():
            scene_render_path = scene_path
            if scene_path.is_file():
                scene_render_path = scene_path.with_name(f".{scene_path.stem}.rerender.png")
            scene_seconds = _run(
                [
                    scene_tool,
                    "--model",
                    config["scene_model"],
                    "--prompt",
                    panel["scene_prompt"],
                    "--steps",
                    str(settings["steps"]),
                    "--width",
                    str(settings["width"]),
                    "--height",
                    str(settings["height"]),
                    "--seed",
                    str(panel["scene_seed"]),
                    "--guidance",
                    str(settings["guidance"]),
                    "--output",
                    str(scene_render_path),
                    "--metadata",
                ]
            )
            if scene_render_path != scene_path:
                scene_render_path.replace(scene_path)

        keep = max(int(panel.get("reference_variant_a", 1)), int(panel.get("reference_variant_b", 1)), 4)
        first_selection = select_avatar_reference(
            args.avatar_builder_root,
            panel["avatar_a"],
            panel["verb"],
            shot_intent=panel.get("shot_intent_a", "auto"),
            limit=keep,
            additional_media_roots=args.fallback_media_roots,
        )
        second_selection = select_avatar_reference(
            args.avatar_builder_root,
            panel["avatar_b"],
            panel["verb"],
            shot_intent=panel.get("shot_intent_b", "auto"),
            limit=keep,
            additional_media_roots=args.fallback_media_roots,
        )
        first = _variant(first_selection, panel.get("reference_variant_a", 1))
        second = _variant(second_selection, panel.get("reference_variant_b", 1))
        prompt = build_comic_panel_prompt(
            avatar_a=first_selection,
            avatar_b=second_selection,
            verb=panel["verb"],
            setting=panel["setting"],
            avatar_a_description=panel.get("avatar_a_description", ""),
            avatar_b_description=panel.get("avatar_b_description", ""),
            avatar_a_action=panel.get("avatar_a_action", ""),
            avatar_b_action=panel.get("avatar_b_action", ""),
        )
        panel_seconds = float(previous_manifest.get("panel_seconds") or 0.0)
        if args.force or args.force_panels or not output_path.is_file():
            render_path = output_path
            if output_path.is_file():
                render_path = output_path.with_name(f".{output_path.stem}.rerender.png")
            panel_seconds = _run(
                [
                    edit_tool,
                    "--model",
                    config["panel_model"],
                    "--image-paths",
                    str(scene_path),
                    str(first.path),
                    str(second.path),
                    "--prompt",
                    prompt,
                    "--steps",
                    str(settings["steps"]),
                    "--width",
                    str(settings["width"]),
                    "--height",
                    str(settings["height"]),
                    "--seed",
                    str(panel["panel_seed"]),
                    "--guidance",
                    str(settings["guidance"]),
                    "--output",
                    str(render_path),
                    "--metadata",
                ]
            )
            if render_path != output_path:
                render_path.replace(output_path)

        result = {
            "panel_id": panel_id,
            "scene": str(scene_path),
            "output": str(output_path),
            "scene_seconds": round(scene_seconds, 2),
            "panel_seconds": round(panel_seconds, 2),
            "scene_seed": panel["scene_seed"],
            "panel_seed": panel["panel_seed"],
            "prompt": json.loads(prompt),
            "ordered_references": [
                {"role": "setting", "path": str(scene_path)},
                {"role": "avatar_a", **first.as_dict(include_path=True)},
                {"role": "avatar_b", **second.as_dict(include_path=True)},
            ],
        }
        _write_json(manifest_path, result)
        results.append(result)
        prior_results[panel_id] = result
        print(json.dumps({"completed": panel_id, "scene_seconds": scene_seconds, "panel_seconds": panel_seconds}))

    _write_json(
        run_path,
        {
            "schema": "hapa.avatar_pair_comic_benchmark_run.v1",
            "benchmark": config["id"],
            "workflow": config["workflow"],
            "results": [prior_results[key] for key in sorted(prior_results)],
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

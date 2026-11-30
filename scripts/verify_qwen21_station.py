"""Real queue/API acceptance in an isolated store; uses the existing station."""
import argparse
import base64
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--storage", required=True, type=Path)
    parser.add_argument("--mflux-bin", required=True, type=Path)
    parser.add_argument("--checkpoint", required=True, type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--mask", type=Path)
    args = parser.parse_args()
    args.storage.mkdir(parents=True, exist_ok=False)
    os.environ.update(HAPA_MEDIA_NODE_TOKEN="local-evaluation-fixture", HAPA_MEDIA_NODE_DUMMY_GENERATION="0",
        HAPA_MEDIA_NODE_STORAGE_DIR=str(args.storage.resolve()),
        HAPA_MEDIA_NODE_DB_PATH=str((args.storage / "node.sqlite3").resolve()),
        HAPA_MEDIA_NODE_ARTIFACTS_DIR=str((args.storage / "artifacts").resolve()),
        HAPA_MEDIA_NODE_QWEN21_BIN=str(args.mflux_bin.resolve()),
        HAPA_MEDIA_NODE_QWEN21_MODEL_PATH=str(args.checkpoint.resolve()))
    from fastapi.testclient import TestClient
    from hapa_media_node.app import create_app
    from hapa_media_node.db import get_asset, get_task
    app = create_app()
    headers = {"Authorization": "Bearer local-evaluation-fixture"}
    cases = [{"prompt": "A small red toy robot holding a blue lantern, isolated on a transparent background, no ground.",
              "mode": "txt2img", "model": "qwen-image-2.1", "steps": 20, "seed": 42,
              "width": 512, "height": 512, "qwen21": {"output_resolution": 512}}]
    if args.reference and args.mask:
        cases.append({"prompt": "Change the red parts of the baseball cap to royal blue. Keep everything else unchanged.",
                      "mode": "fill", "model": "qwen-image-2.1", "steps": 20, "seed": 42,
                      "width": 512, "height": 640, "qwen21": {"output_resolution": 512},
                      "image_base64": base64.b64encode(args.reference.read_bytes()).decode(),
                      "masked_image_base64": base64.b64encode(args.mask.read_bytes()).decode()})
    results = []
    with TestClient(app) as client:
        for payload in cases:
            start = time.monotonic()
            response = client.post("/v1/images/generations", headers=headers, json=payload)
            response.raise_for_status()
            task_id = response.json()["task_id"]
            deadline = time.monotonic() + 600
            while time.monotonic() < deadline:
                task = client.get(f"/v1/tasks/{task_id}", headers=headers).json()
                if task["status"] in {"succeeded", "failed"}:
                    break
                time.sleep(.25)
            else:
                raise TimeoutError(task_id)
            record = {"task": task, "wall_seconds": time.monotonic()-start}
            if task["status"] == "succeeded":
                asset_id = task["result"]["asset_id"]
                asset = get_asset(app.state.settings.db_path, asset_id)
                record["asset"] = asset
                download = client.get(f"/v1/assets/{asset_id}/download", headers=headers)
                download.raise_for_status()
                record["download_bytes"] = len(download.content)
                record["saved_request"] = get_task(app.state.settings.db_path, task_id)["request"]
                assert asset["metadata"]["runtime"]["packages"]["mflux"] == "0.21.0"
                if payload["mode"] == "fill":
                    assert [x["role"] for x in asset["metadata"]["inputs"]] == ["reference", "mask"]
                    assert all((args.storage / x["path"]).is_file() for x in asset["metadata"]["inputs"])
            results.append(record)
            (args.storage / "acceptance.json").write_text(json.dumps(results, indent=2))
            print(json.dumps({"task_id": task_id, "status": task["status"], "wall_seconds": record["wall_seconds"], "error": task["error"]}), flush=True)
    assert app.state.worker.get_worker_stats()["alive_workers"] == 0
    assert not app.state.h3.worker.is_alive()
    return 0 if all(x["task"]["status"] == "succeeded" for x in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())

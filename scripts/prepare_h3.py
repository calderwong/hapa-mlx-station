#!/usr/bin/env python3
"""Explicit, pinned H3 preparation. Never downloads as a generation side effect."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import signal
import sys
import threading
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hapa_media_node.h3.process import run_owned

SHARED = ["text_encoders/qwen3vl_32b_minimax_h3_bf16.safetensors",
          "vae/minimax_h3_video_vae_fp16.safetensors", "vae/minimax_h3_audio_vae_fp32.safetensors"]


def read_url(url):
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--model-revision", default="a98869194787969724c7425d95d0ed73ce9202af")
    parser.add_argument("--tokenizer-revision", default="42ed227ee7df40d41602854ae760620d6eb651fe")
    args = parser.parse_args()
    if not all(re.fullmatch(r"[0-9a-f]{40}", value) for value in (args.model_revision, args.tokenizer_revision)):
        raise ValueError("Preparation revisions must be exact 40-character commit hashes")
    root = args.workspace.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    with (root / "prepare.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        cancel = threading.Event()
        signal.signal(signal.SIGTERM, lambda *_: cancel.set())
        signal.signal(signal.SIGINT, lambda *_: cancel.set())
        info = json.loads(read_url(f"https://huggingface.co/api/models/Comfy-Org/MiniMax-H3/revision/{args.model_revision}?blobs=true"))
        revision = info["sha"]
        files = {f["rfilename"]: f for f in info["siblings"]}
        wanted = SHARED + [f"diffusion_models/minimax_h3_{mode}_bf16.safetensors" for mode in ("fl2va", "ref2va")]
        model_root = root / "models/Comfy-Org/MiniMax-H3"
        remaining = sum(files[f]["size"] for f in wanted if not (model_root / f).is_file() or (model_root / f).stat().st_size != files[f]["size"])
        if shutil.disk_usage(root).free < remaining + 30 * 1024**3:
            raise RuntimeError(f"Need {remaining + 30 * 1024**3:,} free bytes, including 30 GiB reserve")
        (root / "source-manifest.json").write_text(json.dumps(info, indent=2))
        tokenizer_info = json.loads(read_url(f"https://huggingface.co/api/models/MiniMaxAI/MiniMax-H3/revision/{args.tokenizer_revision}"))
        tokenizer_revision = tokenizer_info["sha"]
        tokenizer_root = model_root / "tokenizer"
        tokenizer_root.mkdir(parents=True, exist_ok=True)
        tokenizer_files = []
        for name in ("tokenizer.json", "tokenizer_config.json"):
            data = read_url(f"https://huggingface.co/MiniMaxAI/MiniMax-H3/resolve/{tokenizer_revision}/FL2VA/tokenizer/{name}")
            json.loads(data)
            (tokenizer_root / name).write_bytes(data)
            tokenizer_files.append({"path": str((tokenizer_root / name).relative_to(root)), "size": len(data),
                                    "sha256": hashlib.sha256(data).hexdigest()})
        receipt = {}
        for mode, name in (("fl2va", "FL2VA"), ("ref2va", "Ref2VA")):
            pipeline = {"id": f"hapa-prepare-{mode}", "stages": [{"id": "fetch", "type": "model-fetch", "config": {
                "model_path": "Comfy-Org/MiniMax-H3", "model_variant": mode,
                "model_key": f"Comfy-Org/MiniMax-H3-{name}", "source_revision": revision,
                "base_path": "./models", "skip_existing_files": True, "overwrite_existing": False}}]}
            spec = root / f"prepare-{mode}.vpipeline"
            spec.write_text(json.dumps(pipeline, indent=2))
            print(json.dumps({"stage": "preparing", "partition": mode, "source_revision": revision, "remaining_bytes": remaining}), flush=True)
            with (root / f"prepare-{mode}.log").open("a") as log:
                def log_output(text):
                    log.write(text)
                    log.flush()
                run_owned([str(args.binary.resolve()), "--config", '{"pool":{"num_workers":4}}', "--launch", str(spec)],
                          cwd=root, timeout=21600, cancel=cancel, on_output=log_output, max_output=32 * 1024 * 1024)
            verified = list(tokenizer_files)
            for name in SHARED + [f"diffusion_models/minimax_h3_{mode}_bf16.safetensors"]:
                path, expected = model_root / name, files[name]
                if not path.is_file() or path.stat().st_size != expected["size"]:
                    raise RuntimeError(f"Incomplete checkpoint: {name}")
                digest = hashlib.sha256()
                with path.open("rb") as source:
                    for block in iter(lambda: source.read(16 * 1024 * 1024), b""):
                        digest.update(block)
                if digest.hexdigest() != expected["lfs"]["sha256"]:
                    raise RuntimeError(f"Checkpoint checksum mismatch: {name}")
                verified.append({"path": str(path.relative_to(root)), "size": path.stat().st_size, "sha256": digest.hexdigest()})
            receipt[mode] = {"verified": True, "source_revision": revision, "tokenizer_revision": tokenizer_revision,
                             "files": verified, "precision": "bf16/fp16/fp32 upstream components"}
            temp = root / "hapa-models.json.tmp"
            temp.write_text(json.dumps(receipt, indent=2))
            os.replace(temp, root / "hapa-models.json")
            print(json.dumps({"stage": "verified", "partition": mode, "files": len(verified)}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

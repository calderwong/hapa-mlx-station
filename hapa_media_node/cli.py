from __future__ import annotations

import argparse
import base64
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

from .config import load_settings
from .hub_config import load_hub_settings


def _http_json(method: str, url: str, *, token: Optional[str], payload: Optional[dict]) -> dict:
    data = None
    headers: dict[str, str] = {}

    if token:
        headers["Authorization"] = f"Bearer {token}"

    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url=url, method=method, data=data, headers=headers)

    try:
        with urllib.request.urlopen(req) as res:
            body = res.read()
            return json.loads(body.decode("utf-8")) if body else {}
    except urllib.error.HTTPError as exc:
        body = exc.read() if hasattr(exc, "read") else b""
        text = body.decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {text}")


def _file_to_base64(path: str) -> str:
    data = Path(path).read_bytes()
    encoded = base64.b64encode(data).decode("ascii")
    del data
    return encoded


def _http_bytes(method: str, url: str, *, token: Optional[str]) -> bytes:
    headers: dict[str, str] = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url=url, method=method, headers=headers)

    try:
        with urllib.request.urlopen(req) as res:
            return res.read()
    except urllib.error.HTTPError as exc:
        body = exc.read() if hasattr(exc, "read") else b""
        text = body.decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {text}")


def cmd_serve(args: argparse.Namespace) -> int:
    if args.host:
        os.environ["HAPA_MEDIA_NODE_HOST"] = args.host
    if args.port:
        os.environ["HAPA_MEDIA_NODE_PORT"] = str(args.port)
    if args.token:
        os.environ["HAPA_MEDIA_NODE_TOKEN"] = args.token

    settings = load_settings()
    os.environ["HAPA_MEDIA_NODE_TOKEN"] = settings.token

    base_url = f"http://{settings.host}:{settings.port}"
    print(f"[hapa-media-node] baseUrl={base_url}")
    print(f"[hapa-media-node] token={settings.token}")

    import uvicorn

    uvicorn.run(
        "hapa_media_node.app:create_app",
        host=settings.host,
        port=settings.port,
        factory=True,
        reload=bool(args.reload),
    )
    return 0


def cmd_hub(args: argparse.Namespace) -> int:
    if args.host:
        os.environ["HAPA_MEDIA_HUB_HOST"] = args.host
    if args.port:
        os.environ["HAPA_MEDIA_HUB_PORT"] = str(args.port)
    if args.token:
        os.environ["HAPA_MEDIA_HUB_TOKEN"] = args.token
    if args.nodes:
        os.environ["HAPA_MEDIA_HUB_NODES"] = args.nodes
    if args.nodes_file:
        os.environ["HAPA_MEDIA_HUB_NODES_FILE"] = args.nodes_file

    settings = load_hub_settings()
    os.environ["HAPA_MEDIA_HUB_TOKEN"] = settings.token

    base_url = f"http://{settings.host}:{settings.port}"
    print(f"[hapa-media-hub] baseUrl={base_url}")
    print(f"[hapa-media-hub] token={settings.token}")

    import uvicorn

    uvicorn.run(
        "hapa_media_node.hub_app:create_app",
        host=settings.host,
        port=settings.port,
        factory=True,
        reload=bool(args.reload),
    )
    return 0


def cmd_capabilities(args: argparse.Namespace) -> int:
    data = _http_json("GET", args.base_url + "/capabilities", token=args.token, payload=None)
    print(json.dumps(data, indent=2))
    return 0


def cmd_generate(args: argparse.Namespace) -> int:
    payload: dict = {
        "mode": args.mode,
        "prompt": args.prompt,
        "negative_prompt": args.negative_prompt,
        "model": args.model,
        "base_model": args.base_model,
        "lora_style": args.lora_style,
        "lora_paths": args.lora_paths,
        "lora_scales": args.lora_scales,
        "image_strength": args.image_strength,
        "controlnet_strength": args.controlnet_strength,
        "redux_image_strengths": args.redux_image_strengths,
        "steps": args.steps,
        "seed": args.seed,
        "width": args.width,
        "height": args.height,
        "quantize": args.quantize,
        "guidance": args.guidance,
        "low_ram": bool(args.low_ram),
    }

    if args.image_file:
        payload["image_base64"] = _file_to_base64(args.image_file)
    if args.masked_image_file:
        payload["masked_image_base64"] = _file_to_base64(args.masked_image_file)
    if args.depth_image_file:
        payload["depth_image_base64"] = _file_to_base64(args.depth_image_file)
    if args.controlnet_image_file:
        payload["controlnet_image_base64"] = _file_to_base64(args.controlnet_image_file)
    if args.redux_image_files:
        payload["redux_images_base64"] = [_file_to_base64(p) for p in args.redux_image_files]

    payload = {k: v for (k, v) in payload.items() if v is not None}

    submit = _http_json(
        "POST",
        args.base_url + "/v1/images/generations",
        token=args.token,
        payload=payload,
    )

    payload.clear()

    task_id = submit.get("task_id")
    if not task_id:
        raise RuntimeError("Missing task_id in response")

    deadline = None
    if args.timeout_seconds:
        deadline = time.time() + float(args.timeout_seconds)

    while True:
        if deadline is not None and time.time() >= deadline:
            raise RuntimeError("Timed out waiting for task")

        task = _http_json(
            "GET",
            args.base_url + f"/v1/tasks/{task_id}",
            token=args.token,
            payload=None,
        )

        status = task.get("status")
        stage = task.get("stage")
        progress = task.get("progress")
        pct = int((progress or 0) * 100)
        print(f"[{task_id}] {status} | {stage} | {pct}%")

        if status == "succeeded":
            result = task.get("result") or {}
            asset_id = result.get("asset_id")
            if not asset_id:
                raise RuntimeError("Missing asset_id in succeeded task")

            out_path = args.output or f"{asset_id}.png"
            data = _http_bytes(
                "GET",
                args.base_url + f"/v1/assets/{asset_id}/download",
                token=args.token,
            )

            with open(out_path, "wb") as f:
                f.write(data)

            print(f"Saved: {out_path}")
            return 0

        if status == "failed":
            raise RuntimeError(task.get("error") or "Task failed")

        time.sleep(1)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hapa-media-node")
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve")
    serve.add_argument("--host")
    serve.add_argument("--port", type=int)
    serve.add_argument("--token")
    serve.add_argument("--reload", action="store_true")
    serve.set_defaults(func=cmd_serve)

    hub = sub.add_parser("hub")
    hub.add_argument("--host")
    hub.add_argument("--port", type=int)
    hub.add_argument("--token")
    hub.add_argument("--nodes")
    hub.add_argument("--nodes-file", dest="nodes_file")
    hub.add_argument("--reload", action="store_true")
    hub.set_defaults(func=cmd_hub)

    caps = sub.add_parser("capabilities")
    caps.add_argument(
        "--base-url",
        default=(
            os.environ.get("HAPA_MEDIA_HUB_BASE_URL")
            or os.environ.get("HAPA_MEDIA_NODE_BASE_URL")
            or "http://127.0.0.1:8723"
        ),
    )
    caps.add_argument(
        "--token",
        default=os.environ.get("HAPA_MEDIA_HUB_TOKEN") or os.environ.get("HAPA_MEDIA_NODE_TOKEN"),
    )
    caps.set_defaults(func=cmd_capabilities)

    gen = sub.add_parser("generate")
    gen.add_argument(
        "--base-url",
        default=(
            os.environ.get("HAPA_MEDIA_HUB_BASE_URL")
            or os.environ.get("HAPA_MEDIA_NODE_BASE_URL")
            or "http://127.0.0.1:8723"
        ),
    )
    gen.add_argument(
        "--token",
        default=os.environ.get("HAPA_MEDIA_HUB_TOKEN") or os.environ.get("HAPA_MEDIA_NODE_TOKEN"),
    )
    gen.add_argument(
        "--mode",
        default="txt2img",
        choices=["txt2img", "img2img", "fill", "depth", "controlnet", "redux", "upscale"],
    )
    gen.add_argument("--prompt", required=True)
    gen.add_argument("--negative-prompt", dest="negative_prompt")
    gen.add_argument("--model", default="schnell")
    gen.add_argument("--base-model", dest="base_model")
    gen.add_argument("--lora-style", dest="lora_style")
    gen.add_argument("--lora-paths", dest="lora_paths", nargs="+")
    gen.add_argument("--lora-scales", dest="lora_scales", type=float, nargs="+")
    gen.add_argument("--image-file", dest="image_file")
    gen.add_argument("--masked-image-file", dest="masked_image_file")
    gen.add_argument("--depth-image-file", dest="depth_image_file")
    gen.add_argument("--controlnet-image-file", dest="controlnet_image_file")
    gen.add_argument("--redux-image-files", dest="redux_image_files", nargs="+")
    gen.add_argument("--image-strength", dest="image_strength", type=float)
    gen.add_argument("--controlnet-strength", dest="controlnet_strength", type=float)
    gen.add_argument("--redux-image-strengths", dest="redux_image_strengths", type=float, nargs="+")
    gen.add_argument("--steps", type=int)
    gen.add_argument("--seed", type=int)
    gen.add_argument("--width", type=int)
    gen.add_argument("--height", type=int)
    gen.add_argument("--quantize", type=int)
    gen.add_argument("--guidance", type=float)
    gen.add_argument("--low-ram", action="store_true")
    gen.add_argument("--output")
    gen.add_argument("--timeout-seconds", type=float)
    gen.set_defaults(func=cmd_generate)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))

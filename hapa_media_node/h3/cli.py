from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from urllib.parse import urlparse
import uuid

import httpx

from ..config import load_settings
from .contract import H3Job

PREFIX = "/v1/media/h3"


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def build_parser():
    parser = Parser(prog="hapa media h3")
    parser.add_argument("--base-url", default=os.environ.get("HAPA_H3_URL", "http://127.0.0.1:8723"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor")
    commands.add_parser("schema")
    commands.add_parser("node")
    commands.add_parser("jobs")
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8723)
    generate = commands.add_parser("generate")
    generate.add_argument("--prompt")
    generate.add_argument("--preset", choices=["draft", "balanced", "quality"], default=None)
    generate.add_argument("--backend", default=None)
    generate.add_argument("--job", type=Path, help="Canonical H3 job JSON; flags override its fields")
    generate.add_argument("--first-frame", type=Path)
    generate.add_argument("--last-frame", type=Path)
    for name in ("image", "video", "audio"):
        generate.add_argument("--ref-" + name, type=Path, action="append", default=[])
    for name in ("seed", "width", "height", "frames", "steps"):
        generate.add_argument("--" + name, type=int)
    generate.add_argument("--acceleration", choices=["none", "ref-turbo4", "ref-turbo8", "pi-h3-2step-dwd", "pi-h3-4step-dwd"])
    generate.add_argument("--attention", choices=["exact", "sol-conservative"])
    generate.add_argument("--reference-image-short-edge", type=int)
    generate.add_argument("--no-audio", action="store_true")
    generate.add_argument("--output", type=Path)
    generate.add_argument("--force", action="store_true", help="Replace an existing export")
    generate.add_argument("--async", dest="asynchronous", action="store_true")
    generate.add_argument("--dry-run", action="store_true", help="Validate only; file inputs require a prior import")
    generate.add_argument("--idempotency-key", default=None)
    generate.add_argument("--timeout", type=float, default=14430)
    upload = commands.add_parser("import")
    upload.add_argument("path", type=Path)
    upload.add_argument("--kind", choices=["image", "video", "audio"], required=True)
    for command in ("status", "cancel", "log", "handoff"):
        item = commands.add_parser(command)
        item.add_argument("job_id", type=uuid.UUID)
    export = commands.add_parser("export")
    export.add_argument("job_id", type=uuid.UUID)
    export.add_argument("--output", type=Path, required=True)
    export.add_argument("--force", action="store_true")
    reuse = commands.add_parser("reuse")
    reuse.add_argument("job_id", type=uuid.UUID)
    reuse.add_argument("--idempotency-key", default=None)
    return parser


class Client:
    def __init__(self, base_url):
        parsed = urlparse(base_url)
        if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "::1"} or parsed.username or parsed.password or parsed.path not in {"", "/"}:
            raise ValueError("H3 URL must be a literal HTTP loopback origin")
        settings = load_settings()
        if settings.token_is_generated:
            raise RuntimeError("Media service has not established its token file; start hapa media h3 serve")
        self.http = httpx.Client(base_url=base_url.rstrip("/"), headers={"Authorization": "Bearer " + settings.token},
                                 timeout=60, follow_redirects=False, trust_env=False)

    def request(self, method, route, **kwargs):
        response = self.http.request(method, PREFIX + route, **kwargs)
        if response.is_error:
            try:
                detail = response.json()
            except ValueError:
                detail = {"error": {"code": "http_error", "message": response.text[:500]}}
            raise RuntimeError(json.dumps(detail))
        return response

    def upload(self, path: Path, kind):
        path = path.expanduser().resolve(strict=True)
        if not path.is_file():
            raise ValueError("Input must be a regular file")
        with path.open("rb") as source:
            record = self.request("POST", "/inputs", params={"kind": kind}, content=source,
                                  headers={"Content-Type": "application/octet-stream", "Content-Length": str(path.stat().st_size)}).json()
        return {"asset_id": record["asset_id"], "kind": record["kind"]}

    def export(self, artifact, path: Path, force=False):
        target = path.expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".hapa-h3-", delete=False) as output:
                temp = Path(output.name)
                digest = hashlib.sha256()
                with self.http.stream("GET", artifact["download_url"]) as response:
                    response.raise_for_status()
                    for chunk in response.iter_bytes():
                        digest.update(chunk)
                        output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
            if digest.hexdigest() != artifact["sha256"]:
                raise RuntimeError("Export checksum does not match the artifact")
            if force:
                os.replace(temp, target)
            else:
                os.link(temp, target)  # atomic no-clobber publication
            return str(target)
        finally:
            if temp:
                temp.unlink(missing_ok=True)


def job_from_args(args, client):
    raw = json.loads(args.job.expanduser().read_text()) if args.job else {}
    for name in ("prompt", "preset", "backend", "seed", "width", "height", "frames", "steps", "acceleration", "attention", "reference_image_short_edge"):
        value = getattr(args, name)
        if value is not None:
            raw[name] = value
    if args.no_audio:
        raw["audio"] = False
    files = []
    for name in ("first_frame", "last_frame"):
        if getattr(args, name):
            files.append((name, getattr(args, name), "image"))
    for kind in ("image", "video", "audio"):
        files.extend(("references", path, kind) for path in getattr(args, "ref_" + kind))
    # Validate shape before any upload; placeholders are replaced only after validation.
    tentative = dict(raw)
    tentative["references"] = list(raw.get("references", []))
    for name, path, kind in files:
        if not path.expanduser().is_file():
            raise ValueError(f"Input file not found: {path}")
        value = {"asset_id": str(uuid.UUID(int=0)), "kind": kind}
        if name == "references":
            tentative[name].append(value)
        else:
            tentative[name] = value
    H3Job.model_validate(tentative)
    if args.dry_run and files:
        raise ValueError("For a no-write dry run, import inputs first and use their asset IDs in --job")
    raw["references"] = list(raw.get("references", []))
    for name, path, kind in files:
        asset = client.upload(path, kind)
        if name == "references":
            raw[name].append(asset)
        else:
            raw[name] = asset
    return H3Job.model_validate(raw).model_dump(mode="json")


def main(argv=None):
    client = None
    active_job = None
    try:
        args = build_parser().parse_args(argv)
        if args.command == "serve":
            if not 1024 <= args.port <= 65535:
                raise ValueError("Port must be between 1024 and 65535")
            os.environ["HAPA_MEDIA_NODE_HOST"] = "127.0.0.1"
            os.environ["HAPA_MEDIA_NODE_PORT"] = str(args.port)
            from ..app import create_app
            import uvicorn
            uvicorn.run(create_app(), host="127.0.0.1", port=args.port, workers=1,
                        timeout_graceful_shutdown=45, access_log=False)
            return 0
        client = Client(args.base_url)
        if args.command in {"doctor", "schema", "node", "jobs"}:
            result = client.request("GET", "/" + args.command).json()
        elif args.command == "import":
            result = client.upload(args.path, args.kind)
        elif args.command == "export":
            job = client.request("GET", "/jobs/" + str(args.job_id)).json()
            if job["status"] != "succeeded" or not job.get("artifact"):
                raise ValueError("Only a successful artifact can be exported")
            result = {"ok": True, "job_id": str(args.job_id), "artifact_id": job["artifact"]["asset_id"],
                      "sha256": job["artifact"]["sha256"],
                      "output": client.export(job["artifact"], args.output, args.force)}
        elif args.command in {"status", "cancel", "log", "handoff"}:
            route = "/jobs/" + str(args.job_id) + ("/" + args.command if args.command != "status" else "")
            response = client.request("POST" if args.command == "cancel" else "GET", route)
            result = {"log": response.text} if args.command == "log" else response.json()
        elif args.command == "reuse":
            old = client.request("GET", "/jobs/" + str(args.job_id)).json()
            job = dict(old["request"], parent_job_id=str(args.job_id))
            result = client.request("POST", "/jobs", json=job, headers={"Idempotency-Key": args.idempotency_key or str(uuid.uuid4())}).json()
        elif args.command == "generate":
            if args.output and args.output.expanduser().exists() and not args.force:
                raise ValueError("Output already exists; choose another path or pass --force")
            if args.asynchronous and args.output:
                raise ValueError("--output requires waiting; omit --async")
            body = job_from_args(args, client)
            key = args.idempotency_key or str(uuid.uuid4())
            result = client.request("POST", "/validate" if args.dry_run else "/jobs", json=body, headers={"Idempotency-Key": key}).json()
            if not args.dry_run:
                active_job = result["job_id"]
                print(json.dumps({"job_id": active_job, "idempotency_key": key, "status": result["status"]}), file=sys.stderr)
                started = time.monotonic()
                previous = None
                while not args.asynchronous and result["status"] not in {"succeeded", "failed", "cancelled", "interrupted"}:
                    if time.monotonic() - started > args.timeout:
                        raise TimeoutError(f"Client wait timed out; job {active_job} remains inspectable via status/cancel")
                    current = (result["status"], result["stage"])
                    if current != previous:
                        print(json.dumps({"job_id": active_job, "status": current[0], "stage": current[1]}), file=sys.stderr)
                        previous = current
                    time.sleep(1)
                    result = client.request("GET", "/jobs/" + active_job).json()
                if args.output and result["status"] == "succeeded":
                    result["output"] = client.export(result["artifact"], args.output, args.force)
        print(json.dumps(result, indent=2))
        return 1 if result.get("ok") is False or result.get("status") in {"failed", "cancelled", "interrupted"} else 0
    except KeyboardInterrupt:
        if client and active_job:
            try:
                client.request("POST", "/jobs/" + active_job + "/cancel")
            except Exception:
                pass
        print(json.dumps({"ok": False, "error": {"code": "interrupted", "message": "CLI interrupted", "job_id": active_job}}))
        return 130
    except Exception as e:
        print(json.dumps({"ok": False, "error": {"code": "h3_cli_error", "message": str(e)}}))
        return 1
    finally:
        if client:
            client.http.close()

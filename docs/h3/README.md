# Hapa H3 Media Node

Status: verified local prototype on Apple M3 Ultra. Exact tested modes, sizes, timings and limitations are recorded in [ACCEPTANCE.md](ACCEPTANCE.md).

H3 is a capability of Hapa MLX Station: one Pydantic job contract feeds the media service, HTTP API, shell CLI, browser editor and graph descriptor. Hapa owns job admission, persistence, provenance and artifacts. [VPIPE by tgo-app-dev](https://github.com/tgo-app-dev/vpipe) owns model execution. [MiniMax H3](https://github.com/MiniMax-AI/MiniMax-H3) owns the model; the [Comfy-Org checkpoint repack](https://huggingface.co/Comfy-Org/MiniMax-H3) supplies the weights. These remain independently attributed upstream projects.

## Use

Open **H3 VIDEO + AUDIO** in the Media Forge header, or visit `http://127.0.0.1:8723/media/h3`. The page establishes its local session automatically. Select text, keyframes or references, choose a preset, submit, and inspect the queue, backend output, video preview and provenance. Reuse restores every parameter and the resolved seed while adding parent lineage. Cancel waits for backend cleanup before reporting cancellation.

```bash
hapa media h3 doctor
hapa media h3 generate --prompt "A woman walks along a windy Puget Sound beach at sunset. Waves and wind are audible." --preset balanced --output ~/Movies/hapa-test.mp4
hapa media h3 generate --first-frame ./start.png --last-frame ./end.png --prompt "She turns toward the water while the wind moves her hair." --preset quality
hapa media h3 generate --ref-image character.png --ref-video motion.mp4 --prompt "Preserve the character identity and reinterpret the scene." --preset quality
hapa media h3 jobs
hapa media h3 status JOB_UUID
hapa media h3 log JOB_UUID
hapa media h3 cancel JOB_UUID
hapa media h3 reuse JOB_UUID
hapa media h3 handoff JOB_UUID
hapa media h3 export JOB_UUID --output ~/Movies/hapa-test.mp4
```

JSON goes to stdout; progress goes to stderr. Failed/interrupted/cancelled jobs and unready doctor reports exit nonzero. `generate` waits by default; `--async` only submits. Exports verify SHA-256 and refuse overwrite unless `--force` is explicit. Without `--output`, the completed video remains in the station artifact store. `--seed` reproduces parameter selection; exact bitwise output is not promised across hardware/runtime changes. A client wait timeout leaves the job running and returns its ID. Ctrl+C requests cancellation of an acknowledged job.

Use `--job request.json` to submit the canonical document. `--idempotency-key KEY` makes repeated identical submissions return the original job; a different payload gets HTTP 409. Identical file imports return the same immutable input ID. For scripts, prefer explicit seeds and saved canonical job JSON. A transport error is never blindly replayed.

`generate --dry-run` calls the service validator and performs no generation or writes. For file-conditioned dry runs, import files first with `hapa media h3 import image.png --kind image`, then use returned input IDs in `--job`. The UI's **Inspect job** imports selected files and validates without generating.

## Contract and API

`GET /v1/media/h3/schema` returns the actual `H3Job` JSON Schema and preset definitions. The schema is generated from `hapa_media_node/h3/contract.py`; there is no separately maintained UI or CLI schema. Unknown fields and unsupported combinations are rejected.

```json
{
  "contract_version": "hapa.media.h3.job.v1",
  "prompt": "Wind moves through the grass as the camera approaches the shore.",
  "backend": "vpipe",
  "preset": "balanced",
  "seed": 42,
  "audio": true,
  "references": []
}
```

API/CLI use the existing station bearer token file, never query parameters. Browser authority stays in an HttpOnly, SameSite=Strict cookie. Mutations require the exact literal loopback origin, same-origin fetch metadata and CSRF. Sessions expire after one hour. One typed authentication rejection before dispatch may refresh/retry; ambiguous failures do not replay jobs.

| Method | Route after `/v1/media/h3` | Result |
| --- | --- | --- |
| GET | `/doctor` | Backend readiness, model preparation, tools and prior generation evidence |
| GET | `/schema` | Canonical job schema and presets |
| GET | `/node` | Versioned graph node invocation descriptor |
| POST | `/inputs?kind=image` | Raw file import; kinds image/video/audio |
| POST | `/validate` | Resolved request and readiness; no job or generation |
| POST | `/jobs` | Accepted durable job, HTTP 202; optional Idempotency-Key |
| GET | `/jobs?limit=50&offset=0` | Bounded job history |
| GET | `/jobs/{id}` | Status, stage, timestamps, resolved parameters, execution and artifact |
| POST | `/jobs/{id}/cancel` | Idempotent cancellation request |
| GET | `/jobs/{id}/events?after=0` | Monotonic lifecycle events |
| GET | `/jobs/{id}/log` | Last 64 KiB of backend output |
| GET | `/jobs/{id}/handoff` | Portable artifact, source node and frame-based clip descriptor |
| GET | `/assets/{id}` | Station asset metadata |
| GET | `/assets/{id}/download` | Authenticated, range-capable media |
| GET | `/docs` | These operator docs |

API calls can use the Python `hapa_media_node.h3.cli.Client` (same client used by the CLI), or any HTTP client. POST the JSON document to `/v1/media/h3/jobs`; poll its returned `job_id` until terminal. Success embeds `artifact`; failures carry a typed `error`. Pipeline identity and output fields never depend on the backend implementation.

### Modes and presets

Text and first/last-frame generation use FL2VA. Reference-conditioned generation uses Ref2VA. References influence the full clip and cannot act as fixed frame anchors. Last-frame-only is also supported. The adapter maps these into native VPIPE pipeline ports.

| Preset | Canvas | Frames at 24 fps | Steps |
| --- | --- | --- | --- |
| draft | 512 × 288 | 39 / 1.625 seconds | 4 |
| balanced | 960 × 544 | 124 / 5.167 seconds | 8 |
| quality | 1344 × 768 | 124 / 5.167 seconds | 16 |

These are transparent starting settings, not measured speed/quality guarantees. No Turbo LoRA or lossy attention acceleration is silently enabled. Current preparation uses the upstream BF16 transformer/encoder, FP16 video VAE and FP32 audio VAE. Output frames must be `5 + 17*n`, through 345; width/height must be multiples of 32 within the node's 2,088,960-pixel budget. FPS is fixed at 24. Explicit overrides are persisted in the accepted request.

Inputs are immutable snapshots in the existing station asset registry, with SHA-256 provenance. Each upload is capped at 512 MiB. Still PNG/JPEG/WebP must contain one frame and at most 32 million pixels. Videos accept MP4/MOV and MKV/WebM, through 60 seconds and 4K; standalone audio references must have no video stream. Ref2VA allows 9 images, 3 videos, 3 audio references, 12 total, with at least one image/video. Reference video soundtracks condition audio too. VPIPE may rescale and truncate reference media; its log records these changes.

## Artifacts, graphs and editors

Successful outputs are real station assets, also available through `/v1/assets/{id}` and `/v1/assets/{id}/download`. The `hapa.media.artifact.v1` envelope includes SHA-256, video timing, optional native audio, prompt, resolved seed, backend/model revisions, source hashes and parent job lineage. Output verification checks dimensions, frame count when reported, FPS, duration, streams and a full FFmpeg decode before publication. These are station-local artifacts; this adapter does not claim per-Card Hypercore custody, mint or fleet publication.

`/node` is the stable graph invocation descriptor. The UI **Use as reference** connects the completed output to the next generation and preserves the parent job. **Export to a Hapa node** downloads `.hapa-media.json`; drag provides `application/vnd.hapa.media+json`. Both carry the same `/handoff` envelope. The `clip` structure supplies `src`, `start_frame`, `duration_in_frames` and `fps` for Forge/Hyperframes/Remotion-style consumers. Consumers authenticate server-side, verify the artifact digest and copy media into their owned package before offline export; do not put bearer tokens into a browser or a composition. Exporting a handoff is not evidence that an unmodified downstream editor accepted it. See the executable client in `examples/h3_graph.py` for an end-to-end producer/consumer route.

## Queue, recovery and resource policy

For a concrete downstream run, `examples/h3_to_hapa_video.py --job-id JOB_UUID --hapa-video-root HAPA_VIDEO_ROOT --output FRESH_RECEIVER_DIRECTORY` consumes the artifact through Hapa Video's existing command spine. It uses that node's deterministic FFmpeg assembly backend, records source provenance in an isolated receiver store, and verifies the resulting video. This is a real assembly handoff, separate from H3 inference and optional Mugen/AutoMV engines. No receiver service or external publication is started.

The H3 queue uses SQLite WAL with atomic acceptance/claims and append-only lifecycle events. One worker runs at a time; at most 32 unfinished jobs are admitted. An OS lock prevents two workers owning the same store. The VPIPE child inherits that lease, so an abrupt parent death cannot immediately admit a duplicate worker while the child still holds it. Normal shutdown cancels the active child, observes termination and closes the lock. If the process is hard-killed, inspect the existing child before restarting; stale running jobs are marked interrupted, never automatically replayed.

VPIPE receives an explicit argv and environment, no shell, no inherited Python/Node/plugin hooks, eight executor workers, one generated pipeline, a four-hour timeout, and bounded TERM/KILL cleanup. Its memory-cap setting is 256 GiB and wired-pool setting 192 GiB. These are VPIPE weight-management controls, not a hard OS allocation ceiling. Other ML applications still consume memory; close or coordinate heavy concurrent workloads. There is no remote backend fallback or automatic model download during generation. h3.c and MLX are extension points, not advertised as installed backends.

Every job retains its request, backend pipeline, bounded log, timestamps and artifact manifest in `data/h3/<job-id>/`. Inputs/outputs use the station artifact directory. Admission requires 10 GiB free. Operators own retention; this node never silently deletes their media.

## Installation and operations

See [local operations](OPERATIONS.md) for the installed CLI, LaunchAgent, storage, recovery and update procedures. The source discovery record is `hapa-node.json`.

Dependencies: station Python 3.11 environment with FastAPI/Pydantic 2/httpx/Pillow, FFmpeg/ffprobe, and the pinned Apple Silicon VPIPE build. Build source starts at upstream VPIPE commit `db8960d6cb4d0a4976c58101948e68fe5b3a71f7`. Apply the [local empty-reference patch](UPSTREAM_PROVENANCE.md#local-empty-reference-patch--2026-09-12) before building; the unpatched revision fails image-only reference jobs and references whose video has no audio stream. Record the resulting local revision in `HAPA_H3_VPIPE_REVISION`.

```bash
git submodule update --init extern/lmdb extern/pugixml extern/metal-cpp
cmake -S . -B build -DVPIPE_BUILD_PYTHON=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build build --target vpipe-cli --parallel 6
```

Preparation uses `scripts/prepare_h3.py --workspace WORKSPACE --binary /absolute/path/to/vpipe`. Its defaults pin the model to `a98869194787969724c7425d95d0ed73ce9202af` and tokenizer to `42ed227ee7df40d41602854ae760620d6eb651fe`; changing them requires an explicit commit hash and fresh acceptance. It downloads the two partitions with shared components, verifies published SHA-256 digests, and writes `hapa-models.json` only after verification. It requires the missing checkpoint bytes plus a 30 GiB reserve. Weights, LMDB, media, tokens and logs stay outside Git. Do not run multiple preparers in one workspace. Restarting preparation may reuse completed files; checksum verification remains mandatory.

Configure `HAPA_H3_VPIPE_WORKSPACE`, `HAPA_H3_VPIPE_BIN`, and `HAPA_H3_VPIPE_REVISION`. Existing `HAPA_MEDIA_NODE_STORAGE_DIR`, `HAPA_MEDIA_NODE_DB_PATH`, `HAPA_MEDIA_NODE_ARTIFACTS_DIR` and `HAPA_MEDIA_NODE_TOKEN_FILE` retain station ownership. The CLI uses `HAPA_H3_URL` or its leading `--base-url` option for alternate ports. `hapa media h3 serve --port 8723` runs the full media station with H3 routes. No broader network binding is offered by this command.

## Verification

```bash
python -m unittest discover -s tests -p 'test_h3.py' -v
python -m unittest discover -s tests
python -m compileall -q hapa_media_node tests scripts/prepare_h3.py
node --check hapa_media_node/h3/web/app.js
```

Fixture tests prove contract/transport/process/artifact mechanics only. Live acceptance must additionally exercise actual FL2VA, keyframe and Ref2VA runs, exported playback, UI operation and downstream consumption. Do not interpret an executable or model-file readiness check as a successful H3 generation. For repeatable local timing and quality comparisons through the same job contract, use the [Avatar Builder benchmark method](BENCHMARK_METHOD.md) and [measured results](BENCHMARK_2026-09-12.md).

For the explicit reference Turbo profiles, experimental sparse attention, and
source-timed music windows, see [H3 acceleration](ACCELERATION.md). Prepared
adapters require their own verified receipt; they are never downloaded by a job.

### pi-H3 first/last-frame card loops

The optional `pi-h3-2step-dwd` and `pi-h3-4step-dwd` acceleration profiles
use the pruned FL2VA INT8 ConvRot transformer and the corresponding original
BF16 DWD adapter from Lakonik/pi-H3. The prepared acceleration receipt must
include both adapter and `base` path, byte count, SHA-256, pinned source revision
and verified status. Both digests are checked at admission and execution.
No weights are fetched during generation. Existing FL2VA text/VAEs are reused.

These profiles accept text and first/last image anchors, not reference audio
or reference-image lists. The adapter controls its two/four-step Euler grid;
its original folder name must retain `2step` or `4step`. Use the same imported
image ID as both anchors for a loop experiment, and `audio: false` for silent
card animation. pi-H3 anchors are fitted with padding to retain card borders.
Matching anchors do not guarantee a visually seamless motion cycle.

API, CLI and browser use the same profile names. Execution provenance records
the pruned base and adapter separately from the reused component model.
This is an experimental local capability; visual quality requires review.

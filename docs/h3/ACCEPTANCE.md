# H3 acceptance record — 2026-09-12

Status: installed and locally verified, including a fresh CLI generation through the relocated backend and launchd service. Scope: a verified local prototype on this machine, not an ecosystem-wide production guarantee.

## Real H3 results

All three cases completed through the canonical Hapa job API and VPIPE adapter. Each output passed stream/dimension/FPS/frame-count/duration checks, full FFmpeg decode, station artifact registration and checksum-verified export. All include native generated audio.

| Case | Job | Canvas / frames / requested steps | Service wall time | Hapa artifact |
| --- | --- | --- | --- | --- |
| text-balanced | `5670a11d-296c-4669-b5de-91fffe4daf5e` | 960×544 / 124 / 8 | 612.4 s | `2e4f24c7-a8c2-4fe3-a964-6dfefd9e275d` |
| keyframes | `7e4fe1a3-badb-4f65-b75f-015a8bbeef4a` | 512×288 / 39 / 4 | 86.9 s | `791e9d2a-90c9-4d63-83da-2e426e179595` |
| references | `43af7451-305a-48fa-8dfa-5ea1f8d63efd` | 512×288 / 39 / 4 | 419.4 s | `22fa9685-431e-40f9-a860-ad8cdb787c24` |

The text case uses the balanced preset's exact defaults: 960×544, 124 frames at 24 fps, 8 requested steps, seed 42. It depicts the requested woman walking along a windy sunset beach. The browser played the actual artifact (`readyState=4`, 960×544, duration 5.184 seconds). A hash-verified copy is exported to `~/Movies/hapa-test.mp4`.

Keyframe and reference cases select the quality preset with explicit **512×288 / 39-frame / 4-step overrides** for bounded mode acceptance (seeds 43 and 44). Both reference the text job in their parent lineage. These results establish conditioning and transport behavior; they do not benchmark the full 1344×768 / 124-frame / 16-step quality preset or prove identity preservation across arbitrary inputs. Backend logs record reference resizing, truncation and conditioning stages.

The acceptance helper initially sought beyond the final video frame because the container/audio duration extends past the last frame. The H3 job itself succeeded. The helper was corrected to extract by frame index; the completed job and exported checksum were verified before resuming. No inference was repeated, and the exited process tree was inspected before the controlled resumption.

## Native downstream consumption

The source artifact was consumed by Hapa Video's existing command/router/worker spine in a separate receiver store, with the source artifact and hash in command provenance. Its deterministic FFmpeg assembly backend produced a real 1280×720, 150-frame H.264/AAC video; independent FFprobe and full decode verification rejected the possibility of its non-video fallback sentinel. Receiver task: `7e3a50f6-381a-4d28-85d7-28022f0b6deb`; output SHA-256: `ba8bddbe690da42dde574e0336af1b67b34458b21db4a669d7ac8717fd618699`.

This proves the supplied Hapa Video consumer route. It is separate from H3 inference and does not claim Mugen/AutoMV inference or unmodified Forge, Hyperframes or Remotion importer compatibility. Those editors can consume the portable composition/clip contract through their corresponding importer. No Card mint, Hypercore custody or fleet publication occurred.

## Host and upstream preparation

- Apple M3 Ultra (`Mac15,14`), 549,755,813,888 bytes unified memory, macOS 26.2.
- VPIPE `db8960d6cb4d0a4976c58101948e68fe5b3a71f7`, AppleClang 17, Release build, Python extension disabled, six compiler jobs, runtime Metal shader compilation. CLI version `0.1 (db8960d*0)`; GPU probe reports valid Metal. M5 matrix cores are unavailable as expected on M3.
- Both model partitions verified: Comfy-Org/MiniMax-H3 `a98869194787969724c7425d95d0ed73ce9202af`. Tokenizer: MiniMaxAI/MiniMax-H3 `42ed227ee7df40d41602854ae760620d6eb651fe`.
- Selected checkpoint bytes: 189,880,333,296, plus tokenizer metadata. Both the native fetcher and Hapa preparation checked published SHA-256 values. Shared encoder/VAEs are stored once. Model preparation completed and exited before installation.
- Execution uses BF16 transformer/encoder, FP16 video VAE and FP32 audio VAE. No Turbo LoRA, cloud fallback or lossy attention acceleration was enabled. VPIPE's memory budgets are not hard OS limits.

## Contract, lifecycle and UI evidence

- Full station suite: **37 tests passed** in 7.501 seconds with loopback permission for existing port tests. Final focused H3 suite: **22 tests passed** in 7.318 seconds after damaged-receipt handling was refined. Python compilation, JavaScript syntax and source whitespace checks passed.
- Coverage includes strict job validation, schema/OpenAPI generation, CLI contract construction, idempotency under concurrent submissions, snapshots/tamper detection, cancellation, process environment/forced-kill cleanup, worker lease, interrupted-job recovery, artifact publication, authenticated HTTP, CSRF/origin/body limits, and complete station lifecycle/discovery.
- The initial fixture HTTP/CLI/browser/graph proof used encoded test media and is explicitly not model evidence. Browser submission, preview, complete parameter reuse and reference chaining passed. Its service process exited and temporary tab closed.
- Live browser verified the real generation queue, detail selection, progress/log inspection and actual video playback. Desktop/phone layout checks and the scrollbar correction are in `docs/audits/2026-09-12-h3-live-final.md`. Later polling preserves unchanged job buttons and periodically refreshes backend health.
- Front-door `npm run check`, `npm run smoke:cli`, and `npm run smoke:desktop` passed. Offline unrelated nodes are reported as offline by the probes.

## Limits retained

One H3 generation runs at a time. h3.c and MLX remain backend extension points. Full quality settings, sustained multi-day service operation, every input combination and every external editor are not claimed tested. A power loss at the cross-store artifact-publication boundary can leave an orphaned verified asset; recovery marks the job interrupted and never silently repeats inference. See `OPERATIONS.md`.


## Installed service acceptance

The prepared runtime was moved into `~/.hapa/media/h3/` on the same filesystem after all preparation/inference processes and the temporary service exited. The installed VPIPE binary uses `@loader_path/../lib`, loads the adjacent `libvpipe.0.dylib`, retains the pinned version, and passes the Metal GPU probe after local ad-hoc signing. It no longer depends on the build-directory rpath.

`~/.local/bin/hapa` invokes the owning station environment from any working directory. `ai.hapa.media.h3` is loaded as a per-user LaunchAgent on literal loopback port 8723. The actual global `hapa media h3 doctor`, run from a temporary directory, returned `ok=true`, `worker_ready=true`, both partitions ready, and `generation_verified=true`. An idle restart was verified while applying the final adapter correction. Startup/error logs remain in the runtime; routine HTTP access logging is disabled.

The first installed no-audio smoke (`bb23ad4f-5a4f-4229-81dd-07076c71467f`) exposed a sink-port error: VPIPE requires exactly one `save-video` input when audio is disabled. The adapter supplied a disconnected second port, which VPIPE warned about and skipped while returning exit code zero. Hapa's missing-output verification correctly kept the job failed with no artifact. The child exited and was inspected before the correction and explicit controlled retry. A regression check now enforces the upstream sink port count in both audio modes.

The corrected global CLI run `cc351fba-1abd-4bf1-8bd7-e4a3fb30b222` succeeded in 105.3 seconds at 512×288, 39 frames, four steps, seed 45, **without audio**. Artifact `3ce506b0-0393-425a-b77a-a43238f6c7bf`, SHA-256 `a1699647ae1384e789325e535ee3d747dbe8946da2ffeecc29e18cd53c215311`, was exported and verified at `~/Movies/hapa-h3-installed-smoke.mp4`. The original requested beach clip remains at `~/Movies/hapa-test.mp4`.


The installed source passed the full 37-test station suite (7.552 seconds). After the sink correction, the 22-test H3 suite passed (7.465 seconds); installed-generation evidence directly covers the corrected path. Syntax/compile/whitespace checks passed. Node Space discovers the new flow, its narration matches the wiki, all source-manifest doc pointers resolve, and local node-registry routes match the source manifest.

## Subsequent Avatar Builder benchmark

The [Avatar Builder benchmark](BENCHMARK_2026-09-12.md) extends these installation checks with controlled first/last, image-reference, silent-video-reference, step-count, resolution and duration comparisons. It retains the original measurements above at their original backend revision. The later pass also records an image-only-reference failure, a minimal upstream empty-modality correction, its native regression tests and successful live reference results. See that record for measured quality observations and scope limits.

## November 30, 2026 — reference acceleration prototype

Pinned VPIPE `41a694a28fa28795d83fd8af748840c855fc1cf0` completed a real
image-plus-audio reference canary and three 226-frame, 24fps, 960×544 cases on
M3 Ultra. All used the same source image, nine-second audio excerpt, prompt and
seed, exact attention, and a 544-pixel reference short edge for the full cases.
Base BF16 eight-step wall time: 1453.57s; Ref2VA Turbo4: 759.28s; Ref2VA Turbo8:
1409.22s. These are single-trial recipe comparisons under existing workstation
load, not an isolated benchmark or a comparison with the prior engine.

The review derivatives contain exactly 216 frames and nine seconds of original
source audio. Native generated soundtracks are retained separately. Sampled
frames remain coherent; full motion quality, musical synchronization and human
creative acceptance remain open. Ref2VA reference conditioning does not promise
an exact first-frame anchor. Sol attention, ANE and compressed models are not
qualified by these runs.

The shared API/CLI/browser acceleration fields passed the station suite
(53 passed, two existing skips); 13 native reference tests passed. Browser
selection of Turbo4 visibly resolved to four steps. The updated service passed
doctor and retained the existing model and external media stores. The original
engine/configuration and SQLite backup snapshots remain available for rollback.
This scoped acceptance does not re-certify every old generation mode or consumer.

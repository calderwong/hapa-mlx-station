# H3 implementation record

Status: installed and locally verified. All three H3 modes, a relocated video-only CLI generation, and Hapa Video assembly evidence are recorded in ACCEPTANCE.md.

Reviewed the live Hapa Protocol Standards, Process Boundary Safety, station AGENTS/README, and NeonBlade design sources on 2026-09-12. The owning repository is hapa-mlx-station. Work is isolated in a local clone before installation. Existing image behavior is retained; H3 uses a separate durable queue and the station artifact store.

## Process static review

Build: agent shell -> git dependency fetch or CMake -> make (maximum 6 concurrent compiler children) -> compiler/linker. No automatic retry. Build targets only the VPIPE CLI. Python extension disabled; no application launches during build.

Runtime: one Hapa service -> one H3 worker thread -> one VPIPE process with a single pipeline. Input pipeline is generated exclusively by the adapter, never supplied by API callers. VPIPE stage threads use its bounded session executor; it does not fork the Hapa orchestrator. Model preparation is a separate explicit operation. Runtime child environment is allowlisted, argv is explicit with shell disabled, and the worker role is marked. Process group owns termination; bounded TERM then KILL and observed wait. Auxiliary ffprobe/ffmpeg children are serial with fixed timeouts. One H3 worker per storage root via OS lock; no retries of inference. Crash recovery interrupts running jobs rather than silently replaying costly work. API/CLI/browser retries require idempotency keys.

Verification harnesses are file based. Check child cleanup, queue races, cancellation, recovery, malformed inputs, auth, artifact provenance, and UI/API/CLI contract parity. Inspect any stalled process before retry. Runtime proof and source/model revisions will be recorded separately from fake-backend contract tests.

## Verification refinements

The legacy port-allocation harness creates eight spawn-context Python workers and one resource tracker; workers execute a named target, wait at most 10 seconds, release leases, then exit. Parent collection is bounded at 20 seconds with join/termination cleanup. Its first sandbox run never reached worker creation because socket bind was denied. The exact four tests passed under loopback permission.

The H3 fixture HTTP process used one service worker and serial FFmpeg/ffprobe children. It was stopped after CLI/browser/graph proof and observed exiting. Fixture media is excluded from source and never reported as model inference. The new worker test found a repeated-close error; cleanup now releases and clears the lease handle. A shutdown claim guard prevents clearing a cancellation signal after shutdown starts. Full-station startup arranges cleanup before either worker starts.

Model preparation uses four VPIPE executor threads plus its native bounded eight concurrent download ranges. It runs one partition at a time and shares the encoder/VAEs. No inference is launched by model preparation.


## Final integration boundary review

The acceptance helper is one HTTP client, with serial bounded FFmpeg frame-extraction children. It never spawns another orchestrator or automatically retries inference. Its original last-frame seek produced no file; the child exited, the successful artifact stayed intact, and an explicit resume checked the request and output hash before proceeding by frame index.

The Hapa Video consumer uses the existing node's command spine in an isolated receiver store. It invokes exactly one synchronous worker claim, no daemon thread. Its selected deterministic backend performs serial FFprobe (20-second bound) and FFmpeg (120-second bound) operations, and the Hapa wrapper independently verifies the resulting MP4. No Mugen binary, remote drama endpoint or Card mint is enabled. All receiver processes exited.

Installation moves the prepared models on the same filesystem, copies the reviewed executable/library, creates the CLI wrapper and a per-user LaunchAgent, then verifies the installed loader and a fresh generation. Launchd owns one service process; the service owns its worker and backend process groups. The bootstrap is performed only after the temporary service and model preparer have exited. No unrelated service is terminated.

Node Space registration is a static flow sidecar plus source/wiki links. The existing local discovery smoke commands read files and probe services, without starting desktop processes. Board design evidence is append-only. The original front-door edits to AGENTS, Protocol Standards and Node Map remain outside this task's commits.


The final installed no-audio smoke exposed a native `save-video` configuration mismatch (one enabled stream requires one input port). VPIPE warned and skipped that sink, then returned zero. Hapa failed the job because no MP4 existed. After observing the child exit, the adapter was corrected, its port contract regression passed, the idle service was restarted, and one new idempotent smoke succeeded. The failed record remains inspectable. This validates why process exit alone cannot establish artifact success.

The final UI refinement preserves unchanged queue buttons across polling and refreshes backend readiness periodically without resetting backend selection. Reused custom geometry/steps are reflected in the visible settings readout rather than displaying only the preset defaults. The service and source manifests remain scoped to local prototype evidence.

## Falka video-puppet experiment — November 17, 2026

The requested first/last-frame pilot uncovered a long-lived service resource
failure before inference: hundreds of SQLite descriptors were retained, both
workers failed opening their databases, and the listener reset connections.
Explicit connection closure repairs the cause. Both queues were empty before
one managed service replacement; the first reload raced shutdown, so its
corrective bootstrap occurred only after the old process had exited. No extra
supervisor, model download or inference retry was introduced.

The same pilot adds optional mounted H3 media placement while retaining local
queue/catalog metadata and legacy references. Tests cover connection closure
without garbage collection, commit/rollback, deduplicated external imports and
missing-mount rejection. Exact run receipts and private generated media remain
outside Git. MiniMax H3/VPIPE remain the upstream model/runtime; Hapa owns the
queue, storage adaptation and experiment. Raw endpoint reconstruction must not
be described as pixel-identical to supplied anchors or as a seamless loop.

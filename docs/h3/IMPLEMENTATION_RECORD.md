# H3 implementation record

Status: implementation in progress; no real generation claim yet.

Reviewed the live Hapa Protocol Standards, Process Boundary Safety, station AGENTS/README, and NeonBlade design sources on 2026-09-12. The owning repository is hapa-mlx-station. Work is isolated in a local clone before installation. Existing image behavior is retained; H3 uses a separate durable queue and the station artifact store.

## Process static review

Build: agent shell -> git dependency fetch or CMake -> make (maximum 6 concurrent compiler children) -> compiler/linker. No automatic retry. Build targets only the VPIPE CLI. Python extension disabled; no application launches during build.

Runtime: one Hapa service -> one H3 worker thread -> one VPIPE process with a single pipeline. Input pipeline is generated exclusively by the adapter, never supplied by API callers. VPIPE stage threads use its bounded session executor; it does not fork the Hapa orchestrator. Model preparation is a separate explicit operation. Runtime child environment is allowlisted, argv is explicit with shell disabled, and the worker role is marked. Process group owns termination; bounded TERM then KILL and observed wait. Auxiliary ffprobe/ffmpeg children are serial with fixed timeouts. One H3 worker per storage root via OS lock; no retries of inference. Crash recovery interrupts running jobs rather than silently replaying costly work. API/CLI/browser retries require idempotency keys.

Verification harnesses are file based. Check child cleanup, queue races, cancellation, recovery, malformed inputs, auth, artifact provenance, and UI/API/CLI contract parity. Inspect any stalled process before retry. Runtime proof and source/model revisions will be recorded separately from fake-backend contract tests.

## Verification refinements

The legacy port-allocation harness creates eight spawn-context Python workers and one resource tracker; workers execute a named target, wait at most 10 seconds, release leases, then exit. Parent collection is bounded at 20 seconds with join/termination cleanup. Its first sandbox run never reached worker creation because socket bind was denied. The exact four tests passed under loopback permission.

The H3 fixture HTTP process used one service worker and serial FFmpeg/ffprobe children. It was stopped after CLI/browser/graph proof and observed exiting. Fixture media is excluded from source and never reported as model inference. The new worker test found a repeated-close error; cleanup now releases and clears the lease handle. A shutdown claim guard prevents clearing a cancellation signal after shutdown starts. Full-station startup arranges cleanup before either worker starts.

Model preparation uses four VPIPE executor threads plus its native bounded eight concurrent download ranges. It runs one partition at a time and shares the encoder/VAEs. No inference is launched by model preparation.

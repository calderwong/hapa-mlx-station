# H3 Avatar Builder benchmark method

This is an operator benchmark of the installed Hapa job path. It measures real model inference and reviews real output. It does not replace the canonical job contract or change the shipped presets.

The first image-only reference case exposed an upstream empty-modality shape defect and correctly failed without an artifact. The failed job remains in its original ledger. A minimal, separately recorded backend patch preserves the absent modality's feature width; the continuation uses a new manifest/run ID and records the new backend revision. The three completed FL2VA cases are reused as observations, not silently rerun or relabeled as using the patched binary. See `UPSTREAM_PROVENANCE.md` for the patch and the completed benchmark record for revision boundaries.

## Controls and comparisons

Use `scripts/benchmark_h3.py` with a frozen JSON manifest and an output directory outside Git. A manifest contains a `run_id`, named `inputs` with local `path`, `kind`, SHA-256 and optional owner/asset provenance, and up to 24 named `cases`. Each case supplies a canonical `request`, named `first_frame`/`last_frame` or `references`, and optionally `reference_job` naming an earlier case. Explicit seeds are mandatory.

The 2026-09-12 pass takes byte-identical image copies from the canonical Avatar Builder store. Builder remains the origin owner; its authoring data is read-only. The private run manifest retains source Card/asset IDs, image hashes, store hash and source revisions. Images, raw requests, jobs, logs and media remain in runtime storage.

Lumi is the main comparison avatar, with one 412×412 image and a second pose/background for the first/last transition test. Blue supplies a higher-resolution full-body cross-check. The main seed is 314159. Compare one setting at a time: 4/8/16 requested steps, 512/768/1024 square output, 39/56/124/243 frames at 24 fps, first-frame versus first/last versus one/two image references and image+video references, and audio export enabled/disabled. The motion reference is the completed baseline video, preserving its Hapa artifact lineage. A separate frozen ten-second/eight-step follow-up was added after visible background degradation in the four-step result. One final exact baseline repeat checks local run-to-run variation; neither changes the original manifests. The completed total is 21 successful measurements across 20 settings, plus one retained failed pre-fix attempt.

The prompt is held constant within each avatar. Different first/last scenes deliberately test a difficult transition; do not interpret that case as a clean same-scene motion study. A 412-pixel source limits claims of recovered original detail at higher output resolution. Square tests use explicit overrides and are not benchmarks of the preset defaults.

## Measurement and review

- Record service `started_at` to `finished_at` as runtime, separating queue delay. This includes model setup, conditioning, denoising, decoding, verification and artifact publication. Export and review preparation are outside it.
- Retain native stage logs to distinguish denoising and decode from uninstrumented setup/conditioning overhead. Measure from the exact `0%` marker to `100%` or the explicit stage-end marker; a stage can finish without emitting both. Stage timestamps have one-second precision and describe the reported stage span, not exclusive GPU kernel time.
- Run one generation at a time, retain normal filesystem caches, and record output settings, duration, hash, artifact ID and job ID. The installed process reloads models per job; no persistent model-cache optimization is silently added.
- Review the initial, intermediate and final frames plus playback for likeness/features, temporal consistency, intended motion, detail/artifacts, and endpoint adherence. Keep observations separate from numerical timing.
- Luma differences, near-static frame fractions and endpoint reconstruction error are diagnostics, not identity or perceptual quality scores. Never rank quality by sharpness or pixel similarity alone.
- The first pass uses single observations on a shared workstation, with fixed case order and no thermal or other-application isolation. Ratios are directional local measurements, not universal speedups or confidence intervals. Seed and scene replication are needed before changing defaults.

## Bounded execution

The benchmark orchestrator makes HTTP calls only; it does not launch model processes, shells, workers or threads. The existing H3 service owns one VPIPE process and its tested TERM/KILL/wait cleanup. Maximum benchmark fan-out is one acknowledged generation, with at most 24 total cases and no inference retries. Per-job observation is bounded by `--job-timeout` (14,430 seconds by default); the backend has its existing four-hour timeout. SIGTERM/interrupt requests cancellation and makes at most 20 terminal-state checks, separated by one-second sleeps and bounded individually by the canonical Client HTTP timeout. It reports unresolved cleanup explicitly.

A pre-dispatch intent is written before POST. An ambiguous submission is never automatically replayed. `--resume` requires an identical manifest and re-observes acknowledged jobs or verifies completed exports. Changed inputs, changed requests, failed jobs and tampered exports stop the pass. `--through CASE` ends an adaptive pass after that case without changing the manifest. A completed first pass can then be resumed through later cases without repeating inference.

Static review: HTTP orchestrator → existing service worker → one VPIPE child; review decoding separately bounds OpenCV compute/decoder threads to one and creates no child process. Pre/post checks record service survival and absence of inference/benchmark descendants. The four dedicated orchestration tests cover acknowledged-result reuse, ambiguous-intent rejection, export tamper rejection and artifact/parent resolution. Fixture tests never count as model evidence.

```bash
python scripts/benchmark_h3.py --manifest PLAN.json --output-dir RUN_DIRECTORY --through FIRST_PASS_CASE
python scripts/benchmark_h3.py --manifest PLAN.json --output-dir RUN_DIRECTORY --resume
python -m unittest discover -s tests -p test_h3_benchmark.py
```

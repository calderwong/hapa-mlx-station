# Avatar Builder local-H3 missing-loop queue

Status: working local-first prototype. It publishes review candidates into the existing Hapa Avatar Builder Reference Media library; it does not approve, canonize, mint, or publicly activate them.

## Purpose

`scripts/h3_builder_loop_queue.py` finds completed Avatar Builder Reference-image jobs that have no completed loop attached, generates exact five-second loops through the existing local MiniMax H3 service, and publishes only technically valid, visibly active results back through Avatar Builder's native loop-run contract.

Avatar Builder already joins an image to a loop by the immutable pair:

```text
sourceImageRunId + sourceJobId
```

The queue writes a normal manifest below `~/Library/Application Support/hapa-avatar-builder/Echo Reference Loop Runs/`. The Builder's existing `buildEchoReferenceMediaLibrary` projection discovers that manifest and exposes the loop on the original image/card. No Builder source file, image manifest, catalog record, or Git-tracked store is rewritten.

## Current inventory

The refreshed 2026-09-15 inventory contains 1,359 completed Reference-image jobs across four retained runs. Existing loop manifests attach 770 of them; 589 image jobs have no loop binding. The current Codex live run has 430 images, 131 attached loops, and 299 missing loops. Six images arrived while the pilot was rendering, demonstrating why seeding is additive and repeatable. Some retained runs may contain alternate generations of the same semantic reference, so these are image-job counts rather than unique-card claims.

## Queue lifecycle

1. `scan` reads all image and loop manifests and reports missing exact bindings.
2. `seed` freezes one source run into a deterministic queue. `seed-all` creates one queue per source image run because the Builder join contract gives each loop manifest one `sourceImageRunId`.
3. `run` claims jobs from one queue. `work` selects queued local-H3 manifests across the Builder runtime root. A global file lock prevents two local-H3 workers from competing for Metal.
4. Each job verifies the source path and SHA-256, freezes a timed first-frame H3 request, and records an opaque claim plus append-only queue event.
5. The existing H3 card-loop runner imports the image, submits the canonical job, preserves the model artifact, and creates a silent 5.000-second, 24 fps, 120-frame source-anchored delivery.
6. The queue requires first/last SSIM of at least `0.95` and at least `3%` of pixels moving by `0.5` output pixels per frame outside the seam windows.
7. A passing job is copied into that loop run's `outputs/`, marked `completed`, and becomes visible through the Builder's existing media-library refresh. A technically valid but low-motion candidate becomes `needs_motion_review` with no `outputPath`, so the Builder does not attach it silently.
8. `approve-motion` is the explicit operator override for a visually reviewed low-motion candidate. Technically failed candidates cannot be approved through that command.

The motion gate screens frozen-looking outputs; it does not establish semantic correctness, identity, or aesthetic quality. Published outputs retain `generated-candidate`, `humanReviewRequired`, `publicActivation: false`, `canonPromotion: false`, and `mint: false` custody.

## Commands

Inspect all retained runs without writing:

```bash
python scripts/h3_builder_loop_queue.py scan
```

Create a bounded queue for one source image run:

```bash
python scripts/h3_builder_loop_queue.py seed \
  --source-run-id echo-reference-codex-live-2026-09-14 \
  --limit 3 \
  --steps 8 \
  --motion-specs /path/to/reviewed-motion.json
```

Create or extend queues for every run that still has missing bindings:

```bash
python scripts/h3_builder_loop_queue.py seed-all --steps 8
```

Process one job, which is the safe interactive default:

```bash
python scripts/h3_builder_loop_queue.py work --max-jobs 1
```

Drain all seeded queues sequentially only when an operator has intentionally authorized the compute window:

```bash
python scripts/h3_builder_loop_queue.py work --max-jobs 0
```

Inspect one queue or explicitly attach a reviewed low-motion hold:

```bash
python scripts/h3_builder_loop_queue.py status /path/to/manifest.json
python scripts/h3_builder_loop_queue.py approve-motion /path/to/manifest.json \
  --job-id local-h3-loop:JOB_ID
```

Return failed jobs to the queue after correcting a systemic cause. The command preserves the prior error and attempt count in each job's `retryHistory` and appends a queue event:

```bash
python scripts/h3_builder_loop_queue.py retry-failed /path/to/manifest.json \
  --error-contains idempotency_key
```

Motion specifications may be keyed by source job ID, Card ID, Reference ID, Reference title, or Card title. When none exists, a deterministic scene-vocabulary fallback chooses among water/weather, foliage, fire/light, wind/fabric, and a generic existing-element motion rule. A reviewed source-job-specific direction remains the quality path for important cards.

## Pilot proof

The first queue proof used image job `codex-live:29fad83fcaafc4a5` from `echo-reference-codex-live-2026-09-14`. The local H3 result passed on its first attempt:

- H3 job: `96890cdd-f616-4cf1-80e4-40a1b22a1cb2`
- delivery: 512 × 768, 120 frames, 24 fps, 5.000 seconds, silent
- active-pixel fraction: `14.21%`
- first/last SSIM: `0.980470`
- Builder projection: `The Spaghetti Loom` now returns a `loopVideo` URI from `local-h3-reference-pilot-20260915`
- library effect: generated Reference visuals with loops increased from 769 to 770

The boulder, steam, boiling noodles and flame motion are clearly readable while the frame, pot and wooden structure remain stable. The proof generated and attached one candidate only; it did not seed or claim the remaining inventory.

## Runtime evidence

Each queue directory contains:

- `manifest.json`: Builder-compatible queue and attachment record;
- `queue-events.ndjson`: append-only seed, claim, recovery, completion, hold and failure events;
- `evidence/<job>/`: frozen H3 plan, service receipts, source/model/delivery metrics, frames and preview;
- `outputs/*.mp4`: only published Builder-visible loops.

Rerunning a completed queue is idempotent. If a worker exits mid-job, its global file lock is released; the next worker returns the nonterminal claim to `queued` and reuses the frozen H3 idempotency key.

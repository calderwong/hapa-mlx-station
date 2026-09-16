# H3 Hapa Card loops

Status: repeatable local prototype on the installed Apple Silicon VPIPE/BF16 backend. This process does not claim Turbo acceleration or production-wide quality acceptance.

The first measured three-card smoke run is recorded in [REFERENCE_CARD_LOOP_SMOKE_2026-09-15.md](REFERENCE_CARD_LOOP_SMOKE_2026-09-15.md). Its identical first/last conditioning preserved the scene but suppressed useful motion. The corrected FAL-informed strategy and A/B evidence are in [REFERENCE_CARD_MOTION_STRATEGY_2026-09-15.md](REFERENCE_CARD_MOTION_STRATEGY_2026-09-15.md).

`scripts/h3_card_loops.py` turns revision-bound Hapa Avatar Builder Reference Card stills into approximately five-second H3 loop candidates through the existing Hapa Media Node. It does not create another server, artifact store, or model runner. The companion [Avatar Builder missing-loop queue](BUILDER_LOOP_QUEUE.md) wraps this runner in the Builder's existing image-run/loop-run attachment contract.

## Contract

Each selected card is frozen into a plan with its Card/revision ID, source path and SHA-256, compiled prompt, seed, aligned canvas, 124 frames at 24 fps, and eight sampling steps by default. At execution time the process:

1. verifies the frozen source digest;
2. refuses to run beside another active H3 job;
3. imports the still into the existing immutable station asset registry;
4. supplies the asset as FL2VA `first_frame` only, leaving the model room to animate;
5. submits the canonical `hapa.media.h3.job.v1` request through the local API;
6. exports and verifies the station artifact;
7. preserves the station artifact as `model-video.mp4`, then creates an exact five-second silent `video.mp4` with source-still fades over the opening and closing quarter-second;
8. writes poster, first/middle/last frames, `generation.json`, `conformance.json`, `metrics.json`, and `loop-preview-3x.mp4`;
9. appends the completed receipt to a resumable `catalog.json`.

The canonical artifact remains the station Hapa artifact. The three-repeat preview exists only for seam review. The standalone runner keeps source Avatar Builder data read-only. The queue adapter may add a completed loop-run manifest beneath Builder application data, but it never changes the source image or image-run manifest. Generated loops remain proposals requiring human review; they are not identity truth, canon promotion, public activation, or minting.

## Plan a batch

Use current owner paths explicitly. This keeps the process portable and prevents a checkout from silently selecting a stale Builder copy.

```bash
python scripts/h3_card_loops.py plan \
  --reference-run /path/to/hapa-avatar-builder/data/echo-reference-mining/latest.json \
  --media-catalog /path/to/hapa-avatar-builder/data/echo-reference-animated-media.json \
  --source-manifest /path/to/reference-image-production/manifest.json \
  --motion-specs docs/h3/reference-card-motion-specs.example.json \
  --card-id reference:dylan-thomas-good-night \
  --card-id reference:byron-when-we-two-parted \
  --short-edge 512 \
  --steps 8 \
  --seed 314159 \
  --output /path/to/private-run/plan.json
```

Omit `--card-id` and use `--limit N` for a bounded catalog-order sample. Planning verifies every selected image and does not contact the media service or mutate runtime state. `--source-manifest` contributes the original image-generation scene facts. `--motion-specs` is a reviewed Card-ID-to-motion map for details that cannot be reliably inferred from the still's semantic Card summary. Both files are hashed into the plan.

`--anchor-mode first-frame` is the default. `--anchor-mode same-frame` exists only for controlled comparisons; on the current BF16 backend, sending the identical asset as both endpoints produced almost-static results.

The current BF16 baseline uses eight steps. Four steps is an experimental preview setting, not a Turbo preset. No Turbo adapter is installed or implied by this process. Canvas selection keeps the short edge near the requested size, aligns both dimensions to 32, and minimizes aspect error. Use `--short-edge 768` for a higher-resolution card evaluation after a 512-class proof succeeds.

## Run or resume

```bash
python scripts/h3_card_loops.py run /path/to/private-run/plan.json \
  --output /path/to/private-run/results
```

The runner is sequential, bounded, idempotent, and resumable. It never retries an ambiguous job automatically. Reusing the identical output directory skips receipts already in `catalog.json`; changing the frozen plan is rejected. Interrupting the runner requests cancellation of the acknowledged active job.

Run `hapa media h3 doctor` first. The installed service must report `ok=true`, `worker_ready=true`, FL2VA ready, and sufficient disk. If its HTTP listener is alive but requests reset, inspect the LaunchAgent stderr and the two SQLite stores before restarting an idle service.

## Prompt and quality policy

The compiler follows the successful FAL H3 Max Turbo pattern without claiming Turbo equivalence: it combines image-specific source facts with a reviewed motion vocabulary and explicit 0–0.75, 0.75–3.25, and 3.25–5.00 second phases. It tells H3 that the supplied image is an opening anchor rather than a freeze request, asks for movement that is readable at card-game scale, and keeps the camera, identity, anatomy, object count, and composition stable.

The local conformance stage owns the hard delivery guarantees. It removes audio, retimes the native 5.167-second artifact to five seconds, fades from the exact source still for 0.25 seconds, fades back from 4.50–4.75 seconds, holds the still for the last 0.25 seconds, and emits H.264 at 24 fps and 120 frames. The unmodified station artifact remains beside it with its Hapa digest and lineage.

The process records source→first/middle/last and first→middle/last SSIM/PSNR. Endpoint values diagnose the seam; first→middle is a coarse visible-motion signal. It also records seam-excluded dense optical-flow values and luminance range. The most useful prompt-comparison value is `active_pixel_fraction_ge_0_5px`, but no metric establishes semantic correctness: camera drift, global flicker, or anatomy deformation can score highly. Human review should rank identity, face/anatomy, symbols/text, composition, readable subject motion, seam, camera drift, and invented objects before speed.

For motion directions, specify scene-relative displacement rather than strength adjectives: for example, a boat moves `one full boat-length`, a light band travels `the full coffin length`, or a gust crosses `the entire crown`. Pair one broad environmental wave with one focal action when the composition supports it, and state which face, body, object and geometry must remain stable. See the measured prompt variants in [REFERENCE_CARD_MOTION_STRATEGY_2026-09-15.md](REFERENCE_CARD_MOTION_STRATEGY_2026-09-15.md).

## Current environment finding

The 2026-09-15 inventory contains 1,506 active Reference Card records and 853 revision-bound GPT/Codex image packages. Those 853 packages already carry legacy DepthFlow-style adaptive loops, but none carries an H3 card-loop receipt. The H3 batch therefore treats them as upgrade candidates and preserves the legacy loop beside the new H3 candidate. The remaining semantic cards have no eligible revision-bound source still in this catalog and cannot be sent to image-to-video until their art is generated and registered.

## Deliberate gaps

- The installed production baseline is native VPIPE BF16; Turbo v4-600, LightX2V, h3.c, persistent model residency, and sparse attention remain separate measured experiments.
- Static Reference Atlas catalog replacement still uses the existing `ingest-reference-adaptive-loops.mjs` custody path. Generated Reference-image runs use [the local-H3 queue adapter](BUILDER_LOOP_QUEUE.md), which publishes through the Builder's native `sourceImageRunId + sourceJobId` join without replacing catalog records.
- Automatic visual motion-spec generation is not installed. Source image prompts provide scene facts, but a human-reviewed motion map remains the quality path for cards whose image prompt did not name visible objects.

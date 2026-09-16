# Reference Card H3 loop smoke — 2026-09-15

Status: technical pass, motion-quality fail. The outputs decoded and closed their seams, but identical first/last conditioning suppressed visible animation. This strategy is superseded by [REFERENCE_CARD_MOTION_STRATEGY_2026-09-15.md](REFERENCE_CARD_MOTION_STRATEGY_2026-09-15.md).

## Scope

This run exercised `scripts/h3_card_loops.py` against three revision-bound Reference Card stills from the Hapa Avatar Builder. The cards cover a face/fabric scene, a rain/light scene, and a foliage/environment scene. The original stills and Builder catalogs remained read-only.

The runner submitted one job at a time through the installed Hapa Media Node at `127.0.0.1:8723`. It used the same immutable source asset for both FL2VA endpoints, a locked-camera loop prompt, a fixed seed, 480 × 640 output, 124 frames at 24 fps, no audio, and four sampling steps. Four steps was selected only to bound this smoke test. The documented BF16 production baseline remains eight steps.

Environment:

- backend: VPIPE BF16, revision `100085f1fb161ad3b9baa44814a73c664ec5257f`
- model: `Comfy-Org/MiniMax-H3-FL2VA`, revision `a98869194787969724c7425d95d0ed73ce9202af`
- mode: first/last-frame FL2VA with identical endpoints
- Turbo adapter: not installed and not claimed

## Measured results

| Card | Job | Runtime | Output | Source→first SSIM | Source→last SSIM | First→last SSIM |
| --- | --- | ---: | --- | ---: | ---: | ---: |
| `reference:dylan-thomas-good-night` | `048318f4-c49f-4f04-a9e3-9c9d494ae8af` | 177.504 s | 1,305,776 B | 0.869157 | 0.871163 | 0.944806 |
| `reference:byron-when-we-two-parted` | `e2095178-3c55-441f-a488-f6b781eb2f06` | 183.875 s | 1,250,757 B | 0.899269 | 0.899465 | 0.954487 |
| `reference:kew-yew-symbolism` | `c066d6eb-a152-48aa-a4bd-04866187287c` | 185.845 s | 1,346,644 B | 0.830517 | 0.835265 | 0.939560 |

Every artifact decoded successfully as H.264, 480 × 640, 124 frames, 24 fps, 5.166667 seconds, with no audio stream. Artifact SHA-256 values and complete request, execution, source, and custody provenance are in the result catalog.

The SSIM values are seam diagnostics, not identity or aesthetic scores. The first/last endpoint agreement was high across all three candidates, but subsequent playback review found that motion was too weak to function as a living card. The same-image endpoint constraint and preservation-heavy prompt made the clips effectively static. Stable composition alone is not acceptance.

## Outputs

The private run root is:

`/Users/calderwong/Documents/Codex/2026-05-27/can-you-do-a-servey-of/outputs/h3-reference-card-loop-smoke/results-v2`

Each card bundle contains the canonical `video.mp4`, a three-repeat seam preview, poster, endpoint frames, request, job, backend log, metrics, generation receipt, and contact sheet. The aggregate `catalog.json` is the resumable receipt ledger. Re-running the same frozen plan and output directory skips all completed receipts.

## Operational observations

- The LaunchAgent listener was initially alive while worker threads could not open their SQLite stores. Both databases passed integrity checks and no job was active; restarting the idle service restored readiness. No job was replayed.
- An initial preflight exposed a nullable preset field, and postprocessing exposed FFmpeg portability issues in last-frame selection and WebP encoding. The runner now omits the nullable preset, extracts the last frame by reversal, uses Pillow for the poster, and resumes postprocessing without regenerating an already verified H3 artifact.
- VPIPE reported that the current BF16 shard payload begins eight bytes off a 16-byte boundary, so tensors are copied during load. Repacking with a newer aligned quantization path is a performance optimization target, not a correctness failure.

## Acceptance boundary

This test proves only that the installed Hapa Media Node can repeatedly generate and package endpoint-conditioned H3 artifacts. It does not pass the visible-motion requirement and must not be used as the production card-loop recipe. It does not prove Turbo operation, exact five-second delivery, large-batch throughput, or Builder ingestion. The generated outputs are station-local rejected experiments, not canon, public, or mint-ready artifacts.

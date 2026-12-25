# H3 Avatar Builder benchmark — 2026-09-12

Status: measured local prototype. This report concerns the installed Hapa H3 service on one M3 Ultra workstation, not general model rankings or production guarantees. The operator's local report folder contains the actual MP4s, an A/B comparison page, timing CSV, canonical job JSON, artifact and Hapa handoff records, input ownership/hashes, logs and diagnostic results. Generated media and private machine paths are excluded from Git.

## Practical starting settings

For these Builder images, start with a frame anchor at the source aspect ratio, 512-pixel short edge and eight steps. Four steps is an experimental preview option. Compare a selected short take at 768² for finer edges; sixteen steps or 1024² did not give a proportionate visible improvement in this portrait. Use references when their extra composition or motion guidance serves the shot.

| Intent | Measured Lumi setting | Runtime | Tradeoff |
| --- | --- | ---: | --- |
| Quick preview | First frame, 512², 56 frames, 4 steps | 2.56 min | Recognizable gentle motion; experimental low step count |
| Choose direction | First frame, 512², 56 frames, 8 steps | 3.88–4.07 min | Original and exact repeat; small run variation |
| Required ending | First + last, 512², 56 frames, 8 steps | 4.21 min | Closely matched endpoints; review the transition and hold |
| Longer portrait beat | First frame, 512², 124 frames, 8 steps | 7.88 min | More room for the action |
| Refine a short take | First frame, 768², 56 frames, 8 steps | 7.77 min | Cleaner edges, with regenerated motion/framing |
| Fresh composition | One image reference, 512², 56 frames, 8 steps | 5.29 min | Freer framing and redrawn facial details |

For a ten-second finished shot, the eight-step follow-up materially improves late background coherence over four steps, at 16.76 versus 9.20 minutes. These are explicit overrides, not new shipped presets. Full measurements and visual observations follow.

## What was controlled

Apple M3 Ultra, 32 CPU cores, 80 GPU cores, 512 GB unified memory, macOS 26.2. VPIPE executes the BF16 H3 transformer/conditioner, FP16 video VAE and FP32 audio VAE, with the installed 256 GiB memory-cap and 192 GiB wired-pool settings. These are runtime weight-management settings, not measured peak GPU memory. No Turbo LoRA, lossy attention, quantization, cloud backend or persistent model service was added.

Lumi's two original 412×412 Avatar Builder images are the principal controls. The first is a frontal medbay portrait; the last is a three-quarter view in a warm corridor. Blue's 700×1402 full-body Builder image is a second-avatar check. Inputs were copied byte for byte from Builder's canonical store. Builder remains the origin owner and was not edited. The private manifest retains Builder source commit, store hash and asset IDs. The seed is 314159; prompt and source bytes are constant within each avatar's comparisons.

All measurements go through the installed canonical H3 job API, one generation at a time. Runtime is service start to successful artifact publication, including setup, conditioning, denoising, decoding and verification; queue delay and client export are separate. The workstation was shared, caches were retained, case order was fixed, and temperatures were not controlled. See [benchmark method](BENCHMARK_METHOD.md) for reproducibility and bounded execution.

Square output overrides preserve Lumi's aspect ratio. They are not measurements of the landscape `draft`, `balanced` and `quality` presets. In particular, the full 1344×768, 124-frame, 16-step quality preset has not been measured by combining the separate resolution, duration and step comparisons.

## Timing results

| Case | Canvas | Clip (s) | Steps | Runtime (min) | Compute s / video s |
| --- | --- | ---: | ---: | ---: | ---: |
| lumi-first-512-f56-s4 | 512 × 512 | 2.333 | 4 | 2.56 | 65.7 |
| lumi-first-512-f56-s8 | 512 × 512 | 2.333 | 8 | 4.07 | 104.8 |
| lumi-firstlast-512-f56-s8 | 512 × 512 | 2.333 | 8 | 4.21 | 108.2 |
| lumi-ref1-512-f56-s8 | 512 × 512 | 2.333 | 8 | 5.29 | 135.9 |
| lumi-ref2-512-f56-s8 | 512 × 512 | 2.333 | 8 | 6.74 | 173.4 |
| lumi-refvideo-512-f56-s8 | 512 × 512 | 2.333 | 8 | 18.70 | 480.8 |
| lumi-first-512-f56-s16 | 512 × 512 | 2.333 | 16 | 6.66 | 171.4 |
| lumi-first-768-f56-s8 | 768 × 768 | 2.333 | 8 | 7.77 | 199.9 |
| lumi-first-1024-f56-s8 | 1024 × 1024 | 2.333 | 8 | 14.95 | 384.4 |
| lumi-first-512-f39-s8 | 512 × 512 | 1.625 | 8 | 2.89 | 106.5 |
| lumi-first-512-f124-s8 | 512 × 512 | 5.167 | 8 | 7.88 | 91.5 |
| lumi-first-512-f124-s4 | 512 × 512 | 5.167 | 4 | 4.70 | 54.6 |
| lumi-first-512-f243-s4 | 512 × 512 | 10.125 | 4 | 9.20 | 54.5 |
| lumi-firstlast-512-f124-s8 | 512 × 512 | 5.167 | 8 | 7.83 | 90.9 |
| lumi-ref1-512-f124-s8 | 512 × 512 | 5.167 | 8 | 9.26 | 107.5 |
| lumi-first-512-f56-s8-silent | 512 × 512 | 2.333 | 8 | 3.78 | 97.2 |
| lumi-refvideo-silent-512-f56-s8 | 512 × 512 | 2.333 | 8 | 18.46 | 474.8 |
| blue-first-512x1024-f39-s4 | 512 × 1024 | 1.625 | 4 | 3.02 | 111.4 |
| blue-ref1-512x1024-f39-s4 | 512 × 1024 | 1.625 | 4 | 4.83 | 178.2 |
| lumi-first-512-f243-s8 | 512 × 512 | 10.125 | 8 | 16.76 | 99.3 |
| lumi-first-512-f56-s8-repeat | 512 × 512 | 2.333 | 8 | 3.88 | 99.8 |

## Visual tradeoffs

**First frame versus first/last.** The short first/last run takes 4.21 minutes versus 4.07 for first-frame-only, a 3.3% increase. Both supplied images are closely reconstructed, with the camera/background transitioning from cool medbay to warm corridor. The final image's neutral expression takes priority over the prompt's smile. Motion settles early. The endpoints intentionally differ in pose and setting, so this is a transition stress case, not a clean same-scene motion experiment.

**One versus two image references.** One reference takes 5.29 minutes; two take 6.74, 27.6% more. Both preserve recognizable braid, ribbon and jacket features while allowing fresh framing and facial details. The two-reference result has a wider torso composition and more animated mouth movement. It does not reproduce the second source as a required final frame, and there is no clear likeness improvement in this sample. Adding reference count should serve a concrete missing detail or viewpoint.

**Four versus eight steps.** At 512² and 56 frames, four steps takes 2.56 minutes versus 4.07 at eight. Both give a recognizable blink/gaze/smile sequence. Eight shows more parallax and background movement; sampled fine detail is similar. Four is an experimental preview shortcut without a distillation adapter, not evidence that it universally matches eight or sixteen steps.

**Image plus video reference.** This takes 18.70 minutes, 4.59× the first-frame source and 3.54× the one-image reference. Native logs attribute 270 seconds to reference encoding, 757 to denoising and 39 to video decoding. The generated clip closely reconstructs the source video's framing, expression trajectory, camera motion and final pose. That is useful guidance, but there is no clear quality gain for this already-suitable source animation. The unchanged scene/action prompt makes this a reconstruction test; it does not establish performance for scene reinterpretation.

**Sixteen steps.** The same 512², 56-frame first-frame request takes 6.66 minutes, 63.6% longer than eight steps. Its expression trajectory and character features remain similar, with slightly different camera parallax. The inspected detail at 512 pixels is comparable. Eight steps is the better starting tradeoff for this gentle portrait; this result does not justify sixteen by default.

**768-pixel output.** At eight steps and 56 frames, 768² takes 7.77 minutes, 1.91× the 512² runtime. Hair, ribbon and jacket edges are cleaner in the inspected native-resolution frames and equal-size playback view. The sampled motion and framing also change, including less lateral parallax. This is a promising final-output refinement after choosing direction at 512, rather than a promise to preserve the exact lower-resolution animation. Added detail is generated from a 412-pixel source.

**1024-pixel output.** This takes 14.95 minutes, 1.92× the 768 runtime and 3.67× the 512 runtime. Detail is clean, but the difference from 768 is modest at equal display size. The sampled expression is a restrained closed-mouth smile with little camera parallax. For this source, 768 is the better final-output compromise; reserve 1024 for a needed larger native frame or selected take.

**Shorter output.** The 39-frame (1.625-second) eight-step run takes 2.89 minutes, 29.2% less than 56 frames. This is close to the 30.4% frame reduction. It produces a clean blink/smile, but the final gaze stays closer to the viewer, realizing less of the requested turn. Use it for a brief gesture; the 2.33-second version gives the action more room.

**Five seconds at eight steps.** The 124-frame (5.167-second) result takes 7.88 minutes: 1.93× the time for 2.21× the duration. Compute per generated second falls from 104.8 to 91.5 seconds. The gaze/head turn builds more gradually into a broader smile, with recognizable character features and continuing motion. No near-static ending is detected under the stated threshold. This is a useful deliberate portrait beat.

**Five seconds at four steps.** This takes 4.70 minutes, saving 40.3% relative to eight steps. The character remains recognizable and the shot builds toward a restrained closed-mouth smile, with somewhat softer detail at equal display size. There is no obvious gross deformation or near-static ending in the reviewed sequence. This is a promising preview/animatic setting; eight remains the conservative final sampling choice.

**Ten seconds at four steps.** The 243-frame (10.125-second) result takes 9.20 minutes, maintaining essentially the same throughput as five seconds (54.5 versus 54.6 compute seconds per generated second). Character features remain recognizable, but the background progressively smears and fine texture gets rougher near the end. The single expression develops slowly over the shot. A separate frozen same-duration eight-step follow-up was added to isolate whether more sampling improves this observed weakness; the original manifests remain unchanged.

**Five seconds with first/last.** At 7.83 minutes, runtime is essentially the same as first-frame-only at this length (7.88). The transition is more gradual and includes a smile before returning to the neutral supplied endpoint. Both endpoints remain close to the sources. Nearly static adjacent pairs fall from 18.2% in the short clip to 6.5%, while the contiguous ending tail remains 0.125 seconds. The added time produces a more developed middle rather than merely extending the final hold.

**Five seconds with one image reference.** This takes 9.26 minutes, 17.5% above same-length first-frame generation. Reference encoding stays near 22 seconds; denoising takes 402 seconds and decoding 77. The character remains recognizable through a gradual gaze shift and broader smile. Composition is wider than in the short reference result, illustrating that a longer request regenerates the sequence rather than extending it. There is no contiguous near-static ending in this sample.

**Silent export.** The 56-frame, eight-step result takes 3.78 minutes, 7.2% below the original audio-enabled baseline. Every decoded video pixel is identical to that baseline. Denoising itself was 14 seconds faster (137 versus 151), accounting for most of the 17.6-second wall-time difference even though the joint denoising path is unchanged. Do not attribute that whole difference to disabling audio. The final audio-enabled repeat reduces the observed difference to 2.6%, as detailed below. The silent artifact has no audio stream.

**Video reference without a soundtrack.** This succeeds in 18.46 minutes versus 18.70 with reference audio, a 1.2% difference. Encoding takes 298 seconds and denoising 717. Packed rows decrease only from 18,425 to 18,232. Input video frames are pixel-identical; generated outputs differ slightly in facial detail but closely follow the same scene and motion. There is no clear visual-quality change. Choose input audio for conditioning intent rather than this small runtime difference. Output audio remains enabled. This also verifies the repaired empty-audio reference path in real inference.

**Blue full-body cross-check.** At 512×1024, 39 frames and four steps, first-frame conditioning takes 3.02 minutes; one image reference takes 4.83, 59.9% more. Both keep the whole figure and recognizable costume/face. The frame anchor gives a small head turn; reference mode produces more body/camera movement and redraws some details. Small suit lettering and diagrams are softened or altered in both. No clear quality gain justifies the reference overhead when the Builder composition is already suitable. These short gentle samples do not establish complex-hand or fast-action quality.

**Ten seconds at eight steps: the follow-up.** At 16.76 minutes, this costs 82.2% more than four steps. The extra work produces a clear improvement in late background coherence and fine detail: the window/monitor geometry stays readable as scene structure instead of the conspicuous smearing in the four-step version. The character remains recognizable, with a long gradual buildup to the smile. Eight steps is the stronger finished-shot choice for this example. This duration costs 2.13× the five-second eight-step job for 1.96× the video length; compute per generated second rises from 91.5 to 99.3 seconds.

**Baseline repeat and small differences.** The final exact repeat takes 232.960 seconds (3.88 minutes), versus 244.479 (4.07 minutes) initially: 4.7% faster, with every decoded video pixel identical. Denoising changes from 151 to 141 seconds. Silent export at 226.845 seconds is only 2.6% faster than the repeat. Small differences such as the short first/last penalty or soundtrack removal are within the scale of observed run variation. Two baseline observations cannot establish a confidence interval or general reproducibility guarantee.

## Interpreting the numbers

A reference is not a fixed keyframe. The Ref2VA checkpoint conditions the whole scene, while first/last generation uses FL2VA frame anchors. These modes differ in both their semantics and model partitions; equal seeds do not make them paired samples from the same distribution.

The pinned reference encoder internally scales images to a 1024-pixel short edge and video to 768, subject to its pixel caps. Reference-video VAE processing reads the full normalized clip; the vision conditioner samples at 2 fps. Thus a 512-pixel output can still pay for much larger reference preprocessing. This pass preserves those backend defaults. Reference canvas controls would require their own quality study rather than assuming a free speedup.

Changing frame count regenerates the entire sequence. The short and long outputs are not extensions of one another, even with the same seed and prompt.

Frame-to-frame luma difference, near-static-pair fraction, contiguous near-static tail and first/last reconstruction error are diagnostics only. They are not face-identification, semantic-motion or perceptual-quality scores. The low-resolution source also limits any claim of recovered fine detail. Quality observations come from sampled initial/intermediate/final frames and local comparison playback, with no blind human panel or multi-seed confidence interval. Audio stream presence is verified; the visual review does not rate soundtrack quality.

## Scope limits and unmeasured options

This pass isolates exposed job settings on the installed BF16 backend. It does not test Turbo adapters, reduced precision, reference-encoder resolution changes, persistent model residency, parallel generation, or lossy attention. The [pinned upstream guide](https://github.com/tgo-app-dev/vpipe/blob/db8960d6cb4d0a4976c58101948e68fe5b3a71f7/docs/MINIMAX-H3.md) places ordinary draft/quality sampling at eight/sixteen steps and reserves lower counts for Turbo. Our four-step samples are deliberately experimental. M5-only matrix-core acceleration in that guide is not a measured or applicable speedup on this M3 Ultra.

There is one seed, two fictional avatars, gentle motion and no multi-character or fast-action stress test. A generated same-scene video reference does not establish cross-character motion transfer. Only the square Lumi cases provide controlled step/resolution/length comparisons; Blue is a full-body cross-check. The baseline repeat provides one local variation observation, not a statistical confidence interval.

## Backend defect found and corrected

The original image-only reference job failed with no output artifact because an empty audio-reference beat was emitted as `[0,1]` instead of `[0,32]`. The failed record is retained. A minimal [locally maintained VPIPE patch](UPSTREAM_PROVENANCE.md#local-empty-reference-patch--2026-09-12) preserves empty modality widths. It changes no model weights, sampler settings or Hapa job fields; all six native reference-encoder tests passed after rebuilding.

The first three successful observations use upstream base `db8960d6cb4d0a4976c58101948e68fe5b3a71f7`. Continuation jobs use local commit `100085f1fb161ad3b9baa44814a73c664ec5257f`, CLI `0.1 (100085f*0)`. Model revision remains `a98869194787969724c7425d95d0ed73ce9202af`; tokenizer revision remains `42ed227ee7df40d41602854ae760620d6eb651fe`. The installation receipt records binary/library/patch hashes and the prior runtime for rollback. Completed pre-patch jobs were not relabeled as patched measurements. The correction has not been published upstream.

The completed pass contains **21 successful real generations across 20 settings**, plus the retained failed pre-fix attempt. Successful generation wall times total 2.724 hours. All frames decode at the requested counts, exported checksums match their Hapa artifacts, and canonical handoffs are retained. The full station suite passed **41 tests in 7.536 seconds**, including four new orchestration tests; required Python compilation and station command-entry checks passed. The six native reference-encoder tests passed in 1.330 seconds. Final global CLI doctor reports healthy worker and model partitions, with real generation verified. All benchmark runners exited and the H3 service has no remaining inference child. The temporary comparison preview is a separately bounded loopback process.

## Applying the measured settings

Use explicit dimensions to preserve the source aspect ratio. The built-in presets are landscape starting points; first/last image fitting uses a crop. For these square Lumi images:

```bash
hapa media h3 generate --first-frame ./lumi-first.png \
  --prompt "She turns her gaze left, blinks, and gives a slight smile. The camera drifts sideways." \
  --preset balanced --width 512 --height 512 --frames 56 --steps 8 --seed 314159
```

Add `--last-frame ./lumi-last.png` when the ending composition is required. To allow a fresh composition, replace the keyframe argument with `--ref-image ./lumi-first.png`; add another `--ref-image` only for a useful additional view. These are new prompts, so the benchmark measures their settings rather than promising identical sample outputs. To reproduce the benchmark request exactly, use its saved canonical `*.job.json` with `generate --job`; the IDs refer to this station's immutable inputs. The H3 UI history provides the same requests through Reuse.

At 24 fps, 39/56/124/243 video frames are 1.625/2.333/5.167/10.125 seconds. Use those frame counts in downstream editors; a muxed audio track can make the container duration a few milliseconds longer. H3's accepted frame counts follow `5 + 17*n`. For an exact five- or ten-second edit at 24 fps, use a downstream 120- or 240-frame trim of the longer generated artifact; retain the artifact's actual source timing. Blue's portrait comparison uses 512×1024 to preserve the full-body composition.

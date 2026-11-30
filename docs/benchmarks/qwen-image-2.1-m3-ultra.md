# Qwen Image 2.1 — M3 Ultra evaluation

2026-10-05 · **PARTIAL overall acceptance; working local integration**. This is a prototype evaluation, not a production-quality or compatibility guarantee. Failed visual instructions are retained even when inference exits successfully.

Latest verified state: station app 0.1.0 / API v1, backend source `e49a45aba3c2d6a1fdc9914db087e396bb3fec69`. The final six-job mixed queue passes, repeated output pixels match, and workers clean up. There are 48 direct Qwen cases plus two preserved Klein comparisons; 50 regression tests pass and all 9 official-runtime Qwen tests pass. Two queue integration failures were fixed and retained. Natural verifier false positives, alpha failures and linked-comic failures remain explicit. Read the bounded follow-up section for the current acceptance triage.

## Environment and architecture

Apple Mac15,14 / M3 Ultra, 512 GiB unified memory, macOS 26.2 (25C56). Python 3.11.14, official MFLUX 0.21.0, MLX/MLX Metal 0.32.3; the full dependency lock is `requirements-qwen21.lock`. The original station environment remains on MFLUX 0.18.0 / MLX 0.30.1. Starting Hapa commit: `fa6a62b559ad129b04b830e9490ec2e16c5b8a9e`; use the commit containing this report for the integration revision.

Base checkpoint: `Qwen/Qwen-Image-2.1` at `b3179ad355be050328e483a9dfdd9e60cd62adfa`, 33,115,613,408 weight bytes. Official wheel SHA-256: `b2e38fd3cd4e50d497cc226e01555b8fc7856181c9421bde2e043bc53ac12d2e`. Viggle RGB adapter: `Viggle/Qwen-Image-2.1-viggle-turbo` revision `009a44a895ef85f7e643c80fdca9543795248867`, v0.2.1 six-step r256; 454/454 LoRA keys mapped to 227 layers. Adapter SHA-256 and exact dependency versions are in private runtime receipts.

Initial storage: 194,366,009,344 strictly free APFS bytes; macOS important-usage available capacity 2,569,762,577,074 bytes including reclaimable capacity. No storage pressure workarounds or cache deletions. Thermal/power throttling was not instrumented.

The existing FastAPI image API, queue, worker, CLI, Media Forge UI, asset IDs and Avatar reference selector are extended. Existing image and H3 runtimes are preserved. Qwen runs offline in its own pinned environment and uses complete local Q8 weights. No Core ML Qwen backend was found in this station; no separate Core ML implementation was introduced.

## Method and evidence

All values below are measured locally with prepared weights, seed 42, sequential official Python API calls. Cold means first pipeline use in a process, not uncached disk. Warm means the same resident model. Generation includes preprocessing, denoising, decode and image/metadata save; stage timings are not separately exposed by this harness. MLX peak allocation is not whole-machine unified memory. Process peak RSS and active allocation are retained in JSONL. Single trials are directional, not statistical confidence intervals.

Private evidence lives in the delegated task artifact directory: `benchmark-*/environment.json`, `manifest.json`, `results.jsonl`, PNGs, alpha images and seven-background composites; `model-receipt.json`, `viggle-receipt.json`, `pixel-validation.json`, `station-acceptance-v2/acceptance.json`. Contact sheets: `alpha-contact-sheet.png`, `reference-contact-sheet.png`, `text-speed-contact-sheet.png`. These user assets and workstation paths are intentionally excluded from Git.

## Measured performance

Q8 unless the case starts `bf16` (dense checkpoint, on-load quantization disabled). All edit/reference/RGBA cases use linear scheduling. RGB Turbo uses the named six-step LoRA and `viggle_turbo`. Cache choices and ordered references are captured exactly in each manifest.

| Case | Output | Refs | Steps | Cold load s | Generation s | MLX peak GB |
|---|---|---:|---:|---:|---:|---:|
| native-alpha-20-cold | 512×512 | 0 | 20 | 5.820 | 17.588 | 23.201 |
| native-alpha-20-warm | 512×512 | 0 | 20 | 0.000 | 15.729 | 23.201 |
| native-alpha-40-warm | 512×512 | 0 | 40 | 0.000 | 31.094 | 23.201 |
| q8-reload-alpha | 512×512 | 0 | 20 | 2.357 | 16.280 | 23.189 |
| red-hat-20 | 512×640 | 1 | 20 | 0.000 | 23.153 | 24.355 |
| red-hat-40 | 512×640 | 1 | 40 | 0.000 | 41.815 | 24.355 |
| red-mask-20 | 512×640 | 1 | 20 | 0.000 | 22.100 | 24.356 |
| red-step-cache-20 | 512×640 | 1 | 20 | 0.000 | 13.227 | 24.376 |
| red-no-kv-20 | 512×640 | 1 | 20 | 0.000 | 37.049 | 24.355 |
| red-auto-mask-20 | 512×640 | 1 | 20 | 0.000 | 24.842 | 24.356 |
| red-strength-half-20 | 512×640 | 1 | 20 | 0.000 | 11.871 | 24.356 |
| blue-red-comic-40 | 768×512 | 2 | 40 | 0.000 | 52.516 | 24.723 |
| rgb-text40 | 512×512 | 0 | 40 | 2.307 | 29.776 | 29.451 |
| rgb-text20 | 512×512 | 0 | 20 | 0.000 | 14.228 | 29.451 |
| rgb-text40-cache25 | 512×512 | 0 | 40 | 0.000 | 21.306 | 29.451 |
| rgb-text40-cache40 | 512×512 | 0 | 40 | 0.000 | 17.429 | 29.451 |
| rgb-text1024-40 | 1024×1024 | 0 | 40 | 0.000 | 125.903 | 39.468 |
| rgb-turbo6 | 512×512 | 0 | 6 | 3.199 | 5.096 | 29.451 |
| rgb-turbo6-warm | 512×512 | 0 | 6 | 0.000 | 4.603 | 29.451 |
| rgb-turbo1024-6 | 1024×1024 | 0 | 6 | 0.000 | 20.149 | 39.468 |
| refs-3 | 512×512 | 3 | 20 | 2.355 | 20.781 | 23.202 |
| refs-6 | 512×512 | 6 | 20 | 0.000 | 26.118 | 23.561 |
| refs-10 | 512×512 | 10 | 20 | 0.000 | 33.827 | 26.176 |
| enhanced-edit | 512×640 | 1 | 20 | 0.000 | 23.996 | 24.355 |
| bf16-alpha20 | 512×512 | 0 | 20 | 3.889 | 15.962 | 37.867 |
| bf16-rgb20 | 512×512 | 0 | 20 | 2.053 | 14.568 | 36.121 |
| rgba-768-20 | 768×768 | 0 | 20 | 2.370 | 35.492 | 27.767 |
| rgba-portrait-20 | 896×1152 | 0 | 20 | 0.000 | 64.367 | 32.157 |

The deployed station remains process-per-job. Its real isolated-store API → queue → CLI → asset-download tests took **21.67 s** for RGBA T2I and **27.34 s** for masked editing, including startup and queue overhead. Do not substitute resident warm numbers for app latency. Full Q8 export took 3.480 s and its reload reproduced the baseline pixels exactly; PNG byte hashes differ due to metadata.

At 512², RGB Turbo warm was 4.603 s versus 29.776 s for normal 40-step generation (6.47× in these trials); at 1024², 20.149 s versus 125.903 s (6.25×). RGB cache ratios 0.25/0.4 took 21.306/17.429 s. For a 512×640 reference edit, prefix KV caching took 23.153 s versus 37.049 s without (1.60×); conservative edit step caching took 13.227 s (1.75× versus KV baseline). These are different quality/control tradeoffs, not interchangeable universal speedups.

## Native alpha: numerical and visual findings

The no-reference edit pipeline decodes a model-generated four-channel image. No segmentation or background-removal stage was used for these ten cases. Explicit inpainting composites source pixels using the supplied mask; this preservation operation is separate from native generated alpha. Auto-mask grounds a bounding box with the model; it is not an alpha extraction service.

All cases below used Q8, 512², 20 steps. Near transparent means alpha <32; near opaque >223; partial 32–223. Full 256-bin histograms, exact-zero/255 fractions and RGB-under-zero means are saved.

| Subject | Alpha min–max | Near transparent % | Near opaque % | Partial % | Visual finding |
|---|---|---:|---:|---:|---|
| astronaut | 250–255 | 0.00 | 100.00 | 0.00 | FAIL: opaque white background |
| hair | 0–255 | 66.42 | 33.02 | 0.56 | PARTIAL: prompt yielded a statue bust; fine human hair not established |
| fox fur | 0–255 | 79.48 | 19.26 | 1.26 | Usable draft cutout; fine-edge review still required |
| translucent fabric | 0–255 | 90.96 | 8.46 | 0.57 | PARTIAL: mostly opaque white material |
| glass | 0–255 | 58.12 | 36.51 | 5.37 | FAIL for transparency through glass; opaque interior/reflection |
| smoke | 0–255 | 88.59 | 2.67 | 8.74 | Useful semitransparency; colored/dark fringe remains |
| glow orb | 0–255 | 58.68 | 27.69 | 13.63 | Useful effect alpha; unwanted base/reflection and gray fringe |
| hard prop | 0–255 | 94.77 | 4.78 | 0.45 | Usable draft key cutout |
| soft shadow | 0–255 | 79.91 | 19.53 | 0.56 | PARTIAL: stone cutout; requested soft shadow not convincingly preserved |
| spaceship sprite | 156–255 | 0.00 | 99.92 | 0.08 | FAIL: background retained; minimum alpha 156 |

Eight of ten have near-transparent regions; that is not eight production passes. The astronaut and ship fail isolation. Composites over white, black, gray, red, green, blue and checkerboard expose opacity and fringe failures. Nonzero RGB beneath alpha=0 rules out strictly premultiplied pixel values; PNGs are consumed as straight alpha. This does not establish ideal edge colors. No automatic premultiplication correction was applied.

## Reference, mask, text and failure observations

- Real local Avatar Builder Red and Blue assets were selected with the existing Hapa selector. Content hashes/order are retained. Two-reference 40-step comic output preserves recognizable red cap/armor and pink headset/navy outfit, but one panel does not establish continuity.
- Three references produced the requested pair. Six/ten inputs include repeated views of the same people and introduced extra people: reference leakage / duplication. These prove capacity execution, not six or ten distinct character identities.
- Unmasked cap edits at 20 steps and with step cache also changed red shoulder trim to blue. Forty steps and enhanced prompting reduced that error in the inspected samples; independent identity scores were not measured.
- Explicit-mask edit changes the cap to blue with outside-mask MAE 0 and max channel error 0 over 262,277 pixels after the exact upstream source/mask resampling. This is expected from upstream final source compositing, not proof that latent denoising never leaks.
- Strength 0.5 executed fewer steps but retained the red cap: instruction ignored. It is not accepted for this color edit.
- Auto-mask selected the cap and produced a blue cap. Model self-check returned verified/instruction-applied/outside-unchanged true with zero retries. Verification comes from the same Qwen vision/language components; this is advisory. Retry execution and false-positive/negative rates remain unmeasured.
- Eight RGB poster outputs (20/40 steps, 0.25/0.4 cache, six-step Turbo, 512²/1024²) visually match all three requested lines: `HAPA`, `Blue & Red`, `Dock 42!`. 24/24 line matches, no observed substitutions/omissions or layout failures in this small test. Speech balloons and many small labels are untested.
- MFLUX 0.21.0 edit CLI accepts scheduler selection but does not pass it into the edit generation API. A weight-free official dispatch reproduction captures this upstream limitation. Hapa rejects Turbo reference/RGBA requests before dispatch; RGB Turbo is measured working.
- First Hapa acceptance attempt failed because its local-model flag was wrong (`--model-path`). Corrected to official `--model CHECKPOINT --base-model qwen-image-2.1`; the failed receipt is retained and subsequent real queue tests pass.
- Sandboxed runs initially failed to expose Metal and blocked existing process tests. Reruns with local execution permissions pass; this is an execution-environment limit, not a model failure.
- Existing Media Forge had an unmatched trailing JavaScript closure, reproduced from the starting commit. Removing it restores script parsing; the final source passes `node --check`.

## Reliability and test scope

38 official API cases are recorded so far, plus real station acceptance. Ten alpha jobs and nine mixed reference jobs complete sequentially in resident processes with no recorded OOM/Metal failure. Reference active MLX allocation stayed about 18.46 GB with sub-KiB variation in that short run. This is a smoke sequence, not an extended sustained mixed service queue or leak proof. Two major backends resident together were not evaluated.

Station unit/integration suite: 49 tests pass, one official-parser test skipped in the old environment; the dedicated Qwen runtime passes all 8 Qwen tests including that parser check. Real queue acceptance proves original app runtime dispatch to isolated Qwen and worker shutdown. Python compile checks pass for present tracked sources; four legacy ad-hoc filenames listed in AGENTS are absent from the checkout. Existing H3 process ownership/cancellation tests remain in the passing suite.

## Capability acceptance matrix

| Capability | Status | Evidence / limitation |
|---|---|---|
| Official pinned local stack | YES | Actual inference; locked runtime and checkpoint receipts |
| RGB T2I | YES | Normal and Turbo outputs inspected |
| Reference edit | YES | Red cap edit; locality caveats above |
| Multi-reference execution | YES | 2, 3, 6, 10 references |
| Persistent multi-reference identity quality | PARTIAL | Extra people at 6/10; full pose/outfit/item matrix missing |
| Native generated RGBA | YES | Four channels decoded without post-removal; histograms/composites |
| Production alpha across subjects | NO | Opaque backgrounds and glass/fabric failures |
| Explicit localized mask | YES | Visual edit plus zero outside-mask error |
| Auto-mask | PARTIAL | One cap grounding case; broad object matrix missing |
| Edit strength | PARTIAL | Control executes; 0.5 failed this instruction |
| LoRA generation | YES | Official RGB Turbo adapter applied and output inspected |
| LoRA reference editing quality | NO | Plumbing exposed, no compatible edit-specific acceptance yet |
| KV and step caching | YES | Measured on same edit / text prompts; quality caveats |
| RGB Viggle Turbo | YES | 6-step outputs and timing |
| Turbo reference/RGBA editing | NO | Upstream 0.21 edit scheduler limitation; rejected clearly |
| Complete Q8 save/reload | YES | Same output pixels after reload, vision components retained |
| Prompt enhancement | YES | Actual enhanced cap edit; metadata retains original prompt |
| Verification/retry | PARTIAL | Natural false positive; bounded retry mechanics tested by controlled injection |
| API/CLI/asset provenance | YES | Real station queue/download; ordered immutable input copies |
| UI | YES | Live browser submit → queue → output display; no captured JS exceptions |
| Core ML comparison / dual residency | N/A | No existing Core ML Qwen owner implementation located |
| Extended reliability and comic continuity | PARTIAL | Bounded mixed queue; linked comic instructions fail; no endurance claim |

## Measured routing recommendations

| Use | Evaluation configuration | Reason / qualification |
|---|---|---|
| Interactive RGB draft | MFLUX Q8, Viggle v0.2.1, six steps | Fastest measured RGB; explicitly choose compatible adapter |
| High-quality baseline | MFLUX Q8, 40 steps, cache off | Keeps a conservative comparison; no universal superiority claim |
| Avatar identity edit | MFLUX Q8, 40 steps; explicit mask for local changes | 20-step unmasked edits altered clothing trim |
| Comic panel | Two or three ordered refs, Q8, 40 steps, inspect each panel | One strong paired sample; six/ten refs added people |
| Transparent sprite/prop | Native RGBA, Q8, 20–40 steps, mandatory alpha/composite review | Some good props; ship and astronaut failed isolation |
| Masked edit | Native edit pipeline, Q8, 20 steps, explicit mask | Measured exact preservation outside mask |
| Overnight quality work | Keep established backend choices; compare Qwen 40-step candidates | No evidence for higher steps or an automatic routing change |

Leave Core ML routing undecided. Resident Qwen benchmarking removes repeated loading, but the deployed worker intentionally retains its established process-per-job lifecycle; a persistent worker and mixed-backend residency need separate cancellation/isolation acceptance.

## Remaining work

Full pose/expression/outfit/item identity matrix; controlled multi-panel comic and edit-region sequence; text balloons/small-label corpus; compatible editing LoRA; verifier retries and independent QA error rates; repeated warm trials/stage timing; long mixed service-queue stress and dual-residency experiment. These remain explicit rather than being inferred from setup or successful commands.

## Live activation and final acceptance

The existing station was fast-forwarded to integration commit `b0c6ea78c3b1220227fc1d28270aeb017cc58c77` and its existing loopback launchd service restarted after checking zero queued/running image jobs and all 774 H3 jobs terminal. The existing environment, token, H3 service, assets and other model choices remain in place. No external publication or push occurred.

- Live CLI task `a871fafb-520d-469a-ba1a-a1ae5ca54851` produced downloadable asset `df8630f3-02ec-4cde-b351-6b74b7817893` with canonical isolated-runtime provenance. Backend wall time 37.697 s. Its shorter prompt produced a mostly opaque white background (alpha 250–255): another retained instruction/alpha failure, despite successful execution.
- Live browser task `45495a89-1917-43a7-ab21-0df664f4cc2f` used the exact official baseline prompt and produced asset `bc0a561b-b837-492b-bc45-297fe9278b5c`. Backend wall time **20.767 s**. RGBA alpha 0–255, 79.8313% near-transparent pixels; image pixels exactly equal the official baseline. Authenticated capabilities, Qwen controls, submit, polling, registered result and browser display were verified. No JavaScript exceptions were captured. Private screenshots: `live-qwen-controls.png` and `live-media-forge.png`.
- Private receipts: `live-activation.json`, `live-acceptance.json`, `browser-acceptance.json`, `live-browser-asset.json`, `live-browser-pixel-validation.json`. Temporary browser profiles are removed after verification; no credentials are committed.

Total direct official cases: 38. Two isolated real station requests and two live service requests also completed. Overall **PARTIAL** still applies to the broader research matrix listed above; the existing app's generation workflow is live and verified.

## Bounded follow-up — identity, failures, retry and queue

The requested finite follow-up adds eight pose/comic/verifier cases, two targeted mitigation cases, two preserved-backend comparisons, and a bounded mixed live queue. No additional models, paid services, frontend redesign or Core ML implementation was introduced. Overall acceptance remains **PARTIAL**.

### What can be accepted now

| Remaining area | Triage / measured state |
|---|---|
| Identity/pose | Four new Red cases executed. Smile and seated full body are recognizable; requested front and strict profile views are approximate. Full outfit/item/expression matrix remains incomplete. |
| Comic continuity | Three linked panels executed, but close-up and dialogue/prop requests failed when a prior wide panel was included. Removing that panel produced the requested single-character close-up, with changed environment/style. Full sequence acceptance is not achieved. |
| Verification and retries | Natural self-verification produced a false positive. Controlled negative-verdict injection exercised exactly one retry and retained a failed verdict. Independent QA error rates remain unmeasured. |
| Bounded queue | Finite six-job rerun recorded separately below; not an endurance or dual-residency claim. |
| Core ML comparison | N/A for this inspected station: image dispatch in `hapa_media_node/mflux_engine.py` is MFLUX; `config.py` configures an MFLUX executable; `h3/backends.py` registers VPIPE. No Core ML Qwen backend was located here. A concrete external owner/model pointer is needed for comparison. This is not a claim about every directory on the Mac. |
| Editing-specific LoRA | Needs a compatible prepared adapter. The available adapter is Viggle RGB Turbo; do not substitute it as evidence for editing identity quality. |
| Longer stress / simultaneous pipelines | Can be a later explicit bounded experiment. Current evidence does not justify unbounded stress, more downloads, or automatic routing changes. |

### Additional measured cases

| Case | Dimensions | Refs | Steps | Generation s | MLX peak GB |
|---|---|---:|---:|---:|---:|
| identity-front | 512×640 | 1 | 20 | 21.082 | 24.354 |
| identity-profile | 512×640 | 1 | 20 | 20.747 | 24.354 |
| identity-sitting | 512×640 | 1 | 20 | 20.802 | 24.354 |
| identity-smile | 512×640 | 1 | 20 | 20.748 | 24.354 |
| comic-medium | 768×512 | 3 | 40 | 54.578 | 24.725 |
| comic-closeup | 768×512 | 2 | 40 | 51.177 | 24.722 |
| comic-dialogue | 768×512 | 3 | 40 | 53.768 | 24.725 |
| verify-strength-failure | 512×640 | 1 | 20 | 5.163 | 24.355 |
| closeup-single-canonical | 768×512 | 1 | 40 | 48.464 | 24.719 |
| astronaut-40 | 512×512 | 0 | 40 | 30.318 | 23.189 |

### Exact failure repros and mitigations

All Qwen cases below use official 0.21.0, complete local Q8 export, seed 42, linear scheduler, KV cache on. Prompts, ordered paths, settings and output hashes are preserved in the named manifests/JSONL. These reproduce the evaluation inputs; model quality remains case-specific.

1. **Opaque native alpha:** `alpha-manifest.json`, `alpha-01`,512²,20steps, output_resolution512, no references. Exact prompt: `a smiling cartoon astronaut character. Isolated single subject on a fully transparent background, no backdrop, preserve natural fine edges and semitransparent details.` Output alpha250–255,0% near-transparent. The identical prompt at40steps (`mitigation-manifest.json`, `astronaut-40`) still has alpha250–255 and 0% near-transparent: more steps did not fix it. `alpha-10` spaceship also retains its background (min156). Mitigation: inspect/reject alpha per output; do not equate RGBA mode with successful isolation. A post-segmentation cutout is a separate capability and was not substituted.

2. **Prompt-sensitive transparency:** the shorter live robot prompt produced alpha250–255. The exact full baseline prompt at identical seed/size/steps produced79.8313% near-transparent pixels and reproduced through the browser. Successful exact prompt: `An isolated small red enamel robot toy, full body, holding a tiny glowing blue lantern. Crisp polished illustration with fine antenna details and a soft translucent blue glow around the lantern. Transparent background, no ground, no backdrop, true transparent alpha around the entire subject.` This is a measured recipe, not a general guarantee for other subjects.

3. **Unrequested reference changes:** `reference-manifest.json`, `red-hat-20`,512×640,20steps, one canonical Red. Exact prompt: `Change only the red parts of the baseball cap to bright royal blue. Keep the white front panel, green emblem, exact face, hair, armored clothing, pose and plain background unchanged.` Unmasked output changes red shoulder trim to blue. Outside the exact saved cap mask, RGB MAE 10.536/255 and29.647% of pixels exceed8 levels in any channel. At 40 steps MAE 10.764 and30.798%; step-cache.12 MAE 10.412 and29.178%. Mitigation: `fill` with the saved explicit cap mask gives MAE 0 and 0% changed outside. Forty steps alone is not pixel-preservation.

4. **Reference duplication:** `more-reference-manifest.json`, `refs-6`/`refs-10`,512²,20steps, repeated canonical views of two people. Exact prompt: `A premium comic portrait showing these two people side by side, preserving both identities and their red cap and pink headset. Starship bridge.` Outputs contain extra people. Three references produced the requested pair. Mitigation: use the smallest useful ordered reference set and inspect subject count; maximum input capacity is not identity capacity.

5. **Comic instruction ignored:** `extended-manifest.json`, `comic-closeup`,768×512,40steps, canonical Red plus previous two-person panel. Exact prompt: `Next panel: close-up of Red, the man in the red-and-white cap and red-trimmed armor, on the same starship bridge. He looks surprised with raised eyebrows and parted lips. Preserve his face, hair, cap, outfit and recognizable bridge lighting. Only Red is visible. No text.` Output still shows both people and wide composition. `comic-dialogue` also omits the requested compass and exact `Dock 42!` speech balloon. With ONLY canonical Red and the identical close-up instruction (`closeup-single-canonical`), framing/expression succeed. This supports removing competing composition references, at the cost of weaker scene/style continuity.

6. **Verifier false positive:** `verify-strength-failure`,512×640,20 requested steps,strength0.1 (two effective steps),verify=true,verify_retries=1, canonical Red. Exact instruction: `Change every red fabric part of the baseball cap to bright royal blue, while preserving everything else.` The cap remains red, but the actual model reply is `{"instruction_applied": true, "outside_unchanged": true}`. It reports verified=true and retries 0. Replaying verification on the saved source/output returns the same verdict. This is a real model false positive, not an inferred parser problem. Do not use self-check as approval.

The upstream verifier parser also maps JSON string `"false"` to true via Python bool(string); a separate minimal parser probe confirms that issue. It did not cause the observed false positive, whose raw reply used boolean true. No upstream package was patched.

### Retry mechanics (controlled test, not quality evidence)

`verify_retry_probe.py` temporarily replaces only the in-process verifier callback with a negative verdict. Real official generation runs twice (two steps each); requested retry limit 1 yields exactly two verifier calls and retries 1, verified=false. When all attempts fail, official0.21 returns the original seed 42 image, not the last retry candidate. Both attempt images and the returned image are retained in `retry-probe/`. Measured generation/retry wall time 7.470 s. This confirms the bound and failure-return behavior; it does not establish natural verifier reliability.

### Preserved backend comparison

Existing original environment MFLUX0.18.0 / MLX0.30.1, cached `black-forest-labs/FLUX.2-klein-4B` revision `e7b7dc27f91deacad38e78976d1f2b499d76a294`, Q8, four steps, same seed/prompts/references/output sizes. No downloads.

| Case | Load s | Generation s | MLX peak GB | Observation |
|---|---:|---:|---:|---|
| klein-cap4 | 2.972 | 4.993 | 11.742 | Blue cap applied; red shoulder trim retained. Other pixel changes remain. |
| klein-pair4 | 0.000 | 8.619 | 12.369 | Two subjects and signature accessories retained; stronger cartoon stylization changes facial depiction. |

For the cap sample, Klein is faster and preserves shoulder color better than unmasked Qwen 20. Its outside-mask RGB MAE 6.040 is lower, but 41.362% of outside pixels exceed8 levels (versus Qwen 29.647%); it still does not preserve pixels. Qwen explicit-mask editing remains the measured option for exact outside-region preservation. The paired Klein sample is faster (8.619s versus 52.516 s for Qwen 40) but has a different rendering/identity tradeoff. No universal backend winner or automatic rerouting is supported by two cases. Klein outputs here are RGB; they do not supply native Qwen alpha.

### Live mixed queue and discovered integration bug

The first planned six-job queue stopped after job 5, preserving four successful outputs and one failure. Turbo RGB failed before inference because Hapa explicitly supplied `--step-cache-ratio 0.0`; official CLI accepts only values strictly between 0 and 1, although the direct Python API accepts disabled cache. This was a Hapa command-construction bug. Commit `34660d211769e9cf7aab651db45c2400b4a87fcb` omits the flag when disabled, rejects ratio1 before enqueue, and adds official RGB-parser regression coverage. 50 station tests pass (two opt-in parser skips in old env); all 9 Qwen tests pass in the official runtime. The original failure remains in `bounded-queue/receipt.json` and station history. The second run (`bounded-queue-v2`) again stopped at Turbo: the official RGB loader rejected extra temporal-convolution VAE weights in the editing Q8 export. Hapa now supports separate `rgb_checkpoint` / `HAPA_MEDIA_NODE_QWEN21_RGB_MODEL_PATH`, using the already downloaded original checkpoint with Q8 quantization for RGB and the complete saved Q8 export for edits. A real candidate RGB/Turbo CLI check passed in 13.670 s before the third bounded queue attempt. No new weights were downloaded; both failed runs remain visible.

| Rerun case | Status | End-to-end s | Peak service-tree RSS GB |
|---|---|---:|---:|
| rgba-before | succeeded | 21.479 | 18.602 |
| reference | succeeded | 27.574 | 18.776 |
| mask | succeeded | 27.576 | 18.750 |
| two-reference | succeeded | 33.751 | 18.755 |
| turbo | succeeded | 13.264 | 17.346 |
| rgba-after | succeeded | 22.056 | 18.705 |

Six-job rerun complete. Before/after idle service RSS: 275.956/273.383 MB; child processes after: 0. Repeated RGBA case pixels identical: True. Final queue: queued0,running0. Peak process RSS is not a whole-machine unified-memory measurement. No increasing-latency or persistent-child evidence in this bounded run; no endurance/leak guarantee.

### Frontend boundary and remaining limits

Qwen Image Forge frontend ownership remains separate. Existing backend port 8723, capability/job/asset/preset routes and immutable lineage can be reused through a same-origin authenticated local proxy. No image-job cancel endpoint, generic asset import/list API, or project/branch schema exists. The live Avatar selector currently returns 503 because HAPA_AVATAR_BUILDER_ROOT is unconfigured; first-class ReferenceShelf media ingestion needs a scoped owner bridge. These gaps and exact payloads are in the private `FRONTEND_HANDOFF.md` / `frontend-contract-snapshot.json`; no duplicate frontend was created.

Extended comic, independent verifier acceptance, broad alpha quality, a compatible editing LoRA, and any external Core ML/dual-residency comparison remain PARTIAL/unmeasured as specified above. The finite follow-up is evidence for those limits, not a claim that the original full evaluation is complete.

# Qwen Image 2.1 in Hapa Media Forge

Status: local evaluation integration. Visual acceptance remains task-specific.

This extends the existing station's `/v1/images/generations`, queue, asset store,
Media Forge UI, `generate` CLI and `bench` CLI. Existing FLUX, Klein, other image
models and H3 keep their current environment and routes. There is no parallel app.
Hapa source remains MIT. MFLUX and Qwen retain their own attribution/notices;
model-material licensing is separate from generated outputs.

## Runtime preparation

Install `requirements-qwen21.lock` into a **separate** Python 3.11 environment.
The verified release is [MFLUX 0.21.0](https://pypi.org/project/mflux/0.21.0/),
with MLX 0.32.3. Official wheel SHA-256:
`b2e38fd3cd4e50d497cc226e01555b8fc7856181c9421bde2e043bc53ac12d2e`.
The base [Qwen checkpoint](https://huggingface.co/Qwen/Qwen-Image-2.1/tree/b3179ad355be050328e483a9dfdd9e60cd62adfa)
is pinned to `b3179ad355be050328e483a9dfdd9e60cd62adfa`.

Prepare models explicitly. Runtime jobs are offline and cannot download a model
or LoRA. Use the complete `QwenImage21Edit.save_model` export for Q8 editing;
the text-only `mflux-save` checkpoint omits required vision components. Conversely,
the RGB loader in 0.21.0 rejects extra VAE temporal-convolution weights in that
edit export. Configure RGB separately to the original prepared checkpoint
(quantized on load), or an independently validated RGB-specific export.

Configure either these environment variables:

```sh
export HAPA_MEDIA_NODE_QWEN21_BIN=/absolute/qwen-env/bin/mflux-generate
export HAPA_MEDIA_NODE_QWEN21_MODEL_PATH=/absolute/complete-checkpoint
export HAPA_MEDIA_NODE_QWEN21_RGB_MODEL_PATH=/absolute/original-checkpoint
```

or the private runtime file `qwen21-runtime.json` inside the station's configured
storage directory (normally `data/`):

```json
{"mflux_bin":"/absolute/qwen-env/bin/mflux-generate","checkpoint":"/absolute/complete-checkpoint","rgb_checkpoint":"/absolute/original-checkpoint"}
```

Environment variables override that file. `/capabilities` reports `qwen21.configured`
and `qwen21.rgb_configured` as file-presence checks, never as proof of inference
or visual quality. Restart
only the existing station after checking its image and H3 queues are idle.

## Existing request contract

```json
{
  "model": "qwen-image-2.1",
  "mode": "txt2img",
  "prompt": "An isolated red toy robot on a transparent background",
  "width": 512,
  "height": 512,
  "steps": 40,
  "seed": 42,
  "quantize": 8,
  "qwen21": {"output_mode":"rgba","output_resolution":512}
}
```

Use `generate --request-file request.json --output result.png` with the existing
CLI auth configuration, or `generate --prompt ... --model qwen-image-2.1
--qwen21-options '{"output_mode":"rgba"}'`. `quantize: null` disables on-load
quantization; full precision also requires a configured dense checkpoint. An
already quantized Q8 checkpoint remains Q8. Sizes must be multiples of 32;
default steps are 40.

- `img2img` accepts one to ten ordered `images_base64` or station `image_asset_ids`,
  or the existing singular image fields. Avatar reference selection remains the
  existing `select-avatar-reference` / `/v1/avatar-reference-selections` flow.
- `fill` uses one source and `masked_image_base64` or `masked_image_asset_id`.
  White repaints, black preserves. Explicit masks take precedence over auto-mask.
- `image_strength` is Qwen edit strength in `(0,1]`; lower values preserve more
  source content. This differs from the old FLUX strength convention.
- Reference edits produce native RGBA. RGB text generation selects the separate
  official T2I entrypoint. No background-removal step is added.
- `qwen21` controls prefix KV cache, edit block-cache threshold, RGB step-cache
  ratio, auto-mask, prompt expansion and advisory verification (at most 3 retries).
  `/capabilities` publishes the exact options schema. Invalid combinations fail
  before queue submission. Model self-verification is not an independent QA score.
- Viggle Turbo is supported only for RGB T2I with six steps and an explicit
  compatible local LoRA. **MFLUX 0.21.0's edit CLI discards scheduler selection**;
  Hapa rejects Turbo editing. `scripts/reproduce_qwen21_edit_scheduler.py` preserves
  a weight-free official-CLI dispatch reproduction. No upstream code is patched.

Qwen inputs are retained by content hash under the existing storage root.
Output metadata includes ordered input hashes, parent asset IDs, mask asset ID,
command, package versions, checkpoint/config provenance and subprocess wall time.
Temporary uploads are cleaned up. The saved MFLUX `.metadata.json` is included.
Jobs remain process-per-request; benchmark resident-model warm latency must not
be presented as deployed queue latency.

## Verification and benchmarks

- `python -m unittest discover -s tests` checks the station, H3 and Qwen contract.
- With the dedicated runtime, `HAPA_TEST_OFFICIAL_QWEN21=1 python -m unittest
  discover -s tests -p test_qwen21.py` also validates the official CLI parser.
- `scripts/verify_qwen21_station.py` runs real requests through the existing API,
  worker, asset store and download route in an isolated store, then proves worker
  shutdown. It requires prepared local weights and explicitly supplied paths.
- `scripts/benchmark_qwen21.py` accepts a JSON case manifest and records measured
  loading/generation time, MLX allocation, process RSS, native-alpha histograms,
  seven-background composites, mask-locality metrics and preserved failures.
  It uses one resident model for warm trials. Add `--save-model` for complete Q8
  export or `--lora` for a prepared adapter. It never changes accepted Avatar assets.

Read [the measured M3 Ultra report](benchmarks/qwen-image-2.1-m3-ultra.md) and
[the process boundary review](QWEN21_PROCESS_REVIEW.md). Core ML was not an existing
backend in this station; comparisons and dual-pipeline residency require separate
evidence. Keep current routing until those measurements exist.

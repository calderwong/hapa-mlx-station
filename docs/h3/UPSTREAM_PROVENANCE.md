# H3 provenance

- **Owned:** Hapa job contract, persistence, service API, CLI, session integration, UI controller, admission policy, artifact manifest and tests.
- **Integrated:** [VPIPE](https://github.com/tgo-app-dev/vpipe), tgo-app-dev, commit `db8960d6cb4d0a4976c58101948e68fe5b3a71f7`. The independently built upstream runtime executes inference. Upstream license and source remain in its checkout. No upstream benchmark is claimed as a Hapa result.
- **Adapted:** Pipeline wiring follows VPIPE's documented H3 stages and first/last/reference examples. Hapa emits the graphs from typed jobs. No VPIPE browser/server wrapper is used.
- **Upstream models:** [MiniMax-AI/MiniMax-H3](https://github.com/MiniMax-AI/MiniMax-H3) and [Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3). The Hugging Face model metadata identifies the MiniMax H3 Community License Agreement. Consult the upstream model card/license for applicable terms; Hapa source licensing does not relicense the model.
- **Integrated design:** Hapa Design Guild's `hapa-neon.css`, `hapa-card.css` and `hapa-transitions.css` are copied with their source comments intact. UI changes map media identity, activity and error states onto those tokens.

Model revision, tokenizer revision, byte sizes and SHA-256 digests are runtime preparation receipts. Prompt/input/output provenance is persisted per job. Runtime models and generated media are excluded from the source repository.

## Local empty-reference patch — 2026-09-12

Avatar benchmarking exposed a defect in the pinned VPIPE reference encoder: an absent audio modality retained a zero feature width and the stage emitted `[0,1]`; the generator correctly expected `[n,32]` and skipped the request. Hapa correctly failed the job with `missing_output`. Image-only references and silent reference videos share this empty-audio path.

The locally maintained [patch](patches/vpipe-empty-reference-modalities.patch) keeps empty video/audio modality widths at H3's published 96/32. Present modalities still replace those defaults from their VAE configuration. It changes no weights, sampler settings, nonempty reference values, or Hapa job fields. The regression exercises the real image-only traversal with model pointers absent and verifies the emitted-data feature-width contract. All six `minimax_h3_refenc.*` tests passed in 1.330 seconds after rebuilding.

Base upstream commit: `db8960d6cb4d0a4976c58101948e68fe5b3a71f7`. Local patch commit: `100085f1fb161ad3b9baa44814a73c664ec5257f` (not published upstream). Installed CLI version: `0.1 (100085f*0)`. The private installation receipt retains patch, binary and library SHA-256 values plus the previous runtime for rollback. New jobs record the local commit; earlier jobs retain their original execution revision. This is a Hapa-maintained upstream correction, not a claim that upstream has accepted it.

To reproduce from public source, check out the base revision, apply and commit the patch locally so the binary identifies the patched source, configure using the existing build instructions, then build both targets with `cmake --build build --target vpipe-cli vpipe_test --parallel 6`. Run `build/vpipe_test --filter 'minimax_h3_refenc.*'` and record the resulting local source revision when installing. The patch retains VPIPE's Apache-2.0 upstream ownership and license. Live continuation and failure evidence are part of the [Avatar Builder benchmark record](BENCHMARK_2026-09-12.md).

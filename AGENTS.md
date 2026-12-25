# Hapa MLX Station Agent Guide

<!-- HAPA_ECOSYSTEM_AGENT_CONTEXT_START -->
## Ecosystem stage and claim discipline

- Treat this repository's Hapa-facing work as **First Pass / Prototype Stage** unless the owning docs explicitly declare a narrower, evidence-backed maturity for the capability in scope. Never imply a general stability, compatibility, availability, support, or production-readiness guarantee.
- `Core` means important to current ecosystem operation, not production-ready. Preserve explicit local states such as released, verified, MVP, scaffold, deprecated, or archive/reference, and keep each claim bounded to its evidence.
- Use Hapa as an artist kit: apps/nodes are work surfaces or specialized paints, Cards/Decks are reusable swatches and recipes, agents are paintbrushes, and protocols keep the canvas attributable and reversible. Begin from the nearest existing app, Card, agent pattern, or protocol as a jump-off point; inspect it, adapt it, verify it, and write useful evidence back.
- Preserve origin ownership, custody, authority, privacy, licenses, upstream attribution, and lineage. Hapa presence or integration never transfers upstream ownership.
- The open invite to for-profit and nonprofit teams is exploratory. Do not imply partnership, endorsement, acceptance, compatibility, decentralization, funding, nonprofit status, commerce capability, or commercial terms without separate evidence and explicit human approval.
- Canonical guidance: `$HAPA_FRONT_DOOR_ROOT/docs/ECOSYSTEM_STAGE_AND_PARTICIPATION.md` ([public copy](https://github.com/calderwong/hapa/blob/main/docs/ECOSYSTEM_STAGE_AND_PARTICIPATION.md)).
<!-- HAPA_ECOSYSTEM_AGENT_CONTEXT_END -->

## Node Role

`hapa-mlx-station` is Hapa's Apple Silicon media-generation and local model operations station. It owns the FastAPI media node/hub, media task queue, local artifact registry, MLX/mflux integration, and an embedded keys-node surface for provider-backed calls.

## Source Of Truth

- `README.md` defines the verified node role, ports, auth, API, and verification commands.
- `hapa_media_node/` owns the media node, hub, queue, storage, worker, and browser UI.
- `hapa_keys_node/` owns the local secret/key proxy surface included in this station.
- `reference/` contains API contracts, multi-machine setup notes, and design context.
- `docs/PUBLICATION_BOUNDARY.md` defines what belongs in the public source repo versus `hapa-vault`.
- `tests/` and root verification scripts capture current smoke/self-test behavior.
- `SELF_TEST_PROTOCOL.md`, when present, is the local protocol note for station self-tests.

## Safe Edit Boundaries

- Keep node, hub, and keys surfaces loopback-first unless the operator explicitly approves broader network exposure.
- Do not commit tokens, `.env`, `.node_token`, generated SQLite files, media artifacts, model weights, LoRA files, Hugging Face credentials, generated images, or real smoke outputs.
- Treat root-level ad hoc test files as pre-publication review targets; inspect them for embedded token strings before publishing.
- Preserve task IDs, asset IDs, provenance, prompt metadata, model names, seeds, and generation parameters when moving artifacts into `hapa-vault`.
- Keep public docs honest about runtime generation: real MLX/mflux success requires local dependencies, model access, and configured tokens.

## Hapa Connectivity

- Reads prompts, source images, presets, local model settings, and optional provider keys.
- Produces task records, media artifacts, thumbnails, generation metadata, and hub routing telemetry.
- Related nodes: `hapa-keys-node`, `hapa-telemetry-node`, `hapa-lance-node`, `hapa_second_brain`, `hapa-song-registry`, Hapa wiki, and Overwatch operations.
- Source code belongs in `hapa-system`; generated assets, model/runtime outputs, DB snapshots, and artifact manifests belong in `hapa-vault`.

## Verification

```bash
python3 -m compileall -q hapa_media_node hapa_keys_node tests scripts/multi_node_hub_smoke_test.py
python3 -m unittest discover -s tests
python3 -m hapa_media_node --help
```

Runtime media checks require configured dependencies and tokens. Prefer self-test or dry-run evidence before changing publication status.

## Completion Commit Protocol

- Source or documentation work is not complete until relevant checks pass and the intended changes are captured in a focused commit.
- Inspect `git status` and the staged diff; stage only task files.
- Never commit credentials, runtime databases, logs, generated media, build output, private payloads, or workstation-specific absolute paths.
- Preserve the configured Git identity; never rewrite global identity. Push what you commit, at once. Code and documentation always sync to this repository's home on GitHub, public or private, and nobody asks Calder about it. Data that a running copy made follows `.hapa/sync.json`; without a rule it stays. Keys never go. Never force. The rule: [Code, documentation and data](https://github.com/calderwong/hapa/blob/main/docs/CODE_DOCS_AND_DATA.md).
- If required verification fails, record the exact blocker and leave the repository reviewable instead of calling the work complete.

## H3 media capability

- `hapa_media_node/h3/contract.py` is the sole H3 job schema. Keep API, CLI, browser and graph clients on this service contract.
- Backend-specific model selection and pipeline ports belong in `h3/backends.py`; the service resolves the registry and invokes the backend interface.
- Follow `docs/h3/README.md`, `docs/h3/IMPLEMENTATION_RECORD.md` and `docs/h3/ACCEPTANCE.md`. Fixture results never establish real inference or model quality.
- Run `python -m unittest discover -s tests -p test_h3.py` for H3 behavior; retain the station's existing checks at integration boundaries.
- Models, runtime preparation receipts, databases, logs and generated media remain outside Git. No automatic cloud fallback or downloads during job execution.
- Append implementation and design evidence to the existing `hapa-app-hapa-mlx-station` Overwatch project. Design findings use `hapa-app-hapa-design-system`; preserve append-only event history. Local runtime operations are documented in `docs/h3/OPERATIONS.md`.

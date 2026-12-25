<!-- HAPA-CONNECTIVITY-DOC:BEGIN -->
# Hapa Connectivity

Generated: 2026-06-03T23:17:21.552Z

This file is a publication-safe cross-link for humans and AIs. It describes how this repo fits into the Hapa system without embedding private local paths, secrets, heavy assets, DB payloads, or generated media.

## Identity

- Node id: `hapa-mlx-station`
- Repo name: `hapa-mlx-station`
- Hapa system group: `nodes/generation` (Nodes / Generation)
- Target assembly path: `hapa-system/nodes/generation/hapa-mlx-station`
- Link mode: `clean_import_then_submodule`

## Role

This node participates in generation workflows and should read private prompts/assets from the vault while keeping generated outputs out of source Git.

## Reads From

- Hapa ecosystem docs and node manifests.
- Wiki pages or operations docs when this node needs canonical human context.
- Second Brain relation exports or memory summaries when this node needs durable recall.
- Private assets and generated media through `$HAPA_VAULT_ROOT`, not checked-in binaries.

## Writes To

- Source-safe docs, schemas, manifests, or small fixtures without keys or runtime data.
- Generated media metadata and vault pointer manifests; heavy outputs remain in `$HAPA_VAULT_ROOT`.

## Related Hapa Nodes

| Node | Relationship |
| --- | --- |
| `hapa` | Front door and ecosystem map. |
| `Hapa_Worldbuilding_Wiki` | Canonical wiki and operations knowledge. |
| `hapa_second_brain` | Durable memory, SQLite relation exports, and recall surface. |
| `hapa-overwatch-kanban` | Append-only project board and event protocol. |
| `hapa-quest-keeper` | Consolidated Quest board overview and board coverage audit. |
| `hapa-avatar-node` | Shares the Nodes / Generation module group. |
| `hapa-drama` | Shares the Nodes / Generation module group. |
| `hapa-lito` | Shares the Nodes / Generation module group. |
| `hapa-llada-node` | Shares the Nodes / Generation module group. |
| `hapa-luminastem-station` | Shares the Nodes / Generation module group. |

## Shared Control Surfaces

- `hapa`: front door, operator map, and ecosystem entry point.
- `Hapa_Worldbuilding_Wiki`: canonical human-readable lore, operations, and node documentation.
- `hapa_second_brain`: durable memory, relation exports, and local-first recall surface.
- `hapa-overwatch-kanban`: append-only board/event protocol for node work.
- `hapa-quest-keeper`: consolidated board overview and app coverage audit.
- `$HAPA_VAULT_ROOT`: private companion root for heavy assets, runtime DBs, generated media, and relation exports.

## What goes to GitHub

Code and documentation always sync, at once and without a question, to a public home as well as to a private one. Runtime
databases, WAL/SHM files, tokens, generated media, model weights, logs, app bundles and vault exports are data: they stay out of
Git unless `.hapa/sync.json` says otherwise, and are represented by pointers or rebuild instructions. The rule: [Code, documentation and data](https://github.com/calderwong/hapa/blob/main/docs/CODE_DOCS_AND_DATA.md).

## Safe Next Commands

- `git status --short`
- `git push` after every commit

## Verification

Run the fastest local checks that exist for this repo before a commit:

```bash
git status --short
python -m compileall .
```

<!-- HAPA-CONNECTIVITY-DOC:END -->

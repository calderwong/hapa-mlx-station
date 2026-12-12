# Hapa Media Station feature parity

The public MLX Station source describes image generation and hub routing. The owner identifier is `media-node`. The local station can have additional media capabilities. This edition makes no H3 video or audio claim.

| Capability | API | CLI | UI | Data source | Auth | Verification | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Service discovery | `GET /health`, `GET /capabilities` | `python -m hapa_media_node capabilities` | Media Node Forge | Local node settings or hub node state | Health public, capabilities bearer | [Smoke test](../scripts/multi_node_hub_smoke_test.py) probes hub capabilities | Partial |
| Generate and retrieve | `POST /v1/images/generations`, `GET /v1/tasks/{task_id}`, `GET /v1/assets/{asset_id}/download` | `python -m hapa_media_node generate` | Media Node Forge | SQLite queue and local artifact files | Bearer | Dummy three-job test checks completed tasks, composite asset IDs and downloads | Verified for dummy data only |
| Multi-node failover | Hub generation route | `python -m hapa_media_node hub` | No separate drain control verified | Registered nodes and health cache | Bearer | [Shutdown test](../tests/test_node_drain.py) and [CI smoke](../.github/workflows/multi_node_smoke_test.yml) | Verified for dummy data only |
| Model-backed image generation | Same generation route | `generate` with a supported model | Media Node Forge | mflux and local model access | Bearer and provider permissions where required | Run an authorized generation with an available model | Unknown for this source check |
| Local key proxy | `GET /v1/admin/secrets` | `python -m hapa_keys_node secrets list` | Separate keys service | Local secret storage | Admin authorization | See [README](../README.md) for setup | Partial |

A normal `serve` process rejects new generation requests with HTTP 503 once Uvicorn receives the stop signal. The hub can try the next eligible node. Existing jobs and direct calls during development reload are outside that guarantee. Dummy checks use no provider keys or model weights.

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from hapa_media_node.hub_app import _eligible_nodes_for_mode, _rewrite_task_for_hub, _strip_composite_asset_ids
from hapa_media_node.hub_config import HubNode


class Krea2IdentityAdapterTests(unittest.TestCase):
    def test_nested_identity_asset_references_keep_one_node_and_strip_only_routing_prefix(self) -> None:
        payload = {
            "mode": "krea2-identity-edit",
            "source_image": {"asset_id": "identity-node:sha256:" + "a" * 64},
            "subject_image": {"asset_id": "identity-node:sha256:" + "b" * 64},
        }
        node_id = _strip_composite_asset_ids(payload)
        self.assertEqual(node_id, "identity-node")
        self.assertEqual(payload["source_image"]["asset_id"], "sha256:" + "a" * 64)
        self.assertEqual(payload["subject_image"]["asset_id"], "sha256:" + "b" * 64)

    def test_nested_identity_references_reject_mixed_node_custody(self) -> None:
        payload = {
            "source_image": {"asset_id": "blue:sha256:" + "a" * 64},
            "subject_image": {"asset_id": "red:sha256:" + "b" * 64},
        }
        with self.assertRaises(Exception):
            _strip_composite_asset_ids(payload)

    def test_failed_specialized_node_is_discoverable_but_not_routable(self) -> None:
        node = HubNode(node_id="identity-node", base_url="http://127.0.0.1:8774", token="fixture")
        app = SimpleNamespace(
            state=SimpleNamespace(
                settings=SimpleNamespace(nodes=[node]),
                nodes_lock=None,
            )
        )
        capabilities = {
            "availability": {"accepting_jobs": False, "model_phase": "failed"},
            "modalities": {"image": {"modes": ["krea2-identity-edit"]}},
        }
        with patch("hapa_media_node.hub_app._get_node_caps", return_value=(True, capabilities, None)):
            with self.assertRaises(Exception) as caught:
                _eligible_nodes_for_mode(app, "krea2-identity-edit")
        self.assertEqual(getattr(caught.exception, "status_code", None), 503)

    def test_task_and_artifact_ids_remain_stable_behind_hub_prefix(self) -> None:
        digest_id = "sha256:" + "c" * 64
        data = {
            "task_id": "kidtask_fixture",
            "status": "succeeded",
            "artifacts": [{"asset_id": digest_id, "uri": "/v1/assets/local/content"}],
        }
        rewritten = _rewrite_task_for_hub(data, "identity-node", "kidtask_fixture")
        self.assertEqual(rewritten["task_id"], "identity-node:kidtask_fixture")
        self.assertEqual(rewritten["artifacts"][0]["asset_id"], f"identity-node:{digest_id}")
        self.assertEqual(
            rewritten["artifacts"][0]["uri"],
            f"/v1/assets/identity-node:{digest_id}/download",
        )


if __name__ == "__main__":
    unittest.main()

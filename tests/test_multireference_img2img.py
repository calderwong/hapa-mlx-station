from __future__ import annotations

import os
import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from hapa_media_node.app import create_app
from hapa_media_node.db import get_task
from hapa_media_node.worker import DUMMY_PNG_BASE64


def _headers() -> dict[str, str]:
    return {"Authorization": "Bearer test-token"}


class MultiReferenceImg2ImgTest(unittest.TestCase):
    def _environment(self, root: Path) -> dict[str, str]:
        return {
            "HAPA_MEDIA_NODE_TOKEN": "test-token",
            "HAPA_MEDIA_NODE_STORAGE_DIR": str(root),
            "HAPA_MEDIA_NODE_DB_PATH": str(root / "node.sqlite3"),
            "HAPA_MEDIA_NODE_ARTIFACTS_DIR": str(root / "artifacts"),
            "HAPA_MEDIA_NODE_DUMMY_GENERATION": "1",
        }

    def test_flux2_multi_reference_request_is_ordered_and_private(self) -> None:
        with tempfile.TemporaryDirectory() as value:
            root = Path(value)
            with patch.dict(os.environ, self._environment(root), clear=False):
                with TestClient(create_app()) as client:
                    capabilities = client.get("/capabilities", headers=_headers())
                    self.assertEqual(capabilities.status_code, 200)
                    image_capability = capabilities.json()["modalities"]["image"]
                    self.assertIn("multi_reference_img2img", image_capability["features"])
                    workflow = image_capability["workflow_presets"][0]
                    self.assertEqual(workflow["id"], "hapa_avatar_pair_comic_panel_quality_v2")
                    self.assertTrue(workflow["single_pass"])
                    self.assertEqual(
                        workflow["operation"],
                        "combine_avatars_and_apply_comic_book_aesthetic",
                    )
                    self.assertEqual(workflow["ordered_inputs"], ["setting", "avatar_a", "avatar_b"])
                    response = client.post(
                        "/v1/images/generations",
                        headers=_headers(),
                        json={
                            "mode": "img2img",
                            "model": "flux2-klein-9b",
                            "prompt": "scene first, avatar A second, avatar B third",
                            "images_base64": [DUMMY_PNG_BASE64] * 3,
                            "steps": 4,
                            "guidance": 1.0,
                        },
                    )
                    self.assertEqual(response.status_code, 202, response.text)
                    task = get_task(root / "node.sqlite3", response.json()["task_id"])
                    self.assertIsNotNone(task)
                    request = task["request"]
                    self.assertEqual(len(request["image_paths"]), 3)
                    self.assertNotIn("images_base64", request)

    def test_avatar_media_kit_selection_is_configured_and_does_not_disclose_paths(self) -> None:
        with tempfile.TemporaryDirectory() as value:
            root = Path(value)
            avatar_root = root / "avatar-builder"
            media = avatar_root / "data" / "media"
            media.mkdir(parents=True)
            image_path = media / "avatar.png"
            image_path.write_bytes(base64.b64decode(DUMMY_PNG_BASE64))
            store = {
                "avatars": [
                    {
                        "id": "avatar-a",
                        "primaryName": "Avatar A",
                        "assets": [
                            {
                                "id": "avatar-a-full",
                                "name": "full-body",
                                "type": "image",
                                "uri": "/media/avatar.png",
                                "requirementId": "fullbody_backgroundless",
                                "metadata": {
                                    "width": 1024,
                                    "height": 1536,
                                    "storage": {"path": str(image_path)},
                                },
                            }
                        ],
                    }
                ]
            }
            (avatar_root / "data" / "avatar-store.json").write_text(
                json.dumps(store), encoding="utf-8"
            )
            environment = {
                **self._environment(root),
                "HAPA_AVATAR_BUILDER_ROOT": str(avatar_root),
            }
            with patch.dict(os.environ, environment, clear=False):
                with TestClient(create_app()) as client:
                    capabilities = client.get("/capabilities", headers=_headers()).json()
                    selection_capability = capabilities["modalities"]["image"][
                        "avatar_media_kit_reference_selection"
                    ]
                    self.assertTrue(selection_capability["available"])
                    response = client.post(
                        "/v1/avatar-reference-selections",
                        headers=_headers(),
                        json={"avatar": "Avatar A", "activity": "sprint", "limit": 1},
                    )
                    self.assertEqual(response.status_code, 200, response.text)
                    selected = response.json()["selected"]
                    self.assertEqual(selected["asset_id"], "avatar-a-full")
                    self.assertNotIn("path", selected)

    def test_multi_reference_rejects_non_flux2_and_more_than_four(self) -> None:
        with tempfile.TemporaryDirectory() as value:
            root = Path(value)
            with patch.dict(os.environ, self._environment(root), clear=False):
                with TestClient(create_app()) as client:
                    non_flux = client.post(
                        "/v1/images/generations",
                        headers=_headers(),
                        json={
                            "mode": "img2img",
                            "model": "krea-dev",
                            "prompt": "unsupported multi-reference request",
                            "images_base64": [DUMMY_PNG_BASE64] * 2,
                        },
                    )
                    self.assertEqual(non_flux.status_code, 400)
                    self.assertIn("FLUX.2 Klein", non_flux.json()["detail"])

                    too_many = client.post(
                        "/v1/images/generations",
                        headers=_headers(),
                        json={
                            "mode": "img2img",
                            "model": "flux2-klein-9b",
                            "prompt": "too many references",
                            "images_base64": [DUMMY_PNG_BASE64] * 5,
                        },
                    )
                    self.assertEqual(too_many.status_code, 400)
                    self.assertIn("1 to 4", too_many.json()["detail"])


if __name__ == "__main__":
    unittest.main()

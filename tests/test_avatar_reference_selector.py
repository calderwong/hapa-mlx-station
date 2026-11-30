from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from hapa_media_node.avatar_reference_selector import (
    build_comic_panel_prompt,
    infer_shot_intent,
    select_avatar_reference,
)


class AvatarReferenceSelectorTests(unittest.TestCase):
    def _fixture(self, root: Path) -> None:
        media = root / "data" / "media"
        media.mkdir(parents=True)
        for name in ("full.png", "sheet.png", "portrait.png"):
            (media / name).write_bytes(b"png")
        assets = [
            {
                "id": "full",
                "name": "full-body-action",
                "uri": "/media/full.png",
                "type": "image",
                "requirementId": "fullbody_backgroundless",
                "tags": ["movement"],
                "metadata": {
                    "width": 1024,
                    "height": 1536,
                    "storage": {"path": str(media / "full.png")},
                    "intelligence": {
                        "classifications": {
                            "activity": ["movement"],
                            "characterRead": {"framing": "full body"},
                        },
                        "attributes": {"textDensity": "none"},
                    },
                },
            },
            {
                "id": "sheet",
                "name": "kit-sheet",
                "uri": "/media/sheet.png",
                "type": "image",
                "requirementId": "kit_poses",
                "metadata": {
                    "width": 1024,
                    "height": 1536,
                    "storage": {"path": str(media / "sheet.png")},
                    "intelligence": {
                        "classifications": {"documentKind": "kit_sheet"},
                        "attributes": {"textDensity": "heavy"},
                        "ocr": {"lineCount": 30},
                    },
                },
            },
            {
                "id": "portrait",
                "name": "two-thirds",
                "uri": "/media/portrait.png",
                "type": "image",
                "requirementId": "backgroundless_two_thirds",
                "metadata": {
                    "width": 1024,
                    "height": 1536,
                    "storage": {"path": str(media / "portrait.png")},
                },
            },
        ]
        payload = {
            "avatars": [
                {"id": "avatar-a", "primaryName": "Avatar A", "aliases": ["A"], "assets": assets},
                {"id": "avatar-b", "primaryName": "Avatar B", "assets": assets},
            ]
        }
        (root / "data" / "avatar-store.json").write_text(json.dumps(payload), encoding="utf-8")

    def test_intent_detection(self) -> None:
        self.assertEqual(infer_shot_intent("sprint through the station"), "dynamic_full_body")
        self.assertEqual(infer_shot_intent("repair a radio"), "interaction")
        self.assertEqual(infer_shot_intent("laugh in surprise"), "emotion_closeup")
        self.assertEqual(infer_shot_intent("stand together"), "identity")

    def test_dynamic_selection_prefers_clean_full_body_and_excludes_collage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._fixture(root)
            selection = select_avatar_reference(root, "A", "run toward the camera", analyze_images=False)
            self.assertEqual(selection.selected.asset_id, "full")
            self.assertNotEqual(selection.alternatives[0].asset_id, "sheet")
            public = selection.as_dict()
            self.assertNotIn("path", public["selected"])
            private = selection.as_dict(include_paths=True)
            self.assertTrue(private["selected"]["path"].endswith("full.png"))

    def test_prompt_assigns_refs_and_combines_with_comic_style(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._fixture(root)
            first = select_avatar_reference(root, "Avatar A", "repair a radio", analyze_images=False)
            second = select_avatar_reference(root, "Avatar B", "repair a radio", analyze_images=False)
            prompt = json.loads(
                build_comic_panel_prompt(
                    avatar_a=first,
                    avatar_b=second,
                    verb="repair a radio together",
                    setting="a rain-soaked rooftop workshop",
                    avatar_a_action="hold the insulated cable",
                    avatar_b_action="calibrate the diagnostic tablet",
                )
            )
            self.assertIn("Combine image 2", prompt["task"])
            self.assertEqual([item["reference"] for item in prompt["subjects"]], [2, 3])
            self.assertIn("comic book", prompt["style"]["aesthetic"])
            self.assertIn("exactly two", prompt["relationship"])
            self.assertEqual(prompt["subjects"][0]["action"], "hold the insulated cable")
            self.assertEqual(
                prompt["subjects"][1]["action"],
                "calibrate the diagnostic tablet",
            )

    def test_registered_fallback_is_allowed_and_labeled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "avatar-builder"
            fallback = Path(tmp) / "registered-media"
            fallback.mkdir(parents=True)
            image_path = fallback / "avatar.png"
            image_path.write_bytes(b"png")
            (root / "data").mkdir(parents=True)
            payload = {
                "avatars": [
                    {
                        "id": "avatar-a",
                        "primaryName": "Avatar A",
                        "assets": [
                            {
                                "id": "fallback-image",
                                "name": "fallback-image",
                                "type": "image",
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
            (root / "data" / "avatar-store.json").write_text(
                json.dumps(payload), encoding="utf-8"
            )
            selection = select_avatar_reference(
                root,
                "Avatar A",
                "sprint",
                additional_media_roots=[fallback],
                analyze_images=False,
            )
            self.assertEqual(selection.selected.source_tier, "registered_fallback")


if __name__ == "__main__":
    unittest.main()

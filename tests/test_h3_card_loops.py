import argparse
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image


SCRIPT = Path(__file__).parents[1] / "scripts" / "h3_card_loops.py"
SPEC = importlib.util.spec_from_file_location("h3_card_loops", SCRIPT)
card_loops = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(card_loops)


class H3CardLoopTests(unittest.TestCase):
    def test_resolve_canvas_is_aligned_and_near_source_aspect(self):
        width, height = card_loops.resolve_canvas(540, 720, short_edge=512)
        self.assertEqual(width % 32, 0)
        self.assertEqual(height % 32, 0)
        self.assertLess(abs((width / height) - 0.75), 0.02)
        self.assertLessEqual(abs(min(width, height) - 512), 32)

    def test_prompt_compiler_preserves_card_and_closes_loop(self):
        prompt = card_loops.compile_prompt({
            "id": "reference:test",
            "title": "Test Card",
            "summary": "A lantern above a quiet harbor.",
        }, "lantern light pulses gently")
        self.assertIn("Test Card", prompt)
        self.assertIn("exact starting pose", prompt.lower())
        self.assertIn("final frame", prompt)
        self.assertIn("Locked camera", prompt)
        self.assertIn("text mutation", prompt)

    def test_plan_uses_same_frame_semantics_and_verified_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "card.png"
            Image.new("RGB", (540, 720), "navy").save(image)
            image_hash = card_loops.digest(image)
            run = root / "run.json"
            media = root / "media.json"
            run.write_text(json.dumps({"cards": [{
                "id": "reference:test", "revisionId": "reference:test:r1",
                "title": "Test", "summary": "A quiet card",
            }]}))
            media.write_text(json.dumps({"records": [{
                "card": {"id": "reference:test", "revisionId": "reference:test:r1"},
                "artifacts": {"image": {"path": str(image), "sha256": image_hash}},
            }]}))
            args = argparse.Namespace(
                reference_run=run, media_catalog=media, card_id=[], limit=1,
                short_edge=512, steps=8, seed=7, motion="soft light",
                run_id="test-run",
            )
            plan = card_loops.build_plan(args)
            entry = plan["entries"][0]
            self.assertEqual(entry["loop"]["anchor"], "same-frame")
            self.assertEqual(entry["request"]["frames"], 124)
            self.assertEqual(entry["request"]["fps"], 24)
            self.assertFalse(entry["request"]["audio"])
            self.assertNotIn("preset", entry["request"])
            self.assertEqual(entry["source"]["sha256"], image_hash)
            self.assertEqual(entry["request"]["seed"], 7)

    def test_plan_rejects_requested_card_without_image_backing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run = root / "run.json"
            media = root / "media.json"
            run.write_text(json.dumps({"cards": [{"id": "reference:missing", "revisionId": "r1"}]}))
            media.write_text(json.dumps({"records": []}))
            args = argparse.Namespace(
                reference_run=run, media_catalog=media, card_id=["reference:missing"], limit=1,
                short_edge=512, steps=8, seed=7, motion="soft light", run_id="test-run",
            )
            with self.assertRaisesRegex(ValueError, "not eligible"):
                card_loops.build_plan(args)

    def test_receipt_key_changes_with_source_or_request(self):
        base = {
            "card": {"id": "reference:test", "revision_id": "r1"},
            "source": {"sha256": "a" * 64},
            "request": {"seed": 1},
            "loop": {"anchor": "same-frame"},
        }
        first = card_loops.receipt_key(base)
        changed = json.loads(json.dumps(base))
        changed["request"]["seed"] = 2
        self.assertNotEqual(first, card_loops.receipt_key(changed))


if __name__ == "__main__":
    unittest.main()

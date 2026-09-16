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

    def test_prompt_compiler_uses_timed_visible_motion_and_source_facts(self):
        prompt = card_loops.compile_prompt({
            "id": "reference:test",
            "title": "Test Card",
            "summary": "A lantern above a quiet harbor.",
        }, "lantern light pulses visibly", "Subject: a keeper. Environment: a storm harbor.")
        self.assertIn("Test Card", prompt)
        self.assertIn("0.75-3.25 seconds", prompt)
        self.assertIn("clear living peak", prompt)
        self.assertIn("not a request to freeze", prompt)
        self.assertIn("Subject: a keeper", prompt)
        self.assertIn("Static locked camera", prompt)
        self.assertIn("text mutation", prompt)

    def test_plan_uses_first_frame_semantics_verified_source_and_motion_receipts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "card.png"
            Image.new("RGB", (540, 720), "navy").save(image)
            image_hash = card_loops.digest(image)
            run = root / "run.json"
            media = root / "media.json"
            source_manifest = root / "source.json"
            motion_specs = root / "motion.json"
            run.write_text(json.dumps({"cards": [{
                "id": "reference:test", "revisionId": "reference:test:r1",
                "title": "Test", "summary": "A quiet card",
            }]}))
            media.write_text(json.dumps({"records": [{
                "card": {"id": "reference:test", "revisionId": "reference:test:r1"},
                "sourceBenchmark": {"jobId": "image-job:test"},
                "artifacts": {"image": {"path": str(image), "sha256": image_hash}},
            }]}))
            source_manifest.write_text(json.dumps({"jobs": [{
                "id": "image-job:test", "prompt": "Subject: a keeper. Environment: a storm harbor.",
            }]}))
            motion_specs.write_text(json.dumps({"reference:test": {
                "motion": "the lantern and rain move visibly",
            }}))
            args = argparse.Namespace(
                reference_run=run, media_catalog=media, card_id=[], limit=1,
                short_edge=512, steps=8, seed=7, motion="soft light",
                run_id="test-run", anchor_mode="first-frame",
                source_manifest=source_manifest, motion_specs=motion_specs,
            )
            plan = card_loops.build_plan(args)
            entry = plan["entries"][0]
            self.assertEqual(entry["loop"]["anchor"], "first-frame")
            self.assertEqual(entry["loop"]["motion"], "the lantern and rain move visibly")
            self.assertIn("storm harbor", entry["request"]["prompt"])
            self.assertEqual(entry["source"]["source_job_id"], "image-job:test")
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
                anchor_mode="first-frame", source_manifest=None, motion_specs=None,
            )
            with self.assertRaisesRegex(ValueError, "not eligible"):
                card_loops.build_plan(args)

    def test_receipt_key_changes_with_source_or_request(self):
        base = {
            "card": {"id": "reference:test", "revision_id": "r1"},
            "source": {"sha256": "a" * 64},
            "request": {"seed": 1},
            "loop": {"anchor": "first-frame"},
        }
        first = card_loops.receipt_key(base)
        changed = json.loads(json.dumps(base))
        changed["request"]["seed"] = 2
        self.assertNotEqual(first, card_loops.receipt_key(changed))

    def test_submission_idempotency_key_is_stable_ascii_and_bounded(self):
        run_id = "local-h3-" + ("very-long-builder-source-run-" * 20)
        receipt = "a" * 64
        first = card_loops.submission_idempotency_key(run_id, receipt)
        self.assertEqual(first, card_loops.submission_idempotency_key(run_id, receipt))
        self.assertNotEqual(first, card_loops.submission_idempotency_key(run_id, "b" * 64))
        self.assertLessEqual(len(first), 128)
        self.assertTrue(first.isascii())

    def test_frozen_plan_identity_allows_retry_timestamp_to_differ(self):
        frozen = {
            "schema_version": card_loops.SCHEMA,
            "created_at": "2026-09-15T20:00:00Z",
            "run_id": "retry-run",
            "entries": [],
        }
        retried = dict(frozen, created_at="2026-09-15T21:00:00Z")
        changed = dict(retried, run_id="different-run")
        self.assertEqual(card_loops.frozen_plan_identity(frozen), card_loops.frozen_plan_identity(retried))
        self.assertNotEqual(card_loops.frozen_plan_identity(frozen), card_loops.frozen_plan_identity(changed))

    def test_conditioning_uses_only_first_frame_unless_comparison_mode_requests_both(self):
        asset_id = "11111111-1111-4111-8111-111111111111"
        imported = {"asset_id": asset_id, "kind": "image"}
        entry = {
            "request": {
                "contract_version": "hapa.media.h3.job.v1", "prompt": "Visible rain moves.",
                "backend": "vpipe", "width": 480, "height": 640, "frames": 124,
                "fps": 24, "steps": 8, "seed": 3, "audio": False, "references": [],
            },
            "loop": {"anchor": "first-frame"},
        }
        first_only = card_loops.conditioned_request(entry, imported)
        self.assertEqual(first_only["first_frame"]["asset_id"], asset_id)
        self.assertIsNone(first_only["last_frame"])
        entry["loop"]["anchor"] = "same-frame"
        both = card_loops.conditioned_request(entry, imported)
        self.assertEqual(both["last_frame"]["asset_id"], asset_id)

    def test_motion_diagnostics_detects_a_moving_subject(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("OpenCV and NumPy are optional motion-diagnostic dependencies")
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "moving.mp4"
            writer = cv2.VideoWriter(
                str(video), cv2.VideoWriter_fourcc(*"mp4v"), 24, (160, 120),
            )
            self.assertTrue(writer.isOpened())
            for frame_index in range(120):
                frame = np.zeros((120, 160, 3), dtype=np.uint8)
                left = 20 + min(frame_index, 100)
                frame[45:75, left:left + 24] = 255
                writer.write(frame)
            writer.release()
            diagnostics = card_loops.motion_diagnostics(video)
            self.assertTrue(diagnostics["available"])
            self.assertEqual(diagnostics["analysis_window_frames"], [7, 107])
            self.assertEqual(diagnostics["analysis_pairs"], 100)
            self.assertGreater(diagnostics["active_pixel_fraction_ge_0_5px"], 0.01)
            self.assertGreater(diagnostics["peak_mean_flow_pixels_per_frame"], 0.05)


if __name__ == "__main__":
    unittest.main()

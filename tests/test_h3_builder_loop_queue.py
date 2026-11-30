import argparse
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image


SCRIPT = Path(__file__).parents[1] / "scripts" / "h3_builder_loop_queue.py"
SPEC = importlib.util.spec_from_file_location("h3_builder_loop_queue", SCRIPT)
queue = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(queue)


class H3BuilderLoopQueueTests(unittest.TestCase):
    def make_roots(self, root):
        image_root = root / "Echo Reference Image Runs"
        loop_root = root / "Echo Reference Loop Runs"
        source_dir = image_root / "image-run"
        source_dir.mkdir(parents=True)
        loop_root.mkdir(parents=True)
        first = source_dir / "first.png"
        second = source_dir / "second.png"
        Image.new("RGB", (540, 720), "navy").save(first)
        Image.new("RGB", (540, 720), "forestgreen").save(second)
        manifest = {
            "runId": "image-run",
            "createdAt": "2026-09-15T00:00:00Z",
            "jobs": [
                {
                    "id": "image:one", "status": "completed", "outputPath": str(first),
                    "outputSha256": "sha256:" + queue.card_loops.digest(first),
                    "referenceId": "R01", "referenceTitle": "Rain harbor",
                    "songId": "song-1", "songTitle": "Song One", "trackNumber": 1,
                    "sourcePrompt": "Environment: a rainy harbor with a paper boat.",
                },
                {
                    "id": "image:two", "status": "completed", "outputPath": str(second),
                    "outputSha256": "sha256:" + queue.card_loops.digest(second),
                    "referenceId": "R02", "referenceTitle": "Yew memorial",
                    "songId": "song-2", "songTitle": "Song Two", "trackNumber": 2,
                    "sourcePrompt": "Environment: a yew tree over a green coffin.",
                },
            ],
        }
        queue.atomic_write_json(source_dir / "manifest.json", manifest)
        return image_root, loop_root

    def test_scan_and_seed_only_missing_image_loop_bindings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image_root, loop_root = self.make_roots(root)
            existing_dir = loop_root / "existing"
            existing_dir.mkdir()
            existing_video = existing_dir / "existing.mp4"
            existing_video.write_bytes(b"existing")
            queue.atomic_write_json(existing_dir / "manifest.json", {
                "runId": "existing", "sourceImageRunId": "image-run",
                "jobs": [{
                    "id": "loop:one", "sourceJobId": "image:one", "status": "completed",
                    "outputPath": str(existing_video),
                }],
            })
            inventory = queue.scan_inventory(image_root, loop_root)
            self.assertEqual(inventory["runs"][0]["completedImages"], 2)
            self.assertEqual(inventory["runs"][0]["attachedLoops"], 1)
            self.assertEqual(inventory["runs"][0]["missingLoops"], 1)
            args = argparse.Namespace(
                image_runs_root=image_root, loop_runs_root=loop_root,
                source_run_id="image-run", run_id="local-test", limit=0,
                short_edge=512, steps=8, seed=17,
                min_active_pixel_fraction=0.03, source_anchor_minimum_ssim=0.95,
                motion_specs=None,
            )
            manifest_path, manifest = queue.seed_queue(args)
            self.assertEqual(manifest_path, (loop_root / "local-test" / "manifest.json").resolve())
            self.assertEqual(len(manifest["jobs"]), 1)
            job = manifest["jobs"][0]
            self.assertEqual(job["sourceJobId"], "image:two")
            self.assertEqual(job["status"], "queued")
            self.assertIn("entire visible canopy", job["motion"])
            self.assertEqual(job["h3Entry"]["request"]["steps"], 8)
            self.assertEqual(job["h3Entry"]["loop"]["anchor"], "first-frame")

    def test_quality_gate_separates_technical_and_motion_acceptance(self):
        receipt = {
            "metrics": {
                "probe": {"duration_seconds": 5.0, "frames": 120, "audio_streams": 0},
                "loop": {"first_last": {"ssim": 0.98}},
                "motion": {"available": True, "active_pixel_fraction_ge_0_5px": 0.02},
            }
        }
        config = {"minActivePixelFraction": 0.03, "sourceAnchorMinimumSsim": 0.95}
        held = queue.quality_gate(receipt, config)
        self.assertTrue(held["technicalPassed"])
        self.assertFalse(held["motionPassed"])
        self.assertFalse(held["publishable"])
        receipt["metrics"]["motion"]["active_pixel_fraction_ge_0_5px"] = 0.08
        self.assertTrue(queue.quality_gate(receipt, config)["publishable"])

    def test_published_job_matches_builder_source_run_join_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest_path = root / "loop-run" / "manifest.json"
            candidate = root / "candidate.mp4"
            candidate.write_bytes(b"local-h3-video")
            bundle = root / "bundle"
            bundle.mkdir()
            (bundle / "generation.json").write_text("{}")
            (bundle / "metrics.json").write_text("{}")
            manifest = {"runId": "loop-run", "sourceImageRunId": "image-run"}
            job = {
                "id": "local-h3-loop:abc", "sourceJobId": "image:two",
                "cardTitle": "Yew memorial", "songTitle": "Song Two", "trackNumber": 2,
            }
            receipt = {
                "delivery": {
                    "path": str(candidate), "sha256": queue.card_loops.digest(candidate),
                },
                "job_id": "h3-job", "artifact": {"artifact_id": "asset", "sha256": "model-hash"},
                "receipt_key": "receipt", "bundle": str(bundle),
                "request": {"backend": "vpipe", "steps": 8, "seed": 17},
            }
            gate = {"technicalPassed": True, "motionPassed": True, "publishable": True}
            queue.publish_candidate(manifest_path, manifest, job, receipt, gate)
            self.assertEqual(job["status"], "completed")
            self.assertEqual(manifest["sourceImageRunId"], "image-run")
            self.assertEqual(job["sourceJobId"], "image:two")
            self.assertTrue(Path(job["outputPath"]).is_file())
            self.assertTrue(job["outputSha256"].startswith("sha256:"))
            self.assertEqual(job["custody"]["reviewStatus"], "generated-candidate")

    def test_retry_failed_jobs_preserves_error_audit_and_requeues_only_failures(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest_path = root / "loop-run" / "manifest.json"
            manifest = {
                "schemaVersion": queue.SCHEMA,
                "runId": "loop-run",
                "state": "attention-required",
                "jobs": [
                    {"id": "failed", "status": "failed", "attemptCount": 1, "error": "idempotency_key"},
                    {"id": "held", "status": "needs_motion_review", "attemptCount": 1, "error": ""},
                ],
            }
            queue.atomic_write_json(manifest_path, manifest)
            retried = queue.retry_failed_jobs(manifest_path, "idempotency_key")
            failed = next(job for job in retried["jobs"] if job["id"] == "failed")
            held = next(job for job in retried["jobs"] if job["id"] == "held")
            self.assertEqual(failed["status"], "queued")
            self.assertEqual(failed["retryHistory"][0]["error"], "idempotency_key")
            self.assertEqual(held["status"], "needs_motion_review")


if __name__ == "__main__":
    unittest.main()

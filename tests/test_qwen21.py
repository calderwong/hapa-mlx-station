from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from hapa_media_node.app import create_app
from hapa_media_node.cli import _build_generation_payload_from_args, build_parser
from hapa_media_node.config import load_settings
from hapa_media_node.db import get_asset, get_task
from hapa_media_node.mflux_engine import build_mflux_command
from hapa_media_node.qwen21 import Qwen21Options, preserve_inputs, runtime_settings, validate_request
from hapa_media_node.worker import DUMMY_PNG_BASE64


class QwenContractTest(unittest.TestCase):
    def test_private_runtime_file_and_environment_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "qwen21-runtime.json").write_text(json.dumps({
                "mflux_bin": str(root / "bin/mflux-generate"), "checkpoint": str(root / "q8"),
                "rgb_checkpoint": str(root / "rgb")}))
            with patch.dict(os.environ, {"HAPA_MEDIA_NODE_STORAGE_DIR": tmp}):
                settings = load_settings()
                with patch.dict(os.environ, {}, clear=True):
                    self.assertEqual(runtime_settings(settings), (root / "bin/mflux-generate", str(root / "q8")))
                    self.assertEqual(runtime_settings(settings, rgb=True)[1], str(root / "rgb"))
                    os.environ["HAPA_MEDIA_NODE_QWEN21_MODEL_PATH"] = str(root / "dense")
                    self.assertEqual(runtime_settings(settings)[1], str(root / "dense"))
                    self.assertEqual(runtime_settings(settings, rgb=True)[1], str(root / "dense"))
                    os.environ["HAPA_MEDIA_NODE_QWEN21_RGB_MODEL_PATH"] = str(root / "rgb-override")
                    self.assertEqual(runtime_settings(settings, rgb=True)[1], str(root / "rgb-override"))

    def test_invalid_cache_and_retry_combinations_fail_closed(self):
        for options in ({"use_step_cache": True, "use_kv_cache": False},
                        {"verify_retries": 1}, {"output_resolution": 513},
                        {"step_cache_ratio": 1},
                        {"step_cache_threshold": float("nan")}, {"invented": True}):
            with self.subTest(options=options), self.assertRaises(ValidationError):
                Qwen21Options.model_validate(options)

    def test_viggle_edit_is_rejected_before_inference(self):
        with self.assertRaisesRegex(ValueError, "ignores scheduler"):
            validate_request(mode="img2img", options=Qwen21Options(scheduler="viggle_turbo"),
                steps=6, width=512, height=512, guidance=1, negative_prompt=None,
                lora_paths=["adapter"], lora_style=None)

    def test_commands_preserve_reference_order_and_explicit_mask_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("mflux-generate", "mflux-generate-qwen-2.1-edit", "mflux-generate-qwen-2.1"):
                (root / name).touch()
            with patch.dict(os.environ, {"HAPA_MEDIA_NODE_QWEN21_BIN": str(root / "mflux-generate"),
                    "HAPA_MEDIA_NODE_QWEN21_MODEL_PATH": str(root)}):
                args = dict(mode="img2img", prompt="change jacket", model="qwen-image-2.1",
                    negative_prompt=None, base_model=None, lora_style=None, lora_paths=None,
                    lora_scales=None, steps=20, seed=42, width=512, height=512, quantize=8,
                    guidance=1, low_ram=False, output_path=root / "result.png",
                    image_paths=[root / "b.png", root / "a.png"], masked_image_path=root / "mask.png",
                    image_strength=0.8, qwen21={"auto_mask": "jacket", "use_step_cache": True})
                cmd = build_mflux_command(load_settings(), **args)
                index = cmd.index("--image-paths")
                self.assertEqual(cmd[index+1:index+3], [str(root / "b.png"), str(root / "a.png")])
                self.assertIn("--mask-image", cmd)
                self.assertNotIn("--auto-mask", cmd)
                self.assertIn("--strength", cmd)
                self.assertIn("--make-conf", cmd)
                self.assertEqual(cmd[cmd.index("--model") + 1], str(root))
                self.assertNotIn("--model-path", cmd)
                self.assertNotIn("--image-strength", cmd)
                args.update(mode="txt2img", image_paths=None, masked_image_path=None,
                            image_strength=None, qwen21={"output_mode": "rgb", "step_cache_ratio": .25})
                rgb = build_mflux_command(load_settings(), **args)
                self.assertTrue(rgb[0].endswith("mflux-generate-qwen-2.1"))
                self.assertIn("--step-cache-ratio", rgb)
                args["qwen21"] = {"output_mode": "rgb"}
                uncached_rgb = build_mflux_command(load_settings(), **args)
                self.assertNotIn("--step-cache-ratio", uncached_rgb)

    @unittest.skipUnless(os.environ.get("HAPA_TEST_OFFICIAL_QWEN21") == "1", "opt-in official 0.21 parser check")
    def test_official_cli_accepts_local_checkpoint_contract(self):
        from mflux.models.qwen21.cli.qwen21_edit_generate import build_parser as official_parser
        with tempfile.TemporaryDirectory() as tmp:
            argv = ["mflux-generate-qwen-2.1-edit", "--model", tmp, "--base-model", "qwen-image-2.1",
                    "--prompt", "sprite", "--steps", "20", "--seed", "42", "--make-conf",
                    "--output", str(Path(tmp)/"result.png"), "--use-kv-cache"]
            with patch.object(sys, "argv", argv):
                args = official_parser().parse_args()
            self.assertEqual(args.model_path, tmp)
            self.assertEqual(args.base_model, "qwen-image-2.1")

    def test_reference_copy_retains_content_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "upload.png"
            data = base64.b64decode(DUMMY_PNG_BASE64)
            source.write_bytes(data)
            records = preserve_inputs(root, [source, source], "reference")
            source.unlink()
            self.assertEqual([r["index"] for r in records], [0, 1])
            self.assertEqual(records[0]["sha256"], records[1]["sha256"])
            self.assertEqual((root / records[0]["path"]).read_bytes(), data)

    @unittest.skipUnless(os.environ.get("HAPA_TEST_OFFICIAL_QWEN21") == "1", "opt-in official 0.21 parser check")
    def test_official_rgb_cli_defaults_to_disabled_cache(self):
        from mflux.models.qwen21.cli.qwen21_generate import build_parser as official_parser
        with tempfile.TemporaryDirectory() as tmp:
            argv = ["mflux-generate-qwen-2.1", "--model", tmp, "--base-model", "qwen-image-2.1",
                    "--prompt", "poster", "--steps", "20", "--output", str(Path(tmp)/"result.png"),
                    "--scheduler", "linear"]
            with patch.object(sys, "argv", argv):
                args = official_parser().parse_args()
            self.assertIsNone(args.step_cache_ratio)
            with patch.object(sys, "argv", argv + ["--step-cache-ratio", "0.25"]):
                args = official_parser().parse_args()
            self.assertEqual(args.step_cache_ratio, 0.25)

    def test_cli_uses_same_options_contract(self):
        args = build_parser().parse_args(["generate", "--prompt", "sprite", "--model", "qwen-image-2.1",
            "--qwen21-options", '{"output_mode":"rgba"}', "--steps", "40"])
        request = _build_generation_payload_from_args(args)
        self.assertEqual(request["qwen21"]["output_mode"], "rgba")
        self.assertEqual(request["steps"], 40)


class QwenApiTest(unittest.TestCase):
    def test_queue_validates_and_preserves_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {"HAPA_MEDIA_NODE_TOKEN": "test-token", "HAPA_MEDIA_NODE_STORAGE_DIR": tmp,
                   "HAPA_MEDIA_NODE_DB_PATH": str(root / "test.sqlite3"),
                   "HAPA_MEDIA_NODE_ARTIFACTS_DIR": str(root / "artifacts"),
                   "HAPA_MEDIA_NODE_DUMMY_GENERATION": "1"}
            # No workers: inspect accepted queue state deterministically, without model inference.
            with patch.dict(os.environ, env), patch("hapa_media_node.worker.TaskWorker.start"):
                with TestClient(create_app()) as client:
                    headers = {"Authorization": "Bearer test-token"}
                    payload = {"model": "qwen-image-2.1", "prompt": "change jacket", "mode": "img2img",
                               "images_base64": [DUMMY_PNG_BASE64] * 10,
                               "qwen21": {"use_step_cache": True}}
                    response = client.post("/v1/images/generations", headers=headers, json=payload)
                    self.assertEqual(response.status_code, 202, response.text)
                    req = get_task(root / "test.sqlite3", response.json()["task_id"])["request"]
                    self.assertEqual(len(req["image_paths"]), 10)
                    self.assertEqual(req["steps"], 40)
                    self.assertTrue(req["qwen21"]["use_step_cache"])
                    self.assertNotIn("images_base64", req)
                    payload["images_base64"].append(DUMMY_PNG_BASE64)
                    self.assertEqual(client.post("/v1/images/generations", headers=headers, json=payload).status_code, 400)
                    payload.update(images_base64=[DUMMY_PNG_BASE64], qwen21={"scheduler": "viggle_turbo"})
                    self.assertEqual(client.post("/v1/images/generations", headers=headers, json=payload).status_code, 400)
                    payload.update(mode="fill", qwen21={})
                    self.assertEqual(client.post("/v1/images/generations", headers=headers, json=payload).status_code, 400)
                    payload.update(model="schnell", qwen21={})
                    self.assertEqual(client.post("/v1/images/generations", headers=headers, json=payload).status_code, 400)


if __name__ == "__main__":
    unittest.main()

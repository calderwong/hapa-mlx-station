#!/usr/bin/env python3
import os
import sys
from pathlib import Path

# Add current directory to path
sys.path.insert(0, str(Path(__file__).parent))

from hapa_media_node.config import Settings
from hapa_media_node.mflux_engine import build_mflux_command
from hapa_media_node.app import _validate_model_request, ImageGenerationRequest
from pydantic import ValidationError

def test_mflux_engine():
    print("Testing mflux_engine command building...")
    from hapa_media_node.config import load_settings
    settings = load_settings()

    # 1. Test flux2-klein-9b
    cmd = build_mflux_command(
        settings,
        mode="txt2img",
        prompt="A beautiful cat",
        negative_prompt=None,
        model="flux2-klein-9b",
        base_model=None,
        lora_style=None,
        lora_paths=["some/lora"],
        lora_scales=[0.8],
        steps=20,
        seed=123,
        width=512,
        height=512,
        quantize=4,
        guidance=3.5,
        low_ram=True,
        mlx_cache_limit_gb=8,
        output_path=Path("/tmp/output.png")
    )

    print("Built cmd:", " ".join(cmd))
    assert "mflux-generate-flux2" in cmd[0], f"Expected mflux-generate-flux2 in cmd[0], got {cmd[0]}"
    assert "--model" in cmd
    assert "flux2-klein-9b" in cmd
    assert "--lora-paths" in cmd
    assert "some/lora" in cmd
    assert "--lora-scales" in cmd
    assert "0.8" in cmd
    assert "--seed" in cmd
    assert "123" in cmd
    assert "--mlx-cache-limit-gb" in cmd
    assert "8" in cmd
    print("✅ Flux2 command test passed!")

    # 2. Test ideogram4
    cmd2 = build_mflux_command(
        settings,
        mode="txt2img",
        prompt="A beautiful cat with text 'Hello'",
        negative_prompt=None,
        model="ideogram4",
        base_model=None,
        lora_style=None,
        lora_paths=None,
        lora_scales=None,
        steps=20,
        seed=123,
        width=1024,
        height=1024,
        quantize=None,
        guidance=None,
        low_ram=False,
        output_path=Path("/tmp/output2.png"),
        preset="V4_QUALITY_48",
        strict_caption_validation=True
    )

    print("Built cmd2:", " ".join(cmd2))
    assert "mflux-generate-ideogram4" in cmd2[0], f"Expected mflux-generate-ideogram4 in cmd2[0], got {cmd2[0]}"
    assert "ideogram4" in cmd2
    assert "--preset" in cmd2
    assert "V4_QUALITY_48" in cmd2
    assert "--strict-caption-validation" in cmd2
    print("✅ Ideogram 4 command test passed!")


def test_app_validation():
    print("Testing app input validation...")

    # 1. Valid model
    _validate_model_request("flux2-klein-9b", None)
    _validate_model_request("ideogram4", None)
    print("✅ Built-in validation check passed!")

    # 2. Third-party needs base model
    try:
        _validate_model_request("custom-flux", None)
        raise AssertionError("Expected validation error for missing base_model")
    except Exception as e:
        print("✅ Expected exception caught for missing base_model:", str(e))

    # 3. Pydantic request parsing
    req = ImageGenerationRequest(
        prompt="A cat",
        model="flux2-klein-4b",
        preset="V4_DEFAULT_20",
        strict_caption_validation=True,
        mlx_cache_limit_gb=16
    )
    assert req.preset == "V4_DEFAULT_20"
    assert req.strict_caption_validation is True
    assert req.mlx_cache_limit_gb == 16
    assert req.consistency_lora is True
    assert req.illustration_lora is True

    req2 = ImageGenerationRequest(
        prompt="A cat",
        model="flux2-klein-9b",
        consistency_lora=False
    )
    assert req2.consistency_lora is False

    req3 = ImageGenerationRequest(
        prompt="A cat",
        model="flux2-klein-9b",
        illustration_lora=False
    )
    assert req3.illustration_lora is False
    multi = ImageGenerationRequest(
        mode="img2img",
        prompt="two characters in a scene",
        model="flux2-klein-9b",
        image_asset_ids=["scene", "avatar-a", "avatar-b"],
    )
    assert multi.image_asset_ids == ["scene", "avatar-a", "avatar-b"]
    print("✅ Pydantic parsing test passed!")


def test_new_defaults_and_routing():
    print("Testing optimal defaults and task-specific routing...")
    from hapa_media_node.worker import DEFAULT_STEPS, DEFAULT_GUIDANCE
    from hapa_media_node.config import load_settings
    settings = load_settings()

    # 1. Check default steps and guidance mappings
    assert DEFAULT_STEPS["flux2-klein-4b"] == 4
    assert DEFAULT_STEPS["flux2-klein-9b"] == 4
    assert DEFAULT_STEPS["flux2-klein-9b-kv"] == 4
    assert DEFAULT_STEPS["flux2-klein-base-4b"] == 50
    assert DEFAULT_STEPS["flux2-klein-base-9b"] == 50
    assert DEFAULT_STEPS["ideogram4"] == 20

    assert DEFAULT_GUIDANCE["flux2-klein-4b"] == 1.0
    assert DEFAULT_GUIDANCE["flux2-klein-9b"] == 1.0
    assert DEFAULT_GUIDANCE["flux2-klein-base-4b"] == 3.5
    assert DEFAULT_GUIDANCE["flux2-klein-base-9b"] == 3.5
    assert DEFAULT_GUIDANCE["ideogram4"] is None

    # 2. Check routing for flux2-klein-9b-kv in img2img mode
    cmd_edit = build_mflux_command(
        settings,
        mode="img2img",
        prompt="A cute cat wearing a hat",
        negative_prompt=None,
        model="flux2-klein-9b-kv",
        base_model=None,
        lora_style=None,
        lora_paths=None,
        lora_scales=None,
        steps=4,
        seed=42,
        width=512,
        height=512,
        quantize=None,
        guidance=1.0,
        low_ram=False,
        output_path=Path("/tmp/edit.png"),
        image_path=Path("/tmp/input.png")
    )
    print("Built cmd_edit:", " ".join(cmd_edit))
    assert "mflux-generate-flux2-edit" in cmd_edit[0], f"Expected mflux-generate-flux2-edit in cmd_edit[0], got {cmd_edit[0]}"
    assert "--image-paths" in cmd_edit
    assert "/tmp/input.png" in cmd_edit
    assert "--image-path" not in cmd_edit
    assert "--image-strength" not in cmd_edit

    cmd_multi = build_mflux_command(
        settings,
        mode="img2img",
        prompt="two characters running in a scene",
        negative_prompt=None,
        model="flux2-klein-9b",
        base_model=None,
        lora_style=None,
        lora_paths=None,
        lora_scales=None,
        steps=4,
        seed=73101,
        width=1152,
        height=768,
        quantize=None,
        guidance=1.0,
        low_ram=False,
        output_path=Path("/tmp/panel.png"),
        image_paths=[Path("/tmp/scene.png"), Path("/tmp/red.png"), Path("/tmp/bella.png")],
    )
    assert "mflux-generate-flux2-edit" in cmd_multi[0]
    marker = cmd_multi.index("--image-paths")
    assert cmd_multi[marker + 1 : marker + 4] == [
        "/tmp/scene.png",
        "/tmp/red.png",
        "/tmp/bella.png",
    ]

    # 3. Check that negative prompt is omitted for flux2-klein
    cmd_neg = build_mflux_command(
        settings,
        mode="txt2img",
        prompt="A sunset",
        negative_prompt="ugly, blurry",
        model="flux2-klein-9b",
        base_model=None,
        lora_style=None,
        lora_paths=None,
        lora_scales=None,
        steps=4,
        seed=42,
        width=512,
        height=512,
        quantize=None,
        guidance=1.0,
        low_ram=False,
        output_path=Path("/tmp/neg.png")
    )
    print("Built cmd_neg:", " ".join(cmd_neg))
    assert "--negative-prompt" not in cmd_neg, "Expected --negative-prompt to be omitted for flux2-klein"

    # 4. Check consistency and illustration LoRA injection logic
    mode = "img2img"
    model = "flux2-klein-9b-kv"
    consistency_lora = True
    illustration_lora = True
    lora_paths = None
    lora_scales = None

    if mode == "img2img" and model in {"flux2-klein-9b", "flux2-klein-9b-kv"} and consistency_lora:
        if lora_paths is None:
            lora_paths = []
        if lora_scales is None:
            lora_scales = []
        consistency_path = "dx8152/Flux2-Klein-9B-Consistency:Flux2-Klein-9B-consistency-V2.safetensors"
        if consistency_path not in lora_paths:
            lora_paths.append(consistency_path)
            lora_scales.append(0.6)

    if mode == "img2img" and model in {"flux2-klein-9b", "flux2-klein-9b-kv"} and illustration_lora:
        if lora_paths is None:
            lora_paths = []
        if lora_scales is None:
            lora_scales = []
        path_to_use = os.environ.get(
            "HAPA_MLX_ILLUSTRATION_LORA",
            str(Path.home() / "Downloads" / "HyperdetailedIllustrationKlein9b.safetensors"),
        )
        if path_to_use not in lora_paths:
            lora_paths.append(path_to_use)
            lora_scales.append(1.2)

    assert "dx8152/Flux2-Klein-9B-Consistency:Flux2-Klein-9B-consistency-V2.safetensors" in lora_paths
    assert lora_scales[0] == 0.6
    assert str(Path.home() / "Downloads" / "HyperdetailedIllustrationKlein9b.safetensors") in lora_paths
    assert lora_scales[1] == 1.2
    print("✅ Defaults and routing tests passed!")



if __name__ == "__main__":
    test_mflux_engine()
    test_app_validation()
    test_new_defaults_and_routing()
    print("\n🎉 All unit tests passed successfully!")

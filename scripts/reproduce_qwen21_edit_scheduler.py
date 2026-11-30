"""Weight-free official-CLI reproduction of the 0.21 edit scheduler dispatch gap."""
import inspect
import json
import sys
from unittest.mock import patch

from mflux.models.qwen21.cli import qwen21_edit_generate as cli


def main():
    calls = []
    class Result:
        verification = None
        def save(self, *args, **kwargs):
            pass
    class Probe:
        def __init__(self, *args, **kwargs):
            pass
        def generate_image(self, **kwargs):
            calls.append(kwargs)
            return Result()
    real_signature = str(inspect.signature(cli.QwenImage21Edit.generate_image))
    argv = ["mflux-generate-qwen-2.1-edit", "--prompt", "test", "--seed", "42",
            "--steps", "6", "--scheduler", "viggle_turbo", "--width", "512", "--height", "512",
            "--output", "probe.png"]
    with patch.object(sys, "argv", argv), patch.object(cli, "QwenImage21Edit", Probe), \
         patch.object(cli.CallbackManager, "register_callbacks", return_value=None):
        cli.main()
    result = {"official_cli_arguments": argv, "real_edit_api_signature": real_signature,
              "received_generate_kwargs": calls, "scheduler_forwarded": "scheduler" in calls[0],
              "scope": "Official CLI dispatch reproduced with model loading stubbed; no inference claim"}
    print(json.dumps(result, indent=2))
    return 0 if not result["scheduler_forwarded"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

# H3 acceptance record — 2026-09-12

Status: transport and integration verified; real H3 model preparation is still running. This record is updated only as evidence arrives.

## Verified locally

- Apple M3 Ultra (`Mac15,14`), 549,755,813,888 bytes unified memory, macOS 26.2.
- Upstream VPIPE `db8960d6cb4d0a4976c58101948e68fe5b3a71f7` built with AppleClang 17, release mode, Python extension disabled, six compiler jobs, runtime Metal shader compilation. CLI `--version`: `0.1 (db8960d*0)`; `--gpu-info`: Metal valid, M5 matrix cores unavailable as expected for M3.
- Initial 17 H3 tests passed. Expanded shutdown/schema/station checks are being verified separately below.
- Existing station suite: 32 tests; 28 passed within sandbox, four port tests were blocked only by socket permissions. Those exact four passed with loopback access (0.125 seconds). No application regression was reported by those tests.
- Actual CLI -> fixture HTTP API -> durable worker -> encoded MP4 -> checksum-verified export passed. Fixture job `046f8d55-5c9d-433e-ba6d-43a68b4bceca`, seed 42, 512×288, 39 frames, 24 fps, audio.
- Actual browser automatically established the first-party session, submitted a job, displayed its completed video preview, restored all parameters including seed `491657109`, and chained its completed artifact as a video reference into a second job. Browser job `c0fbd816-b2a1-4f77-968c-ef520037b14a`; chained job `38c1f794-f643-4270-89b0-85394e65d8cd`.
- Separate graph/editor consumer downloaded the fixture artifact, verified SHA-256 and wrote a portable composition manifest with local MP4, frame timing and original artifact provenance. This proves the supplied consumer contract; no unmodified third-party editor is claimed verified.
- Browser developer log returned zero warnings/errors. Default viewport and 390×844 breakpoint visually inspected. A stale queued banner and overflow from the design-system rotating decoration were corrected. Final phone DOM width 379, scroll width 380 (rounding); controls remain within the viewport.
- The fixture tab was closed and HTTP process 35898 exited through application shutdown. The force-kill process test observes the child PID no longer exists. Generated fixture media is test evidence, not an H3 quality result.

## Real model preparation

Both model partitions are from the public Comfy-Org/MiniMax-H3 repack, pinned at `a98869194787969724c7425d95d0ed73ce9202af`. Total selected checkpoint bytes: 189,880,333,296, plus tokenizer metadata. The native fetcher verifies file SHA-256; Hapa preparation independently verifies published size/digest before writing readiness receipts. Shared components avoid duplicate encoder/VAE storage.

FL2VA transformer downloaded and native checksum verified. Encoder and remaining model files are in progress. No real H3 generation success is claimed yet.

## Remaining acceptance

Real text, first/last-frame and image+video reference runs; actual exported video playback and provenance; installed global CLI, relocated backend loader, supervised service; front-door/runtime registry registration; focused commits. Production-readiness is not inferred from fixture success.

Expanded H3 verification: 20 tests passed in 7.238 seconds, including standalone OpenAPI request schema, shutdown admission, repeated cleanup, and full media station lifecycle/discovery. Python compile and JavaScript syntax checks passed. Source diff whitespace check passed.

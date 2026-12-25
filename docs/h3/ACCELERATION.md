# H3 acceleration profiles

Prototype implementation, November 30, 2026. The default remains full BF16 with
exact attention. Acceleration is explicit in the canonical job, CLI and browser;
the execution descriptor records the adapter source revision and digest.

`ref-turbo4` and `ref-turbo8` require reference mode and resolve to four or eight
steps respectively. Preparation must install a `hapa-acceleration.json` receipt
in the VPIPE workspace, with verified Ref2VA adapter records, absolute paths,
SHA-256, byte size, source revision, steps, video_shift and audio_shift. Admission
verifies the selected file. Missing adapters fail closed; generation never
downloads models. Keep adapters and full media on the registered external store.

The initial candidates are lightx2v's Ref2VA 4-step v1.0 and 8-step v1.1 768p
BF16 adapters, using video shift 6, audio shift 3 and strength 1. These retain
the existing BF16 base weights. Few-step distillation can change detail and
motion; settings and successful execution alone do not establish quality.

`sol-conservative` enables approximate Sol attention with tau 1 and two dense
steps/layers. It is experimental and must be compared with exact attention.
Reference image short edge is explicit (default 1024; multiples of 32 from 256
through 2048). Lower values reduce conditioning detail as well as work.

On M3 Ultra, M5 matrix-core/i8 recommendations do not apply. Motion caching can
harm fast motion, faces or synchronization; it is not enabled here. ANE gains
need hardware-specific evidence. Pruned models require separate compatibility
and quality qualification rather than silently replacing these weights.

For music, use image and audio references, retaining the original master audio
for editing. Audio conditioning does not prove beat-accurate animation. At 24fps
H3's `5 + 17n` rule requires 226 generated frames for a nine-second window.
Preserve source audio start/end samples independently and use the first 216
frames as the nine-second edit window. Do not shift later source windows to
match model padding. A future overlap assembly selects 3–9 second scenes from
these takes, preserving provenance and original song time.

Research: [VPIPE H3 implementation](https://github.com/tgo-app-dev/vpipe/blob/main/docs/MINIMAX-H3.md),
[Turbo adapters](https://huggingface.co/lightx2v/Minimax-h3-Turbo),
[MiniMax integrations](https://github.com/MiniMax-AI/awesome-minimax-h3-integration).
Pinned candidate engine: `41a694a28fa28795d83fd8af748840c855fc1cf0`.
Runtime acceptance and measured timings belong in the private benchmark receipt;
this document does not claim a measured speedup or accepted output quality.

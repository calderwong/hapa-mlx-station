# Reference Card motion strategy correction — 2026-09-15

Status: corrected local prototype with visible motion on three cards, followed by FAL-calibrated prompt iteration on the two under-animated cards. Human visual approval is still required.

## Finding

The first local batch used the same source image as both MiniMax H3 FL2VA endpoints and surrounded it with a preservation-heavy generic prompt. The resulting clips decoded and looped, but useful motion was nearly absent. On the Dylan card, first-to-middle SSIM was `0.944945`, consistent with the visually frozen result.

The existing Avatar Builder FAL pipeline showed why its nominally similar endpoint request worked better:

1. FAL `minimax/h3-max-turbo/image-to-video` ran with balanced prompt expansion.
2. Expansion converted the generic living-card contract into an image-specific timeline: motion begins around one second, peaks near 2.5 seconds, and reverses or settles by five seconds.
3. The prompt named concrete visible movers such as fabric, hair, rain, reflected light, papers, smoke, or foliage.
4. Local FFmpeg—not diffusion alone—owned exact loop closure by fading the exact source still into the opening and back over the ending.

A sampled FAL Reference Card loop measured `0.820968` first-to-middle SSIM and showed an obvious warm-light pulse while preserving composition. This is a directional comparison across different art, not a universal quality threshold.

## Corrected local recipe

- Condition native BF16 H3 with `first_frame` only. Keep identical first/last conditioning as an explicit comparison mode, not the default.
- Compile the original image-generation scene facts and a reviewed Card-specific motion direction into a timed prompt.
- Ask for visibly readable movement at card scale while locking camera, identity, anatomy, object count, and composition.
- Preserve the raw station artifact as `model-video.mp4`.
- Produce the delivery `video.mp4` with the proven source-overlay treatment: exact 5.000 seconds, 24 fps, 120 frames, silent, 0.25-second opening fade, fade back from 4.50–4.75 seconds, and a final 0.25-second source hold.
- Measure the middle frame as well as both endpoints.

## First-frame correction results

All runs used the installed VPIPE BF16 FL2VA backend at 480 × 640, 124 native frames, eight steps, and fixed seeds. Delivery files are 480 × 640, 120 frames, 24 fps, 5.000 seconds, H.264, with no audio.

| Card | Job | Runtime | First→middle SSIM | Source→first SSIM | Source→last SSIM | Visual finding |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| `reference:dylan-thomas-good-night` | `3d90b435-8221-4214-8353-2817a87f88ae` | 312.981 s | 0.786754 | 0.987496 | 0.985084 | Clear banner lift and hand movement; face, armor, horizon, and framing stay coherent. |
| `reference:byron-when-we-two-parted` | `ee1971b8-91bb-4e86-bc82-1112e3f9bfa6` | 299.566 s | 0.845206 | 0.988926 | 0.983915 | Rain/reflection, sleeve light, and paper boat change; facial profile and staging remain stable. |
| `reference:kew-yew-symbolism` | `94bcf8f0-8a54-410a-9663-522c90c54c74` | 314.623 s | 0.790381 | 0.987429 | 0.980858 | Visible foliage/light/environment cycle; mourner, grave geometry, and composition remain coherent. |

For the same Dylan artwork, changing from identical endpoints to the corrected first-frame strategy moved first-to-middle SSIM from `0.944945` to `0.786754`, while conformance improved first-to-last agreement from `0.944806` to `0.982934`. This is the strongest direct evidence that endpoint locking—not the local model installation—caused the frozen first pass.

## FAL-calibrated prompt iteration

Playback review found that the corrected Dylan motion was obvious, but Byron and Yew were still too subtle. Midpoint SSIM alone did not catch that difference reliably. The runner now adds a seam-excluded dense optical-flow diagnostic to `metrics.json`: mean, median, 95th-percentile and peak flow, the fraction of pixels moving at least 0.5 output pixels per frame, and the luminance range. It analyzes frames 7–107 so the source-overlay opening and finish do not inflate the score. These values remain diagnostics rather than automatic artistic acceptance.

Three successful FAL H3 Max Turbo samples established a directional comparison band:

| FAL sample | Mean flow px/frame | Active pixels ≥0.5 px | Luminance range |
| --- | ---: | ---: | ---: |
| Rainy Tacoma window | 0.1195 | 5.25% | 0.1216 |
| Heavy rain / river machinery | 0.3405 | 14.46% | 0.0580 |
| Golden tree / root energy | 0.2353 | 9.45% | 0.0689 |

The prior local Byron result had only `0.28%` active pixels. The prior Yew result reached `2.82%`, but sampled frames showed that much of its change was low-salience lighting. Five four-step scouts held the seed constant within each card and changed only the motion direction:

| Card / scout | Prompt strategy | Active pixels ≥0.5 px | Visual result |
| --- | --- | ---: | --- |
| Byron weather | Rain, splashes, ripples, boat rocking | 1.75% | Atmosphere remained too subtle. |
| Byron action | Hand releases boat; boat travels one full boat-length | 5.95% | Clear focal displacement; selected. |
| Yew canopy | Gust crosses the entire crown | 12.70% | Large-area foliage motion, but the focal action remained quiet. |
| Yew hand/light | Hand travels; golden wake follows | 1.89% | Focal light was readable, but environment stayed subdued. |
| Yew hybrid | Entire-crown gust plus full-coffin traveling light | 9.79% | Both large-area and focal motion remained readable; selected. |

The selected prompts were regenerated at eight steps:

| Card | Job | First→middle SSIM | Mean flow px/frame | Active pixels ≥0.5 px | Visual finding |
| --- | --- | ---: | ---: | ---: | --- |
| `reference:byron-when-we-two-parted` | `4af10c83-f13c-430d-9358-665caa283107` | 0.820720 | 0.1227 | 4.61% | Boat travels visibly away from the opening hand while rain, water, flame, sleeve and hair remain coherent. |
| `reference:kew-yew-symbolism` | `18178e87-81bd-4c9a-9f83-d5eddfd10710` | 0.730599 | 0.3801 | 16.67% | Crown wave, hand movement, feather travel and a full-length golden coffin pulse are obvious at card scale. |

Both delivery clips are 480 × 640, 120 frames, 24 fps, exactly 5.000 seconds and silent. Their first-to-last SSIM values are `0.983982` and `0.983938`, respectively.

## Prompt rule

Do not rely on adjectives such as “subtle,” “gentle,” or “living.” Name one or two actions with measurable scene-relative displacement:

- `one full boat-length`, `several inches`, `one quarter rotation`;
- `across the entire frame`, `through the entire crown`, `the full coffin length`;
- a mover, a visible path, and a stable element: `boat glides through rippling water; face and body remain stable`.

Broad ambient motion alone may be ignored. A focal action alone may leave most of the card feeling static. The most reliable FAL-like prompt pairs one scene-scale environmental wave with one unmistakable focal displacement, then locks camera, identity, geometry and object count.

## Boundary

The local runtime is native BF16 MiniMax H3, not H3 Max Turbo, and no Turbo adapter is installed. The corrected flow borrows the FAL prompt structure and deterministic finishing method; it does not claim model or speed parity. All generated outputs are review candidates and do not mutate Avatar Builder data or become canon automatically.

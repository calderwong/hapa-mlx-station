# Hapa multi-character comic-panel workflow

## Default route

Use the `hapa_avatar_pair_comic_panel_quality_v2` workflow advertised by `/capabilities` for the request (the v1 ID remains an alias):

> Take Avatar A and Avatar B and have them do Verb C in Setting D with a comic-book aesthetic.

The default owner is Hapa MLX Station with FLUX.2 Klein 9B. The default is one pass that both combines the Avatars and applies the premium comic-book aesthetic. Submit one `img2img` request with ordered references `[setting, avatar_a, avatar_b]`, 1152×768 output, four steps, guidance 1, and no runtime quantization. The 4B model is the measured empty-setting-plate and draft option.

FLUX.1 Krea [dev] is not the default compositor. It is a text-to-image model. The matched benchmark produced a strong comic aesthetic from descriptions, but did not verify the supplied identities or setting. FLUX.1 Krea plus Redux fused the two Avatar references into one person and is explicitly unsupported for this workflow.

## Input contract

1. `setting`: a stable empty or reusable location plate. If omitted by the product layer, create or select a setting plate before this generation so a story can reuse it across panels.
2. `avatar_a`: one consent-cleared Hapa Avatar Builder reference.
3. `avatar_b`: a second consent-cleared Hapa Avatar Builder reference.
4. `verb`: an action phrase with a separate role for each actor.
5. `aesthetic`: a named style card. The initial default is `premium_modern_superhero_comic`.

The generic API field is `images_base64` or `image_asset_ids`; both preserve caller order and allow one to four images only for FLUX.2 Klein edit models. The UI accepts multiple ordered files from the same input control. The purpose-built CLI compiles the prompt and selects the references automatically:

```bash
python -m hapa_media_node comic-panel \
  --avatar-a Red --avatar-b Bella \
  --verb "sprint side by side toward the camera" \
  --setting "an orbital observatory under alarm lighting" \
  --setting-file setting.png --output panel.png
```

Set `HAPA_AVATAR_BUILDER_ROOT` to the canonical Avatar Builder application root. A requesting Hapa app can call `POST /v1/avatar-reference-selections` with `avatar`, `activity`, `shot_intent`, and `limit`; the response contains ranked Avatar asset IDs and media URIs without workstation paths.

## Media-kit reference selection

Infer a shot intent from the verb, then rank each registered image using its Avatar Builder section, resolution, framing and activity metadata, OCR/document density, detected person and face count, body-pose energy, activity-incompatible visible props, and source-custody tier. Prefer:

- clean full-body/action references for dynamic activity;
- clean two-thirds or identity references for interaction;
- close-up emotion references only when facial performance is the request;
- registered fallback media only when the Avatar Card points to an asset not present in canonical custody.

Penalize dossiers, text-heavy sheets, collages, back views, neutral T-poses, multiple-person crops, derived extracts, and a weapon/tool that conflicts with dancing, cooking, or chess. Keep several ranked alternatives so a review failure can switch the reference without changing the workflow.

## Structured prompt

Use structured JSON with these top-level fields:

- `task`: assign the semantic purpose of each numbered image.
- `scene`: setting, environmental changes, and continuity requirements.
- `subjects`: one object per avatar with `reference`, `name`, `position`, `action`, `identity`, and `wardrobe`.
- `relationship`: exact actor count, relative depth, and identity/outfit separation.
- `style`: the full comic aesthetic rather than only the phrase “comic book.”
- `lighting`: readable faces, rim light, shadows, and floor interaction.
- `composition`: aspect ratio, camera, framing, silhouettes, and motion.
- `exclusions`: no extra people, blending, shared clothing/props, anatomy errors, text, or watermark.

Repeat stable identity and wardrobe descriptors in every panel prompt. Explicitly assign equipment to its owner; ambiguous plural instructions can give one actor the other actor's prop.

For coordinated activity, give each subject a separate mechanically clear action. “They dance” is weaker than describing opposite turns, foot placement, open hands, and where a bow or other signature prop is secured.

## Measured nine-panel benchmark

The checked-in `benchmarks/avatar_pair_comic_9panel.json` covers sprinting, repair, dance, piloting, map study, cooking, staff sparring, underwater rescue, and chess across six existing Hapa Avatars and nine different settings. Run or resume it with:

```bash
python scripts/benchmark_avatar_comic_panels.py \
  --avatar-builder-root "$HAPA_AVATAR_BUILDER_ROOT" \
  --output-dir ./benchmark-output
```

The July 2026 Mac Studio run produced nine accepted combine-plus-comic panels. Seven passed the strict review gate on the initial matrix. Dance needed a prop-aware reference/action refinement; cooking needed an isolated empty setting plate to eliminate tiny background people. All nine then passed. This is a bounded benchmark, not a guarantee for arbitrary Avatar pairs or verbs.

## Optional Krea 2 finishing pass

When a series needs stronger house-style normalization, submit the accepted FLUX.2 result to `hapa-krea2-identity-node` using operation `comic_panel_restyle` / preset `comic_panel_restyle_quality`. This is a single-reference finishing pass. It must not be asked to repair staging, actor count, action, or composition.

The measured finishing pass added 120.36 seconds of Krea engine time and preserved the accepted FLUX.2 plate, but its visual change was subtler than direct FLUX.2 comic prompting. Keep it optional and compare before/after at full resolution.

## Review gate

Reject or regenerate when any of these fail:

- exactly two distinct requested characters;
- recognizable face, hair, and stable signature wardrobe for both;
- correct action and separate roles;
- correct setting and camera continuity;
- correct equipment ownership and no shared clothing;
- full-body framing when requested, plausible hands/feet, and grounded shadows;
- expected comic style without unwanted text, signatures, or watermarks.

Preserve the source asset IDs, model revision, workflow ID, prompt, seed, settings, output asset, timing, and human accept/reject decision for every panel.

FLUX.2 Klein 9B is a noncommercial checkpoint. Its license also requires either an output filter or manual review; this provisional Hapa route uses the explicit human review gate above. Do not represent a generated panel as production-cleared merely because the task completed successfully.

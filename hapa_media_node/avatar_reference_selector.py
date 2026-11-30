from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional


DYNAMIC_WORDS = {
    "attack",
    "battle",
    "chase",
    "climb",
    "dance",
    "dive",
    "duel",
    "fight",
    "fly",
    "jump",
    "leap",
    "race",
    "rescue",
    "run",
    "running",
    "sprint",
    "sprinting",
    "surf",
    "swim",
    "training",
}

INTERACTION_WORDS = {
    "argue",
    "build",
    "chess",
    "cook",
    "examine",
    "investigate",
    "map",
    "negotiate",
    "pilot",
    "plan",
    "read",
    "repair",
    "study",
    "talk",
    "teach",
    "whisper",
}

EMOTION_WORDS = {
    "cry",
    "expression",
    "laugh",
    "portrait",
    "react",
    "smile",
    "surprised",
}

INTENT_REQUIREMENT_SCORES = {
    "dynamic_full_body": {
        "fullbody_backgroundless": 68,
        "fullbody_concept_art": 36,
        "kit_poses": 24,
        "backgroundless_two_thirds": 16,
        "character_dossier": 2,
    },
    "interaction": {
        "backgroundless_two_thirds": 54,
        "fullbody_backgroundless": 42,
        "fullbody_concept_art": 34,
        "closeup_backgrounds": 24,
        "closeup_emotions": 18,
        "character_dossier": 12,
        "kit_poses": 10,
    },
    "emotion_closeup": {
        "closeup_emotions": 58,
        "closeup_backgrounds": 44,
        "backgroundless_two_thirds": 34,
        "character_dossier": 20,
        "fullbody_backgroundless": 8,
    },
    "identity": {
        "backgroundless_two_thirds": 52,
        "fullbody_backgroundless": 48,
        "fullbody_concept_art": 36,
        "closeup_backgrounds": 30,
        "closeup_emotions": 26,
        "character_dossier": 18,
        "kit_poses": 8,
    },
}


@dataclass(frozen=True)
class AvatarReferenceCandidate:
    avatar_id: str
    avatar_name: str
    asset_id: str
    asset_name: str
    requirement_id: str
    source_tier: str
    media_uri: str
    path: Path
    width: Optional[int]
    height: Optional[int]
    score: float
    reasons: tuple[str, ...]

    def as_dict(self, *, include_path: bool = False) -> dict[str, Any]:
        value: dict[str, Any] = {
            "avatar_id": self.avatar_id,
            "avatar_name": self.avatar_name,
            "asset_id": self.asset_id,
            "asset_name": self.asset_name,
            "requirement_id": self.requirement_id,
            "source_tier": self.source_tier,
            "media_uri": self.media_uri,
            "width": self.width,
            "height": self.height,
            "score": round(self.score, 2),
            "reasons": list(self.reasons),
        }
        if include_path:
            value["path"] = str(self.path)
        return value


@dataclass(frozen=True)
class AvatarReferenceSelection:
    avatar_id: str
    avatar_name: str
    activity: str
    shot_intent: str
    selected: AvatarReferenceCandidate
    alternatives: tuple[AvatarReferenceCandidate, ...]
    store_path: Path

    def as_dict(self, *, include_paths: bool = False) -> dict[str, Any]:
        return {
            "schema": "hapa.avatar_reference_selection.v1",
            "avatar_id": self.avatar_id,
            "avatar_name": self.avatar_name,
            "activity": self.activity,
            "shot_intent": self.shot_intent,
            "selected": self.selected.as_dict(include_path=include_paths),
            "alternatives": [item.as_dict(include_path=include_paths) for item in self.alternatives],
            "source": {
                "kind": "hapa-avatar-builder-media-kit",
                "store": str(self.store_path) if include_paths else "configured-avatar-store",
            },
            "maturity": "deterministic_metadata_ranking_human_review_recommended",
        }


def infer_shot_intent(activity: str) -> str:
    words = set(re.findall(r"[a-z0-9]+", str(activity).lower()))
    if words & DYNAMIC_WORDS:
        return "dynamic_full_body"
    if words & EMOTION_WORDS:
        return "emotion_closeup"
    if words & INTERACTION_WORDS:
        return "interaction"
    return "identity"


def _safe_path(
    root: Path,
    raw_path: Any,
    additional_media_roots: tuple[Path, ...],
) -> tuple[Optional[Path], Optional[str]]:
    if not raw_path:
        return None, None
    path = Path(str(raw_path)).expanduser().resolve()
    media_roots = ((root / "data" / "media").resolve(), *additional_media_roots)
    source_tier: Optional[str] = None
    for index, media_root in enumerate(media_roots):
        try:
            path.relative_to(media_root)
            source_tier = "canonical" if index == 0 else "registered_fallback"
            break
        except ValueError:
            continue
    if source_tier is None:
        return None, None
    if not path.is_file():
        return None, None
    return path, source_tier


def _visual_subject_metrics(
    path: Path,
) -> tuple[Optional[int], Optional[int], Optional[float], Optional[float]]:
    try:
        from Foundation import NSURL
        import Vision

        handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(
            NSURL.fileURLWithPath_(str(path)), {}
        )
        human_request = Vision.VNDetectHumanRectanglesRequest.alloc().init()
        face_request = Vision.VNDetectFaceRectanglesRequest.alloc().init()
        pose_request = Vision.VNDetectHumanBodyPoseRequest.alloc().init()
        classify_request = Vision.VNClassifyImageRequest.alloc().init()
        ok, _error = handler.performRequests_error_(
            [human_request, face_request, pose_request, classify_request], None
        )
        if not ok:
            return None, None, None, None

        pose_energy: Optional[float] = None
        observations = pose_request.results() or []
        if len(observations) == 1:
            points, _points_error = observations[0].recognizedPointsForJointsGroupName_error_(
                Vision.VNHumanBodyPoseObservationJointsGroupNameAll, None
            )

            def point(name: Any) -> Optional[tuple[float, float]]:
                value = points.get(name)
                if value is None or float(value.confidence()) < 0.25:
                    return None
                location = value.location()
                return float(location.x), float(location.y)

            def angle(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
                first = (a[0] - b[0], a[1] - b[1])
                second = (c[0] - b[0], c[1] - b[1])
                denominator = math.hypot(*first) * math.hypot(*second)
                if denominator <= 0:
                    return 180.0
                cosine = max(-1.0, min(1.0, (first[0] * second[0] + first[1] * second[1]) / denominator))
                return math.degrees(math.acos(cosine))

            elbow_bends: list[float] = []
            for side in ("Left", "Right"):
                shoulder = point(getattr(Vision, f"VNHumanBodyPoseObservationJointName{side}Shoulder"))
                elbow = point(getattr(Vision, f"VNHumanBodyPoseObservationJointName{side}Elbow"))
                wrist = point(getattr(Vision, f"VNHumanBodyPoseObservationJointName{side}Wrist"))
                if shoulder and elbow and wrist:
                    elbow_bends.append(max(0.0, min(1.0, (165.0 - angle(shoulder, elbow, wrist)) / 120.0)))

            left_ankle = point(Vision.VNHumanBodyPoseObservationJointNameLeftAnkle)
            right_ankle = point(Vision.VNHumanBodyPoseObservationJointNameRightAnkle)
            left_hip = point(Vision.VNHumanBodyPoseObservationJointNameLeftHip)
            right_hip = point(Vision.VNHumanBodyPoseObservationJointNameRightHip)
            stance = 0.0
            if left_ankle and right_ankle:
                ankle_span = abs(left_ankle[0] - right_ankle[0])
                hip_span = abs(left_hip[0] - right_hip[0]) if left_hip and right_hip else 0.12
                ratio = ankle_span / max(0.12, hip_span)
                stance = max(0.0, min(1.0, (ratio - 0.45) / 1.8))

            if elbow_bends:
                pose_energy = 0.65 * (sum(elbow_bends) / len(elbow_bends)) + 0.35 * stance
        prop_labels = {"bow", "gun", "rifle", "sword", "tool", "weapon"}
        prop_score = max(
            (
                float(value.confidence())
                for value in (classify_request.results() or [])
                if str(value.identifier()).lower() in prop_labels
            ),
            default=0.0,
        )
        return len(human_request.results() or []), len(face_request.results() or []), pose_energy, prop_score
    except Exception:
        return None, None, None, None


def _find_avatar(payload: dict[str, Any], avatar_ref: str) -> dict[str, Any]:
    target = str(avatar_ref).strip().casefold()
    if not target:
        raise ValueError("avatar reference is required")
    for avatar in payload.get("avatars", []):
        aliases = [avatar.get("id"), avatar.get("primaryName"), *(avatar.get("aliases") or [])]
        if target in {str(value).strip().casefold() for value in aliases if value}:
            return avatar
    raise KeyError(f"unknown Hapa Avatar Builder avatar: {avatar_ref}")


def _iter_candidates(
    root: Path,
    avatar: dict[str, Any],
    shot_intent: str,
    activity: str,
    additional_media_roots: tuple[Path, ...],
    analyze_images: bool,
) -> Iterable[AvatarReferenceCandidate]:
    avatar_id = str(avatar.get("id") or "")
    avatar_name = str(avatar.get("primaryName") or avatar_id)
    requirement_scores = INTENT_REQUIREMENT_SCORES[shot_intent]
    activity_words = set(re.findall(r"[a-z0-9]+", str(activity).lower()))
    prop_free_activity = bool(activity_words & {"chess", "cook", "cooking", "dance", "dancing"})

    for asset in avatar.get("assets", []):
        if str(asset.get("type") or "").lower() != "image":
            continue
        metadata = asset.get("metadata") if isinstance(asset.get("metadata"), dict) else {}
        storage = metadata.get("storage") if isinstance(metadata.get("storage"), dict) else {}
        path, source_tier = _safe_path(root, storage.get("path"), additional_media_roots)
        if path is None:
            continue

        asset_id = str(asset.get("id") or "")
        requirement_id = str(asset.get("requirementId") or metadata.get("sectionRequirementId") or "")
        intelligence = metadata.get("intelligence") if isinstance(metadata.get("intelligence"), dict) else {}
        classifications = (
            intelligence.get("classifications") if isinstance(intelligence.get("classifications"), dict) else {}
        )
        attributes = intelligence.get("attributes") if isinstance(intelligence.get("attributes"), dict) else {}
        ocr = intelligence.get("ocr") if isinstance(intelligence.get("ocr"), dict) else {}
        vision = intelligence.get("vision") if isinstance(intelligence.get("vision"), dict) else {}
        character_read = (
            classifications.get("characterRead")
            if isinstance(classifications.get("characterRead"), dict)
            else {}
        )

        score = 10.0
        reasons: list[str] = ["local original image"]
        if source_tier == "registered_fallback":
            score -= 4
            reasons.append("registered fallback custody penalty")
        section_score = float(requirement_scores.get(requirement_id, -18))
        score += section_score
        reasons.append(f"{requirement_id or 'unclassified'} section {section_score:+.0f}")

        width = metadata.get("width")
        height = metadata.get("height")
        if isinstance(width, int) and isinstance(height, int) and width >= 768 and height >= 768:
            score += 8
            reasons.append("high-resolution source")

        framing = str(character_read.get("framing") or "").lower().replace("-", "_").replace(" ", "_")
        if shot_intent == "dynamic_full_body" and "full" in framing:
            score += 18
            reasons.append("full-body framing match")
        elif shot_intent in {"interaction", "identity"} and any(value in framing for value in ("two", "three", "upper")):
            score += 12
            reasons.append("interaction framing match")
        elif shot_intent == "emotion_closeup" and any(value in framing for value in ("face", "head", "close")):
            score += 18
            reasons.append("close-up framing match")

        activity_values = {
            str(value).lower()
            for value in [
                *(asset.get("tags") or []),
                *(classifications.get("activity") or []),
                *(attributes.get("productionUse") or []),
            ]
        }
        if shot_intent == "dynamic_full_body" and activity_values & {
            "action",
            "movement",
            "motion",
            "combat",
            "dance",
        }:
            score += 16
            reasons.append("activity metadata match")
        if shot_intent == "interaction" and activity_values & {
            "craft",
            "gesture",
            "skills",
            "social",
        }:
            score += 10
            reasons.append("interaction metadata match")

        document_kind = str(classifications.get("documentKind") or "").lower()
        if document_kind == "kit_sheet":
            score -= 34
            reasons.append("kit-sheet collage penalty")
        elif document_kind in {"dossier", "document"}:
            score -= 22
            reasons.append("document layout penalty")

        text_density = str(attributes.get("textDensity") or "").lower()
        text_penalty = {"heavy": -45, "medium": -24, "light": -6}.get(text_density, 0)
        if text_penalty:
            score += text_penalty
            reasons.append(f"{text_density} text penalty")
        line_count = int(ocr.get("lineCount") or 0)
        if line_count > 20:
            score -= 20
            reasons.append("high OCR-line penalty")
        elif line_count > 8:
            score -= 8
            reasons.append("OCR-line penalty")

        description = str(vision.get("description") or "").lower()
        if "multiple" in description or "collage" in description or "sheet" in description:
            score -= 12
            reasons.append("multi-panel description penalty")

        original_name = str(metadata.get("originalFileName") or path.name).lower()
        if "extracted" in original_name or "extracted" in path.name.lower():
            score -= 18
            reasons.append("derived extraction penalty")

        label_confidence = {
            str(value.get("identifier") or "").lower(): float(value.get("confidence") or 0.0)
            for value in (vision.get("labels") or [])
            if isinstance(value, dict)
        }
        front_read = max(label_confidence.get("adult", 0.0), label_confidence.get("people", 0.0))
        if front_read:
            bonus = min(10.0, front_read * 12.0)
            score += bonus
            reasons.append(f"subject-read confidence +{bonus:.1f}")

        if analyze_images:
            human_count, face_count, pose_energy, prop_score = _visual_subject_metrics(path)
            if human_count == 1:
                score += 8
                reasons.append("one detected human")
            elif human_count is not None and human_count > 1:
                score -= 28
                reasons.append("multiple-human crop penalty")
            elif human_count == 0:
                score -= 4
                reasons.append("no full-human detection")
            if face_count == 1:
                score += 10
                reasons.append("one detected face")
            elif face_count is not None and face_count > 1:
                score -= 28
                reasons.append("multiple-face crop penalty")
            elif face_count == 0:
                score -= 8
                reasons.append("no face detection")
            if pose_energy is not None:
                pose_bonus = pose_energy * (40.0 if shot_intent == "dynamic_full_body" else 10.0)
                score += pose_bonus
                reasons.append(f"pose energy +{pose_bonus:.1f}")
            if prop_free_activity and prop_score is not None and prop_score > 0.04:
                prop_penalty = min(34.0, (prop_score - 0.04) * 240.0)
                score -= prop_penalty
                reasons.append(f"activity-prop mismatch -{prop_penalty:.1f}")

        if bool(metadata.get("defaultForSection")):
            score += 3
            reasons.append("section default")

        yield AvatarReferenceCandidate(
            avatar_id=avatar_id,
            avatar_name=avatar_name,
            asset_id=asset_id,
            asset_name=str(asset.get("name") or asset_id),
            requirement_id=requirement_id,
            source_tier=str(source_tier or "unknown"),
            media_uri=str(asset.get("uri") or ""),
            path=path,
            width=width if isinstance(width, int) else None,
            height=height if isinstance(height, int) else None,
            score=score,
            reasons=tuple(reasons),
        )


def select_avatar_reference(
    avatar_builder_root: str | Path,
    avatar_ref: str,
    activity: str,
    *,
    shot_intent: str = "auto",
    limit: int = 3,
    exclude_asset_ids: Optional[Iterable[str]] = None,
    additional_media_roots: Optional[Iterable[str | Path]] = None,
    analyze_images: bool = True,
) -> AvatarReferenceSelection:
    root = Path(avatar_builder_root).expanduser().resolve()
    store_path = (root / "data" / "avatar-store.json").resolve()
    if not store_path.is_file():
        raise FileNotFoundError(f"Avatar Builder store not found under configured root: {store_path}")
    payload = json.loads(store_path.read_text(encoding="utf-8"))
    avatar = _find_avatar(payload, avatar_ref)
    resolved_intent = infer_shot_intent(activity) if shot_intent == "auto" else shot_intent
    if resolved_intent not in INTENT_REQUIREMENT_SCORES:
        raise ValueError(f"unsupported avatar shot intent: {resolved_intent}")

    excluded = {str(value) for value in (exclude_asset_ids or [])}
    fallback_roots = tuple(Path(value).expanduser().resolve() for value in (additional_media_roots or []))
    ranked = [
        item
        for item in _iter_candidates(
            root,
            avatar,
            resolved_intent,
            activity,
            fallback_roots,
            bool(analyze_images),
        )
        if item.asset_id not in excluded
    ]
    ranked.sort(key=lambda item: (-item.score, item.asset_id))
    if not ranked:
        raise ValueError(f"no safe local image references found for avatar: {avatar_ref}")
    keep = max(1, int(limit))
    return AvatarReferenceSelection(
        avatar_id=str(avatar.get("id") or ""),
        avatar_name=str(avatar.get("primaryName") or avatar_ref),
        activity=str(activity),
        shot_intent=resolved_intent,
        selected=ranked[0],
        alternatives=tuple(ranked[1:keep]),
        store_path=store_path,
    )


def build_comic_panel_prompt(
    *,
    avatar_a: AvatarReferenceSelection,
    avatar_b: AvatarReferenceSelection,
    verb: str,
    setting: str,
    avatar_a_description: str = "",
    avatar_b_description: str = "",
    avatar_a_action: str = "",
    avatar_b_action: str = "",
    composition: str = "3:2 landscape panel; both full bodies readable with separate silhouettes",
) -> str:
    def subject(
        selection: AvatarReferenceSelection,
        reference: int,
        position: str,
        description: str,
        action: str,
    ) -> dict:
        return {
            "reference": reference,
            "name": selection.avatar_name,
            "position": position,
            "action": action.strip() or verb,
            "identity": description.strip()
            or "preserve the exact face, hair, skin tone, body proportions, signature wardrobe, and accessories from the assigned reference",
            "wardrobe": "keep the assigned reference's wardrobe distinct from the other character unless the request explicitly changes it",
        }

    value = {
        "task": "Combine image 2 as Avatar A and image 3 as Avatar B into image 1's setting, then render the complete result as one polished comic-book panel.",
        "scene": {
            "setting": setting,
            "action": verb,
            "preserve_from_image_1": "architecture, spatial depth, horizon, camera logic, and environmental identity",
        },
        "subjects": [
            subject(
                avatar_a,
                2,
                "left or narratively leading side",
                avatar_a_description,
                avatar_a_action,
            ),
            subject(
                avatar_b,
                3,
                "right or complementary side",
                avatar_b_description,
                avatar_b_action,
            ),
        ],
        "relationship": "exactly two distinct requested adult fictional characters; both perform the action with independent bodies, faces, wardrobes, and props; no identity or clothing blending",
        "style": {
            "aesthetic": "premium modern American superhero comic book",
            "rendering": "confident black ink contours, expressive recognizable faces, crisp cel-shaded forms, restrained halftone texture, selective painterly gradients, dynamic foreshortening and motion accents, sophisticated published graphic-novel finish",
        },
        "lighting": "readable faces, coherent scene light, rim separation, grounded cast shadows, and believable floor contact",
        "composition": composition,
        "exclusions": "no third person, duplicate body, blended face, shared clothing, unassigned prop, extra limb, floating foot, text, caption, speech balloon, logo, signature, border, or watermark",
    }
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

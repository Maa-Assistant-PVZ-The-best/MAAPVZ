"""Visual anchor-based scene detector operating in FrameSpace."""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import numpy as np

from ios.geometry import (
    AnchorMatchResult,
    CoordSpace,
    LayoutProvider,
    Rect,
    SceneLayout,
    Size,
    TransformContext,
    frame_to_gray,
    load_template_gray,
    match_anchor,
    rect_transform,
    validate_landscape,
)

BASE_SCENE_ORDER: Tuple[str, ...] = (
    "home",
    "map",
    "squad_selection",
    "selection",
    "battle_preview",
    "battle_setup",
    "settlement",  # a victory overlay leaves the battlefield HUD visible underneath
    "battle",
    "supply",
    "restart",
)

OVERLAY_SCENE_ORDER: Tuple[str, ...] = (
    "pause",
    "artifact_popup",
)


@dataclass(frozen=True)
class SceneDetectionReport:
    scores: Dict[str, float]
    hits: Dict[str, int]
    required: Dict[str, int]
    matches: Dict[str, List[AnchorMatchResult]]
    elapsed_ms: float


class SceneDetector:
    """Evaluates SceneLayout visual anchors against FrameSpace screenshots."""

    def __init__(self, provider: LayoutProvider) -> None:
        self.provider = provider
        self._template_cache: Dict[Path, np.ndarray] = {}

    def _get_template(self, path: Path) -> Optional[np.ndarray]:
        if path not in self._template_cache:
            if not path.is_file():
                return None
            self._template_cache[path] = load_template_gray(path)
        return self._template_cache[path]

    def evaluate_layout(
        self,
        gray_frame: np.ndarray,
        layout: SceneLayout,
        frame_size: Size,
        content_rect: Rect,
    ) -> List[AnchorMatchResult]:
        if not layout.anchors:
            return []
        ctx = TransformContext(
            frame_size=frame_size,
            ref_size=layout.ref_size,
            content_rect=content_rect,
            validate_bounds=False,
        )
        results: List[AnchorMatchResult] = []
        for spec in layout.anchors:
            if spec.template_path is None:
                continue
            tpl = self._get_template(spec.template_path)
            if tpl is None:
                continue
            expected_rect = rect_transform(
                spec.rect_ref,
                CoordSpace.FRAME,
                ctx,
                strategy=spec.strategy,
                semantic_name=f"anchor.{layout.scene}.{spec.name}",
            )
            results.append(
                match_anchor(
                    gray_frame,
                    tpl,
                    expected_rect,
                    threshold=spec.threshold,
                    margin=spec.search_margin,
                    name=spec.name,
                )
            )
        return results

    def detect_all(
        self,
        frame: np.ndarray,
        profile_name: str,
        content_rect: Optional[Rect] = None,
        scenes: Optional[Sequence[str]] = None,
        preferred_base: Optional[str] = None,
    ) -> SceneDetectionReport:
        t0 = time.perf_counter()
        fh, fw = frame.shape[:2]
        frame_size = Size(fw, fh)
        validate_landscape(frame_size)
        cr = content_rect or Rect(0.0, 0.0, float(fw), float(fh), CoordSpace.FRAME)
        gray = frame_to_gray(frame)

        target_scenes = list(scenes) if scenes is not None else [*BASE_SCENE_ORDER, *OVERLAY_SCENE_ORDER]
        scores: Dict[str, float] = {}
        hits: Dict[str, int] = {}
        required: Dict[str, int] = {}
        matches: Dict[str, List[AnchorMatchResult]] = {}

        def _eval_scene(scene_name: str) -> Optional[int]:
            layout = self.provider.load_scene_layout(profile_name, scene_name)
            if layout is None or not layout.anchors:
                return None
            res = self.evaluate_layout(gray, layout, frame_size, cr)
            matches[scene_name] = res
            hit_count = sum(1 for r in res if r.hit)
            hits[scene_name] = hit_count
            required[scene_name] = layout.min_required_anchors
            scores[scene_name] = round(max((r.score for r in res), default=0.0), 4)
            return hit_count

        base_matched = False
        # Before reusing battle, check the existing victory-title anchor on THIS same
        # frame. The visible HUD remains technically valid behind a victory overlay.
        # Never perform another USB capture or touch from scene classification.
        if scenes is None and preferred_base == "battle":
            hc = _eval_scene("settlement")
            if hc is not None and hc >= required["settlement"]:
                base_matched = True
        if not base_matched and scenes is None and preferred_base and preferred_base in BASE_SCENE_ORDER:
            hc = _eval_scene(preferred_base)
            if hc is not None and hc >= required[preferred_base]:
                base_matched = True

        for scene_name in target_scenes:
            if scene_name in hits:
                continue
            if base_matched and scene_name in BASE_SCENE_ORDER:
                continue
            _eval_scene(scene_name)

        return SceneDetectionReport(
            scores=scores,
            hits=hits,
            required=required,
            matches=matches,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        )

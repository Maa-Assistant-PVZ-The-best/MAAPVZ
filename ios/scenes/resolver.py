"""Composable scene resolver with layout stability caching and unknown-scene safety gating."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple

import numpy as np
from PIL import Image

from ios.geometry import (
    CoordSpace,
    LayoutProvider,
    LayoutSnapshot,
    Rect,
    Size,
    detect_content_rect,
    validate_landscape,
)
from .detector import BASE_SCENE_ORDER, OVERLAY_SCENE_ORDER, SceneDetector


@dataclass(frozen=True)
class SceneState:
    base_scene: str
    overlays: Tuple[str, ...]
    confidence: float
    scores: Dict[str, float]
    frame_size: Tuple[int, int]
    timestamp: float
    elapsed_ms: float
    is_safe: bool


class SceneResolver:
    """Resolves base scene + composable overlays and manages LayoutSnapshot caching."""

    def __init__(
        self,
        provider: LayoutProvider,
        *,
        min_confidence: float = 0.80,
        hold_seconds: float = 1.5,
        diagnostic_dir: Optional[Path] = None,
        world: Optional[str] = None,
    ) -> None:
        self.provider = provider
        self.detector = SceneDetector(provider)
        self.min_confidence = min_confidence
        self.hold_seconds = hold_seconds
        self.diagnostic_dir = Path(diagnostic_dir) if diagnostic_dir else None
        self.world = world
        self.last_state: Optional[SceneState] = None
        self._last_known_base: Optional[str] = None
        self._last_known_ts: float = 0.0
        self._last_frame_size: Optional[Size] = None
        self._last_content_rect: Optional[Tuple[int, int, int, int]] = None
        self._diag_counter: int = 0
        self._last_diag_ts: float = 0.0
        self._last_diag_reason: Optional[str] = None

    def reset_hold(self) -> None:
        """Clear transient base-scene hold & layout cache across black/loading transitions."""
        self._last_known_base = None
        self._last_known_ts = 0.0
        self.provider.invalidate()

    def save_diagnostic(self, frame: np.ndarray, reason: str) -> Optional[Path]:
        if self.diagnostic_dir is None:
            return None
        self.diagnostic_dir.mkdir(parents=True, exist_ok=True)
        self._diag_counter += 1
        out = self.diagnostic_dir / f"diag_{reason}_{self._diag_counter:03d}.png"
        Image.fromarray(frame[:, :, 2::-1]).save(out)
        return out

    def resolve(
        self,
        frame: np.ndarray,
        *,
        raw_size: Optional[Size] = None,
        forced_scene: Optional[str] = None,
        forced_overlays: Tuple[str, ...] = (),
    ) -> Tuple[SceneState, Optional[LayoutSnapshot]]:
        t0 = time.perf_counter()
        fh, fw = frame.shape[:2]
        frame_size = Size(fw, fh)
        validate_landscape(frame_size)

        cr = detect_content_rect(frame)
        cr_tuple = cr.as_int_tuple()
        if self._last_frame_size != frame_size or self._last_content_rect != cr_tuple:
            self.provider.invalidate()
            self._last_frame_size = frame_size
            self._last_content_rect = cr_tuple

        profile = self.provider.select_profile(frame_size, cr)
        now = time.monotonic()

        if forced_scene:
            state = SceneState(
                base_scene=forced_scene,
                overlays=tuple(sorted(set(forced_overlays))),
                confidence=1.0,
                scores={forced_scene: 1.0},
                frame_size=(fw, fh),
                timestamp=now,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                is_safe=forced_scene != "unknown",
            )
            snap = (
                self.provider.resolve(
                    frame_size,
                    state.base_scene,
                    state.overlays,
                    raw_size=raw_size,
                    content_rect=cr,
                    world=self.world,
                    confidence=1.0,
                )
                if state.is_safe
                else None
            )
            self.last_state = state
            return state, snap

        report = self.detector.detect_all(
            frame,
            profile.name,
            cr,
            preferred_base=self._last_known_base,
        )
        base_scene = "unknown"
        best_conf = 0.0
        for candidate in BASE_SCENE_ORDER:
            if candidate not in report.hits:
                continue
            if report.hits[candidate] >= report.required[candidate]:
                base_scene = candidate
                best_conf = report.scores.get(candidate, 0.0)
                break

        overlays = []
        for ov in OVERLAY_SCENE_ORDER:
            if ov in report.hits and report.hits[ov] >= report.required[ov]:
                overlays.append(ov)
                best_conf = max(best_conf, report.scores.get(ov, 0.0))

        # Hold last known base scene briefly if an overlay is visible OR >=1 anchor still hits (transient occlusion)
        if base_scene == "unknown" and self._last_known_base and (now - self._last_known_ts <= self.hold_seconds):
            partial_hit = report.hits.get(self._last_known_base, 0) >= 1
            if overlays or partial_hit:
                base_scene = self._last_known_base
                best_conf = max(best_conf, report.scores.get(self._last_known_base, 0.0))
        elif base_scene != "unknown":
            self._last_known_base = base_scene
            self._last_known_ts = now

        is_safe = base_scene != "unknown" and (best_conf >= self.min_confidence or bool(overlays))
        state = SceneState(
            base_scene=base_scene,
            overlays=tuple(overlays),
            confidence=best_conf,
            scores=report.scores,
            frame_size=(fw, fh),
            timestamp=now,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            is_safe=is_safe,
        )
        self.last_state = state

        if not is_safe:
            self.provider.invalidate()
            sample = frame[::4, ::4]
            is_white_loading = int(sample.min()) > 235 or (
                float(np.mean(sample > 240)) > 0.85 and float(np.std(sample)) < 35.0
            )
            if is_white_loading:
                logging.debug("[SceneResolver] 检测到白底加载过渡画面，已暂停固定坐标")
                return state, None
            reason = f"unknown_{fw}x{fh}"
            should_save = (
                reason != self._last_diag_reason
                or self._diag_counter < 3
                or (now - self._last_diag_ts) >= 10.0
            )
            diag = self.save_diagnostic(frame, reason) if should_save else None
            if diag is not None:
                self._last_diag_ts = now
                self._last_diag_reason = reason
                logging.warning(
                    "[SceneResolver] 未知或低置信度场景 (%s, conf=%.3f)，已禁止固定坐标点击，诊断图=%s",
                    base_scene,
                    best_conf,
                    diag,
                )
            else:
                logging.debug(
                    "[SceneResolver] 未知或低置信度场景 (%s, conf=%.3f)，已禁止固定坐标点击",
                    base_scene,
                    best_conf,
                )
            return state, None

        snap = self.provider.resolve(
            frame_size,
            state.base_scene,
            state.overlays,
            raw_size=raw_size,
            content_rect=cr,
            world=self.world,
            confidence=state.confidence,
        )
        return state, snap

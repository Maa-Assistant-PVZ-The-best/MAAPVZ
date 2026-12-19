"""LayoutProvider and CoordinateProvider: profile selection, snapshot caching, and runtime coord export."""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .grid import BoardGrid
from .layout import LayoutSnapshot, ProfileSpec, SceneLayout
from .spaces import (
    AnchorStrategy,
    CoordSpace,
    InvalidLayoutError,
    Point,
    Rect,
    Size,
    TransformTrace,
    VerificationStatus,
    validate_landscape,
)
from .transform import TransformContext, point_transform, rect_transform

DEFAULT_PROFILES_DIR = Path(__file__).resolve().parent.parent / "profiles"


class LayoutProvider:
    """Resolves SceneLayouts into FrameSpace LayoutSnapshots with caching & invalidation."""

    def __init__(self, profiles_dir: Optional[Path] = None) -> None:
        self.profiles_dir = Path(profiles_dir) if profiles_dir else DEFAULT_PROFILES_DIR
        self.reference_meta: Dict[str, Any] = {}
        self.profiles: Dict[str, ProfileSpec] = {}
        self._scene_cache: Dict[Tuple[str, str], SceneLayout] = {}
        self._world_cache: Dict[str, Dict[str, Any]] = {}
        self._snapshot: Optional[LayoutSnapshot] = None
        self._snapshot_key: Optional[Tuple[Any, ...]] = None
        self._revision: int = 0
        self._load_reference()

    def _load_reference(self) -> None:
        ref_path = self.profiles_dir / "reference.json"
        if ref_path.is_file():
            data = json.loads(ref_path.read_text(encoding="utf-8"))
            self.reference_meta = data
            for pname, pval in (data.get("profiles") or {}).items():
                self.profiles[pname] = ProfileSpec.from_dict(pname, pval)
        if not self.profiles:
            self.profiles = {
                "phone-wide": ProfileSpec("phone-wide", Size(1558, 720), (1.95, 3.0)),
                "phone-classic": ProfileSpec("phone-classic", Size(1280, 720), (1.68, 1.95)),
                "tablet-mini": ProfileSpec("tablet-mini", Size(1100, 720), (1.49, 1.68)),
                "tablet-wide": ProfileSpec("tablet-wide", Size(1040, 720), (1.39, 1.49)),
                "tablet-classic": ProfileSpec("tablet-classic", Size(960, 720), (1.0, 1.39)),
            }

    def select_profile(self, frame_size: Size, content_rect: Optional[Rect] = None) -> ProfileSpec:
        """Select best matching layout family purely by active aspect ratio (not device model)."""
        validate_landscape(frame_size)
        if content_rect is not None and content_rect.w > 0 and content_rect.h > 0:
            aspect = content_rect.w / content_rect.h
        else:
            aspect = frame_size.aspect

        for spec in self.profiles.values():
            lo, hi = spec.aspect_range
            if lo <= aspect < hi:
                return spec

        # Nearest reference aspect fallback for unknown/foldable aspect ratios
        return min(
            self.profiles.values(),
            key=lambda s: abs(s.reference_size.aspect - aspect),
        )

    def load_scene_layout(self, profile_name: str, scene: str) -> Optional[SceneLayout]:
        key = (profile_name, scene)
        if key in self._scene_cache:
            return self._scene_cache[key]
        scene_path = self.profiles_dir / profile_name / "scenes" / f"{scene}.json"
        if not scene_path.is_file():
            # Fallback to phone-wide reference layout if target profile lacks scene file
            fallback_path = self.profiles_dir / "phone-wide" / "scenes" / f"{scene}.json"
            if fallback_path.is_file() and profile_name != "phone-wide":
                layout = SceneLayout.from_json_file(fallback_path, self.profiles_dir / "phone-wide")
                layout.status = VerificationStatus.SIMULATED
                self._scene_cache[key] = layout
                return layout
            return None
        layout = SceneLayout.from_json_file(scene_path, self.profiles_dir / profile_name)
        self._scene_cache[key] = layout
        return layout

    def _load_world_override(self, world: Optional[str]) -> Dict[str, Any]:
        if not world:
            return {}
        if world in self._world_cache:
            return self._world_cache[world]
        worlds_dir = self.profiles_dir / "worlds"
        if worlds_dir.is_dir():
            for p in worlds_dir.glob("*.json"):
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if data.get("world") == world or p.stem == world:
                    self._world_cache[world] = data
                    return data
        self._world_cache[world] = {}
        return {}

    def invalidate(self) -> None:
        self._snapshot = None
        self._snapshot_key = None

    def resolve(
        self,
        frame_size: Size,
        base_scene: str,
        overlays: Iterable[str] = (),
        *,
        raw_size: Optional[Size] = None,
        content_rect: Optional[Rect] = None,
        world: Optional[str] = None,
        confidence: float = 1.0,
        detections: Optional[Dict[str, Rect]] = None,
        profile_override: Optional[str] = None,
        force: bool = False,
    ) -> LayoutSnapshot:
        validate_landscape(frame_size)
        ov_tuple = tuple(sorted(set(overlays)))
        cr = content_rect or Rect(0.0, 0.0, float(frame_size.w), float(frame_size.h), CoordSpace.FRAME)
        cr_key = cr.as_int_tuple()

        if profile_override and profile_override in self.profiles:
            profile = self.profiles[profile_override]
        else:
            profile = self.select_profile(frame_size, cr)

        cache_key = (
            frame_size.w,
            frame_size.h,
            cr_key,
            profile.name,
            base_scene,
            ov_tuple,
            world or "",
        )
        if not force and self._snapshot is not None and self._snapshot_key == cache_key and not detections:
            return self._snapshot

        base_layout = self.load_scene_layout(profile.name, base_scene)
        ref_size = base_layout.ref_size if base_layout else profile.reference_size

        traces: List[TransformTrace] = []
        ctx = TransformContext(
            frame_size=frame_size,
            ref_size=ref_size,
            raw_size=raw_size,
            content_rect=cr,
            detections=dict(detections or {}),
            trace_log=traces,
            validate_bounds=False,
        )

        panels_frame: Dict[str, Rect] = {}
        coords_frame: Dict[str, Point] = {}
        safe_rects_frame: Dict[str, Rect] = {}
        rois_frame: Dict[str, Rect] = {}
        grid_frame: Optional[BoardGrid] = None
        guard_roi_map: Dict[str, List[int]] = {}

        layers: List[SceneLayout] = []
        if base_layout is not None:
            layers.append(base_layout)
        for ov_name in ov_tuple:
            ov_layout = self.load_scene_layout(profile.name, ov_name)
            if ov_layout is not None:
                layers.append(ov_layout)

        # Resolve panels first so LOCAL strategies can reference them
        for layer in layers:
            layer_ctx = TransformContext(
                frame_size=frame_size,
                ref_size=layer.ref_size,
                raw_size=raw_size,
                content_rect=cr,
                panels=panels_frame,
                detections=dict(detections or {}),
                trace_log=traces,
                validate_bounds=False,
            )
            for pname, pdef in layer.panels.items():
                panels_frame[pname] = rect_transform(
                    pdef.ref_rect,
                    CoordSpace.FRAME,
                    layer_ctx,
                    strategy=pdef.strategy,
                    semantic_name=f"panel.{pname}",
                )

        # Resolve grid (with optional world override)
        world_ov = self._load_world_override(world)
        for layer in layers:
            if layer.grid is not None:
                layer_grid = layer.grid
                if world_ov.get("grid_cell_overrides"):
                    merged_ov = dict(layer_grid.cell_overrides)
                    for k, v in world_ov["grid_cell_overrides"].items():
                        merged_ov[k] = (float(v[0]), float(v[1]))
                    layer_grid = BoardGrid(
                        space=layer_grid.space,
                        mode=layer_grid.mode,
                        corners=dict(layer_grid.corners),
                        control_points=list(layer_grid.control_points),
                        explicit_cells=dict(layer_grid.explicit_cells),
                        cell_overrides=merged_ov,
                        strategy=layer_grid.strategy,
                    )
                layer_ctx = TransformContext(
                    frame_size=frame_size,
                    ref_size=layer.ref_size,
                    raw_size=raw_size,
                    content_rect=cr,
                    panels=panels_frame,
                    trace_log=traces,
                    validate_bounds=False,
                )
                grid_frame = layer_grid.transform_to_frame(layer_ctx)

        if grid_frame is not None:
            for cell_key, pt in grid_frame.all_cells().items():
                coords_frame[cell_key] = pt

        # Resolve semantic points & ROIs across layers (overlays override base)
        for layer in layers:
            layer_ctx = TransformContext(
                frame_size=frame_size,
                ref_size=layer.ref_size,
                raw_size=raw_size,
                content_rect=cr,
                panels=panels_frame,
                grid=grid_frame,
                detections=dict(detections or {}),
                trace_log=traces,
                validate_bounds=False,
            )
            for sname, sdef in layer.points.items():
                if sdef.ref_point is None and sdef.strategy not in (AnchorStrategy.GRID, AnchorStrategy.DETECTED):
                    continue
                if sdef.status == VerificationStatus.UNVERIFIED and sdef.ref_point is None:
                    continue
                src_pt = sdef.ref_point or Point(0.0, 0.0, CoordSpace.REFERENCE)
                resolved = point_transform(
                    src_pt,
                    CoordSpace.FRAME,
                    layer_ctx,
                    strategy=sdef.strategy,
                    panel=sdef.panel,
                    cell=sdef.cell,
                    detection_key=sname if sdef.strategy == AnchorStrategy.DETECTED else None,
                    semantic_name=sname,
                )
                # Clamp slightly if rounding lands right on boundary, else verify within frame
                if 0 <= resolved.x < frame_size.w and 0 <= resolved.y < frame_size.h:
                    coords_frame[sname] = resolved
                    for alias in sdef.aliases:
                        coords_frame[alias] = resolved
                if sdef.safe_rect_ref is not None:
                    safe_rects_frame[sname] = rect_transform(
                        sdef.safe_rect_ref,
                        CoordSpace.FRAME,
                        layer_ctx,
                        strategy=sdef.strategy,
                        panel=sdef.panel,
                        semantic_name=f"{sname}.safe",
                    )

            for rname, rdef in layer.rois.items():
                if rdef.ref_rect is None:
                    continue
                resolved_roi = rect_transform(
                    rdef.ref_rect,
                    CoordSpace.FRAME,
                    layer_ctx,
                    strategy=rdef.strategy,
                    panel=rdef.panel,
                    semantic_name=f"roi.{rname}",
                )
                rois_frame[rname] = resolved_roi

            for android_box, roi_name in layer.guard_roi_map.items():
                if roi_name in rois_frame:
                    guard_roi_map[android_box] = list(rois_frame[roi_name].as_int_tuple())

        # 未真机测试. The two camera choices in Plant_planting_Initialize_Grid_General_Swipe
        # are at (-44,-102) and (+43,-102) relative to the artifact button.
        # Use the measured iOS artifact popup rise (97 at 720p) as the scale.
        # Never replace a device-specific point supplied by a scene profile.
        artifact = coords_frame.get("神器_初始化_神器位置")
        middle = coords_frame.get("神器_初始化_葫芦中体型")
        if artifact and middle:
            ax, ay = artifact.as_int_tuple()
            unit = (artifact.y - middle.y) / 97
            for key, dx in (("神器_初始化_相机复制", -44), ("神器_初始化_相机粘贴", 43)):
                pt = Point(ax + dx * unit, ay - 102 * unit, CoordSpace.FRAME)
                if unit > 0 and 0 <= pt.x < frame_size.w and 0 <= pt.y < frame_size.h:
                    coords_frame.setdefault(key, pt)

        # Determine effective verification status
        if base_layout is None:
            eff_status = VerificationStatus.UNVERIFIED
        elif frame_size == profile.reference_size and base_layout.status in (
            VerificationStatus.VERIFIED_LIVE,
            VerificationStatus.VERIFIED_OFFLINE,
        ):
            eff_status = base_layout.status
        elif profile.status == VerificationStatus.UNVERIFIED or base_layout.status == VerificationStatus.UNVERIFIED:
            eff_status = VerificationStatus.SIMULATED
        else:
            eff_status = VerificationStatus.SIMULATED

        self._revision += 1
        snap = LayoutSnapshot(
            frame_size=frame_size,
            raw_size=raw_size,
            profile_name=profile.name,
            ref_size=ref_size,
            base_scene=base_scene,
            overlays=ov_tuple,
            world=world,
            status=eff_status,
            confidence=confidence,
            revision=self._revision,
            created_at=time.monotonic(),
            content_rect=cr,
            panels_frame=panels_frame,
            coords_frame=coords_frame,
            safe_rects_frame=safe_rects_frame,
            rois_frame=rois_frame,
            grid_frame=grid_frame,
            guard_roi_map=guard_roi_map,
            traces=tuple(traces),
        )
        self._snapshot = snap
        self._snapshot_key = cache_key
        return snap


class CoordinateProvider:
    """Exports FrameSpace coordinates compatible with BatchSwipe and jobset/dsl.py."""

    @staticmethod
    def resolve_coords(snapshot: LayoutSnapshot) -> Dict[str, List[int]]:
        out: Dict[str, List[int]] = {}
        for key, pt in snapshot.coords_frame.items():
            x, y = pt.as_int_tuple()
            out[key] = [x, y]
        return out

    @staticmethod
    def resolve_rois(snapshot: LayoutSnapshot) -> Dict[str, List[int]]:
        return {k: list(v.as_int_tuple()) for k, v in snapshot.rois_frame.items()}

    @classmethod
    def build_runtime_payload(cls, snapshot: LayoutSnapshot, *, layout_safe: bool = True) -> Dict[str, Any]:
        return {
            "platform": "ios",
            "layout_safe": bool(layout_safe),
            "profile": snapshot.profile_name,
            "status": snapshot.status.value,
            "revision": snapshot.revision,
            "frame_size": snapshot.frame_size.to_list(),
            "content_rect": snapshot.content_rect.as_int_tuple(),
            "reference_size": snapshot.ref_size.to_list(),
            "scene": snapshot.base_scene,
            "overlays": list(snapshot.overlays),
            "world": snapshot.world,
            "coords": cls.resolve_coords(snapshot),
            "rois": cls.resolve_rois(snapshot),
            "guard_roi_map": dict(snapshot.guard_roi_map),
        }

    @classmethod
    def _atomic_write_json(cls, path: Path, payload: Dict[str, Any]) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".ios_coords_", suffix=".tmp", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp_name, path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
        return path

    @classmethod
    def write_runtime_config(cls, path: Path, snapshot: LayoutSnapshot, *, layout_safe: bool = True) -> Path:
        return cls._atomic_write_json(path, cls.build_runtime_payload(snapshot, layout_safe=layout_safe))

    @classmethod
    def write_unsafe_runtime_config(cls, path: Path, reason: str, frame_size: Size,
                                    *, content_rect: Optional[Rect] = None, world: Optional[str] = None) -> Path:
        payload = {
            "platform": "ios",
            "layout_safe": False,
            "reason": reason,
            "frame_size": frame_size.to_list(),
            "content_rect": content_rect.as_int_tuple() if content_rect is not None else None,
            "world": world,
            "coords": {},
            "rois": {},
            "guard_roi_map": {},
        }
        return cls._atomic_write_json(path, payload)

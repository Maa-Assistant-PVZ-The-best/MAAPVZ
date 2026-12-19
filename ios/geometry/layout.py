"""Scene layout, profile specification, and resolved LayoutSnapshot models."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .anchors import AnchorSpec
from .grid import BoardGrid
from .spaces import (
    AnchorStrategy,
    CoordSpace,
    InvalidLayoutError,
    Point,
    Rect,
    Size,
    TransformTrace,
    VerificationStatus,
)


@dataclass(frozen=True)
class ProfileSpec:
    name: str
    reference_size: Size
    aspect_range: Tuple[float, float]
    status: VerificationStatus = VerificationStatus.UNVERIFIED
    device_examples: Tuple[str, ...] = ()
    description: str = ""

    @classmethod
    def from_dict(cls, name: str, data: Dict[str, Any]) -> "ProfileSpec":
        ref = data.get("reference_size") or [1558, 720]
        ar = data.get("aspect_range") or [0.0, 99.0]
        return cls(
            name=name,
            reference_size=Size(int(ref[0]), int(ref[1])),
            aspect_range=(float(ar[0]), float(ar[1])),
            status=VerificationStatus(str(data.get("status", "unverified"))),
            device_examples=tuple(data.get("device_examples") or ()),
            description=str(data.get("description", "")),
        )


@dataclass(frozen=True)
class SemanticPointDef:
    name: str
    ref_point: Optional[Point]
    strategy: AnchorStrategy = AnchorStrategy.RELATIVE
    safe_rect_ref: Optional[Rect] = None
    drag_start_ref: Optional[Point] = None
    panel: Optional[str] = None
    cell: Optional[Tuple[int, int]] = None
    aliases: Tuple[str, ...] = ()
    status: VerificationStatus = VerificationStatus.UNVERIFIED
    notes: str = ""


@dataclass(frozen=True)
class RoiDef:
    name: str
    ref_rect: Optional[Rect]
    strategy: AnchorStrategy = AnchorStrategy.RELATIVE
    panel: Optional[str] = None
    status: VerificationStatus = VerificationStatus.UNVERIFIED
    notes: str = ""


@dataclass(frozen=True)
class PanelDef:
    name: str
    ref_rect: Rect
    strategy: AnchorStrategy = AnchorStrategy.CENTER
    status: VerificationStatus = VerificationStatus.UNVERIFIED


@dataclass
class SceneLayout:
    scene: str
    profile: str
    ref_size: Size
    status: VerificationStatus = VerificationStatus.UNVERIFIED
    is_overlay: bool = False
    points: Dict[str, SemanticPointDef] = field(default_factory=dict)
    rois: Dict[str, RoiDef] = field(default_factory=dict)
    panels: Dict[str, PanelDef] = field(default_factory=dict)
    anchors: List[AnchorSpec] = field(default_factory=list)
    grid: Optional[BoardGrid] = None
    min_required_anchors: int = 1
    guard_roi_map: Dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_json_file(cls, path: Path, profile_dir: Path) -> "SceneLayout":
        data = json.loads(path.read_text(encoding="utf-8"))
        ref = data.get("reference_size") or [1558, 720]
        if len(ref) != 2 or int(ref[0]) <= 0 or int(ref[1]) <= 0:
            raise InvalidLayoutError(f"Invalid reference_size in {path}: {ref}")
        ref_size = Size(int(ref[0]), int(ref[1]))
        scene = str(data.get("scene") or path.stem)
        profile = str(data.get("profile") or profile_dir.name)
        status = VerificationStatus(str(data.get("status", "unverified")))
        is_overlay = bool(data.get("is_overlay", False))

        panels: Dict[str, PanelDef] = {}
        for pname, pval in (data.get("panels") or {}).items():
            rr = pval["ref_rect"]
            panels[pname] = PanelDef(
                name=pname,
                ref_rect=Rect(float(rr[0]), float(rr[1]), float(rr[2]), float(rr[3]), CoordSpace.REFERENCE),
                strategy=AnchorStrategy(str(pval.get("strategy", "center"))),
                status=VerificationStatus(str(pval.get("status", "unverified"))),
            )

        points: Dict[str, SemanticPointDef] = {}
        for sname, sval in (data.get("points") or {}).items():
            rp = sval.get("ref_point")
            pt = (
                Point(float(rp[0]), float(rp[1]), CoordSpace.REFERENCE)
                if isinstance(rp, (list, tuple)) and len(rp) >= 2
                else None
            )
            sr = sval.get("safe_rect")
            safe_rect = (
                Rect(float(sr[0]), float(sr[1]), float(sr[2]), float(sr[3]), CoordSpace.REFERENCE)
                if isinstance(sr, (list, tuple)) and len(sr) >= 4
                else None
            )
            ds = sval.get("drag_start")
            drag_start = (
                Point(float(ds[0]), float(ds[1]), CoordSpace.REFERENCE)
                if isinstance(ds, (list, tuple)) and len(ds) >= 2
                else None
            )
            cell_raw = sval.get("cell")
            cell = (int(cell_raw[0]), int(cell_raw[1])) if isinstance(cell_raw, (list, tuple)) and len(cell_raw) >= 2 else None
            points[sname] = SemanticPointDef(
                name=sname,
                ref_point=pt,
                strategy=AnchorStrategy(str(sval.get("strategy", "relative"))),
                safe_rect_ref=safe_rect,
                drag_start_ref=drag_start,
                panel=sval.get("panel"),
                cell=cell,
                aliases=tuple(sval.get("aliases") or ()),
                status=VerificationStatus(str(sval.get("status", "unverified"))),
                notes=str(sval.get("notes", "")),
            )

        rois: Dict[str, RoiDef] = {}
        for rname, rval in (data.get("rois") or {}).items():
            rr = rval.get("ref_rect")
            rect = (
                Rect(float(rr[0]), float(rr[1]), float(rr[2]), float(rr[3]), CoordSpace.REFERENCE)
                if isinstance(rr, (list, tuple)) and len(rr) >= 4
                else None
            )
            rois[rname] = RoiDef(
                name=rname,
                ref_rect=rect,
                strategy=AnchorStrategy(str(rval.get("strategy", "relative"))),
                panel=rval.get("panel"),
                status=VerificationStatus(str(rval.get("status", "unverified"))),
                notes=str(rval.get("notes", "")),
            )

        anchors: List[AnchorSpec] = []
        for aval in data.get("anchors") or []:
            rr = aval["ref_rect"]
            tpath = (profile_dir / aval["template"]) if aval.get("template") else None
            anchors.append(
                AnchorSpec(
                    name=str(aval["name"]),
                    template_path=tpath,
                    rect_ref=Rect(float(rr[0]), float(rr[1]), float(rr[2]), float(rr[3]), CoordSpace.REFERENCE),
                    strategy=AnchorStrategy(str(aval.get("strategy", "relative"))),
                    threshold=float(aval.get("threshold", 0.85)),
                    search_margin=int(aval.get("search_margin", 8)),
                    required=bool(aval.get("required", True)),
                )
            )

        grid = (
            BoardGrid.from_dict(data["grid"], space=CoordSpace.REFERENCE)
            if isinstance(data.get("grid"), dict)
            else None
        )

        return cls(
            scene=scene,
            profile=profile,
            ref_size=ref_size,
            status=status,
            is_overlay=is_overlay,
            points=points,
            rois=rois,
            panels=panels,
            anchors=anchors,
            grid=grid,
            min_required_anchors=int(data.get("min_required_anchors", 1)),
            guard_roi_map=dict(data.get("guard_roi_map") or {}),
        )


@dataclass(frozen=True)
class LayoutSnapshot:
    frame_size: Size
    raw_size: Optional[Size]
    profile_name: str
    ref_size: Size
    base_scene: str
    overlays: Tuple[str, ...]
    world: Optional[str]
    status: VerificationStatus
    confidence: float
    revision: int
    created_at: float
    content_rect: Rect
    panels_frame: Dict[str, Rect]
    coords_frame: Dict[str, Point]
    safe_rects_frame: Dict[str, Rect]
    rois_frame: Dict[str, Rect]
    grid_frame: Optional[BoardGrid]
    guard_roi_map: Dict[str, List[int]]
    traces: Tuple[TransformTrace, ...]

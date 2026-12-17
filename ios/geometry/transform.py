"""Unified coordinate transformations across RawSpace, FrameSpace, ReferenceSpace, and SemanticSpace."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple, Union

from .grid import BoardGrid
from .spaces import (
    AnchorStrategy,
    CoordSpace,
    InvalidLayoutError,
    Point,
    Rect,
    Size,
    TransformTrace,
    validate_landscape,
    validate_point_bounds,
    validate_rect_bounds,
)


@dataclass
class TransformContext:
    frame_size: Size
    ref_size: Size
    raw_size: Optional[Size] = None
    content_rect: Optional[Rect] = None
    panels: Dict[str, Rect] = field(default_factory=dict)
    grid: Optional[BoardGrid] = None
    detections: Dict[str, Rect] = field(default_factory=dict)
    trace_log: Optional[List[TransformTrace]] = None
    trace_callback: Optional[Callable[[TransformTrace], None]] = None
    validate_bounds: bool = True

    def __post_init__(self) -> None:
        validate_landscape(self.frame_size)
        validate_landscape(self.ref_size)
        if self.raw_size is not None:
            validate_landscape(self.raw_size)
        if self.content_rect is None:
            self.content_rect = Rect(
                0.0,
                0.0,
                float(self.frame_size.w),
                float(self.frame_size.h),
                CoordSpace.FRAME,
            )
        elif self.content_rect.space != CoordSpace.FRAME:
            raise InvalidLayoutError("content_rect must be in FrameSpace")

    def active_rect(self) -> Rect:
        assert self.content_rect is not None
        return self.content_rect

    def record(self, trace: TransformTrace) -> None:
        if self.trace_log is not None:
            self.trace_log.append(trace)
        if self.trace_callback is not None:
            self.trace_callback(trace)


def _ref_to_frame_xy(
    x: float,
    y: float,
    ctx: TransformContext,
    strategy: AnchorStrategy,
    panel: Optional[str] = None,
) -> Tuple[float, float]:
    cr = ctx.active_rect()
    cx, cy, cw, ch = cr.x, cr.y, cr.w, cr.h
    rw, rh = float(ctx.ref_size.w), float(ctx.ref_size.h)
    sy = ch / rh

    if strategy == AnchorStrategy.RELATIVE:
        return cx + (x / rw) * cw, cy + (y / rh) * ch
    if strategy == AnchorStrategy.LEFT:
        return cx + x * sy, cy + y * sy
    if strategy == AnchorStrategy.RIGHT:
        return cx + cw - (rw - x) * sy, cy + y * sy
    if strategy == AnchorStrategy.TOP:
        return cx + cw / 2.0 + (x - rw / 2.0) * sy, cy + y * sy
    if strategy == AnchorStrategy.BOTTOM:
        return cx + cw / 2.0 + (x - rw / 2.0) * sy, cy + ch - (rh - y) * sy
    if strategy == AnchorStrategy.CENTER:
        return cx + cw / 2.0 + (x - rw / 2.0) * sy, cy + ch / 2.0 + (y - rh / 2.0) * sy
    if strategy == AnchorStrategy.LOCAL:
        if not panel or panel not in ctx.panels:
            raise InvalidLayoutError(f"LOCAL strategy requires resolved panel '{panel}'")
        pr = ctx.panels[panel]
        if pr.space != CoordSpace.FRAME:
            raise InvalidLayoutError(f"Panel '{panel}' must be in FrameSpace")
        return pr.x + x * pr.w, pr.y + y * pr.h
    raise InvalidLayoutError(f"Strategy {strategy.value} does not support direct ref->frame xy")


def _frame_to_ref_xy(
    fx: float,
    fy: float,
    ctx: TransformContext,
    strategy: AnchorStrategy,
    panel: Optional[str] = None,
) -> Tuple[float, float]:
    cr = ctx.active_rect()
    cx, cy, cw, ch = cr.x, cr.y, cr.w, cr.h
    rw, rh = float(ctx.ref_size.w), float(ctx.ref_size.h)
    sy = ch / rh

    if strategy == AnchorStrategy.RELATIVE:
        return ((fx - cx) / cw) * rw, ((fy - cy) / ch) * rh
    if strategy == AnchorStrategy.LEFT:
        return (fx - cx) / sy, (fy - cy) / sy
    if strategy == AnchorStrategy.RIGHT:
        return rw - (cx + cw - fx) / sy, (fy - cy) / sy
    if strategy == AnchorStrategy.TOP:
        return rw / 2.0 + (fx - (cx + cw / 2.0)) / sy, (fy - cy) / sy
    if strategy == AnchorStrategy.BOTTOM:
        return rw / 2.0 + (fx - (cx + cw / 2.0)) / sy, rh - (cy + ch - fy) / sy
    if strategy == AnchorStrategy.CENTER:
        return (
            rw / 2.0 + (fx - (cx + cw / 2.0)) / sy,
            rh / 2.0 + (fy - (cy + ch / 2.0)) / sy,
        )
    if strategy == AnchorStrategy.LOCAL:
        if not panel or panel not in ctx.panels:
            raise InvalidLayoutError(f"LOCAL strategy requires resolved panel '{panel}'")
        pr = ctx.panels[panel]
        if pr.w <= 0 or pr.h <= 0:
            raise InvalidLayoutError(f"Panel '{panel}' has non-positive size")
        return (fx - pr.x) / pr.w, (fy - pr.y) / pr.h
    raise InvalidLayoutError(f"Strategy {strategy.value} is not invertible")


def _frame_to_raw_xy(fx: float, fy: float, ctx: TransformContext) -> Tuple[float, float]:
    if ctx.raw_size is None:
        raise InvalidLayoutError("raw_size is required for RawSpace transform")
    sx = ctx.raw_size.w / float(ctx.frame_size.w)
    sy = ctx.raw_size.h / float(ctx.frame_size.h)
    return fx * sx, fy * sy


def _raw_to_frame_xy(rx: float, ry: float, ctx: TransformContext) -> Tuple[float, float]:
    if ctx.raw_size is None:
        raise InvalidLayoutError("raw_size is required for RawSpace transform")
    sx = float(ctx.frame_size.w) / ctx.raw_size.w
    sy = float(ctx.frame_size.h) / ctx.raw_size.h
    return rx * sx, ry * sy


def point_transform(
    point: Point,
    target_space: CoordSpace,
    ctx: TransformContext,
    strategy: AnchorStrategy = AnchorStrategy.RELATIVE,
    *,
    panel: Optional[str] = None,
    cell: Optional[Tuple[int, int]] = None,
    detection_key: Optional[str] = None,
    offset: Tuple[float, float] = (0.0, 0.0),
    semantic_name: str = "",
) -> Point:
    """Transform a Point into target_space using the configured strategy."""
    if point.space == target_space and strategy not in (AnchorStrategy.GRID, AnchorStrategy.DETECTED):
        out = point
    elif strategy == AnchorStrategy.GRID:
        if ctx.grid is None or cell is None:
            raise InvalidLayoutError("GRID strategy requires ctx.grid and cell=(col, row)")
        frame_pt = ctx.grid.cell_center(cell[0], cell[1])
        if frame_pt.space != CoordSpace.FRAME:
            frame_pt = point_transform(
                frame_pt,
                CoordSpace.FRAME,
                ctx,
                strategy=ctx.grid.strategy,
                semantic_name=semantic_name,
            )
        if target_space == CoordSpace.FRAME:
            out = frame_pt
        elif target_space == CoordSpace.RAW:
            rx, ry = _frame_to_raw_xy(frame_pt.x, frame_pt.y, ctx)
            out = Point(rx, ry, CoordSpace.RAW)
        elif target_space == CoordSpace.REFERENCE:
            rx, ry = _frame_to_ref_xy(frame_pt.x, frame_pt.y, ctx, ctx.grid.strategy)
            out = Point(rx, ry, CoordSpace.REFERENCE)
        else:
            raise InvalidLayoutError(f"Unsupported target space {target_space}")
    elif strategy == AnchorStrategy.DETECTED:
        if not detection_key or detection_key not in ctx.detections:
            raise InvalidLayoutError(f"DETECTED strategy missing detection '{detection_key}'")
        det = ctx.detections[detection_key]
        if det.space != CoordSpace.FRAME:
            raise InvalidLayoutError("Detection rect must already be in FrameSpace")
        sy = ctx.active_rect().h / float(ctx.ref_size.h)
        c = det.center()
        frame_pt = Point(c.x + offset[0] * sy, c.y + offset[1] * sy, CoordSpace.FRAME)
        if target_space == CoordSpace.FRAME:
            out = frame_pt
        elif target_space == CoordSpace.RAW:
            rx, ry = _frame_to_raw_xy(frame_pt.x, frame_pt.y, ctx)
            out = Point(rx, ry, CoordSpace.RAW)
        elif target_space == CoordSpace.REFERENCE:
            rx, ry = _frame_to_ref_xy(frame_pt.x, frame_pt.y, ctx, AnchorStrategy.RELATIVE)
            out = Point(rx, ry, CoordSpace.REFERENCE)
        else:
            raise InvalidLayoutError(f"Unsupported target space {target_space}")
    else:
        # Convert source -> FrameSpace first
        if point.space == CoordSpace.FRAME:
            fx, fy = point.x, point.y
        elif point.space == CoordSpace.RAW:
            fx, fy = _raw_to_frame_xy(point.x, point.y, ctx)
        elif point.space == CoordSpace.REFERENCE:
            fx, fy = _ref_to_frame_xy(point.x, point.y, ctx, strategy, panel=panel)
        else:
            raise InvalidLayoutError(f"Unsupported source space: {point.space}")

        # Convert FrameSpace -> target_space
        if target_space == CoordSpace.FRAME:
            out = Point(fx, fy, CoordSpace.FRAME)
        elif target_space == CoordSpace.RAW:
            rx, ry = _frame_to_raw_xy(fx, fy, ctx)
            out = Point(rx, ry, CoordSpace.RAW)
        elif target_space == CoordSpace.REFERENCE:
            rx, ry = _frame_to_ref_xy(fx, fy, ctx, strategy, panel=panel)
            out = Point(rx, ry, CoordSpace.REFERENCE)
        else:
            raise InvalidLayoutError(f"Unsupported target space: {target_space}")

    if ctx.validate_bounds:
        if out.space == CoordSpace.FRAME:
            validate_point_bounds(out, ctx.frame_size)
        elif out.space == CoordSpace.RAW and ctx.raw_size is not None:
            validate_point_bounds(out, ctx.raw_size)

    ctx.record(
        TransformTrace(
            semantic_name=semantic_name,
            strategy=strategy.value,
            src=(point.x, point.y),
            dst=(out.x, out.y),
            src_space=point.space.value,
            dst_space=out.space.value,
            frame_size=(ctx.frame_size.w, ctx.frame_size.h),
            ref_size=(ctx.ref_size.w, ctx.ref_size.h),
            panel=panel,
        )
    )
    return out


def rect_transform(
    rect: Rect,
    target_space: CoordSpace,
    ctx: TransformContext,
    strategy: AnchorStrategy = AnchorStrategy.RELATIVE,
    *,
    panel: Optional[str] = None,
    detection_key: Optional[str] = None,
    semantic_name: str = "",
) -> Rect:
    """Transform a Rect into target_space using the configured strategy."""
    if rect.space == target_space and strategy != AnchorStrategy.DETECTED:
        out = rect
    elif strategy == AnchorStrategy.DETECTED:
        if not detection_key or detection_key not in ctx.detections:
            raise InvalidLayoutError(f"DETECTED strategy missing detection '{detection_key}'")
        det = ctx.detections[detection_key]
        if det.space != CoordSpace.FRAME:
            raise InvalidLayoutError("Detection rect must already be in FrameSpace")
        if target_space == CoordSpace.FRAME:
            out = det
        elif target_space == CoordSpace.RAW:
            x0, y0 = _frame_to_raw_xy(det.x, det.y, ctx)
            x1, y1 = _frame_to_raw_xy(det.x + det.w, det.y + det.h, ctx)
            out = Rect(x0, y0, x1 - x0, y1 - y0, CoordSpace.RAW)
        else:
            raise InvalidLayoutError(f"Unsupported target space for DETECTED rect: {target_space}")
    else:
        p0 = point_transform(
            Point(rect.x, rect.y, rect.space),
            target_space,
            ctx,
            strategy,
            panel=panel,
            semantic_name=f"{semantic_name}.tl" if semantic_name else "",
        )
        # Validate bottom-right inclusive point (subtract tiny eps if right on edge)
        old_val = ctx.validate_bounds
        ctx.validate_bounds = False
        try:
            p1 = point_transform(
                Point(rect.x + rect.w, rect.y + rect.h, rect.space),
                target_space,
                ctx,
                strategy,
                panel=panel,
                semantic_name=f"{semantic_name}.br" if semantic_name else "",
            )
        finally:
            ctx.validate_bounds = old_val
        out = Rect(p0.x, p0.y, p1.x - p0.x, p1.y - p0.y, target_space)

    if ctx.validate_bounds:
        if out.space == CoordSpace.FRAME:
            validate_rect_bounds(out, ctx.frame_size, margin=0.5)
        elif out.space == CoordSpace.RAW and ctx.raw_size is not None:
            validate_rect_bounds(out, ctx.raw_size, margin=0.5)
    return out


def inverse_transform(
    obj: Union[Point, Rect],
    target_space: CoordSpace,
    ctx: TransformContext,
    strategy: AnchorStrategy = AnchorStrategy.RELATIVE,
    *,
    panel: Optional[str] = None,
    semantic_name: str = "",
) -> Union[Point, Rect]:
    """Invert a Point or Rect back to target_space (e.g., FrameSpace -> ReferenceSpace)."""
    if isinstance(obj, Point):
        return point_transform(
            obj,
            target_space,
            ctx,
            strategy,
            panel=panel,
            semantic_name=semantic_name,
        )
    if isinstance(obj, Rect):
        return rect_transform(
            obj,
            target_space,
            ctx,
            strategy,
            panel=panel,
            semantic_name=semantic_name,
        )
    raise TypeError(f"Expected Point or Rect, got {type(obj).__name__}")

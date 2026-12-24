"""Coordinate space primitives, validation, content-region detection, and transform tracing."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

import numpy as np


class CoordSpace(str, Enum):
    RAW = "RawSpace"
    FRAME = "FrameSpace"
    REFERENCE = "ReferenceSpace"
    SEMANTIC = "SemanticSpace"


class VerificationStatus(str, Enum):
    VERIFIED_LIVE = "verified-live"
    VERIFIED_OFFLINE = "verified-offline"
    SIMULATED = "simulated"
    UNVERIFIED = "unverified"


class AnchorStrategy(str, Enum):
    RELATIVE = "relative"
    LEFT = "left"
    RIGHT = "right"
    TOP = "top"
    BOTTOM = "bottom"
    CENTER = "center"
    LOCAL = "local"
    GRID = "grid"
    DETECTED = "detected"


class CoordinateBoundsError(ValueError):
    """Raised when a coordinate or rectangle falls outside valid frame bounds."""


class InvalidLayoutError(ValueError):
    """Raised when a layout definition or profile is invalid or inconsistent."""


class OrientationError(ValueError):
    """Raised when frame orientation does not match expected landscape mode."""


@dataclass(frozen=True)
class Size:
    w: int
    h: int

    @property
    def aspect(self) -> float:
        if self.h <= 0:
            raise InvalidLayoutError(f"Invalid height in Size: {self}")
        return self.w / self.h

    def to_list(self) -> List[int]:
        return [int(self.w), int(self.h)]


@dataclass(frozen=True)
class Point:
    x: float
    y: float
    space: CoordSpace

    def as_int_tuple(self) -> Tuple[int, int]:
        return int(round(self.x)), int(round(self.y))

    def to_dict(self) -> Dict[str, Any]:
        return {"x": self.x, "y": self.y, "space": self.space.value}


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float
    space: CoordSpace

    def center(self) -> Point:
        return Point(self.x + self.w / 2.0, self.y + self.h / 2.0, self.space)

    def as_int_tuple(self) -> Tuple[int, int, int, int]:
        return (
            int(round(self.x)),
            int(round(self.y)),
            int(round(self.w)),
            int(round(self.h)),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "x": self.x,
            "y": self.y,
            "w": self.w,
            "h": self.h,
            "space": self.space.value,
        }


@dataclass(frozen=True)
class FrameGeometry:
    raw_size: Optional[Size]
    frame_size: Size
    orientation: str
    content_rect: Rect
    safe_insets: Tuple[int, int, int, int] = (0, 0, 0, 0)


@dataclass(frozen=True)
class TransformTrace:
    semantic_name: str
    strategy: str
    src: Tuple[float, ...]
    dst: Tuple[float, ...]
    src_space: str
    dst_space: str
    frame_size: Tuple[int, int]
    ref_size: Tuple[int, int]
    panel: Optional[str] = None
    notes: str = ""


def validate_landscape(size: Size) -> None:
    """Validate that size is positive and landscape (width >= height)."""
    if size.w <= 0 or size.h <= 0:
        raise OrientationError(f"Frame dimensions must be positive: {size.w}x{size.h}")
    if size.w < size.h:
        raise OrientationError(
            f"Expected landscape frame (width >= height), got {size.w}x{size.h}"
        )


def validate_point_bounds(pt: Point, size: Size, margin: float = 0.0) -> None:
    """Validate that a point lies within [0 - margin, size + margin)."""
    if not (
        -margin <= pt.x < size.w + margin and -margin <= pt.y < size.h + margin
    ):
        raise CoordinateBoundsError(
            f"Point ({pt.x:.2f}, {pt.y:.2f}) in {pt.space.value} out of bounds for {size.w}x{size.h}"
        )


def validate_rect_bounds(rect: Rect, size: Size, margin: float = 0.0) -> None:
    """Validate that a rectangle has non-negative size and lies within bounds."""
    if rect.w < 0 or rect.h < 0:
        raise CoordinateBoundsError(
            f"Negative rect size ({rect.w}, {rect.h}) in {rect.space.value}"
        )
    if (
        rect.x < -margin
        or rect.y < -margin
        or rect.x + rect.w > size.w + margin
        or rect.y + rect.h > size.h + margin
    ):
        raise CoordinateBoundsError(
            f"Rect ({rect.x:.1f}, {rect.y:.1f}, {rect.w:.1f}, {rect.h:.1f}) "
            f"in {rect.space.value} out of bounds for {size.w}x{size.h}"
        )


def detect_content_rect(frame: np.ndarray, threshold: int = 8) -> Rect:
    """Detect active non-letterbox/non-pillarbox game content rectangle in FrameSpace."""
    if frame is None or frame.ndim < 2 or frame.size == 0:
        raise InvalidLayoutError("Cannot detect content rect on empty frame")
    h, w = frame.shape[:2]
    gray = frame.max(axis=2) if frame.ndim == 3 else frame
    col_active = np.where(gray.max(axis=0) > threshold)[0]
    row_active = np.where(gray.max(axis=1) > threshold)[0]
    if col_active.size == 0 or row_active.size == 0:
        return Rect(0.0, 0.0, float(w), float(h), CoordSpace.FRAME)
    x0 = int(col_active[0])
    x1 = int(col_active[-1]) + 1
    y0 = int(row_active[0])
    y1 = int(row_active[-1]) + 1
    # Ignore tiny 1-2px edge noise
    if x0 <= 2:
        x0 = 0
    if w - x1 <= 2:
        x1 = w
    if y0 <= 2:
        y0 = 0
    if h - y1 <= 2:
        y1 = h
    return Rect(float(x0), float(y0), float(x1 - x0), float(y1 - y0), CoordSpace.FRAME)

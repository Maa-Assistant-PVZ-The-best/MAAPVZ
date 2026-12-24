"""Fast pure-NumPy grayscale NCC anchor matching for iOS layout verification."""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

import numpy as np
from PIL import Image

from .spaces import AnchorStrategy, CoordSpace, Rect


@dataclass(frozen=True)
class AnchorSpec:
    name: str
    template_path: Optional[Path]
    rect_ref: Rect
    strategy: AnchorStrategy = AnchorStrategy.RELATIVE
    threshold: float = 0.85
    search_margin: int = 8
    required: bool = True


@dataclass(frozen=True)
class AnchorMatchResult:
    name: str
    score: float
    hit: bool
    box_frame: Optional[Rect]
    elapsed_ms: float


def frame_to_gray(frame: np.ndarray) -> np.ndarray:
    """Convert a BGR (or RGB/L) ndarray to float32 grayscale [0..255]."""
    if frame.ndim == 2:
        return frame.astype(np.float32, copy=False)
    return (
        0.114 * frame[:, :, 0].astype(np.float32)
        + 0.587 * frame[:, :, 1].astype(np.float32)
        + 0.299 * frame[:, :, 2].astype(np.float32)
    )


def load_template_gray(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        return np.asarray(im.convert("L"), dtype=np.float32)


def _ncc_grid(region: np.ndarray, tpl: np.ndarray, stride: int = 1) -> np.ndarray:
    th, tw = tpl.shape[:2]
    t_centered = tpl - float(tpl.mean())
    t_norm = float(np.linalg.norm(t_centered))
    if t_norm <= 1e-6:
        return np.full((1, 1), -1.0, dtype=np.float32)
    windows = np.lib.stride_tricks.sliding_window_view(region, (th, tw))
    if stride > 1:
        windows = windows[::stride, ::stride]
    w_mean = windows.mean(axis=(2, 3), keepdims=True)
    w_centered = windows - w_mean
    num = np.sum(w_centered * t_centered, axis=(2, 3))
    w_norm = np.sqrt(np.sum(w_centered * w_centered, axis=(2, 3))) * t_norm
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(w_norm > 1e-6, num / w_norm, -1.0)


def match_anchor(
    gray_frame: np.ndarray,
    template_gray: np.ndarray,
    expected_rect_frame: Rect,
    threshold: float = 0.85,
    margin: int = 8,
    name: str = "",
) -> AnchorMatchResult:
    """Match a grayscale template near expected_rect_frame using coarse-to-fine NCC."""
    t0 = time.perf_counter()
    fh, fw = gray_frame.shape[:2]
    th, tw = template_gray.shape[:2]
    if th <= 0 or tw <= 0 or fh < th or fw < tw:
        return AnchorMatchResult(
            name=name,
            score=-1.0,
            hit=False,
            box_frame=None,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        )

    ex = int(round(expected_rect_frame.x))
    ey = int(round(expected_rect_frame.y))
    x0 = max(0, ex - margin)
    y0 = max(0, ey - margin)
    x1 = min(fw, ex + tw + margin)
    y1 = min(fh, ey + th + margin)
    if x1 - x0 < tw or y1 - y0 < th:
        return AnchorMatchResult(
            name=name,
            score=-1.0,
            hit=False,
            box_frame=None,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        )

    region = gray_frame[y0:y1, x0:x1]
    rh, rw = region.shape[:2]

    if tw > 96 or th > 60:
        # 2x downsampled coarse search + +-2 full-res refinement
        tpl_ds = template_gray[::2, ::2]
        reg_ds = region[::2, ::2]
        if reg_ds.shape[0] >= tpl_ds.shape[0] and reg_ds.shape[1] >= tpl_ds.shape[1]:
            coarse = _ncc_grid(reg_ds, tpl_ds, stride=1)
            cy, cx = np.unravel_index(int(np.argmax(coarse)), coarse.shape)
            rx0 = max(0, cx * 2 - 2)
            ry0 = max(0, cy * 2 - 2)
            rx1 = min(rw, rx0 + tw + 4)
            ry1 = min(rh, ry0 + th + 4)
            fine_reg = region[ry0:ry1, rx0:rx1]
            fine = _ncc_grid(fine_reg, template_gray, stride=1)
            fy, fx = np.unravel_index(int(np.argmax(fine)), fine.shape)
            best_score = float(fine[fy, fx])
            bx, by = rx0 + int(fx), ry0 + int(fy)
        else:
            scores = _ncc_grid(region, template_gray, stride=1)
            by, bx = np.unravel_index(int(np.argmax(scores)), scores.shape)
            best_score = float(scores[by, bx])
    elif margin >= 4 and (rw - tw) >= 4 and (rh - th) >= 4:
        # Stride-2 coarse search + +-1 full-res refinement
        coarse = _ncc_grid(region, template_gray, stride=2)
        cy, cx = np.unravel_index(int(np.argmax(coarse)), coarse.shape)
        rx0 = max(0, cx * 2 - 1)
        ry0 = max(0, cy * 2 - 1)
        rx1 = min(rw, rx0 + tw + 2)
        ry1 = min(rh, ry0 + th + 2)
        fine_reg = region[ry0:ry1, rx0:rx1]
        fine = _ncc_grid(fine_reg, template_gray, stride=1)
        fy, fx = np.unravel_index(int(np.argmax(fine)), fine.shape)
        best_score = float(fine[fy, fx])
        bx, by = rx0 + int(fx), ry0 + int(fy)
    else:
        scores = _ncc_grid(region, template_gray, stride=1)
        by, bx = np.unravel_index(int(np.argmax(scores)), scores.shape)
        best_score = float(scores[by, bx])

    hit = best_score >= threshold
    box = Rect(float(x0 + bx), float(y0 + by), float(tw), float(th), CoordSpace.FRAME)
    return AnchorMatchResult(
        name=name,
        score=round(best_score, 4),
        hit=hit,
        box_frame=box if hit else None,
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
    )

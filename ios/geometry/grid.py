"""9x5 endless battle board grid with bilinear, affine, explicit, and per-cell overrides."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from .spaces import AnchorStrategy, CoordSpace, InvalidLayoutError, Point

COLS = 9
ROWS = 5


@dataclass
class BoardGrid:
    """Represents the 9-column by 5-row PVZ2 lawn grid.

    MAAPVZ convention: column first (1..9), row second (1..5):
        ``种植物_初始化_格子{col}_{row}``
    """

    space: CoordSpace
    mode: str = "bilinear"  # "bilinear" | "affine" | "explicit"
    corners: Dict[str, Tuple[float, float]] = field(default_factory=dict)
    control_points: List[Tuple[int, int, float, float]] = field(default_factory=list)
    explicit_cells: Dict[str, Tuple[float, float]] = field(default_factory=dict)
    cell_overrides: Dict[str, Tuple[float, float]] = field(default_factory=dict)
    strategy: AnchorStrategy = AnchorStrategy.CENTER
    _affine_coeffs: Optional[Tuple[np.ndarray, np.ndarray]] = field(
        default=None, init=False, repr=False
    )

    def __post_init__(self) -> None:
        if self.mode not in ("bilinear", "affine", "explicit"):
            raise InvalidLayoutError(f"Unsupported grid mode: {self.mode}")
        if self.mode == "bilinear":
            for k in ("tl", "tr", "bl", "br"):
                if k not in self.corners:
                    raise InvalidLayoutError(f"Bilinear grid missing corner: {k}")
        elif self.mode == "affine":
            if len(self.control_points) < 3:
                if all(k in self.corners for k in ("tl", "tr", "bl", "br")):
                    self.control_points = [
                        (1, 1, *self.corners["tl"]),
                        (COLS, 1, *self.corners["tr"]),
                        (1, ROWS, *self.corners["bl"]),
                        (COLS, ROWS, *self.corners["br"]),
                    ]
                else:
                    raise InvalidLayoutError("Affine grid requires >= 3 control points")
            self._fit_affine()
        elif self.mode == "explicit":
            if not self.explicit_cells:
                raise InvalidLayoutError("Explicit grid requires explicit_cells")

    def _fit_affine(self) -> None:
        a = np.array([[c, r, 1.0] for c, r, _, _ in self.control_points], dtype=np.float64)
        bx = np.array([x for _, _, x, _ in self.control_points], dtype=np.float64)
        by = np.array([y for _, _, _, y in self.control_points], dtype=np.float64)
        cx, _, _, _ = np.linalg.lstsq(a, bx, rcond=None)
        cy, _, _, _ = np.linalg.lstsq(a, by, rcond=None)
        self._affine_coeffs = (cx, cy)

    @staticmethod
    def _cell_key(col: int, row: int) -> str:
        return f"{col}_{row}"

    def cell_center(self, col: int, row: int) -> Point:
        if not (1 <= col <= COLS and 1 <= row <= ROWS):
            raise InvalidLayoutError(f"Grid cell ({col}, {row}) out of 1..9 x 1..5")
        key = self._cell_key(col, row)
        if key in self.cell_overrides:
            x, y = self.cell_overrides[key]
            return Point(float(x), float(y), self.space)
        if self.mode == "explicit":
            if key not in self.explicit_cells:
                raise InvalidLayoutError(f"Explicit grid missing cell {key}")
            x, y = self.explicit_cells[key]
            return Point(float(x), float(y), self.space)
        if self.mode == "affine":
            assert self._affine_coeffs is not None
            cx, cy = self._affine_coeffs
            vec = np.array([float(col), float(row), 1.0], dtype=np.float64)
            return Point(float(vec @ cx), float(vec @ cy), self.space)
        # bilinear
        u = (col - 1) / (COLS - 1)
        v = (row - 1) / (ROWS - 1)
        tlx, tly = self.corners["tl"]
        trx, try_ = self.corners["tr"]
        blx, bly = self.corners["bl"]
        brx, bry = self.corners["br"]
        top_x = tlx + u * (trx - tlx)
        top_y = tly + u * (try_ - tly)
        bot_x = blx + u * (brx - blx)
        bot_y = bly + u * (bry - bly)
        return Point(top_x + v * (bot_x - top_x), top_y + v * (bot_y - top_y), self.space)

    def all_cells(self, prefix: str = "种植物_初始化_格子") -> Dict[str, Point]:
        result: Dict[str, Point] = {}
        for c in range(1, COLS + 1):
            for r in range(1, ROWS + 1):
                result[f"{prefix}{c}_{r}"] = self.cell_center(c, r)
        return result

    def nearest_cell(self, pt: Point, max_dist: float = 120.0) -> Optional[Tuple[int, int]]:
        best_cell: Optional[Tuple[int, int]] = None
        best_d2 = max_dist * max_dist
        for c in range(1, COLS + 1):
            for r in range(1, ROWS + 1):
                p = self.cell_center(c, r)
                d2 = (p.x - pt.x) ** 2 + (p.y - pt.y) ** 2
                if d2 <= best_d2:
                    best_d2 = d2
                    best_cell = (c, r)
        return best_cell

    def transform_to_frame(self, ctx: Any, strategy: Optional[AnchorStrategy] = None) -> "BoardGrid":
        from .transform import point_transform

        strat = strategy or self.strategy
        if self.space == CoordSpace.FRAME:
            return self

        def _tx(x: float, y: float, label: str) -> Tuple[float, float]:
            p = point_transform(
                Point(x, y, self.space),
                CoordSpace.FRAME,
                ctx,
                strategy=strat,
                semantic_name=label,
            )
            return (p.x, p.y)

        new_corners = {k: _tx(v[0], v[1], f"grid.corner.{k}") for k, v in self.corners.items()}
        new_ctrl = [
            (c, r, *_tx(x, y, f"grid.ctrl.{c}_{r}"))
            for c, r, x, y in self.control_points
        ]
        new_exp = {
            k: _tx(v[0], v[1], f"grid.explicit.{k}")
            for k, v in self.explicit_cells.items()
        }
        new_ov = {
            k: _tx(v[0], v[1], f"grid.override.{k}")
            for k, v in self.cell_overrides.items()
        }
        return BoardGrid(
            space=CoordSpace.FRAME,
            mode=self.mode,
            corners=new_corners,
            control_points=new_ctrl,
            explicit_cells=new_exp,
            cell_overrides=new_ov,
            strategy=strat,
        )

    @classmethod
    def from_dict(cls, data: Dict[str, Any], space: CoordSpace = CoordSpace.REFERENCE) -> "BoardGrid":
        mode = str(data.get("mode", "bilinear"))
        strat_str = str(data.get("strategy", "center"))
        strat = AnchorStrategy(strat_str)
        corners = {
            k: (float(v[0]), float(v[1]))
            for k, v in (data.get("corners") or {}).items()
        }
        ctrl = [
            (int(item[0]), int(item[1]), float(item[2]), float(item[3]))
            for item in (data.get("control_points") or [])
        ]
        exp = {
            k: (float(v[0]), float(v[1]))
            for k, v in (data.get("explicit_cells") or {}).items()
        }
        ov = {
            k: (float(v[0]), float(v[1]))
            for k, v in (data.get("cell_overrides") or {}).items()
        }
        return cls(
            space=space,
            mode=mode,
            corners=corners,
            control_points=ctrl,
            explicit_cells=exp,
            cell_overrides=ov,
            strategy=strat,
        )

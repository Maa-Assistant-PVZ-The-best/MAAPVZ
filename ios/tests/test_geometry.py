"""Unit tests for coordinate spaces, transforms, all 17+ widths, grid, and validation."""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ios.geometry import (
    AnchorStrategy,
    BoardGrid,
    CoordSpace,
    CoordinateBoundsError,
    InvalidLayoutError,
    OrientationError,
    Point,
    Rect,
    Size,
    TransformContext,
    detect_content_rect,
    inverse_transform,
    point_transform,
    rect_transform,
    validate_landscape,
)

ALL_TEST_WIDTHS = (
    960, 1031, 1036, 1040, 1045, 1096, 1103,
    1280, 1281, 1558, 1559, 1560, 1561, 1563, 1564, 1565,
    1440, 1800,  # unknown widths
)


class GeometryTests(unittest.TestCase):
    def test_all_widths_roundtrip_and_invertibility(self):
        ref_size = Size(1558, 720)
        ref_pt = Point(779.0, 360.0, CoordSpace.REFERENCE)
        ref_rect = Rect(700.0, 300.0, 150.0, 80.0, CoordSpace.REFERENCE)
        invertible = (
            AnchorStrategy.RELATIVE,
            AnchorStrategy.LEFT,
            AnchorStrategy.RIGHT,
            AnchorStrategy.TOP,
            AnchorStrategy.BOTTOM,
            AnchorStrategy.CENTER,
        )
        for w in ALL_TEST_WIDTHS:
            frame_size = Size(w, 720)
            raw_size = Size(int(round(w * 2532 / 1558)), 1170)
            ctx = TransformContext(
                frame_size=frame_size,
                ref_size=ref_size,
                raw_size=raw_size,
                validate_bounds=False,
            )
            for strat in invertible:
                with self.subTest(width=w, strategy=strat.value):
                    fp = point_transform(ref_pt, CoordSpace.FRAME, ctx, strategy=strat)
                    rp = inverse_transform(fp, CoordSpace.REFERENCE, ctx, strategy=strat)
                    self.assertLessEqual(abs(rp.x - ref_pt.x), 1.0)
                    self.assertLessEqual(abs(rp.y - ref_pt.y), 1.0)

                    fr = rect_transform(ref_rect, CoordSpace.FRAME, ctx, strategy=strat)
                    rr = inverse_transform(fr, CoordSpace.REFERENCE, ctx, strategy=strat)
                    self.assertLessEqual(abs(rr.x - ref_rect.x), 1.0)
                    self.assertLessEqual(abs(rr.y - ref_rect.y), 1.0)
                    self.assertLessEqual(abs(rr.w - ref_rect.w), 1.0)
                    self.assertLessEqual(abs(rr.h - ref_rect.h), 1.0)

            # Raw <-> Frame roundtrip
            fp_raw = point_transform(Point(500.0, 300.0, CoordSpace.FRAME), CoordSpace.RAW, ctx)
            fp_back = point_transform(fp_raw, CoordSpace.FRAME, ctx)
            self.assertLessEqual(abs(fp_back.x - 500.0), 1.0)
            self.assertLessEqual(abs(fp_back.y - 300.0), 1.0)

    def test_local_grid_and_detected_strategies(self):
        panel_rect = Rect(890.0, 520.0, 275.0, 110.0, CoordSpace.FRAME)
        det_rect = Rect(665.0, 102.0, 228.0, 51.0, CoordSpace.FRAME)
        grid = BoardGrid(
            space=CoordSpace.REFERENCE,
            mode="bilinear",
            corners={"tl": (591, 154), "tr": (1326, 154), "bl": (591, 586), "br": (1326, 586)},
            cell_overrides={"5_3": (965.0, 375.0)},
        )
        ctx = TransformContext(
            frame_size=Size(1558, 720),
            ref_size=Size(1558, 720),
            panels={"artifact_popup": panel_rect},
            grid=grid,
            detections={"popup_title": det_rect},
        )
        # LOCAL
        lp = point_transform(
            Point(0.5, 0.5, CoordSpace.REFERENCE),
            CoordSpace.FRAME,
            ctx,
            strategy=AnchorStrategy.LOCAL,
            panel="artifact_popup",
        )
        self.assertAlmostEqual(lp.x, 890.0 + 137.5)
        self.assertAlmostEqual(lp.y, 520.0 + 55.0)
        lp_inv = inverse_transform(lp, CoordSpace.REFERENCE, ctx, strategy=AnchorStrategy.LOCAL, panel="artifact_popup")
        self.assertLessEqual(abs(lp_inv.x - 0.5), 1e-6)
        self.assertLessEqual(abs(lp_inv.y - 0.5), 1e-6)

        # GRID (col first, row second)
        gp = point_transform(
            Point(0, 0, CoordSpace.REFERENCE),
            CoordSpace.FRAME,
            ctx,
            strategy=AnchorStrategy.GRID,
            cell=(5, 3),
        )
        self.assertEqual(gp.as_int_tuple(), (965, 375))
        self.assertEqual(len(grid.all_cells()), 45)

        # DETECTED (never double-scaled)
        dp = point_transform(
            Point(0, 0, CoordSpace.REFERENCE),
            CoordSpace.FRAME,
            ctx,
            strategy=AnchorStrategy.DETECTED,
            detection_key="popup_title",
            offset=(10.0, -5.0),
        )
        self.assertAlmostEqual(dp.x, det_rect.center().x + 10.0)
        self.assertAlmostEqual(dp.y, det_rect.center().y - 5.0)

    def test_bounds_orientation_and_invalid_layout(self):
        with self.assertRaises(OrientationError):
            validate_landscape(Size(720, 1558))
        with self.assertRaises(OrientationError):
            validate_landscape(Size(0, 720))

        ctx = TransformContext(frame_size=Size(1558, 720), ref_size=Size(1558, 720))
        with self.assertRaises(CoordinateBoundsError):
            point_transform(Point(-5.0, 100.0, CoordSpace.REFERENCE), CoordSpace.FRAME, ctx)
        with self.assertRaises(CoordinateBoundsError):
            point_transform(Point(1600.0, 100.0, CoordSpace.REFERENCE), CoordSpace.FRAME, ctx)
        with self.assertRaises(InvalidLayoutError):
            BoardGrid(space=CoordSpace.REFERENCE, mode="invalid")
        with self.assertRaises(InvalidLayoutError):
            BoardGrid(space=CoordSpace.REFERENCE, mode="bilinear", corners={"tl": (0, 0)})

    def test_detect_content_rect_letterbox(self):
        frame = np.zeros((720, 1558, 3), dtype=np.uint8)
        frame[20:700, 100:1458, :] = 120
        cr = detect_content_rect(frame)
        self.assertEqual(cr.as_int_tuple(), (100, 20, 1358, 680))


if __name__ == "__main__":
    unittest.main()

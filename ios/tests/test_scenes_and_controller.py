"""Unit tests for composable scene detection, layout caching, unknown-scene safety, and IOSPlatformController."""
import inspect
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
IOS_DIR = ROOT / "ios"
for p in (str(ROOT), str(IOS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from controller import IOSPlatformController
from ios.geometry import CoordinateBoundsError, LayoutProvider, Size
from ios.resource_adapter import ResourceAdapter
from ios.scenes import SceneResolver


def _load_bgr(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        rgb = np.asarray(im.convert("RGB"))
    return np.ascontiguousarray(rgb[:, :, ::-1])


class SceneAndControllerTests(unittest.TestCase):
    def test_real_battle_and_selection_scene_detection(self):
        provider = LayoutProvider()
        resolver = SceneResolver(provider)

        battle_bgr = _load_bgr(IOS_DIR / "runs/20261210-143258-862214/before.png")
        st_b, snap_b = resolver.resolve(battle_bgr)
        self.assertEqual(st_b.base_scene, "battle")
        self.assertTrue(st_b.is_safe)
        self.assertIsNotNone(snap_b)
        self.assertEqual(snap_b.profile_name, "phone-wide")

        # Cache hit on same frame dimensions & scene
        snap_b2 = provider.resolve(Size(1558, 720), "battle")
        self.assertEqual(snap_b2.revision, snap_b.revision)

        # Scene switch invalidates cache
        sel_bgr = _load_bgr(IOS_DIR / "runs/20261210-143248-450541/before.png")
        st_s, snap_s = resolver.resolve(sel_bgr)
        self.assertEqual(st_s.base_scene, "selection")
        self.assertIsNotNone(snap_s)
        self.assertNotEqual(snap_s.revision, snap_b.revision)

        # Warm SceneResolver latency + transient 1-anchor occlusion hold
        t0 = __import__("time").perf_counter()
        for _ in range(10):
            st_w, _ = resolver.resolve(sel_bgr)
        warm_ms = ((__import__("time").perf_counter() - t0) * 1000.0) / 10.0
        self.assertLess(warm_ms, 100.0)

        # Occlude 2 of 3 selection anchors (leaving 1 intact) -> hold_seconds preserves selection
        occluded = sel_bgr.copy()
        occluded[4:42, 413:625] = 0
        occluded[654:695, 1380:1500] = 0
        st_occ, snap_occ = resolver.resolve(occluded)
        self.assertEqual(st_occ.base_scene, "selection")
        self.assertTrue(st_occ.is_safe)
        self.assertIsNotNone(snap_occ)

    def test_resource_adapter_overrides_and_offsets(self):
        adapter = ResourceAdapter()
        ov = adapter.build_overrides(Size(1558, 720))
        for required_node in (
            "无尽挑战_进入到局内",
            "无尽挑战_局内识别boss关",
            "无尽挑战_收尾重开",
            "通用_重开_暂停",
            "无尽挑战_识别开始战斗",
            "无尽挑战_识别开始战斗_清空卡牌",
            "无尽局内_继续挑战",
            "无尽局内_继续挑战_守卫",
            "无尽训练_继续训练",
            "点击登录_开始游戏",
        ):
            self.assertIn(required_node, ov)
            roi = ov[required_node]["roi"]
            self.assertEqual(len(roi), 4)
            self.assertGreaterEqual(roi[0], 0)
            self.assertGreaterEqual(roi[1], 0)
            self.assertLessEqual(roi[0] + roi[2], 1558)
            self.assertLessEqual(roi[1] + roi[3], 720)
        # Relative target_offset must never be scaled
        sample_node = {"_ios_strategy": "center", "target": [779, 360], "target_offset": [10, -20, 0, 0]}
        ctx = __import__("ios.geometry", fromlist=["TransformContext"]).TransformContext(
            frame_size=Size(1280, 720), ref_size=Size(1558, 720), validate_bounds=False
        )
        translated = adapter._translate_node(sample_node, ctx)
        self.assertEqual(translated["target_offset"], [10, -20, 0, 0])

    def test_composable_overlay_and_unknown_scene_safety(self):
        provider = LayoutProvider()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            diag_dir = Path(tmp) / "diag"
            resolver = SceneResolver(provider, diagnostic_dir=diag_dir)

            # Unknown noisy frame -> blocked & saves diagnostic screenshot
            rng = np.random.default_rng(42)
            unknown = rng.integers(30, 120, size=(720, 1558, 3), dtype=np.uint8)
            st_u, snap_u = resolver.resolve(unknown)
            self.assertEqual(st_u.base_scene, "unknown")
            self.assertFalse(st_u.is_safe)
            self.assertIsNone(snap_u)
            self.assertTrue(list(diag_dir.glob("diag_unknown_*.png")))

            # Composable battle + artifact_popup
            battle_bgr = _load_bgr(IOS_DIR / "runs/20261210-143258-862214/before.png").copy()
            with Image.open(IOS_DIR / "profiles/phone-wide/anchors/artifact_title.png") as anc:
                anc_bgr = np.asarray(anc.convert("RGB"))[:, :, ::-1]
                ah, aw = anc_bgr.shape[:2]
                battle_bgr[102:102 + ah, 665:665 + aw] = anc_bgr
            st_comp, snap_comp = resolver.resolve(battle_bgr)
            self.assertEqual(st_comp.base_scene, "battle")
            self.assertIn("artifact_popup", st_comp.overlays)
            self.assertIsNotNone(snap_comp)

    def test_controller_zero_game_logic_gesture_lock_and_telemetry(self):
        src = inspect.getsource(IOSPlatformController)
        for forbidden in ("gourd_targets", "_gourd_pending", "749", "664", "神器", "葫芦"):
            self.assertNotIn(forbidden, src)

        native = Mock(connected=True, uuid="mock-ios")
        for m in ("post_screencap", "post_click", "post_swipe", "post_touch_down", "post_touch_move", "post_touch_up"):
            fn = getattr(native, m)
            fn.__name__ = m
            fn.return_value.wait.return_value.succeeded = True
        native.post_screencap.return_value.wait.return_value.get.return_value = np.full((720, 1558, 3), 100, dtype=np.uint8)

        ctrl = IOSPlatformController(native, "com.popcap.ios.chs.PVZ2", dry_run=True)
        ctrl.screencap()
        self.assertEqual(ctrl.frame_size, Size(1558, 720))

        # Gesture lock across touch_down -> touch_move -> touch_up
        self.assertTrue(ctrl.touch_down(0, 100, 100, 1))
        self.assertIn(0, ctrl.contacts)
        ctrl.frame_size = Size(1280, 720)  # simulate size change mid-gesture
        self.assertTrue(ctrl.touch_move(0, 150, 150, 1))
        self.assertEqual(ctrl.contacts[0], Size(1558, 720))
        self.assertTrue(ctrl.touch_up(0))
        self.assertNotIn(0, ctrl.contacts)
        self.assertEqual(len(ctrl.timing_log), 3)

        # Out-of-bounds click rejected
        self.assertFalse(ctrl.click(2000, 100))
        self.assertIn("out of bounds", ctrl.error)


if __name__ == "__main__":
    unittest.main()

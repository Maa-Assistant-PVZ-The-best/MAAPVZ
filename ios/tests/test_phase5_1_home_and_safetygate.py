"""Phase 5.1 tests: Home bottom drawer dismissal (MaaFW replay) & SafetyGate pre-device blocking."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "ios") not in sys.path:
    sys.path.insert(0, str(ROOT / "ios"))

from ios.geometry import Size
from ios.resource_adapter import ResourceAdapter
from ios.tasks import NodeLog


def _load_bgr(path: Path) -> np.ndarray:
    return np.array(Image.open(path).convert("RGB"))[:, :, ::-1]


class TestHomeDrawerAndSafetyGate(unittest.TestCase):
    def test_drawer_node_bounds_across_devices(self):
        adapter = ResourceAdapter()
        for width in (960, 1040, 1100, 1280, 1558, 1800):
            ov = adapter.build_overrides(Size(width, 720))
            for node_name in (
                "iOS_定位_底部抽屉_日常",
                "iOS_定位_底部抽屉_竞技",
                "iOS_定位_底部抽屉_植物",
            ):
                node = ov[node_name]
                x, y, w, h = node["roi"]
                tx, ty = node["target"]
                self.assertGreaterEqual(x, 0)
                self.assertGreaterEqual(y, 0)
                self.assertLessEqual(x + w, width)
                self.assertLessEqual(y + h, 720)
                self.assertGreaterEqual(tx, 0)
                self.assertLess(tx, width)
                self.assertGreaterEqual(ty, 0)
                self.assertLess(ty, 720)

    def test_maafw_replay_drawer_vs_clean_home(self):
        drawer_img_path = ROOT / "ios/tests/fixtures/replay/daily-drawer.png"
        home_img_path = ROOT / "ios/tests/fixtures/replay/cold-start-home.png"
        if not drawer_img_path.is_file() or not home_img_path.is_file():
            self.skipTest("Phase 5 reference screenshots not present")

        from maa.resource import Resource
        from maa.tasker import Tasker
        from maa.controller import CustomController

        class _DummyCtrl(CustomController):
            def connect(self):
                return True
            def request_uuid(self):
                return "dummy"
            def screencap(self):
                return _load_bgr(home_img_path)

        res = Resource()
        res.use_cpu()
        res.post_bundle(ROOT / "assets/resource").wait()
        ios_dir = ResourceAdapter().resource_bundle_dir()
        if ios_dir:
            res.post_bundle(ios_dir).wait()
        ov = ResourceAdapter().build_overrides(Size(1558, 720))
        res.override_pipeline(ov)

        tasker = Tasker()
        ctrl = _DummyCtrl()
        tasker.bind(res, ctrl)
        defn = res.get_node_object("iOS_定位_底部抽屉_日常")
        self.assertIsNotNone(defn)

        job1 = tasker.post_recognition(defn.recognition.type, defn.recognition.param, _load_bgr(drawer_img_path)).wait()
        det1 = job1.get()
        hit1 = bool(det1 and det1.nodes and det1.nodes[-1].recognition and det1.nodes[-1].recognition.hit)
        self.assertTrue(hit1, "iOS_定位_底部抽屉_日常 must hit on open 日常 drawer screenshot")

        job2 = tasker.post_recognition(defn.recognition.type, defn.recognition.param, _load_bgr(home_img_path)).wait()
        det2 = job2.get()
        hit2 = bool(det2 and det2.nodes and det2.nodes[-1].recognition and det2.nodes[-1].recognition.hit)
        self.assertFalse(hit2, "iOS_定位_底部抽屉_日常 must NOT hit on clean Home screenshot")

    def test_safety_gate_blocks_before_any_device_touch(self):
        from maa.event_sink import NotificationType

        native = MagicMock()
        session = MagicMock()
        session.controller = MagicMock()
        session.controller.error = None
        session.controller.native = native
        session.tasker = MagicMock()
        session.tasker.running = True
        session.unadapted_nodes = {"星系滑动": ["begin", "end"]}
        session.allow_unadapted = False
        session.folder = None

        sink = NodeLog(session, entry="刷金币_前置检查")
        detail = MagicMock()
        detail.name = "星系滑动"
        context = MagicMock()
        sink.on_node_action(context, NotificationType.Starting, detail)

        self.assertEqual(sink.unadapted_blocked_count, 1)
        self.assertIsNotNone(session.controller.error)
        self.assertIn("SafetyGate", session.controller.error)
        session.tasker.post_stop.assert_called_once()
        self.assertEqual(native.post_click.call_count, 0)
        self.assertEqual(native.post_swipe.call_count, 0)


if __name__ == "__main__":
    unittest.main()

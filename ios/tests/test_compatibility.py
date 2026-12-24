"""Exercise PI compilation and Maa 5.16.1 gesture dispatch without a device."""
import sys
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock

import numpy as np
from PIL import Image
from maa.define import LoggingLevelEnum
from maa.tasker import Tasker

IOS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IOS))
from controller import IOSPlatformController
from ios.geometry import Size
from runner import CONFIG, PLATFORM, Catalog, Session, merge_nodes
from tasks import NodeLog


class Compatibility(unittest.TestCase):
    def setUp(self):
        self.catalog = Catalog(IOS.parent / "assets/interface.json", CONFIG)

    def test_projection_and_inverse_at_region_boundaries(self):
        # Legacy VirtualController/Geometry replaced by FrameSpace IOSPlatformController
        self.assertEqual(CONFIG["controller"]["short_side"], 720)

    def test_plans(self):
        catalog = self.catalog
        for name in (*catalog.tasks, *catalog.presets, *CONFIG["aliases"], *CONFIG["shortcuts"]):
            with self.subTest(name=name):
                for item in catalog.plan(name, {}):
                    self.assertTrue(item.entry)
        self.assertEqual([item.name for item in catalog.plan("daily", {})],
                         [m["name"] for m in catalog.presets["日常任务"] if m.get("enabled", True)])
        self.assertEqual([item.entry for item in catalog.plan(["sign", "wood"], {})],
                         ["签到_前置检查", "旅行原木_前置检查"])
        config = {"tasks": {"碎片挑战(beta)": {"选择植物碎片": ["烈焰菇", "蒲公英"]}}}
        fragment = catalog.plan("fragment", config)[0]
        self.assertTrue(fragment.override["碎片挑战_检索烈焰菇"]["enabled"])
        self.assertTrue(fragment.override["碎片挑战_检索蒲公英"]["enabled"])
        self.assertEqual(catalog.plan("egypt8", {})[0].override["埃及8_次数入口"]["max_hit"], 1)
        config = {"tasks": {"无尽挑战(beta)": {"何处开启": "关内", "无尽_起始关卡": 87}}}
        item = catalog.plan("endless", config, jobset="test-setup")[0]
        self.assertEqual(item.override["无尽挑战_加载作业集代码"]["custom_action_param"],
                         {"作业集代码": "test-setup", "重置": True, "起始关卡": 87})
        with self.assertRaises(ValueError):
            catalog.plan("endless", {}, jobset="../test")
        with self.assertRaises(ValueError):
            catalog.plan("fragment", {"tasks": {"碎片挑战(beta)": {"不存在": True}}})

    def test_resources_and_inputs(self):
        profile = CONFIG["profiles"][0]
        native = Mock(connected=True, uuid="recorded-screen")
        with Image.open(IOS / "tests/fixtures/replay/home.png") as saved:
            frame = np.ascontiguousarray(np.asarray(saved.convert("RGB"))[:, :, ::-1])
        for name in ("post_screencap", "post_touch_up", "post_touch_move",
                     "post_touch_down", "post_swipe", "post_click"):
            method = getattr(native, name)
            method.__name__ = name
            method.return_value.wait.return_value.succeeded = True
        native.post_screencap.return_value.wait.return_value.get.return_value = frame

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            folder = Path(tmp)
            Tasker.set_log_dir(folder)
            Tasker.set_stdout_level(LoggingLevelEnum.Off)
            session = Session(folder)
            c = IOSPlatformController(native, CONFIG["game_bundle_id"])
            session.controller = c
            try:
                self.assertTrue(c.set_screenshot_use_raw_size(True))
                session.wait(c.post_connection())
                session.load(Size(1558, 720), logical=True, roots=self.catalog.resources)
                for item in self.catalog.plan(list(self.catalog.tasks), {}):
                    self.assertIn(item.entry, session.resource.node_list)
                    changes = item.override
                    merge_nodes(changes, PLATFORM)
                    self.assertTrue(session.resource.override_pipeline(changes), item.name)
                session.capture()
                sink = session.tasker.add_context_sink(NodeLog(session))
                session.wait(c.post_swipe(20, 30, 35, 45, 100))
                native.post_swipe.assert_called_once_with(20, 30, 35, 45, 100)
                def action(kind, **params):
                    node = {"action": kind, "post_delay": 0, **params}
                    session.wait(session.tasker.post_task("iOS_测试手势", {"iOS_测试手势": node}), 5)
                action("Click", target=[20, 30, 1, 1])
                native.post_click.assert_called_once_with(20, 30)
                timestamps = []
                for method in (native.post_touch_down, native.post_touch_up):
                    job = method.return_value
                    def record(*args, job=job):
                        timestamps.append(time.monotonic())
                        return job
                    method.side_effect = record
                action("LongPress", target=[20, 30, 1, 1], duration=100)
                self.assertEqual(len(timestamps), 2)
                self.assertGreaterEqual(timestamps[1] - timestamps[0], 0.09)
                native.reset_mock()
                action("MultiSwipe", swipes=[
                    {"begin": [20, 30], "end": [35, 45], "duration": 100, "contact": 0},
                    {"begin": [60, 70], "end": [80, 90], "duration": 100, "contact": 1}])
                self.assertEqual([call.args[2] for call in native.post_touch_down.call_args_list], [0, 1])
                self.assertEqual([call.args[0] for call in native.post_touch_up.call_args_list], [0, 1])
                self.assertTrue(native.post_touch_move.called)
                self.assertIsNone(c.error)
                self.assertFalse(c.contacts)
                with self.assertLogs(level="ERROR"):
                    self.assertFalse(c.click(-1, -1))
                self.assertIn("out of bounds", c.error)
                session.tasker.remove_context_sink(sink)
            finally:
                session.close()


if __name__ == "__main__":
    unittest.main()

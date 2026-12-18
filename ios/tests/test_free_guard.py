"""用实机付费状态截图验证三种单开按钮在统一逻辑控制器下均不会获准点击。"""
import sys
import tempfile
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
from runner import CONFIG, Catalog, Session


class FreeChestTest(unittest.TestCase):
    def test_costume_close_only_retries_inner_x_until_list_returns(self):
        from ios.resource_adapter import ResourceAdapter
        from ios.tools.audit_ios_nodes import load_android_nodes

        nodes, errors = load_android_nodes()
        self.assertFalse(errors)
        close = "潘妮秘宝_装扮宝物_关闭"
        # The dimmed outer X remains detectable through the costume dialog.
        for width in (1280, 1558):
            overrides = ResourceAdapter().task_overrides(nodes, Size(width, 720))
            node = overrides[close]
            x, y, w, h = node["roi"]
            shift = (1558 - width) // 2
            self.assertLess(x + w, width - 100)
            dx, dy, dw, dh = node["target_offset"]
            for left, top, bw, bh in ((957, 44, 62, 62), (968, 53, 58, 50)):
                self.assertTrue(x <= left - shift <= x + w - bw)
                self.assertTrue(y <= top <= y + h - bh)
                self.assertTrue(0 < bw + dw <= 18 and 0 < bh + dh <= 26)
                self.assertEqual((2 * dx + dw, 2 * dy + dh), (0, 0))
            restored, retry = node["next"]
            self.assertEqual((retry, node["max_hit"]), (close, 3))
            check = overrides[restored]
            self.assertEqual(check["next"], nodes[close]["body"]["next"])
            self.assertEqual(check["action"], "DoNothing")
            self.assertEqual(check["roi"], [880 - shift, 110, 150, 38])
            # Six device captures: teal title when open, cream header after closing.
            for rgb, visible in (((0, 165, 132), False), ((246, 235, 183), True)):
                self.assertEqual(all(lo <= c <= hi for lo, c, hi in
                                     zip(check["lower"], rgb, check["upper"])), visible)

    def test_paid_buttons(self):
        profile = next(p for p in CONFIG["profiles"] if p["name"] == "landscape-wide")
        catalog = Catalog(IOS.parent / "assets/interface.json", CONFIG)
        native = Mock(connected=True, uuid="saved-frame")
        native.post_screencap.return_value.wait.return_value.succeeded = True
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
                session.load(Size(1558, 720), logical=True, roots=catalog.resources)
                for kind, filename, click in (
                    ("普通", "common", "潘妮秘宝_普通宝物_检查有无免费开启"),
                    ("稀有", "rare", "潘妮秘宝_稀有宝物_检查有无免费开启"),
                    ("装扮", "costume", "潘妮秘宝_装扮宝物_领取"),
                ):
                    with self.subTest(kind=kind):
                        # Place the captured panel back at its FrameSpace 1558x720 coordinates.
                        frame = Image.new("RGB", (1558, 720), (16, 16, 16))
                        with Image.open(IOS / "tests/fixtures/replay" / f"penny-{filename}.png") as panel:
                            frame.paste(panel, (595, 29))
                        pixels = np.ascontiguousarray(np.asarray(frame)[:, :, ::-1])
                        native.post_screencap.return_value.wait.return_value.get.return_value = pixels
                        logical_frame = session.capture()
                        self.assertIsNone(session.recognize(click, logical_frame))
            finally:
                session.close()


if __name__ == "__main__":
    unittest.main()

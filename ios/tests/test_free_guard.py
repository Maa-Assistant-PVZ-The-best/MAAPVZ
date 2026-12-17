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

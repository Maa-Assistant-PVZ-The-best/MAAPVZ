"""使用原生 Maa 调度器回放旅行原木，空白画面和点击均在本地模拟。"""

# 模型：GPT-6，思考强度：未知
import sys
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
from maa.library import Library
from maa.resource import Resource
from maa.tasker import Tasker
from ad_card_replay import ROOT, BlankController, VisibleWhen, CLICK, END, FAST, OFF

# 宿主进程自行注册动作，避免导入装饰器时切换到 AgentServer 库。
with patch.object(Library, "open"):
    from maa.agent.agent_server import AgentServer
with (patch.object(sys, "path", [str(ROOT), *sys.path]),
      patch.object(AgentServer, "register_custom_action", return_value=True)):
    from agent.actions.run_and_back import RunAndBack


ENTRY = "旅行原木_前置检查"
NAV = "导航_旅行原木"
OPEN = "导航_旅行原木_点击"
CHEST = "旅行原木_领取宝箱"
ACCEPT = "旅行原木_朕收下了"
SEARCH = "旅行原木_多轮检查"
HOME = "定位_在主界面"


class TravelWoodReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.controller = BlankController()
        cls.resource = Resource()
        cls.resource.use_cpu()
        cls.tasker = Tasker()
        if not cls.resource.register_custom_action("run_and_back", RunAndBack()):
            raise RuntimeError("注册导航动作失败")
        if not cls.resource.post_bundle(ROOT / "assets/resource").wait().succeeded:
            raise RuntimeError("加载资源失败")
        if not cls.controller.post_connection().wait().succeeded or not cls.tasker.bind(cls.resource, cls.controller):
            raise RuntimeError("离线控制器初始化失败")

    def visible(self, key, predicate):
        probe = VisibleWhen(predicate)
        self.assertTrue(self.resource.register_custom_recognition(key, probe))
        self.addCleanup(self.resource.unregister_custom_recognition, key)
        return {**CLICK, "recognition": "Custom", "custom_recognition": key}

    def play(self, changes, success=True):
        overrides = {
            ENTRY: FAST, NAV: FAST, "导航_点击日常": CLICK, OPEN: CLICK,
            "定位_全局_菊花": OFF, "定位_全局_服务器通讯中": OFF,
            "定位_不在主界面": OFF, "定位_主界面_非主界面元素": OFF,
            CHEST: OFF, ACCEPT: OFF, SEARCH: FAST, HOME: END,
        }
        self.controller.clicks = 0
        result = self.tasker.post_task(ENTRY, {**overrides, **changes}).wait().get()
        self.assertIsNotNone(result)
        path = [node.name for node in result.nodes]
        self.assertEqual(result.status.succeeded, success, path)
        return path

    def test_delayed_chest_then_delayed_confirmation(self):
        # 模型：GPT-6，思考强度：未知。主页立即可识别，宝箱和弹窗分别晚几帧出现。
        path = self.play({
            CHEST: {**self.visible("LateChest", lambda n: n == 3), "repeat_delay": 0},
            ACCEPT: self.visible("LateConfirm", lambda n: self.controller.clicks >= 5 and n == 6),
        })
        self.assertEqual([n for n in path if n in (CHEST, ACCEPT, HOME)], [CHEST, ACCEPT, HOME])

    def test_delayed_popup_without_chest(self):
        path = self.play({ACCEPT: self.visible("GiftPopup", lambda n: n == 3)})
        self.assertIn(ACCEPT, path)
        self.assertEqual(path[-1], HOME)

    def test_no_reward_rechecks_and_returns_home(self):
        probes = []
        # 沿用资源里的实际等待窗口，避免只验证测试专用的快速参数。
        path = self.play({SEARCH: {}, ACCEPT: self.visible("NoPopup", lambda n: probes.append(n))})
        self.assertGreaterEqual(len(probes), 3)
        self.assertEqual(path[-1], HOME)
        self.assertEqual(self.controller.clicks, 2)

    # 模型：GPT-6，思考强度：未知。对两份真实宝箱模板跑原生匹配，只用空白帧模拟周围区域。
    def test_both_chest_templates_in_sequence(self):
        frames = {}
        for clicks, filename in ((2, "宝箱.png"), (5, "宝箱2.png")):
            with Image.open(ROOT / "assets/resource/image/travel_wood" / filename) as image:
                sample = np.asarray(image.convert("RGB"))[:, :, ::-1]
            h, w = sample.shape[:2]
            frames[clicks] = self.controller.screencap()
            frames[clicks][240:240+h, 520:520+w] = sample
        blank = self.controller.screencap()
        with patch.object(self.controller, "screencap", lambda: frames.get(self.controller.clicks, blank)):
            path = self.play({CHEST: {**FAST, "repeat_delay": 0}})
        self.assertEqual(path.count(CHEST), 2)
        self.assertEqual(path[-1], HOME)

    def test_loading_overlay_precedes_reward_check(self):
        busy = "定位_全局_服务器通讯中"
        path = self.play({
            busy: {**self.visible("Loading", lambda n: self.controller.clicks == 2 and n <= 3),
                   "action": "DoNothing"},
            ACCEPT: self.visible("AfterLoading", lambda n: n == 1),
        })
        self.assertEqual([n for n in path if n in (busy, ACCEPT, HOME)], [busy, busy, ACCEPT, HOME])

    def test_missing_entry_is_not_success(self):
        path = self.play({OPEN: OFF}, success=False)
        self.assertNotIn(HOME, path)

    def test_failed_entry_click_cannot_finish_via_home(self):
        # 模型：GPT-6，思考强度：未知。日常菜单打开，点击旅行原木失败。
        with patch.object(self.controller, "click", side_effect=[True, False]):
            path = self.play({}, success=False)
        self.assertNotIn(SEARCH, path)
        self.assertNotIn(HOME, path)


if __name__ == "__main__":
    unittest.main()

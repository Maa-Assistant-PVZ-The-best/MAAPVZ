"""在原生 Maa 调度器中回放许愿池，使用真实的碎片图标模板和模拟的卡面变化。"""

# 模型：GPT-6，思考强度：未知
import sys
import unittest
from unittest.mock import patch

import jsonc
import numpy as np
from PIL import Image
from maa.library import Library
from maa.resource import Resource
from maa.tasker import Tasker
from ad_card_replay import ROOT, BlankController, OfflinePipelineTest, CLICK, END, FAST, OFF

with patch.object(Library, "open"):
    from maa.agent.agent_server import AgentServer
with (patch.object(sys, "path", [str(ROOT), *sys.path]),
      patch.object(AgentServer, "register_custom_action", return_value=True),
      patch.object(AgentServer, "register_custom_recognition", return_value=True)):
    from agent.fragment_rank import FragmentPageTurn, FragmentRankFilter


FIRST = "碎片挑战_识别第一页_ref"
SECOND = "碎片挑战_识别第二页_ref"
TURN = "碎片挑战_翻页_ref"
SAME = "碎片挑战_卡面未改变_ref"
READ = "碎片挑战_读描述_ref"
RETRY = "碎片挑战_复核描述_ref"
KEEP = "碎片挑战_保留目标_ref"
START = "碎片挑战_开始游戏_ref"
EXIT = "碎片挑战_退出_ref"
BACK = "碎片挑战_确认难度页_ref"
CARDS = [f"碎片挑战_{page}碎片index{i}_ref" for page in ("", "第二页_") for i in range(5)]
READY = {**FAST, "recognition": "DirectHit"}
PLANT = "碎片挑战_检索烈焰菇_ref"


def template(name):
    path = ROOT / f"assets/resource/image/fragment_challenge/{name}.png"
    return np.array(Image.open(path).convert("RGB"))[:, :, ::-1]


# 模型：GPT-6，思考强度：未知。按滑动次数切换卡面，模拟滑动失效、延迟加载与单页。
class PoolController(BlankController):
    icon = template("碎片图标_碎片")
    badge = template("碎片挑战_五阶")
    text = template("碎片挑战_普通模式")

    def reset(self):
        self.clicks = self.swipes = self.frames = 0
        self.advance_after = 1
        self.hide_until = [0, 0]
        self.count = 1
        self.max_rank = self.show_text = False

    def swipe(self, x1, y1, x2, y2, duration):
        self.swipes += 1
        self.frames = 0
        return True

    def screencap(self):
        page = int(self.swipes >= self.advance_after)
        self.frames += 1
        image = super().screencap()
        if self.frames > self.hide_until[page]:
            for i in range(self.count):
                x = 267 + i * 140
                image[285:390, x:x+100] = 180 if page else 70
                image[396:422, x:x+27] = self.icon
            if self.max_rank:
                image[282:316, 344:371] = self.badge
            if self.show_text:
                image[533:582, 540:674] = self.text
        return image


class FragmentPageReplay(OfflinePipelineTest):
    @classmethod
    def setUpClass(cls):
        cls.controller = PoolController()
        cls.resource = Resource()
        cls.resource.use_cpu()
        cls.tasker = Tasker()
        if not cls.resource.register_custom_action("FragmentPageTurn", FragmentPageTurn()):
            raise RuntimeError("注册翻页动作失败")
        if not cls.resource.register_custom_recognition("FragmentRankFilter", FragmentRankFilter()):
            raise RuntimeError("注册满阶过滤失败")
        if not cls.resource.post_bundle(ROOT / "assets/resource").wait().succeeded:
            raise RuntimeError("加载资源失败")
        if not cls.controller.post_connection().wait().succeeded or not cls.tasker.bind(cls.resource, cls.controller):
            raise RuntimeError("初始化离线控制器失败")

    def setUp(self):
        self.controller.reset()

    def play(self, changes, success=True):
        options = {
            FIRST: READY, SECOND: FAST, TURN: FAST, SAME: FAST, READ: OFF,
            RETRY: READY, KEEP: FAST, START: END, EXIT: CLICK, BACK: END,
            "碎片挑战_滑动卡片_ref": {**FAST, "duration": 50},
            **{card: FAST for card in CARDS}, **changes,
        }
        return [n.name for n in self.trace(FIRST, options, success=success)]

    def test_delayed_card_and_description(self):
        self.controller.hide_until[0] = 3
        path = self.play({READ: self.visible("LateTarget", lambda n: n == 3),
                          RETRY: self.visible("LateDescription", lambda n: n >= 2)})
        self.assertIn(CARDS[0], path)
        self.assertEqual(path[-1], START)
        self.assertEqual(self.controller.clicks, 1)
        self.assertEqual(self.controller.swipes, 0)

    def test_second_recognition_after_text_appears(self):
        self.controller.count = 2
        path = self.play({READ: self.visible("TargetRetry", lambda n: n == 2)})
        self.assertEqual(path[-1], START)
        self.assertNotIn(CARDS[1], path)
        self.assertEqual(self.controller.clicks, 1)

    def test_missing_first_card_does_not_turn(self):
        self.controller.count = 0
        path = self.play({}, False)
        self.assertNotIn(TURN, path)
        self.assertNotIn(EXIT, path)

    def test_missing_description_does_not_skip(self):
        self.controller.count = 2
        path = self.play({RETRY: OFF}, False)
        self.assertNotIn(CARDS[1], path)
        self.assertNotIn(TURN, path)

    def test_failed_first_swipe_retries_before_entering_page_two(self):
        self.controller.advance_after = 2
        path = self.play({READ: self.visible("PageTwo", lambda n: self.controller.swipes == 2)})
        self.assertEqual(self.controller.swipes, 2)
        self.assertEqual(path.count(SECOND), 1)
        self.assertIn(CARDS[5], path)
        self.assertEqual(path[-1], START)

    # 模型：GPT-6，思考强度：未知。即使已确认换页，首张点击那一帧也可能再次漏识。
    def test_page_two_card_miss_after_confirmation_retries(self):
        checks = []

        def icon_visible(n):
            checks.append(n)
            return n != 3

        first_card = self.visible("LateSecondPageIcon", icon_visible)
        path = self.play({READ: self.visible("SecondPageTarget", lambda n: self.controller.swipes > 0),
                          CARDS[5]: first_card})
        self.assertEqual(checks, [1, 2, 3, 4])
        self.assertIn(CARDS[5], path)
        self.assertEqual(path[-1], START)

    def test_single_page_returns_to_difficulty_without_faking_page_two(self):
        self.controller.advance_after = 99
        path = self.play({})
        self.assertEqual(self.controller.swipes, 2)
        self.assertNotIn(SECOND, path)
        self.assertEqual(path[-3:], [SAME, EXIT, BACK])

    def test_blank_after_swipe_fails_without_returning(self):
        self.controller.hide_until[1] = 1000
        path = self.play({}, False)
        self.assertNotIn(SECOND, path)
        self.assertNotIn(EXIT, path)

    def test_all_cards_in_order_then_confirm_return(self):
        self.controller.count = 5
        path = self.play({})
        self.assertEqual([n for n in path if n in CARDS], CARDS)
        self.assertEqual(path[-2:], [EXIT, BACK])

    # 模型：GPT-6，思考强度：未知。借用仓库内的真实中文模板，验证通用文字条件而不依赖本机字体。
    def test_native_description_ocr_before_retry(self):
        self.controller.show_text = True
        path = self.play({READ: self.visible("AfterOCR", lambda n: n == 2), RETRY: FAST,
                          CARDS[0]: {**FAST, "timeout": 2800}})
        self.assertIn(RETRY, path)
        self.assertEqual(path[-1], START)

    def with_rank(self, plant):
        source = ROOT / "assets/resource/task/fragment_ref/fragment_ref.json"
        options = jsonc.loads(source.read_text(encoding="utf-8"))["option"]
        rank = next(c for c in options["选择植物碎片_ref"]["cases"] if c["name"] == "跳过可升阶植物")
        return self.play({READ: FAST, **rank["pipeline_override"], PLANT: plant})

    def test_rank_option_keeps_target_without_badge_even_if_only_one_frame_matches(self):
        path = self.with_rank(self.visible("TargetOnce", lambda n: n == 1))
        self.assertIn(KEEP, path)
        self.assertEqual(path[-1], START)

    def test_full_rank_badge_only_skips_the_matching_card(self):
        self.controller.max_rank = True
        self.controller.count = 2
        path = self.with_rank(READY)
        self.assertEqual([n for n in path if n in CARDS], CARDS[:2])
        self.assertEqual(path.count(READ), 2)
        self.assertEqual(path.count(KEEP), 1)
        self.assertEqual(path[-1], START)


if __name__ == "__main__":
    unittest.main()

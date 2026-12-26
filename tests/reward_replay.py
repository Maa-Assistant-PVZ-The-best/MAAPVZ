"""验证免广告卡调度和每日奖励的延迟、空结果、操作失败路径。"""

# 模型：GPT-6，思考强度：未知
import unittest
from unittest.mock import patch

import jsonc
import numpy as np
from PIL import Image

from ad_card_replay import (
    CLICK, EMPTY, END, FAST, OFF, ROOT, SKIP, OfflinePipelineTest,
)

HOME = "定位_在主界面"
ENTRY = "有免广告卡_前置检查"
DISPATCH = "免广告卡_option节点"
DIAMONDS = "免广告卡_免费每日50钻"
OPEN = "执行每日50钻"
CLAIM = "领取钻石"
OK = "领取钻石_确定"
FIRST = "领取钻石_等待领取"
AGAIN = "领取钻石_等待下一次"
TREASURE = "幸运宝藏_确定"
WAIT = "幸运宝藏_等待领取"
TAKE = ["幸运宝藏_点击领取" + suffix for suffix in ("", "2", "3")]
RETURN = "幸运宝藏_点击返回"


class RewardReplay(OfflinePipelineTest):
    def play(self, entry, changes, *, success=True):
        self.controller.clicks = 0
        settings = {
            "定位_不在主界面": OFF, "定位_主界面_非主界面元素": OFF, HOME: END,
            ENTRY: FAST, DISPATCH: FAST, FIRST: FAST, AGAIN: FAST, OPEN: CLICK,
            SKIP: OFF, EMPTY: OFF, OK: OFF, CLAIM: OFF,
            TREASURE: CLICK, WAIT: FAST, RETURN: FAST, **dict.fromkeys(TAKE, OFF),
            **changes,
        }
        # Maa 6 的超时记录没有节点名，只比较实际进入的分支。
        return [node.name for node in self.trace(entry, settings, success=success) if node.name]

    # 模型：GPT-6，思考强度：未知。仅拼入四个真实图标，整屏主页模板在该画面上无法命中。
    def test_partial_home_runs_enabled_tasks_before_finishing(self):
        frame = self.controller.screencap()
        for i, name in enumerate(("panni_free/商店", "general/home/日常", "pair_duel/竞技", "detection_order/植物")):
            with Image.open(ROOT / "assets/resource/image" / (name + ".png")) as img:
                data = np.asarray(img.convert("RGB"))[:, :, ::-1]
            h, w = data.shape[:2]
            x = 520 + i * 162
            frame[611:611+h, x:x+w] = data
        config = ROOT / "assets/resource/task/video_card/video_card.json"
        options = jsonc.loads(config.read_text(encoding="utf-8"))["option"]
        selected = {}
        for key in ("每日免费五十钻", "超z钥匙"):
            yes = next(case for case in options[key]["cases"] if case["name"] == "Yes")
            selected.update({n: {**FAST, **v} for n, v in yes["pipeline_override"].items()})
        keys = "免广告卡_超z钥匙_点击竞技"
        with patch.object(self.controller, "screencap", return_value=frame):
            path = self.play(ENTRY, {**selected, HOME: FAST, keys: END})
        self.assertEqual(path, [ENTRY, DISPATCH, DIAMONDS, OPEN, FIRST, ENTRY, DISPATCH, "免广告卡_超z钥匙", keys])
        self.assertEqual(self.controller.clicks, 1)

    def test_delayed_ad_menu_and_all_five_diamonds(self):
        # 模型：GPT-6，思考强度：未知。第二轮起也要重试；卡片用完前不应提前回主页。
        path = self.play(ENTRY, {
            DISPATCH: self.visible("LateMenu", lambda n: n >= 2),
            DIAMONDS: {**FAST, "enabled": True},
            CLAIM: self.visible("LateClaim", lambda n: n % 3 == 0),
            OK: self.visible("Claimed", lambda n: self.controller.clicks % 2 == 0),
        })
        self.assertEqual(path, [ENTRY, DISPATCH, DIAMONDS, OPEN, FIRST]
                         + [CLAIM, OK, AGAIN] * 5 + [ENTRY, DISPATCH, HOME])
        self.assertEqual(self.controller.clicks, 11)

    def test_no_home_or_options(self):
        self.assertEqual(self.play(ENTRY, {}), [ENTRY, DISPATCH, HOME])
        path = self.play(ENTRY, {DISPATCH: OFF, DIAMONDS: {**FAST, "enabled": True}}, success=False)
        self.assertNotIn(HOME, path)

    # 模型：GPT-6，思考强度：未知。跳回时不能漏掉已勾选的子任务。
    def test_home_icons_behind_popup(self):
        popup = "定位_主界面_非主界面元素"
        path = self.play(ENTRY, {
            popup: {**self.visible("Overlay", lambda n: n == 1), "next": []},
            DIAMONDS: {**FAST, "enabled": True}, OPEN: END,
        })
        self.assertEqual(path, [ENTRY, popup, DISPATCH, DIAMONDS, OPEN])

    def test_each_lucky_treasure_slot_can_appear_late(self):
        for i, name in enumerate(TAKE):
            with self.subTest(slot=i):
                path = self.play(TREASURE, {
                    name: self.visible("LateTreasure" + str(i), lambda n: n == 3),
                    "幸运宝藏_跳过": END,
                })
                self.assertEqual(path, [TREASURE, WAIT, name, "幸运宝藏_跳过"])
                self.assertEqual(self.controller.clicks, 2)

    def test_empty_lucky_treasure_polls_before_leaving(self):
        calls = []
        path = self.play(TREASURE, {TAKE[0]: self.visible("EmptyTreasure", calls.append)})
        self.assertGreaterEqual(len(calls), 3)
        self.assertEqual(path, [TREASURE, WAIT, RETURN, HOME])
        self.assertEqual(self.controller.clicks, 1)

    def test_box_close_button_must_not_preempt_late_reward(self):
        # 模型：GPT-6，思考强度：未知。关闭按钮始终可见，免费标志延迟或本轮没有免费机会。
        for i, kind in enumerate(("普通", "稀有", "装扮")):
            box = f"潘妮秘宝_{kind}宝物"
            wait, close = box + "_等待开启", box + "_关闭"
            check = box + ("_领取" if kind == "装扮" else "_检查有无免费开启")
            opened = "潘妮秘宝_装扮宝箱_确定" if kind == "装扮" else box + "_免费开启_点击开启"
            for late in (True, False):
                with self.subTest(box=kind, late=late):
                    path = self.play(box, {
                        box: CLICK, wait: FAST, close: {**CLICK, "next": []},
                        check: self.visible(f"FreeBox{i}{late}", lambda n: late and n >= 3),
                        opened: END,
                    })
                    self.assertEqual(path, [box, wait] + ([check, opened] if late else [close]))

    # 模型：GPT-6，思考强度：未知。免广告卡下两种宝箱与免费任务分开验证。
    def test_ad_card_chest_waits_for_action(self):
        wait = "潘妮秘宝_免广告卡_等待领取"
        claim = "潘妮秘宝_免广告卡_普通宝物_领取"
        close = "潘妮秘宝_免广告卡_普通宝物_关闭"
        for i, kind in enumerate(("普通", "装扮")):
            box = f"潘妮秘宝_免广告卡_{kind}宝物"
            with self.subTest(box=kind):
                path = self.play(box, {
                    box: CLICK, wait: FAST, close: END,
                    claim: {**self.visible(f"DelayedAdBox{i}", lambda n: n >= 3), "next": []},
                })
                self.assertEqual(path, [box, wait, claim])
                self.assertEqual(self.controller.clicks, 2)

    def test_failed_click_does_not_turn_into_empty_rewards(self):
        with patch.object(self.controller, "click", return_value=False):
            for name in (OPEN, OK, TREASURE, "幸运宝藏_点击幸运宝藏", "潘妮秘宝_普通宝物"):
                with self.subTest(entry=name):
                    self.assertEqual(self.play(name, {name: CLICK}, success=False), [name])


if __name__ == "__main__":
    unittest.main()

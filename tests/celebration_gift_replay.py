"""庆典礼包离线回放。Maa 原生 OCR 识别模拟价格，控制器只记录点击。"""

# 模型：GPT-6，思考强度：未知
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ad_card_replay import CLICK, END, FAST, OFF, OfflinePipelineTest


ENTRY = "庆典礼包_前置检查"
GO = "庆典礼包_立刻前往"
PRICE = "庆典礼包_购买免费礼包"
BLOCK = "庆典礼包_拦截可疑弹窗"
BUTTON = "庆典礼包_弹窗确定"
CONFIRM = "庆典礼包_确认免费领取"
REWARD = "庆典礼包_领取成功"
CLAIMED = "庆典礼包_已领取"
BACK = "庆典礼包_关闭或返回"
WAIT = "庆典礼包_等待通讯"
CLEAR = "庆典礼包_通讯结束"
HOME = "定位_在主界面"


def price_frame(price, center=(343, 366)):
    # 模型：GPT-6，思考强度：未知。用 Pillow 内置数字字体和四笔“元”生成样本，CI 不需要安装中文字体。
    image = Image.new("RGB", (1280, 720), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=31)
    x, y = center
    x += round((draw.textlength(price, font=font) - 26) / 2)
    draw.text((x - 2, y), price, fill="black", font=font, anchor="rm", stroke_width=1)
    for line in [
        [(3, -10), (21, -10)], [(1, -3), (23, -3)],
        [(8, -3), (7, 5), (1, 11)], [(16, -3), (16, 9), (22, 9), (23, 5)],
    ]:
        draw.line([(x + a, y + b) for a, b in line], fill="black", width=3)
    return np.asarray(image).copy()


class CelebrationGiftReplay(OfflinePipelineTest):
    def play(self, changes, success, entry=GO):
        overrides = {
            GO: {**CLICK, "action": "DoNothing"}, PRICE: CLICK, BUTTON: OFF, WAIT: OFF,
            BLOCK: OFF, CONFIRM: OFF, REWARD: OFF, CLAIMED: OFF, BACK: OFF, HOME: END,
        }
        self.controller.clicks = 0
        path = [n.name for n in self.trace(entry, {**overrides, **changes}, success=success)]
        self.assertEqual(HOME in path, success, path)
        return path

    def test_only_whole_zero_price_can_be_clicked(self):
        for price in ("0", "10", "20", "100", "1.0", "1     0"):
            with self.subTest(price=price), patch.object(self.controller, "screencap", return_value=price_frame(price)):
                free = price == "0"
                path = self.play({PRICE: FAST, REWARD: CLICK}, success=free)
                self.assertEqual(PRICE in path, free)
                self.assertEqual(self.controller.clicks, 2 if free else 0)

    def test_popup_rechecks_free_price_before_confirmation(self):
        # 模型：GPT-6，思考强度：未知。仅模拟上方“确定”可见，保留同一帧中两个实际 OCR 价格检查。
        for price in ("0", "10", "1     0", ""):
            frame = price_frame(price, center=(640, 328)) if price else self.controller.screencap()
            with self.subTest(price=price), patch.object(self.controller, "screencap", return_value=frame):
                free = price == "0"
                path = self.play({
                    BUTTON: CLICK, BLOCK: FAST, CONFIRM: {**FAST, "target": [640, 542]},
                    REWARD: self.visible("GiftReward" + price, lambda _: self.controller.clicks == 2),
                }, success=free)
                self.assertEqual(CONFIRM in path, free)
                self.assertEqual(self.controller.clicks, 3 if free else 1)
                if price and not free:
                    self.assertIn(BLOCK, path)

    def test_delayed_confirmation_and_delayed_reward(self):
        path = self.play({
            CONFIRM: self.visible("GiftDelayedConfirm", lambda n: n >= 3),
            REWARD: self.visible("GiftDelayedReward", lambda n: self.controller.clicks == 2 and n >= 6),
        }, success=True)
        self.assertEqual(path, [GO, PRICE, CONFIRM, REWARD, HOME])
        self.assertEqual(self.controller.clicks, 3)

    def test_missing_popup_or_missing_reward_does_not_finish(self):
        for confirm in (OFF, CLICK):
            with self.subTest(confirm=confirm):
                # 模型：GPT-6，思考强度：未知。空白帧上保留真正的成功判据，防止无条件成功分支回归。
                path = self.play({CONFIRM: confirm, REWARD: FAST, CLAIMED: FAST}, success=False)
                self.assertNotIn(REWARD, path)
                self.assertEqual(self.controller.clicks, 1 if confirm == OFF else 2)

    def test_explicit_claimed_marker_avoids_purchase(self):
        path = self.play({CLAIMED: {**FAST, "recognition": "DirectHit"}}, success=True)
        self.assertEqual(path, [GO, CLAIMED, HOME])
        self.assertEqual(self.controller.clicks, 0)

    def test_stuck_loading_never_clicks_through(self):
        path = self.play({WAIT: {**FAST, "recognition": "DirectHit"}, CLEAR: OFF}, success=False)
        self.assertNotIn(PRICE, path)
        self.assertEqual(self.controller.clicks, 0)

    # 模型：GPT-6，思考强度：未知。模拟上次任务留下的确认框，启动和退出时都不能进入通用全屏点击。
    def test_stale_dialog_at_start_cannot_confirm(self):
        path = self.play({
            ENTRY: FAST, "庆典礼包_点击入口": OFF, "导航_庆典礼包": {**FAST, "action": "DoNothing"},
            "定位_全局_确定": {**CLICK, "max_hit": 1}, "定位_不在主界面": {**FAST, "max_hit": 1},
            "定位_主界面_非主界面元素": OFF, HOME: self.visible("GiftNotHome", lambda _: False),
        }, success=False, entry=ENTRY)
        self.assertNotIn("定位_全局_确定", path)
        self.assertEqual(self.controller.clicks, 0)

    def test_return_only_uses_close_or_back(self):
        path = self.play({
            REWARD: CLICK, BACK: FAST, "返回主界面_关闭按钮": self.visible("GiftClose", lambda n: n == 1),
            "定位_全局_确定": {**CLICK, "max_hit": 1},
        }, success=True)
        self.assertEqual(path, [GO, PRICE, REWARD, BACK, HOME])
        self.assertEqual(self.controller.clicks, 3)


if __name__ == "__main__":
    unittest.main()

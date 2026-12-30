"""坚不可摧布阵时短暂打开充值面板。只允许点击入口与已识别的关闭键。"""

import time

import numpy as np

from ..AutoPlay.battle.operations import short_tap
from ..AutoPlay.core.common import AutoPlayError, check_stop, ocr_text, screencap


def _panel_visible(img):
    # 关闭键正好盖住「开始战斗」。必须同时看到暗下来的充值键、绿色标题栏和橙色白叉。
    center = img.shape[1] // 2
    if img[14:60, -235:-151, 1].mean() > 90:
        return False
    header = img[107:163, center - 180:center + 180]
    if header[:, :, 1].mean() < 165 or header[:, :, 0].mean() > 90:
        return False
    icon = img[85:142, -253:-195]
    blue, green, red = icon.astype(np.int16).transpose(2, 0, 1)
    orange = (red > 180) & (red > blue + 80) & (red > green + 26)
    return orange.mean() > .23 and (icon.min(axis=2) > 180).mean() > .075


def _board_visible(img):
    # 充值键恢复亮绿，紫色开战按钮重新可见，才允许点卡或格子。
    button = img[92:134, -185:-94].mean(axis=(0, 1))
    return img[14:60, -235:-151, 1].mean() > 140 and button[0] > 65 and button[0] > button[1] + 20


class RechargePause:
    def __init__(self, context, ctl, before, hold_ms):
        self.context, self.ctl = context, ctl
        self.width = before.shape[1]
        self.hold_ms = hold_ms
        self.verified = False
        roi = [self.width - 245, 2, 107, 70]
        if not _board_visible(before) or "充值" not in "".join(ocr_text(context, before, roi).split()):
            raise AutoPlayError("没有确认布阵页充值键，未开始种植")

    def _wait(self, matches, message):
        end = time.monotonic() + 2
        while time.monotonic() < end:
            check_stop(self.context)
            frame = screencap(self.ctl)
            if frame.shape[:2] != (720, self.width):
                raise AutoPlayError("布阵中分辨率发生变化，已停止操作")
            if matches(frame):
                return frame
            time.sleep(.005)
        raise AutoPlayError(message)

    def __call__(self):
        short_tap(self.context, self.ctl, (self.width - 195, 38), self.hold_ms)
        panel = self._wait(_panel_visible, "未确认充值面板或关闭键，已停止操作")
        if not self.verified:
            title = ocr_text(self.context, panel, [self.width // 2 - 152, 87, 310, 91])
            if "购买钻石" not in "".join(title.split()):
                raise AutoPlayError("未确认购买钻石面板，请手动关闭弹窗")
            self.verified = True
        short_tap(self.context, self.ctl, (self.width - 224, 111), self.hold_ms)
        self._wait(_board_visible, "未确认充值面板已关闭，已停止选卡和种植")

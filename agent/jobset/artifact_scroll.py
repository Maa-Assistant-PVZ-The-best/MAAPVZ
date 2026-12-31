"""无尽神器卡条的单次拖动与边界判断。找卡、核对描述和装备仍由 Pipeline 负责。"""

import time

import numpy as np
from maa.pipeline import JWaitFreezes

from agent import task_diagnostics as diag


ANCHOR = "无尽神器翻页"
FORWARD = "无尽挑战_选择神器_滑动"
BACK = "无尽挑战_选择神器_回滑"
RETRY = "无尽挑战_选择神器_重试"
MISSING = "无尽挑战_神器_未找到"
ROW = (282, 196, 718, 100)  # 1280×720，只取卡面，排除标题、详情文字和弹窗边框


def _row(controller):
    image = controller.post_screencap().wait().get()
    x, y, w, h = ROW
    if image is None or image.shape[0] < y + h or image.shape[1] < x + w:
        return None
    # 保留逐像素横坐标。横向抽样会丢失回弹结束后的几像素偏差。
    row = image[y:y+h:4, x:x+w, :3].mean(axis=2).astype(np.int16)
    return row if row.std() >= 10 else None


def _same_position(a, b):
    """比较整排卡面，允许停稳后有 3 像素以内的水平偏差。"""
    return any(np.abs(a[:, 4:-4:3] - b[:, 4+dx:-4+dx:3]).mean() < 7
               for dx in range(-3, 4))


def _settled_row(context):
    """精确静止检测超时后，再用卡面位置确认一次，保留本页的找卡机会。"""
    tasker = context.tasker
    controller = tasker.controller
    stable = context.wait_freezes(wait_freezes_param=JWaitFreezes(
        target=ROW, time=400, rate_limit=80, threshold=0.99, timeout=3000))
    if tasker.stopping:
        return None
    first = _row(controller)
    if stable or first is None:
        return first
    # 末页回弹尾段仍有微移。两次都和同一帧比较，避免慢速滑动逐帧累积偏差。
    for _ in range(2):
        time.sleep(0.2)
        if tasker.stopping:
            return None
        current = _row(controller)
        if current is None or not _same_position(first, current):
            return None
    diag.record("JobSet", "神器列表超时后确认停稳")
    return current


def _drag_distance(before, held, reverse):
    """在手指移动方向上匹配卡面，返回跟手的像素数。静止截图的最佳位移为零。"""
    if reverse:
        before, held = before[:, ::-1], held[:, ::-1]
    # 手势长 259px。只比较每种位移下都还在视口内的部分，不让露出的空白影响匹配。
    cols = np.arange(300, before.shape[1] - 12, 6)
    offsets = np.arange(301)
    samples = held[:, cols[None, :] - offsets[:, None]]
    error = np.abs(samples - before[:, None, cols]).mean(axis=(0, 2))
    best = int(error.argmin())
    return best if error[best] < 12 else None


class ArtifactScroll:
    """一次换神器使用一个实例。换向清空端点证据，异常退出不算找完整轮。"""

    def __init__(self):
        self.direction = None
        self.edge = None
        self.stalled = 0
        self.started = 0.0

    @staticmethod
    def _drag(tasker, controller, reverse):
        start, end = (484, 743) if reverse else (743, 484)
        if not controller.post_touch_down(start, 239).wait().succeeded:
            raise RuntimeError("按下失败")
        try:
            for i in range(1, 9):
                if tasker.stopping:
                    return None
                x = round(start + (end - start) * i / 8)
                if not controller.post_touch_move(x, 239).wait().succeeded:
                    raise RuntimeError("拖动失败")
                time.sleep(0.025)
            # 松手后可能立即回弹，须在按住期间采样。
            time.sleep(0.35)
            if tasker.stopping:
                return None
            return _row(controller)
        finally:
            if not controller.post_touch_up().wait().succeeded:
                raise RuntimeError("松手失败")

    def _at_edge(self, before, held, settled, reverse):
        if not _same_position(before, settled):
            # 最后一次即使只前进了一小段，也必须把新露出的卡交给模板识别。
            self.edge = None
            self.stalled = 0
            return False
        distance = _drag_distance(before, held, reverse) if held is not None else None
        if distance is None or distance < 8:
            # 静止画面、触摸未生效、丢帧均不能证明已经到头。
            self.edge = None
            self.stalled += 1
            return False
        self.stalled = 0
        confirmed = self.edge is not None and _same_position(self.edge, settled)
        self.edge = settled
        return confirmed

    def step(self, context, node):
        if node not in (FORWARD, BACK):
            return False
        if node != self.direction:
            self.direction = node
            self.edge = None
            self.stalled = 0
            self.started = time.monotonic()
        # 计时仅防异常画面无限滚动，超时不会触发换向或“已找完”的提示。
        if time.monotonic() - self.started > 90:
            diag.record("JobSet", "神器列表滑动超时")
            return False
        tasker = context.tasker
        controller = tasker.controller
        reverse = node == BACK
        try:
            before = _row(controller)
            if before is None or tasker.stopping:
                return False
            held = self._drag(tasker, controller, reverse)
            if tasker.stopping:
                return False
            # 松手后留出回弹启动时间，再要求卡条连续停稳，不能用拖动中的暂停帧。
            time.sleep(0.15)
            settled = _settled_row(context)
            if settled is None or tasker.stopping:
                if not tasker.stopping:
                    diag.record("JobSet", "神器列表未停稳")
                return False
            if self._at_edge(before, held, settled, reverse):
                diag.record("JobSet", "神器列表回弹确认")
                return context.set_anchor(ANCHOR, MISSING if reverse else RETRY)
            if self.stalled >= 3:
                diag.record("JobSet", "神器列表连续未跟手")
                return False
            return True
        except Exception:
            diag.record("JobSet", "神器列表拖动异常")
            return False

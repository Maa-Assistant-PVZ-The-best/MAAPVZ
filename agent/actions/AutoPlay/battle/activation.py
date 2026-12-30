"""传送带手动植物的定期开火，复用来卡和结算轮询已有的截图。"""

import time
from collections import deque
from itertools import islice

from ..core.common import AutoPlayError, box_center, check_stop, mean_brightness
from . import modes, operations
from .jester import JesterGuard
from .rail import RailMoves


_INTERVAL = .35
_FINGERS = 5
_HOLD_MS = 32


def _active_belt(context, img):
    if img is None or img.shape[:2] != (720, 1280) or not modes.belt_visible(img):
        return False
    pause = modes.recognized_button(context, img, "通用_重开_暂停")
    if not pause:
        return False
    # 暂停、退出和购买小推车弹窗后面仍可匹配暂停键。
    # 钟声十二响实测亮度约 157，遮罩下不超过 112。
    x, y = pause
    return mean_brightness(img, (x - 26, y - 26, 52, 52)) >= 135


class Activation:
    """每局仅记录配置植物已尝试部署的位置，不预点作业中尚未执行的格子。"""

    def __init__(self, context, job, board):
        self.context = context
        recognize = job["battle"]["recognize"]
        self._plants = frozenset(recognize.get("activate_plants", ()))
        self._guard = JesterGuard(2 * _INTERVAL) if recognize.get("avoid_jesters") else None
        routes = recognize.get("rail_moves")
        self._rails = RailMoves(routes, board) if routes else None
        self._targets = self._guard or (JesterGuard(0) if routes else None)
        self._board = board
        self._points = deque()
        self._next = 0.0

    def deployed(self, name, cell):
        if name not in self._plants:
            return
        rect = self._board.get(tuple(cell))
        if not rect:
            raise AutoPlayError(f"手动植物落点不在棋盘内：{cell}")
        point = box_center(rect)
        if point not in self._points:
            self._points.appendleft(point)

    def tick(self, img):
        """优先处理新落点，一帧最多一批原地短按，剩余位置留给下一轮。"""
        if not self._points or time.monotonic() < self._next:
            return False
        check_stop(self.context)
        if not _active_belt(self.context, img):
            return False
        if self._rails and self._rails.move(self.context, img, self._points, self._targets, time.monotonic()):
            return True
        candidates = list(islice(self._points, _FINGERS))
        self._points.rotate(-len(candidates))
        now = time.monotonic()
        points = {}
        for point in candidates:
            if self._guard and not self._guard.can_fire(img, point, now):
                continue
            points[f"开火{len(points)}"] = point
        if not points:
            self._next = now + _INTERVAL
            return False
        fingers = ";".join(f"{name},{name},{_HOLD_MS}" for name in points)
        operations.batch(self.context, f"multi:({fingers})", points)
        self._next = time.monotonic() + _INTERVAL
        return True

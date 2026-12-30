"""传送带矿车与冰冻生菜的条件动作。移动路线由作业提供。"""

import time

try:
    import cv2
except ImportError:  # Android agent 不带 OpenCV，相关策略退化为不拦截
    cv2 = None

from ..core.common import box_center, log
from . import operations
from .jester import _imp_x, _jester_x


class RailMoves:
    """一条路线每局只执行一次。按炮位和可见目标触发，避免反复拖车。"""

    def __init__(self, moves, board):
        def point(cell):
            return box_center(board[tuple(cell)])
        self.routes = [
            (point(m["from"]), point(m["to"]), point(m["after"]) if "after" in m else None)
            for m in moves
        ]

    def move(self, context, img, points, guard, now):
        if cv2 is None:
            return False
        for route in self.routes:
            src, dst, after = route
            if src not in points or dst in points:
                continue
            if after is not None:
                if after not in points:
                    continue
            else:
                # 在目标行发现近身小鬼或可开火目标时调炮支援。
                x, y = dst
                top = max(70, y - 117)
                lane = cv2.cvtColor(img[top:y+15, max(0, x-137):], cv2.COLOR_BGR2HSV)
                if _imp_x(lane, y - top) is None and not guard.can_fire(img, dst, now):
                    continue
            ms = 220 if abs(src[1] - dst[1]) > 120 else 160
            operations.batch(context, f"swipe:原位,目标,{ms}", {"原位": src, "目标": dst})
            points.remove(src)
            points.appendleft(dst)
            self.routes.remove(route)
            log(f"矿车换轨 {src} → {dst}")
            return True
        return False


class JesterFreeze:
    """优先冻住最靠近后排的小丑，未识别时使用作业的生菜预设落点。"""

    def __init__(self, board):
        self._board = board
        self._last = {}

    def target(self, img):
        if cv2 is None:
            return None
        now = time.monotonic()
        candidates = []
        for row in range(1, 6):
            if now - self._last.get(row, 0) < 3:
                continue
            left, y = box_center(self._board[row, 1])
            step = box_center(self._board[row, 2])[0] - left
            top = max(70, y - 117)
            x = _jester_x(cv2.cvtColor(img[top:y+14, 620:], cv2.COLOR_BGR2HSV), y-top)
            if x is None:
                continue
            col = max(2, min(9, 1 + round((x+620-left-25) / step)))
            # 第六列给编钟，第二至四路的轨道不能直接种生菜。
            if col == 6:
                col = 5 if row in (1, 5) else 7
            if col <= 5 and row in (2, 3, 4):
                continue
            candidates.append((x, row, col))
        if candidates:
            _, row, col = min(candidates)
            self._last[row] = now
            return row, col
        return None

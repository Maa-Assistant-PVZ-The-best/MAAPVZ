"""回忆之旅局内的免费能量豆。拾取仍由全屏拾取动作负责。"""

import time
from collections import deque

from ..core.common import AutoPlayError, check_stop, log, point_brightness
from ..parsing.job import DEFAULT_RECOGNIZE
from . import modes
from .activation import _active_belt


def _active_cards(context, img):
    """固定卡组与选卡关没有传送带。核对阳光图标、蓝豆按钮及无遮挡的暂停键。"""
    # 第 2、6、8 天实测左上太阳的亮黄色占 42% 以上。选卡和进场动画中没有该图标。
    b, g, r = img[10:55, 15:58].astype("int16").transpose(2, 0, 1)
    if ((r > 200) & (g > 165) & (g - b > 40)).mean() < .25:
        return False
    # 确认拖动起点是蓝色按钮中的黄色闪电，避免将场景装饰当成豆槽。
    b, g, r = img[669:697, 466:496].astype("int16").transpose(2, 0, 1)
    if (((r > 185) & (g > 140) & (b < 80)).mean() < .04
            or ((b > 150) & (g > 115) & (b - r > 50) & (g - r > 40)).mean() < .40):
        return False
    pause = modes.recognized_button(context, img, "通用_重开_暂停")
    return bool(pause and point_brightness(img, *pause, r=26) >= 135)


def _blue_beans(img):
    """蓝豆从第一格开始填充。只使用实测过的默认豆槽位置和亮度阈值。"""
    from .battle import count_beans

    if img is None or img.shape != (720, 1280, 3):
        return 0
    x, y = DEFAULT_RECOGNIZE["bean_points"][0]
    if point_brightness(img, x, y, 5) < DEFAULT_RECOGNIZE["bean_brightness"]:
        return 0
    b, g, r = img[y-5:y+5, x-5:x+5].astype("int16").transpose(2, 0, 1)
    # 第 3 天开场闪光会使其他空槽短暂变亮。第一格有豆时青蓝像素约占 55%。
    blue = (b > 135) & (g > 100) & (b - r > 45) & (g - r > 40)
    if blue.mean() < .40:
        return 0
    return count_beans(img, DEFAULT_RECOGNIZE)


class Feeding:
    """只向本局尝试过种植的格子拖豆，按作业给定的顺序轮换。"""

    def __init__(self, context, job, board):
        self.context = context
        self._board = board
        gameplay = job["level"]["gameplay"]
        if gameplay == "传送带":
            self._active = _active_belt
        elif gameplay in ("常规", "部分锁卡", "固定卡组"):
            self._active = _active_cards
        else:
            raise AutoPlayError(f"当前玩法「{gameplay}」不支持自动喂豆")
        self._targets = deque(tuple(cell) for cell in job["battle"]["recognize"].get("feed_cells", ()))
        if any(cell not in board for cell in self._targets):
            raise AutoPlayError("自动喂豆目标超出棋盘")
        self._placed = set()
        self._candidate = None
        self._next = 0.0

    def deployed(self, name, cell):
        position = tuple(cell)
        if position in self._targets:
            self._placed.add(position)

    def tick(self, img):
        """复用战斗轮询的两次截图，亮度、颜色、豆数及战斗界面均稳定后才拖动。"""
        now = time.monotonic()
        if not self._placed or now < self._next:
            return False
        check_stop(self.context)
        count = _blue_beans(img)
        if not count or not self._active(self.context, img):
            self._candidate = None
            return False
        if not self._candidate or self._candidate[0] != count or now - self._candidate[1] > 2.5:
            self._candidate = (count, now)
            return False
        if now - self._candidate[1] < .15:
            return False

        from .battle import _drag_to_cell

        while self._targets[0] not in self._placed:
            self._targets.rotate(-1)
        target = self._targets[0]
        self._candidate = None
        check_stop(self.context)
        _drag_to_cell(self.context, DEFAULT_RECOGNIZE["bean_point"], self._board, target, 100)
        self._targets.rotate(-1)
        self._next = time.monotonic() + 1.5
        log(f"检测到 {count} 颗蓝豆，尝试喂给 {target[0]} 行 {target[1]} 列")
        return True

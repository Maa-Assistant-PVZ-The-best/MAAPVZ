"""传送带的边路留卡。只用本轮已有的棋盘截图，不阻塞其他植物。"""

import time

from ..core.common import box_center, log


def _has_mower(img, y):
    # 车身红色，车出发后的雪地和轮印不计入。
    b, g, r = img[y-20:y+37, 340:417].astype("int16").transpose(2, 0, 1)
    return ((r > 100) & (r-g > 52) & (r-b > 44)).sum() >= 400


def _danger(img, y):
    """区分红背白腹的冰鼬与普通橙色目标。"""
    b, g, r = img[y-39:y+40, 530:935].astype("int16").transpose(2, 0, 1)
    red = (r > 135) & (r-g > 75) & (r-b > 72) & (g < 119) & (b < 119) & (abs(b-g) < 24)
    white = (r > 207) & (g > 184) & (b > 155) & (r-b > 12)
    weasels = (red[:-7] & white[7:]).sum() >= 80
    orange = ((r > 130) & (g > 45) & (g < 137) & (r-g > 50) & (b < 70)).sum()
    return bool(weasels), int(orange)


class FlankGuard:
    def __init__(self, settings, board):
        self.reserve = settings["reserve_plant"]
        self.wind = settings["wind_plant"]
        self.after = settings["after"]
        self.wind_column = settings["wind_column"]
        self.lanes = {r: box_center(board[r, 1])[1] for r in (1, 5)}
        self.guards = dict(zip(self.lanes, settings["guard_cells"]))
        self.absent = dict.fromkeys(self.lanes, 0)
        self.last_wind = dict.fromkeys(self.lanes, 0.)
        self.placed = 0

    def _blow(self, hit, row, now):
        self.last_wind[row] = now
        return hit, (row, self.wind_column)

    def choose(self, img, hits):
        """返回命中卡和可选的替代落点。保留卡不消耗作业步骤。"""
        now = time.monotonic()
        reserve = [h for h in hits if h[0] == self.reserve]
        wind = [h for h in hits if h[0] == self.wind]
        for row in self.guards:
            self.absent[row] = 0 if _has_mower(img, self.lanes[row]) else self.absent[row] + 1
        if wind:
            risks = sorted(((*_danger(img, y), row) for row, y in self.lanes.items()), reverse=True)
            for weasels, _, row in risks:
                if weasels and now - self.last_wind[row] >= 2:
                    log(f"第 {row} 路发现冰鼬，优先使用{self.wind}")
                    return self._blow(wind[0], row, now)
        if reserve:
            row = next((r for r in self.guards if self.absent[r] >= 2), None)
            if row is not None:
                target = self.guards.pop(row)
                log(f"第 {row} 路小推车已出发，补防 {target}")
                return reserve[0], target
            if self.placed < self.after or len(reserve) > len(self.guards):
                self.placed += 1
                return reserve[0], None
        other = next((h for h in hits if h[0] not in (self.reserve, self.wind)), None)
        if other:
            return other, None
        if len(wind) > 1:
            for _, orange, row in risks:
                if (orange > 350 or len(wind) > 2) and now - self.last_wind[row] >= 6:
                    return self._blow(wind[0], row, now)
        return None, None

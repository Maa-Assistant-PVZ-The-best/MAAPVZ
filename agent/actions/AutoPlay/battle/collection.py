"""种植后与等待时共用无尽作业的全屏拾取组合动作。"""

import time

from agent.jobset import dsl
from ..core.common import log
from .operations import batch, generic_command, generic_step


def _gesture(rec, duration, offset_x=0):
    # 「捡豆」的滑动时长沿用通用动作表的默认值 300ms，五条阳光线由作业集统一维护。
    params = {} if duration is None else {"ms": duration}
    step = generic_step({"action": "bean", "params": params})
    # 旧调试作业可以自带轨迹，仍然一次提交所有触点。
    lanes = rec.get("collect_lanes")
    if lanes:
        duration = step["params"]["ms"]
        points, fingers = {}, []
        for i, (start, end) in enumerate(lanes):
            a, b = f"拾取起点{i}", f"拾取终点{i}"
            points[a], points[b] = start, end
            fingers.append(f"{a},{b},{duration}")
        return "multi:(" + ";".join(fingers) + ")", points

    command = generic_command(step)
    if offset_x:
        # 宽屏棋盘相对默认坐标平移，只覆盖本次组合动作使用的阳光线。
        points = {name: (point[0] + offset_x, point[1])
                  for name, point in dsl.load_coords().items()
                  if name.endswith(("阳光起始点", "阳光终点")) and name in command}
        return command, points
    return command, None


class Collector:
    def __init__(self, context, rec, *, offset_x=0):
        settings = rec.get("auto_collect") or {}
        self.context = context
        self.interval = settings.get("interval_ms", 1500) / 1000
        self.next_time = 0.0
        self.enabled = settings.get("enabled") is True
        if self.enabled:
            self.command, self.points = _gesture(rec, settings.get("duration_ms"), offset_x)
            self.collect_after = frozenset(settings.get("collect_after", ()))

    def _sweep(self, deadline=None):
        batch(self.context, self.command, self.points, deadline)
        self.next_time = time.monotonic() + self.interval

    def after_deploy(self, plant, deadline=None):
        """指定植物每次落点都拾取，不受空闲计时器限制。"""
        if self.enabled and plant in self.collect_after:
            self._sweep(deadline)
            log(f"{plant}落点后全屏拾取")

    def maybe(self):
        if self.enabled and time.monotonic() >= self.next_time:
            self._sweep()

"""Fairy Forest ranked Boss first-column evidence and fail-closed decision gate.

This module never emits input. A caller must supply calibrated zombie foot contacts,
rather than applying the gate to foreground/motion or treating a wide bounding box as feet.
"""
from __future__ import annotations
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class FootContact:
    # Coordinates identify the point on the lawn (bottom of the sprite), never its head.
    x: float
    y: float
    score: float
    kind: str = "zombie"


def first_column_bounds(grid):
    left_right = []
    ys = []
    for lane in range(1, 6):
        p, q = grid.cell_center(1, lane), grid.cell_center(2, lane)
        half = (q.x - p.x) / 2
        if not math.isfinite(half) or half <= 0:
            raise ValueError("unverified lawn column spacing")
        left_right.append((p.x - half, p.x + half))
        ys.append(p.y)
    if not all(math.isfinite(v) for v in ys) or not all(a < b for a,b in zip(ys,ys[1:])):
        raise ValueError("unverified lawn lane spacing")
    y_edges=[ys[0] - (ys[1]-ys[0])/2, *((a+b)/2 for a,b in zip(ys,ys[1:])),
             ys[-1]+(ys[-1]-ys[-2])/2]
    return tuple((left,right,y_edges[i],y_edges[i+1]) for i,(left,right) in enumerate(left_right))


class FirstColumnGate:
    """Two fresh matches in one lane, one recommendation per real attempt.

    It is read-only until a recognizer has been calibrated on independent positives
    and substitutes such as frogs, plants, mowers, bosses and particles.
    """
    def __init__(self, grid, *, min_score=.93, max_age=1.65,
                 max_restarts_per_level=2):
        self.bounds=first_column_bounds(grid)
        self.min_score=min_score
        self.max_age=max_age
        self.max_restarts_per_level=max_restarts_per_level
        self._attempt=None
        self._last=None
        self._previous={}
        self._issued=False
        self._issued_for_level={}

    def observe(self, *, level, attempt, frame_time, now, ranked, boss, battle,
                layout_verified, matches=()):
        key=(level,attempt)
        if key != self._attempt:
            self._attempt,self._last,self._previous,self._issued=key,None,{},False
        if (not (ranked and boss and battle and layout_verified) or not 1 <= level <= 149
                or self._issued or self._issued_for_level.get(level,0)>=self.max_restarts_per_level
                or not math.isfinite(frame_time) or not math.isfinite(now)
                or now < frame_time or now-frame_time > self.max_age):
            self._previous={}
            return None
        if self._last is not None and frame_time <= self._last:
            return None
        previous=self._previous if self._last is not None and frame_time-self._last<=self.max_age else {}
        self._previous,self._last={},frame_time
        for d in matches:
            if d.kind!="zombie" or not math.isfinite(d.score) or d.score < self.min_score:
                continue
            for lane,(left,right,top,bottom) in enumerate(self.bounds,1):
                if left<=d.x<right and top<=d.y<bottom:
                    for older in previous.get(lane,()):
                        if abs(d.x-older.x) <= (right-left)*.55 and abs(d.y-older.y)<= (bottom-top)*.35:
                            self._issued=True
                            self._issued_for_level[level]=self._issued_for_level.get(level,0)+1
                            return lane
                    self._previous.setdefault(lane,[]).append(d)
        return None

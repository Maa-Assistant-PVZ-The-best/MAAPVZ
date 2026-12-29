"""局内整卡识别。主选卡、预扫、补位和锁卡核验共用，不访问设备。"""

# 模型：GPT-6，思考强度：未知
from dataclasses import dataclass
from typing import Sequence

import numpy as np

from . import plant_match
from .catalog import plant_key, plant_template_index


DEFAULT_VERIFY_ROI = [258, 100, 312, 46]

# 1280×720 下左侧八个槽位的核对范围，保留整卡边缘余量。
DEFAULT_SLOT_ROI = [
    [4, 75, 125, 86],
    [5, 152, 126, 86],
    [1, 219, 126, 87],
    [3, 293, 126, 86],
    [4, 358, 125, 86],
    [5, 429, 126, 86],
    [3, 501, 126, 86],
    [4, 572, 126, 86],
]

GREEN_SEARCH_ROI = [134, 389, 606, 270]
GREEN_THRESHOLD = 0.90
DEFAULT_MAX_SLIDES = 40
DEFAULT_SWIPE = {"begin": [432, 640], "end": [432, 504], "duration": 400}
DEFAULT_FILL_POSITIONS = [
    [195, 437], [312, 439], [429, 439], [552, 439], [671, 428],
    [180, 507], [299, 504], [415, 505], [539, 502], [655, 505],
    [176, 583], [301, 583], [422, 581], [539, 581], [661, 583],
]


# 模型：GPT-6，思考强度：未知。单轮选卡使用同一份配置，避免多处传递易混淆的数值参数。
@dataclass(frozen=True)
class SelectionOptions:
    search_roi: Sequence[int]
    verify_roi: Sequence[int]
    swipe: dict
    backtop: dict
    threshold: float
    scales: Sequence[float]
    post_swipe_wait: int
    post_click_wait: int
    sim_threshold: float
    backoff_frames: int
    max_retry: int
    max_slides: int
    verify: bool


def visible_plant(image, name, roi):
    """预扫只定位可见的植物，正式点击仍由 SelectPlants 核验。"""
    templates = plant_template_index().get(plant_key(name))
    if not templates:
        return None
    return plant_match.find_best(image, templates, roi=roi, threshold=GREEN_THRESHOLD, scales=[1.0])


# 模型：GPT-6，思考强度：未知。禁用卡也能打开详情。共用原 AutoPlay 槽内区域变化判据。
def slot_changed(before, after, roi):
    x, y, w, h = map(int, roi)
    x, y = x + w // 8, y + h // 4
    area = np.s_[y:y + h // 2, x:x + 3 * w // 4]
    left, right = before[area], after[area]
    return (left.size > 0 and left.shape == right.shape
            and float(np.abs(left.astype(np.int16) - right).mean()) >= 15.0)


# ---- 位置否定记忆：判断一个卡位(topleft x,y,w,h)中心是否落在任一已否定框内 ----
def _center_in_any(box, rejected, tol=12):
    """box 中心点是否落在任一 rejected 框(容差 tol px)内。box: [x,y,w,h]"""
    if not rejected:
        return False
    cx = box[0] + box[2] // 2
    cy = box[1] + box[3] // 2
    for rb in rejected:
        rx, ry, rw, rh = rb[0], rb[1], rb[2], rb[3]
        if (rx - tol) <= cx <= (rx + rw + tol) and \
           (ry - tol) <= cy <= (ry + rh + tol):
            return True
    return False


# 模型：GPT-6，思考强度：未知
def choose_candidate(matches, threshold, rejected):
    """按分数顺序合并同卡的多张模板，排除已点错的位置，返回命中及去重后的候选数。"""
    seen = set()
    found = None
    for card in matches:
        if card["score"] < threshold:
            continue
        x, y, w, h = card["x"], card["y"], card["w"], card["h"]
        center = (round((x + w / 2) / 18), round((y + h / 2) / 18))
        if center in seen:
            continue
        seen.add(center)
        if found is None and not _center_in_any((x, y, w, h), rejected):
            found = card
    return found, len(seen)

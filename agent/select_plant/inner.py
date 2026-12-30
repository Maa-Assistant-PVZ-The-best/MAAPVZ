"""局内整卡识别。主选卡、预扫、补位和锁卡核验共用，不访问设备。"""

from dataclasses import dataclass
from typing import Sequence

import numpy as np

from . import plant_match
from .catalog import plant_key, plant_template_index
from .plant_names import plant_name_variants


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


# 单轮选卡使用同一份配置，避免多处传递易混淆的数值参数。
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
    detail_roi: Sequence[int] = ()
    slot_rois: Sequence = ()
    slot_xy: Sequence = ()
    fill_positions: Sequence = ()
    fill_gap_ms: int = 100


def bright_fill_points(image):
    """回顶后只快点费用数字亮白的卡。已选卡变暗，锁和禁用标记也会盖住费用。"""
    for i, point in enumerate(DEFAULT_FILL_POSITIONS):
        row, col = divmod(i, 5)
        x, y = 202 + 119 * col, 445 + 78 * row
        price = image[y:y + 26, x:x + 48, :3]
        if np.count_nonzero(price.min(axis=2) > 210) >= 60:
            yield point


def fill_name(title):
    """补位的标题沿用具名卡的 OCR 白名单，预留卡与已选卡按同一名称排除。"""
    candidates = plant_name_variants(title)
    if not candidates:
        return ""
    index = plant_template_index()
    return next((name for name in candidates if name in index), candidates[0])


def card_text_roi(title, detail):
    """一次读取卡名和禁用提示，两个区域仍分别按作业配置判定。"""
    x, y = min(title[0], detail[0]), min(title[1], detail[1])
    right = max(r[0] + r[2] for r in (title, detail))
    bottom = max(r[1] + r[3] for r in (title, detail))
    return x, y, right - x, bottom - y


def card_status(results, title_roi, detail_roi):
    """按识别框中心归属区分标题和说明，家族加成的「未解锁」不影响选卡。"""
    def inside(x, y, roi):
        return roi[0] <= x < roi[0] + roi[2] and roi[1] <= y < roi[1] + roi[3]

    title, best = "", -1.0
    # 旧作业可能覆盖整块详情，标题漏识别时仍只在上方两行判断是否解锁。
    family_y = detail_roi[1] + 80
    locked_y = None
    banned = False
    for item in results:
        box = item.box
        if box is None:
            continue
        x, y, w, h = (box.x, box.y, box.w, box.h) if hasattr(box, "x") else box
        cx, cy = x + w / 2, y + h / 2
        text = "".join(str(item.text or "").split())
        if inside(cx, cy, title_roi) and text and item.score > best:
            title, best = text, item.score
        if not inside(cx, cy, detail_roi):
            continue
        if "家族效果" in text:
            family_y = min(family_y, y)
        if "未解锁" in text:
            locked_y = cy if locked_y is None else min(locked_y, cy)
        if "不可以在此关" in text or "不可在此关" in text:
            banned = True
    return title, banned or (locked_y is not None and locked_y < family_y)


def visible_plant(image, name, roi):
    """预扫只定位可见的植物，正式点击仍由 SelectPlants 核验。"""
    templates = plant_template_index().get(plant_key(name))
    if not templates:
        return None
    return plant_match.find_best(image, templates, roi=roi, threshold=GREEN_THRESHOLD, scales=[1.0])


# 禁用卡也能打开详情。共用原 AutoPlay 槽内区域变化判据。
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

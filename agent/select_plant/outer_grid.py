"""无尽局外选卡的品质页签、卡片间隙和勾选标记识别。"""

# 模型：gpt-6.3-astra，思考强度：ultra
from functools import lru_cache
import re

import numpy as np

# 模型：GPT-6，思考强度：未知。支持运行时按包导入以及单独回放选卡截图。
if __package__:
    from .catalog import RESOURCE_DIR
    from .plant_lib import imread_any
    from .plant_match import ncc_fft
else:
    from catalog import RESOURCE_DIR
    from plant_lib import imread_any
    from plant_match import ncc_fft


LIMIT = 80


def parse_count(text):
    """只接受完整的选卡计数，防止把 10/80、80/80 读成 0/80。"""
    match = re.fullmatch(r"([0-9]{1,2})[/／]80", "".join((text or "").split()))
    if match and int(match[1]) <= LIMIT:
        return int(match[1])
    return None


def _bands(image):
    """沿每条扫描线统计横向纹理强度，在背景间隙分段，返回有卡面的区间。

    现有局外单卡截图宽高约 91～122 像素。允许裁边和少量图标遮挡，
    不预设列数或滚动后的起始行。间隙阈值仍待真机整屏验证。
    """
    diff = np.abs(np.diff(image.astype(np.int16), axis=1)).max(axis=2)
    texture = diff.clip(max=40).mean(axis=1)
    level = np.median(texture)
    if level < 3:
        return []
    active = np.flatnonzero(texture > level * 0.42)
    # 优先忽略卡面内的一两条细线。只有多张卡仍粘在一起时才试更窄的间隙。
    for gap in (3, 2, 1):
        parts = np.split(active, np.flatnonzero(np.diff(active) > gap) + 1)
        bands = [(int(p[0]), int(p[-1] + 1)) for p in parts if p.size and p[-1] - p[0] >= 24]
        if all(end - start <= 133 for start, end in bands):
            return bands
    return []


def _centers(bands, length, vertical):
    centers = []
    for start, end in bands:
        size = end - start
        # 模型：GPT-6，思考强度：未知
        # 列表内框与搜索区底边实测相距 17px，给上下留白各预留 24px。
        # 仅跳过贴边残行，内部短行仍按异常处理，以免漏掉勾选标记。
        if vertical and size < 88 and min(start, length - end) <= 24:
            continue
        # 整行已选时卡面变暗，可能只剩约 78 像素高的勾选标记。
        if not 70 <= size <= 133:
            return []
        centers.append((start + end) // 2)
    pitch = np.diff(centers)
    if len(pitch) and (pitch.min() < 91 or pitch.max() > 150 or np.ptp(pitch) > (24 if vertical else 16)):
        return []
    return centers


def _green(image):
    # 复用清空流程的绿勾轮廓。取颜色掩码，排除模板中随植物变化的暗底。
    b, g, r = image[::2, ::2, :3].astype(np.int16).transpose(2, 0, 1)
    # NCC 使用 8 位亮度范围进行低方差过滤。
    return ((g > 145) & (g - b > 110) & (g - r > 14)).astype(np.float32) * 255


# 模型：GPT-6，思考强度：未知
def active_tab(image, tabs):
    """选中页签向上凸起，文字上方有一条亮绿色底色。只接受唯一高亮。"""
    if image is None:
        return None
    active = None
    for name, (x, y) in tabs.items():
        if x < 44 or y < 25 or x + 44 > image.shape[1] or y >= image.shape[0]:
            return None
        band = _green(image[y-25:y-10, x-44:x+44])
        if np.count_nonzero(band) > band.size / 2:
            if active is not None:
                return None
            active = name
    return active


@lru_cache(maxsize=1)
def _check_mask():
    # 模型：GPT-6，思考强度：未知
    return _green(imread_any(RESOURCE_DIR / "image" / "endless" / "yes.png"))


def rows(image, roi):
    """按屏幕行、列顺序返回每一行未勾选坐标。空列表表示未定位到可靠网格。"""
    x, y, w, h = map(int, roi)
    if x < 0 or y < 0 or w < 1 or h < 1 or x + w > image.shape[1] or y + h > image.shape[0]:
        return []
    area = image[y:y + h, x:x + w, :3]
    xs = _centers(_bands(area.transpose(1, 0, 2)), w, False)
    ys = _centers(_bands(area), h, True)
    if len(xs) < 2 or not ys or xs[0] > 125 or w - xs[-1] > 125:
        return []

    # 一屏只计算一次相关图，保留全部勾选位置（包括翻页重叠行），不取单个最高分。
    mask = _check_mask()
    # 模型：GPT-6，思考强度：未知
    scores = ncc_fft(_green(area), mask)
    if scores is None:
        return []
    my, mx = np.nonzero(scores >= 0.63)
    mx, my = 2 * mx + mask.shape[1], 2 * my + mask.shape[0]
    return [[(x + cx, y + cy) for cx in xs
             if not np.any((np.abs(mx - cx) < 35) & (np.abs(my - cy) < 35))]
            for cy in ys]

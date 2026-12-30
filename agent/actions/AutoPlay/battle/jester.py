"""钟声十二响的椰子炮目标识别。只读取本轮战斗截图。"""

try:
    import cv2
except ImportError:  # Android agent 不带 OpenCV，相关策略退化为不拦截
    cv2 = None
import numpy as np


def _first_window(mask, width, minimum):
    """返回最靠左的达标窗口中心，排除散落的同色像素。"""
    width = min(width, mask.shape[1])
    counts = np.cumsum(np.r_[0, np.count_nonzero(mask, axis=0)])
    hits = np.flatnonzero(counts[width:] - counts[:-width] >= minimum)
    return int(hits[0]) + width // 2 if hits.size else None


def _jester_x(lane, y):
    if cv2 is None:
        return None
    # 先找最近一顶橙帽，再查右侧刚入场的半顶帽子。
    mask = cv2.inRange(lane[:y - 32], (7, 158, 153), (17, 255, 255))
    center = _first_window(mask, 75, 320)
    if center is None and cv2.countNonZero(mask[:, -42:]) >= 160:
        return mask.shape[1] - 21
    return center


def _imp_x(lane, y):
    if cv2 is None:
        return None
    # 小鬼红衣的色相跨越 HSV 的零点，排除最右侧的入场动画。
    body = lane[y - 22:y + 12, :-80][:, 45:395]
    if not body.size:
        return None
    red = cv2.inRange(body, (0, 143, 85), (4, 255, 190))
    red |= cv2.inRange(body, (174, 143, 85), (179, 255, 190))
    center = _first_window(red, 45, 120)
    return center + 45 if center is not None else None


def _other_target(lane, y):
    if cv2 is None:
        return False
    # 右端海盗炮的深灰炮管。空场提前开火可能在炮弹飞行时遇到新小丑。
    barrel = lane[max(0, y - 51):y - 10, -90:-15]
    if cv2.countNonZero(cv2.inRange(barrel, (0, 0, 14), (179, 62, 103))) >= 1200:
        return True
    # 灰绿色面部。录像里编钟的光圈最多命中 545 像素，近处海盗约 790。
    face = lane[max(0, y - 90):y - 5, :-80][:, 28:415]
    if not face.size:
        return False
    skin = cv2.inRange(face, (30, 23, 88), (57, 85, 185))
    return _first_window(skin, 45, 600) is not None


class JesterGuard:
    """按炮位独立防反弹，同路不同列看到的最近目标可能不同。"""

    def __init__(self, hold_seconds):
        self._hold_seconds = hold_seconds
        self._hold_until = {}

    def can_fire(self, img, point, now):
        if cv2 is None:
            return True
        x, y = point
        top = max(70, y - 117)
        if y - top <= 32 or x + 50 >= img.shape[1]:
            return False
        lane = cv2.cvtColor(img[top:y + 14, x:], cv2.COLOR_BGR2HSV)
        y -= top
        ice = cv2.inRange(lane[max(77 - top, y - 100):, 50:], (90, 210, 165), (105, 255, 255))
        if _first_window(ice, 108, 800) is not None:
            return True

        hat = _jester_x(lane, y)
        imp = _imp_x(lane, y)
        if hat is not None:
            # 转身时橙帽会短暂消失。只有更靠近炮口且留足间距的红衣小鬼可以先打。
            self._hold_until[point] = now + self._hold_seconds
            return imp is not None and hat - imp > 90
        if now < self._hold_until.get(point, 0):
            return False
        return imp is not None or _other_target(lane, y)

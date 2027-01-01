"""绿幕整卡的局部复核。选卡列表、左侧卡槽和传送带共用。"""

import numpy as np


# 固定卡组允许低至 0.70 的灰度分数，位置补偿只用于更明确的候选。
VERIFY_MIN = 0.70
REFINE_MIN = 0.80
COLOR_MIN = 0.80


def _unit(values):
    centered = values - values.mean()
    return centered / max(float(np.linalg.norm(centered)), 1e-6)


def _smooth(values):
    """横纵各用 [1, 2, 1] 加权，模拟截图缩放后的细节损失。"""
    padded = np.pad(values, 1)
    rows = padded[:-2] + 2 * padded[1:-1] + padded[2:]
    return rows[:, :-2] + 2 * rows[:, 1:-1] + rows[:, 2:]


def _chroma_pattern(values):
    """比较各像素的相对颜色，减少冷却遮罩、整体色偏和饱和度变化的影响。"""
    colors = values.reshape(-1, 3)
    chroma = colors - colors.mean(axis=1, keepdims=True)
    # 暗部限制增益，避免近黑像素的舍入误差被放大。
    chroma /= np.maximum(colors.max(axis=1, keepdims=True), 16.0)
    return _unit((chroma - chroma.mean(axis=0)).ravel())


class CardFace:
    """从模板的有效像素建立只读参照，忽略绿幕、费用、阶标等覆盖区。"""

    def __init__(self, gray, mask, bgr):
        self.visible = mask.astype(bool)
        self.ref = _unit(gray[self.visible])
        # 超装的细线缩放后容易丢失。仅取有效邻居的加权平均，避免绿幕混进卡面。
        smooth = _smooth(gray * mask)[self.visible] / _smooth(mask)[self.visible]
        self.smooth_ref = _unit(smooth)
        colors = bgr[self.visible].astype(np.float32)
        self.color_ref = _unit(colors.ravel())
        self.chroma_ref = _chroma_pattern(colors)
        self.color_strength = float(np.ptp(colors, axis=1).mean())
        for array in (self.visible, self.ref, self.smooth_ref, self.color_ref, self.chroma_ref):
            array.setflags(write=False)

    def _color_matches(self, bgr):
        if bgr.shape[:2] != self.visible.shape:
            # 自定义尺度只映射颜色采样点，沿用该尺度算出的灰度分数。
            h, w = self.visible.shape
            ys = ((np.arange(h) + .5) * bgr.shape[0] / h).astype(int)
            xs = ((np.arange(w) + .5) * bgr.shape[1] / w).astype(int)
            bgr = bgr[ys[:, None], xs]
        colors = bgr[..., :3][self.visible].astype(np.float32)
        # 灰色复制卡没有足够的颜色信息，保留灰度判断。
        if np.ptp(colors, axis=1).mean() <= self.color_strength * .25:
            return True
        if _unit(colors.ravel()) @ self.color_ref >= COLOR_MIN:
            return True
        return _chroma_pattern(colors) @ self.chroma_ref >= COLOR_MIN

    def score(self, gray, bgr, initial=None):
        """对齐一个整卡窗口。已有 FFT 分数时直接复用，传送带在固定位置算分。"""
        score = float(_unit(gray[self.visible]) @ self.ref) if initial is None else initial
        if score < VERIFY_MIN:
            return score
        # 寒冰菇与烈焰菇等卡片的灰度轮廓接近，颜色不符时不做偏移补偿。
        if not self._color_matches(bgr):
            return 0.0
        if score < REFINE_MIN or score >= .98 or gray.shape != self.visible.shape:
            return score

        # 同一张卡经缩放、滚动后可能偏半个像素。只在当前整数峰值周围做双线性采样。
        pixels = gray[self.visible]
        score = max(score, float(_unit(pixels) @ self.smooth_ref))
        h, w = gray.shape
        padded = np.pad(gray, 1, mode="edge")
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == dy == 0:
                    continue
                y, x = 1 + dy, 1 + dx
                neighbor = padded[y:y+h, x:x+w][self.visible]
                sample = pixels + neighbor
                if dx and dy:
                    sample += padded[y:y+h, 1:1+w][self.visible]
                    sample += padded[1:1+h, x:x+w][self.visible]
                # 归一化时正的常数倍会抵消，无需除以像素数。
                unit = _unit(sample)
                score = max(score, float(unit @ self.ref), float(unit @ self.smooth_ref))
        return min(1.0, score)

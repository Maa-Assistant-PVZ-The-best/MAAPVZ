# -*- coding: utf-8 -*-
"""AutoPlay 自有的卡面模板读取与纯 NumPy NCC 匹配。

整卡绿幕模板的遮罩规则由本模块维护，不再修改 main 的通用选卡库。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Optional, Tuple

import numpy as np
from PIL import Image

from .common import IMAGE_DIR


def bgr_to_gray(img: np.ndarray) -> np.ndarray:
    """HxWx3(BGR) → HxW float32 灰度。"""
    b = img[..., 0].astype(np.float32)
    g = img[..., 1].astype(np.float32)
    r = img[..., 2].astype(np.float32)
    return 0.299 * r + 0.587 * g + 0.114 * b


@lru_cache(maxsize=256)
def load_template_png(path: Path) -> Tuple[np.ndarray, Optional[np.ndarray]]:
    """读取 PNG 为灰度图和遮罩；整卡模板额外去掉绿幕、阶标、费用和提示。

    普通 alpha 模板沿用原有口径；仅 `general/plants` 下的 110×70 绿幕整卡
    使用 AutoPlay 的专用遮罩。这样无需改动 main 的 plant_lib。
    """
    source = Path(path)
    with Image.open(source) as image:
        rgba = np.asarray(image.convert("RGBA"), dtype=np.uint8)
    red = rgba[..., 0].astype(np.float32)
    green = rgba[..., 1].astype(np.float32)
    blue = rgba[..., 2].astype(np.float32)
    gray = 0.299 * red + 0.587 * green + 0.114 * blue

    alpha = rgba[..., 3].astype(np.float32)
    mask: Optional[np.ndarray] = (alpha > 16).astype(np.float32)
    if float(mask.sum()) <= 4.0:
        mask = None
    plant_dir = (IMAGE_DIR / "general" / "plants").resolve()
    if gray.shape == (70, 110) and source.parent.resolve() == plant_dir:
        keep = (green < 250) | (red > 10) | (blue > 10)
        keep[:, 74:] = False           # 阶数和费用
        keep[15:52, 42:71] = False     # 模拟器按键提示
        keep[:23, :24] = False         # 家族标志
        keep[:7, :] = keep[-7:, :] = False
        mask = (keep & (alpha > 16)).astype(np.float32)
    return gray, mask


def _fft_corr(scene: np.ndarray, kernel: np.ndarray,
              sh: int, sw: int, th: int, tw: int) -> np.ndarray:
    """计算 scene 与 kernel 的互相关，返回 scene 同形状的 full 结果。"""
    k = kernel[::-1, ::-1].copy()
    fsh, fsw = sh + th - 1, sw + tw - 1
    fs = np.fft.rfft2(scene, s=(fsh, fsw))
    fk = np.fft.rfft2(k, s=(fsh, fsw))
    conv = np.fft.irfft2(fs * fk, s=(fsh, fsw))
    return conv[th - 1: th - 1 + sh, tw - 1: tw - 1 + sw]


def ncc_fft(scene_gray: np.ndarray, templ_gray: np.ndarray,
            mask: Optional[np.ndarray] = None) -> Optional[np.ndarray]:
    """一次 FFT 归一化互相关，返回模板完整落在 scene 内的相似度图。"""
    th, tw = templ_gray.shape
    sh, sw = scene_gray.shape
    vh, vw = sh - th + 1, sw - tw + 1
    if vh <= 0 or vw <= 0:
        return None
    if mask is not None:
        m = mask.astype(np.float32)
        mass = float(m.sum())
        if mass < 4.0:
            return None
        tbar = float((m * templ_gray).sum()) / mass
        tmc = (m * (templ_gray - tbar)).astype(np.float32)
        var_t = float((tmc * templ_gray).sum())
        if var_t < 1.0:
            return None
        s2 = scene_gray * scene_gray
        num = _fft_corr(scene_gray, tmc, sh, sw, th, tw)
        isum = _fft_corr(scene_gray, m, sh, sw, th, tw)
        i2sum = _fft_corr(s2, m, sh, sw, th, tw)
        region_count = mass
    else:
        tmc = (templ_gray - templ_gray.mean()).astype(np.float32)
        var_t = float((tmc * templ_gray).sum())
        if var_t < 1.0:
            return None
        ones = np.ones_like(tmc, dtype=np.float32)
        s2 = scene_gray * scene_gray
        num = _fft_corr(scene_gray, tmc, sh, sw, th, tw)
        isum = _fft_corr(scene_gray, ones, sh, sw, th, tw)
        i2sum = _fft_corr(s2, ones, sh, sw, th, tw)
        region_count = float(tmc.size)
    var_i = np.maximum(i2sum - isum * isum / region_count, 0.0)
    denom = np.sqrt(var_i * var_t)
    valid = (denom > 1e-3) & (var_i > region_count)
    ncc = np.full_like(num, np.nan, dtype=np.float32)
    ncc[valid] = np.clip(num[valid] / denom[valid], -1.0, 1.0)
    return ncc[:vh, :vw]


__all__ = ["bgr_to_gray", "load_template_png", "ncc_fft"]

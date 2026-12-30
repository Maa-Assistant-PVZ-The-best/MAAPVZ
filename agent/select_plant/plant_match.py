# -*- coding: utf-8 -*-
"""
plant_match.py —— 模板匹配核心（纯 numpy，无 cv2）
====================================================

对选卡界面截图，在给定 ROI 内查找某个植物的卡槽模板（支持多皮肤模板命中其一）。

算法：
    - 用 FFT 做 归一化互相关 (NCC)，避免滑动窗口暴力遍历；
    - 支持透明 PNG 用 alpha 做掩膜（背景无关，米色/深色背景均可用）；
    - 无 alpha 的模板退化为普通灰度 NCC；
    - 内置轻量多尺度搜索（默认 0.9x~1.1x, 0.05 步），抗轻微渲染差异。

不依赖 cv2 与 scipy，仅 numpy + plant_lib。
"""

import numpy as np

# 工具可独立导入，模板缓存统一由 plant_lib 管理。
if __package__:
    from .card_match import VERIFY_MIN
    from .plant_lib import bgr_to_gray, load_template
else:
    from card_match import VERIFY_MIN
    from plant_lib import bgr_to_gray, load_template


# 锁卡核验和局外绿勾识别也需要完整的相关图。
def ncc_fft(scene_gray, templ_gray, mask=None):
    """一次 FFT 归一化互相关，只返回模板完整落在 scene 内的合法位置 (NaN 表示无有效数据)。

    scene_gray:  H x W float32
    templ_gray:  th x tw float32（模板灰度原图）
    mask:        th x tw float32 或 None（模板像素是否参与，来自 alpha）

    相关图每个位置 (i,j) 表示模板左上角放在场景 (i,j) 处的归一化相似度，
    形状为 (H-th+1)×(W-tw+1)。FFT 的补零区不是真实窗口，不能参与打分，
    否则会在搜索区边缘产生伪高分。
    """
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
        # 掩膜内均值、去均值、模板方差
        tbar = float((m * templ_gray).sum()) / mass
        tmc = (m * (templ_gray - tbar)).astype(np.float32)
        var_t = float((tmc * templ_gray).sum())
        if var_t < 1.0:
            return None
        # 场景在掩膜区域内的局部统计：用 FFT 把 m 当模板卷出局部和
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

    # 局部方差 = E[x^2] - E[x]^2  （在掩膜质量 / 像素数归一意义下）
    var_i = np.maximum(i2sum - isum * isum / region_count, 0.0)

    # NCC 对低方差窗口不稳定：分母接近 0 时，FFT 舍入误差会被放大，可能算出
    # 超过 1 的伪相似度。要求窗口内平均灰度方差至少为 1（RMS 差 1 个灰度级），
    # 再把正常相关系数限制到 [-1, 1]；卡面窗口的方差远高于这个门槛。
    denom = np.sqrt(var_i * var_t)
    valid = (denom > 1e-3) & (var_i > region_count)
    ncc = np.full_like(num, np.nan, dtype=np.float32)
    ncc[valid] = np.clip(num[valid] / denom[valid], -1.0, 1.0)
    # _fft_corr 为方便 FFT 返回了 scene 同形状的数组，但只有左上是完整重叠区域。
    return ncc[:vh, :vw]


def _fft_corr(scene, kernel, sh, sw, th, tw):
    """计算 scene 与 kernel 的互相关（全卷积），返回与 scene 同形状的 full 结果（无 padding 裁切）。

    内部用 FFT 卷积，输出尺寸 = (sh, sw)。
    """
    # 翻转 kernel 变成卷积
    k = kernel[::-1, ::-1].copy()
    fsh, fsw = sh + th - 1, sw + tw - 1
    fs = np.fft.rfft2(scene, s=(fsh, fsw))
    fk = np.fft.rfft2(k, s=(fsh, fsw))
    conv = np.fft.irfft2(fs * fk, s=(fsh, fsw))
    # 有效互相关位置: 卷积结果中索引对应 (i=th-1..sh-1, j=tw-1..sw-1)
    return conv[th - 1: th - 1 + sh, tw - 1: tw - 1 + sw]


def _resize_gray(gray, fx, fy):
    """纯 numpy 最近邻/双线性缩小放大灰度图。"""
    from PIL import Image
    h, w = gray.shape
    nw = max(1, int(round(w * fx)))
    nh = max(1, int(round(h * fy)))
    im = Image.fromarray(np.clip(gray, 0, 255).astype(np.uint8))
    im = im.resize((nw, nh), Image.BILINEAR)
    return np.asarray(im, dtype=np.float32)


def best_peak(scores, gray, bgr, card=None):
    """消费当前相关图，返回 (分数, y, x)。高分异色卡不能挡住同屏的目标卡。"""
    best = None
    while scores is not None and np.isfinite(scores).any():
        y, x = divmod(int(np.nanargmax(scores)), scores.shape[1])
        score = float(scores[y, x])
        if card is None or score < VERIFY_MIN:
            return max(best, (score, y, x)) if best else (score, y, x)
        h = gray.shape[0] - scores.shape[0] + 1
        w = gray.shape[1] - scores.shape[1] + 1
        window = np.s_[y:y+h, x:x+w]
        score = card.score(gray[window], bgr[window], score)
        if best is None or score > best[0]:
            best = (score, y, x)
        # 同一个卡位只复核一次，其余卡位仍按各自的最佳位置计算。
        scores[max(0, y-h//2):y+h//2+1, max(0, x-w//2):x+w//2+1] = np.nan
    return best


def match_plants(
    img_bgr,
    templates,
    roi=None,
    threshold=0.70,
    scales=None,
    topk=1,
):
    """在图中查找一组模板（同植物多皮肤）。

    参数:
        img_bgr   : HxWx3 uint8 (BGR) 截图
        templates : list[Path] 候选模板 PNG（命中其一即算命中）
        roi       : [x,y,w,h] 限定搜索区域；None 表示全图
        threshold : 接受阈值 (0~1, NCC)。
                    ★ 传 None = **不做阈值过滤**，把每个 (模板 × 尺度) 的最高分
                      原样返回 —— 只给「识别过程日志」用（要打印「最高分多少、
                      差多少没过阈值」）；命中判定由调用方按 score 自己比。
        scales    : 多尺度搜索倍数，默认 (0.9, 0.95, 1.0, 1.05, 1.1)
        topk      : 返回前 k 个最优命中（默认 1）

    返回:
        list[ dict{name,x,y,w,h,score,template} ]，按分数降序；无命中返回 []。
        box 坐标为整图坐标（x,y,w,h）。

    ⚠️ 阈值过滤只影响「要不要收进结果」，不影响计算量 —— 所以走 threshold=None
       做日志探针不会变慢（NCC 相关图本来就整幅算完了）。
    """
    gray = bgr_to_gray(img_bgr)
    H, W = gray.shape
    if roi is None:
        rx, ry, rw, rh = 0, 0, W, H
    else:
        rx, ry, rw, rh = [int(v) for v in roi]
        rw = max(1, min(rw, W - rx))
        rh = max(1, min(rh, H - ry))

    # 多尺度搜索覆盖变种/皮肤（覆盖变种渲染尺寸差异，但同时避免过宽导致跨卡假匹配）
    if scales is None:
        scales = (0.85, 0.9, 0.95, 1.0, 1.05, 1.1, 1.15)

    best = []
    for path in templates:
        tgray, mask, card = load_template(path)

        for k in scales:
            if abs(k - 1.0) > 1e-6:
                ts = _resize_gray(tgray, k, k)
                tms = _resize_gray(mask, k, k) if mask is not None else None
            else:
                ts, tms = tgray, mask
            if tms is not None and tms.max() <= 0:
                tms = None
            th2, tw2 = ts.shape

            # 搜索区域要比模板大才匹配
            if rw < tw2 or rh < th2:
                continue

            # 只在 roi 内匹配：切子图
            sub = gray[ry:ry + rh, rx:rx + rw]
            ncc = ncc_fft(sub, ts, tms)
            if ncc is None:
                continue
            # 忽略边界 1px（角点不稳）
            if tw2 > 2 and th2 > 2:
                ncc[0, :] = ncc[-1, :] = np.nan
                ncc[:, 0] = ncc[:, -1] = np.nan
            peak = best_peak(ncc, sub, img_bgr[ry:ry+rh, rx:rx+rw], card)
            if peak is None:
                continue
            score, iy, ix = peak
            # threshold=None -> 日志探针：不收阈值，最高分原样上报
            if threshold is None or score >= threshold:
                best.append({
                    "name": path.stem,
                    "template": str(path),
                    "x": rx + ix,
                    "y": ry + iy,
                    "w": tw2,
                    "h": th2,
                    "score": score,
                    "scale": k,
                })

    best.sort(key=lambda d: d["score"], reverse=True)
    return best[:topk]


def find_best(img_bgr, templates, roi=None, threshold=0.70, scales=None):
    """最简入口：返回最优命中 dict 或 None。"""
    hits = match_plants(img_bgr, templates, roi=roi, threshold=threshold,
                        scales=scales, topk=1)
    return hits[0] if hits else None

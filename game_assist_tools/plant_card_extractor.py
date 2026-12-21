# -*- coding: utf-8 -*-
"""植物卡片模板截取工具（单文件）。

用法：先进游戏到「选择你的植物」界面，然后运行

    .\\.venv\\Scripts\\python.exe -X utf8 game_assist_tools\\plant_card_extractor.py

默认取 `adb devices` 里第一个在线设备（和地图标定工具一致；也可 `--device 127.0.0.1:16416` 指定）。
工具会：

1. 把植物列表滚到最顶，再一页页往下滚；
2. 在卡片显示区 [134,393,599,266] 里按卡片边框（连通域）定位每张完整卡片；
3. 用卡片亮色边框定位每张完整卡片，裁成 110x70（和根目录示范图 `白_豌豆射手.png` 同尺寸/同位置），
   点开卡片用 OCR 读详情标题得到名字，并按边框颜色分成 橙/紫/蓝/绿/白；
4. 以 `<颜色>_<名字>.png`（如 `白_豌豆射手.png`）保存到仓库根目录的 `pic_output/`。

每个卡片读完后会点一下「清空卡牌」，不改变你的卡组；不会点任何要花钻石/道具的按钮。
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image
from maa.controller import AdbController
from maa.pipeline import JOCR, JRecognitionType
from maa.resource import Resource
from maa.tasker import Tasker
from maa.toolkit import Toolkit

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "pic_output"
RESOURCE_DIR = ROOT / "assets" / "resource"

# 选卡界面的卡片显示区域 [x, y, w, h] 与卡片尺寸
CARD_REGION = (134, 393, 599, 266)
CARD_W, CARD_H = 110, 70
# 选卡列表固定 5 列，各列左边界（720p 实测）
CARD_COL_XS = (146, 265, 384, 503, 622)
# 点开卡片后详情面板的标题、以及「清空卡牌」按钮
TITLE_ROI = [300, 100, 240, 55]
CLEAR_POINT = (75, 675)
# 滚动触点（必须在卡片显示区内部，不能压到底部按钮栏）
SCROLL_DOWN_FROM, SCROLL_DOWN_TO = 0.72, 0.28
SCROLL_UP_FROM, SCROLL_UP_TO = 0.30, 0.70

RESOURCE: Optional[Resource] = None

def log(*args: object) -> None:
    print("[plant-card]", *args, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- 设备 / 截图

def first_online_device(adb: str) -> str:
    """`adb devices` 里第一个在线设备。"""
    try:
        p = subprocess.run([adb, "devices"], capture_output=True, text=True, timeout=10)
    except Exception:
        return ""
    for line in p.stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            return parts[0]
    return ""


def connect(device: str, adb: str) -> Tuple[AdbController, Tasker]:
    ctl = AdbController(adb, device)
    if not ctl.post_connection().wait().succeeded:
        raise RuntimeError(f"连接设备失败：{device}")
    tasker = Tasker()
    if not tasker.bind(RESOURCE, ctl):
        raise RuntimeError(f"绑定 OCR 失败：{device}")
    return ctl, tasker


def screencap(ctl: AdbController) -> np.ndarray:
    img = ctl.post_screencap().wait().get()
    return np.array(img, copy=True)          # BGR


def click(ctl: AdbController, x: int, y: int, wait_s: float = 0.25) -> None:
    ctl.post_click(int(x), int(y)).wait()
    time.sleep(wait_s)


def drag(ctl: AdbController, x1: int, y1: int, x2: int, y2: int, duration_ms: int) -> None:
    ctl.post_swipe(int(x1), int(y1), int(x2), int(y2), duration=duration_ms).wait()


def scroll_down(ctl: AdbController) -> None:
    x0, y0, rw, rh = CARD_REGION
    cx = x0 + rw // 2
    drag(ctl, cx, y0 + int(rh * SCROLL_DOWN_FROM), cx, y0 + int(rh * SCROLL_DOWN_TO), 500)
    time.sleep(0.45)


def scroll_up(ctl: AdbController) -> None:
    x0, y0, rw, rh = CARD_REGION
    cx = x0 + rw // 2
    drag(ctl, cx, y0 + int(rh * SCROLL_UP_FROM), cx, y0 + int(rh * SCROLL_UP_TO), 400)
    time.sleep(0.40)


# ---------------------------------------------------------------- OCR

def ocr_texts(tasker: Tasker, img: np.ndarray, roi: List[int]) -> List[str]:
    job = tasker.post_recognition(JRecognitionType.OCR, JOCR(roi=roi), img)
    job.wait()
    detail = job.get()
    best = {}
    for nid in getattr(detail, "node_id_list", []) or []:
        nd = tasker.get_node_detail(nid)
        rec = getattr(nd, "recognition", None)
        if rec is None:
            continue
        for r in getattr(rec, "all_results", []) or []:
            text = str(getattr(r, "text", "") or "").strip()
            score = float(getattr(r, "score", 0) or 0)
            if text:
                best[text] = max(best.get(text, -1.0), score)
    return [t for t, _ in sorted(best.items(), key=lambda kv: -kv[1])]


def _clean_title(text: str) -> str:
    t = re.sub(r"\s+", "", str(text or ""))
    t = t.replace("装扮效果", "").replace("植物家族效果", "")
    # OCR 会把「阿开木木」这类名字读出顿号/点号等标点，去掉
    t = re.sub(r"[、，,。.·:：;；!！?？'\"“”‘’()（）\[\]【】<>《》_\-—]", "", t)
    t = re.sub(r"\d+$", "", t)
    return t


def read_title(tasker: Tasker, ctl: AdbController) -> str:
    """卡片详情面板的标题 → 植物名。"""
    img = screencap(ctl)
    texts = ocr_texts(tasker, img, TITLE_ROI)
    for t in texts:
        name = _clean_title(t)
        if name:
            return name
    return ""


# ---------------------------------------------------------------- 卡片定位 / 颜色

def detect_cards(img: np.ndarray) -> List[Tuple[int, int, int, int]]:
    """按卡片边框定位卡片显示区里的完整卡片，返回全屏 110x70 矩形（行优先）。"""
    x0, y0, rw, rh = CARD_REGION
    reg = img[y0:y0 + rh, x0:x0 + rw]
    hsv = cv2.cvtColor(reg, cv2.COLOR_BGR2HSV)
    mask = (hsv[..., 2] > 150).astype(np.uint8)   # 亮色边框 + 职业图标 + 卡面亮部
    relaxed = (hsv[..., 2] > 80).astype(np.uint8)  # 深紫/灰色边框也能验出格子
    # 卡片边框：左/右两条竖边是长直线，上边完整，底边被爱心/费用数字截成分段。
    # 连通域会被左上角职业图标切断，不能按整圈边框取连通域；先竖向开运算只留长竖线。
    vmask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((35, 1), np.uint8))
    n, _labels, stats, _cents = cv2.connectedComponentsWithStats(vmask, 8)
    vlines: List[Tuple[int, int, int, int]] = []
    for i in range(1, n):
        bx, by, bw, bh = (int(stats[i][0]), int(stats[i][1]),
                          int(stats[i][2]), int(stats[i][3]))
        if bw <= 12 and bh >= 30:          # 支持职业图标把某条竖边截短
            vlines.append((bx, by, bw, bh))
    if not vlines:
        return []

    row_sums = np.zeros((rh, rw + 1), np.int32)
    row_sums[:, 1:] = np.cumsum(mask, axis=1)
    relaxed_sums = np.zeros((rh, rw + 1), np.int32)
    relaxed_sums[:, 1:] = np.cumsum(relaxed, axis=1)

    def row_count(y: int, x: int) -> int:
        return int(row_sums[y, x + CARD_W] - row_sums[y, x])

    def relaxed_count(y: int, x: int) -> int:
        return int(relaxed_sums[y, x + CARD_W] - relaxed_sums[y, x])

    hits: List[Tuple[int, int]] = []
    for lx, ly, lw, lh in vlines:
        for rx, ry, rw_, rh_ in vlines:
            if (lx, ly) == (rx, ry):
                continue
            if not (98 <= rx - lx <= 108) or lh < 30 or rh_ < 50:
                continue
            if min(ly + lh, ry + rh_) - max(ly, ry) < 30:
                continue
            x = rx + rw_ - 1 - 107
            if x < 0 or x + CARD_W > rw:
                continue
            y = ry
            # 右上角偶尔盖住边框起点，向上找回真正的顶边
            while y > ry - 8 and y > 0 and row_count(y - 1, x) >= CARD_W * 0.75:
                y -= 1
            if y + CARD_H > rh:
                continue
            top = max(row_count(yy, x)
                      for yy in range(max(0, y - 1), min(rh, y + 5)))
            bottom = max(row_count(yy, x)
                         for yy in range(max(0, y + CARD_H - 10),
                                         min(rh, y + CARD_H)))
            # 上边完整 + 底边有分段（爱心/费用数字会把底边打断）
            if top < CARD_W * 0.75 or bottom < CARD_W * 0.30:
                continue
            cx = x0 + x
            ci = min(range(len(CARD_COL_XS)), key=lambda i: abs(CARD_COL_XS[i] - cx))
            if abs(CARD_COL_XS[ci] - cx) > 10:   # 卡面亮块凑出来的假列
                continue
            hits.append((y0 + y, ci))
    if not hits:
        return []

    # 同一行的候选按 y 聚类；个别边框颜色暗的格子用宽松阈值验存在后补齐
    rows: List[dict] = []
    for hy, ci in sorted(set(hits)):
        if rows and hy - rows[-1]["ys"][-1] <= 20:
            rows[-1]["ys"].append(hy)
            rows[-1]["cells"].setdefault(ci, hy)
        else:
            rows.append({"ys": [hy], "cells": {ci: hy}})
    out: List[Tuple[int, int, int, int]] = []
    for row in rows:
        ys = sorted(row["ys"])
        row_y = ys[len(ys) // 2]
        ry = row_y - y0
        for ci, cx in enumerate(CARD_COL_XS):
            if ci not in row["cells"]:
                rx = cx - x0
                top = max(relaxed_count(yy, rx)
                          for yy in range(max(0, ry - 1), min(rh, ry + 5)))
                bottom = max(relaxed_count(yy, rx)
                             for yy in range(max(0, ry + CARD_H - 10),
                                             min(rh, ry + CARD_H)))
                if top < CARD_W * 0.55 or bottom < CARD_W * 0.40:
                    continue
            out.append((cx, row_y, CARD_W, CARD_H))
    out.sort(key=lambda r: (r[1], r[0]))
    return out


def classify_color(crop_bgr: np.ndarray) -> str:
    """按卡片四条边框的颜色判断品质颜色：橙/紫/蓝/绿/白。"""
    h, w = crop_bgr.shape[:2]
    pts = []
    for yy in list(range(1, 5)) + list(range(h - 7, h - 3)):
        pts.extend(crop_bgr[yy, xx] for xx in range(int(w * 0.35), int(w * 0.65)))
    for xx in list(range(0, 4)) + list(range(w - 5, w - 2)):
        pts.extend(crop_bgr[yy, xx] for yy in range(int(h * 0.30), int(h * 0.70)))
    med = np.median(np.array(pts, dtype=np.uint8), axis=0)
    med = np.uint8(med).reshape(1, 1, 3)
    hue, sat, val = [int(v) for v in cv2.cvtColor(med, cv2.COLOR_BGR2HSV)[0][0]]
    if sat < 70 and val > 140:
        return "白"
    if hue <= 30:
        return "橙"
    if hue <= 90:
        return "绿"
    if hue <= 128:
        return "蓝"
    if hue <= 170:
        return "紫"
    return "?"


# ---------------------------------------------------------------- 扫描

def scroll_to_top(ctl: AdbController) -> None:
    cards = detect_cards(screencap(ctl))
    for _ in range(40):
        scroll_up(ctl)
        after = detect_cards(screencap(ctl))
        if after == cards:
            break
        cards = after


def process_card(ctl: AdbController, tasker: Tasker, img: np.ndarray,
                 rect: Tuple[int, int, int, int], out_dir: Path,
                 seen: set, saved: set) -> bool:
    x, y, w, h = rect
    crop = img[y:y + h, x:x + w].copy()
    key = hashlib.md5(crop.tobytes()).hexdigest()
    if key in seen:
        return False
    color = classify_color(crop)
    # 点开卡片 → 读详情标题 → 点「清空卡牌」（不改变最终卡组）
    click(ctl, x + w // 2, y + h // 2, 0.35)
    name = read_title(tasker, ctl)
    click(ctl, *CLEAR_POINT, 0.25)
    if not name:
        log(f"  ({x},{y}) {color} 卡片读不到名字，跳过")
        return False
    seen.add(key)
    label = (color, name)
    if label in saved:
        log(f"  {color}_{name}.png 已保存过，跳过")
        return False
    saved.add(label)
    out = out_dir / f"{color}_{name}.png"
    rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
    Image.fromarray(rgb, "RGB").convert("RGBA").save(out)
    log(f"  {out.name}  <- ({x},{y})")
    return True


def scan(ctl: AdbController, tasker: Tasker, out_dir: Path, max_pages: int = 0) -> int:
    scroll_to_top(ctl)
    seen: set = set()
    saved: set = set()
    pages = 0
    while max_pages <= 0 or pages < max_pages:
        img = screencap(ctl)
        cards = detect_cards(img)
        log(f"第 {pages + 1} 页：检测到 {len(cards)} 张完整卡片")
        for rect in cards:
            process_card(ctl, tasker, img, rect, out_dir, seen, saved)
        pages += 1
        if max_pages > 0 and pages >= max_pages:
            break
        scroll_down(ctl)
        after = detect_cards(screencap(ctl))
        if after == cards:
            log("列表到底了")
            break
    return len(saved)


# ---------------------------------------------------------------- 入口

def pick_device(adb: str, explicit: str) -> Optional[Tuple[str, AdbController, Tasker]]:
    """指定了 --device 就用它；否则取 `adb devices` 里第一个在线设备（和标定工具一致）。"""
    dev = explicit or first_online_device(adb)
    if not dev:
        return None
    try:
        ctl, tasker = connect(dev, adb)
    except Exception as e:
        log(f"设备 {dev}：{e}")
        return None
    return dev, ctl, tasker


def main() -> int:
    ap = argparse.ArgumentParser(description="截取选卡界面的植物卡片模板（110x70 PNG）")
    ap.add_argument("--device", default="", help="adb 设备序列号（默认取 adb devices 第一个在线设备）")
    ap.add_argument("--adb", default="", help="adb 路径（默认用 PATH 里的 adb）")
    ap.add_argument("--out", default="", help="输出目录（默认 仓库根目录/pic_output）")
    ap.add_argument("--max-pages", type=int, default=0, help="最多处理几页（0 = 滚到底）")
    args = ap.parse_args()

    adb = args.adb.strip() or shutil.which("adb") or "adb"
    out_dir = Path(args.out).expanduser() if args.out else OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    Toolkit.init_option(str(ROOT))
    global RESOURCE
    res = Resource()
    if not res.post_bundle(str(RESOURCE_DIR)).wait().succeeded:
        log(f"加载资源失败：{RESOURCE_DIR}")
        return 2
    RESOURCE = res

    picked = pick_device(adb, args.device.strip())
    if picked is None:
        log("找不到在线的 adb 设备（确认模拟器已连上，或用 --device 指定设备）")
        return 2
    device, ctl, tasker = picked
    log(f"设备 {device}，输出目录 {out_dir}")
    try:
        total = scan(ctl, tasker, out_dir, args.max_pages)
    except Exception as e:
        log(f"失败：{e}")
        return 1
    log(f"完成：共保存 {total} 张卡片模板到 {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

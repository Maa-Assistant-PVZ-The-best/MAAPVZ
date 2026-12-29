# -*- coding: utf-8 -*-
"""植物卡片模板提取：检测、读名、裁剪与分页，不依赖 OpenCV 或 Maa 运行时。

截图约定为 1280x720 横屏 BGR。设备操作与 OCR 由调用方提供，Maa 小工具和原命令行
共用这里的扫描实现。提取会依次点开卡片并点「清空卡牌」，请先确认当前选卡可以清空。
"""

from __future__ import annotations

import colorsys
import hashlib
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable, Iterable, List, Optional, Sequence, Set, Tuple

import numpy as np
from PIL import Image


LOG_PREFIX = "[PlantCard]"

# 以下坐标来自 1280x720 实机选卡界面。
CARD_REGION = (134, 393, 599, 266)
CARD_W, CARD_H = 110, 70
CARD_COL_XS = (146, 265, 384, 503, 622)
TITLE_ROI = [300, 100, 240, 55]
CLEAR_POINT = (75, 675)
SELECTION_ROI = [250, 0, 780, 70]
SELECTION_TITLE = "选择你的植物"
SCROLL_DOWN_FROM, SCROLL_DOWN_TO = 0.72, 0.28
SCROLL_UP_FROM, SCROLL_UP_TO = 0.30, 0.70

# 停止和异常时兜底，避免滚动不到底时无休止操作。
MAX_SCROLL_TOP = 40
MAX_AUTO_PAGES = 60
MAX_LIST_RESYNCS = 8

_CLICK_WAIT = 0.35
_CLEAR_WAIT = 0.25
_SCROLL_DOWN_WAIT = 0.45
_SCROLL_UP_WAIT = 0.40
_SCROLL_DOWN_MS = 500
_SCROLL_UP_MS = 400


def log(message: str) -> None:
    print(f"{LOG_PREFIX} {message}", file=sys.stderr, flush=True)


class ExtractionError(RuntimeError):
    """输入画面或列表异常，已停止提取。"""


class ExtractionCancelled(ExtractionError):
    """用户在 Maa 中停止了任务。"""


def _has_text(texts: Iterable[str], needle: str) -> bool:
    wanted = "".join(str(needle).split())
    return any(wanted in "".join(str(text).split()) for text in texts)


def clean_title(text: Any) -> str:
    """OCR 详情标题 → 可安全用作 Windows 文件名的植物名。"""
    value = str(text or "")
    for noise in ("装扮效果", "植物家族效果"):
        value = value.replace(noise, "")
    # 去掉原脚本会遇到的 OCR 标点，同时排除 / \\ : * ? " < > | 等路径字符。
    value = re.sub(r"[\s、，,。.·:：;；!！?？'\"“”‘’()（）\[\]【】<>《》_\-—\\/:*|]+", "", value)
    value = re.sub(r"[\x00-\x1f\x7f]+", "", value)
    value = re.sub(r"\d+$", "", value)
    return value[:60].strip()


def title_from_texts(texts: Iterable[str]) -> str:
    """从详情标题 ROI 的 OCR 文本里取第一个清洗后非空的名字。"""
    for text in texts:
        name = clean_title(text)
        if name:
            return name
    return ""


def _median_border_bgr(crop_bgr: np.ndarray) -> Tuple[int, int, int]:
    height, width = crop_bgr.shape[:2]
    points = []
    for yy in list(range(1, 5)) + list(range(height - 7, height - 3)):
        points.extend(crop_bgr[yy, xx] for xx in range(int(width * 0.35), int(width * 0.65)))
    for xx in list(range(0, 4)) + list(range(width - 5, width - 2)):
        points.extend(crop_bgr[yy, xx] for yy in range(int(height * 0.30), int(height * 0.70)))
    median = np.uint8(np.median(np.asarray(points, dtype=np.uint8), axis=0))
    return int(median[0]), int(median[1]), int(median[2])


def classify_color(crop_bgr: np.ndarray) -> str:
    """按卡片边框颜色判断品质：橙/紫/蓝/绿/白；无法判断时返回「未知」。"""
    blue, green, red = _median_border_bgr(crop_bgr)
    hue, saturation, value = colorsys.rgb_to_hsv(red / 255.0, green / 255.0, blue / 255.0)
    hue, saturation, value = round(hue * 180), round(saturation * 255), round(value * 255)
    if saturation < 70 and value > 140:
        return "白"
    if hue <= 30:
        return "橙"
    if hue <= 90:
        return "绿"
    if hue <= 128:
        return "蓝"
    if hue <= 170:
        return "紫"
    return "未知"


def quality_from_name(name: str) -> str:
    """从 OCR 得到的植物名查对照表品质，供文件名前缀使用。"""
    try:
        import plant_lib as PL
    except ImportError:
        # 工具迁入 AutoPlay.tools 后按层级定位 main 的 select_plant。
        select_dir = str(Path(__file__).resolve().parents[3] / "select_plant")
        if select_dir not in sys.path:
            sys.path.insert(0, select_dir)
        try:
            import plant_lib as PL
        except Exception:
            return ""
    try:
        _, quality = PL.resolve(name)
        return quality or ""
    except Exception:
        return ""


def _vertical_edges(mask: np.ndarray, min_height: int = 35) -> np.ndarray:
    """与原脚本的竖向开运算等价：只保留至少 min_height 像素的亮色竖线。"""
    height, width = mask.shape
    result = np.zeros_like(mask, dtype=bool)
    for xx in range(width):
        column = mask[:, xx]
        if not column.any():
            continue
        edges = np.diff(np.concatenate(([False], column, [False])).astype(np.int8))
        for start, end in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
            if end - start >= min_height:
                result[start:end, xx] = True
    return result


def _component_stats(mask: np.ndarray) -> List[Tuple[int, int, int, int]]:
    """8 邻域连通域的左上角 x/y 与宽高（替代 cv2.connectedComponentsWithStats）。"""
    visited = np.zeros_like(mask, dtype=bool)
    result: List[Tuple[int, int, int, int]] = []
    for start_y, start_x in np.argwhere(mask):
        y, x = int(start_y), int(start_x)
        if visited[y, x]:
            continue
        visited[y, x] = True
        stack = [(y, x)]
        min_x = max_x = x
        min_y = max_y = y
        while stack:
            cy, cx = stack.pop()
            min_x, max_x = min(min_x, cx), max(max_x, cx)
            min_y, max_y = min(min_y, cy), max(max_y, cy)
            for neighbor_y in range(max(0, cy - 1), min(mask.shape[0], cy + 2)):
                for neighbor_x in range(max(0, cx - 1), min(mask.shape[1], cx + 2)):
                    if mask[neighbor_y, neighbor_x] and not visited[neighbor_y, neighbor_x]:
                        visited[neighbor_y, neighbor_x] = True
                        stack.append((neighbor_y, neighbor_x))
        result.append((min_x, min_y, max_x - min_x + 1, max_y - min_y + 1))
    return result


def detect_cards(img: np.ndarray) -> List[Tuple[int, int, int, int]]:
    """按亮色边框定位卡片显示区里的完整卡片，返回全屏 110x70 矩形（行优先）。"""
    if img is None or img.shape != (720, 1280, 3):
        return []
    x0, y0, region_w, region_h = CARD_REGION
    region = img[y0:y0 + region_h, x0:x0 + region_w]
    value = region.max(axis=2)
    mask = value > 150             # 亮色边框 + 职业图标 + 卡面亮部
    relaxed = value > 80           # 深紫/灰色边框也能验出格子
    vmask = _vertical_edges(mask, min_height=35)
    vlines: List[Tuple[int, int, int, int]] = []
    for bx, by, bw, bh in _component_stats(vmask):
        if bw <= 12 and bh >= 30:  # 支持职业图标把某条竖边截短
            vlines.append((bx, by, bw, bh))
    if not vlines:
        return []

    row_sums = np.zeros((region_h, region_w + 1), dtype=np.int32)
    row_sums[:, 1:] = np.cumsum(mask, axis=1, dtype=np.int32)
    relaxed_sums = np.zeros((region_h, region_w + 1), dtype=np.int32)
    relaxed_sums[:, 1:] = np.cumsum(relaxed, axis=1, dtype=np.int32)

    def row_count(y: int, x: int) -> int:
        return int(row_sums[y, x + CARD_W] - row_sums[y, x])

    def relaxed_count(y: int, x: int) -> int:
        return int(relaxed_sums[y, x + CARD_W] - relaxed_sums[y, x])

    hits: List[Tuple[int, int]] = []
    for left_x, left_y, _left_w, left_h in vlines:
        for right_x, right_y, right_w, right_h in vlines:
            if (left_x, left_y) == (right_x, right_y):
                continue
            if not (98 <= right_x - left_x <= 108) or left_h < 30 or right_h < 50:
                continue
            if min(left_y + left_h, right_y + right_h) - max(left_y, right_y) < 30:
                continue
            x = right_x + right_w - 1 - 107
            if x < 0 or x + CARD_W > region_w:
                continue
            y = right_y
            # 右上角偶尔盖住边框起点，向上找回真正的顶边
            while y > right_y - 8 and y > 0 and row_count(y - 1, x) >= CARD_W * 0.75:
                y -= 1
            if y + CARD_H > region_h:
                continue
            top = max(row_count(yy, x) for yy in range(max(0, y - 1), min(region_h, y + 5)))
            bottom = max(row_count(yy, x)
                         for yy in range(max(0, y + CARD_H - 10), min(region_h, y + CARD_H)))
            # 上边完整 + 底边有分段（爱心/费用数字会把底边打断）
            if top < CARD_W * 0.75 or bottom < CARD_W * 0.30:
                continue
            cx = x0 + x
            ci = min(range(len(CARD_COL_XS)), key=lambda i: abs(CARD_COL_XS[i] - cx))
            if abs(CARD_COL_XS[ci] - cx) > 10:  # 卡面亮块凑出来的假列
                continue
            hits.append((y0 + y, ci))
    if not hits:
        return []

    def _sprite_top(region_x: int, region_y: int) -> Optional[int]:
        """沿卡片中线竖扫，取最上面的亮色边框；返回 110x70 卡片的上沿（region y）。

        和旧脚本 `_refine_sprite` 的取法一致：上沿 = 亮色上边框的上一行。只看竖扫的
        第一处亮点，不会碰到底边（收藏爱心/费用数字会把底边打断）。
        """
        mid_x = region_x + 53          # 与旧脚本 cx = ax + 55（ax = 亮框右沿-110）一致
        start = max(0, region_y - 4)
        end = min(region_h, region_y + CARD_H + 4)
        if mid_x < 0 or mid_x >= region_w or start >= end:
            return None
        bright = np.flatnonzero(mask[start:end, mid_x])
        if bright.size == 0:
            return None
        top = start + int(bright[0])
        if top > region_y + 6:          # 第一处亮点不是上边框（暗边框/卡面）
            return None
        return top - 1

    def _sprite_left(sprite_region_y: int, region_x: int) -> Optional[int]:
        """沿卡片中线横扫，取最右的亮色边框；返回 110x70 卡片的左沿（region x）。

        和旧脚本一致：左沿 = 亮色右边框右沿 - 107。只看中线这一行，底边的爱心/数字
        不影响；用于修正右边框抗锯齿带来的 1px 抖动。
        """
        mid_y = sprite_region_y + 32   # 与旧脚本 cy = ay + 35（ay = 亮框下沿-70）一致
        start = max(0, region_x - 5)
        end = min(region_w, region_x + CARD_W + 4)
        if mid_y < 0 or mid_y >= region_h or start >= end:
            return None
        bright = np.flatnonzero(mask[mid_y, start:end])
        if bright.size < 2:
            return None
        left = start + int(bright[0])
        right = start + int(bright[-1])
        if not (CARD_W - 12 <= right - left <= CARD_W + 2):
            return None
        x = right - 107
        if x < 0 or x + CARD_W > region_w:
            return None
        return x

    # 逐张卡片按旧脚本的中线扫法细化出精确的 110x70 精灵位置
    refined: List[Tuple[int, int, int]] = []     # (全屏 x, 全屏 y, 列号)
    for hit_y, column_index in sorted(set(hits)):
        region_x = CARD_COL_XS[column_index] - x0
        region_y = hit_y - y0
        sprite_y = _sprite_top(region_x, region_y)
        if sprite_y is None:
            sprite_y = max(0, region_y - 1)      # 兜底：亮色上边框的上一行
        sprite_x = _sprite_left(sprite_y, region_x)
        if sprite_x is None:
            sprite_x = region_x                  # 暗边框卡：用固定列
        refined.append((x0 + sprite_x, y0 + sprite_y, column_index))

    # 和旧脚本一样按列/行聚类取平均：同一列/行的所有卡片对齐，消除单张 1px 抖动
    column_xs: List[int] = []
    for column_index, fallback in enumerate(CARD_COL_XS):
        values = [fx for fx, _fy, ci in refined if ci == column_index]
        column_xs.append(int(round(sum(values) / len(values))) if values else fallback)

    rows: List[dict] = []
    for fx, fy, column_index in sorted(refined, key=lambda item: (item[1], item[0])):
        if rows and fy - rows[-1]["ys"][-1] <= 10:
            rows[-1]["ys"].append(fy)
            rows[-1]["cells"].setdefault(column_index, fx)
        else:
            rows.append({"ys": [fy], "cells": {column_index: fx}})

    result: List[Tuple[int, int, int, int]] = []
    for row in rows:
        row_y = int(round(sum(row["ys"]) / len(row["ys"])))
        ry = row_y - y0
        for column_index, cx in enumerate(CARD_COL_XS):
            if column_index not in row["cells"]:
                rx = cx - x0
                top = max(relaxed_count(yy, rx)
                          for yy in range(max(0, ry - 1), min(region_h, ry + 5)))
                bottom = max(relaxed_count(yy, rx)
                             for yy in range(max(0, ry + CARD_H - 10), min(region_h, ry + CARD_H)))
                if top < CARD_W * 0.55 or bottom < CARD_W * 0.40:
                    continue
            result.append((column_xs[column_index], row_y, CARD_W, CARD_H))
    result.sort(key=lambda rect: (rect[1], rect[0]))
    return result


def _save_png(crop_bgr: np.ndarray, out_path: Path) -> None:
    """全局、单株共用：保留原图，另存供 AutoPlay 使用的绿幕模板。"""
    rgb = np.ascontiguousarray(crop_bgr[..., ::-1])
    image = Image.fromarray(rgb).convert("RGBA")
    _write_png(image, out_path)
    save_green_mask(image, out_path)


def save_green_mask(image: Image.Image, source: Path) -> None:
    """在 110×70 卡片坐标系涂纯绿。Pillow 的矩形不包含右、下端点。"""
    if image.size != (CARD_W, CARD_H):
        raise ExtractionError(f"{source.name} 尺寸为 {image.size}，需要 {CARD_W}×{CARD_H}")
    card = image.convert("RGBA")
    green = (0, 255, 0, 255)
    # 与 general/plants 既有模板逐行对齐，保留盾牌尖端两侧的卡面。
    card.paste(green, (77, 5, 104, 31))
    tip = ((78, 102), (80, 101), (81, 99), (83, 99),
           (84, 97), (86, 96), (88, 94), (89, 93))
    for y, (left, right) in enumerate(tip, start=31):
        card.paste(green, (left, y, right, y + 1))
    card.paste(green, (57, 40, 104, 56))  # 阳光费用
    card.paste(green, (40, 56, 104, 70))  # 费用下沿和收藏爱心
    card.paste(green, (0, 38, 34, 68))    # 左下次数、红底斜边及描边
    target = source.parent / "green_mask" / source.name
    target.parent.mkdir(exist_ok=True)
    _write_png(card, target)


def _write_png(image: Image.Image, out_path: Path) -> None:
    """先写临时文件再替换，避免中断留下半张图。"""
    temporary = out_path.with_name(f".{out_path.name}.tmp")
    try:
        with temporary.open("wb") as stream:
            image.save(stream, format="PNG")
        temporary.replace(out_path)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


class PlantCardExtractor:
    """通过注入的设备/OCR 回调提取卡片；不创建设备连接或 Maa 资源。"""

    def __init__(self, *, screenshot: Callable[[], Any], click: Callable[[int, int], Any],
                 drag: Callable[[int, int, int, int, int], Any],
                 ocr_texts: Callable[[Any, Sequence[int]], Iterable[str]], out_dir: Path,
                 should_stop: Optional[Callable[[], bool]] = None,
                 sleep: Callable[[float], Any] = time.sleep, max_pages: int = 0) -> None:
        self.screenshot = screenshot
        self.click = click
        self.drag = drag
        self.ocr_texts = ocr_texts
        self.out_dir = Path(out_dir)
        self.should_stop = should_stop or (lambda: False)
        self.sleep = sleep
        self.max_pages = max(0, int(max_pages))
        self.may_have_selection = False
        self._last_image: Optional[np.ndarray] = None

    def _check_stop(self) -> None:
        if self.should_stop():
            raise ExtractionCancelled("任务已停止")

    def _pause(self, seconds: float) -> None:
        self._check_stop()
        self.sleep(seconds)
        self._check_stop()

    def _capture(self) -> np.ndarray:
        self._check_stop()
        image = self.screenshot()
        self._check_stop()
        self._last_image = image
        return image

    def _ensure_frame(self, image: Any) -> None:
        shape = getattr(image, "shape", None)
        if shape != (720, 1280, 3):
            raise ExtractionError(
                f"需要 1280×720 的横屏截图，当前为 {shape}；未发送点击或滑动。"
            )

    def _ensure_selection(self, image: Any) -> None:
        self._ensure_frame(image)
        texts = list(self.ocr_texts(image, SELECTION_ROI))
        if not _has_text(texts, SELECTION_TITLE):
            raise ExtractionError("未能确认当前是「选择你的植物」界面，已停止操作。")

    def _scroll_up(self) -> None:
        x0, y0, region_w, region_h = CARD_REGION
        cx = x0 + region_w // 2
        self.drag(cx, y0 + int(region_h * SCROLL_UP_FROM), cx,
                  y0 + int(region_h * SCROLL_UP_TO), _SCROLL_UP_MS)

    def _scroll_down(self) -> None:
        x0, y0, region_w, region_h = CARD_REGION
        cx = x0 + region_w // 2
        self.drag(cx, y0 + int(region_h * SCROLL_DOWN_FROM), cx,
                  y0 + int(region_h * SCROLL_DOWN_TO), _SCROLL_DOWN_MS)

    def _scroll_to_top(self, image: np.ndarray) -> np.ndarray:
        cards = detect_cards(image)
        for _ in range(MAX_SCROLL_TOP):
            self._scroll_up()
            self._pause(_SCROLL_UP_WAIT)
            image = self._capture()
            self._ensure_selection(image)
            after = detect_cards(image)
            if after == cards:
                log("列表已回到顶部")
                return image
            cards = after
        raise ExtractionError(f"尝试 {MAX_SCROLL_TOP} 次后仍无法确认已到列表顶部，已停止。")

    def _read_title(self, image: np.ndarray) -> str:
        return title_from_texts(self.ocr_texts(image, TITLE_ROI))

    def _process_card(self, image: np.ndarray, rect: Tuple[int, int, int, int],
                      seen: Set[str], saved: Set[Tuple[str, str]]) -> bool:
        x, y, width, height = rect
        before_click = image[y:y + height, x:x + width].copy()
        digest = hashlib.md5(before_click.tobytes()).hexdigest()
        if digest in seen:
            return False

        self._check_stop()
        self.may_have_selection = True
        self.click(x + width // 2, y + height // 2)
        self._pause(_CLICK_WAIT)
        detail = self._capture()
        try:
            self._ensure_selection(detail)
        except ExtractionError as exc:
            raise ExtractionError(
                f"点开卡片后无法确认选卡界面：{exc} 为避免误点，未清空当前选牌。"
            ) from exc
        name = self._read_title(detail)
        # 全局最终卡片图取点击前画面；点击后的截图只用于 OCR 读名。
        color = quality_from_name(name) or classify_color(before_click)
        self._check_stop()
        self.click(*CLEAR_POINT)
        self.may_have_selection = False
        self._pause(_CLEAR_WAIT)
        if not name:
            log(f"  ({x},{y}) {color} 卡片读不到名字，跳过")
            return False
        # 读完并清空后再记录，和原脚本一样：读取失败的同卡下一轮还会再试。
        seen.add(digest)
        label = (color, name)
        if label in saved:
            log(f"  {color}_{name}.png 已保存过，跳过")
            return False
        saved.add(label)
        out_path = self.out_dir / f"{color}_{name}.png"
        _save_png(before_click, out_path)
        log(f"  {out_path.name}  <- ({x},{y})")
        return True

    def scan(self) -> int:
        """返回本次保存（含更新已有同名输出）的张数；异常时抛出 ExtractionError。"""
        self._check_stop()
        image = self._capture()
        self._ensure_selection(image)  # 确认页面后才创建输出目录或发送手势
        try:
            self.out_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ExtractionError(f"无法创建输出目录 {self.out_dir}：{exc}") from exc

        image = self._scroll_to_top(image)
        limit = self.max_pages or MAX_AUTO_PAGES
        seen: Set[str] = set()
        saved: Set[Tuple[str, str]] = set()
        pages = 0
        while pages < limit:
            self._check_stop()
            self._ensure_selection(image)
            cards = detect_cards(image)
            log(f"第 {pages + 1} 页：检测到 {len(cards)} 张完整卡片")
            if not cards:
                if pages == 0:
                    raise ExtractionError("选卡界面没有识别到完整卡片，请确认列表已加载。")
                log("本页没有识别到完整卡片，停止。")
                break

            card_index = 0
            resync_attempts = 0
            while card_index < len(cards):
                self._check_stop()
                rect = cards[card_index]
                # 每次点击前重新确认页面与卡片位置，避免用户滑动列表后点错。
                # 清牌/详情动画刚结束时，检测可能瞬时抖 1~2px（行列均值取整）；只要卡片还在
                # 原位置 ±2px 内就等它稳定，裁剪仍用本页一开始的 rect（整页同一套对齐）；
                # 用户中途点了卡/滚动了列表时，放弃旧快照，重新识别当前画面继续。
                current: Optional[np.ndarray] = None
                matched = False
                for _attempt in range(10):
                    current = self._capture()
                    self._ensure_selection(current)
                    current_cards = detect_cards(current)
                    if rect in current_cards:
                        matched = True
                        break
                    near = [found for found in current_cards
                            if abs(found[0] - rect[0]) <= 2 and abs(found[1] - rect[1]) <= 2]
                    if not near:
                        break
                    self._pause(0.15)
                if not matched:
                    if resync_attempts >= MAX_LIST_RESYNCS:
                        raise ExtractionError(
                            "提取期间卡片列表反复变化，已停止；请保持选卡画面不动后重试。"
                        )
                    resync_attempts += 1
                    log("检测到卡片列表发生变化，重新识别当前画面后继续。")
                    cards = current_cards
                    card_index = 0
                    if not cards:
                        log("当前画面没有识别到完整卡片，本页停止。")
                        break
                    self._pause(0.15)
                    continue
                self._process_card(current, rect, seen, saved)
                card_index += 1

            pages += 1
            if self.max_pages and pages >= self.max_pages:
                break
            if pages >= limit:
                log(f"已达到 {limit} 页安全上限，停止；可重新运行并检查是否还有未提取的卡片。")
                break
            self._check_stop()
            self._scroll_down()
            self._pause(_SCROLL_DOWN_WAIT)
            image = self._capture()
            self._ensure_selection(image)
            if detect_cards(image) == cards:
                log("列表到底了")
                break

        log(f"提取结束：本次保存 {len(saved)} 张卡片 → {self.out_dir}")
        return len(saved)

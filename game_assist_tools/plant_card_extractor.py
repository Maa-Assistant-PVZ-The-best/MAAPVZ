# -*- coding: utf-8 -*-
"""植物卡片模板截取工具（独立命令行入口）。

用法：先进入「选择你的植物」界面，再运行

    .\\.venv\\Scripts\\python.exe -X utf8 game_assist_tools\\plant_card_extractor.py

Maa 小工具里也已接入同一套提取逻辑，可复用当前任务的 controller 和 OCR。
这个独立入口仍会自己连接命令行参数指定的 ADB 设备；默认取 `adb devices`
里第一个在线设备，也可 `--device 127.0.0.1:16416` 指定。

工具会把植物列表滚到最顶，再逐页向下：按亮色边框定位 110x70 的完整卡片，
逐个点开读取详情标题，按边框颜色分成 橙/紫/蓝/绿/白，保存到 `pic_output/`
（也可以用 `--out` 指定）。图像检测与颜色判断使用 NumPy，不依赖 OpenCV。
原图旁的 green_mask/ 子目录保存遮盖阶级、费用、收藏和次数的模板。
已有截图可加 --mask-only 批量生成绿幕，无需连接设备或重新截图。

注意：提取过程会点击「清空卡牌」。请只保留想清空的选牌，并避免同时操作游戏；
如果中途停止或异常，可能留下最后点开的一张卡，需要手动检查并清空。
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional, Tuple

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

# 提取实现放在随 agent 发布的目录里，Maa 小工具也复用这里；不在本文件再留一份。
AGENT_DIR = ROOT / "agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))
from plant_card_core import (  # noqa: E402
    CARD_COL_XS,
    CARD_H,
    CARD_REGION,
    CARD_W,
    CLEAR_POINT,
    ExtractionError,
    SCROLL_DOWN_FROM,
    SCROLL_DOWN_TO,
    SCROLL_UP_FROM,
    SCROLL_UP_TO,
    TITLE_ROI,
    PlantCardExtractor,
    classify_color,
    clean_title,
    detect_cards,
    log,
    save_green_mask,
    title_from_texts,
)

_clean_title = clean_title  # 兼容原先从本模块导入私有名字的调用
RESOURCE: Optional[Resource] = None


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


def read_title(tasker: Tasker, ctl: AdbController) -> str:
    """卡片详情面板的标题 → 植物名。"""
    return title_from_texts(ocr_texts(tasker, screencap(ctl), TITLE_ROI))


# ---------------------------------------------------------------- 扫描

def scan(ctl: AdbController, tasker: Tasker, out_dir: Path, max_pages: int = 0) -> int:
    """兼容原命令行入口：把 Maa 设备操作接到共享的提取器上。"""
    extractor = PlantCardExtractor(
        screenshot=lambda: screencap(ctl),
        click=lambda x, y: ctl.post_click(int(x), int(y)).wait(),
        drag=lambda x1, y1, x2, y2, duration: ctl.post_swipe(
            int(x1), int(y1), int(x2), int(y2), duration=duration).wait(),
        ocr_texts=lambda img, roi: ocr_texts(tasker, img, roi),
        out_dir=out_dir,
        sleep=time.sleep,
        max_pages=max_pages,
    )
    return extractor.scan()


# ---------------------------------------------------------------- 入口

def pick_device(adb: str, explicit: str) -> Optional[Tuple[str, AdbController, Tasker]]:
    """指定了 --device 就用它；否则取 `adb devices` 里第一个在线设备。"""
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
    ap.add_argument("--mask-only", action="store_true",
                    help="仅处理输出目录已有 PNG，绿幕模板另存到 green_mask/，不连接设备")
    ap.add_argument("--max-pages", type=int, default=0, help="最多处理几页（0 = 滚到底，最多 60 页）")
    args = ap.parse_args()

    adb = args.adb.strip() or shutil.which("adb") or "adb"
    out_dir = Path(args.out).expanduser() if args.out else OUT_DIR
    if args.mask_only:
        paths = sorted(out_dir.glob("*.png"))
        if not paths:
            log(f"未找到 PNG：{out_dir}")
            return 1
        failed = 0
        for path in paths:
            try:
                with Image.open(path) as image:
                    save_green_mask(image, path)
            except (OSError, ExtractionError) as exc:
                failed += 1
                log(f"跳过 {path.name}：{exc}")
        log(f"已生成 {len(paths) - failed}/{len(paths)} 张绿幕模板 → {out_dir / 'green_mask'}")
        return 1 if failed else 0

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

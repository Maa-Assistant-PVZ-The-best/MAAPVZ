# -*- coding: utf-8 -*-
"""Maa 小工具：复用当前任务的 controller 与 OCR 提取植物卡片模板。"""

from __future__ import annotations

import json
import sys
import time
import traceback
from pathlib import Path
from typing import Any, List, Tuple

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

try:  # main.py 以顶层模块导入；包导入时走相对路径
    from .plant_card_core import (ExtractionCancelled, ExtractionError, PlantCardExtractor,
                                  CARD_H, CARD_W, CLEAR_POINT, TITLE_ROI, _CLEAR_WAIT,
                                  _CLICK_WAIT, _save_png, log, quality_from_name,
                                  title_from_texts)
except ImportError:
    from plant_card_core import (ExtractionCancelled, ExtractionError, PlantCardExtractor,
                                CARD_H, CARD_W, CLEAR_POINT, TITLE_ROI, _CLEAR_WAIT,
                                _CLICK_WAIT, _save_png, log, quality_from_name,
                                title_from_texts)

try:
    from actions.AutoPlay.common import (AutoPlayError, click, controller_of, drag, is_stopped,
                                         ocr_all, screencap)
    from actions.AutoPlay.job import DEFAULT_RECOGNIZE as _AUTOPLAY_RECOGNIZE
except ImportError:
    from .actions.AutoPlay.common import (AutoPlayError, click, controller_of, drag, is_stopped,
                                         ocr_all, screencap)
    from .actions.AutoPlay.job import DEFAULT_RECOGNIZE as _AUTOPLAY_RECOGNIZE


ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT_DIR / "pic_output"
_SLOT_RECTS = tuple(tuple(int(value) for value in rect)
                    for rect in _AUTOPLAY_RECOGNIZE["card_slots"])


def _read_param(raw: Any) -> dict:
    """读取 custom_action_param：Maa 传 JSON 字符串，直接调用时也接受 dict。"""
    if raw is None or raw == "":
        return {}
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        raise ExtractionError("custom_action_param 必须是 JSON 对象。")
    text = raw.strip()
    if not text:
        return {}
    try:
        value = json.loads(text)
        if value is None:
            return {}
        if isinstance(value, str):
            value = json.loads(value)
            if value is None:
                return {}
    except (TypeError, ValueError) as exc:
        raise ExtractionError(f"custom_action_param 不是有效 JSON：{exc}") from exc
    if not isinstance(value, dict):
        raise ExtractionError("custom_action_param 必须是 JSON 对象。")
    return value


def _context_ocr_texts(context: Any, image: Any, roi: Any) -> List[str]:
    scores = {}
    for item in ocr_all(context, image, roi):
        text = str(item.get("text") or "").strip()
        if text:
            scores[text] = max(scores.get(text, -1.0), float(item.get("score", 0.0)))
    return [text for text, _ in sorted(scores.items(), key=lambda pair: -pair[1])]


def _single_slot(param: dict) -> int:
    raw = param.get("slot", 1)
    if isinstance(raw, bool):
        raw = None
    if isinstance(raw, str) and raw.strip().isdigit():
        raw = int(raw.strip())
    if not isinstance(raw, int) or not 1 <= raw <= len(_SLOT_RECTS):
        raise ExtractionError(f"custom_action_param.slot 必须是 1~{len(_SLOT_RECTS)} 的槽位号。")
    return raw


def _single_crop_rect(slot: int) -> Tuple[int, int, int, int]:
    """左侧槽位内按全局卡片尺寸 110×70 居中裁剪，去掉槽位额外边距。"""
    x, y, width, height = _SLOT_RECTS[slot - 1]
    return (x + (width - CARD_W) // 2, y + (height - CARD_H) // 2, CARD_W, CARD_H)


def _capture_selected_slot(context: Any, ctl: Any, slot: int) -> Path:
    """点击前先截好左侧植物，点击后等详情 OCR 标题取名，保存后再清空。"""
    slot_x, slot_y, slot_w, slot_h = _SLOT_RECTS[slot - 1]
    if is_stopped(context):
        raise ExtractionCancelled("任务已停止")
    before_click = screencap(ctl)
    if getattr(before_click, "shape", None) != (720, 1280, 3):
        raise ExtractionError(
            f"需要 1280×720 的横屏截图，当前为 {getattr(before_click, 'shape', None)}；未保存图片。"
        )
    x, y, width, height = _single_crop_rect(slot)
    # 点已选槽位会把植物卸下，必须先保留点击前的植物画面。
    plant_image = before_click[y:y + height, x:x + width].copy()
    click(ctl, slot_x + slot_w // 2, slot_y + slot_h // 2, wait_ms=0)
    time.sleep(_CLICK_WAIT)
    detail = screencap(ctl)
    if getattr(detail, "shape", None) != (720, 1280, 3):
        raise ExtractionError(
            f"点击后需要 1280×720 的横屏截图，当前为 {getattr(detail, 'shape', None)}；未保存图片。"
        )
    try:
        name = title_from_texts(_context_ocr_texts(context, detail, TITLE_ROI))
        if not name:
            raise ExtractionError(f"点击 {slot} 号槽位后没有读到详情标题，未保存图片。")
        quality = quality_from_name(name)
        if not quality:
            raise ExtractionError(f"OCR 读到「{name}」，但品质对照表里找不到对应颜色，未保存图片。")
        try:
            OUT_DIR.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ExtractionError(f"无法创建输出目录 {OUT_DIR}：{exc}") from exc
        out_path = OUT_DIR / f"{quality}_{name}.png"
        _save_png(plant_image, out_path)
        log(f"单株截图：{name}（{quality}）→ {out_path}")
        return out_path
    finally:
        # 截图、读名和保存结束后再清空选牌。
        click(ctl, *CLEAR_POINT, wait_ms=0)
        time.sleep(_CLEAR_WAIT)
        log("已点击清空卡牌")


@AgentServer.custom_action("ExtractPlantCards")
class ExtractPlantCards(CustomAction):
    """从「小工具 → 提取植物卡片」调用，不另连模拟器，也不新建 OCR 资源。"""

    def run(self, context: Any, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        extractor = None
        try:
            param = _read_param(getattr(argv, "custom_action_param", None))
            mode = str(param.get("mode", "global")).strip().lower()
            single = mode in ("single", "单株", "单株截图")
            if not single and mode not in ("global", "全局", "全局截图"):
                raise ExtractionError(
                    f"custom_action_param.mode 不支持「{param.get('mode')}」，"
                    "可用 global 或 single。"
                )
            ctl = controller_of(context)
            if single:
                _capture_selected_slot(context, ctl, _single_slot(param))
                return CustomAction.RunResult(success=True)

            extractor = PlantCardExtractor(
                screenshot=lambda: screencap(ctl),
                click=lambda x, y: click(ctl, x, y, wait_ms=0),
                drag=lambda x1, y1, x2, y2, duration: drag(
                    ctl, x1, y1, x2, y2, duration_ms=duration),
                ocr_texts=lambda image, roi: _context_ocr_texts(context, image, roi),
                out_dir=OUT_DIR,
                should_stop=lambda: is_stopped(context),
                sleep=time.sleep,
            )
            log("开始提取植物卡片：会点开并清空当前选牌，请勿同时操作游戏或运行其它任务。")
            extractor.scan()
            return CustomAction.RunResult(success=True)
        except ExtractionCancelled:
            log("已停止提取。")
            return CustomAction.RunResult(success=False)
        except AutoPlayError as exc:
            log(f"失败：{exc}")
            return CustomAction.RunResult(success=False)
        except ExtractionError as exc:
            log(f"失败：{exc}")
            return CustomAction.RunResult(success=False)
        except Exception as exc:  # 不让未预期异常把 agent 拖死，同时留下回溯供排查
            log(f"失败：{type(exc).__name__}: {exc}")
            traceback.print_exc(file=sys.stderr)
            return CustomAction.RunResult(success=False)
        finally:
            if extractor is not None and extractor.may_have_selection:
                log("当前可能仍有已点开的卡片，请检查选牌并手动清空卡牌后再重试。")


__all__ = ["ExtractPlantCards"]

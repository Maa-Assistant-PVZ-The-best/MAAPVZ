# -*- coding: utf-8 -*-
"""Maa 小工具：复用当前任务的 controller 与 OCR 提取植物卡片模板。"""

from __future__ import annotations

import sys
import time
import traceback
from pathlib import Path
from typing import Any, List

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

try:  # main.py 以顶层模块导入；包导入时走相对路径
    from .plant_card_core import (ExtractionCancelled, ExtractionError, PlantCardExtractor,
                                  log)
except ImportError:
    from plant_card_core import (ExtractionCancelled, ExtractionError, PlantCardExtractor,
                                log)

try:
    from actions.AutoPlay.common import (AutoPlayError, click, controller_of, drag, is_stopped,
                                         ocr_all, screencap)
except ImportError:
    from .actions.AutoPlay.common import (AutoPlayError, click, controller_of, drag, is_stopped,
                                         ocr_all, screencap)


ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT_DIR / "pic_output"


@AgentServer.custom_action("ExtractPlantCards")
class ExtractPlantCards(CustomAction):
    """从「小工具 → 提取植物卡片」调用，不另连模拟器，也不新建 OCR 资源。"""

    def run(self, context: Any, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        extractor = None
        try:
            ctl = controller_of(context)

            def read_texts(image: Any, roi: Any) -> List[str]:
                scores = {}
                for item in ocr_all(context, image, roi):
                    text = str(item.get("text") or "").strip()
                    if text:
                        scores[text] = max(scores.get(text, -1.0), float(item.get("score", 0.0)))
                return [text for text, _ in sorted(scores.items(), key=lambda pair: -pair[1])]

            extractor = PlantCardExtractor(
                screenshot=lambda: screencap(ctl),
                click=lambda x, y: click(ctl, x, y, wait_ms=0),
                drag=lambda x1, y1, x2, y2, duration: drag(
                    ctl, x1, y1, x2, y2, duration_ms=duration),
                ocr_texts=read_texts,
                out_dir=OUT_DIR,
                should_stop=lambda: is_stopped(context),
                sleep=time.sleep,
            )
            log("开始提取植物卡片：会点开并清空当前选牌，请勿同时操作游戏或运行其它任务。")
            saved = extractor.scan()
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

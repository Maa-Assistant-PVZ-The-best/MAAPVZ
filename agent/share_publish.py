# -*- coding: utf-8 -*-
"""创意庭院「分享到抖音」—— 点开关卡卡片并发布（CustomAction）。

Pipeline 做不了这一步的两个原因：
1. 关卡卡片位置不固定（列表里残留「删不掉的幽灵关卡」会打乱顺序），
   只能靠 `create_yard/share.png` 模板（自带「未发布」红章）找到新建的那张。
2. 详情页底部左键在「发布 / 已发布」之间切换，而 OCR 是**包含匹配**，
   `expected: ["发布"]` 会把「已发布」也命中 → 点在灰色按钮上 → 等不到「确定」→ 超时。
   这里用精确等值比较。

流程：等列表刷出卡片 → 点缩略图中心 → 等详情页 → 精确点「发布」→ 清确认弹窗（最多 3 次）→ 核验「已发布」。

custom_action_param（全部可选）
------------------------------
template     卡片模板，默认 "create_yard/share.png"
card_roi     卡片搜索区域，默认 [340, 140, 740, 220]
publish_roi  详情页底部「发布」按钮区域，默认 [330, 540, 180, 100]
confirm_roi  确认弹窗按钮区域，默认 [480, 450, 340, 130]
threshold    模板阈值，默认 0.8
card_wait    等关卡列表刷出来的秒数，默认 12（关卡退出有黑/白屏过场）
open_wait    点卡片后等详情页出现的秒数，默认 6
confirm_wait 每次点击发布或确认后等待后续弹窗或「已发布」的秒数，默认 6
"""

# 模型：gpt-6.3-astra，思考强度：ultra
import math
import time
from pathlib import Path
from typing import Any, List, Optional, Tuple

from maa.agent.agent_server import AgentServer
from maa.context import Context
from maa.custom_action import CustomAction

# 模型：gpt-6.3-astra，思考强度：ultra
from agent import task_diagnostics as diag

from create_yard_id import _parse_param


# ===========================================================================
# 参数与结果解析
# ===========================================================================

def _get(res: Any, name: str) -> Any:
    """同时兼容对象属性与 dict 取值。"""
    if res is None:
        return None
    if isinstance(res, dict):
        return res.get(name)
    return getattr(res, name, None)


def _as_box(value: Any) -> Optional[Tuple[int, int, int, int]]:
    if not value:
        return None
    try:
        x, y, w, h = (int(v) for v in list(value)[:4])
    except Exception:
        return None
    if w <= 0 or h <= 0:
        return None
    return (x, y, w, h)


def _best_box(detail: Any) -> Optional[Tuple[int, int, int, int]]:
    """从 RecognitionDetail 里取最佳结果的框。"""
    # 模型：gpt-6.3-astra，思考强度：ultra
    if _get(detail, "hit") is False:
        return None
    best = _get(detail, "best_result")
    box = _as_box(_get(best, "box"))
    if box:
        return box
    # 有些版本 best_result 只给 detail，不外露 box
    return _as_box(_get(detail, "box"))


def _all_results(detail: Any) -> List[Any]:
    """取识别结果列表，优先 filtered_results（已过阈值/期望过滤）。"""
    # 模型：gpt-6.3-astra，思考强度：ultra
    # 已明确未命中或筛选后为空时，不使用被过滤掉的「发布」候选。
    if _get(detail, "hit") is False:
        return []
    for attr in ("filtered_results", "all_results", "results"):
        value = _get(detail, attr)
        if value is not None:
            return list(value)
    best = _get(detail, "best_result")
    return [best] if best is not None else []


def _norm(text: Any) -> str:
    """归一化 OCR 文本：去空白、全角转半角。"""
    if text is None:
        return ""
    s = str(text)
    s = s.replace("\u3000", "").replace(" ", "").replace("\t", "").replace("\n", "")
    return s.strip()


def _find_text_box(
    detail: Any, wanted: set, exact: bool = True
) -> Optional[Tuple[Tuple[int, int, int, int], str]]:
    """在识别结果里找期望文本，返回 (框, 原文)。"""
    for item in _all_results(detail):
        text = _norm(_get(item, "text"))
        if not text:
            continue
        matched = text in wanted if exact else any(w in text for w in wanted)
        if not matched:
            continue
        box = _as_box(_get(item, "box"))
        if box:
            return box, str(_get(item, "text") or "")
    return None


# ===========================================================================
# CustomAction：点开关卡卡片 → 发布 → 清确认弹窗
# ===========================================================================

@AgentServer.custom_action("ShareClickLevelPublish")
class ShareClickLevelPublish(CustomAction):
    """在关卡列表里挑「未发布」的 share 卡片，点开并发布。"""

    NAME = "ShareClickLevelPublish"

    # ---- 基础操作 --------------------------------------------------------

    def _shot(self, ctl) -> Any:
        try:
            return ctl.post_screencap().wait().get()
        except Exception:  # 截图失败通常意味着控制器断了
            diag.record("SharePublish", "截图失败")
            return None

    # 模型：gpt-6.3-astra，思考强度：ultra
    @staticmethod
    def _stopped(context: Context) -> bool:
        tasker = context.tasker
        if getattr(tasker, "stopping", False) is True:
            diag.stopping()
            return True
        return getattr(tasker, "running", True) is False

    def _wait(self, context: Context, seconds: float) -> bool:
        """等待过场时也响应停止，避免已经停止仍点发布或确认。"""
        while seconds > 0:
            if self._stopped(context):
                return False
            step = min(seconds, 0.1)
            time.sleep(step)
            seconds -= step
        return not self._stopped(context)

    def _click(self, context: Context, ctl, box) -> bool:
        if self._stopped(context):
            return False
        x, y, w, h = box
        try:
            if ctl.post_click(x + w // 2, y + h // 2).wait().succeeded is True:
                return not self._stopped(context)
        except Exception:
            diag.record("SharePublish", "点击异常")
            return False
        diag.record("SharePublish", "点击失败")
        return False

    def _match(self, context: Context, image, key: str, template: str,
               roi: List[int], threshold: float):
        return context.run_recognition(
            key, image,
            pipeline_override={
                key: {
                    "recognition": "TemplateMatch",
                    "template": [template],
                    "roi": list(roi),
                    "threshold": threshold,
                }
            },
        )

    def _ocr(self, context: Context, image, key: str, roi: List[int]):
        return context.run_recognition(
            key, image,
            pipeline_override={key: {"recognition": "OCR", "roi": list(roi)}},
        )

    # 模型：gpt-6.3-astra，思考强度：ultra
    @staticmethod
    def _button_text(detail: Any) -> str:
        # 「已」「发布」可能被 OCR 分割成两段，必须先拼回完整按钮再作决定。
        return "".join(_norm(_get(item, "text")) for item in _all_results(detail))

    def _wait_result(self, context: Context, ctl, publish_roi, confirm_roi, seconds: float) -> bool:
        """在同一帧上先处理弹窗，再检查详情页。没有弹窗或点击成功都不能证明已发布。"""
        clicks = 0
        confirmed = False
        deadline = time.monotonic() + seconds
        while not self._stopped(context):
            image = self._shot(ctl)
            if image is not None:
                detail = self._ocr(context, image, f"{self.NAME}_Confirm{clicks}", confirm_roi)
                if self._stopped(context):
                    return False
                found = _find_text_box(detail, {"确定", "确认", "确定发布"})
                if not found:
                    button = self._ocr(context, image, f"{self.NAME}_Result", publish_roi)
                    if self._button_text(button) == "已发布" and not self._stopped(context):
                        diag.progress("SharePublish", "关卡已发布", count=clicks, confirmed=True)
                        return True
                elif clicks < 3:
                    box, text = found
                    submit = _norm(text) == "确定发布"
                    # 网络延迟时「确定发布」可停留多帧，只提交一次。
                    if not (submit and confirmed):
                        diag.record("SharePublish", "准备点击弹窗", count=clicks + 1)
                        if not self._click(context, ctl, box):
                            return False
                        confirmed = confirmed or submit
                        clicks += 1
                        if not self._wait(context, 0.9):
                            return False
                        deadline = time.monotonic() + seconds
                        continue
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                if not self._stopped(context):
                    diag.record("SharePublish", "发布结果未确认", count=clicks, confirmed=False)
                    diag.notice("SharePublish", "未确认关卡已发布，已停止分享，请在游戏内核对。")
                return False
            if not self._wait(context, min(0.35, remaining)):
                return False
        return False

    def _save_debug(self, image, tag: str) -> None:
        """失败时留一张现场图，方便事后定位。"""
        if image is None:
            return
        try:
            import numpy as np
            from PIL import Image

            out_dir = Path("debug/share_publish")
            out_dir.mkdir(parents=True, exist_ok=True)
            arr = np.asarray(image)
            if arr.ndim == 3 and arr.shape[2] >= 3:
                # Maa 给的是 BGR，PIL 要 RGB
                arr = arr[:, :, 2::-1]
            path = out_dir / f"{time.strftime('%Y%m%d-%H%M%S')}_{tag}.png"
            Image.fromarray(arr.astype("uint8")).save(path)
            diag.record("SharePublish", "业务截图已保存")
        except Exception:
            diag.record("SharePublish", "业务截图保存失败")

    # ---- 主流程 ----------------------------------------------------------

    @diag.track
    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        p = _parse_param(argv.custom_action_param)

        template = str(p.get("template") or "create_yard/share.png")
        card_roi = p.get("card_roi") or [340, 140, 740, 220]
        publish_roi = p.get("publish_roi") or [330, 540, 180, 100]
        confirm_roi = p.get("confirm_roi") or [480, 450, 340, 130]
        threshold = float(p.get("threshold", 0.8))
        # 模型：gpt-6.3-astra，思考强度：ultra
        try:
            card_wait = float(p.get("card_wait", 12))
            open_wait = float(p.get("open_wait", 6))
            confirm_wait = float(p.get("confirm_wait", 6))
            if not all(math.isfinite(t) and t >= 0 for t in (card_wait, open_wait, confirm_wait)):
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            diag.record("SharePublish", "等待参数无效")
            return CustomAction.RunResult(success=False)

        ctl = context.tasker.controller

        # 模型：gpt-6.3-astra，思考强度：ultra
        # ---- ① 找「未发布」卡片并点开 -----------------------------------
        # 必须轮询：点完「继续」后游戏会先黑/白屏过场再回列表，只截一张图容易抓到白屏。
        box = None
        deadline = time.monotonic() + card_wait
        image = None
        while not self._stopped(context):
            image = self._shot(ctl)
            if image is not None:
                detail = self._match(context, image, f"{self.NAME}_Card", template,
                                     card_roi, threshold)
                box = _best_box(detail)
                if box:
                    break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            if not self._wait(context, min(0.5, remaining)):
                return CustomAction.RunResult(success=False)

        if self._stopped(context):
            return CustomAction.RunResult(success=False)
        if not box:
            diag.record("SharePublish", "未找到待发布关卡")
            self._save_debug(image, "no_card")
            return CustomAction.RunResult(success=False)

        diag.record("SharePublish", "准备点击关卡")
        if not self._click(context, ctl, box):
            return CustomAction.RunResult(success=False)

        # ---- ② 等详情页出现，读出底部按钮状态 ---------------------------
        deadline = time.monotonic() + open_wait
        while True:
            if not self._wait(context, min(0.5, deadline - time.monotonic())):
                return CustomAction.RunResult(success=False)
            img = self._shot(ctl)
            if img is not None:
                detail = self._ocr(context, img, f"{self.NAME}_Btn", publish_roi)
                if self._stopped(context):
                    return CustomAction.RunResult(success=False)
                state = self._button_text(detail)
                if state == "已发布":
                    diag.record("SharePublish", "关卡已发布")
                    return CustomAction.RunResult(success=True)
                if state == "发布":
                    break
            if time.monotonic() >= deadline:
                diag.record("SharePublish", "未进入详情页")
                self._save_debug(img, "no_detail")
                return CustomAction.RunResult(success=False)

        # ---- ③ 精确点「发布」（绝不吃「已发布」）------------------------
        img = self._shot(ctl)
        if img is None:
            return CustomAction.RunResult(success=False)
        detail = self._ocr(context, img, f"{self.NAME}_Btn2", publish_roi)
        if self._stopped(context):
            return CustomAction.RunResult(success=False)
        state = self._button_text(detail)
        if state == "已发布":
            diag.record("SharePublish", "复查已发布")
            return CustomAction.RunResult(success=True)
        found = _find_text_box(detail, {"发布"}) if state == "发布" else None
        if not found:
            diag.record("SharePublish", "未匹配发布按钮")
            self._save_debug(img, "no_publish_button")
            return CustomAction.RunResult(success=False)

        pbox, _ = found
        diag.record("SharePublish", "准备点击发布")
        if not self._click(context, ctl, pbox):
            return CustomAction.RunResult(success=False)

        # ---- ④ 等待明确发布结果，再允许 pipeline 关闭详情页并分享 ----
        published = self._wait_result(context, ctl, publish_roi, confirm_roi, confirm_wait)
        return CustomAction.RunResult(success=published)

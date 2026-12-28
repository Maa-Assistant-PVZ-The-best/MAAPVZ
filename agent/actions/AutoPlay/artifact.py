"""在游戏主界面或世界地图的「植物 → 神器强化」中切换作业指定的神器。"""

from __future__ import annotations

from typing import Any

# 模型：GPT-6，思考强度：未知。局外沿用自动刷关的入口、翻页和关闭节点。
from .artifact_data import OUTER_ARTIFACTS
from .common import (AutoPlayError, box_center, check_stop, click, controller_of,
                     crop, frame_similarity, loaded_frame, log, match, ocr_text,
                     wait_until)

_ROW = (218, 550, 844, 132)
_VARIANTS = {
    "街机神器": ["get_gold_coins/街机神器.png", "get_gold_coins/街机神器_打勾.png"],
    "进化神器": ["detection_order/检查序列_进化神器1.png", "detection_order/检查序列_进化神器2.png"],
}


def _run_node(context: Any, node: str) -> None:
    # 截断原有的自动选街机神器、回到起点等后继，保留节点本身的识别和动作。
    check_stop(context)
    result = context.run_task(node, {node: {"next": []}})
    if result is None or not result.status.succeeded:
        raise AutoPlayError(f"神器切换失败：{node}")


def _on_page(context: Any, img: Any) -> bool:
    return ocr_text(context, img, (524, 43, 234, 58)) == "神器强化"


def _button(context: Any, img: Any, name: str) -> str:
    """同一帧内核对神器全名、左侧按钮亮绿底和文字。未拥有时该处只有草地。"""
    title = ocr_text(context, img, (262, 109, 206, 68))
    if title == "每神三叉戟神器":  # 实测 OCR 别名
        title = "海神三叉戟神器"
    if title != name:
        return ""
    strip = crop(img, (283, 463, 99, 10)).astype("int16")
    green = strip[..., 1]
    if ((green > 185) & (green > strip[..., 0] + 40) & (green > strip[..., 2] + 40)).mean() < 0.6:
        return ""
    return ocr_text(context, img, (269, 455, 129, 61))


def _find_icon(context: Any, name: str, img: Any) -> tuple[int, int]:
    templates = [f"auto_play/artifact/{OUTER_ARTIFACTS[name]}.png", *_VARIANTS.get(name, [])]
    # 初始位置可能在列表中段。先向右拖至左边界，再向左扫到末端，保留约两格重叠。
    node = "自动打关_切换神器_翻页"
    for start, end in ((365, 915), (915, 365)):
        for _ in range(14):
            check_stop(context)
            if not _on_page(context, img):
                raise AutoPlayError("未确认仍在「神器强化」界面，已停止查找")
            hit = match(context, img, templates, roi=_ROW, threshold=0.82)
            if hit:
                return box_center(hit["box"])
            before = crop(img, _ROW)
            check_stop(context)
            result = context.run_action(node, pipeline_override={node: {
                "begin": [start, 618, 1, 1], "end": [end, 618, 1, 1],
                "duration": 450, "end_hold": 500, "post_delay": 350,
            }})
            if result is None or not result.success:
                raise AutoPlayError("局外神器列表翻页失败")
            img = loaded_frame(context)
            if frame_similarity(before, crop(img, _ROW)) > 0.99:
                break
    raise AutoPlayError(f"未在局外神器列表找到「{name}」，已停止")


# 模型：GPT-6，思考强度：未知。活动作业从主界面打开植物菜单，装备后核对同一个入口。
def equip_artifact(context: Any, name: str, *, from_home: bool = False) -> None:
    """打开神器页，装备并复核后回到原页面。绝不点击卸下、升级或试玩。"""
    if name not in OUTER_ARTIFACTS:
        raise AutoPlayError(f"不支持的局外神器：{name}")
    ctl = controller_of(context)
    log(f"局外切换神器：{name}")
    origin = "主界面" if from_home else "世界地图"

    def at_origin(frame):
        node = "定位_在主界面" if from_home else "定位_地图_ui_植物"
        hit = context.run_recognition(node, frame)
        if not (hit and hit.hit) or _on_page(context, frame):
            return False
        if from_home:
            overlay = context.run_recognition("定位_主界面_非主界面元素", frame)
            if overlay and overlay.hit:
                return False
        return True

    if from_home:
        if not wait_until(context, at_origin, 10000, desc="切换神器前确认主界面"):
            raise AutoPlayError("回忆之旅指定了神器，请从游戏主界面启动")
        _run_node(context, "导航_点击植物")
        _run_node(context, "导航_神器强化_点击")
    else:
        _run_node(context, "导航_自动刷关_切换神器")
    if not wait_until(context, lambda img: _on_page(context, img), 10000, desc="神器强化"):
        raise AutoPlayError("未打开「神器强化」界面")

    def equipped(frame):
        return _on_page(context, frame) and _button(context, frame, name) == "卸下"

    img = loaded_frame(context)
    if not equipped(img):
        point = _find_icon(context, name, img)
        check_stop(context)
        click(ctl, *point, wait_ms=350)
        state = ""

        def selected(frame):
            nonlocal state
            if not _on_page(context, frame):
                return False
            state = _button(context, frame, name)
            return state in ("装备", "卸下")

        if not wait_until(context, selected, 4000, desc=f"确认「{name}」及装备按钮"):
            raise AutoPlayError(f"无法确认「{name}」可装备，请检查是否拥有该神器")
        if state == "装备":
            check_stop(context)
            click(ctl, 332, 483, wait_ms=350)
            if not wait_until(context, equipped, 10000, desc=f"确认已装备「{name}」"):
                raise AutoPlayError(f"未能确认「{name}」已装备，已停止")

    _run_node(context, "自动打关_切换神器_返回")

    # 模型：GPT-6，思考强度：未知。主界面与世界地图都带「植物」，活动必须核对完整主界面。
    if not wait_until(context, at_origin, 10000, desc=f"神器切换后回到{origin}"):
        raise AutoPlayError(f"切换神器后未确认回到{origin}")
    log(f"已装备「{name}」并返回{origin}")

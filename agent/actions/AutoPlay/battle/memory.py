"""回忆之旅结算。区分返回地图的败局和游戏已经自动重开的败局。"""

from ..core.common import AutoPlayError, box_center, check_stop, click, ocr_all, screencap, wait_until
from .modes import belt_visible


def _button(context, img, result):
    roi, label = ((280, 520, 720, 200), "返回地图") if result == "lose" else ((510, 590, 264, 95), "确认")
    for item in ocr_all(context, img, roi):
        if item["score"] >= .8 and "".join(item["text"].split()) == label:
            return box_center(item["box"])
    return None


def _energy_empty(context, img):
    # 右上倒计时归零后有一行大字和绿色确认按钮，常规失败窗口的「返回地图」不会出现。
    b, g, r = img[235:325, 375:905].transpose(2, 0, 1)
    if ((r > 215) & (g > 175) & (b < 135)).mean() < .16:
        return False
    return any(item["score"] >= .8 and "".join(item["text"].split()).rstrip("!！") == "时空能量耗尽"
               for item in ocr_all(context, img, (322, 187, 647, 183)))


def _objective_lost(context, img):
    # 保护植物失败后标题会淡出，黑底上只保留紫色「再试一次」和橙色「返回地图」。
    if (img[100:485:8, 140:1140:8].max(axis=2) < 25).mean() < .96:
        return False
    return bool(_button(context, img, "lose") and any(
        item["score"] >= .8 and "".join(item["text"].split()) == "再试一次"
        for item in ocr_all(context, img, (423, 610, 201, 103))))


def outcome(context, img, *, ctl=None, deadline=None):
    """只认活动结算，目标说明中的「继续」不能计胜。"""
    if belt_visible(img):
        return None
    if _objective_lost(context, img) or (_energy_empty(context, img) and _button(context, img, "confirm")):
        return "lose"
    for item in ocr_all(context, img, (415, 52, 521, 233)):
        text = "".join(item["text"].split()).rstrip("!！")
        if item["score"] < .8:
            continue
        if text == "购买小推车" and ctl is not None:
            # 只在弹窗标题和右上角红叉同时出现时关闭，不碰下方钻石和广告按钮。
            b, g, r = img[106:144, 815:855, :3].transpose(2, 0, 1)
            if ((r > 170) & (b < 90) & (g < 90)).mean() < .08:
                raise AutoPlayError("未确认小推车弹窗关闭键，已停止")
            check_stop(context, deadline)
            click(ctl, 835, 125, wait_ms=500)
            if any("购买小推车" in item["text"] for item in ocr_all(
                    context, screencap(ctl), (414, 158, 452, 88))):
                raise AutoPlayError("小推车弹窗未关闭，已停止操作")
            return None
        if text == "胜利" and _button(context, img, "win"):
            if any("已耗时" in it["text"] for it in ocr_all(context, img, (480, 505, 312, 88))):
                return "win"
        if text in ("挑战失败", "失败", "挑战目标失败", "僵尸们吃掉了") and _button(context, img, "lose"):
            return "lose"
    return None


def finish(context, ctl, result):
    from ..selection.memory import is_memory_map, is_objective

    img = screencap(ctl)
    if outcome(context, img) != result:
        raise AutoPlayError("回忆之旅结算页已变化，未确认本局结果")
    auto_retry = result == "lose" and _energy_empty(context, img)
    point = _button(context, img, "confirm" if auto_retry else result)
    if not point:
        raise AutoPlayError("没有识别到回忆之旅结算按钮")
    check_stop(context)
    click(ctl, *point, wait_ms=1000)

    def settled(frame):
        if auto_retry and is_objective(context, frame):
            context._autoplay_memory_retry = getattr(context, "_autoplay_memory_level", None)
            return True
        return is_memory_map(context, frame)

    if not wait_until(context, settled, 30000, interval_ms=400, desc="回忆之旅结算或自动重开"):
        raise AutoPlayError("未确认返回活动地图或重新进场，已停止连续打关")

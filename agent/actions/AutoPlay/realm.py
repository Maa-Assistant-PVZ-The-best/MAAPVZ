"""时空秘境定位。仅在作业明确要求战斗时，核对详情后点击开始。"""

# 模型：GPT-6，思考强度：未知
import re
import time

import numpy as np

from .common import (AutoPlayError, _ensure_direct, check_stop, click, crop,
                     drag, loaded_frame, log, mask_light_text, wait_until)
from .job import EVENT_MAPS


def _read(context, img, roi):
    """对已定位的单行文字直接识别，避免检测器漏掉单个关号。"""
    JOCR, JRecognitionType, _ = _ensure_direct()
    line = crop(img, roi).copy()
    h, w = line.shape[:2]
    try:
        result = context.run_recognition_direct(
            JRecognitionType.OCR, JOCR(roi=(0, 0, w, h), only_rec=True), line)
    except Exception as exc:
        raise AutoPlayError(f"秘境文字识别失败：{exc}") from exc
    if not result or not result.hit or not result.best_result or result.best_result.score < 0.7:
        return ""
    return re.sub(r"\s+", "", result.best_result.text)


def _list_visible(context, img):
    return (_read(context, img, (556, 43, 165, 48)) == "时空秘境"
            and _read(context, img, (874, 567, 118, 43)) == "立即前往")


def _selected(context, img, name, chapter):
    # 模型：GPT-6，思考强度：未知。整行识别会漏掉 Z，单独核对说明中的完整公司名。
    if name == "Z公司":
        return _read(context, img, (550, 520, 61, 31)) == name
    # 童话森林两章的下方说明相同，必须额外核对海报中的章节。
    return (name in _read(context, img, (361, 510, 505, 39))
            and (not chapter or _read(context, img, (543, 188, 68, 32)) == chapter))


def _bands(mask, gap):
    indexes = np.flatnonzero(mask)
    for group in np.split(indexes, np.flatnonzero(np.diff(indexes) > gap) + 1):
        if group.size:
            yield int(group[0]), int(group[-1])


# 模型：GPT-6，思考强度：未知。仅用于挑选侧栏候选项，前往前仍须逐字核对大海报。
_SIDEBAR_LABELS = {
    "Z公司": ("Z公司", "1公司"),
    "地宫遗迹": ("地宫遗迹",),
    "地宫镇魂": ("地宫镇魂", "地宫销魂"),
}


def _entry(context, img, name, chapter):
    # 侧栏可上下滚动，按图标的深色笔画分行，再读每行的名称和章节。
    rows = (img[191:639, 253:336].min(axis=2) < 110).sum(axis=1) > 12
    for top, bottom in _bands(rows, 9):
        if not 43 <= bottom - top <= 68:
            continue
        y = 191 + bottom
        if name in _SIDEBAR_LABELS:
            if any(_read(context, img, roi) in _SIDEBAR_LABELS[name] for roi in (
                    (269, y - 23, 48, 16), (269, y - 22, 48, 15))):
                return 293, y - 28
            continue
        if _read(context, img, (264, y - 26, 56, 22)) != name:
            continue
        # 模型：GPT-6，思考强度：未知。第二章右上角的奖励图标会干扰整行识别。
        # 缩到章名所在的一行重读，仍需匹配完整章名，并在前往前再核对大海报。
        if not chapter or any(_read(context, img, roi) == chapter for roi in (
                (274, y - 47, 40, 19), (267, y - 55, 54, 28))):
            return 293, y - 28
    return None


def _enter(context, ctl, world):
    name, _, chapter = world.partition("·")
    img = loaded_frame(context)
    if img.shape[:2] != (720, 1280):
        raise AutoPlayError("时空秘境定位需要 1280×720 横屏截图")
    if not _list_visible(context, img):
        # 复用带主界面判定的导航，避免在未知画面执行全局返回或确认。
        arena = _read(context, img, (838, 431, 126, 42)) == "时空秘境"
        entry = "导航_时空秘境_点击" if arena else "导航_时空秘境"
        check_stop(context)
        try:
            detail = context.run_task(entry, {entry: {"timeout": 8000, "next": []}})
        except Exception as exc:
            raise AutoPlayError(f"导航至时空秘境失败：{exc}") from exc
        if not detail or not detail.status.succeeded:
            raise AutoPlayError("导航至时空秘境失败或已取消")
        if not wait_until(context, lambda im: _list_visible(context, im), 8000, desc="时空秘境列表"):
            raise AutoPlayError("未找到时空秘境列表")

    # 先看当前可见项，再回到顶部向下查找。限时项下线时绝不按序号代选。
    for swipe in (None, (235, 570), (570, 235), (570, 235)):
        check_stop(context)
        if swipe:
            drag(ctl, 293, swipe[0], 293, swipe[1], 400)
            time.sleep(0.6)
        img = loaded_frame(context)
        if not _list_visible(context, img):
            raise AutoPlayError("时空秘境列表已关闭")
        if _selected(context, img, name, chapter):
            break
        point = _entry(context, img, name, chapter)
        if point:
            check_stop(context)
            click(ctl, *point, wait_ms=400)
            break
    else:
        raise AutoPlayError(f"列表中未找到「{world}」，请检查活动是否开放")

    def confirmed(im):
        return _list_visible(context, im) and _selected(context, im, name, chapter)

    if not wait_until(context, confirmed, 3500, desc=f"确认秘境「{world}」"):
        raise AutoPlayError(f"无法确认当前秘境为「{world}」，已停止前往")
    check_stop(context)
    click(ctl, 934, 588, wait_ms=500)


# 模型：GPT-6，思考强度：未知
_MODE_X = {"普通": 1056, "困难": 1168}


def _active_mode(context, img):
    # 选中的普通按钮为蓝色，困难为橙色，未选中的按钮为灰色。
    for mode, x in _MODE_X.items():
        b, _, r = img[617:657, x:x + 85].mean(axis=(0, 1))
        if (b - r if mode == "普通" else r - b) > 80:
            if _read(context, img, (x, 645, 85, 39)) == mode + "模式":
                return mode
    return None


def _days(context, img):
    """找白色数字下方的蓝/绿底座，跳过无编号的特殊岛和地图装饰。"""
    ys, xs = np.nonzero(img[235:515, 30:1250].min(axis=2) > 185)
    ys += 235
    xs += 30
    b, g, r = img[ys[:, None] + 30, xs[:, None] + [-9, 0, 9]].mean(axis=1).T
    blue = (b - r > 120) & (g - r > 65) & (b - g > 16)
    green = (g - r > 55) & (g - b > 110)
    xs, ys = xs[blue | green], ys[blue | green]
    found = {}
    # 模型：GPT-6，思考强度：未知。圣诞派对有第 10 天，双位数比单字宽一倍。
    for left, right in _bands(np.bincount(xs), 4):
        width = right - left + 1
        if not 4 <= width <= 26:
            continue
        row = ys[(xs >= left) & (xs <= right)]
        if not 14 <= row.max() - row.min() <= 25:
            continue
        x, y = (left + right) // 2, int(row.max() + row.min()) // 2
        roi = (left - 3, y - 14, width + 6, 28)
        if width <= 17:
            # 绿色光柱会把 7 读成 1。提取白字，去掉动画背景干扰。
            digits = mask_light_text(img, roi, 185)
            label = _read(context, digits, (0, 0, width + 6, 28))
            if not re.fullmatch(r"[1-9]", label):
                continue
        else:
            # 双位数保留原图的字间距。读漏一个数字时不能当成另一关。
            label = _read(context, img, roi)
            if not re.fullmatch(r"[1-9][0-9]", label):
                continue
        day = int(label)
        if found and day <= max(found):
            return {}  # 编号重复或倒序，不在这帧点击。
        found[day] = (x, y + 30)
    return found


# 模型：GPT-6，思考强度：未知。第二章第 8 天没有数字，实机核过普通和困难的底座。
def _forest_boss(img, days):
    """以第 7 天为参照，核对白色骷髅和蓝色眼窝。上方红色僵王动画会消失。"""
    if not days or max(days) != 7:
        return None
    x, y = days[7]
    x, y = x + 575, y + 38
    if x + 24 > img.shape[1]:
        return None
    tile = img[y - 13:y + 13, x - 24:x + 24].astype(np.int16)
    white = tile.min(axis=2) > 168
    blue = (tile[:, :, 0] - tile[:, :, 2] > 70) & (tile[:, :, 0] > 130)
    if (white.sum() >= 300 and blue.sum() >= 320
            and blue[6:13, 10:17].sum() >= 22 and blue[6:13, 31:38].sum() >= 22):
        return x, y
    return None


def _map(context, world, wanted=None):
    """等待加载/滑动结束，连续两帧的模式、关号及位置均须一致。"""
    previous = None
    stable = None

    def ready(img):
        nonlocal previous, stable
        # 模型：GPT-6，思考强度：未知。载入和切换难度时，遮罩下的旧地图也能读到关号。
        waiting = context.run_recognition("定位_全局_等待通讯", img)
        if waiting and waiting.hit:
            previous = None
            return False
        mode = _active_mode(context, img)
        days = _days(context, img) if mode and (not wanted or mode == wanted) else {}
        if world == "童话森林·第二章":
            boss = _forest_boss(img, days)
            if boss:
                days[8] = boss
        if days and previous and previous[0] == mode and days.keys() == previous[1].keys():
            if all(abs(x - previous[1][day][0]) <= 5 and abs(y - previous[1][day][1]) <= 5
                   for day, (x, y) in days.items()):
                stable = mode, days, img
                return True
        previous = mode, days
        return False

    if not wait_until(context, ready, 16000, desc="秘境地图与关号"):
        raise AutoPlayError("等待秘境地图超时，未能确认难度或可选关号")
    return stable


# 模型：GPT-6，思考强度：未知。定位和开战共用同一个关号与按钮校验，定位默认停在详情。
def locate_realm(context, ctl, level, *, start=False):
    world, mode, day = level.get("world"), level.get("mode"), level.get("level")
    if (not isinstance(world, str) or world not in EVENT_MAPS["时空秘境"] or mode not in ("普通", "困难")
            or type(day) is not int or not 1 <= day <= (EVENT_MAPS["时空秘境"][world] or 99)):
        raise AutoPlayError("时空秘境名称、难度或天数不受支持")
    check_stop(context)
    _enter(context, ctl, world)
    active, days, img = _map(context, world)
    if active != mode:
        x = _MODE_X[mode]
        # 有锁的按钮变暗，文字中间也被锁遮挡，任一检查不通过都不点击。
        if (img[617:680, x:x + 85].mean() < 90
                or _read(context, img, (x, 645, 85, 39)) != mode + "模式"):
            raise AutoPlayError(f"{world}的{mode}模式未解锁或未识别")
        check_stop(context)
        click(ctl, x + 42, 650, wait_ms=500)
        _, days, _ = _map(context, world, mode)

    for _ in range(4):
        if day in days:
            break
        if min(days) < day < max(days):
            raise AutoPlayError(f"未识别到第{day}天的可选底座")
        swipe_from, swipe_to = (980, 300) if day > max(days) else (300, 980)
        check_stop(context)
        drag(ctl, swipe_from, 470, swipe_to, 470, 400)
        time.sleep(0.6)
        previous = days
        _, days, _ = _map(context, world, mode)
        if previous.keys() == days.keys() and all(abs(days[d][0] - previous[d][0]) <= 5 for d in days):
            break
    if day not in days:
        raise AutoPlayError(f"未找到「{world}」{mode}第{day}天，请检查是否已解锁")

    log(f"打开「{world}」{mode}第{day}天详情，坐标 {days[day]}")
    check_stop(context)
    click(ctl, *days[day], wait_ms=400)

    def detail(img):
        title = _read(context, img, (527, 86, 225, 57))
        match = re.fullmatch(r"秘境[-－—]第([0-9]+)天", title)
        if not match or _read(context, img, (582, 604, 133, 46)) != "开始游戏":
            return False
        if int(match[1]) != day:
            raise AutoPlayError(f"目标为秘境第{day}天，实际打开了第{match[1]}天，已停止")
        return True

    if not wait_until(context, detail, 5000, desc="核对秘境详情"):
        raise AutoPlayError(f"无法核对秘境第{day}天标题与「开始游戏」按钮，已停止")
    if start:
        img = loaded_frame(context)
        # 实机普通和困难的免费开始按钮均为亮绿底，付费提示或遮罩下禁止点击。
        if not detail(img) or not _start_enabled(img):
            raise AutoPlayError(f"未确认秘境第{day}天的绿色「开始游戏」按钮，已停止")
        check_stop(context)
        click(ctl, 648, 625, wait_ms=750)


# 模型：GPT-6，思考强度：未知。秘境与回忆之旅的详情页共用绿色开始按钮。
def _start_enabled(img):
    if img.shape[:2] != (720, 1280):
        return False
    b, g, r = img[600:643, 578:719].astype("int16").transpose(2, 0, 1)
    return ((g > 140) & (g > r + 60) & (g > b + 50)).mean() > .30


def exit_button(context, img):
    """结算后只处理秘境地图左上角返回，或秘境列表右上角关闭。"""
    from .modes import recognized_button
    if img.shape[:2] != (720, 1280):
        return None
    if _list_visible(context, img):
        point = recognized_button(context, img, "返回主界面_关闭或返回")
        if point and 1015 <= point[0] <= 1080 and 57 <= point[1] <= 125:
            return point
    elif _active_mode(context, img) and _days(context, img):
        point = recognized_button(context, img, "返回主界面_返回按钮")
        if point and point[0] < 80 and point[1] < 70:
            return point
    return None

"""回忆之旅定位、普通作业与三目标挑战。"""

# 模型：GPT-6，思考强度：未知
import re
import time

from agent.plant_card_core import _component_stats

from .common import (AutoPlayError, _box_tuple, _ensure_direct, box_center,
                     check_stop, click, drag, log, mask_light_text, ocr_all,
                     screencap, wait_until)
from .job import EVENT_MAPS, MEMORY_OBJECTIVES

_LAST_DAY = EVENT_MAPS["回忆之旅"]["回忆之旅"]


def _label(context, img, roi, text):
    for item in ocr_all(context, img, roi):
        if item["score"] >= 0.75 and "".join(item["text"].split()) == text:
            return box_center(item["box"])
    return None


def _check_lock(context, img):
    if _label(context, img, (390, 320, 510, 120), "请先完成普通模式以解锁该难度"):
        raise AutoPlayError("回忆之旅困难模式未解锁，请先完成普通模式")


def _choose_mode(context, ctl, mode):
    # 竞技菜单展开后底部仍能读到「竞技」，优先识别菜单，避免再次点击收起。
    stage = "入口"
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        check_stop(context)
        img = screencap(ctl)
        if img.shape[:2] != (720, 1280):
            raise AutoPlayError("回忆之旅定位需要 1280×720 横屏截图")
        _check_lock(context, img)
        waiting = context.run_recognition("定位_全局_等待通讯", img)
        if not (waiting and waiting.hit):
            if _label(context, img, (260, 15, 170, 80), "回忆之旅"):
                point = _label(context, img, (630, 125, 370, 260), mode + "模式")
                if point:
                    check_stop(context)
                    log(f"回忆之旅：选择{mode}模式")
                    click(ctl, *point)
                    return
            elif stage != "难度选择":
                point = _label(context, img, (550, 530, 145, 90), "回忆之旅")
                if point:
                    check_stop(context)
                    click(ctl, *point)
                    stage = "难度选择"
                elif stage == "入口":
                    home = context.run_recognition("定位_在主界面", img)
                    if not (home and home.hit):
                        raise AutoPlayError("请从主界面、竞技菜单或回忆之旅难度选择页开始定位")
                    arena = context.run_recognition("导航_点击竞技", img)
                    if not (arena and arena.hit and arena.box):
                        raise AutoPlayError("主界面未找到竞技入口")
                    check_stop(context)
                    click(ctl, *box_center(_box_tuple(arena.box)))
                    stage = "竞技菜单"
        time.sleep(0.2)
    raise AutoPlayError(f"等待回忆之旅{stage}超时，无法选择{mode}模式")


# 模型：GPT-6，思考强度：未知
def _day_points(context, img):
    """从白字连通域单独读号。录屏中的绿光普通节点、红光骷髅节点使用相同字形。"""
    JOCR, JRecognitionType, _ = _ensure_direct()
    mask = mask_light_text(img, (0, 170, 1280, 410))[:, :, 0] == 0
    points = {}
    for x, y, w, h in _component_stats(mask):
        if not (4 <= w <= 18 and 17 <= h <= 26 and 30 <= x <= 1230):
            continue
        y += 170
        tile = img[y - 3:y + h + 3, x - 5:x + w + 5]
        b, g, r = tile.mean(axis=(0, 1))
        # 模型：GPT-6，思考强度：未知。已通关的普通节点从绿光变为蓝灰色，如重打第 1 天。
        cleared = b > g + 12 and g > r + 16 and b < 190
        if not cleared and (max(r, g) < b + 25 or abs(r - g) < 25):
            continue
        check_stop(context)
        digits = mask_light_text(tile, (0, 0, tile.shape[1], tile.shape[0]))
        detail = context.run_recognition_direct(
            JRecognitionType.OCR, JOCR(only_rec=True, threshold=0.85), digits)
        if not (detail and detail.hit and detail.best_result):
            continue
        text = detail.best_result.text.strip()
        if not re.fullmatch("[1-9]", text) or int(text) > _LAST_DAY:
            continue
        if int(text) in points:
            return {}
        # 录屏中可点击的发光底座在关号中心下方约 30 像素。
        points[int(text)] = (x + w // 2, y + h // 2 + 30)
    return points


def _open_day(context, ctl, day):
    # 进入地图和滑动期间都可能看到移动中的关号。仅点击连续两帧稳定的实读结果。
    previous = {}
    swipes = 0
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        check_stop(context)
        img = screencap(ctl)
        _check_lock(context, img)
        waiting = context.run_recognition("定位_全局_等待通讯", img)
        if (waiting and waiting.hit) or not _label(context, img, (0, 70, 230, 90), "禁用植物列表："):
            previous = {}
            time.sleep(0.25)
            continue
        points = _day_points(context, img)
        if points and points.keys() == previous.keys() and all(
                abs(x - previous[n][0]) <= 5 and abs(y - previous[n][1]) <= 5
                for n, (x, y) in points.items()):
            check_stop(context)
            if day in points:
                log(f"回忆之旅：打开第{day}天")
                click(ctl, *points[day])
                return
            if swipes >= 8 or min(points) < day < max(points):
                break
            start, end = (900, 420) if day > max(points) else (420, 900)
            drag(ctl, start, 335, end, 335, 600)
            swipes += 1
            points = {}
        previous = points
        time.sleep(0.25)
    raise AutoPlayError(f"回忆之旅地图未能确认第{day}天的位置，已停止")


# 模型：GPT-6，思考强度：未知。定位和开战使用同一个标题白名单。
def _detail_day(context, img):
    for item in ocr_all(context, img, (435, 65, 405, 88)):
        match = re.fullmatch(r"回忆之旅[-－—]?第([0-9]+)天", "".join(item["text"].split()))
        if match and item["score"] >= .85:
            return int(match[1])
    return None


def locate_memory(context, ctl, level):
    mode, day = level["mode"], level["level"]
    if mode not in ("普通", "困难") or type(day) is not int or not 1 <= day <= _LAST_DAY:
        raise AutoPlayError(f"回忆之旅目前仅支持普通或困难模式的第 1 至 {_LAST_DAY} 天定位")
    _choose_mode(context, ctl, mode)
    _open_day(context, ctl, day)

    def confirmed(img):
        if not _label(context, img, (530, 570, 243, 103), "开始游戏"):
            return False
        actual = _detail_day(context, img)
        if actual is not None and actual != day:
            raise AutoPlayError(f"回忆之旅目标为第{day}天，实际打开了第{actual}天，已停止")
        return actual == day

    if not wait_until(context, confirmed, 8000, desc="回忆之旅关卡详情"):
        raise AutoPlayError(f"回忆之旅未能同时确认第{day}天标题和「开始游戏」按钮")
    log(f"已定位至回忆之旅{mode}模式第{day}天详情")


# 模型：GPT-6，思考强度：未知。先核对整页，再区分绿色勾、空白底和未能确认的状态。
def _target_state(img, y):
    # 模型：GPT-6，思考强度：未知。空框和浅色面板同色，先确认四边轮廓再判断内部。
    if img.shape[:2] != (720, 1280):
        raise AutoPlayError("确认回忆之旅挑战勾选状态需要 1280×720 横屏截图")
    b, g, r = img[y-18:y+18, 651:687].transpose(2, 0, 1)
    border = (b < 100) & (g < 140) & (r < 170)
    if min(border[:5, 6:30].mean(), border[-5:, 6:30].mean(),
           border[6:30, :5].mean(), border[6:30, -5:].mean()) < .20:
        raise AutoPlayError("未确认挑战目标勾选框边缘，已停止")
    b, g, r = img[y-13:y+13, 656:682].astype("int16").transpose(2, 0, 1)
    green = ((g > 158) & (g > r + 20) & (g > b + 70)).mean()
    empty = ((r > 210) & (g > 205) & (b > 120)).mean()
    if green > .25 and empty > .30:
        return True
    if green < .02 and empty > .85:
        return False
    raise AutoPlayError("看不清挑战目标勾选框，已停止")


# 模型：GPT-6，思考强度：未知。重打时「(完成)」只表示历史成绩，仍需核对本局勾选框。
def _objective_matches(context, img, roi, expected):
    for item in ocr_all(context, img, roi):
        text = "".join(item["text"].split())
        if item["score"] >= .75 and text in (expected, expected + "(完成)", expected + "（完成）"):
            return True
    return False


# 模型：GPT-6，思考强度：未知。用作业所选天数复核详情，换关后仍须逐项匹配目标。
def _challenge_detail(context, img, day, *, enable=True):
    from .realm import _start_enabled
    if img.shape[:2] != (720, 1280) or _detail_day(context, img) != day:
        raise AutoPlayError(f"未确认回忆之旅第 {day} 天标题")
    if enable:
        if not _label(context, img, (349, 194, 198, 64), "风平浪静"):
            raise AutoPlayError("回忆之旅机制与作业不符，请检查本周关卡")
        for i, expected in enumerate(MEMORY_OBJECTIVES):
            if not _objective_matches(context, img, (688, 390+45*i, 260, 45), expected):
                raise AutoPlayError(f"未确认第 {i+1} 项「{expected}」，目标可能已经更新，停止开战")
    elif not _label(context, img, (707, 320, 220, 74), "挑战目标"):
        raise AutoPlayError("未确认回忆之旅挑战目标区域，停止开战")
    point = _label(context, img, (530, 570, 243, 103), "开始游戏")
    if not point or not _start_enabled(img):
        raise AutoPlayError("未确认回忆之旅绿色「开始游戏」按钮")
    return point


# 模型：GPT-6，思考强度：未知。普通作业清空三项，明确的挑战作业才全选。
def start_challenge(context, ctl, level, *, enable=True):
    day = level["level"]
    img = screencap(ctl)
    _challenge_detail(context, img, day, enable=enable)
    rows = (415, 460, 505)
    selected = [_target_state(img, y) for y in rows]
    for i, y in enumerate(rows):
        if selected[i] == enable:
            continue
        check_stop(context)
        click(ctl, 669, y, wait_ms=350)
        img = screencap(ctl)
        selected = [_target_state(img, row) for row in rows]
        if selected[i] != enable:
            raise AutoPlayError(f"未能{'选中' if enable else '取消'}第 {i+1} 项挑战，停止开战")
    img = screencap(ctl)
    point = _challenge_detail(context, img, day, enable=enable)
    if not all(_target_state(img, y) == enable for y in rows):
        raise AutoPlayError("三项挑战勾选状态与作业不符，停止开战")
    check_stop(context)
    status = "已全选：" + "、".join(MEMORY_OBJECTIVES) if enable else "已确认三项目标均未勾选"
    log(f"回忆之旅{level['mode']}第 {day} 天{status}")
    click(ctl, *point, wait_ms=750)
    if not enable:
        return

    # 模型：GPT-6，思考强度：未知。局内再次确认三项目标，点击继续后由所选玩法核对进场。
    def ready(frame):
        if not _label(context, frame, (510, 202, 255, 65), "挑战目标"):
            return False
        if not all(_objective_matches(context, frame, (504, 272+41*i, 360, 41), title)
                   for i, title in enumerate(MEMORY_OBJECTIVES)):
            return False
        go = _label(context, frame, (545, 495, 185, 110), "继续")
        if not go:
            return False
        check_stop(context)
        click(ctl, *go, wait_ms=500)
        return True

    if not wait_until(context, ready, 25000, interval_ms=350, desc="局内三目标核对"):
        raise AutoPlayError("未能同时确认局内三个目标，已停止")


# 模型：GPT-6，思考强度：未知。普通作业若遇到挑战弹窗，只放行内容区域为空的「继续」。
def dismiss_empty_goals(context, ctl, img):
    if not _label(context, img, (510, 202, 255, 65), "挑战目标"):
        return False
    go = _label(context, img, (545, 495, 185, 110), "继续")
    if not go:
        return True
    body = img[268:490, 370:910]
    if (body.min(axis=2) < 130).mean() > .002:
        raise AutoPlayError("本局未选择挑战，局内仍出现挑战内容，已停止")
    check_stop(context)
    click(ctl, *go, wait_ms=500)
    return True


# 模型：GPT-6，思考强度：未知。活动胜利页显示「胜利！」「已耗时…秒」「确认」，没有普通关的「继续」。
def challenge_result(context, img):
    from .modes import belt_visible
    if belt_visible(img):
        return None
    for item in ocr_all(context, img, (415, 52, 521, 233)):
        text = "".join(item["text"].split()).rstrip("!！")
        if text == "胜利" and item["score"] >= .80:
            if (_label(context, img, (510, 590, 264, 95), "确认") and
                    any("已耗时" in it["text"] for it in ocr_all(context, img, (480, 505, 312, 88)))):
                return "win"
        if text in ("挑战失败", "失败", "挑战目标失败") and item["score"] >= .8:
            return "lose"
    return None


def confirm_challenge(context, ctl, result):
    """确认本局结算，随后由通用返回流程等待退出。"""
    img = screencap(ctl)
    # 模型：GPT-6，思考强度：未知。失败时只允许已核实的「返回地图」，不点确认或复活。
    if result not in ("win", "lose") or challenge_result(context, img) != result:
        raise AutoPlayError("回忆之旅结算页已变化，停止挑战")
    if result == "lose":
        point = _label(context, img, (300, 560, 680, 160), "返回地图")
        if not point:
            raise AutoPlayError("回忆之旅挑战失败，未找到「返回地图」，已停在失败页")
    else:
        point = _label(context, img, (510, 590, 264, 95), "确认")
        if not point:
            raise AutoPlayError("回忆之旅未找到胜利确认按钮")
    check_stop(context)
    click(ctl, *point, wait_ms=1000)


# 模型：GPT-6，思考强度：未知。地图过场时文字先出现，返回键尚未生效。重试前逐帧核实页面和按钮。
def exit_button(context, frame):
    from .modes import recognized_button
    if _label(context, frame, (0, 70, 230, 90), "禁用植物列表："):
        point = recognized_button(context, frame, "返回主界面_返回按钮")
        if point and point[0] < 80 and point[1] < 70:
            return point
    elif _label(context, frame, (260, 15, 170, 80), "回忆之旅"):
        return recognized_button(context, frame, "定位_特殊界面_回忆之旅")
    return None

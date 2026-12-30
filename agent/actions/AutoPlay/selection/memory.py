"""回忆之旅的入口、地图选天和挑战目标核验。"""

import re

from ..battle import modes
from ..core.common import (AutoPlayError, _ensure_direct, box_center, check_stop, click,
                           controller_of, drag, log, mask_light_text, ocr_all, wait_until)
from ..recall_series import RECALL_DAYS
from ..tools.plant_card_core import _component_stats
from .card_select import on_selection_page


# 作业与世界地图共用“简单”，回忆的难度面板标为“普通模式”。
_MODES = {"简单": ("普通模式", "简单模式"), "困难": ("困难模式",)}
_MAP_CAPTIONS = ("禁用植物列表：", "禁用植物列表:", "禁用植物列表")
_GOAL_ROWS = (415, 460, 505)


def _label(context, img, roi, *labels):
    for item in ocr_all(context, img, roi):
        if item["score"] >= .75 and "".join(item["text"].split()) in labels:
            return box_center(item["box"])
    return None


def _wait(context, check, desc, timeout_ms=30000):
    """只把已加载的画面交给当前步骤。返回通过核验的坐标或进场类型。"""
    result = None

    def ready(img):
        nonlocal result
        if img.shape[:2] != (720, 1280):
            raise AutoPlayError("回忆之旅导航需要 1280×720 横屏截图")
        loading = context.run_recognition("定位_全局_等待通讯", img)
        if loading and loading.hit:
            return False
        modes.reject_purchase(context, img)
        result = check(img)
        return bool(result)

    if not wait_until(context, ready, timeout_ms, interval_ms=250, desc=desc):
        raise AutoPlayError(f"等待{desc}超时，已停止回忆之旅导航")
    return result


def _tap(context, point, delay=650):
    check_stop(context)
    click(controller_of(context), *point, wait_ms=delay)


def _map_points(context, img):
    # 转场菊花和详情遮罩后仍有禁用植物栏，必须同时看到未被遮挡的关号。
    if img.shape[:2] != (720, 1280) or not _label(context, img, (0, 70, 230, 90), *_MAP_CAPTIONS):
        return {}
    # 退出活动回到主界面后，背景有时仍是上次的回忆地图。
    if modes.recognized_button(context, img, "导航_点击星系"):
        return {}
    return _day_points(context, img)


def is_memory_map(context, img):
    """结算返回地图时，确认过场结束且关卡节点已经加载。"""
    loading = context.run_recognition("定位_全局_等待通讯", img)
    return not (loading and loading.hit) and bool(_map_points(context, img))


def _difficulty_page(context, img):
    return _label(context, img, (260, 15, 170, 80), "回忆之旅")


def _back(context, img):
    for node in ("返回主界面_返回按钮", "返回主界面_返回按钮_异格"):
        point = modes.recognized_button(context, img, node)
        if point and point[0] < 80 and point[1] < 70:
            return point
    return None


def exit_button(context, img):
    if is_memory_map(context, img):
        return _back(context, img)
    if _difficulty_page(context, img):
        return modes.recognized_button(context, img, "定位_特殊界面_回忆之旅")
    return None


def leave_memory(context):
    """最后一局结束后由地图退到难度页，再退出，过场中不点通用确认。"""
    home_seen = False

    def at_home(img):
        nonlocal home_seen
        home = context.run_recognition("定位_在主界面", img)
        if home and home.hit:
            overlay = context.run_recognition("定位_主界面_非主界面元素", img)
            if not (overlay and overlay.hit):
                if home_seen:
                    return True
                home_seen = True
                return False
        home_seen = False
        point = exit_button(context, img)
        if point:
            _tap(context, point, 1200)
        return False

    _wait(context, at_home, "从回忆之旅返回主界面")
    context._autoplay_memory_mode = None


def _check_lock(context, img):
    if _label(context, img, (390, 320, 510, 120), "请先完成普通模式以解锁该难度", "请先完成简单模式以解锁该难度"):
        raise AutoPlayError("回忆之旅困难模式未解锁，请先完成简单模式")


def _arena_entry(context, img):
    # 竞技项随活动轮换，六项菜单在右上，七项菜单在左下。
    return (_label(context, img, (550, 530, 145, 90), "回忆之旅")
            or _label(context, img, (963, 401, 151, 85), "回忆之旅"))


def _choose_mode(context, mode):
    stage = "入口"

    def enter(img):
        nonlocal stage
        _check_lock(context, img)
        if _difficulty_page(context, img):
            button = _label(context, img, (630, 125, 370, 260), *_MODES[mode])
            if button:
                log(f"回忆之旅：选择{mode}模式")
                _tap(context, button)
                return True
            return False
        if _map_points(context, img):
            # 地图不显示难度。只沿用本次动作中已成功进入的难度，首次从地图启动则退回重选。
            if getattr(context, "_autoplay_memory_mode", None) == mode:
                return True
            back = _back(context, img)
            if back:
                _tap(context, back, 1100)
            return False
        if stage == "难度选择":
            return False
        # 菜单展开后底栏的竞技入口仍可见，先判菜单，防止再次点击将其收起。
        menu = _arena_entry(context, img)
        if menu:
            _tap(context, menu)
            stage = "难度选择"
        elif stage == "入口":
            home = context.run_recognition("定位_在主界面", img)
            # 普通世界地图的底栏也有竞技，直接进入即可。
            if (home and home.hit) or modes.recognized_button(context, img, "导航_点击星系"):
                arena = modes.recognized_button(context, img, "导航_点击竞技")
                if arena:
                    _tap(context, arena)
                    stage = "竞技菜单"
        return False

    _wait(context, enter, f"进入回忆之旅{mode}模式")


def _read_digit(context, img, roi):
    check_stop(context)
    JOCR, recognition_type, _ = _ensure_direct()
    digits = mask_light_text(img, roi)
    detail = context.run_recognition_direct(
        recognition_type.OCR, JOCR(only_rec=True, threshold=.85), digits)
    if detail and detail.hit and detail.best_result:
        text = detail.best_result.text.strip()
        if re.fullmatch("[1-9]", text) and int(text) <= RECALL_DAYS:
            return int(text)
    return None


def _day_points(context, img):
    """单独读底座上的白色关号，过滤背景装饰和底栏数字。"""
    mask = mask_light_text(img, (0, 170, 1280, 410))[:, :, 0] == 0
    points = {}
    for x, y, w, h in _component_stats(mask):
        if not (4 <= w <= 18 and 17 <= h <= 26 and 30 <= x <= 1230):
            continue
        y += 170
        tile = img[y-3:y+h+3, x-5:x+w+5]
        b, g, r = tile.mean(axis=(0, 1))
        # 亮绿、红色骷髅，以及通关后变为蓝灰色的普通节点。
        # 地图最右侧的僵王头像会被读成「1」，其蓝绿差仅 14，已过关的数字底色差至少 22。
        cleared = b > g + 18 and g > r + 16 and b < 205
        if not cleared and (max(r, g) < b + 25 or abs(r - g) < 25):
            continue
        number = _read_digit(context, tile, (0, 0, tile.shape[1], tile.shape[0]))
        if number is None:
            continue
        if number in points:
            return {}
        points[number] = (x + w // 2, y + h // 2 + 30)
    if RECALL_DAYS in points:
        points = {n: p for n, p in points.items() if p[0] <= points[RECALL_DAYS][0]}
    return points


def _open_day(context, day):
    previous = {}

    def found(img):
        nonlocal previous
        _check_lock(context, img)
        points = _map_points(context, img)
        # 进场动画、惯性滑动时已可见关号，只点击连续两帧位置稳定的节点。
        stable = points and points.keys() == previous.keys() and all(
            abs(x - previous[n][0]) <= 5 and abs(y - previous[n][1]) <= 5
            for n, (x, y) in points.items())
        previous = points
        if not stable:
            return False
        if day in points:
            return points[day]
        if min(points) < day < max(points):
            return False
        start, end = (900, 420) if day > max(points) else (420, 900)
        check_stop(context)
        drag(controller_of(context), start, 335, end, 335, 600)
        previous = {}
        return False

    # 通关后常停在最右侧，需要跨多屏回到起点，保留每页两帧核对的时间。
    point = _wait(context, found, f"回忆之旅地图第{day}天节点", 90000)
    _tap(context, point)


def _goal_selected(img, y):
    """先核验勾选框四边，再区分绿色勾和空白底。历史完成标记不表示本局已勾选。"""
    b, g, r = img[y-18:y+18, 651:687].transpose(2, 0, 1)
    edge = (b < 100) & (g < 140) & (r < 170)
    if min(edge[:5, 6:30].mean(), edge[-5:, 6:30].mean(),
           edge[6:30, :5].mean(), edge[6:30, -5:].mean()) < .20:
        raise AutoPlayError("无法确认回忆之旅挑战目标勾选框")
    b, g, r = img[y-13:y+13, 656:682].astype("int16").transpose(2, 0, 1)
    green = ((g > 158) & (g > r + 20) & (g > b + 70)).mean()
    empty = ((r > 210) & (g > 205) & (b > 120)).mean()
    if green > .25 and empty > .30:
        return True
    if green < .02 and empty > .85:
        return False
    raise AutoPlayError("无法确认回忆之旅挑战目标勾选状态")


def _detail_day(context, img):
    for item in ocr_all(context, img, (435, 65, 405, 88)):
        title = re.fullmatch(r"回忆之旅[-－—]?第([0-9]+|s)天", "".join(item["text"].split()))
        if not title or item["score"] < .85:
            continue
        # 第 5 天整行曾识别为“第s天”，只接受该误读，且单独复核白字数字。
        if title[1] == "s":
            return 5 if _read_digit(context, img, (701, 94, 28, 44)) == 5 else None
        return int(title[1])
    return None


def _start_day(context, day, goal=None):
    changed = set()

    def checked(img):
        actual = _detail_day(context, img)
        if actual is None:
            return False
        if actual != day:
            raise AutoPlayError(f"目标为回忆之旅第{day}天，实际打开了第{actual}天")
        button = _label(context, img, (530, 570, 243, 103), "开始游戏")
        if not button or not _label(context, img, (707, 320, 220, 74), "挑战目标"):
            return False
        b, g, r = img[600:643, 578:719].astype("int16").transpose(2, 0, 1)
        if ((g > 140) & (g > r + 60) & (g > b + 50)).mean() <= .30:
            return False
        # 藤蔓关只有勾选保护目标才会预置可附着的植物。按文字定位，避免误勾其他挑战。
        wanted = {y for y in _GOAL_ROWS if goal and _label(context, img, (690, y-23, 346, 46), goal)}
        if goal and len(wanted) != 1:
            raise AutoPlayError(f"未找到唯一的挑战目标「{goal}」，请确认本期关卡")
        selected = {y for y in _GOAL_ROWS if _goal_selected(img, y)}
        if selected == wanted:
            return button
        row = min(selected ^ wanted)
        if row in changed:
            raise AutoPlayError("回忆之旅挑战目标未能切换，停止开战")
        _tap(context, (669, row), 350)
        changed.add(row)
        return False

    point = _wait(context, checked, f"回忆之旅第{day}天详情及绿色开始游戏按钮", 10000)
    _tap(context, point, 750)


def is_objective(context, img):
    return bool(_label(context, img, (510, 202, 255, 65), "挑战目标")
                and _label(context, img, (545, 495, 185, 110), "继续"))


def _wait_entry(context, job):
    def entered(img):
        if _label(context, img, (510, 202, 255, 65), "挑战目标"):
            go = _label(context, img, (545, 495, 185, 110), "继续")
            if go:
                expected = job["level"].get("goal", "未选择任何挑战目标")
                if not _label(context, img, (370, 268, 540, 222), expected, "●" + expected, "○" + expected):
                    raise AutoPlayError(f"回忆之旅局内未能确认「{expected}」，已停止")
                _tap(context, go, 500)
            return False
        if modes.dismiss_objective(context, img):
            return False
        if on_selection_page(context, img):
            return "selection"
        if modes.recognized_button(context, img, "通用_重开_暂停") and modes.in_battle(context, img, job):
            return "battle"
        return False

    return _wait(context, entered, "回忆之旅选卡页或战斗界面")


def open_memory(context, job):
    """按作业选择难度和天数，返回 selection（选卡）或 battle（直接进场）。"""
    level = job["level"]
    mode, day = level["mode"], level["level"]
    if not isinstance(mode, str) or mode not in _MODES or type(day) is not int or not 1 <= day <= RECALL_DAYS:
        raise AutoPlayError(f"回忆之旅需要简单或困难模式和第1至{RECALL_DAYS}天的作业")
    log(f"回忆之旅：{mode}模式第{day}天")
    retry = getattr(context, "_autoplay_memory_retry", None)
    context._autoplay_memory_retry = None
    if retry is not None:
        if retry != (mode, day):
            raise AutoPlayError("自动重开的关卡与作业不符，已停止")
        return _wait_entry(context, job)
    _choose_mode(context, mode)
    _open_day(context, day)
    _start_day(context, day, level.get("goal"))
    entry = _wait_entry(context, job)
    context._autoplay_memory_mode = mode
    context._autoplay_memory_level = (mode, day)
    return entry

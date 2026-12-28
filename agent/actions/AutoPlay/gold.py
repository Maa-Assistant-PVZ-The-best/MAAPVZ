"""功夫世界第 18 天。沿用选卡页的变身茄子，收金后只重开，不结算。"""
# 模型：GPT-6，思考强度：未知
import re
import time

from . import battle, card_select, modes, operations
from .common import (AutoPlayError, _notify, box_center, check_stop, controller_of, crop,
                     frame_similarity, log, ocr_text, read_number, screencap, wait_until)
from .job import DEFAULT_RECOGNIZE, resolve_board


def _check_screen(context, img, width):
    if img.shape[:2] != (720, width) or width not in (1280, 1600):
        raise AutoPlayError("刷金请使用 16∶9 或 20∶9 横屏，保持同一分辨率")
    modes.reject_purchase(context, img)


def _check_selection(context, img, width):
    _check_screen(context, img, width)
    if "选择你的植物" not in ocr_text(context, img, [250, 0, 780, 70]):
        raise AutoPlayError("请先进入功夫世界第 18 天，填满卡槽，停在选卡页启动刷金")
    card_select.check_gold_cards(context, img)


# 模型：GPT-6，思考强度：未知。卡槽无需重选，阳光和卡费都以本局布阵页为准。
def _prepare(context, ctl, job, selection):
    rec = job["battle"]["recognize"]
    width = selection.shape[1]
    card_select._start_battle(context, ctl, job, selection=selection)
    before = None

    def ready(img):
        nonlocal before
        _check_screen(context, img, width)
        title = ocr_text(context, img, [width - 650, 63, 305, 61])
        if re.sub(r"[\s\-·—]", "", title) != "功夫世界第18天" or not modes.start_button(context, img):
            return False
        sun = battle.read_sun(context, img, rec)
        copy = battle.card_cost(context, img, rec, 2)
        magnet = battle.card_cost(context, img, rec, 3)
        if sun is None or copy is None or magnet is None:
            return False
        cost = 14 * copy + magnet
        if sun < cost:
            raise AutoPlayError(f"本局有 {sun} 阳光，布阵需要 {cost}，请检查植物费用和难度")
        before = img
        return True

    if not wait_until(context, ready, 4500, desc="功夫世界第 18 天布阵页"):
        raise AutoPlayError("无法核对功夫世界第 18 天、阳光或卡费，未布阵")
    return before


# 模型：GPT-6，思考强度：未知。复制卡会变身，必须在短时间内完成布阵。按列连续拖动后一次核对。
def _formation(context, job, board, before):
    rec = job["battle"]["recognize"]
    width = before.shape[1]
    slots = rec["card_slots"]
    points = {"吸金磁": box_center(slots[2]), "复制卡": box_center(slots[1])}
    commands = []
    regions = []
    for col in range(1, 4):
        for row in range(1, 6):
            plant = "吸金磁" if (row, col) == (1, 1) else "复制卡"
            key = f"位置{row}_{col}"
            x, y = box_center(board[row, col])
            if width == 1600:
                x -= 80
            points[key] = (x, y)
            commands.append(f"swipe:{plant},{key},40")
            regions.append((x - 28, y - 30, 56, 60))
    operations.batch(context, "@0;{!" + ";".join(commands) + "}", points)

    placed_frame = None

    def placed(img):
        nonlocal placed_frame
        _check_screen(context, img, width)
        if not all(frame_similarity(crop(before, rect), crop(img, rect)) < .89 for rect in regions):
            return False
        placed_frame = img
        return True

    if not wait_until(context, placed, 1200, interval_ms=60, desc="吸金磁和 14 株复制卡"):
        raise AutoPlayError("未确认左侧三列已种满，请检查模拟器拖动速度和卡组")
    modes.start_attack(context, controller_of(context), rec, None, placed_frame=placed_frame)


# 模型：GPT-6，思考强度：未知。右下角金币栏只在入账时出现，跳字期间不能把一次读数当成收益。
def _collect(context, width):
    def visible(img):
        _check_screen(context, img, width)
        return read_number(context, img, [width - 290, 637, 181, 80]) is not None

    if not wait_until(context, visible, 9000, interval_ms=120, desc="吸金磁收金"):
        raise AutoPlayError("未看到金币到账，请检查复制卡变身后能否产金币、吸金磁能否收取")
    # 留出最后一批金币飞入的时间，期间仍然响应停止。
    until = time.monotonic() + 1.5
    while time.monotonic() < until:
        check_stop(context)
        time.sleep(.05)


def run_gold(context, rounds):
    value = str(rounds).strip()
    if not re.fullmatch(r"0|[1-9][0-9]{0,2}", value):
        raise AutoPlayError("刷金轮数请填 0 至 999 的整数，0 表示一直刷到手动停止")
    count = int(value)
    check_stop(context)
    ctl = controller_of(context)
    img = screencap(ctl)
    width = img.shape[1]
    _check_selection(context, img, width)
    rec = dict(DEFAULT_RECOGNIZE, start_battle_roi=[width - 210, 640, 190, 70])
    job = {"level": {"world": "功夫世界", "level": 18, "gameplay": "坚不可摧"},
           "battle": {"recognize": rec}}
    board = resolve_board(job)
    done = 0
    while not count or done < count:
        check_stop(context)
        progress = f"功夫 18 · 第 {done + 1}/{count or '∞'} 轮"
        _notify(context, f"{progress} · 保留原阶，准备布阵")
        before = _prepare(context, ctl, job, img)
        _formation(context, job, board, before)
        _collect(context, width)
        _notify(context, f"{progress} · 已看到金币栏，正在重开")
        battle._restart_battle(context, ctl, job, [], None, keep_cards=True)
        img = screencap(ctl)
        _check_selection(context, img, width)
        done += 1
        log(f"功夫 18 已完成 {done} 轮")
    _notify(context, f"功夫 18 已完成 {done} 轮，停在选卡页")
    return True

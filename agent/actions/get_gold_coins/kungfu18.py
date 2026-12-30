"""首次导航和配卡，快速布阵，确认收金后保留卡组重开。"""
import re
import time
from collections import Counter

from agent.select_plant.inner import DEFAULT_SLOT_ROI, GREEN_THRESHOLD
from ..AutoPlay.battle import battle, modes, operations
from ..AutoPlay.battle.collection import Collector
from ..AutoPlay.core.common import (AutoPlayError, box_center, check_stop, controller_of, crop,
                                   frame_similarity, loaded_frame, log,
                                   mean_saturation, notify, ocr_text,
                                   read_number, screencap, wait_until)
from ..AutoPlay.parsing.job import preflight_card_selection, resolve_board
from ..AutoPlay.selection.card_select import deck_ready, on_selection_page, prepare_cards, start_battle
from ..AutoPlay.selection.level_select import select_level
from .recharge import RechargePause


def prepare_formation(job):
    """按作业顺序解析卡槽、棋盘落点及开战后的收金步骤。"""
    cards, farm = job["cards"], job["farm"]
    steps = job["battle"]["steps"]
    if job["level"]["gameplay"] != "坚不可摧" or not 2 <= len(cards) <= len(DEFAULT_SLOT_ROI):
        raise AutoPlayError("选卡页重开需要坚不可摧关卡和已指定的卡槽")
    copy, source = farm.get("copy_slot"), farm.get("copy_of")
    if not all(type(i) is int and 1 <= i <= len(cards) for i in (copy, source)) or copy == source:
        raise AutoPlayError("copy_slot 和 copy_of 必须指向两个不同的有效卡槽")
    slots = {c["plant"]: i for i, c in enumerate(cards, 1)}
    if len(slots) != len(cards) or "任意" in slots or any(c["tier"]["value"] for c in cards):
        raise AutoPlayError("保留卡组时请按槽位填写不同的卡名并保持原阶")
    if cards[copy - 1]["plant"] != "变身茄子" or source != copy - 1:
        raise AutoPlayError("变身茄子必须紧跟要复制的植物")
    preflight_card_selection(job)
    tail = ["start", "wait", "restart"]
    if len(steps) <= len(tail) or [s["op"] for s in steps[-len(tail):]] != tail:
        raise AutoPlayError("布阵后应依次为开战、到账后等待、重开")
    timeout, tap = farm.get("collect_timeout_ms"), farm.get("tap")
    if type(farm.get("recharge_before_each", False)) is not bool:
        raise AutoPlayError("farm.recharge_before_each 必须为布尔值")
    delay = farm.get("collect_delay_ms")
    if not job["battle"]["recognize"]["auto_collect"]["enabled"]:
        raise AutoPlayError("选卡页重开需要开启 farm.auto_collect 全屏拾取")
    if (type(timeout) is not int or timeout <= 0 or type(delay) is not int or delay < 0
            or steps[-2].get("ms", -1) < 0):
        raise AutoPlayError("请填写有效的收金超时和等待毫秒数")
    if (not isinstance(tap, dict) or set(tap) != {"hold_ms", "select_gap_ms", "plant_gap_ms"}
            or any(type(ms) is not int or ms < 0 for ms in tap.values()) or not tap["hold_ms"]):
        raise AutoPlayError("farm.tap 需要正整数按压时间和非负整数选卡、种植间隔")

    board = resolve_board(job)
    targets = {}
    for step in steps[:-len(tail)]:
        if (step["op"] != "deploy" or step["plant"] not in slots
                or step.get("try_next") or step.get("ready_timeout_ms")):
            raise AutoPlayError("开战前只支持使用已有卡槽连续部署")
        cell = step["cell"]
        if cell not in board or cell in targets:
            raise AutoPlayError(f"快速布阵的格子不存在或重复：{cell}")
        targets[cell] = (slots[step["plant"]], box_center(board[cell]))
    return tuple(targets.values())


def _check_screen(context, img, width):
    if img.ndim != 3 or img.shape[2] < 3 or img.shape[:2] != (720, width) or width not in (1280, 1600):
        raise AutoPlayError("刷金请使用 16∶9 或 20∶9 横屏，保持同一分辨率")
    modes.reject_purchase(context, img)


def _deck_error(context, img, job):
    if not deck_ready(img):
        return "卡槽未填满或开始战斗按钮不可用"
    cards, farm = job["cards"], job["farm"]
    for slot, card in enumerate(cards, 1):
        check_stop(context)
        copied = slot == farm["copy_slot"]
        name = cards[farm["copy_of"] - 1]["plant"] if copied else card["plant"]
        x, y, w, h = DEFAULT_SLOT_ROI[slot - 1]
        score = modes.slot_score(img, slot - 1, name)
        saturation = mean_saturation(img, (x + w // 8, y + h // 4, w * 2 // 5, h // 2))
        color_ok = saturation < .25 if copied else saturation > .35
        if not (score >= GREEN_THRESHOLD and color_ok):
            expected = f"变身茄子复制{name}（灰卡）" if copied else name
            log(f"槽 {slot} 匹配度 {score:.3f}，饱和度 {saturation:.3f}")
            return f"未确认第 {slot} 槽「{expected}」，请检查卡组顺序"
    return None


def prepare_entry(context, job):
    """首次进入时走 AutoPlay 导航，已在选卡页且卡组正确就直接沿用。"""
    check_stop(context)
    img = loaded_frame(context)
    width = img.shape[1]
    _check_screen(context, img, width)
    if not on_selection_page(context, img):
        notify(context, f"{job['name']} · 正在选关")
        select_level(context, job)
        img = loaded_frame(context)
        _check_screen(context, img, width)
        if not on_selection_page(context, img):
            raise AutoPlayError("进关后没有确认选卡界面")
    reason = _deck_error(context, img, job)
    if not reason:
        log("沿用已核对的卡组")
        return
    log(f"{reason}，按作业自动配卡")
    notify(context, f"{job['name']} · 正在配卡")
    prepare_cards(context, job)


def _check_selection(context, img, width, job):
    _check_screen(context, img, width)
    if not on_selection_page(context, img):
        raise AutoPlayError("未确认选卡界面，已停止刷金")
    reason = _deck_error(context, img, job)
    if reason:
        raise AutoPlayError(reason)


def _prepare(context, ctl, job, selection, formation):
    rec, level = job["battle"]["recognize"], job["level"]
    width = selection.shape[1]
    title = f"{level['world']}第{level['level']}天"
    counts = Counter(slot for slot, _ in formation)
    start_battle(context, ctl, job, selection=selection)
    before = remaining = None

    def ready(img):
        nonlocal before, remaining
        _check_screen(context, img, width)
        actual = ocr_text(context, img, [width - 650, 63, 305, 61])
        if re.sub(r"[\s\-·—]", "", actual) != title or not modes.start_button(context, img):
            return False
        sun = battle.read_sun(context, img, rec)
        costs = {slot: battle.card_cost(context, img, rec, slot) for slot in counts}
        if sun is None or None in costs.values():
            return False
        cost = sum(counts[slot] * price for slot, price in costs.items())
        if sun < cost:
            raise AutoPlayError(f"本局有 {sun} 阳光，布阵需要 {cost}，请检查植物费用和难度")
        before, remaining = img, sun - cost
        return True

    if not wait_until(context, ready, 4500, desc=f"{title}布阵页"):
        raise AutoPlayError(f"无法核对{title}、阳光或卡费，未布阵")
    return before, remaining


def _wait_ms(context, ms, tick=None):
    until = time.monotonic() + ms / 1000
    while time.monotonic() < until:
        check_stop(context)
        if tick:
            tick()
        time.sleep(.05)
    check_stop(context)


def _formation(context, ctl, job, formation, before, remaining, offset_x):
    rec = job["battle"]["recognize"]
    width = before.shape[1]
    pairs = [(box_center(rec["card_slots"][slot - 1]), (x + offset_x, y))
             for slot, (x, y) in formation]
    tap = job["farm"]["tap"]
    pause = None
    if job["farm"].get("recharge_before_each"):
        pause = RechargePause(context, ctl, before, tap["hold_ms"])
    operations.tap_pairs(context, ctl, pairs, before_pair=pause, **tap)
    # 复制卡变身前就要开战。复用已核对的开始按钮，等扣费数字稳定后再核对落点。
    modes.start_attack(context, ctl, rec, placed_frame=before)
    _wait_ms(context, job["farm"]["collect_delay_ms"])
    frame = screencap(ctl)
    _check_screen(context, frame, width)
    if not modes.recognized_button(context, frame, "通用_重开_暂停"):
        raise AutoPlayError("未确认战斗界面，停止拾取")
    sun = battle.read_sun(context, frame, rec)
    unchanged = 0
    for _, (x, y) in pairs:
        rect = (x - 28, y - 30, 56, 60)
        if frame_similarity(crop(before, rect), crop(frame, rect)) >= .89:
            unchanged += 1
    log(f"布阵 {len(pairs)} 格，阳光预计剩余 {remaining}，实读 {sun}，疑似空格 {unchanged}")
    if unchanged and sun != remaining:
        if unchanged == len(pairs):
            raise AutoPlayError("未确认任何落点，请检查短按是否生效")
        log(f"疑似漏种 {unchanged} 格，继续收取本轮金币，可调大 farm.tap 的间隔")


def _collect(context, width, job, collector):
    # 首扫后继续拾取晚掉落的金币。右下角金额会跳动，只用来确认有金币入账。
    collector.maybe()

    def visible(img):
        _check_screen(context, img, width)
        if not modes.recognized_button(context, img, "通用_重开_暂停"):
            raise AutoPlayError("已离开战斗界面，停止拾取")
        return read_number(context, img, [width - 290, 637, 181, 80]) is not None

    if not wait_until(context, visible, job["farm"]["collect_timeout_ms"], interval_ms=120,
                      tick=collector.maybe, desc="收金"):
        raise AutoPlayError("未看到金币到账，请检查复制卡变身后能否产金币以及多指滑动是否生效")
    _wait_ms(context, job["battle"]["steps"][-2]["ms"], tick=collector.maybe)


def run_round(context, progress, *, job, formation):
    """一轮以选卡页开始，只有重开后原卡组仍在才算成功。"""
    check_stop(context)
    ctl = controller_of(context)
    img = screencap(ctl)
    width = img.shape[1]
    _check_selection(context, img, width, job)
    rec = dict(job["battle"]["recognize"], start_battle_roi=[width - 210, 640, 190, 70])
    offset_x = -80 if width == 1600 else 0
    collector = Collector(context, rec, offset_x=offset_x)
    job = dict(job, battle=dict(job["battle"], recognize=rec))
    before, remaining = _prepare(context, ctl, job, img, formation)
    _formation(context, ctl, job, formation, before, remaining, offset_x)
    _collect(context, width, job, collector)
    check_stop(context)
    notify(context, f"{progress} · 已看到金币栏，正在重开")
    battle.restart_battle(context, ctl, job, [], keep_cards=True)
    check_stop(context)
    _check_selection(context, screencap(ctl), width, job)

# -*- coding: utf-8 -*-
"""局内操作控制器。

支持的动作（与作业 JSON 的 battle.steps 一一对应）：
  deploy —— 从卡槽或传送带拖到格子（格子 = 棋盘文件里的矩形，取中心）
  start  —— 坚不可摧布阵后开始战斗
  generic —— 运行无尽作业集的通用动作
  shovel —— 从铲子按钮拖到格子
  bean   —— 从能量豆按钮拖到格子
  tapcell —— 按作业顺序点击棋盘格
  click  —— 点一个屏幕坐标
  swipe  —— 按点序列分段直线滑动（每段时长 / 每点停留可配）
  wait   —— 固定毫秒，或等到条件：
             sun / bean / deploy_ready / image（见 job.py 顶部说明）
  restart —— 重新开始本关，再从下一步继续

坐标口径：
  · 格子中心来自棋盘文件（或 1280x720 默认格）；
  · click / swipe / 按钮位置都是**屏幕坐标**；
  · 阳光、卡槽费用/冷却、能量豆点阵、胜负判定都在 recognize 配置里。
"""

from __future__ import annotations

import re
import time
from collections import deque
from itertools import count
from typing import Any, Dict, List, Optional, Sequence, Tuple

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

# 复用作业提示。
from ..core.common import (AutoPlayError, _box_tuple, notify, box_center, check_stop, click,
                           controller_of, crop, frame_similarity, log, log_exc, match,
                           mean_brightness, mean_saturation, ocr_all, point_brightness,
                           read_bottom_number, read_number, screencap, swipe_path, wait_until)
from ..parsing.job import job_from_param, resolve_board
from ..parsing.script import ScriptError, parse
from ..recall_series import RECALL_WORLD
from . import memory, modes
from .activation import Activation
from .feeding import Feeding
from .flank_guard import FlankGuard
from .rail import JesterFreeze
from .collection import Collector
from .formation_script import FormationInterpreter
from .operations import batch, generic_command, generic_step


# ---------------------------------------------------------------------------
# 识别
# ---------------------------------------------------------------------------
def read_sun(context: Any, img: Any, rec: Dict[str, Any]) -> Optional[int]:
    """读左上角阳光数字（OCR 失败返回 None）。"""
    return read_number(context, img, rec["sun_roi"])


def count_beans(img: Any, rec: Dict[str, Any]) -> int:
    """数能量豆点阵里「亮着」的点（绝对亮度阈值）。

    2026-12-17 实测（非暂停，1 豆）：亮点 ≈ 132.9，暗点 ≤ 77.4 → 阈值 105。
    暂停遮罩会把画面压暗，不能用暂停态标定；阈值可在作业 recognize.bean_brightness 调。
    """
    thr = float(rec.get("bean_brightness") or 105)
    return sum(1 for (x, y) in (rec.get("bean_points") or [])
               if point_brightness(img, int(x), int(y), r=5) >= thr)


def card_cost(context: Any, img: Any, rec: Dict[str, Any], slot: int) -> Optional[int]:
    """读某槽卡牌右下角的太阳费用。

    先用「右下角」专用 ROI（只够到费用数字，不带阶数徽章），OCR 不稳时再回退到
    整槽的最下一行（见 read_bottom_number）。
    """
    slots = rec.get("card_slots") or []
    if not (1 <= slot <= len(slots)):
        return None
    x, y, w, h = [int(v) for v in slots[slot - 1]]
    roi = [x + int(w * 0.48), y + int(h * 0.52),
           int(w * 0.58), int(h * 0.42)]
    n = read_number(context, img, roi)
    if n is not None:
        return n
    return read_bottom_number(context, img, slots[slot - 1])


def card_ready(img: Any, rec: Dict[str, Any], slot: int) -> Tuple[bool, float]:
    """卡是否不在冷却：卡槽 ROI 平均亮度的**绝对值**是否达到阈值。

    2026-12-17 实测（非暂停，槽3/8 冷却）：冷却 ≈ 67.9~69.7，就绪 ≈ 103.6~134.8
    → 默认阈值 95（recognize.ready_brightness；85 时冷却收尾会被误判就绪）。
    暂停遮罩会压暗整个画面，所以该阈值只适用于非暂停状态。

    返回 (是否就绪, 当前卡槽亮度)。
    """
    slots = rec.get("card_slots") or []
    if not (1 <= slot <= len(slots)):
        return False, 0.0
    cur = mean_brightness(img, slots[slot - 1])
    return cur >= float(rec.get("ready_brightness") or 95), cur


def _cmp(value: int, op: str, target: int) -> bool:
    return {">=": value >= target, ">": value > target,
            "<=": value <= target, "<": value < target,
            "==": value == target}.get(op, value >= target)


def _find_slot(selected: List[Dict[str, Any]], plant: str) -> int:
    for item in selected:
        if item["plant"] == plant:
            return int(item["slot"])
    raise AutoPlayError(f"植物「{plant}」不在本次选卡列表里（无法部署）")


# ---------------------------------------------------------------------------
# 等待条件
# ---------------------------------------------------------------------------
def _wait_condition(context: Any, ctl: Any, rec: Dict[str, Any],
                    selected: List[Dict[str, Any]], until: Dict[str, Any],
                    timeout_ms: int, interval_ms: int,
                    collector: Optional[Collector] = None,
                    deadline: Optional[float] = None) -> None:
    typ = until["type"]
    op = until.get("op", ">=")
    target = int(until.get("value") or 0)
    if typ == "deploy_ready":
        desc = f"可部署 {until.get('plant')}"
    elif typ == "image":
        desc = f"模板 {until.get('template')}{' 消失' if until.get('absent') else ' 出现'}"
    else:
        desc = f"{typ}{op}{target}"
    log(f"⏳ 等待：{desc}（上限 {timeout_ms}ms）")

    last = {"v": None}

    def pred(img: Any) -> bool:
        # 等待期间也盯结算（避免关卡提前结束还去部署/等超时）
        ended = _check_end(context, img, rec, ctl, deadline)
        if ended:
            raise BattleEnded(ended)
        if typ == "sun":
            v = read_sun(context, img, rec)
            if v is None:
                return False
            last["v"] = v
            return _cmp(v, op, target)
        if typ == "bean":
            v = count_beans(img, rec)
            last["v"] = v
            return _cmp(v, op, target)
        if typ == "deploy_ready":
            slot = _find_slot(selected, str(until.get("plant") or ""))
            ready, sat = card_ready(img, rec, slot)
            sun = read_sun(context, img, rec)
            cost = card_cost(context, img, rec, slot)
            last["v"] = (sun, cost, round(sat, 3))
            if sun is None or cost is None:
                return False
            return sun >= cost and ready
        if typ == "image":
            hit = match(context, img, until["template"],
                        roi=until.get("roi"), threshold=float(until.get("threshold", 0.7)))
            last["v"] = bool(hit)
            return (hit is None) if until.get("absent") else (hit is not None)
        raise AutoPlayError(f"未知等待类型：{typ}")

    ok = wait_until(context, pred, timeout_ms=timeout_ms,
                    interval_ms=interval_ms, desc=desc, deadline=deadline,
                    tick=(collector.maybe if collector is not None else None))
    if not ok:
        raise AutoPlayError(f"等待 {desc} 超时（最后值 {last['v']}）")
    log(f"✅ 等待完成：{desc}（值 {last['v']}）")


# ---------------------------------------------------------------------------
# 单步动作
# ---------------------------------------------------------------------------
def _cell_center(board: Dict[Tuple[int, int], Tuple[int, int, int, int]],
                 cell: Tuple[int, int]) -> Tuple[int, int]:
    rect = board.get(tuple(cell))
    if not rect:
        raise AutoPlayError(f"棋盘上没有格子 {cell}")
    return box_center(rect)


# 普通、预布阵、传送带共用同一个 BatchSwipe。
def _drag_to_cell(context, src, board, cell, ms, deadline=None):
    batch(context, f"swipe:来源,目标,{int(ms)}",
          {"来源": tuple(src), "目标": _cell_center(board, cell)}, deadline)


class BattleEnded(AutoPlayError):
    """等待中途胜负已定，须穿过 wait_until 的识别重试逻辑交给战斗流程处理。"""

    def __init__(self, result: str):
        self.result = result
        super().__init__(result)


def _tick_actions(rec, img):
    """同一帧只执行一项，下一次用新截图重新确认战斗画面。"""
    for action in rec.get("_passives", ()):
        if action.tick(img):
            break


def _check_end(context: Any, img: Any, rec: Dict[str, Any], ctl: Any,
               deadline: Optional[float] = None, *, on_active=None) -> Optional[str]:
    """复活框只点关闭。仅仍在战斗且画面没有被操作过时才执行后续动作。"""
    if rec.get("_recall"):
        result = memory.outcome(context, img, ctl=ctl, deadline=deadline)
        if not result:
            _tick_actions(rec, img)
        return result
    if _text_in(context, img, rec["win_roi"], rec.get("win_text") or "继续"):
        return "win"
    if _text_in(context, img, rec["revive_roi"], rec.get("revive_text") or "购买小推车"):
        log("⚠️ 出现复活弹窗「购买小推车」，不花钻石/不看广告，点 X 关闭")
        check_stop(context, deadline)
        click(ctl, *rec["revive_close_point"], wait_ms=500)
        return None
    if _text_in(context, img, rec["lose_roi"], rec.get("lose_text") or "僵尸们吃掉了"):
        return "lose"
    _tick_actions(rec, img)
    if on_active is not None:
        check_stop(context, deadline)
        on_active(context, img)
    return None


# 只看各分支下一张卡，使用同一帧的判定结果解释等待原因。
def _ready_slot(context, img, rec, slots, order, costs, waiting=None):
    if waiting is None:
        waiting = {}
    sun = None
    for name in order:
        slot = slots[name]
        if not card_ready(img, rec, slot)[0]:
            costs.pop(slot, None)
            waiting.setdefault("等冷却", []).append(name)
            continue
        if sun is None:
            sun = read_sun(context, img, rec)
            if sun is None:
                waiting.setdefault("正在核对阳光", []).append(name)
                break
        # 冷却期间不读费用。就绪时短暂复用，使用后立即失效，兼容费用递增的植物。
        now = time.monotonic()
        cost, expires = costs.get(slot, (None, 0))
        if now >= expires:
            cost = card_cost(context, img, rec, slot)
            if cost is None:
                waiting.setdefault("正在核对费用", []).append(name)
                continue
            costs[slot] = cost, now + 1.5
        if sun >= cost:
            return name, box_center(rec["card_slots"][slot - 1])
        waiting.setdefault("等阳光", []).append(name)
    return None


# 分支按植物维护自己的落点，普通串行步骤仅传入一项。
def _deploy_group(context, ctl, steps, board, rec, selected, collector, deadline=None, *,
                  job=None, wait_only=False, replant=False):
    belt = job is not None and job["level"]["gameplay"] == "传送带"
    guard = rec.get("_flank_guard") if belt and not wait_only else None
    pending = {}
    for index, step in enumerate(steps):
        pending.setdefault(step["plant"], deque()).append((index, step))
    sequence = count(len(steps))
    if belt:
        names = [c["plant"] for c in job["cards"]]
        if pending.keys() - set(names):
            raise AutoPlayError("请先在传送带植物中填写要用的植物名")
    else:
        slots = {name: _find_slot(selected, name) for name in pending}

    check_at = 0.0
    costs = {}
    failures = {}
    # 单步和多冷却都要容纳长冷却植物，不要求额外插入等待。
    default_timeout = 180000
    desc = "传送带来卡" if belt else "卡片冷却和阳光"
    # 连续两帧都需等待才提示，已有可种卡时立即执行。
    previous_wait = ""
    reported = set()
    while pending:
        # 各分支都可用时按作业里尚未执行的步骤排序，同种植物始终按作者指定的顺序。
        if not belt:
            order = sorted(pending, key=lambda plant: pending[plant][0][0])
            if replant:
                # 试种遇到被占用的格子时卡片仍亮着，其他分支仍需定期拾取阳光。
                collector.maybe()
        choice = target_cell = None

        def available(img):
            nonlocal choice, check_at, previous_wait, target_cell
            if belt:
                hits = modes.belt_cards(img, pending, first_only=guard is None)
                if hits and guard:
                    choice, target_cell = guard.choose(img, hits)
                elif hits:
                    choice = hits[0]
                if choice:
                    if not wait_only and choice[0] == "冰冻生菜" and rec.get("_freeze"):
                        target_cell = rec["_freeze"].target(img)
                    return True
                if time.monotonic() < check_at:
                    _tick_actions(rec, img)
            if time.monotonic() >= check_at:
                ended = _check_end(context, img, rec, ctl, deadline)
                if ended:
                    raise BattleEnded(ended)
                check_at = time.monotonic() + .8
            if not belt:
                waiting = {}
                choice = _ready_slot(context, img, rec, slots, order, costs, waiting)
                if choice is None:
                    notice = "，".join(f"{reason}（{'、'.join(group)}）" for reason, group in waiting.items())
                    if notice and notice == previous_wait and notice not in reported:
                        notify(context, notice)
                        reported.add(notice)
                    previous_wait = notice
            return choice is not None

        timeout = min(q[0][1].get("ready_timeout_ms", default_timeout) for q in pending.values())
        if not wait_until(context, available, timeout, interval_ms=100,
                          deadline=deadline, desc=desc, tick=collector.maybe if collector else None):
            raise AutoPlayError(f"等待{desc}超时：{'、'.join(pending)}")
        if wait_only:
            return

        name, point = choice
        index, step = pending[name][0]
        cell = target_cell or step["cell"]
        check_stop(context, deadline)
        _drag_to_cell(context, point, board, cell, int(step.get("ms") or 100), deadline)
        for action in rec.get("_passives", ()):
            action.deployed(name, cell)
        _sleep_check(context, ctl, rec, .1, deadline=deadline)
        # 传送带和试种每个落点只拖一次，不识别墓碑或目标格。仍在的卡下次会尝试下一个落点。
        trial = belt or step.get("try_next", False)
        if not belt:
            slot = slots[name]
            costs.pop(slot, None)
            # 回忆之旅在落点后可能仍返回上一帧的亮卡。给冷却遮罩一次刷新机会。
            still_ready = not trial and card_ready(screencap(ctl), rec, slot)[0]
            if still_ready and rec.get("_recall"):
                _sleep_check(context, ctl, rec, .25, deadline=deadline)
                still_ready = card_ready(screencap(ctl), rec, slot)[0]
            if still_ready:
                failures[index] = failures.get(index, 0) + 1
                if failures[index] >= 4:
                    raise AutoPlayError(f"部署 {name} 到 {cell} 多次未生效（卡槽始终没进入冷却）")
                log(f"「{name}」未进入冷却，稍后重试 {cell}（{failures[index]}/4）")
                continue
            # 试种未校验落点，只播报尝试。成功后重新统计下一个落点的等待。
            notify(context, f"{'尝试种植' if trial else '已种下'}{name} · {cell[0]} 行 {cell[1]} 列")
            previous_wait = ""
            reported.clear()
        log(f"{'试种' if trial else '部署'} {name} → {tuple(cell)}")
        if guard and name == guard.reserve and target_cell is not None:
            # 交车触发的是额外补防，保留下一株的原定落点。
            continue
        if collector is not None and not belt:
            collector.after_deploy(name, deadline)
        if replant:
            # 冷却独立。某一张卡能种下一轮时，不必先等其他卡的长冷却。
            pending[name].popleft()
            pending[name].append((next(sequence), step))
            continue
        pending[name].popleft()
        if not pending[name]:
            del pending[name]


# 只借用通用节点的识别，不跟随无尽的后继、计数和换表逻辑。
def restart_battle(context: Any, ctl: Any, job: Dict[str, Any],
                   selected: List[Dict[str, Any]], deadline: Optional[float] = None, *,
                   keep_cards: bool = False) -> None:
    """重开本局。保留卡组时只允许回到选卡页，不结算、清卡或重选。"""
    rec = job["battle"]["recognize"]

    def button(img, node):
        return modes.recognized_button(context, img, node)

    def pause_game(img):
        if keep_cards:
            modes.reject_purchase(context, img)
        else:
            ended = _check_end(context, img, rec, ctl, deadline)
            if ended:
                raise BattleEnded(ended)
        if button(img, "通用_重开"):
            return True
        point = button(img, "通用_重开_暂停")
        belt = job["level"]["gameplay"] == "传送带"
        if not point:
            return False
        visible = modes.belt_visible(img) if belt else read_sun(context, img, rec) is not None
        if not visible:
            return False
        check_stop(context, deadline)
        click(ctl, *point, wait_ms=500)
        return True

    log("↻ 重开本局，等待暂停菜单")
    if not wait_until(context, pause_game, 12000, desc="局内暂停按钮", deadline=deadline):
        raise AutoPlayError("重开失败，未确认局内暂停按钮")

    presses = 0
    choose_cards = False

    def restarted(img):
        nonlocal presses, choose_cards
        if keep_cards:
            modes.reject_purchase(context, img)
        point = button(img, "通用_重开")
        if point:
            # 兼容有无「重新开始本关？」二次确认。只点重开按钮，不点通用确认。
            if presses < 2:
                check_stop(context, deadline)
                click(ctl, *point, wait_ms=850)
                presses += 1
                log(f"重开本局：已点「重新开始」（第 {presses} 次）")
            return False
        if not presses:
            return False
        if job["level"]["gameplay"] != "常规" and modes.dismiss_objective(context, img, deadline):
            return False
        if _text_in(context, img, [250, 0, 780, 70], "选择你的植物"):
            choose_cards = _text_in(context, img, rec["no_cards_roi"], "清空卡牌")
            return choose_cards
        return not keep_cards and bool(button(img, "通用_重开_暂停")) and modes.in_battle(context, img, job)

    if not wait_until(context, restarted, 30000, interval_ms=350, desc="重开后选卡或进场", deadline=deadline):
        raise AutoPlayError("重开失败，未确认重新进场，已停止后续操作")
    if keep_cards:
        log("已重开并返回选卡页，保留现有卡组")
        return
    if choose_cards:
        from ..selection.card_select import select_cards

        log("重开后回到选卡界面，按当前作业重新选卡")
        selected[:] = select_cards(context, job)
    elif job["level"]["gameplay"] == "固定卡组":
        modes.check_given_cards(context, job, len(selected))
    check_stop(context, deadline)
    log("重开完成，继续执行下一步")


def run_step(context: Any, ctl: Any, step: Dict[str, Any],
             board: Dict[Tuple[int, int], Tuple[int, int, int, int]],
             rec: Dict[str, Any], selected: List[Dict[str, Any]],
             collector: Optional[Collector] = None,
             deadline: Optional[float] = None, *, job: Optional[Dict[str, Any]] = None) -> None:
    check_stop(context, deadline)
    op = step["op"]
    belt = job and job["level"]["gameplay"] == "传送带"

    def pause(seconds: float) -> None:
        # 动作内部的停顿期间不推进拾取，避免打断滑动或干扰部署核验。
        _sleep_check(context, ctl, rec, seconds, deadline=deadline)

    # 布阵标志属于本局的临时副本，重开后重新布阵。
    if op == "start":
        if not job or not job.get("_placing"):
            raise AutoPlayError("只有坚不可摧的布阵阶段可以开始战斗")
        modes.start_attack(context, ctl, rec, deadline)
        job["_placing"] = False
        return
    # 最后一个罐子砸开后棋盘仍可操作，只核对暂停键和结算状态。
    if job and job["level"]["gameplay"] == "砸罐子" and op != "wait":
        def ready(img):
            ended = _check_end(context, img, rec, ctl, deadline)
            if ended:
                raise BattleEnded(ended)
            return bool(modes.recognized_button(context, img, "通用_重开_暂停"))

        if not wait_until(context, ready, 5000, desc="砸罐子局内操作", deadline=deadline):
            raise AutoPlayError("未确认砸罐子局内界面，已停止操作")
    elif op in ("generic", "tapcell"):
        ended = _check_end(context, screencap(ctl), rec, ctl, deadline)
        if ended:
            raise BattleEnded(ended)
    if op == "generic":
        batch(context, generic_command(generic_step(step)), deadline=deadline)
        return
    if op == "restart":
        if job is None:
            raise AutoPlayError("重开本局需要当前作业的选卡配置")
        restart_battle(context, ctl, job, selected, deadline)
        job["_placing"] = job["level"]["gameplay"] == "坚不可摧"
        if collector is not None:
            collector.next_time = 0.0
        return

    if op == "wait":
        if "until" in step:
            if belt and step["until"]["type"] == "deploy_ready":
                target = {"plant": step["until"]["plant"], "ready_timeout_ms": step.get("timeout_ms", 180000)}
                return _deploy_group(context, ctl, [target], board, rec, selected, collector,
                                     deadline, job=job, wait_only=True)
            if belt and step["until"]["type"] == "sun":
                raise AutoPlayError("传送带没有阳光，请使用 wait_ready 等待来卡")
            _wait_condition(context, ctl, rec, selected, step["until"],
                            int(step.get("timeout_ms") or 300000),
                            int(step.get("interval_ms") or 250), collector, deadline)
        else:
            ms = int(step.get("ms") or 0)
            if ms > 0:
                log(f"💤 等待 {ms}ms")
                _sleep_check(context, ctl, rec, ms / 1000.0, collector, deadline)
        return

    if op == "deploy":
        # 串行作业与高级脚本严格按步执行，布阵另行核对扣费。
        if not job or not job.get("_placing"):
            return _deploy_group(context, ctl, [step], board, rec, selected, collector, deadline, job=job)
        slot = _find_slot(selected, step["plant"])
        slot_rect = rec["card_slots"][slot - 1]
        src = box_center(slot_rect)
        ms = int(step.get("ms") or 100)
        cell = step["cell"]
        before = screencap(ctl)
        if not modes.start_button(context, before):
            raise AutoPlayError("布阵界面已消失，停止放置植物")
        sun = read_sun(context, before, rec)
        cost = card_cost(context, before, rec, slot)
        if sun is None or cost is None or cost > sun:
            raise AutoPlayError(f"布阵阳光不足或费用未识别：{step['plant']} 需要 {cost}，当前 {sun}")
        _drag_to_cell(context, src, board, cell, ms, deadline)
        modes.verify_placement(context, rec, sun, cost, before, board[tuple(cell)], deadline)
        log(f"已布阵 {step['plant']} → {cell}")
        return

    if op == "bean":
        before_cnt = count_beans(screencap(ctl), rec)
        check_stop(context, deadline)
        _drag_to_cell(context, rec["bean_point"], board, step["cell"], int(step.get("ms") or 100), deadline)
        img_now = screencap(ctl)
        pause(0.5)
        img_later = screencap(ctl)
        after_cnt = count_beans(img_later, rec)
        verdict = "✅" if after_cnt <= before_cnt - 1 else "⚠️ 未确认生效"
        log(f"🫘 能量豆 → 格子{step['cell'][0]}_{step['cell'][1]}"
            f" 豆数 {before_cnt}→{after_cnt} {verdict}")
        return

    if op == "shovel":
        rect = board.get(tuple(step["cell"]))
        before = screencap(ctl)
        check_stop(context, deadline)
        _drag_to_cell(context, rec["shovel_point"], board, step["cell"], int(step.get("ms") or 100), deadline)
        img_now = screencap(ctl)
        pause(0.5)
        img_later = screencap(ctl)
        verdict = ""
        if rect:
            sim = frame_similarity(crop(before, rect), crop(img_later, rect))
            verdict = f"（格子相似度 {sim:.2f}{'' if sim < 0.98 else '，⚠️ 看起来没变化'}）"
        log(f"🧤 铲除 格子{step['cell'][0]}_{step['cell'][1]}{verdict}")
        return

    # 点格子与种植读取同一份关卡棋盘，点击后按作业指定时长停顿。
    if op in ("tapcell", "click"):
        point = _cell_center(board, step["cell"]) if op == "tapcell" else step["point"]
        delay = int(step.get("ms", 100)) if op == "tapcell" else int(step.get("ms") or 80)
        check_stop(context, deadline)
        click(ctl, int(point[0]), int(point[1]), wait_ms=0)
        pause(delay / 1000.0)
        log(f"👆 点击 {tuple(point)}")
        return

    if op == "swipe":
        swipe_path(ctl, step["points"], step["segment_ms"], step["hold_ms"], pause=pause)
        log(f"↔️ 滑动 {step['points']} 段时长={step['segment_ms']} 停留={step['hold_ms']}")
        return

    raise AutoPlayError(f"未知操作：{op}")


def _sleep_check(context: Any, ctl: Any, rec: Dict[str, Any], seconds: float,
                 collector: Optional[Collector] = None,
                 deadline: Optional[float] = None) -> None:
    end = time.time() + max(0.0, seconds)
    next_check = 0.0
    while True:
        check_stop(context, deadline)
        if time.time() >= end:
            return
        now = time.time()
        if collector is not None and now >= next_check:
            img = screencap(ctl)
            ended = _check_end(context, img, rec, ctl, deadline)
            if ended:
                raise BattleEnded(ended)
            next_check = now + 0.3
        if collector is not None:
            collector.maybe()
        time.sleep(max(0.0, min(0.05, end - time.time())))


# ---------------------------------------------------------------------------
# 结算
# ---------------------------------------------------------------------------
def _text_in(context: Any, img: Any, roi: Sequence[int], needle: str) -> bool:
    n = "".join(str(needle).split())
    for d in ocr_all(context, img, roi):
        if n and n in "".join(str(d["text"]).split()):
            return True
    return False


def _find_text_center(context: Any, img: Any, roi: Sequence[int],
                      needle: str) -> Optional[Tuple[int, int]]:
    n = "".join(str(needle).split())
    for d in ocr_all(context, img, roi):
        if n and n in "".join(str(d["text"]).split()):
            return box_center(d["box"])
    return None


# 世界地标只在地图最左侧可见，结算后应核验通用主界面及遮罩。
def finish_battle(context: Any, ctl: Any, rec: Dict[str, Any], result: str,
                  timeout_ms: int = 30000) -> bool:
    """结算后等待主界面加载完成，未确认前不允许重开。"""
    deadline = time.monotonic() + max(0.0, timeout_ms / 1000.0)
    clicked = 0
    previous_home = None
    while time.monotonic() < deadline:
        check_stop(context)
        img = screencap(ctl)
        waiting = context.run_recognition("定位_全局_等待通讯", img)
        if waiting and waiting.hit:
            previous_home = None
            time.sleep(0.3)
            continue
        home = context.run_recognition("定位_在主界面", img)
        if home and home.hit:
            overlay = context.run_recognition("定位_主界面_非主界面元素", img)
            if not (overlay and overlay.hit):
                # 实测过场花淡出时底栏已能命中，再确认中央区域连续两帧稳定。
                center = crop(img, (550, 274, 180, 172))
                if previous_home is None or frame_similarity(previous_home, center) < 0.90:
                    previous_home = center
                    time.sleep(0.5)
                    continue
                check_stop(context)
                log("✅ 已返回游戏主界面")
                return True
        previous_home = None
        # 结算后的奖励弹窗优先识别关闭按钮，避免点到其下方的其他操作。
        if clicked:
            close = context.run_recognition("返回主界面_关闭或返回", img)
            if close and close.hit and close.box:
                check_stop(context)
                click(ctl, *box_center(_box_tuple(close.box)), wait_ms=900)
                continue
        if result == "win":
            pt = _find_text_center(context, img, rec["win_roi"], rec.get("win_text") or "继续")
            label = "继续"
            if pt is None:
                pt = _find_text_center(context, img, [300, 560, 680, 160], "确定")
                label = "确定"
        else:
            pt = _find_text_center(context, img, [300, 560, 680, 160], "返回地图")
            label = "返回地图"
        if pt is not None:
            check_stop(context)
            click(ctl, *pt, wait_ms=900)
            clicked += 1
            log(f"结算界面：点「{label}」（第 {clicked} 次）")
            continue
        time.sleep(0.5)
    log("⚠️ 结算后等待返回主界面超时")
    return False


def wait_result(context: Any, ctl: Any, rec: Dict[str, Any], timeout_ms: int,
                collector: Optional[Collector] = None, *, on_wait_frame=None) -> str:
    """等胜利/失败；返回 win / lose / timeout。途中继续自动拾取 + 关复活框。"""
    deadline = time.time() + max(0.0, timeout_ms / 1000.0)
    next_check = 0.0
    while time.time() < deadline:
        check_stop(context)
        now = time.time()
        if now >= next_check:
            img = screencap(ctl)
            ended = _check_end(context, img, rec, ctl, on_active=on_wait_frame)
            if ended:
                return ended
            next_check = now + 0.5
        if collector is not None:
            collector.maybe()
        time.sleep(0.05)
    return "timeout"


def _log_baseline(context: Any, ctl: Any, rec: Dict[str, Any],
                  selected: List[Dict[str, Any]]) -> None:
    """进局后读一次阳光/费用/卡槽亮度基线，日志里能看出识别是否正常。"""
    img = screencap(ctl)
    sun = read_sun(context, img, rec)
    costs = {s["plant"]: card_cost(context, img, rec, int(s["slot"])) for s in selected}
    bright = {}
    for s in selected:
        ok, val = card_ready(img, rec, int(s["slot"]))
        bright[s["plant"]] = f"{val:.1f}{'' if ok else '(冷却)'}"
    log(f"局内基线：阳光={sun} 费用={costs} "
        f"卡槽亮度(就绪阈值 {rec.get('ready_brightness')})={bright}")


def _script_int(v: Any, what: str) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise AutoPlayError(f"脚本调用 {what} 需要数字，收到 {v!r}")
    return int(v)


def _script_cell(row: Any, col: Any) -> List[int]:
    return [_script_int(row, "行"), _script_int(col, "列")]


def _script_arg(args: Sequence[Any], lo: int, hi: int, sig: str) -> None:
    if not (lo <= len(args) <= hi):
        raise AutoPlayError(f"脚本调用 {sig} 参数个数不对（收到 {len(args)} 个）")


def _script_ms_list(v: Any, count: int, sig: str) -> List[int]:
    if isinstance(v, (list, tuple)):
        vals = [_script_int(x, sig) for x in v]
    else:
        vals = [_script_int(v, sig)] * count
    if len(vals) != count:
        raise AutoPlayError(f"脚本调用 {sig} 需要 {count} 个时间值，收到 {len(vals)} 个")
    return vals


class ScriptHost:
    """高级脚本的宿主：内置动作函数 + 预留变量（阳光/能量豆/各植物冷却等）。

    每个内置动作最终都走 run_step / _wait_condition，和 steps 作业完全同一套逻辑
    （自动拾取、部署后冷却校验、胜负提前结束等都保留）。
    """

    def __init__(self, context: Any, ctl: Any, job: Dict[str, Any],
                 selected: List[Dict[str, Any]],
                 board: Dict[Tuple[int, int], Tuple[int, int, int, int]],
                 collector: Optional[Collector], deadline: Optional[float] = None):
        self.context, self.ctl, self.job = context, ctl, job
        self.selected = selected
        self.rec = job["battle"]["recognize"]
        self.board = board
        self.collector = collector
        self.deadline = deadline
        self.builtins = {
            "wait": self.fn_wait,
            "start": self.fn_start,
            "restart": self.fn_restart,
            "wait_sun": self.fn_wait_sun,
            "wait_beans": self.fn_wait_beans,
            "wait_ready": self.fn_wait_ready,
            "deploy": self.fn_deploy,
            "bean": self.fn_bean,
            "shovel": self.fn_shovel,
            "click": self.fn_click,
            "swipe": self.fn_swipe,
            "swipe_path": self.fn_swipe_path,
            "log": self.fn_log,
            "slots": self.fn_slots,
            "slot": self.fn_slot,
            "slot_tier": self.fn_slot_tier,
            "ready": self.fn_ready,
            "cd": self.fn_cd,
            "cell_left": self.fn_cell_left,
            "cell_right": self.fn_cell_right,
            "cell_cy": self.fn_cell_cy,
        }

    # ---- 动作 ----
    def _step(self, step: Dict[str, Any]) -> None:
        run_step(self.context, self.ctl, step, self.board, self.rec, self.selected,
                 self.collector, self.deadline, job=self.job)

    def fn_start(self, args: List[Any]) -> None:
        _script_arg(args, 0, 0, "start()")
        self._step({"op": "start"})

    def fn_restart(self, args: List[Any]) -> None:
        _script_arg(args, 0, 0, "restart()")
        self._step({"op": "restart"})

    def _wait(self, until: Dict[str, Any], args: Sequence[Any]) -> None:
        timeout = int(args[1]) if len(args) > 1 else 300000
        self._step({"op": "wait", "until": until, "timeout_ms": timeout, "interval_ms": 250})

    def fn_wait(self, args: List[Any]) -> None:
        _script_arg(args, 1, 1, "wait(ms)")
        self._step({"op": "wait", "ms": _script_int(args[0], "wait(ms)")})

    def fn_wait_sun(self, args: List[Any]) -> None:
        _script_arg(args, 1, 2, "wait_sun(n[, timeout_ms])")
        self._wait({"type": "sun", "op": ">=",
                    "value": _script_int(args[0], "wait_sun")}, args)

    def fn_wait_beans(self, args: List[Any]) -> None:
        _script_arg(args, 1, 2, "wait_beans(n[, timeout_ms])")
        self._wait({"type": "bean", "op": ">=",
                    "value": _script_int(args[0], "wait_beans")}, args)

    def fn_wait_ready(self, args: List[Any]) -> None:
        _script_arg(args, 1, 2, "wait_ready(plant[, timeout_ms])")
        self._wait({"type": "deploy_ready", "plant": str(args[0])}, args)

    def fn_deploy(self, args: List[Any]) -> None:
        _script_arg(args, 3, 4, "deploy(plant, row, col[, ms])")
        step: Dict[str, Any] = {"op": "deploy", "plant": str(args[0]),
                                "cell": _script_cell(args[1], args[2])}
        if len(args) > 3:
            step["ms"] = _script_int(args[3], "deploy")
        self._step(step)

    def fn_bean(self, args: List[Any]) -> None:
        _script_arg(args, 2, 3, "bean(row, col[, ms])")
        step: Dict[str, Any] = {"op": "bean", "cell": _script_cell(args[0], args[1])}
        if len(args) > 2:
            step["ms"] = _script_int(args[2], "bean")
        self._step(step)

    def fn_shovel(self, args: List[Any]) -> None:
        _script_arg(args, 2, 3, "shovel(row, col[, ms])")
        step: Dict[str, Any] = {"op": "shovel", "cell": _script_cell(args[0], args[1])}
        if len(args) > 2:
            step["ms"] = _script_int(args[2], "shovel")
        self._step(step)

    def fn_click(self, args: List[Any]) -> None:
        _script_arg(args, 2, 3, "click(x, y[, ms])")
        step: Dict[str, Any] = {"op": "click",
                                "point": [_script_int(args[0], "click"),
                                          _script_int(args[1], "click")]}
        if len(args) > 2:
            step["ms"] = _script_int(args[2], "click")
        self._step(step)

    def fn_swipe(self, args: List[Any]) -> None:
        _script_arg(args, 4, 5, "swipe(x1, y1, x2, y2[, ms])")
        ms = _script_int(args[4], "swipe") if len(args) > 4 else 200
        self._step({"op": "swipe",
                    "points": [[_script_int(args[0], "swipe"), _script_int(args[1], "swipe")],
                               [_script_int(args[2], "swipe"), _script_int(args[3], "swipe")]],
                    "segment_ms": [ms], "hold_ms": [0, 0]})

    def fn_swipe_path(self, args: List[Any]) -> None:
        _script_arg(args, 3, 3, "swipe_path(points, segment_ms, hold_ms)")
        raw = args[0]
        if not isinstance(raw, (list, tuple)) or len(raw) < 2:
            raise AutoPlayError("脚本 swipe_path 的 points 至少 2 个 [x,y]")
        pts = []
        for p in raw:
            if not isinstance(p, (list, tuple)) or len(p) != 2:
                raise AutoPlayError("脚本 swipe_path 的 points 每项应为 [x,y]")
            pts.append([_script_int(p[0], "swipe_path"), _script_int(p[1], "swipe_path")])
        n = len(pts)
        self._step({"op": "swipe", "points": pts,
                    "segment_ms": _script_ms_list(args[1], n - 1, "swipe_path"),
                    "hold_ms": _script_ms_list(args[2], n, "swipe_path")})

    def fn_log(self, args: List[Any]) -> None:
        _script_arg(args, 1, 1, "log(text)")
        log(f"[脚本] {args[0]}")

    @staticmethod
    def _slot_name(s: Dict[str, Any]) -> str:
        if s.get("any") or str(s.get("plant")) == "任意":
            return "任意"
        return str(s.get("plant") or "")

    def fn_slots(self, args: List[Any]) -> Any:
        """slots()：选卡阶段最终的 8 槽列表（植物名；任意槽就是「任意」）。"""
        _script_arg(args, 0, 0, "slots()")
        return [self._slot_name(s) for s in self.selected]

    def fn_slot(self, args: List[Any]) -> Any:
        """slot(n)：第 n 槽（1 起）的植物名；任意槽就是「任意」。"""
        _script_arg(args, 1, 1, "slot(n)")
        n = _script_int(args[0], "slot(n)")
        if not (1 <= n <= len(self.selected)):
            raise AutoPlayError(f"脚本 slot({n}) 超出卡槽范围 1..{len(self.selected)}")
        return self._slot_name(self.selected[n - 1])

    def fn_slot_tier(self, args: List[Any]) -> Any:
        """slot_tier(n)：第 n 槽选卡时设定的阶级（任意槽/没设阶级 = 0）。"""
        _script_arg(args, 1, 1, "slot_tier(n)")
        n = _script_int(args[0], "slot_tier(n)")
        if not (1 <= n <= len(self.selected)):
            raise AutoPlayError(f"脚本 slot_tier({n}) 超出卡槽范围 1..{len(self.selected)}")
        return int(self.selected[n - 1].get("tier") or 0)

    def _card_state(self, args: List[Any], sig: str) -> Tuple[bool, Optional[int], Optional[int]]:
        _script_arg(args, 1, 1, sig)
        plant = str(args[0])
        if self.job["level"]["gameplay"] == "传送带":
            if plant not in {s["plant"] for s in self.job["cards"]}:
                raise AutoPlayError(f"传送带没有指定「{plant}」")
            return bool(modes.belt_cards(screencap(self.ctl), [plant])), 0, 0
        try:
            slot = _find_slot(self.selected, plant)
        except AutoPlayError as e:
            raise AutoPlayError(f"脚本 {sig}：{e}")
        img = screencap(self.ctl)
        ready, _val = card_ready(img, self.rec, slot)
        cost = card_cost(self.context, img, self.rec, slot)
        sun = read_sun(self.context, img, self.rec)
        return ready, cost, sun

    def fn_ready(self, args: List[Any]) -> Any:
        """ready(plant)：1 = 阳光够且卡不冷却（和预留变量 ready_<植物> 等价，但名字可动态传）。"""
        ready, cost, sun = self._card_state(args, "ready(plant)")
        return 1 if (ready and sun is not None and cost is not None and sun >= cost) else 0

    def fn_cd(self, args: List[Any]) -> Any:
        """cd(plant)：1 = 卡在冷却。"""
        ready, _cost, _sun = self._card_state(args, "cd(plant)")
        return 0 if ready else 1

    def _cell_rect(self, args: List[Any], sig: str) -> Any:
        _script_arg(args, 2, 2, sig)
        r = _script_int(args[0], sig)
        c = _script_int(args[1], sig)
        rect = self.board.get((r, c))
        if not rect:
            raise AutoPlayError(f"脚本 {sig}：棋盘上没有格子 ({r},{c})")
        return rect

    def fn_cell_left(self, args: List[Any]) -> Any:
        """cell_left(row, col)：格子左边界 x。"""
        rect = self._cell_rect(args, "cell_left(row, col)")
        return int(rect[0])

    def fn_cell_right(self, args: List[Any]) -> Any:
        """cell_right(row, col)：格子右边界 x。"""
        rect = self._cell_rect(args, "cell_right(row, col)")
        return int(rect[0]) + int(rect[2])

    def fn_cell_cy(self, args: List[Any]) -> Any:
        """cell_cy(row, col)：格子中心 y。"""
        rect = self._cell_rect(args, "cell_cy(row, col)")
        return int(rect[1]) + int(rect[3]) // 2

    # ---- 预留变量（按需实时读取） ----
    def var(self, name: str) -> Any:
        lvl = self.job.get("level") or {}
        if name == "world":
            return str(lvl.get("world") or "")
        if name == "level":
            return int(lvl.get("level") or 0)
        if name == "mode":
            return str(lvl.get("mode") or "")
        if name == "sun":
            v = read_sun(self.context, screencap(self.ctl), self.rec)
            return -1 if v is None else int(v)
        if name == "beans":
            return int(count_beans(screencap(self.ctl), self.rec))
        for prefix in ("ready_", "cd_", "bright_", "cost_"):
            if name.startswith(prefix) and len(name) > len(prefix):
                plant = name[len(prefix):]
                if lvl.get("gameplay") == "传送带":
                    if prefix in ("ready_", "cd_"):
                        return self.fn_ready([plant]) if prefix == "ready_" else self.fn_cd([plant])
                    return -1
                try:
                    slot = _find_slot(self.selected, plant)
                except AutoPlayError:
                    raise LookupError(f"卡组里没有「{plant}」")
                img = screencap(self.ctl)
                ready, val = card_ready(img, self.rec, slot)
                if prefix == "bright_":
                    return float(val)
                if prefix == "cd_":
                    return 0 if ready else 1
                cost = card_cost(self.context, img, self.rec, slot)
                if prefix == "cost_":
                    return -1 if cost is None else int(cost)
                sun = read_sun(self.context, img, self.rec)
                return 1 if (ready and sun is not None and cost is not None
                             and sun >= cost) else 0
        raise LookupError(name)


# 脚本和步骤共用 run_battle 的胜负识别及结算检查。
def _run_script_battle(context: Any, ctl: Any, job: Dict[str, Any],
                       selected: List[Dict[str, Any]],
                       board: Dict[Tuple[int, int], Tuple[int, int, int, int]],
                       collector: Collector) -> None:
    try:
        program = parse(job["battle"]["script"])
    except ScriptError as e:
        raise AutoPlayError(f"脚本语法错误：{e}")
    timeout_ms = int(job["battle"].get("script_timeout_ms") or 0)
    deadline = time.time() + timeout_ms / 1000.0 if timeout_ms > 0 else None
    host = ScriptHost(context, ctl, job, selected, board, collector, deadline)
    interp = FormationInterpreter(host, reserved=host.var,
                                  check_stop=lambda: check_stop(context),
                                  max_steps=int(job["battle"].get("script_max_steps") or 200000),
                                  deadline=deadline)
    log(f"脚本开始（{len(job['battle']['script'])} 字）")
    try:
        interp.run(program)
        check_stop(context, deadline)
    except ScriptError as e:
        raise AutoPlayError(f"脚本执行错误：{e}")


def run_battle(context: Any, job: Dict[str, Any], selected: List[Dict[str, Any]], *,
               on_wait_frame=None) -> str:
    check_stop(context)
    ctl = controller_of(context)
    rec = dict(job["battle"]["recognize"], _recall=job["level"]["world"] == RECALL_WORLD)
    board = resolve_board(job)
    if rec.get("flank_guard"):
        rec["_flank_guard"] = FlankGuard(rec["flank_guard"], board)
    if rec.get("freeze_jesters"):
        rec["_freeze"] = JesterFreeze(board)
    # 先处理有时效的能量豆，再尝试开炮。一帧最多触发一组动作。
    rec["_passives"] = tuple(factory(context, job, board) for key, factory in (
        ("feed_cells", Feeding), ("activate_plants", Activation)
    ) if rec.get(key))
    # 局内调试也要确认进场，不能自动扫过罐子或读取不存在的卡槽。
    vases = job["level"]["gameplay"] == "砸罐子"
    if vases:
        if not modes.in_battle(context, screencap(ctl), job):
            raise AutoPlayError("未同时识别到罐子和暂停键，已停止操作")
        rec["auto_collect"] = {"enabled": False}
    job = dict(job, battle=dict(job["battle"], recognize=rec))
    # 连打和重开只复用作业内容，不沿用上一次的布阵状态。
    job = dict(job, _placing=job["level"]["gameplay"] == "坚不可摧")
    collector = Collector(context, rec)
    # 分支调度只读涉及的卡，略过全卡槽的费用诊断。
    branches = job["level"]["gameplay"] == "传送带" or job["battle"].get("multi_cooldown")
    if not branches and not vases and not job["_placing"] and selected:
        _log_baseline(context, ctl, rec, [s for s in selected if not s.get("any")])

    result = None
    try:
        if job["battle"].get("script"):
            _run_script_battle(context, ctl, job, selected, board, collector)
        else:
            steps = job["battle"]["steps"]
            i = 0
            while i < len(steps):
                check_stop(context)
                step = steps[i]
                if job["_placing"] and step["op"] == "deploy":
                    end = i + 1
                    while (end < len(steps) and steps[end]["op"] == "deploy"
                           and steps[end]["plant"] == step["plant"]):
                        end += 1
                    group = steps[i:end]
                    if not modes.place_group(context, ctl, group, board, rec, selected):
                        for target in group:
                            run_step(context, ctl, target, board, rec, selected, collector, job=job)
                    i = end
                    continue
                if branches and step["op"] == "deploy":
                    end = i + 1
                    while end < len(steps) and steps[end]["op"] == "deploy":
                        end += 1
                    repeat = end == len(steps) and job["battle"].get("replant", False)
                    deadline = time.time() + job["battle"]["timeout_ms"] / 1000 if repeat else None
                    _deploy_group(context, ctl, steps[i:end], board, rec, selected, collector,
                                  deadline=deadline, job=job, replant=repeat)
                    i = end
                    continue
                log(f"—— 步骤 {i + 1}/{len(steps)}：{step['op']} ——")
                run_step(context, ctl, step, board, rec, selected, collector, job=job)
                i += 1
        if job["_placing"]:
            run_step(context, ctl, {"op": "start"}, board, rec, selected, collector, job=job)
    except BattleEnded as e:
        result = e.result
        log(f"⚠️ 执行中本局已结束：{result}")

    if result is None:
        result = wait_result(context, ctl, rec,
                             int(job["battle"].get("timeout_ms") or 240000), collector,
                             on_wait_frame=on_wait_frame)
    log(f"本局结果：{result}")
    if rec["_recall"] and result in ("win", "lose"):
        memory.finish(context, ctl, result)
        return result
    if result in ("win", "lose") and not finish_battle(context, ctl, rec, result):
        outcome = "胜利" if result == "win" else "挑战失败"
        raise AutoPlayError(f"本局{outcome}，但结算后未能确认返回主界面")
    return result


@AgentServer.custom_action("AutoPlayBattle")
class AutoPlayBattle(CustomAction):
    """调试用：从局内开始执行 steps（需要作业里 cards 已选好、槽位顺序一致）。"""

    def run(self, context, argv):
        try:
            job = job_from_param(argv)
            selected = [{"plant": c["plant"], "slot": i + 1, "tier": None}
                        for i, c in enumerate(job["cards"])]
            result = run_battle(context, job, selected)
            return result == "win"
        except Exception as e:
            log_exc("AutoPlayBattle", e)
            return False

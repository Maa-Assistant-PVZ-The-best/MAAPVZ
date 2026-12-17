# -*- coding: utf-8 -*-
"""局内操作控制器（常规玩法）。

支持的动作（与作业 JSON 的 battle.steps 一一对应）：
  deploy —— 从卡槽把植物拖到格子（格子 = 棋盘文件里的矩形，取中心）
  shovel —— 从铲子按钮拖到格子
  bean   —— 从能量豆按钮拖到格子
  click  —— 点一个屏幕坐标
  swipe  —— 按点序列分段直线滑动（每段时长 / 每点停留可配）
  wait   —— 固定毫秒，或等到条件：
             sun / bean / deploy_ready / image（见 job.py 顶部说明）

坐标口径：
  · 格子中心来自棋盘文件（或 1280x720 默认格）；
  · click / swipe / 按钮位置都是**屏幕坐标**；
  · 阳光、卡槽费用/冷却、能量豆点阵、胜负判定都在 recognize 配置里。
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

from .common import (AutoPlayError, box_center, check_stop, click, controller_of,
                     crop, drag, frame_similarity, log, log_exc, match, mean_brightness,
                     mean_saturation, ocr_all, point_brightness, read_bottom_number,
                     read_number, screencap, swipe_path, wait_until)
from .job import job_from_param, resolve_board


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
                    collector: Optional[Collector] = None) -> None:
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
        ended = _check_end(context, img, rec, ctl)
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
                    interval_ms=interval_ms, desc=desc,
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


def _drag_to_cell(ctl: Any, src: Sequence[int], board: Any, cell: Tuple[int, int], ms: int) -> None:
    cx, cy = _cell_center(board, cell)
    drag(ctl, int(src[0]), int(src[1]), cx, cy, ms)


class BattleEnded(Exception):
    """步骤/等待中途发现本局已结束（胜/负）。"""

    def __init__(self, result: str):
        self.result = result
        super().__init__(result)


class Collector:
    """自动拾取阳光/金币/能量豆（状态机，可被打断后继续）。

    · 默认（collect_lanes 为空）：按棋盘生成横向扫描线——从上到下共 rows*2-1 条
      （每一行中心 + 相邻两行正中间），每条都**从左到右**：从最左格左边再扩一个格宽
      开始、到最右格右边界结束。扫描顺序：先 1/3/5/7/9（行中心），再 2/4/6/8（行间）。
    · collect_lanes 有值：用作者给的扫描线（同样依次执行，不并发）。
    · 扫描线**一条一条**执行，两条之间隔 100ms；整轮扫完等 interval 再开始下一轮。
    · maybe() 每次最多推进一步；当前进度（下一条索引）保存在对象里。部署等其它动作
      执行时不会推进，动作完成后下一次等待会从断点继续。
    """

    GAP = 0.1  # 两条扫描线之间的间隔（秒）

    def __init__(self, context: Any, ctl: Any, rec: Dict[str, Any],
                 board: Optional[Dict[Tuple[int, int], Tuple[int, int, int, int]]] = None):
        self.context, self.ctl, self.rec = context, ctl, rec
        ac = rec.get("auto_collect") or {}
        self.enabled = bool(ac.get("enabled", True))
        self.interval = max(0.0, int(ac.get("interval_ms", 1500)) / 1000.0)
        self.duration = max(0, int(ac.get("duration_ms", 150)))
        self.lanes = list(rec.get("collect_lanes") or [])
        self.board = board or {}
        self.segments: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
        if self.lanes:
            for lane in self.lanes:
                a, b = lane
                self.segments.append(((float(a[0]), float(a[1])),
                                      (float(b[0]), float(b[1]))))
        elif self.board:
            self.segments = self._scan_segments()
        self.index = 0
        self.next_time = 0.0
        self.done = 0
        self._last_log = 0.0

    def _scan_segments(self) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
        """按棋盘生成扫描线：行中心 + 相邻行正中间，共 rows*2-1 条，全部从左到右。"""
        board = self.board
        if not board:
            return []
        rows = sorted({r for r, _ in board})
        cols = sorted({c for _, c in board})
        row_info: Dict[int, Tuple[float, float, float, float]] = {}
        for r in rows:
            cells = [board[(r, c)] for c in cols if (r, c) in board]
            if not cells:
                continue
            cy = sum(y + h / 2.0 for _x, y, _w, h in cells) / len(cells)
            left_cell = min(cells, key=lambda t: t[0])
            right_edge = max(x + w for x, _y, w, _h in cells)
            row_info[r] = (cy, float(left_cell[0]), float(left_cell[2]), float(right_edge))
        present = [r for r in rows if r in row_info]
        if not present:
            return []
        segs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
        for i in range(len(present) * 2 - 1):
            if i % 2 == 0:
                r = present[i // 2]
                cy, xl, w, xr = row_info[r]
                start, end = (xl - w, cy), (xr, cy)
            else:
                r0, r1 = present[i // 2], present[i // 2 + 1]
                cy0, xl0, w0, xr0 = row_info[r0]
                cy1, xl1, w1, xr1 = row_info[r1]
                cy = (cy0 + cy1) / 2.0
                if xl0 <= xl1:
                    xl, w = xl0, w0
                else:
                    xl, w = xl1, w1
                start, end = (xl - w, cy), (max(xr0, xr1), cy)
            segs.append((start, end))
        # 扫描顺序：先奇数条（1/3/5/7/9 = 行中心），再偶数条（2/4/6/8 = 行间）
        return segs[0::2] + segs[1::2]

    def maybe(self) -> None:
        """推进扫描：到点就滑一条，没到点/未启用直接返回（不阻塞等待流程）。"""
        if not self.enabled or not self.segments:
            return
        now = time.time()
        if now < self.next_time:
            return
        if self.index >= len(self.segments):
            self.index = 0
        a, b = self.segments[self.index]
        try:
            drag(self.ctl, int(a[0]), int(a[1]), int(b[0]), int(b[1]), self.duration)
        except Exception as e:
            log(f"自动拾取滑动失败：{e}")
        self.index += 1
        now = time.time()
        if self.index >= len(self.segments):
            self.index = 0
            self.done += 1
            self.next_time = now + self.interval
            if self._last_log == 0.0 or now - self._last_log >= 10.0:
                self._last_log = now
                log(f"💰 自动拾取：完成一轮 {len(self.segments)} 条扫描线（间隔 {self.interval:g}s）")
        else:
            self.next_time = now + self.GAP


def _check_end(context: Any, img: Any, rec: Dict[str, Any], ctl: Any) -> Optional[str]:
    """看一眼是否已结算；复活框只点 X 关掉，不点钻石/广告。返回 win/lose/None。"""
    if _text_in(context, img, rec["win_roi"], rec.get("win_text") or "继续"):
        return "win"
    if _text_in(context, img, rec["revive_roi"], rec.get("revive_text") or "购买小推车"):
        log("⚠️ 出现复活弹窗「购买小推车」，不花钻石/不看广告，点 X 关闭")
        click(ctl, *rec["revive_close_point"], wait_ms=500)
        return None
    if _text_in(context, img, rec["lose_roi"], rec.get("lose_text") or "僵尸们吃掉了"):
        return "lose"
    return None


def _wait_ready_for_deploy(context: Any, ctl: Any, rec: Dict[str, Any], slot: int,
                           collector: Optional[Collector] = None,
                           timeout_ms: int = 15000) -> None:
    """等到该槽「卡就绪 + 阳光够费用」再允许拖拽（防冷却中被拖、白拖）。"""
    deadline = time.time() + max(0.0, timeout_ms / 1000.0)
    next_check = 0.0
    while time.time() < deadline:
        check_stop(context)
        if collector is not None:
            collector.maybe()
        now = time.time()
        if now >= next_check:
            img = screencap(ctl)
            ended = _check_end(context, img, rec, ctl)
            if ended:
                raise BattleEnded(ended)
            ready, _val = card_ready(img, rec, slot)
            sun = read_sun(context, img, rec)
            cost = card_cost(context, img, rec, slot)
            if ready and sun is not None and cost is not None and sun >= cost:
                return
            next_check = now + 0.25
        time.sleep(0.05)
    raise AutoPlayError("部署前等待卡就绪超时（阳光不足或冷却未结束）")


def run_step(context: Any, ctl: Any, step: Dict[str, Any],
             board: Dict[Tuple[int, int], Tuple[int, int, int, int]],
             rec: Dict[str, Any], selected: List[Dict[str, Any]],
             collector: Optional[Collector] = None) -> None:
    op = step["op"]

    if op == "wait":
        if "until" in step:
            _wait_condition(context, ctl, rec, selected, step["until"],
                            int(step.get("timeout_ms") or 300000),
                            int(step.get("interval_ms") or 250), collector)
        else:
            ms = int(step.get("ms") or 0)
            if ms > 0:
                log(f"💤 等待 {ms}ms")
                _sleep_check(context, ctl, rec, ms / 1000.0, collector)
        return

    if op == "deploy":
        slot = _find_slot(selected, step["plant"])
        slot_rect = rec["card_slots"][slot - 1]
        src = box_center(slot_rect)
        ms = int(step.get("ms") or 100)
        cell = step["cell"]
        for attempt in range(1, 5):
            _wait_ready_for_deploy(context, ctl, rec, slot, collector,
                                   int(step.get("ready_timeout_ms") or 15000))
            _drag_to_cell(ctl, src, board, cell, ms)
            img_now = screencap(ctl)          # 操作后立即截图
            time.sleep(0.25)
            img_later = screencap(ctl)        # 250ms 后再截一次
            ready_now, val_now = card_ready(img_now, rec, slot)
            ready_later, val_later = card_ready(img_later, rec, slot)
            if not ready_later:
                log(f"🌱 部署 {step['plant']} → 格子{cell[0]}_{cell[1]}（槽{slot}）"
                    f"✅ 已种下（卡槽亮度 {val_now:.0f}/{val_later:.0f}，进入冷却）")
                return
            log(f"⚠️ 部署未生效：卡槽亮度 {val_now:.0f}/{val_later:.0f} 仍就绪"
                f"（冷却未完成/拖拽没点到），重试 {attempt}/4")
        raise AutoPlayError(f"部署 {step['plant']} 多次未生效（卡槽始终没进入冷却）")

    if op == "bean":
        before_cnt = count_beans(screencap(ctl), rec)
        _drag_to_cell(ctl, rec["bean_point"], board, step["cell"], int(step.get("ms") or 100))
        img_now = screencap(ctl)
        time.sleep(0.5)
        img_later = screencap(ctl)
        after_cnt = count_beans(img_later, rec)
        verdict = "✅" if after_cnt <= before_cnt - 1 else "⚠️ 未确认生效"
        log(f"🫘 能量豆 → 格子{step['cell'][0]}_{step['cell'][1]}"
            f" 豆数 {before_cnt}→{after_cnt} {verdict}")
        return

    if op == "shovel":
        rect = board.get(tuple(step["cell"]))
        before = screencap(ctl)
        _drag_to_cell(ctl, rec["shovel_point"], board, step["cell"], int(step.get("ms") or 100))
        img_now = screencap(ctl)
        time.sleep(0.5)
        img_later = screencap(ctl)
        verdict = ""
        if rect:
            sim = frame_similarity(crop(before, rect), crop(img_later, rect))
            verdict = f"（格子相似度 {sim:.2f}{'' if sim < 0.98 else '，⚠️ 看起来没变化'}）"
        log(f"🧤 铲除 格子{step['cell'][0]}_{step['cell'][1]}{verdict}")
        return

    if op == "click":
        click(ctl, int(step["point"][0]), int(step["point"][1]),
              wait_ms=int(step.get("ms") or 80))
        log(f"👆 点击 {tuple(step['point'])}")
        return

    if op == "swipe":
        swipe_path(ctl, step["points"], step["segment_ms"], step["hold_ms"])
        log(f"↔️ 滑动 {step['points']} 段时长={step['segment_ms']} 停留={step['hold_ms']}")
        return

    raise AutoPlayError(f"未知操作：{op}")


def _sleep_check(context: Any, ctl: Any, rec: Dict[str, Any], seconds: float,
                 collector: Optional[Collector] = None) -> None:
    end = time.time() + max(0.0, seconds)
    next_check = 0.0
    while time.time() < end:
        check_stop(context)
        if collector is not None:
            collector.maybe()
        now = time.time()
        if collector is not None and now >= next_check:
            img = screencap(ctl)
            ended = _check_end(context, img, rec, ctl)
            if ended:
                raise BattleEnded(ended)
            next_check = now + 0.3
        time.sleep(0.05)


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


def finish_battle(context: Any, ctl: Any, rec: Dict[str, Any], result: str,
                  timeout_ms: int = 12000) -> bool:
    """结算界面点确认并等回到世界地图：胜利点「继续」，失败点「返回地图」。"""
    from .level_select import _detect_world  # 延迟导入避免循环
    deadline = time.time() + max(0.0, timeout_ms / 1000.0)
    clicked = 0
    while time.time() < deadline:
        check_stop(context)
        img = screencap(ctl)
        if _detect_world(context, img, rec, quiet=True) is not None:
            log("✅ 已回到世界地图（主界面）")
            return True
        if result == "win":
            pt = _find_text_center(context, img, rec["win_roi"], rec.get("win_text") or "继续")
            if pt is None:
                pt = _find_text_center(context, img, [300, 560, 680, 160], "确定")
            label = "继续"
        else:
            pt = _find_text_center(context, img, [300, 560, 680, 160], "返回地图")
            label = "返回地图"
        if pt is not None:
            click(ctl, *pt, wait_ms=900)
            clicked += 1
            log(f"结算界面：点「{label}」（第 {clicked} 次）")
            continue
        time.sleep(0.5)
    log("⚠️ 结算界面确认超时（没回到世界地图）")
    return False


def wait_result(context: Any, ctl: Any, rec: Dict[str, Any], timeout_ms: int,
                collector: Optional[Collector] = None) -> str:
    """等胜利/失败；返回 win / lose / timeout。途中继续自动拾取 + 关复活框。"""
    deadline = time.time() + max(0.0, timeout_ms / 1000.0)
    next_check = 0.0
    while time.time() < deadline:
        check_stop(context)
        if collector is not None:
            collector.maybe()
        now = time.time()
        if now >= next_check:
            img = screencap(ctl)
            ended = _check_end(context, img, rec, ctl)
            if ended:
                return ended
            next_check = now + 0.5
        time.sleep(0.05)
    return "timeout"


def run_battle(context: Any, job: Dict[str, Any], selected: List[Dict[str, Any]]) -> str:
    ctl = controller_of(context)
    rec = job["battle"]["recognize"]
    board = resolve_board(job)
    collector = Collector(context, ctl, rec, board)

    # 进局后先读一次阳光/费用/卡槽亮度基线，日志里能看出识别是否正常
    img = screencap(ctl)
    sun = read_sun(context, img, rec)
    costs = {s["plant"]: card_cost(context, img, rec, int(s["slot"])) for s in selected}
    bright = {}
    for s in selected:
        ok, val = card_ready(img, rec, int(s["slot"]))
        bright[s["plant"]] = f"{val:.1f}{'' if ok else '(冷却)'}"
    log(f"局内基线：阳光={sun} 费用={costs} "
        f"卡槽亮度(就绪阈值 {rec.get('ready_brightness')})={bright}")

    result = None
    try:
        for i, step in enumerate(job["battle"]["steps"]):
            check_stop(context)
            log(f"—— 步骤 {i + 1}/{len(job['battle']['steps'])}：{step['op']} ——")
            run_step(context, ctl, step, board, rec, selected, collector)
    except BattleEnded as e:
        result = e.result
        log(f"⚠️ 步骤中途本局已结束：{result}")

    if result is None:
        result = wait_result(context, ctl, rec,
                             int(job["battle"].get("timeout_ms") or 240000), collector)
    log(f"本局结果：{result}")
    if result in ("win", "lose"):
        finish_battle(context, ctl, rec, result)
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
            return result in ("win", "timeout")
        except Exception as e:
            log_exc("AutoPlayBattle", e)
            return False

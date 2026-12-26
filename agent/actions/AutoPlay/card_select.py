# -*- coding: utf-8 -*-
"""卡片选择器：在「选择你的植物」界面按作业选卡，并在选卡时改阶。

已实测的游戏交互（2026-12-17，720p/1280x720）：
  · 点植物列表里的卡片 → 自动进入**下一个空槽**；
  · 点左侧槽位卡片 → 把该槽植物移除；
  · 点植物详情里的「阶级徽章」→ 弹「选择植物阶级 1..N」→ 选数字 → 点「确定」；
  · 「清空卡牌」清空 8 个槽。

阶数策略（用户 2026-12-17 确认）：
  作业写 >/>=/</<=/==，在弹窗可选的阶里筛出满足条件的，**取最高可用阶**；
  一个都不满足就报错停任务，不擅自改作业语义。
"""

from __future__ import annotations

import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

# OCR 误识别规则集中在 agent/plant_name_aliases.py（与 SelectPlants 共用）。
try:
    from plant_name_aliases import normalize_plant_name, plant_name_matches, plant_name_variants
except ImportError:
    from ...plant_name_aliases import normalize_plant_name, plant_name_matches, plant_name_variants

from .common import (AutoPlayError, IMAGE_DIR, box_center, check_stop, click, controller_of,
                     crop, drag, first_int, frame_similarity, log, log_exc, match, match_all,
                     ocr_all, ocr_text, rel_image_path, screencap, wait_until)
from .job import job_from_param
from .script import Interpreter, ScriptError, collect_string_calls, parse

import numpy as np

# 阶数图标模板（用户提供，1..5 阶；文件名 1.png..5.png 或 tier_1.png..）
_TIER_DIR = IMAGE_DIR / "AutoPlay" / "tier"

# 选卡模板：general/plants/<卡片颜色>_<植物名>[_序号].png（绿幕），按植物名直接查
_PLANT_DIR = IMAGE_DIR / "general" / "plants"
# 实机（1280x720）：正确卡通常 >0.89，近似卡误命中最高约 0.71；0.8 留出两边余量
_PLANT_THRESHOLD = 0.8


def _find_text(items: List[Dict[str, Any]], needle: str) -> Optional[Dict[str, Any]]:
    n = "".join(str(needle).split())
    for d in items:
        if n in "".join(str(d["text"]).split()):
            return d
    return None


def _tier_ok(tier: int, op: str, value: int) -> bool:
    if op == ">=":
        return tier >= value
    if op == ">":
        return tier > value
    if op == "<=":
        return tier <= value
    if op == "<":
        return tier < value
    return tier == value


def _template_plant_name(stem: str) -> str:
    """从 `<卡片颜色>_<植物名>[_序号]` 文件名里取植物名（忽略颜色前缀）。"""
    _color, sep, rest = stem.partition("_")
    if not sep or not rest:
        return ""
    base, sep2, variant = rest.rpartition("_")
    if sep2 and base and variant.isdigit():
        return base
    return rest


@lru_cache(maxsize=1)
def _plant_template_index() -> Dict[str, Tuple[Path, ...]]:
    """植物名 -> 同卡模板列表（例如 `白_豌豆射手.png` 与 `白_豌豆射手_1.png`）。"""
    index: Dict[str, List[Path]] = {}
    if _PLANT_DIR.is_dir():
        for path in sorted(_PLANT_DIR.glob("*.png")):
            name = _template_plant_name(path.stem)
            if name:
                index.setdefault(name, []).append(path)
    return {name: tuple(paths) for name, paths in index.items()}


def _plant_templates(plant: str) -> List[Path]:
    name = str(plant).strip()
    if not name:
        raise AutoPlayError("植物名为空，无法查找卡牌模板")
    templates = list(_plant_template_index().get(name, ()))
    if not templates:
        raise AutoPlayError(
            f"植物「{name}」没有卡牌模板（general/plants 下需有 "
            f"<颜色>_{name}.png 或 <颜色>_{name}_1.png）")
    return templates


def _resolve_ocr_plant_name(text: Any) -> str:
    """OCR 详情标题 -> 模板索引里的正名；登记过的误识别归到正名，未知名称保留归一化名。"""
    candidates = plant_name_variants(text)
    if not candidates:
        return ""
    index = _plant_template_index()
    for candidate in candidates:
        if candidate in index:
            return candidate
    return candidates[0]


def _find_badges(img: Any, roi: Sequence[int]) -> List[Tuple[int, int, int, int]]:
    """在阶数弹窗里找 shield 徽章的位置。

    实测：整块弹窗 ROI 直接 OCR 可能一个数字都读不出来（背景干扰），但把每个
    徽章单独裁出来 OCR 就能读。徽章是深灰底 + 白字，所以按「深色像素列」切出
    每个徽章，再逐个 OCR。位置/数量都不写死，N=1..5 都适用。
    """
    x, y, w, h = [int(v) for v in roi]
    sub = crop(img, [x, y, w, h]).astype(np.float32)
    gray = 0.299 * sub[..., 2] + 0.587 * sub[..., 1] + 0.114 * sub[..., 0]
    dark = gray < 120.0
    col_has = dark.sum(axis=0) >= 6
    boxes: List[Tuple[int, int, int, int]] = []
    i = 0
    while i < w:
        if not col_has[i]:
            i += 1
            continue
        j = i
        while j < w and col_has[j]:
            j += 1
        if j - i >= 20:  # 徽章宽 ~60-80px
            rows = np.where(dark[:, i:j].any(axis=1))[0]
            if rows.size:
                y0 = int(rows.min())
                y1 = int(rows.max()) + 1
                boxes.append((x + i - 4, y + y0 - 4, (j - i) + 8, (y1 - y0) + 8))
        i = j
    return boxes


def _tier_valid(cands: List[Tuple[int, Tuple[int, int, int, int]]]) -> bool:
    """阶数候选必须正好是 1..N（N≤5）——弹窗打开动画/误检会读出 6 个徽章或跳号，判为没就绪。"""
    if not cands or len(cands) > 5:
        return False
    tiers = sorted(int(n) for n, _ in cands)
    return tiers == list(range(1, len(cands) + 1))


def _tier_candidates(context: Any, img: Any, roi: Sequence[int]) -> List[Tuple[int, Tuple[int, int, int, int]]]:
    """读阶数弹窗里的可选项 → [(阶, box)]。

    用户提供的阶数图标在 AutoPlay/tier/1..5.png（69x82）：
      · 1~4.png 是「未选中」灰盾，用来识别对应阶；
      · 5.png 是「选中」金盾（截图时正好选中了 5 阶）——不能拿它的数字当阶数，
        只当「这个位置是当前选中项」的标记。
    所以：先用 1~4 模板把未选中的徽章认出来（高阈值 0.85，映射到最近的徽章），
    剩下的徽章（也就是当前选中的那个）按「1..N 里缺哪个」补上，没人缺就按位置。
    没有模板 / 一个都没命中时，退回徽章 OCR / 按位置编号。
    """
    boxes = _find_badges(img, roi)
    if boxes:
        assigned: Dict[int, int] = {}
        for i in range(1, 5):
            rel = None
            for fn in (f"{i}.png", f"tier_{i}.png"):
                if (_TIER_DIR / fn).is_file():
                    rel = f"AutoPlay/tier/{fn}"
                    break
            if not rel:
                continue
            hit = match(context, img, rel, roi=roi, threshold=0.85, green_mask=True)
            if not hit:
                continue
            cx, cy = box_center(hit["box"])
            best_bi, best_d = None, None
            for bi, b in enumerate(boxes):
                bx, by = box_center(b)
                d = (cx - bx) ** 2 + (cy - by) ** 2
                if best_d is None or d < best_d:
                    best_bi, best_d = bi, d
            if best_bi is not None and best_bi not in assigned:
                assigned[best_bi] = i
        if assigned:
            n = len(boxes)
            missing = [t for t in range(1, n + 1) if t not in assigned.values()]
            out: List[Tuple[int, Tuple[int, int, int, int]]] = []
            for bi, b in enumerate(boxes):
                tier = assigned.get(bi)
                if tier is None:
                    tier = missing.pop(0) if missing else bi + 1
                out.append((int(tier), b))
            return out if _tier_valid(out) else []

    if not boxes:
        out2: List[Tuple[int, Tuple[int, int, int, int]]] = []
        for d in ocr_all(context, img, roi):
            n = first_int(d["text"])
            if n is not None and 1 <= n <= 5:
                out2.append((int(n), d["box"]))
        out2.sort(key=lambda t: t[0])
        return out2 if _tier_valid(out2) else []
    ocr_vals: List[Optional[int]] = []
    for box in boxes:
        n = first_int(ocr_text(context, img, box))
        ocr_vals.append(int(n) if (n is not None and 1 <= n <= 5) else None)
    if ocr_vals == list(range(1, len(boxes) + 1)):
        out3 = list(zip(ocr_vals, boxes))  # type: ignore[arg-type]
    else:
        out3 = [(i + 1, box) for i, box in enumerate(boxes)]
    return out3 if _tier_valid(out3) else []


def _open_tier_popup(context: Any, ctl: Any, rec: Dict[str, Any],
                     tries: int = 3) -> List[Tuple[int, Tuple[int, int, int, int]]]:
    """点阶级徽章并等弹窗出现（轮询 + 重试，避免 UI 还没弹出来就判定失败）。"""
    for attempt in range(tries):
        click(ctl, *rec["tier_badge_point"], wait_ms=250)
        last_tiers: Optional[List[int]] = None
        deadline = time.time() + 1.2
        while time.time() < deadline:
            img = screencap(ctl)
            got = _tier_candidates(context, img, rec["tier_popup_roi"])
            if got:
                tiers = [n for n, _ in got]
                if tiers == last_tiers:      # 连续两次读到同一组 → 弹窗已稳定，采信
                    return got
                last_tiers = tiers
            else:
                last_tiers = None
            time.sleep(0.25)
        log(f"  阶数弹窗没读到数字（第 {attempt + 1} 次），重试点徽章")
        click(ctl, *rec["tier_confirm_point"], wait_ms=250)  # 万一有残留弹窗先关掉
    return []


def _set_tier(context: Any, ctl: Any, spec: Dict[str, Any], rec: Dict[str, Any]) -> Optional[int]:
    """给当前详情里的植物设置阶数；返回最终选中的阶（未指定 = None）。"""
    tier = spec.get("tier") or {}
    value = int(tier.get("value") or 0)
    op = str(tier.get("op") or ">=")
    if value <= 0:
        return None

    cands = _open_tier_popup(context, ctl, rec)
    if not cands:
        # 未解锁/不可改阶的植物点徽章不会弹窗（已重试）。若作业只是「>=1（不限阶）」，
        # 就保持当前阶继续；若是明确的阶数约束（==3 / >=3 等），必须报错。
        if op == ">=" and value <= 1:
            log(f"  「{spec['plant']}」阶数弹窗打不开（可能未解锁），按不限阶处理，保持当前阶")
            return None
        raise AutoPlayError(f"「{spec['plant']}」的阶数弹窗打不开/读不到阶数")

    ok = [(n, box) for n, box in cands if _tier_ok(n, op, value)]
    if not ok:
        raise AutoPlayError(
            f"「{spec['plant']}」要求 {op}{value} 阶，但可用阶只有 {[n for n, _ in cands]}")
    target, box = max(ok, key=lambda t: t[0])   # 用户确认：取满足条件的最高可用阶
    click(ctl, *box_center(box), wait_ms=250)
    click(ctl, *rec["tier_confirm_point"], wait_ms=250)
    log(f"  「{spec['plant']}」阶数：可用 {[n for n, _ in cands]}，要求 {op}{value} → 选 {target}")
    return target


def _scroll_list_down(ctl: Any, rec: Dict[str, Any]) -> None:
    """在植物列表区域向下翻（看后面的卡）。触点必须落在列表里，不能压到底部按钮栏。"""
    x, y, w, h = rec["card_list_roi"]
    cx = x + w // 2
    drag(ctl, cx, y + int(h * 0.72), cx, y + int(h * 0.18), 500)


def _scroll_list_top(ctl: Any, rec: Dict[str, Any], times: int = 12) -> None:
    x, y, w, h = rec["card_list_roi"]
    cx = x + w // 2
    for _ in range(times):
        drag(ctl, cx, y + int(h * 0.18), cx, y + int(h * 0.72), 300)
    time.sleep(0.4)      # 等列表惯性停稳


def _find_plant(context: Any, ctl: Any, plant: str, rec: Dict[str, Any],
                max_scrolls: int = 15) -> Tuple[int, int]:
    """在植物列表里找植物卡；找不到就回顶再一路下滑找。返回点击中心。"""
    templates = _plant_templates(plant)
    # 先看当前画面（多数情况下目标就在眼前）
    img = screencap(ctl)
    hit = match(context, img, templates, roi=rec["card_list_roi"],
                threshold=_PLANT_THRESHOLD, green_mask=True)
    if hit:
        return box_center(hit["box"])
    # 当前画面没有 -> 确保从列表顶部开始扫（列表可能被上一次操作滚到下面了）
    _scroll_list_top(ctl, rec)
    for i in range(max_scrolls + 1):
        check_stop(context)
        img = screencap(ctl)
        hit = match(context, img, templates, roi=rec["card_list_roi"],
                    threshold=_PLANT_THRESHOLD, green_mask=True)
        if hit:
            return box_center(hit["box"])
        if i < max_scrolls:
            log(f"  列表里没看到「{plant}」，下滑第 {i + 1} 次")
            _scroll_list_down(ctl, rec)
            import time

            time.sleep(0.35)
    _scroll_list_top(ctl, rec)
    raise AutoPlayError(f"植物列表里找不到「{plant}」的卡牌")


def _wait_battle_start(context: Any, ctl: Any, rec: Dict[str, Any], timeout_ms: int = 30000) -> None:
    """选卡后点开始战斗，等到左上角出现阳光数字 = 已进局。"""
    from .battle import read_sun  # 延迟导入，避免循环

    ok = wait_until(
        context,
        lambda img: read_sun(context, img, rec) is not None,
        timeout_ms=timeout_ms, interval_ms=400, desc="进入局内（阳光数字）")
    if not ok:
        raise AutoPlayError("点开始战斗后没有进入局内（读不到阳光数字）")


def _used_positions(context: Any, img: Any, rec: Dict[str, Any],
                    used: set) -> List[Tuple[int, int]]:
    """把已选植物在当前列表里的位置找出来（模板匹配），给「任意」补位跳过用。"""
    pts: List[Tuple[int, int]] = []
    for name in list(used):
        try:
            templates = _plant_templates(name)
        except AutoPlayError:
            continue
        hit = match(context, img, templates, roi=rec["card_list_roi"],
                    threshold=_PLANT_THRESHOLD, green_mask=True)
        if hit:
            pts.append(box_center(hit["box"]))
    return pts


def _fill_any(context: Any, ctl: Any, rec: Dict[str, Any], used: set,
              slot_start: int, count: int) -> int:
    """一次截图补多株「任意」：按这一屏的网格点连续点（每点间隔 250ms），不逐张截图。

    先按 used 模板位置跳过已选植物；这一屏可用的点不够再往下翻一屏（再截一次）。
    """
    picked = 0
    scroll_try = 0
    while picked < count:
        check_stop(context)
        img = screencap(ctl)
        skip = _used_positions(context, img, rec, used)
        for (px, py) in (rec.get("card_grid") or []):
            if picked >= count:
                break
            if any(abs(px - sx) <= 45 and abs(py - sy) <= 45 for sx, sy in skip):
                continue
            click(ctl, int(px), int(py), wait_ms=250)
            picked += 1
        if picked >= count:
            break
        scroll_try += 1
        if scroll_try > 4:
            break
        log(f"  任意补位：还差 {count - picked} 株，列表下滑（第 {scroll_try} 次）")
        _scroll_list_down(ctl, rec)
        time.sleep(0.4)
    if picked < count:
        raise AutoPlayError(f"「任意」植物：还差 {count - picked} 个槽没补上")
    log(f"  「任意」补位：一屏连续点 {picked} 株（点击间隔 250ms）")
    return picked


def _pick_any(context: Any, ctl: Any, rec: Dict[str, Any], used: set,
              slot: int) -> str:
    """「任意」植物（逐张版，仅用于「任意」里显式写了阶数约束时）：点开详情 OCR 名字。"""
    for scroll_try in range(4):
        img = screencap(ctl)
        skip = _used_positions(context, img, rec, used)
        for (px, py) in (rec.get("card_grid") or []):
            if any(abs(px - sx) <= 45 and abs(py - sy) <= 45 for sx, sy in skip):
                continue
            check_stop(context)
            click(ctl, int(px), int(py), wait_ms=250)
            img = screencap(ctl)
            name = _resolve_ocr_plant_name(
                ocr_text(context, img, rec["detail_title_roi"]))
            if not name or name in ("装扮效果", "植物家族效果"):
                log(f"  任意：({px},{py}) 详情标题没读到（{name!r}），卸掉重试")
                rect = rec["card_slots"][slot - 1]
                click(ctl, *box_center(rect), wait_ms=250)
                continue
            if name in used:
                log(f"  任意：({px},{py}) 点到已选的「{name}」，卸掉重试")
                rect = rec["card_slots"][slot - 1]
                click(ctl, *box_center(rect), wait_ms=250)
                continue
            locked = ocr_all(context, img, rec.get("detail_locked_roi") or [320, 140, 420, 200])
            if any("未解锁" in str(d["text"]).replace(" ", "") for d in locked):
                log(f"  任意：({px},{py}) 「{name}」未解锁（不可用），卸掉重试")
                used.add(name)
                rect = rec["card_slots"][slot - 1]
                click(ctl, *box_center(rect), wait_ms=250)
                continue
            log(f"  任意：({px},{py}) → {name}")
            return name
        log(f"  任意：当前屏没有可用卡，列表下滑（第 {scroll_try + 1} 次）")
        _scroll_list_down(ctl, rec)
        time.sleep(0.4)
    raise AutoPlayError("「任意」植物：列表里找不到可用的卡")


def _clear_cards(context: Any, ctl: Any, rec: Dict[str, Any]) -> None:
    img = screencap(ctl)
    d = _find_text(ocr_all(context, img, rec["no_cards_roi"]), "清空卡牌")
    if not d:
        raise AutoPlayError("找不到「清空卡牌」按钮，无法确认卡槽已清空")
    click(ctl, *box_center(d["box"]), wait_ms=250)
    log("已清空卡牌")


def _start_battle(context: Any, ctl: Any, rec: Dict[str, Any]) -> None:
    from .battle import read_sun  # 延迟导入，避免循环

    img = screencap(ctl)
    d = _find_text(ocr_all(context, img, rec["start_battle_roi"]), "开始战斗")
    if not d:
        raise AutoPlayError("选完卡后找不到「开始战斗」按钮（卡槽可能有空档？）")
    click(ctl, *box_center(d["box"]), wait_ms=250)
    log("已点开始战斗，等待进局…")
    deadline = time.time() + 30.0
    while time.time() < deadline:
        check_stop(context)
        img = screencap(ctl)
        if read_sun(context, img, rec) is not None:
            log("已进入局内")
            return
        # 可能出现「你还没有选能生产阳光的植物，确定要继续吗？」→ 点弹窗的「开始游戏」
        items = ocr_all(context, img, [300, 200, 700, 300])
        if _find_text(items, "没有选能生产阳光的植物") is not None:
            log("⚠️ 游戏提示「没有选能生产阳光的植物」，点弹窗「开始游戏」继续")
            go = _find_text(items, "开始游戏")
            if go is not None:
                click(ctl, *box_center(go["box"]), wait_ms=250)
            time.sleep(0.8)
            continue
        time.sleep(0.4)
    raise AutoPlayError("点开始战斗后没有进入局内（读不到阳光数字）")


def _card_int(v: Any, what: str) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise AutoPlayError(f"选卡脚本调用 {what} 需要数字，收到 {v!r}")
    return int(v)


def _detail_title(context: Any, ctl: Any, rec: Dict[str, Any]) -> str:
    return normalize_plant_name(ocr_text(context, screencap(ctl), rec["detail_title_roi"]))


def _title_matches(title: str, plant: str) -> bool:
    return plant_name_matches(title, plant)


def _plant_candidates(context: Any, img: Any, rec: Dict[str, Any],
                      plant: str) -> List[Tuple[int, int]]:
    """当前画面里该植物的所有模板命中（按分数，去重）。"""
    try:
        templates = _plant_templates(plant)
    except AutoPlayError:
        return []
    out: List[Tuple[int, int]] = []
    for h in match_all(context, img, templates, roi=rec["card_list_roi"],
                       threshold=_PLANT_THRESHOLD, green_mask=True):
        c = box_center(h["box"])
        if any(abs(c[0] - o[0]) <= 20 and abs(c[1] - o[1]) <= 20 for o in out):
            continue
        out.append(c)
    return out


def _try_select_at(context: Any, ctl: Any, rec: Dict[str, Any], plant: str,
                   xy: Tuple[int, int], slot: int) -> bool:
    """点一个候选位置：OCR 详情标题确认点对了；不对就点掉这个槽（撤销）。"""
    click(ctl, xy[0], xy[1], wait_ms=300)
    title = _detail_title(context, ctl, rec)
    if _title_matches(title, plant):
        return True
    log(f"  点到的详情是「{title}」，不是「{plant}」，卸掉重试")
    click(ctl, *box_center(rec["card_slots"][slot - 1]), wait_ms=300)
    return False


def _select_named(context: Any, ctl: Any, rec: Dict[str, Any], plant: str,
                  slot: int) -> bool:
    """找并选中具名植物（列表当前屏 → 回顶逐屏下扫）；用详情标题确认点对了。"""
    img = screencap(ctl)
    for c in _plant_candidates(context, img, rec, plant):
        if _try_select_at(context, ctl, rec, plant, c, slot):
            return True
    _scroll_list_top(ctl, rec)
    prev = None
    for screen in range(20):
        check_stop(context)
        img = screencap(ctl)
        for c in _plant_candidates(context, img, rec, plant):
            if _try_select_at(context, ctl, rec, plant, c, slot):
                return True
        if prev is not None and frame_similarity(crop(prev, rec["card_list_roi"]),
                                                 crop(img, rec["card_list_roi"])) > 0.995:
            break
        prev = img
        _scroll_list_down(ctl, rec)
        time.sleep(0.5)
    return False


def _read_tier_and_set_highest(context: Any, ctl: Any, rec: Dict[str, Any],
                               plant: str) -> int:
    """当前详情已打开：弹窗读阶 → 设成可选最高 → 返回最高阶。弹窗打不开（重试后）→ 0。"""
    cands = _open_tier_popup(context, ctl, rec)
    if not cands:
        log(f"  info：「{plant}」的阶级弹窗打不开（重试后仍失败）→ 0")
        return 0
    target, box = max(cands, key=lambda t: t[0])
    click(ctl, *box_center(box), wait_ms=250)
    click(ctl, *rec["tier_confirm_point"], wait_ms=250)
    log(f"  info：「{plant}」最高可选阶 {target}（已设为该阶）")
    return int(target)


def _plant_info(context: Any, ctl: Any, rec: Dict[str, Any], plant: str,
                ui: Dict[str, Any]) -> int:
    """info(plant)：列表里没有 → 0；有就选中它、弹窗读阶并设为可选最高，返回最高阶。"""
    if plant == "任意":
        return 0
    if plant in ui["selected"] or len(ui["selected"]) >= len(rec["card_slots"]):
        _clear_cards(context, ctl, rec)
        ui["selected"].clear()
    slot = len(ui["selected"]) + 1
    if not _select_named(context, ctl, rec, plant, slot):
        log(f"  info：列表里没有「{plant}」→ 0")
        return 0
    ui["selected"].add(plant)
    return _read_tier_and_set_highest(context, ctl, rec, plant)


def _scan_for_plants(context: Any, ctl: Any, rec: Dict[str, Any],
                     names: List[str], ui: Dict[str, Any],
                     cache: Dict[str, int]) -> None:
    """从列表顶到底扫一遍：一次找齐所有要 info 的植物（每个只做一次界面操作）。"""
    remaining = [n for n in names if n not in cache]
    if not remaining:
        return
    _scroll_list_top(ctl, rec)
    prev = None
    for screen in range(30):
        check_stop(context)
        img = screencap(ctl)
        for name in list(remaining):
            cands = _plant_candidates(context, img, rec, name)
            if not cands:
                continue
            if len(ui["selected"]) >= len(rec["card_slots"]):
                _clear_cards(context, ctl, rec)
                ui["selected"].clear()
            slot = len(ui["selected"]) + 1
            ok = False
            for c in cands:
                if _try_select_at(context, ctl, rec, name, c, slot):
                    ok = True
                    break
            if not ok:
                continue
            ui["selected"].add(name)
            cache[name] = _read_tier_and_set_highest(context, ctl, rec, name)
            remaining.remove(name)
            if not remaining:
                return
        if prev is not None and frame_similarity(crop(prev, rec["card_list_roi"]),
                                                 crop(img, rec["card_list_roi"])) > 0.995:
            log("植物列表到底了")
            break
        prev = img
        _scroll_list_down(ctl, rec)
        time.sleep(0.5)
    for name in remaining:
        log(f"  info：列表里没有「{name}」→ 0")
        cache[name] = 0


def _apply_slots(context: Any, ctl: Any, rec: Dict[str, Any],
                 slots: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """按最终 8 槽列表选卡。任意槽用 _pick_any 拿名字，跳过所有具名植物（不占别人的槽）。"""
    named_all = {str(s["plant"]) for s in slots if str(s["plant"]) != "任意"}
    used = set(named_all)
    selected: List[Dict[str, Any]] = []
    for i, s in enumerate(slots):
        plant = str(s["plant"])
        tier = int(s.get("tier") or 0)
        if plant == "任意":
            name = _pick_any(context, ctl, rec, used, i + 1)
            used.add(name)
            log(f"选卡 #{i + 1}：任意 → {name}")
            selected.append({"plant": "任意", "slot": i + 1, "tier": None, "any": True})
            continue
        if not _select_named(context, ctl, rec, plant, i + 1):
            raise AutoPlayError(f"选卡 #{i + 1}：列表里找不到「{plant}」（或详情标题对不上）")
        log(f"选卡 #{i + 1}：{plant}")
        t = (_set_tier(context, ctl, {"plant": plant,
                                      "tier": {"op": "==", "value": tier}}, rec)
             if tier > 0 else None)
        selected.append({"plant": plant, "slot": i + 1, "tier": t})
    return selected


def _select_cards_by_script(context: Any, job: Dict[str, Any], ctl: Any,
                            rec: Dict[str, Any]) -> List[Dict[str, Any]]:
    """高级选卡：先统一识别脚本里所有 info()，再跑脚本形成 8 槽，最后清空按槽选卡。"""
    total = len(rec.get("card_slots") or [])
    try:
        program = parse(job["card_script"])
    except ScriptError as e:
        raise AutoPlayError(f"选卡脚本语法错误：{e}")

    # 1) 不管 info() 写在脚本哪里（含 if/while/函数体内），先统一预识别一次，按出现顺序去重
    names: List[str] = []
    for n in collect_string_calls(program, "info"):
        if n not in names:
            names.append(n)
    cache: Dict[str, int] = {}
    ui: Dict[str, Any] = {"selected": set()}
    _clear_cards(context, ctl, rec)
    log(f"选卡脚本：预识别 {len(names)} 个植物：{names}")
    _scan_for_plants(context, ctl, rec, names, ui, cache)

    # 2) 运行脚本：槽位列表初始全是「任意」；pick 覆盖
    slots: List[Dict[str, Any]] = [{"plant": "任意", "tier": 0} for _ in range(total)]

    def info_fn(args: List[Any]) -> Any:
        if len(args) != 1:
            raise AutoPlayError("选卡脚本 info(plant) 需要 1 个参数")
        name = str(args[0])
        if name not in cache:
            cache[name] = _plant_info(context, ctl, rec, name, ui)
        return cache[name]

    def pick_fn(args: List[Any]) -> Any:
        if len(args) != 3:
            raise AutoPlayError("选卡脚本 pick(slot, plant, tier) 需要 3 个参数")
        idx = _card_int(args[0], "pick(slot, ...)")
        if not (1 <= idx <= total):
            raise AutoPlayError(f"pick 槽位 {idx} 超出范围 1..{total}")
        name = str(args[1])
        if name == "任意":
            slots[idx - 1] = {"plant": "任意", "tier": 0}
            return None
        tier = _card_int(args[2], "pick(..., tier)")
        hi = info_fn([name])
        if tier < 1 or tier > hi:
            raise AutoPlayError(
                f"pick(槽{idx}, \"{name}\", {tier})：阶级超出 info 返回的最高可选阶 {hi}")
        slots[idx - 1] = {"plant": name, "tier": tier}
        return None

    interp = Interpreter({"info": info_fn, "pick": pick_fn}, max_steps=50000)
    try:
        interp.run(program)
    except ScriptError as e:
        raise AutoPlayError(f"选卡脚本执行错误：{e}")
    log("选卡脚本结束，最终 8 槽：" + str([(s["plant"], s["tier"]) for s in slots]))

    # 3) 清空一次，按最终的 8 槽列表选卡
    _clear_cards(context, ctl, rec)
    selected = _apply_slots(context, ctl, rec, slots)
    _start_battle(context, ctl, rec)
    log(f"选卡完成：{[s['plant'] + ('%d阶' % s['tier'] if s['tier'] else '') for s in selected]}")
    return selected


def preflight_card_selection(job: Dict[str, Any]) -> None:
    """在执行任何界面操作前校验选卡作业；不合法直接报错结束。"""
    if job.get("card_script"):
        return

    rec = job["battle"]["recognize"]
    total = len(rec.get("card_slots") or [])
    cards = job.get("cards") or []
    if len(cards) > total:
        raise AutoPlayError(f"选卡预检失败：cards 数量 {len(cards)} 超过卡槽数 {total}")

    missing: List[str] = []
    seen: set = set()
    for spec in cards:
        plant = str(spec.get("plant") or "").strip()
        if not plant or plant == "任意" or plant in seen:
            continue
        seen.add(plant)
        try:
            _plant_templates(plant)
        except AutoPlayError as e:
            missing.append(f"「{plant}」：{e}")
    if missing:
        raise AutoPlayError("选卡预检失败：\n" + "\n".join(missing))


def select_cards(context: Any, job: Dict[str, Any]) -> List[Dict[str, Any]]:
    """选卡并返回 [{plant, slot, tier}]，slot 从 1 开始。"""
    preflight_card_selection(job)
    ctl = controller_of(context)
    rec = job["battle"]["recognize"]

    # 确认在选卡界面
    img = screencap(ctl)
    if _find_text(ocr_all(context, img, [250, 0, 780, 70]), "选择你的植物") is None:
        raise AutoPlayError("卡片选择器：当前不在选卡界面（看不到「选择你的植物」）")

    if job.get("card_script"):
        return _select_cards_by_script(context, job, ctl, rec)

    # 清空
    _clear_cards(context, ctl, rec)

    total = len(rec.get("card_slots") or [])
    targets: List[Dict[str, Any]] = []
    for spec in job["cards"]:
        if str(spec.get("plant")) == "任意":
            targets.append({"plant": "任意", "tier": spec.get("tier") or {}})
        else:
            targets.append(spec)
    # 作业没列满 8 个 → 其余自动「任意」补齐（游戏必须 8 槽填满才能开始）
    while len(targets) < total:
        targets.append({"plant": "任意", "tier": {"op": ">=", "value": 1}})
    # 任意补位时不能占掉其它槽指定的具名植物（含后面槽位的）
    named_all = {str(s["plant"]) for s in targets if str(s["plant"]) != "任意"}

    selected: List[Dict[str, Any]] = []
    used: set = set()
    i = 0
    while i < len(targets):
        check_stop(context)
        spec = targets[i]
        plant = str(spec["plant"])
        if plant == "任意":
            # 逐张挑（每张看详情标题 + 是否未解锁）；任意槽不占其它槽指定的具名植物
            j = i
            while j < len(targets) and str(targets[j]["plant"]) == "任意":
                j += 1
            for k, s in enumerate(targets[i:j]):
                check_stop(context)
                name = _pick_any(context, ctl, rec, set(used) | named_all, i + 1 + k)
                tier = None
                tier_spec = s.get("tier") or {}
                if int(tier_spec.get("value") or 0) > 0 and not (
                        str(tier_spec.get("op")) == ">=" and int(tier_spec.get("value")) <= 1):
                    tier = _set_tier(context, ctl, {"plant": name, "tier": tier_spec}, rec)
                log(f"选卡 #{i + 1 + k}：任意 → {name}")
                selected.append({"plant": name, "slot": i + 1 + k, "tier": tier, "any": True})
                used.add(name)
            i = j
            continue

        if not _select_named(context, ctl, rec, plant, i + 1):
            raise AutoPlayError(f"选卡 #{i + 1}：列表里找不到「{plant}」（或详情标题对不上）")
        log(f"选卡 #{i + 1}：{plant}")
        tier = _set_tier(context, ctl, spec, rec)
        selected.append({"plant": plant, "slot": i + 1, "tier": tier})
        used.add(plant)
        i += 1
    # 开始战斗
    _start_battle(context, ctl, rec)
    log(f"选卡完成：{[s['plant'] + ('%d阶' % s['tier'] if s['tier'] else '') for s in selected]}")
    return selected


@AgentServer.custom_action("AutoPlaySelectCards")
class AutoPlaySelectCards(CustomAction):
    """调试用：从当前选卡界面开始选卡（不自动进关）。"""

    def run(self, context, argv):
        try:
            job = job_from_param(argv)
            select_cards(context, job)
            return True
        except Exception as e:
            log_exc("AutoPlaySelectCards", e)
            return False

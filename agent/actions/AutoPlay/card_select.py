# -*- coding: utf-8 -*-
"""卡片选择器：在「选择你的植物」界面按作业选卡，并在选卡时改阶。

已实测的游戏交互（2026-12-17，720p/1280x720）：
  · 点植物列表里的卡片 → 自动进入**下一个空槽**；
  · 点左侧槽位卡片 → 把该槽植物移除；
  · 点植物详情里的「阶级徽章」→ 弹「选择植物阶级 1..N」→ 选数字 → 点「确定」；
  · 「清空卡牌」清空可选卡槽，部分锁卡关须核对保留的前几槽。

阶数策略（用户 2026-12-17 确认）：
  作业写 >/>=/</<=/==，在弹窗可选的阶里筛出满足条件的，**取最高可用阶**；
  一个都不满足就报错停任务，不擅自改作业语义。
"""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Sequence, Tuple

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

# OCR 误识别规则集中在 agent/plant_name_aliases.py（与 SelectPlants 共用）。
try:
    from plant_name_aliases import plant_name_variants
except ImportError:
    from ...plant_name_aliases import plant_name_variants

# 模型：GPT-6，思考强度：未知。刷金核对直接读取现有卡面及颜色。
from .common import (AutoPlayError, IMAGE_DIR, box_center, check_stop, click, controller_of, custom_context,
                     crop, drag, first_int, frame_similarity, log, log_exc, match,
                     mean_saturation, ocr_all, ocr_text, screencap, wait_until)
# 模型：GPT-6，思考强度：未知。模板清单和选卡预检与网页导入共用。
from .job import (DEFAULT_RECOGNIZE, DIRECT_PLAY, _plant_template_index, _plant_templates,
                  job_from_param, preflight_card_selection)
from .script import Interpreter, ScriptError, collect_string_calls, parse

import numpy as np

# 阶数图标模板（用户提供，1..5 阶；文件名 1.png..5.png 或 tier_1.png..）
_TIER_DIR = IMAGE_DIR / "AutoPlay" / "tier"

# 模型：GPT-6，思考强度：未知。绿幕整卡按 1280×720 原尺寸匹配，仍需核对点击后标题和实际槽位。
_PLANT_THRESHOLD = 0.90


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
    # 模型：GPT-6，思考强度：未知
    w = len(col_has)  # ROI 可能被截图边缘裁短。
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
    模板不足时再逐个 OCR，只有一个未识别的徽章时可由其余模板推断。
    仅有深色块不能证明阶数弹窗已打开。
    """
    # 模型：GPT-6，思考强度：未知
    boxes = _find_badges(img, roi)
    if len(boxes) > 5:
        return []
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
        has_template = bool(assigned)
        if not has_template or len(assigned) < len(boxes) - 1:
            for bi, box in enumerate(boxes):
                if bi not in assigned:
                    tier = first_int(ocr_text(context, img, box))
                    if tier is not None:
                        assigned[bi] = tier
        if has_template and len(assigned) == len(boxes) - 1:
            missing = set(range(1, len(boxes) + 1)) - set(assigned.values())
            if len(missing) == 1:
                unknown = next(bi for bi in range(len(boxes)) if bi not in assigned)
                assigned[unknown] = missing.pop()
        if any(assigned.get(bi) != bi + 1 for bi in range(len(boxes))):
            return []
        return [(assigned[bi], box) for bi, box in enumerate(boxes)]

    out: List[Tuple[int, Tuple[int, int, int, int]]] = []
    for d in ocr_all(context, img, roi):
        n = first_int(d["text"])
        if n is not None and 1 <= n <= 5:
            out.append((n, d["box"]))
    out.sort(key=lambda t: t[0])
    return out if _tier_valid(out) else []


def _open_tier_popup(context: Any, ctl: Any, rec: Dict[str, Any],
                     tries: int = 3) -> List[Tuple[int, Tuple[int, int, int, int]]]:
    """点阶级徽章并等弹窗出现（轮询 + 重试，避免 UI 还没弹出来就判定失败）。"""
    # 模型：GPT-6，思考强度：未知
    for attempt in range(tries):
        check_stop(context)
        click(ctl, *rec["tier_badge_point"], wait_ms=250)
        last_tiers: Optional[List[int]] = None
        deadline = time.time() + 1.2
        while time.time() < deadline:
            check_stop(context)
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
        check_stop(context)
        click(ctl, *rec["tier_confirm_point"], wait_ms=250)  # 万一有残留弹窗先关掉
    return []


# 模型：GPT-6，思考强度：未知。查询只收起弹窗，最终入选的卡才点阶数。沿用同一套徽章识别检查弹窗是否收起。
def _confirm_tier_popup(context, ctl, rec, plant, cands, target=None) -> None:
    check_stop(context)
    if target is not None:
        click(ctl, *box_center(dict(cands)[target]), wait_ms=250)

        def selection_ok(img):
            # 现有模板中心饱和度：灰盾 .11–.16，金盾 .75。只有目标仍灰且有唯一其他金盾才判为未选中。
            colors = {n: mean_saturation(img, (x + w // 4, y + h // 4, w // 2, h // 2))
                      for n, (x, y, w, h) in cands}
            return colors[target] >= .25 or sum(s > .5 for s in colors.values()) != 1

        if len(cands) > 1 and not wait_until(context, selection_ok, 1800, desc=f"选中{target}阶"):
            raise AutoPlayError(f"「{plant}」未选中 {target} 阶，已停止确认")
        check_stop(context)
    click(ctl, *rec["tier_confirm_point"], wait_ms=250)

    def closed(img):
        current = _tier_candidates(context, img, rec["tier_popup_roi"])
        if len(current) != len(cands):
            return True
        for (_, box), (_, (x, y, w, h)) in zip(current, cands):
            cx, cy = box_center(box)
            if not (x <= cx < x + w and y <= cy < y + h):
                return True
        return False

    if not wait_until(context, closed, 2000, desc="关闭阶数弹窗"):
        raise AutoPlayError(f"「{plant}」的阶数弹窗未关闭，已停止选卡")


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
        _confirm_tier_popup(context, ctl, rec, spec["plant"], cands)
        raise AutoPlayError(
            f"「{spec['plant']}」要求 {op}{value} 阶，但可用阶只有 {[n for n, _ in cands]}")
    target = max(n for n, _ in ok)
    _confirm_tier_popup(context, ctl, rec, spec["plant"], cands, target)
    log(f"  「{spec['plant']}」阶数：可用 {[n for n, _ in cands]}，要求 {op}{value} → 选 {target}")
    return target


def _scroll_list_down(ctl: Any, rec: Dict[str, Any]) -> None:
    """在植物列表区域向下翻（看后面的卡）。触点必须落在列表里，不能压到底部按钮栏。"""
    x, y, w, h = rec["card_list_roi"]
    cx = x + w // 2
    drag(ctl, cx, y + int(h * 0.72), cx, y + int(h * 0.18), 500)


# 模型：GPT-6，思考强度：未知
def _scroll_list_top(context: Any, ctl: Any, rec: Dict[str, Any], times: int = 12) -> None:
    x, y, w, h = rec["card_list_roi"]
    cx = x + w // 2
    for _ in range(times):
        check_stop(context)
        drag(ctl, cx, y + int(h * 0.18), cx, y + int(h * 0.72), 300)
    time.sleep(0.4)      # 等列表惯性停稳


# 模型：GPT-6，思考强度：未知。脚本预扫与选卡共用整卡搜索框，保留作业自定义范围。
def _list_roi(rec: Dict[str, Any]) -> Sequence[int]:
    from select_plant.custom_select_plant import SelectPlants

    roi = rec["card_list_roi"]
    return SelectPlants.GREEN_SEARCH_ROI if list(roi) == DEFAULT_RECOGNIZE["card_list_roi"] else roi


def _visible_plant(img: Any, rec: Dict[str, Any], name: str) -> Optional[Dict[str, Any]]:
    """任意补位和脚本预扫只定位，实际具名选卡始终经 SelectPlants 核对。"""
    import plant_match

    templates = _plant_template_index().get(name)
    if templates:
        return plant_match.find_best(img, templates, roi=_list_roi(rec),
                                     threshold=_PLANT_THRESHOLD, scales=[1.0])
    return None


# 模型：GPT-6，思考强度：未知。禁卡也能点开详情，只有目标槽实际变化才能算选中。
def _slot_changed(before: Any, after: Any, rec: Dict[str, Any], slot: int) -> bool:
    x, y, w, h = rec["card_slots"][slot - 1]
    # 只比较卡面内部，避免相邻槽的徽章和边框影响判断。
    roi = [x + w // 8, y + h // 4, 3 * w // 4, h // 2]
    delta = np.abs(crop(before, roi).astype(np.int16) - crop(after, roi))
    return float(delta.mean()) >= 15.0


def _pick_any(context: Any, ctl: Any, rec: Dict[str, Any], used: set,
              slot: int, *, tried: Optional[Dict[Tuple[int, int], Any]] = None) -> str:
    """尝试可用卡，跨槽记住已尝试的卡面。列表滚动后同一坐标的另一张卡仍可尝试。"""
    from select_plant.custom_select_plant import SelectPlants

    if tried is None:
        tried = {}
    grid = rec["card_grid"]
    if [list(point) for point in grid] == DEFAULT_RECOGNIZE["card_grid"]:
        # 原通用网格第三排 y=630 落在行缝，沿用 SelectPlants 的三行补位点。
        grid = SelectPlants.DEFAULT_FILL_POSITIONS
    for scroll_try in range(4):
        img = screencap(ctl)
        # 模型：GPT-6，思考强度：未知。避开已选卡和后续预留卡，未知植物仍由选中后的标题核对兜底。
        skip = [(hit["x"] + hit["w"] // 2, hit["y"] + hit["h"] // 2)
                for name in used if (hit := _visible_plant(img, rec, name))]
        for px, py in grid:
            if any(abs(px - sx) <= 45 and abs(py - sy) <= 45 for sx, sy in skip):
                continue
            face = [px - 22, py - 15, 44, 30]
            previous = tried.get((px, py))
            if previous is not None and frame_similarity(previous, crop(img, face)) >= 0.94:
                continue
            check_stop(context)
            before = img
            click(ctl, int(px), int(py), wait_ms=350)
            img = screencap(ctl)
            changed = _slot_changed(before, img, rec, slot)
            if not changed:
                time.sleep(0.2)
                img = screencap(ctl)
                changed = _slot_changed(before, img, rec, slot)
            tried[px, py] = crop(img, face).copy()
            if not changed:
                reason = "本关禁用或未解锁" if _detail_locked(context, img, rec) else "未进入目标槽"
                log(f"  任意：({px},{py}) {reason}，跳过")
                continue
            name = _resolve_ocr_plant_name(
                ocr_text(context, img, rec["detail_title_roi"]))
            if (not name or name in ("装扮效果", "植物家族效果") or name in used
                    or _detail_locked(context, img, rec)):
                log(f"  任意：({px},{py}) 「{name}」不可用或已预留，撤销并重试")
                check_stop(context)
                click(ctl, *box_center(rec["card_slots"][slot - 1]), wait_ms=300)
                img = screencap(ctl)
                tried[px, py] = crop(img, face).copy()
                if _slot_changed(before, img, rec, slot):
                    raise AutoPlayError(f"未能撤销第 {slot} 槽的补位植物")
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


# 模型：GPT-6，思考强度：未知。坚不可摧先进入布阵阶段，刷金复用已核对的选卡帧，不替玩家确认弹窗。
def _start_battle(context: Any, ctl: Any, job: Dict[str, Any], *, selection=None) -> None:
    from .modes import in_battle

    rec = job["battle"]["recognize"]
    setup = job["level"]["gameplay"] == "坚不可摧"
    img = screencap(ctl) if selection is None else selection
    d = _find_text(ocr_all(context, img, rec["start_battle_roi"]), "开始战斗")
    if not d:
        raise AutoPlayError("选完卡后找不到「开始战斗」按钮（卡槽可能有空档？）")
    check_stop(context)
    click(ctl, *box_center(d["box"]), wait_ms=250)
    log("已点开始战斗，等待进局…")

    def entered(img):
        if selection is not None:
            from .modes import reject_purchase
            reject_purchase(context, img)
            return in_battle(context, img, job)
        if in_battle(context, img, job):
            return True
        # 可能出现「你还没有选能生产阳光的植物，确定要继续吗？」→ 点弹窗的「开始游戏」
        items = ocr_all(context, img, [300, 200, 700, 300])
        if _find_text(items, "没有选能生产阳光的植物") is not None:
            go = _find_text(items, "开始游戏")
            if go is not None:
                check_stop(context)
                log("⚠️ 游戏提示「没有选能生产阳光的植物」，点弹窗「开始游戏」继续")
                click(ctl, *box_center(go["box"]), wait_ms=800)
        return False

    target = "坚不可摧布阵界面" if setup else "局内"
    if not wait_until(context, entered, timeout_ms=30000, interval_ms=400, desc=target):
        raise AutoPlayError(f"点开始战斗后未确认进入{target}，请检查作业的关卡玩法")
    log(f"已进入{target}")


def _card_int(v: Any, what: str) -> int:
    # 模型：GPT-6，思考强度：未知。脚本表达式得到小数时不能悄悄截断到另一个槽位或阶数。
    if type(v) is not int and not (isinstance(v, float) and v.is_integer()):
        raise AutoPlayError(f"选卡脚本调用 {what} 需要整数，收到 {v!r}")
    return int(v)


# 模型：GPT-6，思考强度：未知
def _detail_locked(context: Any, img: Any, rec: Dict[str, Any]) -> bool:
    details = ocr_all(context, img, rec.get("detail_locked_roi") or [320, 140, 420, 200])
    return any(_find_text(details, text) for text in ("未解锁", "不可以在此关", "不可在此关"))


# 模型：GPT-6，思考强度：未知。具名选卡沿用无尽局内的搜索、回顶、核对和撤销流程。
def _select_named(context: Any, ctl: Any, rec: Dict[str, Any], plant: str,
                  slot: int, *, backtop: bool = True) -> bool:
    from select_plant.custom_select_plant import SelectPlants

    check_stop(context)
    # 拖卡框只有 112 像素宽，110 像素整卡容易恰好贴边。核对使用选卡器的宽槽框。
    slots = rec["card_slots"]
    default_slots = [list(r) for r in slots] == DEFAULT_RECOGNIZE["card_slots"]
    slot_rois = SelectPlants.DEFAULT_SLOT_ROI if default_slots else slots
    params = {
        "植物列表": [plant], "起始槽位": slot, "槽位上限": len(slots),
        "绿幕选卡": True, "匹配阈值": _PLANT_THRESHOLD, "选后回顶": backtop,
        "占位填充": False, "核对": True, "最多重试": 2,
        "搜索roi": _list_roi(rec), "核对roi": rec["detail_title_roi"],
        "槽位roi": slot_rois, "点击后等待": 400,
    }
    argv = SimpleNamespace(node_name="AutoPlaySelectCards", custom_action_param=params,
                           task_detail=getattr(context, "task_detail", None))
    before = screencap(ctl)
    result = SelectPlants().run(custom_context(context), argv)
    check_stop(context)
    if not result.success:
        return False
    img = screencap(ctl)
    blocked = _detail_locked(context, img, rec)
    if not _slot_changed(before, img, rec, slot):
        reason = "本关禁用或未解锁" if blocked else "未进入目标槽"
        log(f"  「{plant}」{reason}")
        return False
    if blocked:
        log(f"  「{plant}」本关禁用或未解锁，撤销选卡")
        check_stop(context)
        click(ctl, *box_center(slots[slot - 1]), wait_ms=300)
        return False
    return True


# 模型：GPT-6，思考强度：未知。包括未执行分支中的候选，info 都不改变当前阶数。
def _read_highest_tier(context: Any, ctl: Any, rec: Dict[str, Any], plant: str) -> int:
    """查询当前详情中最高可选阶，读不到返回 0。"""
    cands = _open_tier_popup(context, ctl, rec)
    if not cands:
        log(f"  info：「{plant}」的阶级弹窗打不开（重试后仍失败）→ 0")
        return 0
    highest = max(n for n, _ in cands)
    _confirm_tier_popup(context, ctl, rec, plant, cands)
    log(f"  info：「{plant}」最高可选阶 {highest}（保持当前阶）")
    return highest


def _plant_info(context: Any, ctl: Any, rec: Dict[str, Any], plant: str,
                ui: Dict[str, Any]) -> int:
    """info(plant)：列表里没有 → 0；有就打开详情，读取最高可选阶。"""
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
    return _read_highest_tier(context, ctl, rec, plant)


def _scan_for_plants(context: Any, ctl: Any, rec: Dict[str, Any],
                     names: List[str], ui: Dict[str, Any],
                     cache: Dict[str, int]) -> None:
    """从列表顶到底扫一遍：一次找齐所有要 info 的植物（每个只做一次界面操作）。"""
    remaining = [n for n in names if n not in cache]
    if not remaining:
        return
    _scroll_list_top(context, ctl, rec)
    prev = None
    for screen in range(30):
        check_stop(context)
        img = screencap(ctl)
        for name in list(remaining):
            # 模型：GPT-6，思考强度：未知。预扫同屏多株时保留滚动位置，仍由局内选卡器负责点卡。
            if not _visible_plant(img, rec, name):
                continue
            if len(ui["selected"]) >= len(rec["card_slots"]):
                _clear_cards(context, ctl, rec)
                ui["selected"].clear()
            slot = len(ui["selected"]) + 1
            if not _select_named(context, ctl, rec, name, slot, backtop=False):
                continue
            ui["selected"].add(name)
            cache[name] = _read_highest_tier(context, ctl, rec, name)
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
    tried = {}
    selected: List[Dict[str, Any]] = []
    for i, s in enumerate(slots):
        plant = str(s["plant"])
        tier = int(s.get("tier") or 0)
        if plant == "任意":
            name = _pick_any(context, ctl, rec, used, i + 1, tried=tried)
            used.add(name)
            log(f"选卡 #{i + 1}：任意 → {name}")
            selected.append({"plant": "任意", "slot": i + 1, "tier": None, "any": True})
            continue
        if not _select_named(context, ctl, rec, plant, i + 1):
            raise AutoPlayError(f"选卡 #{i + 1}：未能选中「{plant}」，请检查本关禁卡、解锁状态和卡片识别")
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
    # 模型：GPT-6，思考强度：未知
    # 同一槽可以被后续 pick 覆盖，执行完脚本后才检查最终卡组。
    preflight_card_selection(job, slots=slots)
    log("选卡脚本结束，最终 8 槽：" + str([(s["plant"], s["tier"]) for s in slots]))

    # 3) 清空一次，按最终的 8 槽列表选卡
    _clear_cards(context, ctl, rec)
    selected = _apply_slots(context, ctl, rec, slots)
    _start_battle(context, ctl, job)
    log(f"选卡完成：{[s['plant'] + ('%d阶' % s['tier'] if s['tier'] else '') for s in selected]}")
    return selected


# 模型：GPT-6，思考强度：未知。功夫 18 沿用现有卡组，不能清卡后再把变身茄子当第二张原葵选。
def check_gold_cards(context: Any, img: Any) -> bool:
    """只核对本帧前三槽，选卡页和开始按钮由调用方确认。"""
    from select_plant.custom_select_plant import SelectPlants

    check_stop(context)
    for index, plant in enumerate(("原始向日葵", "原始向日葵", "吸金磁")):
        roi = SelectPlants.DEFAULT_SLOT_ROI[index]
        x, y, w, h = roi
        if (img is None or img.ndim != 3 or img.shape[2] < 3
                or img.shape[0] < y + h or img.shape[1] < x + w):
            raise AutoPlayError("功夫 18 未取得完整的选卡画面，请检查截图")
        score = SelectPlants._slot_score(img, _plant_templates(plant), roi, scales=[1.0])
        # 灰度匹配会同时命中本体和复制卡。避开边框、阶徽和费用，录屏中卡面饱和度约为 .62/.09/.72。
        saturation = mean_saturation(img, (x + w // 8, y + h // 4, w * 2 // 5, h // 2))
        copied = index == 1
        color_ok = saturation < .25 if copied else saturation > .35
        if not (score >= _PLANT_THRESHOLD and color_ok):
            expected = "变身茄子复制原始向日葵（灰色）" if copied else plant
            log(f"功夫 18 槽 {index + 1}「{expected}」匹配度 {score:.3f}，饱和度 {saturation:.3f}")
            raise AutoPlayError(f"功夫 18 未确认第 {index + 1} 槽「{expected}」，请检查卡组顺序")
    return True


def select_cards(context: Any, job: Dict[str, Any]) -> List[Dict[str, Any]]:
    """选卡并返回 [{plant, slot, tier}]，slot 从 1 开始。"""
    # 模型：GPT-6，思考强度：未知。固定卡只核对，不点击、补位或改阶。传送带按来卡实时定位。
    from .modes import check_given_cards

    preflight_card_selection(job)
    check_stop(context)
    gameplay = job["level"]["gameplay"]
    # 模型：GPT-6，思考强度：未知。砸罐子没有选卡页，也没有待核对的固定卡槽。
    if gameplay in ("传送带", "砸罐子"):
        return []
    locked = len(job["cards"]) if gameplay in DIRECT_PLAY else job["level"].get("locked_slots", 0)
    selected = [{"plant": card["plant"], "slot": i, "tier": None}
                for i, card in enumerate(job["cards"][:locked], 1)]
    if gameplay in DIRECT_PLAY:
        check_given_cards(context, job, locked)
        return selected

    ctl = controller_of(context)
    rec = job["battle"]["recognize"]

    # 确认在选卡界面
    img = screencap(ctl)
    if _find_text(ocr_all(context, img, [250, 0, 780, 70]), "选择你的植物") is None:
        raise AutoPlayError("卡片选择器：当前不在选卡界面（看不到「选择你的植物」）")

    if job.get("card_script"):
        return _select_cards_by_script(context, job, ctl, rec)

    # 模型：GPT-6，思考强度：未知。清空可选卡后核对前 N 槽，位置不符时不继续补位。
    _clear_cards(context, ctl, rec)
    if locked:
        check_given_cards(context, job, locked)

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

    used = {card["plant"] for card in selected}
    tried = {}
    i = locked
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
                name = _pick_any(context, ctl, rec, set(used) | named_all, i + 1 + k, tried=tried)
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
            raise AutoPlayError(f"选卡 #{i + 1}：未能选中「{plant}」，请检查本关禁卡、解锁状态和卡片识别")
        log(f"选卡 #{i + 1}：{plant}")
        tier = _set_tier(context, ctl, spec, rec)
        selected.append({"plant": plant, "slot": i + 1, "tier": tier})
        used.add(plant)
        i += 1
    # 开始战斗
    _start_battle(context, ctl, job)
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

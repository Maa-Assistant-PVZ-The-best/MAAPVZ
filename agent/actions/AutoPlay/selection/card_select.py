# -*- coding: utf-8 -*-
"""自动打关负责解析作业、设置阶数和开战。局内选卡统一交给 SelectPlants。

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
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from agent.select_plant import inner
from ..core.common import (AutoPlayError, IMAGE_DIR, box_center, check_stop, click, controller_of,
                           custom_context, crop, drag, first_int, frame_similarity, log, match,
                           mean_brightness, mean_saturation, ocr_all, ocr_text, screencap, wait_until)
from ..recall_series import RECALL_WORLD
from ..parsing.job import DEFAULT_RECOGNIZE, DIRECT_PLAY, preflight_card_selection
from ..parsing.script import Interpreter, ScriptError, collect_string_calls, parse

# 阶数图标模板（用户提供，1..5 阶；文件名 1.png..5.png 或 tier_1.png..）
_TIER_DIR = IMAGE_DIR / "AutoPlay" / "tier"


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


# 查询只收起弹窗，最终入选的卡才点阶数。沿用同一套徽章识别检查弹窗是否收起。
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
    # 脚本预扫和补位沿用整卡选取的翻页距离。
    if list(rec["card_list_roi"]) == DEFAULT_RECOGNIZE["card_list_roi"]:
        swipe = inner.DEFAULT_SWIPE
        drag(ctl, *swipe["begin"], *swipe["end"], swipe["duration"])
        return
    x, y, w, h = rec["card_list_roi"]
    cx = x + w // 2
    drag(ctl, cx, y + int(h * 0.72), cx, y + int(h * 0.18), 500)


def _scroll_list_top(context: Any, ctl: Any, rec: Dict[str, Any], times: int = 12) -> None:
    x, y, w, h = rec["card_list_roi"]
    cx = x + w // 2
    for _ in range(times):
        check_stop(context)
        drag(ctl, cx, y + int(h * 0.18), cx, y + int(h * 0.72), 300)
    time.sleep(0.4)      # 等列表惯性停稳


# 脚本预扫与选卡共用整卡搜索框，保留作业自定义范围。
def _list_roi(rec: Dict[str, Any]) -> Sequence[int]:
    roi = rec["card_list_roi"]
    return inner.GREEN_SEARCH_ROI if list(roi) == DEFAULT_RECOGNIZE["card_list_roi"] else roi


def _clear_cards(context: Any, ctl: Any, rec: Dict[str, Any]) -> None:
    img = screencap(ctl)
    d = _find_text(ocr_all(context, img, rec["no_cards_roi"]), "清空卡牌")
    if not d:
        raise AutoPlayError("找不到「清空卡牌」按钮，无法确认卡槽已清空")
    check_stop(context)
    click(ctl, *box_center(d["box"]), wait_ms=250)
    log("已清空卡牌")


def start_battle(context: Any, ctl: Any, job: Dict[str, Any], *, selection=None) -> None:
    """进入布阵或战斗。保留已核对的卡组，只通过已知的植物推荐提示。"""
    from ..battle.modes import in_battle, reject_purchase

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
            reject_purchase(context, img)
        if in_battle(context, img, job):
            return True
        # 功夫世界会推荐白萝卜。按钮随宽屏居中，不能用通用确认代替「开始游戏」。
        items = ocr_all(context, img, [img.shape[1] // 2 - 350, 200, 700, 320])
        text = "".join("".join(item["text"].split()) for item in items)
        known = ("没有选能生产阳光的植物", "不携带白萝卜植物过关会比较难")
        warning = next((s for s in known if s in text), None)
        go = next((d for d in items if "".join(d["text"].split()) == "开始游戏"), None)
        if warning and go and not any(s in text for s in ("购买", "钻石", "支付")):
            check_stop(context)
            log(f"选卡提示「{warning}」，保留卡组并开始游戏")
            click(ctl, *box_center(go["box"]), wait_ms=800)
        return False

    target = "坚不可摧布阵界面" if setup else "局内"
    if not wait_until(context, entered, timeout_ms=30000, interval_ms=400, desc=target):
        raise AutoPlayError(f"点开始战斗后未确认进入{target}，请检查作业的关卡玩法")
    log(f"已进入{target}")


def _card_int(v: Any, what: str) -> int:
    # 脚本表达式得到小数时不能悄悄截断到另一个槽位或阶数。
    if type(v) is not int and not (isinstance(v, float) and v.is_integer()):
        raise AutoPlayError(f"选卡脚本调用 {what} 需要整数，收到 {v!r}")
    return int(v)


def _select_plants(context, rec, plants, start_slot, *, backtop=False, fill=False,
                   locked=(), on_selected=None, batch_fill=False):
    """把作业的槽位与识别配置交给无尽共用的 SelectPlants，脚本查询也走此入口。"""
    from agent.select_plant.custom_select_plant import SelectionFrameError, SelectPlants

    check_stop(context)
    slots = rec["card_slots"]
    # 拖卡框只有 112 像素宽，默认使用选卡器自带的宽槽框核验。
    params = {
        "起始槽位": start_slot, "槽位上限": len(slots),
        "已选植物": list(locked), "选后回顶": backtop,
        "占位填充": fill, "核对填充": True,
        "整批核对填充": batch_fill,
        "核对roi": rec["detail_title_roi"], "禁用提示roi": rec["detail_locked_roi"],
        "槽位坐标": [box_center(roi) for roi in slots],
        "最多重试": 2, "点击后等待": 400,
    }
    for key, name in (("card_list_roi", "搜索roi"), ("card_slots", "槽位roi"), ("card_grid", "填充位置")):
        value = rec[key]
        if key != "card_list_roi":
            value = [list(point) for point in value]
        if list(value) != DEFAULT_RECOGNIZE[key]:
            params[name] = value
    try:
        placed = SelectPlants().select_inner(custom_context(context), plants, params, on_selected=on_selected)
    except SelectionFrameError as exc:
        raise AutoPlayError(str(exc)) from exc
    check_stop(context)
    return placed


# 包括未执行分支中的候选，info 都不改变当前阶数。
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
    if not _select_plants(context, rec, [plant], slot, backtop=True):
        log(f"  info：列表里没有「{plant}」→ 0")
        return 0
    ui["selected"].add(plant)
    return _read_highest_tier(context, ctl, rec, plant)


def _scan_for_plants(context: Any, ctl: Any, rec: Dict[str, Any],
                     names: List[str], ui: Dict[str, Any],
                     cache: Dict[str, int]) -> None:
    """从列表顶到底扫一遍：一次找齐所有要 info 的植物（每个只做一次界面操作）。"""
    # 首次看当前页，之后每滑一次再识别一次。
    remaining = [n for n in names if n not in cache]
    if not remaining:
        return
    _scroll_list_top(context, ctl, rec)
    prev = None
    for screen in range(inner.DEFAULT_MAX_SLIDES + 1):
        check_stop(context)
        img = screencap(ctl)
        for name in list(remaining):
            # 预扫同屏多株时保留滚动位置，仍由局内选卡器负责点卡。
            if not inner.visible_plant(img, name, _list_roi(rec)):
                continue
            if len(ui["selected"]) >= len(rec["card_slots"]):
                _clear_cards(context, ctl, rec)
                ui["selected"].clear()
            slot = len(ui["selected"]) + 1
            if not _select_plants(context, rec, [name], slot):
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
        if screen == inner.DEFAULT_MAX_SLIDES:
            break
        _scroll_list_down(ctl, rec)
        time.sleep(0.5)
    for name in remaining:
        log(f"  info：列表里没有「{name}」→ 0")
        cache[name] = 0


def _apply_slots(context: Any, ctl: Any, rec: Dict[str, Any], slots: List[Dict[str, Any]],
                 locked: int = 0) -> List[Dict[str, Any]]:
    """整组交给 SelectPlants，保留锁卡、按槽调阶和脚本中的「任意」语义。"""
    total = len(rec["card_slots"])
    selected = [{"plant": s["plant"], "slot": i, "tier": None}
                for i, s in enumerate(slots[:locked], 1)]
    if locked == total:
        return selected

    def on_selected(slot, name):
        check_stop(context)
        spec = slots[slot - 1] if slot <= len(slots) else {"plant": "任意"}
        wildcard = spec["plant"] == "任意"
        tier = spec.get("tier") or {}
        if wildcard and tier.get("op") == ">=" and tier.get("value") == 1:
            tier = {}
        level = _set_tier(context, ctl, {"plant": name, "tier": tier}, rec) if tier.get("value") else None
        # 部署按作业中的原名找槽，识别器使用的规范名只用于核验。
        entry = {"plant": name if wildcard else spec["plant"], "slot": slot, "tier": level}
        if wildcard:
            entry["any"] = True
        selected.append(entry)
        log(f"选卡 #{slot}：{'任意 → ' if wildcard and name != '任意' else ''}{name}")

    # 尾部任意槽统一按原有填充顺序选取，中间的任意槽必须保留位置。
    plants = [s["plant"] for s in slots[locked:]]
    while plants and plants[-1] == "任意":
        plants.pop()
    # 需要调阶的任意卡必须停留在各自详情页，不能连点。
    tiers = (s.get("tier") or {} for s in slots[locked + len(plants):])
    batch_fill = all(not t.get("value") or (t.get("op") == ">=" and t["value"] == 1) for t in tiers)
    ok = _select_plants(context, rec, plants, locked + 1, fill=locked + len(plants) < total,
                        locked=[s["plant"] for s in selected], on_selected=on_selected, batch_fill=batch_fill)
    if not ok or len(selected) != total:
        i = len(selected)
        plant = slots[i]["plant"] if i < len(slots) else "任意"
        raise AutoPlayError(f"选卡 #{i + 1}：未能选中「{plant}」，请检查本关禁卡、解锁状态和卡片识别")
    return selected


def _script_slots(context: Any, job: Dict[str, Any], ctl: Any,
                  rec: Dict[str, Any]) -> List[Dict[str, Any]]:
    """预识别脚本里的 info()，运行脚本并返回与普通作业同格式的选卡列表。"""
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
    # 同一槽可以被后续 pick 覆盖，执行完脚本后才检查最终卡组。
    preflight_card_selection(job, slots=slots)
    log("选卡脚本结束，最终槽位：" + str([(s["plant"], s["tier"]) for s in slots]))

    return [{"plant": s["plant"], "tier": {"op": "==", "value": s["tier"]}} for s in slots]


def on_selection_page(context, img) -> bool:
    return _find_text(ocr_all(context, img, [250, 0, 780, 70]), "选择你的植物") is not None


def deck_ready(img) -> bool:
    # 卡槽未满时「开始战斗」按钮会变暗，720p 实测亮度约 49，填满后约 98。
    return mean_brightness(img, [img.shape[1] - 209, 655, 183, 41]) >= 72


def _retained_cards(context, img, slots, total):
    """回忆连关会保留上局自选卡。只在整组位置和作业一致且无需调阶时复用。"""
    from ..battle.modes import slot_score

    if not deck_ready(img) or any(c["tier"]["value"] or c["plant"] == "任意" for c in slots):
        return None
    selected = []
    for index, card in enumerate(slots):
        check_stop(context)
        if slot_score(img, index, card["plant"]) < inner.GREEN_THRESHOLD:
            return None
        selected.append({"slot": index + 1, "plant": card["plant"], "tier": None})
    selected.extend({"slot": i + 1, "plant": "任意", "tier": None, "any": True}
                    for i in range(len(slots), total))
    return selected


def prepare_cards(context: Any, job: Dict[str, Any]) -> List[Dict[str, Any]]:
    """按作业配卡并补齐空位，保留选卡页供特殊玩法在开战前复核。"""
    # 固定卡只核对，不点击、补位或改阶。传送带按来卡实时定位。
    from ..battle.modes import check_given_cards

    preflight_card_selection(job)
    check_stop(context)
    gameplay = job["level"]["gameplay"]
    # 砸罐子没有选卡页，也没有待核对的固定卡槽。
    if gameplay in ("传送带", "砸罐子"):
        return []
    locked = len(job["cards"]) if gameplay in DIRECT_PLAY else job["level"].get("locked_slots", 0)
    if gameplay in DIRECT_PLAY:
        check_given_cards(context, job, locked)
        return [{"plant": card["plant"], "slot": i, "tier": None}
                for i, card in enumerate(job["cards"][:locked], 1)]

    ctl = controller_of(context)
    rec = job["battle"]["recognize"]

    # 确认在选卡界面
    img = screencap(ctl)
    if not on_selection_page(context, img):
        raise AutoPlayError("卡片选择器：当前不在选卡界面（看不到「选择你的植物」）")

    if job["level"]["world"] == RECALL_WORLD and not job.get("card_script"):
        retained = _retained_cards(context, img, job["cards"], len(rec["card_slots"]))
        if retained:
            log("回忆之旅卡组核对通过，沿用当前卡组")
            return retained

    # 脚本与普通作业最终使用相同的整组选卡入口。
    slots = _script_slots(context, job, ctl, rec) if job.get("card_script") else job["cards"]
    _clear_cards(context, ctl, rec)
    if locked:
        check_given_cards(context, job, locked)
    selected = _apply_slots(context, ctl, rec, slots, locked)
    log(f"选卡完成：{[s['plant'] + ('%d阶' % s['tier'] if s['tier'] else '') for s in selected]}")
    return selected


def select_cards(context: Any, job: Dict[str, Any]) -> List[Dict[str, Any]]:
    """选卡并开战，已直接进入局内的玩法只核对卡组。"""
    selected = prepare_cards(context, job)
    if job["level"]["gameplay"] not in DIRECT_PLAY:
        start_battle(context, controller_of(context), job)
    return selected

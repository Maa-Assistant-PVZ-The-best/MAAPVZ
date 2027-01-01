# -*- coding: utf-8 -*-
"""关卡选择器：世界地图识别 → 星标/OCR 定位关卡 → 选难度 → 选卡或直接进场。

2026-12-18 改版（用户要求）：
  · 在地图最左端，用 [500,70,270,220] 与 AutoPlay/world/<世界>.png 的建筑部分
    匹配，避开右侧可能遮挡建筑的活动入口。
  · 不在世界地图 → 跑已有 pipeline 回到世界地图：新建的 AutoPlay_回地图 =
    [JumpBack]定位_不在主界面 / 定位_主界面_非主界面元素 → 导航_点击星系 +
    run_and_back（把 导航_寻找星系.expected 覆盖成目标世界）→ 落在地图。
  · 选关：OCR 白色关卡号（颜色蒙版，RGB 三通道都 >= level_white_min 的像素抠成
    黑字白底再 OCR），在号码下方用星星状态模板（3/1/0 星 + 未解锁节点）定位/判态，
    再点该关的泡泡打开关卡面板。
"""

from __future__ import annotations

import re
import time
from copy import deepcopy
from functools import lru_cache
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

from agent.select_plant.plant_lib import imread_any
from ..core.common import (AutoPlayError, IMAGE_DIR, box_center, check_stop, click,
                           controller_of, crop, drag, frame_similarity, loaded_frame, log, log_exc,
                           mask_light_text, match, match_all, ocr_all, ocr_text, screencap,
                           wait_until)
from ..parsing.job import DIRECT_PLAY, GAMEPLAYS, _world_templates, job_from_param
from ..recall_series import RECALL_WORLD

# 资源模板目录（往里丢 png 即可扩展，不用改代码）
_STAR_DIR = IMAGE_DIR / "AutoPlay" / "star"
_CONFIRM_ROI = [250, 0, 780, 70]          # 选卡界面标题「选择你的植物」
_WORLD_THRESHOLD = 0.85
_STAR_THRESHOLD = 0.60


def _star_templates() -> Dict[str, str]:
    """星星状态模板：只有 3 / 1 / 0 星（用户 2026-12-18：未解锁先不管，当不存在）。"""
    out: Dict[str, str] = {}
    for key in ("3", "1", "0"):
        p = _STAR_DIR / f"{key}.png"
        if p.is_file():
            out[key] = f"AutoPlay/star/{p.name}"
    return out


def _find_text(items: List[Dict[str, Any]], needle: str) -> Optional[Dict[str, Any]]:
    n = "".join(str(needle).split())
    for d in items:
        if n and n in "".join(str(d["text"]).split()):
            return d
    return None


def _text_in(context: Any, img: Any, roi: Sequence[int], needle: str) -> bool:
    n = "".join(str(needle).split())
    for d in ocr_all(context, img, roi):
        if n and n in "".join(str(d["text"]).split()):
            return True
    return False


# ---------------------------------------------------------------------------
# 世界识别 / 地图导航
# ---------------------------------------------------------------------------
def _world_landmark(img: np.ndarray) -> Optional[np.ndarray]:
    """标准模板与截图等大，按 Maa 的 TM_CCOEFF_NORMED 逐通道去均值后归一化。"""
    if img.shape[:2] != (220, 270):
        return None
    # 「旅行手册」会伸进模板右侧约 40 像素。只比较左侧建筑，保留原模板和坐标。
    pixels = img[:, :220, :3].astype(np.float32)
    pixels -= pixels.mean(axis=(0, 1))
    return pixels / max(float(np.linalg.norm(pixels)), 1e-6)


@lru_cache(maxsize=32)
def _world_reference(template: str) -> Optional[np.ndarray]:
    try:
        return _world_landmark(imread_any(IMAGE_DIR / template))
    except OSError:
        return None


def _detect_world(context: Any, img: Any, rec: Dict[str, Any],
                  quiet: bool = False) -> Optional[str]:
    """比较地图起点的标志性建筑，返回匹配度最高的世界名或 None。"""
    landmark = _world_landmark(crop(img, rec["world_roi"]))
    best: Optional[Tuple[float, str]] = None
    for name, tpl in _world_templates().items():
        ref = _world_reference(tpl) if landmark is not None else None
        if landmark is not None and ref is not None:
            score = float(np.sum(landmark * ref))
        else:
            # 自定义搜索范围或不同尺寸的模板仍由 Maa 滑窗定位。
            hit = match(context, img, tpl, roi=rec["world_roi"], threshold=_WORLD_THRESHOLD)
            if not hit:
                continue
            score = hit["score"]
        if score >= _WORLD_THRESHOLD and (best is None or score > best[0]):
            best = (score, name)
    if best:
        if not quiet:
            log(f"世界识别：{best[1]}（模板 {best[0]:.3f}）")
        return best[1]
    return None


def _looks_like_world_map(context: Any, img: Any, rec: Optional[Dict[str, Any]] = None) -> bool:
    """看画面上有没有关卡星星（固定区域里匹配绿幕星星模板）。"""
    if rec is None:
        rec = {"star_roi": [0, 210, 1280, 390], "star_threshold": 0.8}
    return bool(_star_hits(context, img, rec))


def _scroll_map_to_start(context: Any, ctl: Any, rec: Dict[str, Any], max_tries: int = 12) -> None:
    """把世界地图向右滑回最左端（标志性建筑/第一关那一侧）。

    以「世界模板在 [500,70,270,220] 命中」为到达判据（比帧相似度更准）。
    """
    a, b = rec.get("map_swipe_back") or [[300, 400], [1100, 400]]
    prev = None
    for i in range(max_tries):
        check_stop(context)
        cur = screencap(ctl)
        if _detect_world(context, cur, rec, quiet=True) is not None:
            if i:
                log(f"地图已滑到最左端（{i} 次）")
            return
        if prev is not None and frame_similarity(prev, cur) > 0.995:
            # 连续两帧几乎不变：可能已到顶（没有该世界模板时只能靠这个）
            log(f"地图滑不动了（{i} 次）")
            return
        drag(ctl, int(a[0]), int(a[1]), int(b[0]), int(b[1]), 400)
        time.sleep(0.6)
        prev = cur


def _run_to_world(context: Any, world: str) -> None:
    """用已有 pipeline 跳到目标世界地图（新建入口 AutoPlay_回地图）。"""
    log(f"不在世界地图/世界不对 → 跑 pipeline 跳到「{world}」")
    try:
        # custom_action_param 会整段替换，保留管线中的严格模式和各步后继。
        node = context.get_node_data("AutoPlay_导航到世界")
        params = deepcopy(node["action"]["param"]["custom_action_param"])
        params["pipe_over"]["导航_寻找星系"]["expected"] = [world]
        override = {"AutoPlay_导航到世界": {"custom_action_param": params}}
        detail = context.run_task("AutoPlay_回地图", override)
    except Exception as e:
        raise AutoPlayError(f"导航到「{world}」时发生异常：{e}") from e
    if detail is None or not detail.status.succeeded:
        raise AutoPlayError(f"导航到「{world}」失败或已取消")
    time.sleep(0.8)


def ensure_world_map(context: Any, ctl: Any, world: str, rec: Dict[str, Any]) -> None:
    """确保停在世界地图、且世界识别结果 == world。"""
    if world not in _world_templates():
        raise AutoPlayError(
            f"没有「{world}」的世界识别模板（把地图最左端 [500,70,270,220] 裁成 "
            f"assets/resource/image/AutoPlay/world/{world}.png）")

    img = loaded_frame(context)
    # 所有关卡坐标按 Maa 缩放后的横屏画面标定。
    if img.shape[:2] != (720, 1280):
        raise AutoPlayError("世界地图定位需要 1280×720 横屏截图")
    detected = _detect_world(context, img, rec)
    if detected is None and _looks_like_world_map(context, img, rec):
        # 在地图上但被滚动了：先滑回最左端再识别
        _scroll_map_to_start(context, ctl, rec)
        detected = _detect_world(context, screencap(ctl), rec)

    if detected == world:
        log(f"已在目标世界地图：{world}")
        return

    if detected is not None:
        log(f"当前在世界地图「{detected}」，需要去「{world}」")
    _run_to_world(context, world)

    # 落图后确认（地图可能开在进度处，先滑到最左端）
    detected = _detect_world(context, loaded_frame(context), rec)
    if detected is None:
        _scroll_map_to_start(context, ctl, rec)
        detected = _detect_world(context, screencap(ctl), rec)
    if detected is None:
        raise AutoPlayError(f"导航到「{world}」后未识别到地图起点，请检查地图是否加载完成或被遮挡")
    if detected != world:
        raise AutoPlayError(f"跑到地图后世界识别不对：期望「{world}」，实际「{detected}」")
    log(f"已在目标世界地图：{world}")


# ---------------------------------------------------------------------------
# 关卡定位：星星模板（固定区域）→ 星星上方 OCR 关号 → 左到右连续序列纠错
# ---------------------------------------------------------------------------
def _star_hits(context: Any, img: Any, rec: Dict[str, Any]) -> List[Dict[str, Any]]:
    """在固定区域（默认 [0,210,1280,390]）里模板匹配 3/1/0 星（绿幕、method 5、阈值 0.8）。

    返回 [{state, box, score}]，按位置去重（同一颗星取最高分）。
    """
    roi = rec.get("star_roi") or [0, 210, 1280, 390]
    threshold = float(rec.get("star_threshold") or 0.8)
    hits: List[Dict[str, Any]] = []
    for key in ("3", "1", "0"):
        tpl = _star_templates().get(key)
        if not tpl:
            continue
        for h in match_all(context, img, tpl, roi=roi, threshold=threshold,
                           green_mask=True, method=5):
            hits.append({"state": key, "box": h["box"], "score": h["score"]})
    hits.sort(key=lambda h: -h["score"])
    kept: List[Dict[str, Any]] = []
    for h in hits:
        x, y, w, hh = h["box"]
        cx, cy = x + w // 2, y + hh // 2
        if any(abs(cx - (k["box"][0] + k["box"][2] // 2)) < 30
               and abs(cy - (k["box"][1] + k["box"][3] // 2)) < 20 for k in kept):
            continue
        kept.append(h)
    return kept


def _number_above(context: Any, img: Any, star_box: Sequence[int],
                  rec: Dict[str, Any]) -> Tuple[Optional[int], Optional[Tuple[int, int, int, int]]]:
    """OCR 星星上方（半球顶上的关卡号）。框要窄：宽框会把周围特效一起读进去读错。"""
    sx, sy, sw, sh = [int(v) for v in star_box]
    cx = sx + sw // 2
    x0 = max(0, cx - 24)
    y0 = max(0, sy - 80)
    x1 = min(img.shape[1], cx + 24)
    y1 = min(img.shape[0], sy - 20)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None, None
    roi = [x0, y0, x1 - x0, y1 - y0]
    masked = mask_light_text(img, roi, int(rec["level_white_min"]))
    for src in (masked, crop(img, roi).copy()):
        items = ocr_all(context, src, [0, 0, src.shape[1], src.shape[0]])
        for d in items:
            text = re.sub(r"\s+", "", str(d["text"]))
            if not re.fullmatch(r"\d{1,3}", text):
                continue
            n = int(text)
            if not (1 <= n <= 200):
                continue
            bx, by, bw, bh = d["box"]
            if bh < 12 or bw > 60:
                continue
            return n, (bx + x0, by + y0, bw, bh)
    return None, None


def _correct_sequence(nums: List[Optional[int]]) -> List[Optional[int]]:
    """仅用两侧实读关号纠正孤立误读，如 [6, 1, 8] → [6, 7, 8]。"""
    corrected = nums.copy()
    for i in range(1, len(nums) - 1):
        left, right = nums[i - 1], nums[i + 1]
        if left is not None and right == left + 2:
            corrected[i] = left + 1
    # 漏掉星标时允许关号跳跃。重复或倒序说明定位仍有歧义，放弃这一帧。
    known = [n for n in corrected if n is not None]
    if any(a >= b for a, b in zip(known, known[1:])):
        return [None] * len(nums)
    return corrected


def _dome_state(img: Any, num_box: Optional[Sequence[int]], star_hit: Dict[str, Any]) -> str:
    """关卡半球（泡泡）颜色：gray 未解锁 / green 已解锁0星 / blue 已通关。

    取「关号底边 ↔ 星星顶边」之间 25%~85% 的中间带（避开数字和星星）；
    关号没读出来时用星星顶上方固定的 band。低饱和 → 灰；G 明显高于 B → 绿；其余 → 蓝。
    """
    sx, sy0, sw, sh = [int(v) for v in star_hit["box"]]
    cx = sx + sw // 2
    sy = sy0
    y0, y1 = sy - 44, sy - 14
    if num_box is not None:
        ny = int(num_box[1]) + int(num_box[3])
        if sy - ny >= 8:
            y0 = ny + int((sy - ny) * 0.25)
            y1 = max(ny + int((sy - ny) * 0.85), y0 + 10)
    sub = crop(img, [cx - 16, y0, 32, max(10, y1 - y0)]).astype(np.float32)
    r = float(sub[..., 2].mean())
    g = float(sub[..., 1].mean())
    b = float(sub[..., 0].mean())
    sat = max(r, g, b) - min(r, g, b)
    if sat < 35.0:
        return "gray"
    if g > b + 30.0:
        return "green"
    return "blue"


def _open_level(context: Any, ctl: Any, hit: Dict[str, Any], num_box: Optional[Sequence[int]],
                rec: Dict[str, Any]) -> None:
    """点关卡泡泡（星星上方约 22px）打开关卡面板；失败再点泡泡上沿。"""
    x, y, w, h = [int(v) for v in hit["box"]]
    bx, by = x + w // 2, y - 22
    log(f"点关卡泡泡 ({bx},{by})")
    click(ctl, bx, by, wait_ms=900)
    if wait_until(context, lambda im: _text_in(context, im, rec["level_panel_roi"], "开始战斗"),
                  timeout_ms=2500, interval_ms=250, desc="关卡面板"):
        return
    by2 = max(0, y - 40)
    log(f"面板没出来，改点泡泡上沿 ({bx},{by2})")
    click(ctl, bx, by2, wait_ms=900)
    if wait_until(context, lambda im: _text_in(context, im, rec["level_panel_roi"], "开始战斗"),
                  timeout_ms=2500, interval_ms=250, desc="关卡面板"):
        return
    raise AutoPlayError("点了关卡但没打开关卡面板")


def _scan_level(context: Any, ctl: Any, lv: int, rec: Dict[str, Any], img: Any) -> Optional[str]:
    """在当前画面里找目标关；找到就点开并返回星星状态，否则返回 None。"""
    stars = _star_hits(context, img, rec)
    if not stars:
        log("当前画面没匹配到星星")
    nodes = []
    for hit in stars:
        n, num_box = _number_above(context, img, hit["box"], rec)
        nodes.append({"x": hit["box"][0] + hit["box"][2] // 2, "raw": n,
                      "num_box": num_box, "hit": hit})
    nodes.sort(key=lambda nd: nd["x"])
    corrected = _correct_sequence([nd["raw"] for nd in nodes])
    if nodes:
        log("关卡节点（左→右，原始→纠正）：" +
            ", ".join(f"{nd['raw']}→{c}" for nd, c in zip(nodes, corrected)))
    for nd, c in zip(nodes, corrected):
        if c != lv:
            continue
        hit = nd["hit"]
        dome = _dome_state(img, nd["num_box"], hit)
        if dome == "gray":
            log(f"关卡 {lv} 半球是灰色 → 未解锁，当不存在跳过")
            continue
        log(f"找到关卡 {lv}（{hit['state']} 星，半球 {dome}）")
        _open_level(context, ctl, hit, nd["num_box"], rec)
        return hit["state"]
    return None


def _find_level(context: Any, ctl: Any, lv: int, rec: Dict[str, Any]) -> str:
    """星星模板定位 → 星星上方 OCR 关号 → 左到右连续序列纠错 → 打开目标关。"""
    forward = rec.get("map_swipe") or [[1000, 400], [250, 400]]
    backward = rec.get("map_swipe_back") or [[300, 400], [1100, 400]]
    max_scrolls = int(rec.get("map_max_scrolls") or 20)
    # 先往前扫，扫不动再原路往回扫一遍，滑过头漏掉的关也能找回来。
    for swipe, desc in ((forward, "前进"), (backward, "回扫")):
        for attempt in range(max_scrolls + 1):
            check_stop(context)
            img = screencap(ctl)
            state = _scan_level(context, ctl, lv, rec, img)
            if state is not None:
                return state
            prev = img
            drag(ctl, int(swipe[0][0]), int(swipe[0][1]), int(swipe[1][0]), int(swipe[1][1]), 400)
            time.sleep(0.8)
            cur = screencap(ctl)
            if frame_similarity(prev, cur) > 0.985:
                log(f"地图{desc}滑不动了（到底了）")
                break
    raise AutoPlayError(f"地图上找不到第 {lv} 关（可能未解锁或滚过了头）")


# 开战前对照地图选出的关号，不能在明显错关时继续。
def _choose_mode_and_start(context: Any, ctl: Any, mode: str, rec: Dict[str, Any], lv: int, *,
                           allow_single_mode: bool = False) -> None:
    # 等关卡面板出现
    ok = wait_until(
        context,
        lambda img: _find_text(ocr_all(context, img, rec["level_panel_roi"]), "开始战斗") is not None,
        timeout_ms=8000, interval_ms=300, desc="关卡面板（开始战斗）")
    if not ok:
        raise AutoPlayError("点了关卡后没有出现关卡面板（找不到「开始战斗」）")

    img = screencap(ctl)
    items = ocr_all(context, img, rec["level_panel_roi"])
    for item in items:
        if item["box"][1] > 145 or item["score"] < 0.85:
            continue
        title = re.search(r"第([0-9]+)[天关]", "".join(item["text"].split()))
        if title and int(title[1]) != lv:
            raise AutoPlayError(f"目标为第{lv}关，实际打开了第{title[1]}关，已停止")
    difficulty = _find_text(items, mode)
    if difficulty:
        check_stop(context)
        click(ctl, *box_center(difficulty["box"]), wait_ms=500)
        img = screencap(ctl)
        items = ocr_all(context, img, rec["level_panel_roi"])
    elif allow_single_mode and mode == "简单" and not _find_text(items, "困难"):
        # 只有声明支持单难度的内置作业才接受原版关卡面板的独立开始按钮。
        items = ocr_all(context, img, [550, 526, 180, 53])
    else:
        raise AutoPlayError(f"关卡面板上没有读到难度「{mode}」，无法确认难度，任务结束")
    d = _find_text(items, "开始战斗")
    if not d:
        raise AutoPlayError("关卡面板上找不到「开始战斗」")
    check_stop(context)
    click(ctl, *box_center(d["box"]), wait_ms=800)


def open_level(context: Any, job: Dict[str, Any], *, allow_single_mode: bool = False) -> None:
    """从主界面或地图打开指定关卡，进场画面由对应玩法核验。"""
    level = job["level"]
    world, lv, mode = level["world"], int(level["level"]), level["mode"]
    ctl = controller_of(context)
    rec = job["battle"]["recognize"]

    log(f"关卡选择：{world} 第{lv}关 {mode}（{level['gameplay']}）")
    ensure_world_map(context, ctl, world, rec)
    state = _find_level(context, ctl, lv, rec)
    # 0 星 = 简单都没过 → 困难未解锁（1 星才会解锁困难）
    if mode == "困难" and state == "0":
        raise AutoPlayError(f"关卡 {lv} 是 0 星（简单未通过），困难未解锁")
    _choose_mode_and_start(context, ctl, mode, rec, lv, allow_single_mode=allow_single_mode)


def select_level(context: Any, job: Dict[str, Any]) -> None:
    level = job["level"]
    gameplay = level.get("gameplay")
    if gameplay not in GAMEPLAYS:
        raise AutoPlayError(f"请先选择有效的关卡玩法，当前为「{gameplay or '未填写'}」")
    if level["world"] == RECALL_WORLD:
        from .memory import open_memory

        entry = open_memory(context, job)
        if entry != ("battle" if gameplay in DIRECT_PLAY else "selection"):
            raise AutoPlayError(f"回忆之旅第{level['level']}天与作业玩法「{gameplay}」不符")
        return
    open_level(context, job)
    _wait_entry(context, job)


# 埃及第 8 关先显示通关条件，须与胜利结算的继续区分。
def _wait_entry(context, job):
    from ..battle.modes import dismiss_objective, in_battle

    gameplay = job["level"]["gameplay"]
    direct = gameplay in DIRECT_PLAY
    target = gameplay + "进场" if direct else "选卡界面"

    def ready(img):
        if dismiss_objective(context, img):
            return False
        if direct:
            return in_battle(context, img, job)
        return _text_in(context, img, _CONFIRM_ROI, "选择你的植物")

    if not wait_until(context, ready, 30000, interval_ms=350, desc=target):
        raise AutoPlayError(f"未确认{target}，请检查作业的关卡玩法")
    log(f"关卡选择完成：{target}")


@AgentServer.custom_action("AutoPlaySelectLevel")
class AutoPlaySelectLevel(CustomAction):
    """调试用：单独跑关卡选择器（参数同管理器，{"job": "..."}）。"""

    def run(self, context, argv):
        try:
            job = job_from_param(argv)
            select_level(context, job)
            return True
        except Exception as e:
            log_exc("AutoPlaySelectLevel", e)
            return False

# -*- coding: utf-8 -*-
"""作业集运行时 —— 与 MaaFramework 的胶水层（CustomAction 注册）。

注册的动作
----------
JobSetLoad        载入作业集、初始化关卡计数器，把「当前阵容」暴露给后续节点。
                  挂在空壳节点「无尽挑战_加载作业集代码」上。
JobSetStage       纯计数器阶段确认：取关卡 -> boss 对齐 -> 必要时换阵容重开。
                  挂在「无尽挑战_确认自己当前阶段」。
JobSetAutoCount   按识别结果校准关卡，回到新一轮时清理上一轮状态。
JobSetPlan        过关计数、局外选表和阵容预判。
JobSetRestartTick 记录进关事件，达到重开阈值后切表。
JobSetFight       循环圈数计数和收尾跳转，兼容旧调度入口。
                  保存时 compile.py 编译动作，准备阶段由 _apply_table 注入。

⚠️ 曾经还有 7 个动作，因三链重构 / pipe 化后不再需要而删除：
   JobSetLevel / JobSetSlot / JobSetReset / JobSetFightPlan / JobSetRollback
   / JobSetStageChanged —— 逻辑已并入上面几个。
   JobSetEndRestart —— 已 pipe 化（next + [Anchor]下一个动作），见 03-1-01。
   2026-10-09 再删 3 个从未接线的：JobSetTick（计数已并入 JobSetPlan）、
   JobSetStatus（状态行由 _set_focus 实现）、JobSetInfo（调试查询）。

   ★ 教训：**能用 pipe 表达的，不要写 custom**。
     run_task 是同步的，看着像必须用代码；但 pipe 的 next + [Anchor]
     同样能表达「跑完子流程再继续」，而且可读性好得多。

与 pipeline 的对接方式：本模块**不修改任何 pipeline JSON**，
需要的信息通过 CustomAction 的返回值 / 日志传递；
需要「覆盖」的节点由 pipeline 侧用 JobSetLoad 输出的 param 驱动。
"""

from __future__ import annotations

from copy import copy
import json
import re
import sys
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from maa.agent.agent_server import AgentServer
from maa.context import Context
from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition

from .engine import JobSet, JobSetError, load_jobset, RESOURCE_DIR
from .dsl import split_dsl_pieces
from . import reserved as _reserved
from .level_tracker import DEFAULT_MAX_LEVEL, LevelTracker, from_params
from .level_tracker import BOSS_SNAP as _BOSS_SNAP
from .compile import (
    COMPILED_V,
    NODE_ENTER_GAME, NODE_ENTER_GAME_BOSS,
    NODE_END_CHAIN, NODE_END_CHAIN_BOSS as NODE_BOSS_END_CHAIN,
    NODE_END_RESTART, NODE_ONCE_ENTRY, NODE_ONCE_ENTRY_BOSS,
    NODE_RESTART_TICK_BOSS as NODE_BOSS_TICK, route_restart,
    NODE_LOOP_CHAIN, NODE_LOOP_CHAIN_BOSS, NODE_LOOP_ENTRY, NODE_LOOP_ENTRY_BOSS,
)

# ★ 主界面「第X关」= 本局要打的那一关（2026-10-29 用户实跑确认）
#
#   ⚠️ 别再加 +1：曾（同日）误以为主界面显示的是「已通过的那一关」而加了偏移，
#      实跑日志直接打脸 ——
#        `✅ 用户确认：识别到「第111关」时，游戏里确实是 111 关`
#      加偏移后计数器反而多 1（按 112 记账）。已回退。
#   真实出现过的「计数器落后 1 格（bot 说 107、实际 108）」另有原因，
#   用户观测：自动计数只在**第 2 关**才打出关卡数，且打的是上一关的数字 ——
#   即**触发时机 / 取帧偏晚**，不是换算口径问题。待查：把校准挪到
#   「过关后、选卡前」并在报数时打印识别耗时/帧时间。

# ---------------------------------------------------------------------------
# 进程级单例状态
#
# MAA 的 CustomAction 是每次执行新实例化的，所以状态必须放在模块级。
# 生命周期与 Agent 进程一致；每次「重新开始任务」由 JobSetLoad(重置) / task 变化重置。
# ---------------------------------------------------------------------------

_STATE: Dict[str, Any] = {
    "jobset": None,        # JobSet
    "tracker": None,       # _ensure_tracker 在首次访问时创建实例
    "table_index": None,   # 当前活动表序号（换阵容时变化）
    "error": None,
    # ★ 本次任务里 JobSetStage 是否已经跑过第一次。
    #   首次进入阶段确认时重置表指针，避免沿用上一次任务的表。
    "stage_seen": False,
}


def _log(msg: str) -> None:
    print(f"[JobSet] {msg}", file=sys.stderr, flush=True)


def _override_pipeline(context: Context, patch: Dict[str, Any]) -> None:
    """Maa 拒绝覆盖时也可能只返回 False。和异常一样交给调用方处理。"""
    if context.override_pipeline(patch) is False:
        raise RuntimeError(f"Maa 拒绝覆盖节点：{'、'.join(patch)}")


def _log_once(key: str, msg: str) -> None:
    """同一个 key 只打一次（避免每关/每次选表都刷同一句）。

    ★ 去重集合挂在 `_STATE["log_once"]`，JobSetLoad（新任务）时清空。
    """
    seen = _STATE.get("log_once")
    if not isinstance(seen, set):
        seen = set()
        _STATE["log_once"] = seen
    if key in seen:
        return
    seen.add(key)
    _log(msg)


def _sig_text(sig: Any) -> str:
    """阵容签名 -> 短文本（日志用，别把 8 个植物名全倒进一行）。"""
    if not isinstance(sig, tuple) or len(sig) < 2:
        return str(sig)
    if sig[0] == "deck":
        return f"编队{sig[1]}"
    plants = list(sig[1] or ())
    head = "、".join(plants[:3])
    return f"选卡{len(plants)}株[{head}{'…' if len(plants) > 3 else ''}]"


def _reco_digest(argv: Any) -> str:
    """把一次识别详情压成一行摘要（命中框 / OCR 候选文本），日志用。

    ★ 用户要看的是「识别过程」，而不是只有结论：这条给出「这一帧识别
      命中了哪个框、OCR 候选文本有哪些」，自定义动作里凡是能用上
      argv.reco_detail 的地方都应该打一条。
    """
    reco = getattr(argv, "reco_detail", None)
    if reco is None:
        return "（本节点没有识别详情）"
    parts: List[str] = []
    box = getattr(reco, "box", None)
    if box:
        try:
            parts.append("命中框=(" + ",".join(str(int(v)) for v in box) + ")")
        except Exception:
            parts.append(f"命中框={box}")
    texts = _reco_all_texts(reco)
    if texts:
        parts.append("OCR候选=" + str(texts[:6]))
    if not parts:
        parts.append("（识别详情为空）")
    return " ".join(parts)


def _check_world(js: JobSet, cur_world: str) -> str:
    """适配世界校验：作业集标注的 world/sub_worlds vs GUI 选项「选择世界」当前值。

    返回提示文案（"" = 无提示）。只告警不拦停 ——
    由 JobSetPlan 首跑时打印日志，任务照常运行。
    「当前世界」由 task/endless_ref 的 16 个世界 case 各自 override 注入到
    JobSetPlan 双节点（无尽局内_过关_正赛/训练）的 custom_action_param。
    ★ 不走 JobSetLoad 的 param：起始关卡 option 也写那个字段，GUI 的
      option 会合是「同节点同字段整体替换」，两个 option 写同一字段必丢一个
      （2026-10-22 起始关卡丢失事故）。
    """
    if not js.world:
        return "ℹ️ 该作业集未标注适配世界（用最新版编辑器重新保存可开启校验）"
    if not cur_world:
        return ""                       # 没接到 GUI 世界值（option 未注入）-> 不比
    if cur_world == js.world:
        return f"🌍 世界校验通过：{cur_world}"
    if cur_world in js.sub_worlds:
        return f"🌍 世界校验通过：{cur_world}（副世界）"
    sub = f"（副：{'、'.join(js.sub_worlds)}）" if js.sub_worlds else ""
    return (f"⚠️ 作业集适配世界「{js.world}」{sub}与当前选择世界「{cur_world}」不一致，"
            "可以继续运行，但请自行鉴别")


def _parse_param(raw: Any) -> Dict[str, Any]:
    """宽松解析 custom_action_param（可能是 dict / JSON 串 / 空）。"""
    if raw is None or raw == "":
        return {}
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return {}
        try:
            data = json.loads(s)
            if isinstance(data, str):       # 部分调用方对参数又做了一次 JSON 编码
                data = json.loads(data)
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            _log(f"参数不是合法 JSON，已忽略：{raw!r}")
            return {}
    return {}


def _prewarm_for_level(context: Context, js: JobSet, lv: int) -> bool:
    """按预计关卡完整预热。保留预期阵容供阶段校正使用，进关前不锁表。"""
    lv = max(1, lv)
    is_boss = lv % _BOSS_SNAP == 0
    table = _pick_table(js, lv, is_boss)
    _log(f"预热：关卡={lv} -> 预计表{table.index + 1}（关卡 {table.from_level} 起）")
    if not JobSetStage._apply_table(context, js, table, is_boss, prewarm=True):
        return False

    # 同一任务内重置到第 1 关后，立即刷新上一轮留在界面上的关卡号。
    lv_msg = _focus_level_line(lv)
    _set_focus(context, NODE_PLAN_NORMAL, lv_msg)
    _set_focus(context, NODE_PLAN_TRAINING, lv_msg)
    return True


def _ensure_tracker(param: Dict[str, Any]) -> LevelTracker:
    """取得/初始化本进程的计数器。"""
    tr = _STATE.get("tracker")
    if tr is None:
        tr = from_params(param)
        _STATE["tracker"] = tr
        _log("计数器已初始化")
    return tr


def _inject_fight(context: Context, table, *, reselect_side: Optional[bool] = None) -> bool:
    """★ v3：把本表的种植链**提前**灌进 pipeline（准备阶段调用）。

    布局（compile.py build_fight_override 产物）：
      · 单次链默认直灌「能量豆识别」节点。重开换表的两端先计数再走独立单次链；
      · 自由链先计数，再在各自的「组合动作_循环」执行整个计划；
      · 循环链 -> 普通/boss 各自独立节点（组合动作_循环 / _boss）；
      · 两个变体一次全灌，节点不相交 -> 局内僵王头识别只负责**选路**，
        发现 boss 不再需要重灌（补救重灌随 v3 布局自然消失）。

    表级注入：同表连关不重复灌（跟着 _apply_table 的换表时机走）。
    附带把补给 next 一并应用（原来由 JobSetFight 每关做）。
    """
    compiled = table.raw.get("compiled")
    if not isinstance(compiled, dict) or compiled.get("v") != COMPILED_V:
        _log(f"❌ 作业集 compiled 块缺失或版本过旧（需要 v{COMPILED_V}），请在编辑器重新保存")
        return False
    merged: Dict[str, Any] = {}
    for variant, entry in (("normal", NODE_ENTER_GAME), ("boss", NODE_ENTER_GAME_BOSS)):
        ov = compiled.get(variant)
        if not isinstance(ov, dict) or not isinstance(ov.get(entry), dict) or not ov[entry]:
            _log(f"❌ 表{table.index + 1} 的 {variant} 编译结果缺少入口「{entry}」，请重新保存作业集")
            return False
        try:
            merged.update(route_restart(table, variant == "boss", ov))
        except ValueError as exc:
            _log(f"表{table.index + 1} 的 {variant} 编译结果无效：{exc}")
            return False
    # ★★ 2026-12-07：「收尾重开」是**双变体共用同一个节点**，而合并是 upsert
    #   （boss 在后会顶掉 normal）。若直接透传，就会出现
    #   「普通关要重开、boss 不重开」时把普通关那份顶成 disabled（或反过来）。
    #   求并集：**任一变体需要打开就打开** —— 另一侧的收尾链 next 里根本不会挂它
    #   （只有 `end_after_action=restart` 时才挂），所以开着不会被误跑。
    if NODE_END_RESTART in merged:
        _rr = [
            bool(((compiled.get(v) or {}).get(NODE_END_RESTART) or {}).get("enabled"))
            for v in ("normal", "boss")
        ]
        merged[NODE_END_RESTART] = {"enabled": any(_rr)}
    if reselect_side is not None:
        # 此时仍在旧阵容的局内。借用收尾重开的原有回跳路径，先退出并按新表选卡。
        # 只替换本次进局的下一站，不修改缓存的编译块。再次进局时恢复真实单次链。
        once = NODE_ONCE_ENTRY_BOSS if reselect_side else NODE_ONCE_ENTRY
        if once not in merged:
            _log("换阵缺少独立单次链，请重新保存作业集")
            return False
        merged[once] = {"action": "DoNothing", "next": [NODE_END_RESTART]}
        merged[NODE_END_RESTART] = {"enabled": True}
    # timeout 按字段合并。只在首次改写时记原值，切回非等待模式时还原，
    # 否则上一表的 0ms 或超长等待会被继承。普通关、Boss 独立处理。
    original_timeouts = _STATE.setdefault("end_timeouts", {})
    for end in (NODE_END_CHAIN, NODE_BOSS_END_CHAIN, NODE_LOOP_CHAIN, NODE_LOOP_CHAIN_BOSS):
        if end not in merged:
            continue
        if "timeout" in merged[end] and end not in original_timeouts:
            probe = getattr(context, "get_node_data", None)
            original = (probe(end) or {}) if callable(probe) else {}
            original_timeouts[end] = original.get("timeout", 20000)
        elif "timeout" not in merged[end] and end in original_timeouts:
            merged[end] = {**merged[end], "timeout": original_timeouts[end]}
    try:
        _override_pipeline(context, merged)
        # 自由链被结算守卫打断时会临时撤下重开候选。同表下一关不重新灌表，
        # 在进局计数处只恢复本侧的 next，不重复覆盖其余配置。
        _STATE["block_restarts"] = {
            node: merged[node]["next"]
            for node in (NODE_LOOP_CHAIN, NODE_LOOP_CHAIN_BOSS)
            if node in merged and NODE_END_RESTART in merged[node].get("next", [])
        }
        _has_gate = NODE_LOOP_ENTRY_BOSS in merged
        _log(f"已灌注种植链（表{table.index + 1}，{len(merged)} 节点，普通+boss 双变体"
             f"{'；含 boss 圈数闸门' if _has_gate else '；**没有** boss 圈数闸门'}）")
        # ★ 2026-12-06：把两条收尾链**各自的步数**打出来 —— 用户实机怀疑
        #   「boss 收尾链没加载」，其实要能一眼看出加载了几步（0 步 = 没配/没存）。
        def _describe(loop: str, end: str) -> str:
            param = (merged.get(loop) or {}).get("custom_action_param")
            if isinstance(param, dict) and "chain_blocks" in param:
                plan = param["chain_blocks"]
                return f"自由链 {len(plan['blocks'])} 块，收尾 {plan['end']['type']}"
            if end not in merged:
                return "未配收尾链"
            n = len(split_dsl_pieces(merged[end].get("custom_action_param"), actions_only=True))
            return f"收尾链 {n} 步"

        _log(f"普通关 {_describe(NODE_LOOP_CHAIN, NODE_END_CHAIN)}；"
             f"boss 关 {_describe(NODE_LOOP_CHAIN_BOSS, NODE_BOSS_END_CHAIN)}")
        # ★ 2026-12-07：把「收尾超时后动作=重开」那个按钮的开关状态**打出来**——
        #   用户实报的「跑完收尾链就干等 20 秒」正是它一直是关的；
        #   以后一眼能看出是不是又没开。（关 = 框架把该候选整个跳过，不会去识别。）
        _rr_n = bool(((compiled.get("normal") or {}).get(NODE_END_RESTART) or {}).get("enabled"))
        _rr_b = bool(((compiled.get("boss") or {}).get(NODE_END_RESTART) or {}).get("enabled"))
        _log(f"收尾重开按钮：{'已启用' if (merged.get(NODE_END_RESTART) or {}).get('enabled') else '未启用'}"
             f"（普通关 {'开' if _rr_n else '关'} / boss {'开' if _rr_b else '关'}）")
        # ★ 2026-12-07：**旧编译块**（这版修复之前保存的作业集）里 boss 变体
        #   **根本没有这一项** —— 编译块是存在作业集 JSON 里的，不重存就永远拿不到
        #   新的开关。这里明确吼一句，别让用户以为「改了没生效」。
        if NODE_BOSS_END_CHAIN in merged and NODE_END_RESTART not in (compiled.get("boss") or {}):
            _log("⚠️ 作业集的 boss 编译块里没有「收尾重开」开关（旧版保存的）—— "
                 "请用编辑器把这个作业集**重新保存一次**，"
                 "否则 boss 收尾链尾仍然无处可去（跑完干等 20s）")
    except Exception as e:
        _log(f"灌注种植链失败（{type(e).__name__}: {e}）")
        return False
    return JobSetFight._apply_supply(context, table)


_LEVEL_TEXT_RE = re.compile(r"第\s*(\d+)\s*关")
_LEVEL_PARTIAL_RE = re.compile(r"(?:第\s*)?(\d+)(?:\s*关)?")


def _parse_level_text(text: str) -> Optional[int]:
    """从「第87关」之类的关卡文本里解析关卡号；解析不出返回 None。"""
    if not text:
        return None
    text = str(text).strip()
    m = _LEVEL_TEXT_RE.search(text) or _LEVEL_PARTIAL_RE.fullmatch(text)
    if not m:
        return None
    try:
        lv = int(m.group(1))
    except ValueError:
        return None
    return lv if 1 <= lv <= DEFAULT_MAX_LEVEL else None


def _level_candidate(texts: List[str]) -> Tuple[str, Optional[int]]:
    """先看完整「第 X 关」，同类候选保持 OCR 顺序。失败时保留首条日志。"""
    for text in sorted(texts, key=lambda s: not _LEVEL_TEXT_RE.search(s)):
        lv = _parse_level_text(text)
        if lv is not None:
            return text, lv
    return (texts[0] if texts else ""), None


def _reco_text(argv: Any) -> Optional[str]:
    """从 custom action 的 argv 里取本次识别的 OCR 文本（best > filtered > all）。

    ★ 节点本身是 OCR 识别（expected=["第"]），命中后 MAA 会把识别详情
      一起传给 action（reco_detail）—— 不用自己再截图识别一次。
    """
    reco = getattr(argv, "reco_detail", None)
    if reco is None:
        return None
    cands = []
    best = getattr(reco, "best_result", None)
    if best is not None:
        cands.append(best)
    cands.extend(getattr(reco, "filtered_results", None) or [])
    cands.extend(getattr(reco, "all_results", None) or [])
    for r in cands:
        t = getattr(r, "text", None)
        if t:
            return str(t)
    return None


def _reco_all_texts(reco: Any) -> List[str]:
    """把一次 OCR 识别详情里的**全部**候选文本按 best > filtered > all 顺序去重拿出。

    ★ 2026-10-22 实锤：关卡号的数字偶发被 OCR 成字母（日志里出现过
      「第NUM}关」）——best 烂了不代表 filtered/all 里没有带数字的候选，
      全扫一遍再判死刑。
    """
    texts: List[str] = []
    if reco is None:
        return texts
    cands = []
    best = getattr(reco, "best_result", None)
    if best is not None:
        cands.append(best)
    cands.extend(getattr(reco, "filtered_results", None) or [])
    cands.extend(getattr(reco, "all_results", None) or [])
    for r in cands:
        t = getattr(r, "text", None)
        if t and str(t) not in texts:
            texts.append(str(t))
    return texts


# ---------------------------------------------------------------------------
# 切换编队（用编队代替选卡）
#
# 需求（用户原话）：
#   「换阵使用换编队的话就不需要选卡逻辑了」
#   「需要重开的，也需要确认自己在选卡界面」
#   「如果用户选择了切换编队，则强制输入 1-6 的数字，
#     并将『无尽挑战_识别开始战斗_清空卡牌』的 next 改成『无尽挑战_切换编队』」
#   「将『无尽_切换编队序号』的 expected 改成用户输入的数字，写入作业集
#     并让作业集的 custom 读取覆盖」
#
# pipe 里的链路（02_endless_plant_choose_ref.json）：
#   无尽挑战_识别开始战斗_清空卡牌   (OCR 识别到「清空卡牌」-> Click)
#        └─ next: ["无尽挑战_选取植物"]              <- 默认走选卡
#   无尽挑战_切换编队                (OCR 识别到「配队」-> Click)
#        └─ next: ["无尽_过滤编队颜色"]
#   无尽_过滤编队颜色                (ColorMatch 找蓝色 -> DoNothing)
#        └─ next: ["无尽_确认在编队界面"]
#   无尽_确认在编队界面              (OCR「植物编队」)
#        └─ next: ["无尽_选择编队"]
#   无尽_选择编队                    (Custom: SelectPlants 编队选择模式)
#        └─ next: ["无尽挑战_选取植物_开始战斗"]     <- 跳过选卡，直接开战
#
# 所以运行时要改的只有两个字段：
#   1) 「清空卡牌」的 next  -> ["无尽挑战_切换编队"]   （默认是 ["无尽挑战_选取植物"]）
#   2) 「无尽_选择编队」的 custom_action_param.目标编队 -> 编队号
#
# ★ 「确认自己在选卡界面」由「清空卡牌」那个 OCR 节点天然保证：
#   它认到「清空卡牌」才走 next。认不到 -> OCR 超时 -> 不会误点编队。
#   所以这里不需要额外加识别节点。
#   ⚠️ 2026-10-28 补：这道保证的前提是「recognition 永不覆盖」——
#     阵容不变时只把 action 翻成 DoNothing（只认不点），不再改 DirectHit。
#
# ★★ 2026-10-23 重写：编队选择改为 SelectPlants 的「编队选择」custom 模式
#   （闭环：整列 OCR -> 点击 -> 白字核对 -> 回弹重试），旧 Or 具名分支节点
#   「切换编队序号 / 识别编队1 / 识别编队2 / 滑动寻找编队」已退役 ——
#   旧写法的死穴是「目标编队=当前编队时数字渲染变色，OCR 永认不出 -> 死循环」。
#   识别几何（整列 roi [132,125,77,566]、滑动向量）继承进 custom 内部。
# ---------------------------------------------------------------------------

# pipe 节点名（与 02_endless_plant_choose_ref.json 一一对应）
NODE_CLEAR_CARDS = "无尽挑战_识别开始战斗_清空卡牌"
NODE_CHOOSE_PLANTS = "无尽挑战_选取植物"
NODE_SWITCH_SQUAD = "无尽挑战_切换编队"
# 编队选择 custom 节点（SelectPlants 编队选择模式）：目标编队号注入它的 param
NODE_SQUAD_PICK = "无尽_选择编队"

# JobSetPlan 双节点（pipe: 03_endless_fight/0300_endless_fight.json）——
# 「当前关卡」focus 挂这两个节点：每关只在点「继续挑战」时精确触发一次，
# 每关恰好一条 [Record]。别挂开始战斗节点：focus 走事件携带制，
# 节点的每次识别/动作事件都复读 focus（2026-10-22 用户反馈一关连跳多条）。
NODE_PLAN_NORMAL = "无尽局内_过关_正赛"
NODE_PLAN_TRAINING = "无尽局内_过关_训练"

# 「自动计数」节点（pipe: 01_endless_plant_ref.json）——OCR 主界面「第X关」。
# JobSetAutoCount 首帧解析失败时会用这个名字自行重截重试。
NODE_AUTO_COUNT = "无尽挑战_自动计数"

# ---- 无尽局外 80 选卡（作业集级 outer_pick 的注入目标）----
# pipe 文件：06_endless_80plant_choose/0601~0603
NODE_OUTER_GATE = "无尽挑战_检查是否需要选植物"              # 闸口：OCR「选择挑战植物」，next 由 runtime 按模式分流
NODE_OUTER_PICK = "无尽80植物编辑方案1_准备选择80个植物"      # SelectPlants custom（无尽局外选卡）
NODE_OUTER_AUTO_ENTRY = "无尽挑战_80植物界面_选项1_清空植物"  # auto：清空链入口
NODE_OUTER_ONECLICK = "无尽选卡_80个植物_一键选择"            # oneclick：点一键选择（自带 next -> 确定）
NODE_OUTER_CONFIRM = "无尽选卡_80个植物_确定"                 # 确定按钮（next -> 识别开始战斗）
NODE_OUTER_ACCEPT = "iOS_无尽_二次确定挑战植物"
_OUTER_PICK_PIPE_PARTS = (
    "pipeline", "endless_ref", "06_endless_80plant_choose", "0601_80plant_choose_1.json",
)


def _essential_outer_plants(js, outer_plants: List[str]) -> List[str]:
    """从作业集所有阵容表（普通+Boss 槽位与阵容）提取必选植物，保持 outer_plants 原有顺序。"""
    needed: List[str] = []
    seen = set()
    for t in getattr(js, "tables", None) or []:
        sources = (
            list((getattr(t, "slots", None) or {}).values())
            + list((getattr(t, "boss_slots", None) or {}).values())
            + list(getattr(t, "plants", None) or [])
            + list(getattr(t, "boss_plants", None) or [])
        )
        for p in sources:
            name = str(p).strip() if p else ""
            if name and name not in seen:
                seen.add(name)
                needed.append(name)
    if not needed:
        return []
    ordered: List[str] = []
    added = set()
    for p in outer_plants or []:
        name = str(p).strip() if p else ""
        if name in seen and name not in added:
            added.add(name)
            ordered.append(name)
    for name in needed:
        if name not in added:
            added.add(name)
            ordered.append(name)
    return ordered


def _apply_outer_pick(context: Context, js) -> None:
    """把作业集级 outer_pick（无尽局外 80 选卡）注入 pipeline。写入失败由加载入口处理。

    按 mode 覆盖「无尽挑战_检查是否需要选植物」的 next 分流：
      - auto:     next -> 清空链入口（清空 -> 全部植物 -> SelectPlants 自动选 ->
                  确定），并把 plants 合并进 pipe 节点**现有的**
                  custom_action_param 注入（搜索roi/滑动/回顶/匹配阈值是用户
                  在 pipe 里实测的，必须保留；custom_action_param 是整体替换，
                  所以先读 pipe 再合并）；
      - oneclick: next -> 「无尽选卡_80个植物_一键选择」（它自带 next -> 确定）；
      - confirm:  next -> 「无尽选卡_80个植物_确定」—— 复用当前配置，直接确定。

    auto 但 plants 为空（旧作业集/没配）-> 退化为复用当前配置 + 告警，
    保证流程不会停在选卡界面没人点确定。
    """
    mode = getattr(js, "outer_pick_mode", "auto")
    plants = getattr(js, "outer_pick_plants", []) or []
    ios = bool(os.getenv("MAAPVZ_IOS_RUNTIME_CONFIG"))
    trial = ios and os.getenv("MAAPVZ_IOS_RANKED_TRIAL") == "1" and mode == "auto"
    outer = ((getattr(js, "raw", None) or {}).get("outer_pick") or {}) if ios else {}
    strict_gold = ios and isinstance(outer, dict) and outer.get("ios_gold_fill") is True
    if strict_gold:
        if mode != "auto":
            raise RuntimeError("iOS 金卡补位要求按名单自动选卡")
        plants = _essential_outer_plants(js, plants)
        if not plants or len(plants) > 80:
            raise RuntimeError("iOS 金卡补位：作业集必需卡数无效，不打开选卡流程")
    elif trial:
        plants = _essential_outer_plants(js, plants) or plants
    # ★ 识别过程日志：入口先说清「这次走哪条路、有多少株要选」。
    #   用户报「局外选卡完全没日志」时，这一行就能区分三类情况：
    #   ① 没走到（看不到这行）；② 走了 oneclick/confirm（不自动选）；
    #   ③ 走了 auto 但列表为空。
    _log(f"局外选卡：作业集 outer_pick mode={mode}，植物 {len(plants)} 个（上限 80）")

    if mode not in ("oneclick", "confirm") and not plants:
        _log("局外选卡=按列表自动选取，但作业集 outer_pick.plants 为空 —— "
             "退化为「复用当前配置」直接点确定"
             "（要自动选：去网页端「局外选卡」配置后重新保存作业集）")
        mode = "confirm"
    if mode in ("oneclick", "confirm"):
        target = NODE_OUTER_ONECLICK if mode == "oneclick" else NODE_OUTER_CONFIRM
        _override_pipeline(context, {NODE_OUTER_GATE: {"next": [target]}})
        _log(f"局外选卡：{mode} -> {target}")
        return

    # auto：闸口 -> 清空链；plants 合并进 pipe 现有参数（坐标是用户实测的，不能丢）
    merged = {"无尽局外选卡": True, "植物列表": plants}
    pipe_path = RESOURCE_DIR.joinpath(*_OUTER_PICK_PIPE_PARTS)
    try:
        with open(pipe_path, "r", encoding="utf-8") as f:
            node = (json.load(f) or {}).get(NODE_OUTER_PICK) or {}
        base = node.get("custom_action_param")
        if isinstance(base, str):
            base = json.loads(base)
        if isinstance(base, dict):
            merged = {**base, **merged}     # 植物列表/开关覆盖，坐标参数保留
    except Exception as e:
        _log(f"读取 80 选卡 pipe 参数失败，坐标将用 custom 缺省值"
             f"（{type(e).__name__}: {e}）")
    if trial or strict_gold:
        merged.update({"品质补卡": True, "最多重试": 2})
    if strict_gold:
        merged["局外逐张验证"] = True
    overlay = {
        NODE_OUTER_GATE: {"next": [NODE_OUTER_AUTO_ENTRY]},
        NODE_OUTER_PICK: {
            **({"next": [NODE_OUTER_CONFIRM]} if trial or strict_gold else {}),
            "custom_action_param": json.dumps(merged, ensure_ascii=False),
        },
    }
    if strict_gold:
        # Keep the editor's existing white reset -> all -> named picks pipeline.
        # Only the iOS opted-in preset gains state checks and a bounded white scan.
        # The ordinary one-click-to-fill node still stays out of our gold path.
        stages = {
            NODE_OUTER_AUTO_ENTRY: ("入口", ["清空植物_点击白色植物"]),
            "清空植物_点击白色植物": ("打开白页", ["清空植物_一键选取"]),
            "清空植物_一键选取": ("白页一键", ["清空植物_点勾取消"]),
            "清空植物_点勾取消": ("逐张撤白", ["清空植物_80个植物已空"]),
            "清空植物_80个植物已空": ("确认清空", ["清空植物_点击全部植物"]),
            "清空植物_点击全部植物": ("打开全部", [NODE_OUTER_PICK]),
            NODE_OUTER_CONFIRM: ("确认80", ["无尽挑战_识别开始战斗", NODE_OUTER_ACCEPT]),
            NODE_OUTER_ACCEPT: ("锁定80", ["无尽挑战_识别开始战斗"]),
        }
        for node, (step, nxt) in stages.items():
            overlay[node] = {"recognition": "DirectHit", "action": "Custom",
                "custom_action": "SelectPlants", "custom_action_param": {"iOS局外白卡步骤": step},
                "next": nxt, "on_error": []}
            if node in (NODE_OUTER_CONFIRM, NODE_OUTER_ACCEPT):
                overlay[node]["max_hit"] = 1
        _log("iOS 局外：复用原白卡清空链；已0可跳过清空。然后必需卡，再按品质补位，不使用最终一键填满")
    _override_pipeline(context, overlay)
    _log(f"局外选卡=按列表自动选取：「选择挑战植物」-> 清空 -> 自动选 "
         f"{len(plants)} 个 -> 确定；已注入 {plants[:5]}"
         f"{'...' if len(plants) > 5 else ''}")
    _log(f"局外选卡识别参数：搜索roi={merged.get('搜索roi')} "
         f"阈值={merged.get('匹配阈值')} "
         f"滑动={merged.get('滑动')} 回顶={merged.get('回顶')} "
         f"（节点 {NODE_OUTER_PICK}）")


# 选卡 / 编队两条分支各自的下一步
NEXT_PICK_PLANTS = [NODE_CHOOSE_PLANTS]

# 「开始战斗」节点（跳过选卡时「清空卡牌」直跳这里）
NODE_BATTLE_START = "无尽挑战_选取植物_开始战斗"

# ---------------------------------------------------------------------------
# 战前动作（2026-12-06，设计见 HANDOFF §10.28；pipe: 07Endless_on_the_fight）
#
#   结构（用户定稿）：
#     开始战斗 → [等待 N ms] → 暂停 → [场外加速] → [刷新下一波] → 继续 → 原落点
#
#   ★ next 的语义（MaaFW）：**按顺序识别每个候选，只执行第一个识别到的**。
#     所以"开关状态"不用额外判断 —— 目标「开」就放 `_开X`（它只匹配"当前=关"），
#     已经是开 -> 识别不到 -> 自动落到下一个候选（继续）。
#   ★ 这里**只覆盖 next**（等待节点额外写 post_delay），识别/动作一个字不动。
# ---------------------------------------------------------------------------
NODE_PRE_BATTLE = "无尽挑战_战前动作"
NODE_PRE_WAIT = "无尽挑战_战前动作_等待"
NODE_PRE_PAUSE = "无尽挑战_战前动作_暂停"
NODE_PRE_RESUME = "无尽挑战_战前动作_继续"
NODE_PRE_SPEED_ON = "无尽挑战_战前动作_开场外加速"
NODE_PRE_SPEED_OFF = "无尽挑战_战前动作_关场外加速"
NODE_PRE_WAVE_ON = "无尽挑战_战前动作_开刷新下一波"
NODE_PRE_WAVE_OFF = "无尽挑战_战前动作_关刷新下一波"
# 神器链的出口（唯一原值，见 0601_endless_god_vessel.json）
NODE_ARTIFACT_CLOSE = "无尽挑战_关闭神器界面"
_ARTIFACT_CLOSE_NEXT_ORIG = ["[JumpBack]定位_全局_服务器通讯中", NODE_BATTLE_START]

# 选神器流程里的模板识别节点（pipe：06_endless_god_vessel）——
#   template 由本 agent 按当前表神器动态覆盖（god_vessel/<en>/ + <en>_1.png）。
NODE_ARTIFACT_TPL = "无尽挑战_神器"
# ★ 骨架（2026-10-28 用户定稿：「骨架固定、只翻动作」）——
#
#     识别开始战斗(OCR) -> 清空卡牌(OCR) -> 选取植物 -> (选取神器?) -> 开始战斗
#
#   这条路线**永远一样**，runtime 只翻每站的动作，不拆节点、不换识别：
#     · 清空卡牌：recognition 一律不碰（它就是「确实站在选卡界面」的闸口），
#                 action = 阵容变 ? Click : DoNothing；
#                 next   = 永远指向选植物（真选不真选由下一站的动作决定）。
#     · 选取植物：action = 阵容变 ? Custom : DoNothing；
#                 next   = 神器要换 ? [选取神器] : [开始战斗]。
#     · 选取神器：**唯一入口 = 选植物终点**，所以它不在链上 = 不换神器；
#                 节点全程保持 pipe 原样（OCR 认「神器」），runtime 不再覆盖
#                 它的任何字段（旧版神器没变时改成 DirectHit 兜底，已删）。
#     · 关闭神器界面：next 固定 [开始战斗] —— 植物在进神器链之前就换完了。
#     · 补给确定/闸门/首关入口：一律进骨架，不再各自塞一条神器分支。
#
#   ⚠️ 字段分工是刻意的（「不冲突」的根）：清空卡牌/选取植物的 next 归
#      _inject_artifact（要不要接神器），动作归 _inject_lineup（要不要真做），
#      两个函数各写各的字段，MAA 按字段合并 -> 谁都不会把对方顶掉。
NODE_ARTIFACT_PICK = "无尽挑战_选取神器"

# ★ 神器链加固（2026-11-02，见 HANDOFF §10.21）：
#   点开卡片后先 OCR 核对详情页的描述文本，认对了才点装备（防 TemplateMatch 撞脸）。
NODE_ARTIFACT_VERIFY = "无尽挑战_核对神器"
#   核对节点的 expected 由 runtime 注入（网页端从 artifacts.json 的 desc 取中间句，
#   导出成作业集 artifact_verify）。
# ★ 2026-11-25 修正（用户决定）：**只有真的配了核对文本才注入**，不设兜底词。
#   原来这里有个兜底 `["神器"]`，问题是：有些神器的详情页 OCR 文本里根本不含「神器」二字
#   -> 按「神器」去核对必然认不到 -> 核对节点报错、整条神器链卡死。
#   pipe 侧也因此**删掉了 expected 字段**（用户 2026-11-25 亲手删的），
#   所以这里绝不能再把兜底写回去，否则等于没删。
#   首次没配时不碰字段。若本任务曾覆盖过，换神器时只撤销自己写入的文本。
_ARTIFACT_VERIFY_ORIG: Dict[str, Any] = {}
# ★ 带 max_hit 的两个节点：每次真正进神器链之前要清零命中次数。
#   max_hit 是**整个任务累计**的，而无尽里每关都可能换神器 —— 不清零第二关就滑不动了。
#   （同一套解法见 agent/create_yard_hits.py 的 CreateYardResetHits）
_ARTIFACT_HIT_NODES = ("无尽挑战_选择神器_滑动", "无尽挑战_确认已装备")
# 神器链每个节点的 next **第一位**都挂它：loading 遮罩期任何识别都不可信，
# 必须让它优先吃掉这一帧（2026-11-02 用户定：放最顶上，不是放末尾）。
NODE_JUMPBACK_COMM = "定位_全局_服务器通讯中"
JB_COMM = "[JumpBack]" + NODE_JUMPBACK_COMM

# ★ 植物补位（2026-11-02 用户定稿，见 HANDOFF §10.22）：
#   编队模式 + 这张表（该关别）的植物**不足 8 个** -> 卡槽不满 -> 正赛开不了。
#   处理方式是**串联不是替换**（用户原话：「先去使用编队，然后编队选完后再切回
#   植物界面补」）：`无尽_选择编队.next` 接下面两个节点 —— 点回「植物」页签，
#   再用 SelectPlants 的 **0 植物 + 占位填充**（pipe 里写的 `选后回顶`/`占位填充`）
#   把空槽填满。
#   ★ 判定纯靠作业集数据（`eff_squad` / `eff_plants` 长度），不做任何识别；
#     正赛与训练**一致**，不分开判。
#   ★ 用户要求「每次切换表的时候都检查一次」：`_inject_artifact` 是所有换表路径的
#     必经点（_apply_table -> _inject_lineup -> 这里），所以判定放这里天然满足。
NODE_FILL_RETURN = "无尽挑战_植物补位_返回"     # 点回「植物」页签（pipe OCR「植物」）
NODE_FILL = "无尽挑战_植物补位"                 # SelectPlants：选后回顶 + 占位填充
#   补位节点的 next 归 runtime 管（要换神器 -> 接选取神器，否则 -> 开始战斗），
#   否则「编队 + 补位 + 换神器」三者同时发生时会绕过神器。
_FILL_NEXT_ORIG = [NODE_BATTLE_START]
# 卡槽数：不足 8 个正赛就开不了（用户实测口径）
PLANT_SLOT_COUNT = 8

# ★ 失败后行为（**每张表单独**，2026-11-02）：把 MAA option「失败后选项」搬进网页。
#   机制看清了很省 —— GUI 那个 option 做的**唯一**一件事，就是覆盖下面这个节点的 next
#   （见 task/endless_ref/endless_ref.json）：
#       停止任务      -> next = []
#       重置后继续打  -> next = ["无尽挑战_方案1_失败后重置"]
#       继续挑战      -> next = ["无尽挑战_方案2_失败后继续"]
#   runtime 换表时做同一件事（运行时 override 后盖赢）->「这张表 > MAA 全局选项」。
NODE_FAIL_BACK = "无尽挑战_提示_返回地图"
#   pipe 原值（endless_out.json）：focus「恭喜你！无尽坠机了！」+ next []
_FAIL_BACK_ORIG = {"next": [], "focus": "恭喜你！无尽坠机了！"}
# 三个方案 -> (next, focus)。focus 与 GUI option 里写的文案保持一致（用户看日志对得上）
FAIL_BACK_PLANS = {
    "stop": ([], "恭喜你！无尽坠机了！"),
    "reset": (["无尽挑战_方案1_失败后重置"], "当前方案：失败后重置"),
    "continue": (["无尽挑战_方案2_失败后继续"], "当前方案：失败后继续"),
}
# 首关入口：next 静态 [清空卡牌]（骨架第一站），runtime 不碰。
NODE_START_OCR = "无尽挑战_识别开始战斗"
# ★ 选卡界面的入口节点们（选神器 = 选卡界面的一步，和清空卡牌同层）：
#   两个换阵闸门 + 首关入口 + 补给确定（补给关卡从补给屏回到选卡屏的落点）。
#   ⚠️ 原值照抄 pipe（0300_endless_fight.json / 04_endless_supply.json），
#      pipe 改了这里必须同步。
NODE_JUMP_SAME = "无尽挑战_跳转_未变"
NODE_JUMP_DIFF = "无尽挑战_跳转_变化"
NODE_SUPPLY = "无尽局内_补给"
NODE_SUPPLY_CONFIRM = "神器补给_确定"
NODE_DONE = "无尽挑战_完成"
NODE_149 = "无尽挑战_149点击开始挑战"
# 闸门 next 的尾件（pipe 0300 里用户加的 JumpBack）：识别「继续训练」，
# 链走完跳回闸门。⚠️ 下面每一份清单尾部都必须带它 —— override 是整表替换，
# 漏一个 = 那个分支每关把 JumpBack 抹掉（2026-10-23 实锤踩过）。
NODE_JUMPBACK_CONTINUE = "无尽挑战_jumpback_继续挑战"
JB_CONTINUE = "[JumpBack]" + NODE_JUMPBACK_CONTINUE
_JUMP_SAME_ORIG = [NODE_SUPPLY, NODE_BATTLE_START, NODE_149, NODE_DONE, JB_CONTINUE]
_JUMP_DIFF_ORIG = [NODE_SUPPLY, NODE_CLEAR_CARDS, NODE_DONE, JB_CONTINUE]
# 换神器分支的闸门 next：多插一站「清空卡牌」（骨架首站），神器由骨架终点接。
# （未变闸门平时直跳开始战斗 —— 但要换神器就不能直跳，必须先进骨架。）
_JUMP_SAME_ART = [NODE_SUPPLY, NODE_CLEAR_CARDS, NODE_149, NODE_DONE, JB_CONTINUE]
# 补给确定：**永远**回「清空卡牌」—— 清不清卡/选不选植物由骨架的动作决定，
# 不再按阵容/神器分支（「补给屏旁路选卡」那个 bug 由此结构性消失）。
_SUPPLY_CONFIRM_ORIG = [NODE_CLEAR_CARDS, NODE_SUPPLY_CONFIRM]
# ★ 快照原则（2026-10-24 用户定稿）：只收录「runtime 自己会改、还原时必须
#   写回」的字段。MAA override 是同节点按字段合并：没写进 override 的字段
#   永远保持 pipe 现值 —— expected/roi/template 这类 runtime 从不动的字段
#   【故意不收】，pipe 随便改都不会被恢复顶掉（旧版全量照抄，pipe 给
#   「选取神器」加 OCR 单字兜底「神」「器」后被打回只剩「神器」，实锤漂移）。
#
#   ⚠️ 清空卡牌的 recognition **不在快照里**（2026-10-28 起 runtime 永不写它）：
#      它是「确实站在选卡界面」的闸口，换成 DirectHit 等于把闸口拆了
#      （旧版的错：任何画面都「识别成功」，然后带着 60s 超时去 OCR 开始战斗）。
_CLEAR_CARDS_ORIG = {
    "action": "Click",
    "next": [NODE_CHOOSE_PLANTS],
}
# 「选取植物」的两个字段分家：action 归 _inject_lineup（要不要真选），
# next 归 _inject_artifact（要不要接神器）—— 各写各的，互不覆盖。
#
# ⚠️ 2026-10-29 实锤事故：只写 `{"action": "Custom"}` 有风险 —— MaaFW 那次跑出
#    `[ERR] Action is null [node_name=无尽挑战_选取植物] [param.name=]`：
#    节点 action 是 Custom，但**自定义动作名是空的** → Node.Action.Failed →
#    Tasker.Task.Failed（整局挂掉，日志里看着像"莫名其妙的任务失败"）。
#    所以凡是覆盖 action，就把 custom_action 一起写全，绝不依赖合并语义。
_CHOOSE_PLANTS_ACTION_ORIG = {"action": "Custom", "custom_action": "SelectPlants"}
_CHOOSE_PLANTS_NEXT_ORIG = [NODE_BATTLE_START]
# 「无尽_选择编队」（编队模式下的选植物终点）：next 同样归 _inject_artifact
_SQUAD_PICK_NEXT_ORIG = [NODE_BATTLE_START]

# ---------------------------------------------------------------------------
# 用户可见 focus 播报（MFAAvalonia 日志面板上用户实际看到的消息）
#   focus 是普通节点字段（override_pipeline 深合并，不碰 next），
#   节点完成时由 MAA 弹出。四种播报：
#     1. 加载作业集：「已加载作业集：xx」+ **当前关卡** + 当前使用块
#        （JobSetLoad 写在本节点上）
#     2. 自动计数校准后：「当前关卡：N」（JobSetAutoCount 写在本节点上；
#        本地作业集的 option 不带「起始关卡」，关卡号只能等这次 OCR）
#     3. 换表：当前使用块（JobSetPlan 写在「清空卡牌」节点上；骨架会跑它，
#        但阵容未变时闸门可能直跳开始战斗 -> 没跑到就并进关卡号消息）
#     4. 每关：「第N关已过 → 当前关卡：N+1」（JobSetPlan 写在两个「过关」
#        节点上，替代 pipe 里静态的「boss关」focus）
#
#   ★ 2026-10-31 用户实报「关卡数只有点继续挑战才播报」：
#     原来只有第 4 种播报，而它发生在**已经进入下一关之后** ——
#     开局的第一关完全没有播报。现在 1、2 把开局这一次补上（见 §10.9 交接）。
# ---------------------------------------------------------------------------
NODE_LOAD = "无尽挑战_加载作业集代码"

# ★ focus 用哪条事件渲染（2026-11-01 修「关卡播报晚一关 / boss 关被读成上一关」）：
#
#   focus 是**随事件携带**的：事件发出那一刻，MaaFW 就把节点当前的 focus 抄进
#   details_json 里。而我们是**在这个节点的动作执行中**才覆写它 —— 于是同一拍的
#   `Node.Action.Starting` / `Node.Action.Succeeded` 携带的仍是**上一次**写进去的
#   旧文案，新文案第一次出现在动作结束几毫秒后的 `Node.PipelineNode.Starting`。
#
#   实测（assets/debug/maafw.bak.2026.10.30-22.08.43.201.log，同一秒）：
#     21:58:17.129  Node.Action.Starting      focus = "第113关已过 → 114"   ← 旧的
#     21:58:17.146  override 写入                focus = "第114关已过 → 115"
#     21:58:17.157  Node.Action.Succeeded     focus = "第113关已过 → 114"   ← 仍旧
#     21:58:17.161  Node.PipelineNode.Starting focus = "第114关已过 → 115"  ← 新文案首现
#
#   而 App 侧对**整串写法**的 focus 只在 `Node.Action.Starting` 取值渲染
#   （MaaFwApp `FocusMessage.kt:107`）-> 整串写法天生慢一拍：每条「第N关已过」
#   都要等这个节点**下一次**过关才显示。boss 播报是 pipe 里的静态 focus（实时），
#   两者永远错位一格 -> 用户读成「第4关是 boss 关」（2026-11-01 实报）。
#
#   所以：写**字典写法**、按本事件分键 -> 显示的就是刚写进去的新文案。
FOCUS_EVENT = "Node.PipelineNode.Starting"


def _set_focus(context: Context, node: str, text: str) -> None:
    """给节点写用户可见 focus 文本；失败只告警，不影响流程。

    ★ 用字典写法按 `FOCUS_EVENT` 分键（原因见上面的长注释）：
      整串写法只在 `Node.Action.Starting` 渲染，而那条事件携带的是上一次的旧文案。
    老版本 MaaFW 若不认字典写法，退回整串（晚一拍，但不至于没播报）。
    """
    try:
        _override_pipeline(context, {node: {"focus": {FOCUS_EVENT: text}}})
        return
    except Exception as e:
        _log(f"⚠️ 写 focus（字典写法）失败，退回整串写法：{type(e).__name__}: {e}")
    try:
        _override_pipeline(context, {node: {"focus": text}})
    except Exception as e:
        _log(f"⚠️ 写 focus 失败（{node}）：{type(e).__name__}: {e}")


def _focus_lineup_block(table, is_boss: bool) -> str:
    """「当前使用」播报块：表N + 8 槽（没选满的槽位显示「补位」）+ 编队/神器。

    boss 关且该表有 boss 专属配置时标题带「（boss 配置）」；
    编队模式（无植物列表）显示编队号而不是 8 个槽位。
    """
    head = f"当前使用：表{table.index + 1}"
    if is_boss and (table.boss_plants
                    or table.boss_squad is not None
                    or table.boss_artifact is not None):
        head += "（boss 配置）"
    lines = [head]
    plants = table.eff_plants(is_boss)
    if plants:
        lines += [plants[i] if i < len(plants) else "补位" for i in range(8)]
    else:
        squad = table.eff_squad(is_boss)
        lines.append(f"切换编队：{squad}" if squad is not None else "（本表无选卡）")
    art = table.eff_artifact(is_boss)
    if art:
        lines.append(f"神器：{art}")
    return "\n".join(lines)


def _focus_level_line(lv: int, known: bool = True,
                      uncalibrated: bool = False) -> str:
    """关卡播报文本（2026-11-01 用户定稿）。

        普通关 -> `关卡数:2`
        boss 关 -> `关卡数:5-boss关`      # boss 关恒定 5 的倍数（BOSS_SNAP）
        uncalibrated=True -> `关卡数:5-boss关（未校准）`   # 只用在开局那一条

    ★ `（未校准）` 只在**开局播报**上带一次（用户要求「运行时只弹一次」）：
      每关的 `关卡数:N` 一律不带，否则就是噪音。

    ★ 为什么不再播「第N关已过 → 当前关卡：N+1」：那条文案在**过关那一刻**显示不出来
      （晚一拍，见 FOCUS_EVENT 注释），而 boss 播报是实时的 —— 两者错位一格就被读成
      「第N关是 boss 关」。现在只播「你即将打第几关」，天然和 boss 播报同一时刻、同一口径。

    ★ known=False 的由来（2026-10-31 用户实报「只有点继续挑战才播报关卡数」）：
      使用**本地作业集**时，option「使用本地作业集」case 只挂了
      `无尽模式_重构` / `无尽挑战_选择世界`，**没有**「无尽_起始关卡」
      （见 assets/resource/task/endless_ref/endless_ref.json）——
      于是 JobSetLoad 拿到的计数器是 0，关卡号要等「无尽挑战_自动计数」
      OCR 主界面「第X关」才知道。这种情况下不能硬播「关卡数:1」，
      否则用户会以为要打第 1 关，必须明说是「待识别」。
    """
    if not known:
        return "关卡数:待识别（等主界面「第X关」自动计数校准）"
    boss = "-boss关" if lv > 0 and lv % _BOSS_SNAP == 0 else ""
    tail = "（未校准）" if uncalibrated else ""
    return f"关卡数:{lv}{boss}{tail}"


def _plan_level_msg(lv: int, before: Optional[int] = None,
                    counted: bool = False) -> str:
    """JobSetPlan 的关卡播报文本 = `关卡数:N` / `关卡数:N-boss关`。

    与 `_focus_level_line` 同一口径（唯一实现），`before` / `counted` 只为兼容
    既有调用点与自测保留 —— 文本不再使用「哪一关已过」（2026-11-01 用户定稿）。
    """
    return _focus_level_line(lv, True)


# ---------------------------------------------------------------------------
# ★ 预留接口的运行时挂钩点（2026-11-01，见 HANDOFF §10.10 / reserved.py）
#
#   用户要求「先留接口、以后再实现」，所以这个函数**只打日志，一个
#   override 都不写**。它在两个位置被调用（这两个位置就是将来实现时
#   真正要动的地方，提前占好位，实现时不用再挤进骨架里改 next）：
#
#     JobSetLoad            -> 作业集级的：世界作业链（按世界换阵容）
#                              + 正赛模式检查
#     _inject_lineup        -> 表级的：开局前动作（等待/刷僵尸/场外加速/
#                              自动刷新下一波）+ 选卡标收藏 + 选卡自由阶数
#
#   ★ 三个「必须遵守」的约定：
#     1. 只 log，不 override —— 配了也不会执行（用户明确的要求）；
#     2. 只对**真的配了东西**的表/作业集说话，没配就一个字都不打（不制造噪音）；
#     3. 去重（代码 + 表 + 关别），因为 _inject_lineup 每关都会跑。
#
#   ★ 实现时的唯一改动点：把函数体换成真正的 override_pipeline。
#     ⚠️ 「开局前动作」要接的是**选卡终点与「开始战斗」之间**，和神器闸门
#        （_inject_artifact）写同一批节点的 next —— 必须合起来算，
#        各自 override 会互相顶掉（§10.5「字段分工」）。
# ---------------------------------------------------------------------------
def _reserved_notice(context: Context, js, table=None, is_boss: bool = False) -> None:
    """把「配了但当前版本不会执行」的预留项提示一遍（只打日志）。"""
    try:
        seen = _STATE.get("reserved_seen")
        if not isinstance(seen, set):
            seen = set()
            _STATE["reserved_seen"] = seen
        lines: List[str] = []
        code = getattr(js, "code", "") or ""
        key_job = ("job", code)
        if js is not None and key_job not in seen:
            seen.add(key_job)
            lines.extend(_reserved.jobset_notice_lines(js))
        if table is not None:
            key_tb = ("table", code, getattr(table, "index", -1), bool(is_boss))
            if key_tb not in seen:
                seen.add(key_tb)
                lines.extend(_reserved.reserved_notice_lines(table, is_boss))
        for ln in lines:
            _log(ln)
        if lines:
            _log("（以上为预留接口：字段存得住、导出得出去，但当前版本不会执行；"
                 "等后续版本实现）")
    except Exception as e:                      # pragma: no cover
        _log(f"⚠️ 预留接口提示失败（{type(e).__name__}: {e}）")


def _inject_fail_after(context: Context, table) -> None:
    """按**当前表**的 `fail_after` 覆盖「失败后」分支（默认 stop）。

    ★ 2026-11-02 用户定稿：不做「跟随 MAA 全局选项」这一档 —— MAA 那边那个
      option 他会删掉，所以这里**每次都归一到三档之一**（缺省 stop）。
      默认 stop 注入的就是 `next=[]`，与 pipe 原值一致 -> 旧作业集行为不变。
    ★ 幂等：同一张表同一方案不重复写（`_STATE["fail_after"]` 记上次的值），
      所以换表时才真正动 pipeline、不刷日志。
    """
    want = str(getattr(table, "fail_after", "") or "")
    if want not in FAIL_BACK_PLANS:
        want = "stop"
    if want == str(_STATE.get("fail_after") or ""):
        return
    nxt, focus = FAIL_BACK_PLANS[want]
    _override_pipeline(context, {NODE_FAIL_BACK: {"next": list(nxt), "focus": focus}})
    _STATE["fail_after"] = want
    _log(f"失败后行为：{want}（本表配置）-> {NODE_FAIL_BACK}.next = {nxt}")


def _special_state(lv: int, create: bool = True) -> Dict[str, Any]:
    """「重开换表」状态。

    ★ 结构：{"lv": 最近一次记录的关卡, "active": 生效表序号(0=没有),
             "chain": [本次尝试切过的表], "restart": 重开次数}

    ★★ 2026-11-17 关键修正：**状态不再按关卡号重建**。
      原因是实测发现「收尾重开」流程里有 `无尽训练_继续训练` -> 关卡计数器会被 +1，
      所以「同一关再进 = 重开」这个判定永远不成立（每次都是"新关"），
      重开换表因此一直不触发。
      现在改成：状态**一直延续到「过关」**（由 `_special_on_pass` 清零），
      重开与否用 `just_passed` 标记区分（判据在 pipe 计数节点 `JobSetRestartTick`）。
    """
    st = _STATE.get("special")
    if not isinstance(st, dict):
        if not create:
            return {"lv": lv, "active": 0, "chain": [], "restart": 0}
        st = {"lv": lv, "active": 0, "chain": [], "restart": 0}
        _STATE["special"] = st
    if create:
        st["lv"] = lv
    return st


def _special_on_pass() -> None:
    """过关了（点了「继续挑战」）-> 上一次尝试的重开换表状态整体作废。

    由 `JobSetPlan` 的「计数」分支调用（那里正好是"过关 -> 下一关"的时刻）。
    """
    old = _STATE.get("special")
    if isinstance(old, dict) and (old.get("active") or old.get("restart") or old.get("chain")):
        _special_dbg(f"PASS reset (was active={old.get('active')} "
                     f"restart={old.get('restart')} chain={old.get('chain')})")
    _STATE["special"] = None


def _pick_table(js, lv: int, is_boss: bool = False):
    """★ 全局唯一的「选表」入口（原来 6 处 `js.pick_table(lv)` 全部收口到这里）。

    先按关卡从**普通表**里选（`js.level_tables`），再看本关有没有被
    「重开换表」顶上一张特殊表 —— 有就用它（并且**豁免 covers 检查**，
    因为特殊表可能就是靠越界区间来救场的）。
    """
    st = _special_state(lv, create=False)
    act = int(st.get("active") or 0)
    if act >= 1 and act <= len(js.tables):
        t = js.tables[act - 1]
        _log_once(f"special_act_{lv}_{act}",
                  f"本关使用特殊表{t.index + 1}（重开换表生效中，"
                  f"链：{st.get('chain')}）")
        return t
    try:
        return js.pick_table(lv)
    except Exception:
        # 兜底：全是特殊表 / 没有表覆盖当前关 -> 用第一张，别让整局挂掉
        return js.tables[0] if js.tables else None


def _special_restart_tick(js, lv: int) -> None:
    """本关又进了一次 = 发生了一次重开：计数 +1，命中就切表。

    只由 JobSetRestartTick 调用，每次进关只记录一次。过关和换阵触发的重开
    已由调用方排除。
    """
    st = _special_state(lv)
    st["restart"] = int(st.get("restart") or 0) + 1
    cur = None
    act = int(st.get("active") or 0)
    if act >= 1 and act <= len(js.tables):
        cur = js.tables[act - 1]
    else:
        try:
            cur = js.pick_table(lv)
        except Exception:
            cur = None
    if cur is None:
        return
    spec = getattr(cur, "on_restart", None) or {}
    cnt = int(spec.get("count") or 0)
    to = int(spec.get("to") or 0)
    cur_no = int(cur.index) + 1
    _log(f"★ 重开换表计数：表{cur_no} 本关第 {st['restart']} 次重开"
         f"（阈值 {cnt or '—'}，目标 {'表' + str(to) if to else '未配'}）")
    _special_dbg(f"TICK table{cur_no} restart={st['restart']}/{cnt or 0} "
                 f"target={to or 0} active={st.get('active')}")
    if cnt <= 0 or to <= 0:
        return
    if st["restart"] < cnt:
        return
    # ---- 命中：切表 ----
    if to == cur_no:
        _log(f"⚠️ 重开换表：表{cur_no} 的规则指向自己，忽略")
        return
    if to > len(js.tables):
        _log(f"⚠️ 重开换表：目标表{to} 不存在（作业集只有 {len(js.tables)} 张），忽略")
        return
    # ★ 2026-11-02 用户定：**允许切回已经用过的表**（原先这里禁止「回头」，
    #   结果「表2 重开 N 次 -> 切回表1」被拦死，表现为一直重开、永远切不回去）。
    #   不设总次数上限也不防回头 —— 循环由用户自己配，日志里看得见。
    st["chain"].append(cur_no)
    st["active"] = to
    st["restart"] = 0          # ★ 切表清零：新表从 0 开始数（用户定的口径）
    _log(f"🔀 ★ 重开换表：表{cur_no} 本关重开 {cnt} 次 -> 切到表{to}"
         f"（本关切换轨迹：{st['chain']}；过关后自动回按关卡选表）")
    _special_dbg(f"SWITCH table{cur_no} -> table{to} after {cnt} restarts")


def _inject_lineup(context: Context, table, is_boss: bool, *,
                   prewarm: bool = False, force_pick: bool = False) -> None:
    """按关卡形态注入阵容（选卡植物 + 编队），并维护「当前生效阵容」签名。

    ★ 骨架固定（2026-10-28 用户定稿）：
      清空卡牌 -> 选取植物 -> (选取神器?) -> 开始战斗 这条路线永远一样。
      签名相同（boss 关配置与普通关一致 / 换表后阵容没变）时，runtime 只把
      「清空卡牌」「选取植物」的 **action 翻成 DoNothing**（只认不做）：
      不清卡、不选卡、不切编队，识别与 next 一个都不动 ——
      于是「认到『清空卡牌』才往下走」这道闸口一直有效，不会瞎点。
      只换种植链（compiled 注入在调用方，不受影响）。
      首次进关（签名为 None）永远不做空动作 —— 局内还没有任何配置。
    """
    sig = table.lineup_sig(is_boss)
    # ★ 预留接口提示（只打日志、不写 override；表级：开局前动作 /
    #   选卡标收藏 / 选卡自由阶数）—— 就是将来实现这三项的挂钩位置，见 §10.10
    _reserved_notice(context, _STATE.get("jobset"), table, is_boss)
    # 失败后的行为按表配置，首次预热也必须注入。
    _inject_fail_after(context, table)
    # ★ 神器闸门独立判定（不跟植物签名、不跟训练模式）——必须先跑：
    #   它负责把神器唯一入口（选植物终点）接好，且下面「阵容未变」分支会
    #   early-return，不在这里调用的话换表后的同表关卡会留着上一关的接线。
    _lineup_unchanged = (not prewarm and not force_pick and not _STATE.get("training")
                         and _STATE.get("lineup_sig") is not None
                         and _STATE.get("lineup_sig") == sig)
    # ★ 识别/判定过程日志：这次是按「哪套阵容」判的、和局内现行的一致不一致
    _log(f"阵容判定（{'boss 关' if is_boss else '普通关'}）："
         f"本关需要 {_sig_text(sig)}，局内现行 "
         f"{_sig_text(_STATE.get('lineup_sig')) if _STATE.get('lineup_sig') is not None else '（未知）'}"
         f" -> {'一致，跳过清空/选卡' if _lineup_unchanged else '不一致/未知，走完整清空+选卡'}"
         f"{'；训练模式强制重选' if _STATE.get('training') and _STATE.get('lineup_sig') == sig else ''}")
    _inject_artifact(context, table, is_boss, force=prewarm)
    # 战前动作接在选卡或神器流程的终点与开始战斗之间。
    _wire_pre_battle(context, table, is_boss)
    # ★ 训练模式永不 neuter：用户设定「训练 = 每一关都清空卡牌重选阵容」，
    #   闸门（lineup_gate_adjust）挡不住这里 —— 它只翻 next 分支，
    #   节点本身会不会变成空动作是这里说了算。
    if _lineup_unchanged:
        _override_pipeline(context, {
            # 清空卡牌：只认不点；next 复位成选植物（骨架下一站）
            NODE_CLEAR_CARDS: {
                "action": "DoNothing",
                "next": [NODE_CHOOSE_PLANTS],
            },
            # 选取植物：自定义动作关掉（不真选）。
            # ⚠️ custom_action 一起写上：只改 action 会留下「action=Custom、
            #    动作名空」的半截状态（2026-10-29 事故：Action is null）。
            NODE_CHOOSE_PLANTS: {
                "action": "DoNothing",
                "custom_action": "SelectPlants",
            },
        })
        _log(f"阵容未变 -> 清空卡牌/选取植物只认不做，直接开打"
             f"（{'boss 关' if is_boss else '普通关'}配置与当前生效阵容一致）")
        # 同一阵容可以跨普通关和 boss 关复用，仍要更新当前关别。
        _STATE["lineup_is_boss"] = bool(is_boss)
        return

    # 阵容变了（或首次进关）：两个动作还原成「真清卡 + 真选卡」+ 注入植物/编队
    plants = table.eff_plants(is_boss)
    squad = table.eff_squad(is_boss)
    kind_cn = "boss 关" if is_boss else "普通关"
    _override_pipeline(context, {
        NODE_CHOOSE_PLANTS: {
            "custom_action_param": json.dumps(
                {"植物列表": plants}, ensure_ascii=False),
            **_CHOOSE_PLANTS_ACTION_ORIG,   # action 还原 Custom（next 归神器闸门）
        },
        NODE_CLEAR_CARDS: dict(_CLEAR_CARDS_ORIG),
    })
    _log(f"已注入选卡植物（{kind_cn}）：{plants}")
    _inject_squad(context, squad)
    if prewarm:
        _inject_ios_squad_slots_guard(context, table, is_boss)
        # 预热只是准备选卡参数，实际是否进入了该阵容由阶段节点确认。
        _STATE["planned_lineup_sig"] = sig
        _STATE["lineup_sig"] = None
        _STATE["lineup_is_boss"] = None
        return
    _STATE["lineup_sig"] = sig
    # 阵容签名未知时，闸门用关别兜底。
    _STATE["lineup_is_boss"] = bool(is_boss)


def _wire_pre_battle(context, table, is_boss: bool) -> None:
    """把战前动作插在选卡终点与开始战斗之间。

    配置来源：`table.rules(is_boss)` 里的 `zombie_speed` / `auto_wave`
    （true=开 / false=关 / null=不设置）+ 表级 `battle_wait_ms`。
    ★ 每次进表都**先全部还原**再按需接线 —— next 是粘滞字段。
    """
    rules = table.rules(is_boss) or {}
    try:
        wait_ms = int(table.raw.get("battle_wait_ms", table.raw.get("battleWaitMs")) or 0)
    except (TypeError, ValueError, OverflowError):
        wait_ms = 0
    wait_ms = max(0, min(600000, wait_ms))

    toggles = []
    # ★ 2026-12-06 用户确认：**boss 关不需要战前动作**（暂停/拨开关只在普通关做）。
    #   boss 侧即使旧作业集里残留配置也一律忽略。
    if not is_boss:
        for key, on_node, off_node in (
                ("zombie_speed", NODE_PRE_SPEED_ON, NODE_PRE_SPEED_OFF),
                ("auto_wave", NODE_PRE_WAVE_ON, NODE_PRE_WAVE_OFF)):
            v = rules.get(key) if isinstance(rules, dict) else None
            if v is True:
                toggles.append(on_node)
            elif v is False:
                toggles.append(off_node)

    # ★ 2026-12-06：无条件诊断日志 —— 实机排查用（配没配、读到没读到一眼看清）
    _log(f"战前动作判定（{'boss 关' if is_boss else '普通关'}）："
         f"等待={wait_ms}ms，场外加速={rules.get('zombie_speed') if isinstance(rules, dict) else '?'}，"
         f"自动刷新={rules.get('auto_wave') if isinstance(rules, dict) else '?'}"
         f" -> {('接线 ' + '、'.join([n.replace('无尽挑战_战前动作_', '') for n in toggles])) if toggles else '无开关'}"
         f"{'（boss 关不做，已跳过）' if is_boss else ''}"
         f"{'（未配置，不接线）' if (not toggles and not wait_ms and not is_boss) else ''}")
    # ★ 2026-12-06 用户定：战前动作插在**选卡终点 → 开始战斗之间**
    #   （先暂停拨开关，再点开始战斗；这样「战前等待」才有意义）。
    #   选卡终点现在接谁由 `_inject_artifact` 记在 artifact_gate：
    #     不需要神器 -> 选取植物 / 选择编队 / 补位返回（== [开始战斗]）
    #     需要神器   -> 神器链出口 `关闭神器界面`（== [jumpback, 开始战斗]）
    gate = _STATE.get("artifact_gate") or NODE_BATTLE_START
    fill = _need_plant_fill(table, is_boss)
    # ① 先还原（只还原"本函数该管"的终点；神器链终点归神器逻辑）
    restore: Dict[str, Any] = {
        NODE_PRE_BATTLE: {"next": [NODE_PRE_WAIT]},
        NODE_PRE_WAIT: {"next": [], "post_delay": 0},
        NODE_PRE_PAUSE: {"next": []},
        NODE_PRE_RESUME: {"next": []},
        NODE_PRE_SPEED_ON: {"next": []},
        NODE_PRE_SPEED_OFF: {"next": []},
        NODE_PRE_WAVE_ON: {"next": []},
        NODE_PRE_WAVE_OFF: {"next": []},
    }
    restore[NODE_ARTIFACT_CLOSE] = {"next": list(_ARTIFACT_CLOSE_NEXT_ORIG)}
    if gate != NODE_ARTIFACT_PICK:
        restore[NODE_CHOOSE_PLANTS] = {"next": [NODE_BATTLE_START]}
        restore[NODE_SQUAD_PICK] = {
            "next": ([NODE_FILL_RETURN] if fill else [NODE_BATTLE_START])}
        restore[NODE_FILL] = {"next": [NODE_BATTLE_START]}
    if is_boss or (not wait_ms and not toggles):
        _override_pipeline(context, restore)
        return
    # ② 按需拼链：终点 -> 战前动作 -> [等待] -> [暂停] -> [开关…] -> 继续 -> 开始战斗
    # 链头和等待节点都是 DirectHit。暂停识别失败时兜底必须在暂停的同一候选列表。
    after_wait = [NODE_PRE_PAUSE, NODE_BATTLE_START] if toggles else [NODE_BATTLE_START]
    entry = [NODE_PRE_BATTLE, NODE_BATTLE_START]
    over: Dict[str, Any] = {
        **restore,
        NODE_PRE_BATTLE: {
            "next": [NODE_PRE_WAIT] if wait_ms > 0 else after_wait},
    }
    if wait_ms > 0:
        over[NODE_PRE_WAIT] = {
            "post_delay": wait_ms,
            "next": after_wait,
        }
    if toggles:
        over[NODE_PRE_PAUSE] = {"next": list(toggles) + [NODE_PRE_RESUME]}
        for i, node in enumerate(toggles):
            over[node] = {"next": toggles[i + 1:] + [NODE_PRE_RESUME]}
        over[NODE_PRE_RESUME] = {"next": [NODE_BATTLE_START]}
    # ③ 挂到「去开始战斗」的那个终点。
    #   ★ 末尾一定补一个 `开始战斗` 兜底：万一暂停/开关在选卡界面认不到
    #     （老版本界面没有暂停按钮），整条链失败要能落回「直接开打」，
    #     绝不能把任务卡死。
    if gate == NODE_ARTIFACT_PICK:
        over[NODE_ARTIFACT_CLOSE] = {"next": [JB_COMM] + entry}
    else:
        # 沿用卡组时，原闸门直接开打，会跳过所有战前动作。
        # 复用换神器时的选卡路径，清卡和选卡动作由 _inject_lineup 置空。
        over[NODE_JUMP_SAME] = {"next": list(_JUMP_SAME_ART)}
        over[NODE_CHOOSE_PLANTS] = {"next": entry}
        over[NODE_SQUAD_PICK] = {"next": [NODE_FILL_RETURN] if fill else entry}
        over[NODE_FILL] = {"next": entry}
    _override_pipeline(context, over)
    _log(f"战前动作：{'等待 ' + str(wait_ms) + 'ms；' if wait_ms else ''}"
         f"{' ＋ '.join([n.replace('无尽挑战_战前动作_', '') for n in toggles]) or '无开关'}"
         f"（插在选卡终点与开始战斗之间）")


def _clear_artifact_hits(context: Context) -> None:
    """进神器链之前把带 max_hit 的节点命中次数清零。

    ★ 为什么必须做：`max_hit` 是**整个任务累计**的（不是每关重置）。无尽里
      每关都可能换神器，不清零的话第二关「选择神器_滑动」就已经被累计命中数
      耗尽 —— 表现为「神器在后面的页里却怎么也不翻页」。
    ★ maafw 老版本没有 clear_hit_count -> 静默跳过（退化为累计上限，不炸）。
    ★ 从没命中过的节点清零会返回 False，属正常（与 create_yard_hits 同口径）。
    """
    for node in _ARTIFACT_HIT_NODES:
        try:
            context.clear_hit_count(node)
        except Exception:
            return                      # 方法不存在/不可用：整组放弃，别刷日志


def _need_plant_fill(table, is_boss: bool) -> bool:
    """这张表在当前关别下要不要「编队选完再切回植物界面补位」。

    ★ 判定（2026-11-25 修正，用户定）：**数「槽位棋盘」（`slots`）里有几个植物，
      满 8 个就不补，不足 8 个才补**。与「是不是编队模式」无关。

    ⚠️ 原来读的是 `eff_plants()`（= `lineup.plants`，**选卡列表**），那是错的：
      用编队时 `lineup.plants` 本来就是空的（植物由游戏内编队提供），
      于是「槽位里明明 8 个植物都满了」也会被判成「不足 8」-> 每次都白跑一遍补位。
      （用户 2026-11-25 实测：表2 `lineup.plants=[]` 但 `slots` 有 8 个植物）

    ★ 为什么不看游戏画面：槽位数是作业集里的已知数据（`slots` 就是那 8 格棋盘），
      正赛只要求「卡槽满 8 格」，所以配了几个是确定的，不需要识别。
    ★ 只在**编队终点**接补位链（`NODE_SQUAD_PICK.next`），选卡模式不受影响。
    ★ 2026-12-06（隐患 R1）：改成数 `table.eff_slots(is_boss)` ——
      boss 关要叠加 `bossSlots` 覆盖层（没写=沿用、`null`=删掉），
      原来一律数普通关 `slots`，boss 关会判反（该补的不补 / 不该补的白跑）。
    """
    n = _slot_plant_count(table, is_boss)
    if n < 0:                                  # 自测桩 / 旧 Table 对象
        return False
    return n < PLANT_SLOT_COUNT


def _slot_plant_count(table, is_boss: bool = False) -> int:
    """本关别槽位棋盘里有几个植物（判定/日志共用，单一口径）。

    ★ 2026-12-06：走 `table.eff_slots(is_boss)` —— boss 关叠加 `bossSlots` 覆盖层。
      旧 Table 对象（自测桩）没有这个方法时退回 `slots`，行为与改动前一致。
    """
    try:
        eff = getattr(table, "eff_slots", None)
        if callable(eff):
            slots = eff(bool(is_boss)) or {}
        else:
            slots = getattr(table, "slots", None) or {}
    except Exception:
        return -1
    return sum(1 for _k, _v in slots.items() if _v and str(_v).strip())


def _log_plant_fill(table, is_boss: bool) -> None:
    """补位播报：同一张表 + 同一关别只打一次，避免每关刷屏。"""
    key = f"{getattr(table, 'index', -1)}|{'boss' if is_boss else 'normal'}"
    seen = _STATE.get("plant_fill_seen")
    if not isinstance(seen, set):
        seen = set()
        _STATE["plant_fill_seen"] = seen
    if key in seen:
        return
    seen.add(key)
    _log(f"⚠️ 表{getattr(table, 'index', 0) + 1} 槽位只有 {_slot_plant_count(table)} 个植物"
         f"（不足 {PLANT_SLOT_COUNT}，{'boss 关' if is_boss else '普通关'}）"
         f"-> 编队选完后切回植物界面占位补位")


def _needs_artifact(table, is_boss: bool, *, force: bool = False) -> bool:
    """缺模板时会跳过选取，下一张表即使同名也可能还需要选。"""
    art = table.eff_artifact(is_boss)
    return bool(art and table.eff_artifact_en(is_boss) and (force or _STATE.get("artifact_sig") != art))


def _inject_artifact(context: Context, table, is_boss: bool,
                     force: bool = False) -> None:
    """把「选神器」这一步挂到选植物路线的终点（唯一入口）。

    ★ 2026-10-28 重构（用户定稿「骨架固定、只翻动作」）：
      神器链不再从 识别开始战斗 / 两个闸门 / 补给确定 四处分别插入 ——
      那几处一律进骨架（清空卡牌 -> 选取植物），由这里改**选卡终点**的两个
      next 决定接不接神器：
        要换   -> 选取植物.next = 无尽_选择编队.next = [选取神器]
        不换   -> 两者都还原 [开始战斗]
      于是「选取神器」全程保持 pipe 原样（OCR 认「神器」）：
        不在链上 = 不换神器；在链上 = 必换神器，没有第三种状态。
      「关闭神器界面」的 next 是 pipe 静态 [jumpback通讯中, 开始战斗] ——
      植物在进神器链之前就换完了，关掉神器界面直接开打（runtime 不再碰它）。

    闸门规则（用户定，2026-10）：神器【不跟随训练模式】——
      不管正赛还是训练，只要「当前生效神器 == 上一关的神器」就跳过；
      不同 / 首次 -> 走选取神器流程。与植物分离判定（植物看训练标记）。
    本表不带神器 -> 也跳过（游戏内保留着上一局的装备，没什么可选的）。
    force=True（预热用）：首关开局局内装备状态未知，无视签名强制走流程。
      （预热可能被 Load/AutoCount 调两次 —— 走签名的话第二次会误判
      「相同」而把刚接好的线还原掉。）

    ★ 2026-11-02 加固（见 HANDOFF §10.21）：要换时除了注入模板，还
      ① 注入「核对神器」的 OCR expected（表里的 artifact_verify，取描述中间句）
         —— 未配置不注入核对文本，
      ② 清掉带 max_hit 的两个节点的命中次数（任务累计，不清第二关就滑不动）。

    ★ 2026-11-02 编队补位（见 HANDOFF §10.22）：本函数是**所有换表路径的必经点**，
      所以「用编队且该关别植物不足 8 个」的判定放在这里 = 每次换表都检查一次。
      命中时编队终点改接「切回植物页签 + 占位填充」，补位节点自己再接神器/开始战斗。
    """
    art = table.eff_artifact(is_boss)
    en = table.eff_artifact_en(is_boss)
    prev = _STATE.get("artifact_sig")          # 上一关生效的神器（zh 名，None=没记过）
    need = _needs_artifact(table, is_boss, force=force)
    # ★ 2026-12-06：告诉 `_wire_pre_battle`「选卡终点现在接的是谁」——
    #   战前动作要插在**它和开始战斗之间**（用户定：先暂停拨开关，再点开始战斗）。
    _STATE["artifact_gate"] = NODE_ARTIFACT_PICK if need else NODE_BATTLE_START
    # ★ 编队补位（2026-11-02）：换表必经这里 -> 每次换表都重新判一次
    fill = _need_plant_fill(table, is_boss)
    if fill:
        _log_plant_fill(table, is_boss)
    # 编队模式下的「选卡终点」：要补位就先去补位链（补位节点自己再接神器/开始战斗），
    # 不补位才按神器需求直连（这是唯一写 NODE_SQUAD_PICK.next 的地方）
    squad_pick_fill = [NODE_FILL_RETURN]
    try:
        if not need:
            # 不换神器：两个选卡终点都回「开始战斗」，闸门/补给/首关入口走原值
            _override_pipeline(context, {
                NODE_JUMP_SAME: {"next": list(_JUMP_SAME_ORIG)},
                NODE_JUMP_DIFF: {"next": list(_JUMP_DIFF_ORIG)},
                NODE_SUPPLY_CONFIRM: {"next": list(_SUPPLY_CONFIRM_ORIG)},
                NODE_CHOOSE_PLANTS: {"next": list(_CHOOSE_PLANTS_NEXT_ORIG)},
                NODE_SQUAD_PICK: {"next": (list(squad_pick_fill) if fill
                                           else list(_SQUAD_PICK_NEXT_ORIG))},
                # 补位链终点：不换神器 -> 关掉补位就是开始战斗
                NODE_FILL: {"next": list(_FILL_NEXT_ORIG)},
            })
            if art and not en:
                _log(f"⚠️ 神器「{art}」没有英文名（artifact_en 缺失）——"
                     f"选神器整段跳过！请在网页端重新保存作业集")
            elif art and prev == art:
                _log(f"神器相同（{art}）-> 跳过选取神器，直接走选卡")
            # 缺少模板时没有选取这件神器，不能把它记成已装备。
            _STATE["artifact_sig"] = art if en else None
            return
        # 换神器：闸门（未变分支要先进骨架）+ 两个选卡终点接「选取神器」
        #        + 模板（认哪张卡）+ 核对文本（认对这张卡才装备）+ 清 max_hit
        verify = []
        try:
            verify = list(table.eff_artifact_verify(is_boss) or [])
        except AttributeError:          # 自测桩/旧 Table 对象没有该方法
            verify = []
        if not verify:
            # 去重：同一件神器只提醒一次，避免每关刷屏（这条只提示「去网页端重存」）
            _warned = _STATE.get("artifact_verify_warned")
            if not isinstance(_warned, set):
                _warned = set()
                _STATE["artifact_verify_warned"] = _warned
            if art not in _warned:
                _warned.add(art)
                _log(f"⚠️ 神器「{art}」没有核对文本（artifact_verify 缺失）——"
                     f"核对节点沿用原始设置，不沿用其他神器的描述。"
                     f"想要核对请在网页端重新保存作业集（神器 desc 见 artifacts.json）")
        # ★ max_hit 清零：max_hit 是任务累计的，不清零第二关起滑动/确认节点就失效
        _clear_artifact_hits(context)
        _art_over: Dict[str, Any] = {
            NODE_JUMP_SAME: {"next": list(_JUMP_SAME_ART)},
            NODE_JUMP_DIFF: {"next": list(_JUMP_DIFF_ORIG)},
            NODE_SUPPLY_CONFIRM: {"next": list(_SUPPLY_CONFIRM_ORIG)},
            NODE_CHOOSE_PLANTS: {"next": [NODE_ARTIFACT_PICK]},
            # 编队终点：要补位 -> 先进补位链（补位后再接选取神器）；否则直连选取神器
            NODE_SQUAD_PICK: {"next": (list(squad_pick_fill) if fill
                                      else [NODE_ARTIFACT_PICK])},
            # 补位链终点：换神器 -> 接选取神器
            NODE_FILL: {"next": [NODE_ARTIFACT_PICK]},
            NODE_ARTIFACT_TPL: {
                "template": [f"general/god_vessel/{en}/",
                             f"general/god_vessel/{en}/{en}_1.png"],
            },
        }
        # override 按字段合并。A 有核对词 → 不用神器 → B 无核对词时，
        # 只撤销本任务曾经写入的 expected。没有原值时 OCR 的默认值为空列表。
        original = _STATE.get("artifact_verify_original")
        if verify:
            if original is None:
                probe = getattr(context, "get_node_data", None)
                node = (probe(NODE_ARTIFACT_VERIFY) or {}) if callable(probe) else {}
                recognition = node.get("recognition")
                param = recognition.get("param") if isinstance(recognition, dict) else None
                original = node.get("expected") or (param or {}).get("expected") or []
            _art_over[NODE_ARTIFACT_VERIFY] = {"expected": list(verify)}
        elif original is not None:
            _art_over[NODE_ARTIFACT_VERIFY] = {"expected": original}
        _override_pipeline(context, _art_over)
        _STATE["artifact_verify_original"] = original if verify else None
        _log(f"已注入神器流程：{art}（{en}）-> 选卡终点接 选取神器，"
             f"核对「{'/'.join(verify) if verify else '未配置（不核对）'}」后装备，"
             f"装备后回 开始战斗")
        _STATE["artifact_sig"] = art
    except Exception as e:
        _log(f"注入神器流程失败（{type(e).__name__}: {e}）")
        raise

# 编队号注入目标 = custom 节点「无尽_选择编队」的 custom_action_param.目标编队。
# override 是字段级合并：整个 custom_action_param 字段替换（编队选择模式
# 只认 编队选择/目标编队 两个键，其余全走内置缺省）。


def _squad_param(squad: Optional[int]) -> Dict[str, Any]:
    """把编队号翻成一份 pipeline_override。

    squad 为 None -> 回滚成「选卡」分支（next 还原 + 目标编队清 0）。
    这样从「编队表」切回「选卡表」时不会残留上一次的编队设置。
    （目标编队=0 时节点本来就走不到 —— 清空卡牌.next 已还原成选卡；
      清零只是防万一被别的链碰到的卫生措施。）
    """
    if squad is None:
        return {
            NODE_CLEAR_CARDS: {"next": list(NEXT_PICK_PLANTS)},
            NODE_SQUAD_PICK: {"custom_action_param": {
                "编队选择": True, "目标编队": 0}},
        }
    return {
        NODE_CLEAR_CARDS: {"next": [NODE_SWITCH_SQUAD]},
        NODE_SQUAD_PICK: {"custom_action_param": {
            "编队选择": True, "目标编队": int(squad)}},
    }


def _ios_squad_slots_override(table, is_boss: bool, training) -> Dict[str, Any]:
    # 训练卡槽的白色 0 没有正赛次数含义；已确认训练时维持原路径。
    if not os.environ.get("MAAPVZ_IOS_RUNTIME_CONFIG"):
        return {}
    experiment = os.environ.get("MAAPVZ_IOS_STOCK_EXPERIMENT") == "1"
    if not experiment and os.getenv("MAAPVZ_IOS_RANKED_TRIAL") != "1":
        # Keep the stock start and do not inject an alternate squad/fill decision.
        return {"iOS_无尽_开始战斗变灰补位": {"enabled": False}}
    if os.getenv("MAAPVZ_IOS_RANKED_TRIAL") == "1" and not experiment:
        # The standalone trial owns the dim-button recovery path.
        return {}
    squad = table.eff_squad(is_boss)
    slots = table.eff_slots(is_boss) if squad else {}
    if not slots:
        return {
            NODE_BATTLE_START: {"action": "Click", "custom_action_param": {}},
            "iOS_无尽_开始战斗变灰补位": {"enabled": False},
        }
    if not experiment or training is not False:
        # Verify the authored lineup without repairing it, shifting slots or observing supply.
        return {NODE_BATTLE_START: {
            "action": "Custom", "custom_action": "SelectPlants",
            "custom_action_param": {"无尽编队核对并开始": True, "编队": squad, "预期槽位": slots},
        }, "iOS_无尽_开始战斗变灰补位": {"enabled": False}}
    compiled = getattr(table, "raw", {}).get("compiled", {})
    branch = (compiled.get("boss" if is_boss else "normal") or {}) if compiled.get("v") == 3 else {}
    from endless_slot_bindings import used_slots
    bindings = {node: body["custom_action_param"] for node, body in branch.items()
                if isinstance(body, dict) and body.get("custom_action") == "BatchSwipe"
                and isinstance(body.get("custom_action_param"), str)
                and used_slots(body["custom_action_param"])}
    return {
        NODE_BATTLE_START: {
            "action": "Custom",
            "custom_action": "SelectPlants",
            "custom_action_param": {"无尽编队核对并开始": True, "自动重建编队": True,
                                    "编队": squad, "预期槽位": slots, "卡位映射动作": bindings},
        },
        # 自动塞占位卡会让后续所有按槽号执行的动作错位。
        "iOS_无尽_开始战斗变灰补位": {"enabled": False},
    }


def _inject_ios_squad_slots_guard(context: Context, table, is_boss: bool) -> None:
    # Called only before selection (prewarm / next-level plan), never from a fight.
    if os.environ.get("MAAPVZ_IOS_RUNTIME_CONFIG"):
        from endless_slot_bindings import commit
        commit(None, {}, {})
    override = _ios_squad_slots_override(table, is_boss, _STATE.get("training"))
    if override and not context.override_pipeline(override):
        raise RuntimeError("iOS 无尽编队卡槽保护注入失败")


def _inject_squad(context: Context, squad: Optional[int]) -> None:
    """注入编队切换配置，写入失败时不能继续记录阵容签名。"""
    _override_pipeline(context, _squad_param(squad))
    if squad is None:
        _log("编队切换：未配置 -> 走选卡逻辑")
    else:
        _log(f"编队切换：已启用 -> 点「清空卡牌」后切到编队 {squad}")


def _ok() -> CustomAction.RunResult:
    """统一成功返回。

    MAA 的 CustomAction.RunResult 只有 success 字段；
    需要向下游传值时走 context.override_pipeline（见 JobSetLoad）。
    """
    return CustomAction.RunResult(success=True)


def _fail() -> CustomAction.RunResult:
    return CustomAction.RunResult(success=False)


# 「识别开始战斗」节点名 —— 跳转骨架等仍引用；「当前关卡」focus 已改挂
# NODE_PLAN_NORMAL/TRAINING（每关一次，不再用它做状态行挂载点）
NODE_START_FIGHT = "无尽挑战_识别开始战斗"


# ---------------------------------------------------------------------------
# JobSetPlan —— 局外（选卡界面）判断「要不要换阵容」+ 播报状态
#
# ★ 计数说明（2026-10-09 清理）：过关计数已并入 JobSetPlan（计数=true 参数），
#   原 JobSetTick 节点 / _tick_param() / JobSetStatus 包装类均已删除 ——
#   状态行刷新由 _set_focus(NODE_PLAN_NORMAL/TRAINING) 直接实现，
#   日志播报由 JobSetPlan 内 tr.status_line() 直接输出，都不再需要独立节点。
#
# ★ 这是把「换阵容」从局内搬到局外的**主路径**。
#
#   用户描述的设计（原话整理）：
#     「播报 + 判断当前阵容」
#     正赛：表就是当前的表 -> next 接「无尽挑战_选取植物_开始战斗」（直接开打）
#           不是的话 -> 覆盖（注入新表植物/编队）+ 接「识别开始战斗_清空卡牌」
#     训练：无论如何都点一次「清空卡牌」换阵，新表用新表的逻辑换阵
#
#   为什么要搬到局外：计数器在**开局前**就知道关卡号，
#   于是「该用哪张表」提前可算 —— 不用等打完一关在局内发现才重开。
#
#   ★ 为什么不再挂在「无尽挑战_识别开始战斗」上：
#     那个节点只是**任务开始的入口**，不在每关循环里
#     （正赛循环是 继续挑战 → 补给 → 选取植物_开始战斗；训练循环是 继续训练 → 清空卡牌），
#     挂在那儿根本报不到第 2 关之后。本节点在每关循环上，两种模式都会经过。
#
# ---------------------------------------------------------------------------
# ★ 分支实现：**enabled 闸门**（不用 run_task）
#
#   CustomAction 返回时**改不了自己的 next**。这里不去用 run_task 嵌套调用
#   （那会让 after 的 next 语义变得难懂，还容易「链断了 -> Task.Failed」），
#   而是用两个「直通节点」当闸门：
#
#       plan.next = [未变闸门, 变化闸门]         ← 无识别条件，默认 DirectHit
#       Python:  未变.enabled = not need
#                变化.enabled = need
#
#   这样整条分支结构**在 pipeline 图上是完整可见的**（check_graph.py 查得到），
#   而且只用 `next` + `enabled` 两个本项目已验证的机制。
# ---------------------------------------------------------------------------

# 默认闸门节点名（pipeline 里由本动作翻 enabled）
GATE_UNCHANGED = "无尽挑战_跳转_未变"
GATE_CHANGED = "无尽挑战_跳转_变化"


def plan_decision(training: bool, used: Optional[int], table_index: int) -> "Tuple[bool, str]":
    """局外换阵的判断（纯函数，便于离线自测）。

    参数
    ----
    training    : 是不是训练模式（true = 每关都重选阵容）
    used        : 当前**已注入**的是第几张表（0 起）；None = 没有记录
    table_index : 计数器算出来本关**该用**第几张表（0 起）

    返回 (need, reason)
    """
    if training:
        # 训练模式：每关都重选（用户要求「无论如何都点一次清空卡牌换阵」）
        return True, "训练模式：每关都重选阵容"
    if used is None:
        # 没有「已注入表」的记录 —— 说明 JobSetLoad 没跑到。
        # 保守起见换一次：宁多重选一次，也别用错阵容开打。
        return True, "无已注入表记录，保守换阵"
    if used != table_index:
        return True, f"表{used + 1} -> 表{table_index + 1}"
    return False, f"沿用表{table_index + 1}"


def lineup_gate_adjust(training: bool, need: bool, table: Any,
                       upcoming_boss: bool, cur_sig,
                       cur_is_boss: Optional[bool] = None,
                       ) -> "Tuple[bool, Optional[str]]":
    """阵容维度修正闸门判断（纯函数，便于离线自测）。

    闸门原来只看「表变没变」（plan_decision）。一张表有普通/boss 两套阵容后：

        · 表没变，但下一关形态的阵容 ≠ 当前生效阵容（boss 单独配卡/编队）
          -> 按「变化」走：清空卡牌重选；
        · 表变了，但阵容 == 当前生效阵容 -> 按「未变」走：
          跳过清空/选卡/编队直接开打，只换种植链（compiled 照表切换）。

    训练模式每关必重选（用户设定），不做任何修正。

    签名已知时，按本关实际使用的阵容比较。普通关与 boss 关可以共用阵容。
    签名未知时，进入 boss 关或刚从 boss 关返回普通关都保守重选。

    返回 (need, 修正原因 or None)。
    """
    if training:
        return need, None
    if cur_sig is None:
        if upcoming_boss:
            return True, "阵容签名未知 + boss 关 -> 保守重选 boss 卡组"
        if cur_is_boss:
            return True, "阵容签名未知 + boss 后首关 -> 保守重选普通关卡组"
        return need, None
    target_sig = table.lineup_sig(upcoming_boss)
    if need and cur_sig == target_sig:
        return False, "表切换但阵容相同 -> 跳过清空/选卡，直接开打"
    if not need and cur_sig != target_sig:
        return True, ("阵容与当前生效阵容不同（"
                      + ("boss 关" if upcoming_boss else "普通关")
                      + "配置）-> 重新选卡")
    return need, None


def _special_dbg(msg: str) -> None:
    """把「重开换表」的关键事件额外写一份到文件（诊断用，不影响正常日志）。

    ★ 为什么要有：`[JobSet]` 走 stderr，出问题时不容易拿到；写文件后
      用户可以直接打开 `agent/jobset/_special_debug.log` 看计数与切换轨迹。
    ★ 出问题排查完可以把这个函数和调用点一起删掉（HANDOFF §10.24-F 有记录）。
    """
    try:
        from pathlib import Path as _P
        import datetime as _dt
        p = _P(__file__).resolve().parent / "_special_debug.log"
        ts = _dt.datetime.now().strftime("%H:%M:%S")
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(f"{ts} {msg}\n")
    except Exception:
        pass


# 普通关和 boss 关的节点名统一从 compile 导入，编译与运行共用。


def _reset_loop_gates() -> None:
    """把「圈数计步器」全部归零（普通关 + boss 各一份）。

    ★ 2026-12-07 用户实报「设了 N 圈，实际只跑一圈就进收尾链」。
      病灶：计步器按 (表, 关卡) 键控，而**重开不改关卡号**（还是第 95 关）——
      上一次没数够的残数被下一次接着数：上次数到 3、阈值 3，这次跑一圈就撞线。
      另外「重新开始任务」的清零清单里只写了普通关那份，boss 那份跨任务都不清。
      口径改成：**每次进关都重新数**（`JobSetRestartTick` 每个进关事件清一次）+
      载入作业集时清一次（换作业集/重开任务别把上一份的残数算进来）。
    """
    _STATE["loop_gate_cnt"] = 0
    _STATE["loop_gate_key"] = None
    _STATE["boss_gate_cnt"] = 0
    _STATE["boss_gate_key"] = None


def _loop_gate_config(table, is_boss: bool) -> int:
    """读「循环链跑几圈后收尾」的 N —— 普通关 / boss **同一个出口**（2026-12-07）。

    ★ 用户要求「boss 关设置要和普通关差不多」：这个数字**两边共用一份字段**
      （`engine.Table.end_loop_rounds` ← `endLoopCount`）。
      「boss 重开满 N 次」那个触发已删除，所以这里只读普通关的连圈数配置。
    ★ 0 是合法值（= 单次链完直接收尾，一圈都不跑），所以不能用 `or 3`。
    """
    n = getattr(table, "end_loop_rounds", None)
    if not isinstance(n, int) or isinstance(n, bool):
        _raw_n = table.raw.get("endLoopCount")
        try:
            n = int(_raw_n) if _raw_n is not None else 3
        except (TypeError, ValueError):
            n = 3
    return 0 if n < 0 else int(n)


def _loop_gate_parts(is_boss: bool):
    """闸门的节点名 / 计数键 —— 普通关与 boss 唯一不同的地方就这几项。"""
    if is_boss:
        return (NODE_LOOP_ENTRY_BOSS, NODE_LOOP_CHAIN_BOSS, NODE_BOSS_END_CHAIN,
                "bossloop", "boss_gate_cnt", "boss_gate_key")
    return (NODE_LOOP_ENTRY, NODE_LOOP_CHAIN, NODE_END_CHAIN,
            "loop", "loop_gate_cnt", "loop_gate_key")


def _loop_gate(context, table, lv: int, is_boss: bool) -> bool:
    """循环链**圈数闸门** —— 普通关 loops 收尾 / boss 收尾**共用这一套**（2026-12-07）。

    用户 2026-12-07 定稿的两条规矩，普通关和 boss **一字不差**：

      1. **跑满 N 圈就进收尾链**（`cnt >= N`，N = 总圈数）。
         进门发生在该圈**跑完之后**（单次链直灌循环链，首圈不过门）；
         第 k 次进门 = 第 k 圈刚跑完。
      2. **N = 0 → 单次链跑完直接进收尾链，一圈都不跑。**
         这条在编译期就已经旁路掉闸门了（`compile.build_fight_override` 的
         `gate_off`）；这里保留兜底，万一闸门还在链上也不会白转一圈。

    · `_reset_loop_gates()` **每次进关都归零**，所以「上一次没数够」不会带过来；
    · 进收尾后也清零（「收尾超时后动作=子动作=循环」回来时重新数）；
    · next 是粘滞字段：**每次都写回**（进收尾 / 回循环），不能只掰不还。
    """
    (entry_node, loop_node, end_node,
     key_tag, cnt_key, key_key) = _loop_gate_parts(is_boss)
    compiled = (table.raw.get("compiled") or {}).get("boss" if is_boss else "normal") or {}
    if end_node not in compiled:
        _log(f"圈数闸门缺少收尾节点「{end_node}」，请重新保存作业集")
        return False
    n_max = _loop_gate_config(table, is_boss)
    key = f"{key_tag}@{table.index}@{lv}"
    previous = int(_STATE.get(cnt_key) or 0) if _STATE.get(key_key) == key else 0
    cnt = previous + 1 if n_max else 0
    hit = cnt >= n_max
    want = end_node if hit else loop_node
    try:
        _override_pipeline(context, {entry_node: {"next": [want]}})
    except Exception as e:
        _log(f"圈数闸门注入失败（{type(e).__name__}: {e}）")
        return False
    # 写回成功才推进圈数，失败重试仍从本圈开始。
    _STATE[key_key] = key
    _STATE[cnt_key] = 0 if hit else cnt
    _log(f"{'boss ' if is_boss else ''}循环链：第 {cnt} 圈（阈值 {n_max}）-> "
         f"{'进收尾链' if hit else '继续循环'}")
    return True


@AgentServer.custom_action("JobSetRestartTick")
class JobSetRestartTick(CustomAction):
    """「进入局内」计数节点 —— 「重开换表」的**唯一计数点**（2026-11-02 建，2026-12-06 定稿）。

    配置重开换表时在进入局内节点先计数，下一站按生效表执行单次链。
    其余表沿用先执行单次链再计数的布局。
    收尾后重放单次链走独立节点，不经过本节点。
    语义：本节点每跑一次 = 一次「进关事件」：
      · 首次进关 / 过关进新关（`just_passed`）-> 计数归位，不算重开；
      · 其余（收尾重开 / 失败重置 / 手动重开）-> 重开 +1，命中阈值就切表。

    ★ 为什么不再用「2 秒时间窗猜」：JobSetFight 每次进局内都会跑（单次种植、
      循环种植各一次），靠时间猜会把**慢单次链误判成重开**，又会**吞掉 2 秒内的
      真重开**。pipe 这个必经点天然每个进关事件只跑一次，不需要任何猜测。
    ★ 为什么不再接在 `无尽挑战_收尾重开` 后面：那条路最后也会回到「进入到局内」，
      两处都接 = 同一次重开计两次。

    参数：{"是boss关": bool}（可选，用于切表时选择阵容）
    """

    def run(self, context: Context, argv) -> Any:
        param = _parse_param(getattr(argv, "custom_action_param", None))
        js: Optional[JobSet] = _STATE.get("jobset")
        # 仅计数失败时不阻塞进关。真正发生切表时，注入失败不能沿用旧链。
        if js is None:
            _log("重开计数：作业集还没载入，跳过（不阻塞进关）")
            return _ok()
        try:
            lv = _ensure_tracker(param).count
        except Exception as e:
            _log(f"重开计数：取关卡失败（{type(e).__name__}: {e}），跳过（不阻塞进关）")
            return _ok()

        if _STATE.get("awaiting_reselect"):
            # 换阵重开后的第一次进局。写入失败时保留标记，禁止走回旧的重开路径。
            target = _pick_table(js, lv)
            if not _inject_fight(context, target):
                return _fail()
            _STATE["awaiting_reselect"] = False

        loop = NODE_LOOP_CHAIN_BOSS if param.get("是boss关") else NODE_LOOP_CHAIN
        restart_next = _STATE.get("block_restarts", {}).get(loop)
        if restart_next:
            try:
                _override_pipeline(context, {loop: {"next": list(restart_next)}})
            except Exception as exc:
                _log(f"恢复自由链收尾去向失败：{exc}")
                return _fail()

        # ★ 2026-12-07：**每个「进关事件」都把圈数计步器归零**（普通关 + boss）。
        #   重开打的是同一关、表号也没变，计步器的键不变 —— 不归零的话上一次没
        #   数够的残数会被这次接着数（阈值 3、上次停在第 3 圈 -> 这次跑一圈就收尾）。
        #   放在这里是因为本节点就是「进关」的唯一必经点（每个进关事件只跑一次）。
        _reset_loop_gates()

        # ★ 2026-12-06：计数点改成「进入到局内」的必经节点 —— 每个进关事件只跑一次，
        #   不再靠 2 秒时间窗猜「是不是同一次进关」（那套猜法会把慢单次链误判成重开、
        #   又会吞掉 2 秒内的真重开）。
        #   首次进关 / 过关进新关 -> 计数归位（不算重开）；其余 -> 重开 +1。
        first = not _STATE.get("fight_seen")
        _STATE["fight_seen"] = True
        passed = bool(_STATE.pop("just_passed", False))
        self_restart = _STATE.pop("self_restart", False)
        # 普通关没有 Stage。到了进局节点才确认预热卡组已生效，供下一关判断能否复用。
        planned = _STATE.get("planned_lineup_sig")
        if planned is not None and _STATE.get("lineup_sig") is None:
            _STATE.update(lineup_sig=planned, planned_lineup_sig=None,
                          lineup_is_boss=bool(param.get("是boss关")))
        if first or passed:
            _special_on_pass()
            _log(f"重开换表：第 {lv} 关"
                 f"{'（过关进入）' if passed else '（首次）'}，计数归位")
            _special_dbg(f"PIPE tick lv={lv} first={first} passed={passed} -> reset")
            return _ok()

        if self_restart:
            # 本次换阵自己发起的重开不计数。首次进关和过关也必须消费该标记。
            _log("重开换表计数：本次重开由换阵容触发 -> 不计入")
            _special_dbg("PIPE tick (self-restart, not counted)")
        else:
            # ★ boss 判定（2026-11-18 修）：原来这里写死 `bool(param.get("是boss关"))`，
            #   而 pipe 节点没传这个参数 -> 恒为 False -> boss 关切表会注入普通卡组。
            #   改用 _resolve_is_boss：param 有就用 param，没有就吃「本关」记下的判定
            #   （带跨关防染色，见它的注释）。
            is_boss = _resolve_is_boss(param, lv)
            previous = _special_state(lv, create=False)
            before = int(previous.get("active") or 0)
            previous_restarts = previous["restart"]
            _special_dbg(f"PIPE tick -> RESTART (boss={int(is_boss)})")
            _special_restart_tick(js, lv)
            after = int(_special_state(lv, create=False).get("active") or 0)
            # ★★ 关键：切表后必须**立刻把新表的阵容/种植链注入管道**，
            #   否则只改了状态（active）而管道还是旧表 -> 表现为「日志说切了、
            #   实际还是原来那套植物」（2026-11-17 用户实测踩到）。
            if after >= 1 and after != before:
                new_t = js.tables[after - 1]
                reselect = (new_t.lineup_sig(is_boss) != _STATE.get("lineup_sig")
                            or _needs_artifact(new_t, is_boss))
                if not JobSetStage._apply_table(context, js, new_t, is_boss, lv=lv, reselect=reselect):
                    # 本次换表未生效。还原切换轨迹，下一次进关可以重试。
                    st = _special_state(lv)
                    st["chain"].pop()
                    st["active"] = before
                    st["restart"] = previous_restarts
                    _log(f"表{after} 注入失败，已撤回本次重开换表")
                    return _fail()
                if reselect:
                    _STATE.update(self_restart=True, awaiting_reselect=True)
                    _log(f"表{after} 需要重新选卡或换神器，先重开选卡，再执行新表单次链")
                _special_dbg(f"INJECT table{after} plants={new_t.eff_plants(is_boss)}")
        return _ok()


@AgentServer.custom_action("JobSetPlan")
class JobSetPlan(CustomAction):
    """局外决定换不换阵容，并播报当前关卡/表。

    参数（全部可选）：

        {
          "训练模式": false,   # true = 无条件换阵（每关都重选，训练模式用）
          "计数": false,       # true = 顺便把计数器 +1（把 tick 与 plan 合成一个节点时用）
          "未变节点": "无尽挑战_跳转_未变",
          "变化节点": "无尽挑战_跳转_变化"
        }

    「表有没有变」是拿**计数器算出来的表**和**当前已注入的表**比：

        _STATE["plan_table_index"]  ← 由 _apply_table() 维护，
                                       JobSetLoad 预热时也会设为「预计表」

    所以它不是「猜」——起始关卡是真的，算出来的表就是对的表。
    """

    def run(self, context: Context, argv) -> Any:
        param = _parse_param(getattr(argv, "custom_action_param", None))
        js: Optional[JobSet] = _STATE.get("jobset")
        if js is None:
            _log("尚未载入作业集（JobSetLoad 未执行）-> 无法判断阵容")
            return _fail()
        tr = _ensure_tracker(param)
        # 写入可能在最后一个闸门才失败。重试同一过关事件时，只应推进一次关卡。
        old_level = copy(tr.state)
        old_special = _STATE.get("special")
        passed = _STATE.get("just_passed", False)

        def fail_plan():
            tr.state = old_level
            _STATE.update(special=old_special, just_passed=passed)
            _clear_table_state()
            return _fail()

        # ---- 可选：顺便计数（合并节点时用）----
        if param.get("计数"):
            before = tr.count
            lv_new = tr.tick()
            _log(f"过关计数：{before} -> {lv_new}（已点继续挑战/继续训练）")
            # ★ 撞上限（tick 被钳制，如 149 -> 149）：本轮无尽已结束，
            #   后面走的是重置流程而不是下一关 —— 明确播报，别再打出
            #   「沿用表X 直接开打」这种误导性计划（2026-10-10 卡点事故）。
            if lv_new == before and js is not None and js.max_level \
                    and before >= js.max_level:
                _log(f"🏁 已达关卡上限 {js.max_level}：本轮无尽结束，"
                     f"等待「重置」流程走完（重置完毕 -> 自动计数归位）")
            # ★ 过关 -> 打「刚过关」标记（下一次进局内不算重开）+ 作废旧尝试状态
            _STATE["just_passed"] = True
            _special_on_pass()
        # ★ 每关开局把 boss 判定清零 —— 它是「只进不出」的粘滞状态：
        #   boss 关由头像路径（无尽局内_BOSS关种植，param 显式 true）置 True，
        #   但原来没有任何代码负责置回 False，导致 boss 关的**下一关**被
        #   染色成 boss（91 关误判事故）。本节点每关开局必跑（局外），
        #   是最天然的复位点；JobSetFight 侧另有「按关卡号钉住」的双保险。
        _STATE["is_boss"] = False
        _STATE["is_boss_level"] = None

        # ---- 适配世界校验（每任务一次；「当前世界」由 16 个世界 case 注入到
        #   **本节点**的 custom_action_param。不走 JobSetLoad 的 param ——
        #   起始关卡 option 也写那个字段，GUI 按字段整体会合，后应用的 option
        #   会把先应用的整个 custom_action_param 顶掉（2026-10-22 起始关卡
        #   丢失事故：日志显示 GUI 先后应用 {起始关卡:1} 与 {当前世界:…} 到
        #   同一节点同一字段，起始关卡被顶没）。Plan 双节点
        #   （无尽局内_过关_正赛/训练）的 param 只有世界 option 一个写入者，
        #   注入时静态键「训练模式/计数」按 pipe 原值原样带上。）----
        if not _STATE.get("world_checked"):
            _STATE["world_checked"] = True
            _wnote = _check_world(js, str(param.get("当前世界") or "").strip())
            if _wnote:
                _log(_wnote)

        lv = tr.count
        table = _pick_table(js, lv, bool(param.get("是boss关")))
        training = bool(param.get("训练模式"))
        # ★ 识别过程日志：关卡 -> 表 是怎么算出来的（用户核对计数器/覆盖区间用）
        _log(f"选表：关卡{lv} -> 表{table.index + 1}"
             f"（覆盖 {table.level_range()}；"
             f"表内普通关植物 {table.plants[:4]}"
             f"{'…' if len(table.plants) > 4 else ''}，编队={table.squad}）")
        # ★ 记下来给 _inject_lineup 用：训练模式永不跳过清空/选卡
        #   （节点参数只有 JobSetPlan 有，Fight/Stage 的注入路径读不到）。
        _STATE["training"] = training
        if os.getenv("MAAPVZ_IOS_RUNTIME_CONFIG") and isinstance(param.get("当前世界"), str):
            _STATE["ios_endless_world"] = param["当前世界"].strip()
        if training and os.getenv("MAAPVZ_IOS_RUNTIME_CONFIG") and param.get("当前世界"):
            _STATE["ios_training_world"] = str(param["当前世界"]).strip()

        # ★ 「自动计数」没跑成时必须喊一声（2026-10-29 日志实锤）：那次全程没有
        #   `📟 自动计数` 行 —— 节点没被触发（OCR 没认到「第」），计数器就完全是
        #   option「起始关卡」的值，而日志一个字都不提。用户于是无从判断
        #   「计数器对不对」，只能靠事后复盘。只提醒一次，不刷屏。
        # ★ 2026-11-01 修：这里原来打印的 `lv` 是**本节点刚 tick 之后**的计数器，
        #   却写成「option「起始关卡」= N」—— 填 1 会报成 2（用户实报）。
        #   现在报 option 原值（JobSetLoad 记下的 `option_start`）+ 此刻计数器，
        #   两个数一起给，用户一眼能看出差在哪。
        if not _STATE.get("autocount_seen") and not _STATE.get("autocount_warned"):
            _STATE["autocount_warned"] = True
            _opt = _STATE.get("option_start")
            _opt_txt = (_opt if isinstance(_opt, int) and _opt > 0 else "未填")
            _log(f"⚠️ 本次任务「自动计数」没跑成（没认到主界面「第X关」）—— "
                 f"关卡号来自 option「起始关卡」= {_opt_txt}（尚未用画面校准；"
                 f"此刻计数器 = {lv}）；若它与游戏里显示的关卡不一致，"
                 f"整局都会偏，请核对")

        # ---- 播报（每关都报；两种模式都经过本节点）----
        # ★ 「本关是否 boss」此时还不知道（头像识别在局内才发生），
        #   param 里的「是boss关」键早已没人传 —— 只能用计数器**预测**：
        #   boss 关恒定 5 的倍数、计数器有 snap_boss 对齐，
        #   所以 lv % 5 == 0 即「预计 boss 关」（仅影响显示，不影响判定）。
        _log(f"📋 {tr.status_line(table, lv > 0 and lv % _BOSS_SNAP == 0)}")

        # ★ 补给预告（只有正赛有补给，且只在 boss 关**前一关**出现）：
        #   用户说明：84 关末尾点继续挑战 -> 直接出现补给选择（因为 85 是 boss 关）。
        #   也就是说 count % 5 == 0 的那一关（= 即将开打的这一关）是 boss 关时，
        #   补给界面才会出现。
        #
        #   把它打出来是给用户**核对计数器**用的：
        #     日志说到 boss 关，但游戏里没出现补给 -> 计数器偏了（或起始关卡填错）
        #     游戏里出现了补给，但日志没说 boss 关 -> 同上
        if not training and lv > 0 and lv % _BOSS_SNAP == 0:
            _log(f"⚔️ 第 {lv} 关是 boss 关 -> 本关开始前应出现「补给选择」"
                 f"（没出现的话说明计数器偏了，请核对起始关卡）")

        # ---- 决定要不要换阵 ----
        used = _STATE.get("plan_table_index")
        need, reason = plan_decision(training, used, table.index)

        # ---- ★ 阵容维度修正（boss 拆分 + 阵容相同跳过，纯函数在 lineup_gate_adjust）----
        #   闸门原来只看「表变没变」。现在一张表有普通/boss 两套阵容：
        #     · 表没变，但下一关形态的阵容 ≠ 当前生效阵容
        #       （boss 单独配卡/编队）-> 按「变化」走：清空卡牌重选；
        #     · 表变了，但阵容 == 当前生效阵容 -> 按「未变」走：
        #       跳过清空/选卡/编队直接开打，只换种植链（compiled 照表切换）。
        #   训练模式永远每关重选（用户设定），不做跳过。
        #   boss 预判用计数器（lv % 5 == 0，与补给预告同口径）——
        #   局外此刻还没有头像识别可用。
        upcoming_boss = lv > 0 and lv % _BOSS_SNAP == 0
        # 不换编队也会消耗次数。每关核对，不只在切换编队后的第一关核对。
        try:
            _inject_ios_squad_slots_guard(context, table, upcoming_boss)
        except RuntimeError as e:
            _log(str(e))
            return fail_plan()
        need2, adj = lineup_gate_adjust(
            training, need, table, upcoming_boss, _STATE.get("lineup_sig"),
            _STATE.get("lineup_is_boss"))
        if adj:
            _log(f"★ 阵容维度修正：{adj}")
            reason = f"{reason}；{adj}"
        # 表切换和阵容切换都只应用一次。重复注入神器会把刚接好的选神器路径还原。
        if need or need2:
            if not JobSetStage._apply_table(context, js, table, upcoming_boss,
                                            lv=lv, force_pick=need2):
                return fail_plan()
        else:
            # 战前动作和补给都可能回到选卡页。同表也要把无需重选的动作置空。
            try:
                _inject_lineup(context, table, upcoming_boss)
            except Exception as e:
                _log(f"更新战前流程失败（{type(e).__name__}: {e}）")
                return fail_plan()
        need = need2

        # ---- 用户可见 focus：关卡号（每关）+ 换表时的「当前使用」块 ----
        #   关卡号挂在 Plan 双节点上（本节点自己，每关精确触发一次 ->
        #   每关恰好一条 [Record]；2026-10-22 起不再挂开始战斗节点 ——
        #   focus 走事件携带制，那边每个识别/动作事件都复读，一关连跳多条）。
        #   「当前使用」块挂在「清空卡牌」上（2026-10-28 起骨架会跑它，
        #   但阵容未变的关卡仍可能被闸门直跳开始战斗 -> 不一定跑到）。
        #   换表但阵容相同被跳过（未变分支）时，
        #   把阵容块并到关卡号消息前面，保证换表一定有提示。
        switched = used is None or used != table.index
        if switched:
            block = _focus_lineup_block(table, upcoming_boss)
            _set_focus(context, NODE_CLEAR_CARDS, block)
        else:
            block = None
        lv_msg = _plan_level_msg(lv, tr.state.last_before_tick,
                                 bool(param.get("计数")))
        if block and not need:
            lv_msg = block + "\n" + lv_msg
        _set_focus(context, NODE_PLAN_NORMAL, lv_msg)
        _set_focus(context, NODE_PLAN_TRAINING, lv_msg)

        # ---- 翻闸门（每次都写，避免残留上一次的判断）----
        #
        # ★ 「不给这个参数」和「显式给空串」是两件事：
        #     · 不带 "未变节点"      -> 用默认名（GATE_UNCHANGED）
        #     · "未变节点": ""       -> 这条模式**没有**这个闸门，跳过不写
        #   例：训练模式**永远**换阵，「未变」闸门根本用不上，
        #   传空串就不会去写它（免得凭空创建一个垃圾节点）。
        _gu = param.get("未变节点", GATE_UNCHANGED)
        gate_u = str(_gu).strip() if _gu else ""
        _gc = param.get("变化节点", GATE_CHANGED)
        gate_c = str(_gc).strip() if _gc else ""

        patch: Dict[str, Any] = {}
        if gate_u:
            patch[gate_u] = {"enabled": not need}
        if gate_c:
            patch[gate_c] = {"enabled": need}
        if patch:
            try:
                _override_pipeline(context, patch)
            except Exception as e:
                _log(f"翻跳转闸门失败（{type(e).__name__}: {e}）")
                return fail_plan()
        else:
            _log("⚠️ 未提供任何闸门节点名 -> next 分支不会被切换")

        _log(f"局外换阵：{reason} -> "
             + ("回「清空卡牌」重选阵容" if need else "直接「开始战斗」开打"))
        return _ok()


# ---------------------------------------------------------------------------
# JobSetLoad —— 挂在「无尽挑战_加载作业集代码」
# ---------------------------------------------------------------------------

def _clear_table_state() -> None:
    """清除已注入的表和阵容记录。部分写入失败后，重试必须重新应用完整配置。"""
    _STATE.update(
        table_index=None, locked_level=None, plan_table_index=None, planned_lineup_sig=None,
        lineup_sig=None, lineup_is_boss=None, artifact_sig=None, artifact_gate=None,
        fail_after=None, block_restarts={},
    )


def _reset_round_state() -> None:
    """清理单轮无尽状态。关卡回落时保留作业集、计数器、训练模式和本任务的提示记录。"""
    _clear_table_state()
    _STATE.update(
        special=None, stage_seen=False, seen_stages=set(),
        self_restart=False, awaiting_reselect=False, fight_seen=False, just_passed=False,
        is_boss=False, is_boss_level=None,
    )
    _reset_loop_gates()


def _reset_run_state() -> None:
    """新任务和换作业集都从空状态开始，连同世界校验、日志去重和两侧圈数。"""
    if os.getenv("MAAPVZ_IOS_RUNTIME_CONFIG"):
        from actions.batch_swipe import BatchSwipe
        from endless_slot_bindings import commit
        BatchSwipe._IOS_BOSS_FEED_ANCHOR = None
        commit(None, {}, {})
    _STATE.clear()
    _STATE.update(jobset=None, tracker=None, error=None)
    _reset_round_state()


@AgentServer.custom_action("JobSetLoad")
class JobSetLoad(CustomAction):
    """载入作业集 + 初始化关卡计数器。

    custom_action_param：
        {
          "作业集代码": "pvz_20260926_015808",   // 缺省读 jobs/current.json
          "起始关卡": 87,                          // ★ 由 MAA option「无尽_起始关卡」填入
          "重置": true,                            // 重新开始任务 -> 清空计数器
        }

    ★ 本节点的 custom_action_param **只允许「无尽_起始关卡」一个 option 写**：
      GUI 的 option 会合是「同节点同字段整体替换」，再有一个 option 写这个
      字段就会把 起始关卡/重置 顶没（2026-10-22 事故：世界 case 曾把
      「当前世界」注入这里，把起始关卡顶丢）。当前世界改注到 JobSetPlan
      双节点，世界校验在 JobSetPlan 首跑时做。

    ★ 「起始关卡」是**必需**的：砍掉 OCR 后关卡号只由它 + 计数器推出。
      没填 -> 计数器从 0 起 -> 表选择落回第 1 张表（日志会告警）。
      option 侧接线见 task/endless_ref/endless_ref.json 的「无尽_起始关卡」。

    ★ 旧版的计数器调参键（初始分/封顶分/加分/扣分/容差）**已废弃** ——
      没有 OCR 就没有得分期望。传了也会被忽略。

    失败（作业集不存在/未选择）时返回 success=False，
    让 pipeline 走它的失败分支，而不是静默用错配置。
    """

    def run(self, context: Context, argv) -> Any:
        param = _parse_param(getattr(argv, "custom_action_param", None))

        # 每次加载都是新任务起点。即使新文件读取失败也不能继续使用上一个作业集。
        _reset_run_state()

        # ---- 载入作业集 ----
        code = str(param.get("作业集代码") or "").strip()
        try:
            js = load_jobset(code or None)
        except JobSetError as e:
            _STATE["error"] = str(e)
            _log(f"载入失败：{e}")
            return _fail()
        except Exception as e:  # pragma: no cover
            _STATE["error"] = str(e)
            _log(f"载入异常：{type(e).__name__}: {e}")
            return _fail()

        _STATE["jobset"] = js
        _STATE["error"] = None
        _log(f"已载入作业集「{js.name}」 code={js.code} 表数={len(js.tables)}"
             f"（重开次数/换表指针/圈数 已归零）")
        for t in js.tables:
            _log(f"  表{t.index + 1} 关卡{t.level_range()} 植物={t.plants}")

        # ---- 覆盖重叠检查（图层模式）：同一关被多张表覆盖时，**先涂的赢** ----
        #   2026-10-22 事故：表1{1,2} 与 表2{2,3} 都覆盖第 2 关，用户以为
        #   第 2 关会用表2，实际归属表1。载入时大声报出来，别静默。
        if js.layered:
            _overlap: Dict[int, List[int]] = {}
            for _lv in range(1, (js.max_level or 149) + 1):
                _own = [t.index + 1 for t in js.level_tables if t.covers(_lv)]
                if len(_own) > 1:
                    _overlap[_lv] = _own
            if _overlap:
                _samples = sorted(_overlap.items())[:3]
                _txt = "；".join(
                    f"关卡{l}: 表{'/表'.join(map(str, o))}→表{o[0]}"
                    for l, o in _samples
                )
                _log(f"⚠️ 图层覆盖重叠 {len(_overlap)} 关（{_txt}"
                     f"{' …' if len(_overlap) > 3 else ''}）：先涂的表生效；"
                     "想换归属就在编辑器「布局配置」里把先涂的那格擦掉")

        # ---- 计数器 ----
        #
        # ★ 起始关卡由用户在 MAA option 里填（他会在 option 界面自己加输入框）。
        #   有了它，**开局前就知道当前在第几关**，于是：
        #     · 能直接算出该用哪张表（不用等进局内识别）
        #     · 换卡可以发生在**局外**（这就是「不重开」的关键）
        tr = from_params(param)
        # ★ 记下 option 的**原值**（2026-11-01）：JobSetPlan 的「自动计数没跑成」
        #   警告要报这个值，不能用 tick 之后的计数器（填 1 报成 2 的实锤）。
        _STATE["option_start"] = tr.count
        if tr.count > 0:
            _log(f"起始关卡={tr.count}（由参数给定，填的是「你要打的那一关」，"
             f"与主界面显示的数字一致）")
        else:
            _log("未给定起始关卡 -> 计数器暂从 0 起；若流程走「自动计数」节点，"
                 "会用主界面识别到的关卡号覆盖，否则请在 option 里填「起始关卡」")
        _STATE["tracker"] = tr

        # ---- ★ 起手锚点对账（2026-11-01，只读、绝不点击、**绝不改用户填的值**）----
        #   为什么需要：唯一能读出「游戏里到底第几关」的就是这个 OCR。
        #   而 `无尽挑战_自动计数` 只挂在「主界面点开始挑战」那条路径上
        #   （01_endless_plant_ref.json:45-86）；任务若已经在选卡/结算界面起手，
        #   走的是 `无尽挑战_识别开始战斗`（02:2-23），**根本不经过它** ——
        #   实测 2026-11-01 两局（143 / 72 关）框架日志里该节点出现 0 次。
        #
        #   ★ 为什么只播报不采信（2026-11-01 用户定稿）：
        #     用户手填「起始关卡」时本来就不走自动计数，option 是**他给的事实**，
        #     不能被画面覆盖。这里只做对账：
        #       · 一致 -> 一句「一致」（说明这一局的绝对数是可信的）
        #       · 不一致 -> 响一声，让他自己改 option
        #     ★ 这也是**唯一**能发现「计数器整体偏 5 的整数倍」的地方：
        #       偏 5k 时 boss 头像、补给屏、snap 全都看不出来（补给出现的位置在
        #       计数器上仍是 5 的倍数），只有绝对读数能戳破。
        _anchor = _probe_auto_count(context)
        if _anchor is not None:
            if tr.count <= 0:
                _log(f"📟 起手锚点：主界面显示「第{_anchor}关」"
                     f"（option 未填起始关卡，仅供参考）")
            elif _anchor == tr.count:
                _log(f"📟 起手锚点：主界面显示「第{_anchor}关」（与起始关卡一致）")
            else:
                _log(f"⚠️ 起手锚点：主界面显示「第{_anchor}关」，而 option"
                     f"「起始关卡」= {tr.count}（差 {_anchor - tr.count:+d} 关）—— "
                     f"以 option 为准不改动；若游戏里确实是第{_anchor}关，"
                     f"请改正「起始关卡」")
            _STATE["autocount_seen"] = True
            _set_focus(context, NODE_AUTO_COUNT, _focus_level_line(_anchor))

        # ---- 当前阵容（预热） ----
        #
        # ★ 这里**故意不锁表**（table_index 保持 None）。
        #   原因：JobSetLoad 只是「预热」—— 它按起始关卡预估一张表，
        #   把选卡/编队参数先注入好，让首帧进选卡界面时就有东西可用。
        #   但「本关用哪张表」的**最终决定权**在 JobSetStage / JobSetFight
        #   （它们才知道是不是 boss 关、以及换阵流程走到哪一步）。
        #
        #   把 table_index 保持 None -> 首次进关一律按「第一次进表」处理，
        #   不会因为「预估表 ≠ 实际表」而误触发换阵容。
        # 预热强制恢复完整选卡动作，实际生效的阵容签名等到进关再记录。

        # ★ 有了计数器，这里的「预估」不再是「猜」—— 起始关卡就是真实关卡。
        #   （若流程走了「无尽挑战_自动计数」，它识别出主界面关卡号后会
        #   再调一次预热，把这里可能不准的预热纠正过来。）
        lv = tr.count if tr.count > 0 else 1
        # ★ v3：灌注失败（老格式 compiled）= 链必然空转 -> 直接 fail-fast，
        #   让用户马上去重存作业集，而不是开局后静默空跑。
        if not _prewarm_for_level(context, js, lv):
            _STATE["jobset"] = None
            return _fail()

        # ---- 无尽局外 80 选卡（作业集级 outer_pick -> 80 选卡 custom 节点）----
        try:
            _apply_outer_pick(context, js)
        except Exception as e:
            # 局外选卡闸口依赖这次写入，继续运行可能走上一个作业集的分支。
            _reset_run_state()
            _STATE["error"] = f"局外选卡注入失败（{type(e).__name__}: {e}）"
            _log(_STATE["error"])
            return _fail()

        # ---- ★ 预留接口提示（作业集级：世界作业链 / 正赛模式检查）----
        #   只打日志、不写 override —— 用户要求「先留接口、以后再实现」（§10.10）。
        #   将来「智能识别当前世界后替换对应阵容」就在这里落地（current_world
        #   由 option「选择世界」注入，_check_world 已经在读它）。
        _reserved_notice(context, js)

        # ---- 用户可见 focus：已加载作业集 + 当前关卡 + 当前使用阵容 ----
        #   写在本节点（无尽挑战_加载作业集代码）上，节点完成时弹出；
        #   阵容块按预估表（与预热同口径）生成。
        #
        #   ★ 2026-10-31：**关卡号提前到这里播报**（用户要求「加载作业集时
        #     先播一遍，别等点了继续挑战才说」）。原来只有 JobSetPlan 在过关
        #     时播，而那时**已经是下一关**了 —— 开局的第一关永远没有播报。
        #     计数器为 0（本地作业集没配「起始关卡」）时如实播「待识别」，
        #     真正的关卡号由 JobSetAutoCount 识别后补报。
        table0 = _pick_table(js, lv)
        # ★「（未校准）」只在**开局这一条**播报上带一次（2026-11-01 用户要求），
        #   每关的 `关卡数:N` 一律不带 —— 免得变成噪音。
        lv_line = _focus_level_line(lv, tr.count > 0,
                                    uncalibrated=not _STATE.get("autocount_seen"))
        _set_focus(context, NODE_LOAD,
                   f"已加载作业集：{js.name}\n"
                   + lv_line + "\n"
                   + _focus_lineup_block(table0, lv > 0 and lv % _BOSS_SNAP == 0))
        _log(f"📋 开局播报：{lv_line}"
             f"（预计表{table0.index + 1}，关卡 {table0.from_level} 起）")

        return _ok()


# ---------------------------------------------------------------------------
# 起手锚点探测（只读：截一帧 + 跑一次「第X关」识别，绝不点击，绝不改计数器）
# ---------------------------------------------------------------------------


def _probe_auto_count(context: Context) -> Optional[int]:
    """截一帧、跑一次 `无尽挑战_自动计数` 的识别，读到关卡号就返回。

    ★ 只读：不点击、不改流程。认不到（当前不是主界面 / ROI 里没有「第X关」）
      返回 None，调用方闭嘴即可。

    ★ 为什么要它：这个节点本身只挂在「主界面点开始挑战/继续挑战」那条路径上
      （01_endless_plant_ref.json:45-86）；任务若已经在选卡/结算界面起手，走的是
      `无尽挑战_识别开始战斗`（02_endless_plant_choose_ref.json:2-23），
      **根本不经过它** —— 实测 2026-11-01 两局（143 / 72 关）框架日志里该节点
      出现 0 次，计数器全程 = option 起始关卡 + 过关次数，绝对值从未被核对。
    """
    try:
        image = context.tasker.controller.post_screencap().wait().get()
        reco = context.run_recognition(NODE_AUTO_COUNT, image)
    except Exception as e:
        _log(f"起手锚点：跳过（{type(e).__name__}: {e}）")
        return None
    return _level_candidate(_reco_all_texts(reco))[1]


# ---------------------------------------------------------------------------
# JobSetAutoCount —— 挂在「无尽挑战_自动计数」
# ---------------------------------------------------------------------------

@AgentServer.custom_action("JobSetAutoCount")
class JobSetAutoCount(CustomAction):
    """自动计数：把主界面识别到的「第X关」设为计数器初始关卡。

    挂在「无尽挑战_自动计数」上（recognition=OCR 盯主界面的关卡名区域）。
    OCR 命中后 MAA 会把识别详情随 argv.reco_detail 传进来，
    这里解析出关卡号并设为计数器初始值：

        「第87关」 -> 87 -> tracker.reset(87)

    ★ 设完关卡必须**重新预热**选卡/编队：JobSetLoad 预热时计数器可能还是
      option 里的「起始关卡」（甚至 0），预热的表不一定是要打的表。

    ★ 语义（2026-10-22 用户定稿）：计数器初值 = option「起始关卡」；
      流程路过本节点且 OCR 读出数字 -> 覆盖成主界面真实关卡。
      读不出（数字被 OCR 成字母，实锤「第NUM}关」）-> 全候选扫描 +
      重截重试 3 次，仍不行才保持 option 兜底值（不致命，流程继续）。
    """

    def run(self, context: Context, argv) -> Any:
        # ---- 1) 解析关卡号：先吃 argv 的识别详情（全部候选），不行就重截重试 ----
        #   ★ 2026-10-22 实锤：数字偶发被 OCR 成字母（「第NUM}关」），
        #     单帧识别烂了 -> 自动计数覆盖不了 option 的「起始关卡」。
        #     期望语义：计数器初值 = option 起始关卡；自动计数读出数字就覆盖。
        #     所以解析失败时重截重试（屏幕动画微动，重试有机会读出数字）；
        #     重试也全灭 -> 保持 option 兜底值，不算故障。
        texts = _reco_all_texts(getattr(argv, "reco_detail", None))
        after_reset = _parse_param(getattr(argv, "custom_action_param", None)).get("重置后") is True
        text, lv = _level_candidate(texts)
        # Only the dedicated reset-success OCR node can advance this path.
        # “第1天” cannot calibrate; nor can an old “第150关” frame.
        if after_reset and not any(
                re.fullmatch(r"第\s*1\s*关", t.strip()) for t in texts):
            _log("重置后尚未确认第1关，未清理关卡计数或表锁")
            return _fail()
        if after_reset:
            text, lv = next(t for t in texts if re.fullmatch(r"第\s*1\s*关", t.strip())), 1
        terminal_label = re.compile(rf"第\s*{DEFAULT_MAX_LEVEL + 1}\s*关")
        if not after_reset and any(terminal_label.fullmatch(t.strip()) for t in texts):
            _log(f"发现第{DEFAULT_MAX_LEVEL + 1}关结算标记，不计入作业集；继续原版最后一关流程")
            return _ok()
        if lv is None:
            import time as _time
            for attempt in range(3):
                try:
                    _time.sleep(0.3)
                    image = context.tasker.controller.post_screencap().wait().get()
                    reco = context.run_recognition(NODE_AUTO_COUNT, image)
                except Exception as e:
                    _log(f"⚠️ 自动计数：重试 {attempt + 1}/3 识别异常"
                         f"（{type(e).__name__}: {e}）")
                    continue
                texts = _reco_all_texts(reco)
                _log(f"自动计数：重试 {attempt + 1}/3 识别过程 候选文本={texts[:6]}")
                if any(terminal_label.fullmatch(t.strip()) for t in texts):
                    _log(f"发现第{DEFAULT_MAX_LEVEL + 1}关结算标记，不计入作业集；继续原版最后一关流程")
                    return _ok()
                candidate, lv = _level_candidate(texts)
                if lv is not None:
                    text = candidate
                    _log(f"📟 自动计数：首帧没读出数字，重试第 {attempt + 1} 次成功")
                    break
        if lv is None:
            cur = _STATE.get("tracker")
            # ★ 播报也要写一遍（2026-10-31）：focus 是节点上的**粘滞字段**，
            #   这一轮没读到数字就 return 的话，上一轮写进去的「当前关卡：111」
            #   会在新一轮开局（重置后是第 1 关）原样再弹一次 —— 用户会以为
            #   计数器没重置。所以失败分支按计数器现值覆盖一遍。
            _set_focus(context, NODE_AUTO_COUNT,
                       _focus_level_line(cur.count if cur else 0, bool(cur and cur.count)))
            _log(f"⚠️ 自动计数：识别文本「{text}」里没解析出关卡号（含重试 3 次）"
                 f" -> 保持计数器原值（{cur.count if cur else 0}"
                 f"{'，即 option 起始关卡兜底' if cur and cur.count else ''}）")
            _log(f"自动计数：识别过程（首帧）{_reco_digest(argv)}")
            return _ok()

        tr = _ensure_tracker({})
        old = tr.count
        tr.reset(lv)
        _STATE["autocount_seen"] = True     # 本次任务确实用画面数字校准过
        _log(f"📟 自动计数：识别到「{text}」-> 计数器 = {tr.count}"
             f"（主界面这个数字就是本关要打的关卡）")
        _log(f"自动计数：识别过程 {_reco_digest(argv)} -> 解析出关卡号 {lv}")

        # ★ 用户可见播报（2026-10-31）：关卡号校准完**立刻**播一次，写在本节点上
        #   （本节点自己的 custom action 里写，节点完成时弹出 —— 与 JobSetPlan
        #   写自己要播的焦点是同一种用法）。
        #   为什么要有这一条：本节点是「开局第一关」唯一的关卡播报点 ——
        #     · 本地作业集没有 option「起始关卡」-> JobSetLoad 播的是「待识别」；
        #     · JobSetPlan 的「当前关卡」只在**过关之后**播（那时已是下一关）。
        #   所以真正的「我现在打第几关」只能由这里补上（§10.9）。
        _set_focus(context, getattr(argv, "node_name", None) or NODE_AUTO_COUNT, _focus_level_line(tr.count))

        # ★ 关卡号回落 = 新一轮无尽开始（重置流程走到「重置完毕（第1关）」
        #   会回本节点）。表锁/锁关卡号/阵容签名/神器签名全是上一轮的
        #   粘滞状态，必须一起清 —— 否则新一轮第 1 关会沿用尾表，
        #   或被「阵容相同」误判跳过选卡（2026-10-10 日志实锤：
        #   关卡1 的锁里残留着上一轮 147 的 locked_level）。
        # 第 1 关就失败重置时数字未变。局内重开不经过本节点。
        if after_reset or (old and tr.count < old) or (tr.count == 1 and _STATE.get("fight_seen")):
            _reset_round_state()
            _log(f"🏁 关卡重置 {old} -> {tr.count}：新一轮无尽，已清除换表、重开和圈数状态")

        js: Optional[JobSet] = _STATE.get("jobset")
        if js is not None:
            if not _prewarm_for_level(context, js, tr.count):
                _log("自动计数后的预热失败，请检查编译结果和节点配置")
                return _fail()
        else:
            _log("⚠️ 作业集未载入（JobSetLoad 未执行？）-> 只设了计数器，没做预热")
        return _ok()



# ---------------------------------------------------------------------------
# JobSetFight —— 局内种植：把当前表的链翻成 DSL 注入组合动作节点
# ---------------------------------------------------------------------------
#
# 链节点名 / ref 触发 / 槽位白名单等常量已搬到 compile.py（保存时预编译共用）。
# 死定义 FIGHT_NODE_TPL / GA_NODE_TPL（「每段一个节点」时代的残留）已删除。


def _resolve_is_boss(param: Dict[str, Any], lv: int) -> bool:
    """判定本关是否 boss 关（带跨关防染色，供 JobSetFight 调用）。

    1) param 显式给了 是boss关 -> 用它，并把判定**钉在本关**（供同关的
       后续空 param 调用读取 —— 链首节点会被反复触发）。
    2) param 没给 -> 只允许吃「本关」记下的 state；跨关一律普通关。

    ★ 为什么必须带关卡号：链首节点「无尽局内_单次种植/循环种植」的 param
      会被预编译注入永久覆盖成 {}（compile.py 刻意置空），跨关时 param 里
      没有任何判定信息。而 state 原来只置位、不复位 —— boss 关记下的
      True 会残留到下一关，把它染色成 boss 关（91 关误判事故）。
      JobSetPlan 每关开局还会再清一次（双保险）。
    """
    if "是boss关" in param:
        is_boss = bool(param.get("是boss关"))
        _STATE["is_boss"] = is_boss
        _STATE["is_boss_level"] = lv
        _log(f"boss 判定：参数显式给了「是boss关」={is_boss} -> 钉在本关 {lv}"
             f"（后续同关的空 param 调用沿用这个值）")
        return is_boss
    picked = (bool(_STATE.get("is_boss"))
              and _STATE.get("is_boss_level") == lv)
    _log(f"boss 判定：param 没给 -> 读本关 {lv} 已记录的判定 "
         f"{_STATE.get('is_boss')}（记录时的关卡={_STATE.get('is_boss_level')}）"
         f" -> {'BOSS关' if picked else '普通关'}")
    return picked


# ---------------------------------------------------------------------------
# 补给选取（04_endless_supply.json）
#
# 作业集里的 supplyPicks 决定补给界面的「优先拿哪个」顺序。运行时把
# 「无尽局内_补给」的 next 按作业集顺序重写，并控制两个开关：
#   · 无尽补给_使用金币查看  enabled = 作业集里有没有「查看」（固定项）
#   · 无尽局内_补给          enabled = 有没有配任何补给项
#
# ⚠️ 两个节点的位置**永远不变**：
#   · 无尽补给_使用金币查看  = 永远是 next 的第 1 个
#   · 无尽补给_兜底选择      = 永远是 next 的最后一个
#   中间那段才是按作业集顺序排列的能力项。
# ---------------------------------------------------------------------------

# 作业集里的补给项 id -> pipeline 节点名
SUPPLY_NODE_BY_ID = {
    "all":      "无尽补给_全部植物",
    "orange":   "无尽补给_橙色植物",
    "purple":   "无尽补给_紫色植物",
    "blue":     "无尽补给_蓝色植物",
    "green":    "无尽补给_绿色植物",
    "white":    "无尽补给_白色植物",
    "artifact": "无尽补给_神器",
    "sun":      "无尽补给_能量豆",
    "cucumber": "无尽补给_黄瓜",
    "view":     "无尽补给_使用金币查看",
}

# 固定位置的节点
SUPPLY_NODE_VIEW = "无尽补给_使用金币查看"
SUPPLY_NODE_FALLBACK = "无尽补给_兜底选择"
SUPPLY_NODE_ENTRY = "无尽局内_补给"


def _ranked_supply_signal(context):
    """Never reuse low-stock observations across a task, reload, boss interval or timeout."""
    import time
    signal = _STATE.get("ios_ranked_free_supply")
    if (not signal or not os.environ.get("MAAPVZ_IOS_RUNTIME_CONFIG")
            or _STATE.get("training") is not False):
        return None
    try:
        return signal if (signal["job"] is _STATE["jobset"]
                         and signal["tracker"] is _STATE["tracker"]
                         and context.get_task_job().job_id == signal["task"]
                         and _STATE["tracker"].count in (signal["level"], signal["level"]+1)
                         and 0 <= time.monotonic()-signal["time"] <= 600) else None
    except Exception:
        return None


def record_ranked_supply_stock(context, task_id, observations):
    """Call on a verified ranked selection before starting battle; does not touch the phone."""
    import time
    from .ranked_free_supply import low_priority
    if (not os.environ.get("MAAPVZ_IOS_RUNTIME_CONFIG") or _STATE.get("training") is not False
            or os.environ.get("MAAPVZ_IOS_STOCK_EXPERIMENT") != "1"):
        return
    try:
        js, tracker = _STATE["jobset"], _STATE["tracker"]
        if not task_id or context.get_task_job().job_id != task_id:
            return
        lv = tracker.count
        table = js.pick_table(lv)
        previous = _STATE.pop("ios_ranked_free_supply", None)
        priority, risks = low_priority(js, lv, observations)
        if priority:
            _STATE["ios_ranked_free_supply"] = dict(job=js,tracker=tracker,task=task_id,
                    level=lv,time=time.monotonic(),priority=priority)
            _log(f"正赛第{lv}关开战前红标低库存 {risks}；仅调整下一次免费补给候选，不推算实存")
        if priority or previous:
            JobSetFight._apply_supply(context, table)
    except Exception as exc:
        _STATE.pop("ios_ranked_free_supply", None)
        _log(f"正赛库存观察不可用，保留作业集补给：{exc}")

# 作业集里的「查看」id
SUPPLY_ID_VIEW = "view"


@AgentServer.custom_action("JobSetFight")
class JobSetFight(CustomAction):
    """局内种植：把当前表的预编译 override（compiled 块）注入 pipeline。

    参数：
        {"是boss关": false}      # boss 判定由 pipeline 侧完成并传入
        {"关卡": 55}             # 可选，缺省用计数器当前值

    ★ 只吃预编译（作业集 format:2）：链 -> BatchSwipe DSL 的编译在保存时
      由 pvz.py 调用 agent/jobset/compile.py 完成，这里零翻译直接注入。
      旧格式作业集（没有 compiled 块）会明确报错，去编辑器重新保存一次即可。
    """

    def run(self, context: Context, argv) -> Any:
        param = _parse_param(getattr(argv, "custom_action_param", None))
        js: Optional[JobSet] = _STATE.get("jobset")
        if js is None:
            _log("尚未载入作业集（JobSetLoad 未执行）")
            return _fail()

        tr = _ensure_tracker(param)
        lv = param.get("关卡")
        if lv in (None, ""):
            lv = tr.count if tr.count > 0 else 1

        try:
            lv = int(lv)
        except (TypeError, ValueError):
            lv = 1

        # ★ boss 判定：规则与防染色机制见 _resolve_is_boss 的注释
        #   （91 关误判事故的修复点）。**必须放在计数之前**：
        #   切表后的阵容注入要用这里的判定，否则 boss 关会被注入成普通卡组。
        is_boss = _resolve_is_boss(param, lv)

        # ★ 2026-12-06：「重开换表」计数**已挪到 pipe 的必经节点**
        #   （`无尽挑战_进入到局内(_boss) -> 无尽挑战_重开计数(_boss)`）。
        #   原来这里靠 2 秒时间窗猜「同一次进关」，会把慢单次链误判成重开、
        #   又会吞掉 2 秒内的真重开 —— 已删除，不再在 JobSetFight 里计数。

        # ★ 优先用 JobSetStage 已经锁定好的表，保证「选卡」与「种植」是同一张表。
        #   只有 JobSetStage 没跑过（table_index 为 None）时才自己按关卡算。
        prev_index = _STATE.get("table_index")
        if prev_index is not None and 0 <= prev_index < len(js.tables):
            table = js.tables[prev_index]
            locked_lv = _STATE.get("locked_level")
            # ★ 关卡跳出了锁定表的覆盖区间（典型：一轮打完自动计数重置
            #   147/149 -> 1，同一次任务内表锁还在）-> 必须按关卡重新选表，
            #   否则新一轮第 1 关会沿用上一轮的尾表（链条/动作全错）。
            # ★ 特殊表豁免（2026-11-02）：本关「重开换表」顶上的表往往**故意
            #   不覆盖当前关**（卡在 45 关却用 50~99 的表来救），所以不能掰回去。
            _st_plan = _special_state(lv, create=False)
            _plan_special = (int(_st_plan.get("active") or 0) == (table.index + 1))
            if not table.covers(lv) and not _plan_special:
                table = _pick_table(js, lv, is_boss)
                _log(
                    f"关卡{lv} 超出锁定表{prev_index + 1} 的覆盖区间"
                    f"（锁定时关卡={locked_lv}）-> 重新选表：表{table.index + 1}"
                )
            else:
                _log(
                    f"沿用已锁定表{table.index + 1}"
                    f"（锁定时关卡={locked_lv}，本次关卡={lv}）"
                )
        else:
            table = _pick_table(js, lv, is_boss)

        rules = table.rules(is_boss)
        kind_cn = "BOSS关" if is_boss else "普通关"

        # ---- 计数门模式（v3：循环链闸门的专用入口，只数圈不重灌）----
        #
        # 循环链每跑完一圈就回「无尽局内_循环种植(_boss)」进一次门：
        #   第 k 次进门 = 第 k 圈**刚跑完**；数够 N 圈就把 next 掰向收尾链。
        # ★ 2026-12-07 合并：普通关（loops 收尾）与 boss（收尾链）现在**共用**
        #   `_loop_gate()` 一个函数、一个口径（N 圈）。原来是两份实现：
        #   普通 `cnt > N`（总 N+1 圈）、boss `cnt >= N`（总 N 圈），
        #   同一个数字两边跑出不同圈数 —— 用户实报「前端设的次数和实际圈数不一致」。
        if param.get("计数门"):
            return _ok() if _loop_gate(context, table, lv, bool(param.get("是boss关"))) else _fail()

        # 兼容旧的单变体调度入口。先检查编译产物，写入成功后再锁表。
        switch_table = prev_index != table.index

        _log(
            f"关卡{lv} {kind_cn} -> 表{table.index + 1} "
            f"| once_chain={len(rules['once_chain'])}段 "
            f"loop_chain={len(rules['loop_chain'])}段 "
            f"end_chain={len(rules['end_chain'])}段"
        )

        _boss_short = is_boss and not any(
            rules.get(name) for name in ("once_chain", "loop_chain", "end_chain")
        )

        # ★ 只吃预编译（format:2）：作业集保存时 pvz.py 已把 override 算好写进
        #   table.compiled（normal/boss 两个变体），运行时零翻译直接注入。
        #   没有 compiled 块 = 旧格式作业集 -> 明确报错，去编辑器重新保存一次即可。
        compiled = table.raw.get("compiled")
        variant = compiled.get("boss" if is_boss else "normal") \
            if isinstance(compiled, dict) and compiled.get("v") == COMPILED_V else None
        if not (isinstance(variant, dict) and variant):
            _log("❌ 作业集没有 compiled 块（旧格式）—— "
                 "请用编辑器打开该作业集重新保存一次（保存时会自动预编译）")
            return _fail()
        override = variant
        _log(f"使用预编译 compiled（{'boss' if is_boss else 'normal'}"
             f" 变体，{len(variant)} 个节点）")

        if switch_table:
            try:
                _inject_lineup(context, table, is_boss)
            except Exception as e:
                _log(f"注入阵容失败（{type(e).__name__}: {e}）")
                return _fail()

        _STATE["is_boss"] = is_boss
        _STATE["is_boss_level"] = lv

        # 旧调度入口遇到自由链时也走完整的双侧校验、超时恢复和重开开关合并。
        if "chain_blocks" in table.non_boss or "chain_blocks" in table.boss:
            if not _inject_fight(context, table):
                return _fail()
            _STATE.update(table_index=table.index, locked_level=lv)
            return _ok()

        # （组合动作节点 / 收尾 / 收尾重开的装配已全部搬进 compile.build_fight_override，
        #   本函数只负责：选表 -> 取 compiled -> override_pipeline -> 补给。）

        # ---- 2) 「无尽局内_继续挑战」——**不覆盖**（见下方血泪注释）----

        #
        # 这个节点的内容已经写死在 03_endless_fight/0300_endless_fight.json：
        #     next = ["无尽局内_补给", "无尽挑战_选取植物_开始战斗"]
        # 曾经这里用 override 重写了一遍（内容与 pipe 完全相同），属于无用功，
        # 而且**有害**：override_pipeline 对 next 是整体替换，会顶掉
        # 「无尽模式=训练模式」任务选项里配的
        #     next = ["无尽训练_继续训练"]
        # 导致训练模式永远走不到「继续训练」。
        #
        # 教训：**不要覆盖 pipeline 里已经正确的内容** ——
        #       任务选项（task option）的 pipeline_override 优先级无法被 custom 感知，
        #       custom 一旦写同名字段就会把它顶掉。
        #       需要调整落点时，改 pipe JSON，而不是在 custom 里重写。

        # ---- 3) 自检：注入的 next 目标是否都存在 ----
        #
        # 踩过的坑：曾把「无尽局内_继续挑战」的 next 指向一个已被注释掉的节点，
        # 结果点完继续挑战后找不到后继 -> 3ms 内整条任务结束（表现为 Task.Failed）。
        # 这里在注入前先把可疑目标挑出来写日志，避免又静默断链。
        self._warn_missing_targets(context, override)

        try:
            _override_pipeline(context, override)
            _log(f"已注入 {len(override)} 个节点")
            # v3 的单次动作写在进局节点，Boss 循环与收尾各有独立节点。
            for cn, node_name in (
                ("单次", NODE_ENTER_GAME_BOSS if is_boss else NODE_ENTER_GAME),
                ("循环", NODE_LOOP_CHAIN_BOSS if is_boss else NODE_LOOP_CHAIN),
                ("收尾", NODE_BOSS_END_CHAIN if is_boss else NODE_END_CHAIN),
            ):
                body = override.get(node_name)
                dsl = (body or {}).get("custom_action_param")
                if not isinstance(dsl, str):
                    _log(f"  [{cn}链] （空）")
                    continue
                n = len(split_dsl_pieces(dsl, actions_only=True))
                _log(f"  [{cn}链] {node_name}  共 {n} 条动作")
        except Exception as e:
            _log(f"注入失败（{type(e).__name__}: {e}）")
            return _fail()

        # ---- 3.5) 收尾计数门已前置为「计数门」模式（见 run() 上半段）----
        #   v3 布局下循环种植节点只在 loops 收尾模式被接线，
        #   走到这里的一定是老 param（{}）—— 旧调度路径已随能量豆直灌退役。

        if not _boss_short and not self._apply_supply(context, table):
            return _fail()
        _STATE["table_index"] = table.index
        _STATE["locked_level"] = lv
        return _ok()

    # -- 内部 --------------------------------------------------------------

    @classmethod
    def _apply_supply(cls, context: Context, table: Any) -> bool:
        """按作业集的补给顺序覆盖「无尽局内_补给」的 next 和查看开关。

        规则（用户明确要求）：
          · 「无尽补给_使用金币查看」永远是 next 的**第 1 个**，
            enabled = 作业集里有没有「查看」
          · 「无尽补给_兜底选择」永远是 next 的**最后一个**
          · 中间那段 = 按作业集 supplyPicks 的顺序排列的能力项
          · 「无尽局内_补给」的 enabled 留给 task option 决定

        位置不变的这两个节点头尾固定，不参与排序。
        """
        picks = table.raw.get("supplyPicks")
        if not isinstance(picks, list):
            picks = []

        # 按作业集顺序映射成节点名（跳过未知 id 与「查看」本身）
        middle: List[str] = []
        seen: set = set()
        has_view = False
        for it in picks:
            if not isinstance(it, dict):
                continue
            pid = str(it.get("id") or "").strip()
            if not pid:
                # 没有 id 就用中文名兜底匹配
                nm = str(it.get("name") or "").strip()
                pid = {"全部植物": "all", "橙色植物": "orange", "紫色植物": "purple",
                       "蓝色植物": "blue", "绿色植物": "green", "白色植物": "white",
                       "神器": "artifact", "能量豆": "sun", "黄瓜": "cucumber",
                       "查看": "view"}.get(nm, "")
            if pid == SUPPLY_ID_VIEW:
                has_view = True
                continue                      # 「查看」走独立开关，不进中间列表
            node = SUPPLY_NODE_BY_ID.get(pid)
            if not node or node in seen:
                continue
            # 中间列表里也要排除两个固定位
            if node in (SUPPLY_NODE_VIEW, SUPPLY_NODE_FALLBACK):
                continue
            seen.add(node)
            middle.append(node)

        # 单轮 iOS 验收可明确禁止消费金币，普通 Android 路径保持原样。
        no_coins = bool(os.environ.get("MAAPVZ_IOS_RUNTIME_CONFIG")) and os.environ.get("MAAPVZ_IOS_ENDLESS_NO_COINS") == "1"
        if no_coins:
            has_view = False
        next_list: List[str] = ([] if no_coins else [SUPPLY_NODE_VIEW]) + middle + [SUPPLY_NODE_FALLBACK]
        signal = _ranked_supply_signal(context) if os.environ.get("MAAPVZ_IOS_STOCK_EXPERIMENT") == "1" else None
        if signal and middle:
            # A fresh supply page shows no confirm button until an ability is chosen
            # (ranked archive: 47 vs 48). On re-entry finish the already chosen card.
            # Only existing OCR matches for visible free abilities can click. Never
            # route through paid "查看" for this protection; leave its setting untouched.
            wanted = [SUPPLY_NODE_BY_ID[k] for k in signal["priority"]]
            next_list = list(dict.fromkeys([NODE_SUPPLY_CONFIRM] + wanted + middle + [SUPPLY_NODE_FALLBACK]))
            _log(f"低库存补给：已有确定则仅确认，否则按当前可见免费项选择：{next_list[1:-1]}")

        override: Dict[str, Any] = {
            # ★「无尽局内_补给」**只覆盖 next，不碰 enabled**。
            #   它的开关由 pipeline（task option / 用户设置）决定，
            #   custom 不该抢这个决定权 —— 否则用户手动关掉补给也会被强行打开。
            SUPPLY_NODE_ENTRY: {
                "next": next_list,
            },
            # 「查看」按作业集的选择开/关（位置永远在第一个）
            SUPPLY_NODE_VIEW: {"enabled": has_view},
        }

        # 「查看」节点自己的 next 也保持同样的中间列表 + 兜底
        override[SUPPLY_NODE_VIEW]["next"] = middle + [SUPPLY_NODE_FALLBACK]

        try:
            _override_pipeline(context, override)
            _log(
                f"补给：已覆盖 next 顺序（查看={'开' if has_view else '关'}；"
                f"无尽局内_补给 的 enabled 不动）-> "
                f"{' > '.join(middle) if middle else '（无中间项）'}"
            )
            return True
        except Exception as e:
            _log(f"补给覆盖失败（{type(e).__name__}: {e}）")
            return False

    @staticmethod
    def _warn_missing_targets(context: Context, override: Dict[str, Any]) -> None:
        """注入前自检：override 里所有 next 目标是否真的存在。

        存在的节点 = 本次 override 里新增的节点 ∪ 资源里已有的节点。
        找不到的就写日志告警（不阻断）—— 这类目标一旦缺失，
        运行时表现为「链走完了」-> 任务结束，很难排查，所以必须留痕。
        """
        known = set(override.keys())
        probe = getattr(context, "get_node_data", None)
        missing: List[str] = []
        for node_name, node in override.items():
            nx = node.get("next") if isinstance(node, dict) else None
            if not nx:
                continue
            for tgt in (nx if isinstance(nx, list) else [nx]):
                if not isinstance(tgt, str) or tgt.startswith(("[", "@")):
                    continue
                if tgt in known:
                    continue
                if callable(probe):
                    try:
                        if probe(tgt) is not None:
                            continue
                    except Exception:
                        pass
                missing.append(f"{node_name} -> {tgt}")

        if missing:
            _log("⚠️ 以下 next 目标在资源里找不到，运行时会断链：")
            for m in missing:
                _log(f"    {m}")
        else:
            _log("next 目标自检通过")

@AgentServer.custom_action("JobSetStage")
class JobSetStage(CustomAction):
    """纯计数器版阶段确认：取计数器关卡 -> boss 对齐 -> 必要时换阵容重开。

    ★ 已彻底砍掉天数 OCR（实测不稳：81 读成 21、87 读成 89）。
      关卡号完全由「起始关卡 + 过关计数」推导；
      boss 关靠 pipeline 侧的头像模板匹配判定，是唯一的外部校准信号。

    参数（全部可选）：
        {
          "通用重开节点": "通用_重开_暂停",     # 换阵容时调用的重开任务
          "重开后回跳节点": "无尽挑战_识别开始战斗_清空卡牌",
          "重开": false                   # true = 强制走一次换阵容（调试用）
        }
    """

    def run(self, context: Context, argv) -> Any:
        param = _parse_param(getattr(argv, "custom_action_param", None))
        js: Optional[JobSet] = _STATE.get("jobset")
        if js is None:
            _log("尚未载入作业集（JobSetLoad 未执行）")
            return _fail()

        tr = _ensure_tracker(param)

        # ---- 0) 本次任务是否首次进入阶段确认 ----
        # ★ 首次进入时重置表指针，避免沿用上一次任务的表。
        first = not bool(_STATE.get("stage_seen"))
        if first:
            _log("本次任务首次进入阶段确认")
            if param.get("重置阶段", True):
                _STATE["table_index"] = None
                _STATE["seen_stages"] = set()

        # ---- 1) 不再识别天数：关卡号完全来自计数器 ----
        #
        # ★★ 这是本轮重构的核心：**砍掉 OCR 识别**。
        #
        #   旧流程：进局内 -> OCR 读天数 -> 融合/计分 -> 判断该不该换表
        #           -> 发现该换 -> 重开 -> 回局外换卡
        #   新流程：局外已知关卡（用户填的起始关卡 + 计数器）
        #           -> 开局前就知道该用哪张表 -> 直接在局外换卡
        #
        #   之所以能砍：OCR 读数字不稳（实测 81 读成 21、87 读成 89），
        #   而「关卡号」其实可以完全由「起始关卡 + 过关次数」推出来，
        #   不需要去读屏幕上的数字。
        #
        #   为什么这样就够：本关是不是 boss 关，靠的是**头像模板匹配**
        #   （僵王的头 / 功夫僵王），是「是/否」判断而非「读一个数」，
        #   误差模型完全不同 —— 它足够可靠，可以当作唯一的外部校准信号。
        #
        # ★ boss 关判定仍由 pipeline 侧完成（「无尽挑战_局内识别boss关」）：
        #   调用顺序：进入到局内 -> 识别boss关(命中) -> 无尽挑战_确认阶段_BOSS -> 本动作
        is_boss = bool(param.get("是boss关"))
        # ★ 识别过程日志：boss 判定是「头像模板匹配」给的，这里把来源讲清楚
        #   （认错的锅在 pipeline 的「无尽挑战_局内识别boss关」节点，不在本动作）
        _log(f"阶段识别：参数「是boss关」="
             f"{param.get('是boss关') if '是boss关' in param else '（未提供）'}"
             f" -> 本关按 {'BOSS关' if is_boss else '普通关'} 处理；"
             f"本节点识别详情 {_reco_digest(argv)}")

        # ---- 1b) boss 关：计数器对齐到最近的 5 的倍数（唯一的自愈机制）----
        #
        # 依据（用户给的规律）：boss 关恒定出现在 5 的倍数关。
        # ★ 这是砍掉 OCR 之后**唯一**的校准点 —— 每隔 5 关自动纠一次偏。
        #   偏差 <= 2 能纠回正确值；更大则会对到相邻 boss（用户已知并接受，
        #   属于「起始关卡填错」的问题），日志会如实提示。
        if is_boss:
            snap = tr.snap_boss()
            # ★ 用户可见日志：每次进 boss 关都输出一行，方便他核对
            for _line in tr.snap_boss_message(snap):
                _log(_line)

        # ---- 2) 取当前关卡（来自计数器，不再 observe OCR）----
        lv = tr.count
        _STATE["stage_seen"] = True
        _log(f"计数器：{tr.describe()}")

        # ---- 3) 判断当前阶段 ----
        # ★ 2026-12-06：重开计数**已统一到**「进入到局内 -> 重开计数」节点
        #   （编译层注入，见 compile.NODE_RESTART_TICK）。这里**不再计数** ——
        #   否则同一次重开会被 Stage 和计数节点各记一次。
        #   ⚠️ `self_restart` 标记留给计数节点去 pop（这里 pop 会把它吃掉，
        #      导致换阵容触发的重开被当成真重开）。
        table = _pick_table(js, lv, is_boss)
        prev = _STATE.get("table_index")
        seen: set = _STATE.setdefault("seen_stages", set())

        to_switch = False
        reason = ""

        injected_sig = _STATE.get("lineup_sig") or _STATE.get("planned_lineup_sig")
        if param.get("重开"):
            to_switch = True
            reason = "参数强制"
        elif injected_sig is not None and injected_sig != table.lineup_sig(is_boss):
            # 例如预热按 4 关选了普通卡组，头像纠正到 5 关，同一张表也可能要重选。
            to_switch = True
            reason = "当前阵容与校准后的关卡配置不同"
        elif prev is None:
            # ★ 首次进关：跟「局外已注入的表」（plan_table_index）比，
            #   不是跟 None 比。局外 JobSetLoad 已经按计数器注入了植物，
            #   所以这里应该比对「局外配的表」和「计数器算出的表」是否一致。
            used = _STATE.get("plan_table_index")
            if used is not None and used != table.index:
                to_switch = True
                reason = (f"局外已配表{used + 1}，"
                          f"但计数器算出表{table.index + 1}（关卡{lv}）")
            else:
                reason = f"首次进关落在表{table.index + 1}（关卡{lv}），不换阵容"
        elif prev != table.index:
            # ★ 特殊表豁免（2026-11-02）：本关「重开换表」刚把表切过来时，
            #   哪怕这张表以前打过（在 seen 里）也必须换 —— 否则会被吞掉。
            _st_now = _special_state(lv, create=False)
            _spec_forced = (int(_st_now.get("active") or 0) == (table.index + 1))
            if table.index in seen and not _spec_forced:
                reason = f"表{table.index + 1} 进入过，不换"
            else:
                to_switch = True
                reason = f"进入表{table.index + 1}（关卡 {table.from_level} 起）"

        if to_switch:
            # ★ 换阵容**不改计数器**。
            #
            #   旧版这里要 `rollback_one()`，是因为：重开后会再识别一次天数，
            #   把计数多推一格，所以要退一格抵消。
            #   现在没有识别了 —— 计数器只在「点继续挑战」时 +1，
            #   而换阵容走的是另一条路（局外换卡），**不会碰计数器**。
            #   所以既不该退也不该进，保持原值。
            _log(f"★ 换阵容（{reason}）：计数器保持 {lv}")

            if not self._apply_table(context, js, table, is_boss, lv=lv, force_pick=True):
                return _fail()

            # ★ 先重开（退出当前关回到局外），再跳回清空卡牌。
            #   清空卡牌是局外节点，必须先重开退出局内才能工作。
            restart_node = str(param.get("通用重开节点") or "通用_重开_暂停")
            _log(f"换阵容 -> 重开（{restart_node}）退出当前关")
            _STATE["self_restart"] = True
            node = str(param.get("重开后回跳节点") or NODE_CLEAR_CARDS)
            # Maa 在启动失败时返回 None，子任务失败时可能返回带失败状态的详情。
            for entry in (restart_node, node):
                try:
                    detail = context.run_task(entry)
                    if detail is None or not detail.status.succeeded:
                        raise RuntimeError("未成功完成子任务")
                except Exception as e:
                    # 写入选卡参数不等于已完成选卡。保留换阵前的判断依据，允许重试。
                    _clear_table_state()
                    _STATE.update(self_restart=False, planned_lineup_sig=injected_sig)
                    _log(f"换阵容子任务「{entry}」失败（{type(e).__name__}: {e}）")
                    return _fail()
            seen.add(table.index)
            _log("换阵重开及重新选卡流程已完成")
            return _ok()

        # ---- 不换阵容：正常锁定/沿用当前表 ----
        if prev != table.index:
            if not self._apply_table(context, js, table, is_boss, lv=lv):
                return _fail()
            # ⚠️ 这里必须打**生效**植物（boss 关是 boss 卡组），别打 table.plants
            #    ——普通关列表在 boss 关打出来会把日志看成人错的
            #    （2026-10-29 用户就是被「锁定表1（关卡115，植物 […杜英投手…]）」
            #     这行误导的：实际注入的是 boss 卡组）。
            _log(f"锁定表{table.index + 1}（关卡{lv}，"
                 f"植物 {table.eff_plants(is_boss)}）")
        seen.add(table.index)

        _log(f"阶段确认完成：{reason or '维持当前表'} -> 表{table.index + 1}")

        # ★ v3：原「同步关卡到 单次种植/循环种植/BOSS关种植」的覆盖块已删除 ——
        #   三个调度节点已退役（单次链直灌能量豆节点，准备阶段双变体预灌），
        #   boss 发现后的链修正随布局自然消失，无需重灌。

        return _ok()

    # -- 内部 --------------------------------------------------------------

    @staticmethod
    def _apply_table(context: Context, js: JobSet, table: Any, is_boss: bool, *,
                     lv: Optional[int] = None, prewarm: bool = False,
                     force_pick: bool = False, reselect: bool = False) -> bool:
        """预热、关卡计划、阶段纠正和重开换表共用一次注入。预热只记录预计表。"""
        try:
            if not _inject_fight(context, table, reselect_side=is_boss if reselect else None):
                raise RuntimeError("种植链或补给写入失败")
            _inject_lineup(context, table, is_boss, prewarm=prewarm, force_pick=force_pick or reselect)
        except Exception as e:
            # 前面的覆盖可能已经写入，下一次必须重新检查完整配置。
            _clear_table_state()
            _log(f"切换表失败（{type(e).__name__}: {e}）")
            return False
        _STATE["plan_table_index"] = table.index
        if not prewarm:
            _STATE.update(table_index=table.index, locked_level=lv, planned_lineup_sig=None)
        _log(f"已{'预热' if prewarm else '应用'}作业集「{js.name}」表{table.index + 1}"
             f"（{'boss 关' if is_boss else '普通关'}）")
        return True


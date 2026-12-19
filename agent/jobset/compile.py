"""作业集 -> pipeline override 的**纯函数编译器**（无 maa 依赖）。

网页端保存接口给每张表编译出 compiled.normal / compiled.boss。
运行端直接注入这两个变体，缺少编译结果时提示用户重新保存。

为什么编译器放这里而不是 HTML 的 JS：
  DSL 语法（swipe/click/sleep/every/ref/@间隔）的规则都在 Python 的 dsl.py 里，
  移植到 JS 必然漂移。pvz.py 本来就是 Python，保存时顺手编译即可，
  「HTML 一次编译好」= 存进文件的 JSON 一次到位，不要求在浏览器里算。
"""

from math import isfinite
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import dsl as _dsl
from . import reserved as _reserved
from .engine import JobSet

# ---------------------------------------------------------------------------
# 节点名常量（与 pipeline 文件一一对应）
# ---------------------------------------------------------------------------

# 三条链的组合动作节点（0301Endless_fight_1.json）
CHAIN_NODE_TPL = "无尽挑战_组合动作_{kind}"
KIND_CN = {"once": "单次", "loop": "循环", "end": "收尾"}

# 组合动作里的 ref 触发节点（识别命中即停本批、跟随 next）
REF_SETTLE = "无尽局内_继续挑战"      # 结算画面（正赛）—— 正道点击节点（紧 ROI 停靠位）
# ★ 2026-10-10 拆分：ref/guard 的**识别**改走大 ROI 守卫节点（滑入途中即可命中、
#   提前拦停裸点链）；链的 next 仍落 REF_SETTLE（紧 ROI，只在停靠位命中 -> 点必中）。
#   两者若共用主节点：大 ROI 让主节点在滑入动画中命中 -> pre_delay 后按旧框位点空，
#   画面不动却计数+1 -> 跳转_未变超时（boss 关一天 7 次）。
REF_SETTLE_GUARD = "无尽局内_继续挑战_守卫"  # 识别专用接口节点（大 ROI，无动作无 next）
REF_LAST_WAVE = "无尽挑战_收尾"       # 最后一波（僵尸头像）-> 跳收尾链
REF_TRAIN = "无尽训练_继续训练"       # 结算画面（训练模式）
REF_FAILED = "无尽挑战_失败"          # 战斗失败画面（pipe 节点由用户自己接线）

# 链首节点（JobSetStage 的 next 落点 / 收尾链回跳落点）
NODE_ONCE_ENTRY = "无尽局内_单次种植"
NODE_ONCE_ENTRY_BOSS = "无尽局内_BOSS关种植"
NODE_LOOP_ENTRY = "无尽局内_循环种植"
NODE_END_DETECT = "无尽挑战_收尾"
NODE_END_RESTART = "无尽挑战_收尾重开"
NODE_LOOP_CHAIN = CHAIN_NODE_TPL.format(kind=KIND_CN["loop"])
# ★ 2026-12-07：普通关收尾链节点名也收成常量（runtime 的闸门函数要按关别选节点）。
NODE_END_CHAIN = CHAIN_NODE_TPL.format(kind=KIND_CN["end"])

# ★ 2026-10-11 提速改版（v3 布局）：单次链 DSL **直接灌进能量豆识别节点** ——
#   识别到能量豆的同一帧就出手，砍掉 单次种植/BOSS关种植 两个调度跳。
#   普通/boss 双变体在准备阶段一次性全灌（各自节点不相交），
#   boss 的循环链也拆成独立节点，局内识别只负责选路、不再重灌。
NODE_ENTER_GAME = "无尽挑战_进入到局内"           # 普通关：能量豆识别 + 单次链 DSL
NODE_ENTER_GAME_BOSS = "无尽挑战_进入到局内_boss"  # boss 关：同上
NODE_LOOP_CHAIN_BOSS = "无尽挑战_组合动作_循环_boss"  # boss 循环链（pipe 新增壳）
# ★ 2026-12-06：boss 循环链的**圈数闸门**（每转完一圈进一次门，数够 N 进收尾）
NODE_LOOP_ENTRY_BOSS = "无尽局内_循环种植_boss"
# ★ 2026-12-06：boss 收尾链独立节点（pipe 0301 新增壳）。
#   触发 = 「循环链跑满 N 圈」（N = 表级 endLoopCount，与普通关是同一个数）。
#   ★ 2026-12-07：原来那条「本关重开满 N 次」的触发**已删除**（见 build_fight_override 注释）。
NODE_END_CHAIN_BOSS = "无尽挑战_组合动作_收尾_boss"

# ★ 2026-12-06：重开计数节点（普通 / boss 各一个）。
#   由 compile 直接塞进「进入到局内」的 next 首位 —— 因为那个节点的 next
#   本来就会被编译层整体覆盖（pipe 里怎么写都留不住，2026-12-06 踩过）。
NODE_RESTART_TICK = "无尽挑战_重开计数"
NODE_RESTART_TICK_BOSS = "无尽挑战_重开计数_boss"

# compiled 块版本号：v3 = 能量豆直灌布局。
# 旧作业集（无 v 或 v<3）的 compiled 还指着已退役的调度节点 -> 必须重存。
COMPILED_V = 3

# ★ 误触守卫声明（guard:）：三条链固定带上 —— 动作的触点/滑动路径碰到
#   「继续挑战 / 返回入口」按钮区时，执行前先识别结算节点，已跳屏就停手跟随 next。
#   （2026-10-08 实战：收尾链误触继续挑战后，在错误界面空点六千次。）
#   区域为用户实测 ROI；按钮位置变了改这里。
#   ★ 2026-10-09 扩大：继续挑战按钮是从底部**滑入**的，旧 box 只盖停靠位，
#     滑入途中触点判定不到 -> 漏检。新 box 覆盖完整滑动路径。
#   ★ 2026-10-10 加「无尽局内_恭喜过关」放首位：过关横幅**比按钮更早弹出**，
#     且横幅阶段按钮还不可点 —— 守卫在横幅阶段拦停，残余竞态从危险降为无害；
#     模板识别比 OCR 快，命中即短路，不再跑后面的 OCR（缩短识别->点击窗口）。
#     该节点只是识别接口（不接 next、不进 next），守卫识别到后停批，
#     由节点 next 轮询等「继续挑战」出现再走正道。
GUARD_TOKEN = ("guard:无尽局内_恭喜过关|无尽局内_继续挑战_守卫|无尽训练_继续训练"
               "@@roi:642,580,312,135|312,583,312,135")

# ★ 循环链为空时注入的空动作：节点仍在，靠 next 自循环等结算。
#   sleep 稍长避免空转时疯狂刷屏。
EMPTY_LOOP_DSL = "sleep:5"

# 槽位 key -> 节点里的中文序数（白名单校验用）
_SLOT_NODE_NAME = {
    "card1": "一槽", "card2": "二槽", "card3": "三槽", "card4": "四槽",
    "card5": "五槽", "card6": "六槽", "card7": "七槽", "card8": "八槽",
    "shovel": "铲子", "feed": "喂豆",
}

LogFn = Callable[[str], None]


def _noop(_msg: str) -> None:
    pass


def _block_refs(block: Dict[str, Any]) -> List[str]:
    # 结算和失败优先于末波。只有当前块等待末波时才把它交给 BatchSwipe 识别。
    refs = [REF_SETTLE_GUARD, REF_FAILED, REF_TRAIN]
    if block["loop"] and block["rule"] == "wave":
        refs.append(REF_LAST_WAVE)
    return refs


# ---------------------------------------------------------------------------
# 三条链 -> 三个组合动作节点
# ---------------------------------------------------------------------------

def build_chain_nodes(
    rules: Dict[str, Any],
    coords: Dict[str, Any],
    swipe_ms: int,
    interval: Any,
    every_n: int = 10,
    has_end: bool = False,
    log: LogFn = _noop,
    loops_mode: bool = False,
) -> Dict[str, Optional[Dict[str, Any]]]:
    """三条链各生成一个节点。自由链复用同一段编译器，保存每步动作和每块共用的前缀。

    返回 {"once": {"node": 节点名, "kind": "once", "dsl": "..."} 或 None,
          "loop": ..., "end": ...}
    链为空时对应项为 None（不生成节点）。

    ★ 为什么整条链一个节点（而不是旧做法的「每段一个节点」）：
      旧做法节点数随链长膨胀（20+），每段跑完都要回「继续挑战」识别一次。
      现在整条链一次跑完，中途靠 every:N 定期识别结算，
      命中即停本批、跟随 next —— 既省节点又不容易乱点。
    """
    out: Dict[str, Optional[Dict[str, Any]]] = {"once": None, "loop": None, "end": None}

    def _body(chain, *, strict=False) -> str:
        def warn(msg):
            if strict:
                raise ValueError(msg.strip())
            log(msg)

        parts: List[str] = []

        # ★ 无间隔组「」：连续 noint=true 的段，其动作合成一个「a;b;c」块，
        #   BatchSwipe 内部不加间隔连发。缓冲到遇到普通段（或链尾）时 flush。
        noint_buf: List[str] = []

        def _flush_noint() -> None:
            if noint_buf:
                parts.append("「" + ";".join(noint_buf) + "」")
                noint_buf.clear()

        def _emit(seg: Dict[str, Any], seg_parts: List[str]) -> None:
            if seg.get("noint"):
                noint_buf.extend(seg_parts)
            else:
                _flush_noint()
                parts.extend(seg_parts)

        for seg in chain:
            key = str(seg.get("key") or "").strip()
            typ = str(seg.get("type") or "plant").lower()

            # ★ 预留动作段（2026-11-01，见 HANDOFF §10.10 / reserved.py）：
            #   「植物主动技能」这类**登记了但没实现**的落子动作，必须在这里
            #   明确告警后 continue —— 绝不能落到下面的通用起点逻辑，
            #   否则它会被编译成 `click:格子N_M`（= 静默点一下，动作完全错）。
            if typ in _reserved.RESERVED_SEG_TYPES:
                warn(f"  ⏳ 预留动作跳过：{_reserved.RESERVED_SEG_TYPES[typ]}"
                    f"（{seg.get('label') or key}）—— 当前版本未实现")
                continue

            # ---- 通用动作段（点波/捡豆/加速/等待/切换形态/自定义）：没有格子，整段 = 一条 DSL ----
            if typ == "action" or key.startswith("ga:"):
                r = _dsl.generic_dsl(
                    seg.get("action") or key,
                    coords,
                    seg.get("ms"),
                    seg.get("slot"),
                    seg.get("times"),
                    seg,          # ★ 整个段都当参数袋 —— 新动作免改这里
                )
                if r["dsl"]:
                    _emit(seg, _dsl.split_dsl_pieces(r["dsl"]))
                for m in r["missing"]:
                    warn(f"  ⚠️ 通用动作跳过：{m}")
                continue

            # ★ 只对**植物槽**做白名单校验。
            #   落子动作（feed/shovel/tapcell/未来扩展）不在 _SLOT_NODE_NAME 里，
            #   一刀切 continue 会把它们**静默丢弃** ——
            #   表现为「网页端配了、跑起来没执行」，非常难查。
            #   现在：植物槽必须有名（否则是真错误），其余交给下面的
            #   通用起点逻辑处理（找不到起点 -> 编译成 click:格子）。
            _is_plant_slot = key.startswith("card") or key.startswith("patch_slot")
            if _is_plant_slot and key not in _SLOT_NODE_NAME:
                warn(f"  ⚠️ 未知植物槽 {key!r}，跳过")
                continue

            # 决定这一段每株的起点
            #
            # ★★ 2026-12-10 晚：**DSL 规格优先**（用户要求「一个动作对应一套 DSL，
            #    改 JSON 就能改执行方式」）。
            #    段上带 dslTemplate / dsl（来自 static/data/action/*.json 或 15 的内置定义）
            #    时，按规格编译：{src}=起点键 / {dst}=落点键 / {ms}=滑动时长。
            #    ⚠️ 老作业集没有这两个字段 -> 完全走下面的 dslType 分支，行为不变。
            tpl = _dsl.dsl_spec_of(seg)
            src = None
            if typ == "plant":
                ordinal = _dsl.ordinal_of(seg.get("slot"))
                src = _dsl.find_slot_point(coords, ordinal) if ordinal else None
            elif typ == "feed":
                src = _dsl.find_feed_point(coords)
            elif typ == "shovel":
                src = _dsl.find_shovel_point(coords)
            elif typ == "artifactswipe":
                # ★ 拖拽类神器（魔豆等）：起点 = 神器图标初始化位置，
                #   编译成 swipe:神器位置,格子 —— 和植物"从卡片拖到格子"同构。
                src = _dsl.find_artifact_point(coords)
            # ★ typ == "tap"（点击格子）：**故意不设起点** —— 落到下面的
            #   `src is None` 分支，编译成 click:格子N_M。这正是要的语义。
            # ★ 模板显式给了 from（段上 dslFrom）-> 用 JSON 指定的起点覆盖上面按类型猜的
            if tpl:
                _from = str(seg.get("dslFrom") or "").strip()
                if _from:
                    _k = _dsl._coord_any(coords, _from)
                    if _k is None:
                        warn(f"  ⚠️ {key} 的 dslFrom「{_from}」不在坐标表里，按类型兜底")
                    else:
                        src = _k
                if src is None and "{src}" in tpl:
                    warn(f"  ⚠️ {key} 的 DSL 模板要 {{src}} 但算不出起点，该步退化为 click")
            # ★ feed/shovel/artifactswipe 本该有起点；缺起点会静默退化成
            #   「点击格子」（点格子不拖豆子/不放神器 = 什么都没做），必须告警。
            if not tpl and src is None and typ in ("feed", "shovel", "artifactswipe"):
                warn(f"  ⚠️ {typ}:{seg.get('label') or key} 无起点坐标，退化为 click")
            if strict and not tpl and src is None and typ != "tap":
                raise ValueError(f"{key} 缺少有效的动作类型或起点坐标")

            # 该段每个落点的「动作后等待」秒数（与 cells 等长，来自 waitAfter）
            waits = seg.get("waits") or []

            # ★ 滑动时长（每步独立，2026-12-03）：段上 ms 优先（0 = 瞬滑），
            #   段上没有（旧作业集/手写 JSON）才回落作业集缺省 swipe_ms。
            #   以前这里一律用 swipe_ms —— 编辑器改一个步的滑动时长会让
            #   所有滑动一起变，而滑飞弹/自定义滑动又根本不听它。
            seg_swipe_ms = max(0, _num(seg.get("ms"), swipe_ms))

            for i, cell in enumerate(seg.get("cells") or []):
                dst = _dsl.find_grass_point(coords, str(cell))
                if dst is None:
                    if strict:
                        raise ValueError(f"找不到落点 {cell}")
                    continue
                seg_parts: List[str] = []
                # ★ 连击：所有动作通用（点击/滑动都 ×N = 连做 N 次）
                n_rep = _num(seg.get("times"), 1)
                n_rep = min(9999, max(1, n_rep))
                # ★ 连击间隔 comboMs（默认 0 = 紧挨着；>0 时相邻两次间插 sleep）
                gap_rep = max(0, _num(seg.get("comboMs"), 0))
                # ★ 连击参与识别（默认开）：关掉 -> 原子连击 *n，中途不被识别打断
                watch_rep = seg.get("comboWatch", True) is not False
                if tpl:
                    # ★ 按 DSL 规格渲染（规格里可以有多个分号片段）
                    #   落子动作的占位符只有三个：{src} 起点 / {dst} 落点 / {ms} 滑动时长。
                    one = _dsl.fill_dsl_values(tpl, {
                        "src": src or "",
                        "dst": dst,
                        "ms": seg_swipe_ms,
                    })
                    # {src} 没算出来且规格要用它 -> 退化为点格子（不丢动作）
                    if not src and "{src}" in tpl:
                        one = f"click:{dst}"
                    # ★ 坐标键必须真实存在，否则整步不做 —— 宁可少点一下，也不点错位置
                    _cmiss = _dsl.dsl_missing_coords(one, coords)
                    if _cmiss:
                        warn(f"  ⚠️ {key} 的 DSL 编译失败，这一步跳过：" + "；".join(_cmiss))
                        continue
                    # 与通用动作共用分段和连击规则，multi 内的分号只分隔手指。
                    seg_parts.extend(_dsl.repeat_pieces(
                        _dsl.split_dsl_pieces(one), n_rep, gap_rep, watch_rep))
                elif src is None:
                    seg_parts.extend(_dsl.rep_parts(f"click:{dst}", n_rep, gap_rep, watch_rep))
                else:
                    seg_parts.extend(_dsl.rep_parts(f"swipe:{src},{dst},{seg_swipe_ms}", n_rep, gap_rep, watch_rep))
                # 等待：这个动作之后插入 sleep:N（BatchSwipe 支持 sleep:秒）
                try:
                    sec = float(waits[i]) if i < len(waits) else 0.0
                except (TypeError, ValueError, OverflowError):
                    sec = 0.0
                if isfinite(sec) and sec > 0:
                    seg_parts.append(f"sleep:{sec:g}")
                _emit(seg, seg_parts)

        _flush_noint()   # 链尾：把末尾的无间隔组收进「」
        return ";".join(parts)

    def _prefix(refs) -> str:
        tokens = [GUARD_TOKEN, "ref:" + "|".join(refs)]
        if every_n and every_n > 1:
            tokens.insert(0, f"every:{every_n}")
        if interval not in (None, ""):
            tokens.insert(0, f"@{interval}")
        return ";".join(tokens) + ";"

    if "chain_blocks" in rules:
        plan = rules["chain_blocks"]
        blocks = []
        for block in plan["blocks"]:
            actions = []
            for i, seg in enumerate(block["actions"], 1):
                try:
                    body = _body([seg], strict=True)
                    if not body:
                        raise ValueError("没有可执行动作")
                except ValueError as exc:
                    raise ValueError(f"自由链「{block['name']}」第 {i} 步：{exc}") from exc
                actions.append({"dsl": body, "freq": seg["freq"], "every": seg["every"]})
            blocks.append({**block, "prefix": _prefix(_block_refs(block)), "actions": actions})
        compiled = {**plan, "blocks": blocks}
        if plan["end"]["type"] == "restart":
            # 守卫在结算按钮滑入途中已能命中，此时不能让重开节点先被选中。
            compiled["interrupted_next"] = [REF_SETTLE, REF_FAILED]
        out["chain_blocks"] = compiled
        return out

    # 先编译收尾链。若所有收尾动作都因缺坐标等原因跳过，前两条链不能挂收尾识别。
    for kind, field in (
        ("end", "end_chain"),
        ("once", "once_chain"),
        ("loop", "loop_chain"),
    ):
        body = _body(rules.get(field) or [])
        if not body:
            continue
        # ★ 识别触发（放在动作之前，是「触发条件」不是动作）：
        #   ref:无尽局内_继续挑战_守卫 —— 结算画面出现 -> 停本批、跟随 next
        #                              （大 ROI 识别专用节点，滑入途中即可命中；
        #                              正道点击仍由 next 里的紧 ROI 主节点执行）
        #   ref:无尽挑战_收尾      —— 检测到最后一波 -> 停本批，next 里会跳收尾链
        #   ref:无尽挑战_失败      —— 战斗失败画面 -> 停本批，next 里跳失败处理
        #   ref:无尽训练_继续训练  —— 训练模式的结算按钮（正赛下识别不到，无害）
        #
        #   这几个 ref 复用 pipe 节点里已定义的识别配置，无需写 ROI。
        #   收尾链自己**不加**「收尾」触发（它已经在收尾链里了，避免自跳）。
        #   ★ loops 模式（循环链重复 N 次进收尾）：链里**不能**带收尾触发——
        #     收尾只由计数门决定。带着的话最后一波头像一亮，ref 每轮必中
        #     -> 停批 -> 回循环入口 -> 再进链 -> 再中……10Hz 空转死循环
        #     （2026-10-09 日志实锤：组合动作_循环 0.1s 一圈疯狂空转）。
        refs: List[str] = [REF_SETTLE_GUARD]
        if kind != "end" and has_end and out["end"] and not loops_mode:
            refs.append(REF_LAST_WAVE)
        refs.append(REF_FAILED)
        refs.append(REF_TRAIN)
        out[kind] = {
            "node": CHAIN_NODE_TPL.format(kind=KIND_CN[kind]),
            "kind": kind,
            "dsl": _prefix(refs) + body,
        }

    return out


# ---------------------------------------------------------------------------
# 一张表 × 一个变体 -> 完整 override 字典
# ---------------------------------------------------------------------------

# ★ 滑动时长缺省值（2026-12-06：作业集级「总水阀」 swipeMs 已删除）。
#   每个滑动段自己的 ms 优先；段上没有 ms 才用它。0 是合法的「瞬滑」，只能显式给；
#   空值（None/''/非数字）一律按缺省，绝不当 0。
SWIPE_MS_DEFAULT = 80


def _num(v: Any, default: int) -> int:
    if isinstance(v, bool):
        return default
    try:
        return int(float(v))
    except (TypeError, ValueError, OverflowError):
        return default


def _block_override(plan: Dict[str, Any], is_boss: bool) -> Dict[str, Any]:
    """自由链与旧版换表共用进局计数和单次入口，使同一次重开能双向切换。"""
    entry = NODE_ENTER_GAME_BOSS if is_boss else NODE_ENTER_GAME
    once = NODE_ONCE_ENTRY_BOSS if is_boss else NODE_ONCE_ENTRY
    loop = NODE_LOOP_CHAIN_BOSS if is_boss else NODE_LOOP_CHAIN
    end = plan["end"]
    restart = end["type"] == "restart"
    override = {
        entry: {
            "action": "Custom", "custom_action": "JobSetRestartTick",
            "custom_action_param": {"是boss关": is_boss},
            "pre_delay": 0, "post_delay": 0, "next": [once],
        },
        # 换表须重新选卡时 runtime 临时将这里改为收尾重开，下一次进局再恢复。
        once: {"action": "DoNothing", "pre_delay": 0, "post_delay": 0, "next": [loop]},
        loop: {
            "action": "Custom", "custom_action": "BatchSwipe",
            "custom_action_param": {"chain_blocks": plan},
            "pre_delay": 0, "post_delay": 0,
            "next": [REF_SETTLE, REF_FAILED] + ([NODE_END_RESTART] if restart else []),
        },
        NODE_END_RESTART: {"enabled": restart},
    }
    if end["type"] == "settle":
        override[loop]["timeout"] = round(end["wait"] * 1000)
    if not is_boss:
        wave = any(b["enabled"] and REF_LAST_WAVE in _block_refs(b) for b in plan["blocks"])
        # 仅复用模板识别。切块和末块前等待都在 BatchSwipe 内完成。
        override[NODE_END_DETECT] = {"enabled": wave, "next": [], "post_delay": 0}
    return override


def build_fight_override(
    table: Any,
    is_boss: bool,
    coords: Dict[str, Any],
    every_n: int,
    swipe_ms: int = SWIPE_MS_DEFAULT,
    interval: Any = None,
    log: LogFn = _noop,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """把一张表（普通关或 boss 关）的种植配置编译成**完整的 override 字典**。

    返回 (override, chain_nodes)。未配置动作的关卡使用空循环等待结算。

    这就是「粒度 B」的 compiled 变体：节点名 -> 要覆盖的字段，
    runtime 拿到直接 override_pipeline()，零翻译。
    """
    rules = table.rules(is_boss)

    if every_n < 1:
        every_n = 10
    if "chain_blocks" in rules:
        nodes = build_chain_nodes(rules, coords, swipe_ms, interval, every_n, log=log)
        return _block_override(nodes["chain_blocks"], is_boss), nodes

    # ★ 收尾链的可调参数（网页端「棋盘下侧」编辑，作业集导出）：
    #   · 「收尾类型」     = detect（识别僵尸头像，默认）/ loops（循环链跑满 N 圈）
    #   · 「收尾前等待」   = 「无尽挑战_收尾」检测节点的 post_delay（默认 15000ms，仅 detect）
    #   · 「循环链跑几圈」 = loops / boss 共用：跑满 N 圈后直接进收尾链（期间不识别收尾）；
    #                          ★ N=0 = 单次链跑完直接收尾（一圈都不跑）
    #   · 「收尾超时后动作」= sub（执行子动作）/ restart（重开）/ settle（等待结算）
    #   · 「等待结算时长」 = 仅 settle：收尾链节点自己的 timeout（超时识别不到 = 任务结束）
    #     ★ 是「收尾链节点」的 timeout，不是结算按钮节点的 —— MAA 的 timeout
    #       语义是「当前节点轮询自己 next 列表」的超时，写候选身上是死配置。
    #   · 「子动作」       = once（单次动作）/ loop（循环动作）/ end（收尾动作）
    #   （endLastPostDelay 已删除：post_delay 做不到边等边识别，等待结算改用 timeout）
    end_type = str(table.raw.get("endType") or "detect").strip()
    if end_type not in ("detect", "loops"):
        end_type = "detect"
    # ★★ 2026-12-07（用户实报）：boss 关**没有「僵尸头像」可认** ——
    #   检测节点 `无尽挑战_收尾` 的 ROI [586,15,54,57] 是普通关的「最后一波」标志，
    #   boss 关那张图上不存在。所以 boss 的收尾类型**只认圈数**（loops），
    #   界面上的「识别僵尸头像」在 boss 下是灰的（`23-jobset-end.js`）。
    if is_boss:
        end_type = "loops"
    end_post_delay = max(0, _num(table.raw.get("endPostDelay"), 15000))
    end_after_action = str(table.raw.get("endAfterAction") or "sub").strip()
    end_settle_ms = max(0, _num(table.raw.get("endSettleMs"), 15000))
    end_sub_action = str(table.raw.get("endSubAction") or "loop").strip()
    # ★ 2026-12-06：boss 收尾参数按关别分开（bossEndXxx；空/非法 -> 沿用普通关）。
    if is_boss:
        _ba = str(table.raw.get("bossEndAfterAction") or "").strip()
        if _ba in ("sub", "restart", "settle"):
            end_after_action = _ba
        _bs = str(table.raw.get("bossEndSubAction") or "").strip()
        if _bs in ("once", "loop", "end"):
            end_sub_action = _bs
        _bm = _num(table.raw.get("bossEndSettleMs"), -1)
        if _bm >= 0:
            end_settle_ms = _bm
    if end_after_action not in ("sub", "restart", "settle"):
        end_after_action = "sub"
    if end_sub_action not in ("once", "loop", "end"):
        end_sub_action = "loop"

    chain_nodes = build_chain_nodes(
        rules, coords, swipe_ms, interval, every_n,
        has_end=bool(rules.get("end_chain")), log=log, loops_mode=end_type == "loops")

    once_node = chain_nodes.get("once")
    loop_node = chain_nodes.get("loop")
    end_node = chain_nodes.get("end")
    has_end = end_node is not None
    if rules.get("end_chain") and not has_end:
        log("⚠️ 收尾链没有可执行动作，已跳过收尾，请检查动作配置和坐标")
    if is_boss and not any(chain_nodes.values()):
        log("★ boss 关未配置种植链，走空循环等结算")

    # 普通关 detect 与圈数无关。按圈数收尾时，N=0 直接收尾，N>0 才需要计数门。
    detect_end = has_end and end_type == "detect"
    counted_end = has_end and end_type == "loops"
    gate_off = counted_end and table.end_loop_rounds == 0
    loops_gate = counted_end and not gate_off

    # ★ 2026-12-06：boss 关的收尾链用**独立节点名**（与普通收尾链互不覆盖；
    #   双变体预灌注时两边节点不相交，谁也不会顶掉谁）。
    if is_boss and end_node:
        end_node = dict(end_node)
        end_node["node"] = NODE_END_CHAIN_BOSS
        chain_nodes["end"] = end_node

    override: Dict[str, Any] = {}

    # ★ v3 布局：单次链灌进「能量豆识别」节点；循环链普通/boss 各一个节点。
    enter_node = NODE_ENTER_GAME_BOSS if is_boss else NODE_ENTER_GAME
    loop_chain = NODE_LOOP_CHAIN_BOSS if is_boss else NODE_LOOP_CHAIN
    loop_entry = NODE_LOOP_ENTRY_BOSS if is_boss else NODE_LOOP_ENTRY

    # ---- 1) 组合动作节点（v3：单次链 = 能量豆节点，循环链按变体分家）----
    #
    # next 结构（顺序 = 优先级，命中第一个就走第一个）：
    #     ["无尽局内_继续挑战",   <- 结算出现了就点它（放第一位，命中即走）
    #      "无尽挑战_收尾",       <- 没结算但检测到最后一波 -> 跳收尾链
    #      "无尽挑战_失败",       <- 战斗失败画面 -> 跳失败处理（pipe 用户自接）
    #      <跑完这条链之后去哪>]  <- 没结算也没到最后一波 -> 继续下一环
    #
    #   单次链（能量豆节点）-> 本变体的循环链节点
    #   循环链 -> 自己（自循环；loops 收尾模式 -> 循环计数门）
    #   收尾链 -> 「收尾超时后动作」（sub/restart），没有收尾检测位
    #
    # ★ 单次链为空（boss 未配置等）：灌 sleep:5 占位 —— 能量豆节点空跑一拍
    #   5 秒再进循环等结算，语义与旧「单次种植 -> 空循环」一致。
    # ★ 开头不识别：单次链跳过 BatchSwipe 的开始前识别轮 —— 能量豆刚命中，
    #   画面铁定在局内，再认一遍守卫/失败纯浪费 300-400ms。
    #   循环/收尾链不加：回圈时结算可能真出现，开头识别是它们的出路口。
    once_dsl = "开头不识别;" + (once_node["dsl"] if once_node else EMPTY_LOOP_DSL)
    checks = [REF_SETTLE]
    if detect_end:
        checks.append(NODE_END_DETECT)
    checks.append(REF_FAILED)
    nxt = checks + [end_node["node"] if gate_off else loop_chain]
    override[enter_node] = {
        "action": "Custom",
        "custom_action": "BatchSwipe",
        "custom_action_param": once_dsl,
        "pre_delay": 0,
        "post_delay": 0,
        # ★ 2026-12-06：首位先过「重开计数」节点（每个进关事件一次），再走原来的
        #   候选表（继续挑战 / 收尾 / 失败 / 循环链）。
        "next": [NODE_RESTART_TICK_BOSS if is_boss else NODE_RESTART_TICK] + nxt,
    }
    # 计数节点本身：动作是 JobSetRestartTick（首次/过关归位，其余算一次重开），
    # 跑完把 next 交回原来的候选表 —— 所以不会改变原有流程。
    override[NODE_RESTART_TICK_BOSS if is_boss else NODE_RESTART_TICK] = {
        "action": "Custom",
        "custom_action": "JobSetRestartTick",
        "custom_action_param": {"是boss关": True} if is_boss else {},
        "pre_delay": 0,
        "post_delay": 0,
        "next": list(nxt),
    }

    # 0 圈只跳过收尾前的循环。若收尾后选了「循环动作」，仍需注入本表的
    # 循环链（空链用 sleep:5），否则 next 会落到空壳或上一张表的动作。
    if not gate_off or (end_after_action == "sub" and end_sub_action == "loop"):
        override[loop_chain] = {
            "action": "Custom",
            "custom_action": "BatchSwipe",
            "custom_action_param": loop_node["dsl"] if loop_node else EMPTY_LOOP_DSL,
            "pre_delay": 0,
            "post_delay": 0,
            "next": checks + [loop_entry if loops_gate else loop_chain],
        }

    if end_node:
        # 收尾链跑完之后的去向：
        #   · next 永远带结算识别（继续挑战）+ 失败识别 —— 收尾动作点完的时候
        #     结算画面往往已经弹出来了，不带就认不到「继续挑战」，卡死进不了
        #     下一关（2026-10-07 日志实锤：loops 模式 next 只挂失败识别）。
        #   · 「继续训练」不接 next：训练模式的任务选项已把
        #     「无尽局内_继续挑战.next = [无尽训练_继续训练]」接好了，会自己续上。
        #   · settle（等待结算）：next 只留 [继续挑战, 失败]，等待时长写在
        #     收尾链节点自己的 timeout 上，边等边识别；
        #     超时识别不到 -> 无 on_error -> 任务结束（网页端已告知用户）。
        end_next = [REF_SETTLE, REF_FAILED]
        if end_after_action == "restart":
            end_next.append(NODE_END_RESTART)
        elif end_after_action == "sub" and end_sub_action == "once":
            # 仅重放单次动作，不能走进局入口，否则 JobSetRestartTick 会多算一次重开。
            # 复用两侧已有的单次种植节点。重放期间仍需识别结算和失败。
            replay = NODE_ONCE_ENTRY_BOSS if is_boss else NODE_ONCE_ENTRY
            override[replay] = {
                **override[enter_node],
                "custom_action_param": once_node["dsl"] if once_node else EMPTY_LOOP_DSL,
                "next": list(nxt),
            }
            end_next.append(replay)
        elif end_after_action == "sub":
            # 按圈数收尾时不启用检测，选择「收尾动作」应直接重跑本关的收尾链。
            end_next.append({
                "loop": loop_chain,
                "end": NODE_END_DETECT if detect_end else end_node["node"],
            }[end_sub_action])
        end_node_override: Dict[str, Any] = {
            "action": "Custom",
            "custom_action": "BatchSwipe",
            "custom_action_param": end_node["dsl"],
            "pre_delay": 0,
            "post_delay": 0,
            "next": end_next,
        }
        if end_after_action == "settle":
            # ★★ 「等待结算时长」必须写在收尾链节点**自己**身上：
            #   MAA 的 timeout 语义 = 当前节点轮询自己 next+interrupt 列表的
            #   超时（官方协议：while(!timeout){ foreach(next+interrupt); }）——
            #   等结算时当前节点是收尾链节点，候选节点身上的 timeout 根本
            #   不会被读到（曾把时长覆写到「继续挑战/继续训练」上，用户设
            #   1.5e9 ms 也照样 20s 超时任务失败，2026-10-22 实锤）。
            end_node_override["timeout"] = int(end_settle_ms)
        override[end_node["node"]] = end_node_override

    # ---- 2) 普通关与 boss 关只在按圈数收尾且 N>0 时接计数门 ----
    if loops_gate:
        override[loop_entry] = {
            "action": "Custom",
            "custom_action": "JobSetFight",
            "custom_action_param": {"计数门": True, "是boss关": True} if is_boss else {"计数门": True},
            "pre_delay": 0,
            "post_delay": 0,
            "next": [loop_chain],
        }

    # ---- 3) 收尾检测节点：检测到最后一波 -> 执行收尾链 -> 等结算 ----
    #
    # 「无尽挑战_收尾」是 TemplateMatch 识别（僵尸头像出现在右上角 = 最后一波）。
    #   · 配了收尾链（棋盘上有「收尾」形态的落子）-> enabled=True，next 指向收尾链第一段；
    #   · 没配 -> enabled=False（保持 pipeline 里的空壳，不参与）。
    # post_delay 由网页端「棋盘下侧」编辑（默认 15000ms）。
    #
    # override_pipeline 是深合并：这里只改 enabled / next / post_delay，
    # 识别配置（recognition=TemplateMatch / template / roi / green_mask）
    # 沿用 pipeline 里 03-1-01 写死的值。
    #
    # boss 变体不写收尾检测节点，避免双变体合并时覆盖普通关的设置。
    if not is_boss:
        if detect_end:
            override[NODE_END_DETECT] = {
                "enabled": True,
                "post_delay": end_post_delay,
                "next": [end_node["node"]],
            }
        else:
            # ★ loops 收尾：不识别僵尸头像（检测节点关停，改由循环计数门进收尾）
            override[NODE_END_DETECT] = {"enabled": False}

    # ---- 4) 收尾重开节点：**已 pipe 化，每个变体各自声明自己的 enabled** ----
    #
    # 「无尽挑战_收尾重开」是一个纯 pipe 节点（03-1-01）：
    #     next   = ["通用_重开_暂停"]
    #     anchor = {"下一个动作": "无尽挑战_识别开始战斗_清空卡牌"}
    # 重开完靠 [Anchor]下一个动作 回到锚点直接开局。
    # 壳节点在 pipeline 里是 enabled=false（避免没配收尾链时参与识别），
    # 只有作业集选了「重开」且配了收尾链时才启用。
    #
    # ★★ 2026-12-07 修：原来这一整段包在 `if not is_boss:` 里 —— **boss 变体从不写**，
    #   boss 收尾链尾的「收尾重开」永远是 enabled:false，框架直接把候选**跳过**
    #   → 收尾链跑完干等 20s（默认 timeout）→ 整局 Task.Failed。
    #   （用户实报「boss 收尾链有时不重开，直接超时结算」；日志实证见 HANDOFF §10.29）
    #   现在普通/boss **各写各的**（判据都是 `has_end` + 自己那份 end_after_action）。
    #   ⚠️ 双变体是 upsert 合并（boss 在后会顶掉 normal）→ 运行时 `_inject_fight()`
    #      会按「任一变体需要就打开」求并集后统一写一次，别在这里指望先后顺序。
    override[NODE_END_RESTART] = {
        "enabled": bool(has_end and end_after_action == "restart"),
    }

    return route_restart(table, is_boss, override), chain_nodes


def route_restart(table, is_boss: bool, override: Dict[str, Any]) -> Dict[str, Any]:
    """恢复旧 v3 收尾去向，再为换表两端接上进局计数。不改写作业，不现场编译。"""
    entry = NODE_ENTER_GAME_BOSS if is_boss else NODE_ENTER_GAME
    tick = NODE_RESTART_TICK_BOSS if is_boss else NODE_RESTART_TICK
    once = NODE_ONCE_ENTRY_BOSS if is_boss else NODE_ONCE_ENTRY
    end = NODE_END_CHAIN_BOSS if is_boss else NODE_END_CHAIN
    loop = NODE_LOOP_CHAIN_BOSS if is_boss else NODE_LOOP_CHAIN
    source = table.rules(is_boss).get("chain_blocks")
    loop_body = override.get(loop)
    param = loop_body.get("custom_action_param") if isinstance(loop_body, dict) else None
    if source is not None or (isinstance(param, dict) and "chain_blocks" in param):
        # 与源计划核对结构和路由。禁止旧版编辑器保留新字段却把实际执行退回旧三链。
        plan = param.get("chain_blocks") if isinstance(param, dict) else None
        if (not source or not isinstance(plan, dict) or plan.get("version") != 1
                or plan.get("end") != source["end"] or not isinstance(plan.get("blocks"), list)
                or len(plan["blocks"]) != len(source["blocks"])):
            raise ValueError("自由链编译结果缺失或已过期，请重新保存作业集")
        for raw, block in zip(source["blocks"], plan["blocks"]):
            guards = GUARD_TOKEN + ";ref:" + "|".join(_block_refs(raw)) + ";"
            if (not isinstance(block, dict) or not isinstance(block.get("prefix"), str)
                    or not block["prefix"].endswith(guards)
                    or not isinstance(block.get("actions"), list)
                    or len(block["actions"]) != len(raw["actions"])
                    or any(block.get(k) != v for k, v in raw.items() if k != "actions")):
                raise ValueError(f"自由链「{raw['name']}」编译结果不完整，请重新保存作业集")
            for seg, act in zip(raw["actions"], block["actions"]):
                if (not isinstance(act, dict) or not isinstance(act.get("dsl"), str)
                        or not act["dsl"].strip() or act.get("freq") != seg["freq"]
                        or act.get("every") != seg["every"]):
                    raise ValueError(f"自由链「{raw['name']}」动作无效，请重新保存作业集")
        interrupted = [REF_SETTLE, REF_FAILED] if source["end"]["type"] == "restart" else None
        if override != _block_override(plan, is_boss) or plan.get("interrupted_next") != interrupted:
            raise ValueError("自由链入口或收尾去向无效，请重新保存作业集")
        return override

    after = (override.get(end) or {}).get("next") or []
    following = (override.get(tick) or {}).get("next") or []
    # 旧版 0 圈不保存循环动作。此时 node 可能仍装着上一表的 DSL。
    if loop in after:
        body = override.get(loop) or {}
        if (body.get("custom_action") != "BatchSwipe"
                or not isinstance(body.get("custom_action_param"), str)
                or not body["custom_action_param"].strip()):
            raise ValueError("收尾后缺少本表的循环动作，请重新保存作业集")
    if end in following and NODE_END_DETECT in following:
        # 旧普通关把「按圈数 0 圈」与「最后一波」同时编进了入口及 DSL。
        raise ValueError("旧版 0 圈与最后一波检测冲突，请重新保存作业集")
    if entry in after:
        # 旧版「再跑单次」回到了进局入口，即使没重开也会额外计数。
        first = override[entry]
        dsl = first.get("custom_action_param")
        if first.get("custom_action") != "BatchSwipe" or not isinstance(dsl, str) or not following:
            raise ValueError("收尾后缺少可重放的单次动作，请重新保存作业集")
        override = dict(override)
        override[once] = {**first, "custom_action_param": dsl.removeprefix("开头不识别;"),
                          "next": list(following)}
        override[end] = {**override[end], "next": [once if n == entry else n for n in after]}
    elif NODE_END_DETECT in after and (override.get(NODE_END_DETECT) or {}).get("enabled") is False:
        # 旧版按圈数收尾仍回到已关闭的末波检测，直接重放本关的收尾动作。
        override = dict(override)
        override[end] = {**override[end], "next": [end if n == NODE_END_DETECT else n for n in after]}

    if not (table.is_special or (table.on_restart["count"] and table.on_restart["to"])):
        return override
    if override[entry].get("custom_action") == "JobSetRestartTick":
        if (override[entry].get("next") != [once]
                or (override.get(once) or {}).get("custom_action") != "BatchSwipe"):
            raise ValueError("重开换表缺少单次种植节点，请重新保存作业集")
        return override
    if not (override.get(tick) or {}).get("next"):
        raise ValueError("重开换表缺少进局计数节点，请重新保存作业集")
    routed = dict(override)
    counter = routed.pop(tick)
    # 若同时配置「收尾后重放单次」，保留该节点原本的开头识别。
    routed.setdefault(once, {**override[entry], "next": counter["next"]})
    routed[entry] = {**counter, "next": [once]}
    return routed


# ---------------------------------------------------------------------------
# 整份作业集 -> 带 compiled 块的 JSON（pvz.py 保存接口用）
# ---------------------------------------------------------------------------

def compile_jobset(raw: Dict[str, Any], log: LogFn = _noop) -> Dict[str, Any]:
    """给整份作业集 JSON 补上 compiled 块 + format:2。返回**新** dict（不改原对象）。

    每张表编译两个变体：
        compiled.normal = 普通关的 override 字典
        compiled.boss   = boss 关的 override 字典（未配置时是短路形态）

    everyN 读作业集顶层（HTML 导出位置）；历史上 runtime 误读表级字段
    （table.raw["everyN"] 恒为 None -> 恒为 10），编译时按顶层来。
    """
    import copy
    import json as _json

    # 保存的是坐标键。当前设备可能处在选卡页或转场，执行时才由 BatchSwipe 投影。
    coords = _dsl.load_coords(_dsl.REFERENCE_COORDS)

    js = JobSet(raw, code=str(raw.get("code") or ""))
    every_n = _num(raw.get("everyN"), 10)
    # ★ 滑动时长缺省值（每个滑动段自己的 ms 优先，见 build_chain_nodes）。
    #   ★ 作业集级「总水阀」(swipeMs) 已删除（2026-12-06）：旧作业集文件里的该字段
    #     一律**忽略**（不再参与编译），缺省固定 SWIPE_MS_DEFAULT = 80ms。
    #   actionInterval 空 -> 不加 @前缀（BatchSwipe 用自己的默认间隔）。
    swipe_ms = SWIPE_MS_DEFAULT
    interval = raw.get("actionInterval")
    if interval in (None, ""):
        interval = None
    else:
        try:
            interval = float(interval)
            if not isfinite(interval) or interval < 0:
                interval = None
        except (TypeError, ValueError, OverflowError):
            interval = None

    out = copy.deepcopy(raw)
    out["format"] = 2

    for i, t in enumerate(js.tables):
        # ★ v3 布局标记：runtime 认版本灌注，旧 compiled（无 v）会被要求重存
        compiled = {"v": COMPILED_V}
        for variant, is_boss in (("normal", False), ("boss", True)):
            ov, chains = build_fight_override(
                t, is_boss, coords, every_n,
                swipe_ms=swipe_ms, interval=interval, log=log)
            compiled[variant] = ov
            if "chain_blocks" in chains:
                continue  # 自由链已逐步严格校验，旧三链即使仍在文件中也不参与执行
            # 空链允许占位。按实际参与编译的链判断，不能通过搜索 sleep:5
            # 判错（等待、重开换表、自由链和未配置的 Boss 都可能有占位节点）。
            rules = t.rules(is_boss)
            for kind, chain in chains.items():
                script = (chain or {}).get("dsl", "")
                steps = _dsl.split_dsl_pieces(script, actions_only=True)
                if any(not step.lower().startswith("sleep:") for step in steps):
                    continue
                for seg in rules.get(kind + "_chain", []):
                    action = str(seg.get("action") or seg.get("key") or "").removeprefix("ga:")
                    spec = _dsl.split_dsl_pieces(_dsl.dsl_spec_of(seg), actions_only=True)
                    if spec and all(step.lower().startswith("sleep:") for step in spec):
                        continue
                    # 原版允许跳过无效的自定义收尾和预留动作。
                    board = seg.get("cells") and seg["type"] not in _reserved.RESERVED_SEG_TYPES
                    if (board or action in _dsl.GENERIC_CLICK_KEY or action in _dsl.GENERIC_SWIPE_PAIR
                            or action in _dsl.GENERIC_SLOT_CLICK or action in ("bean", "artifact")
                            or (action == "custom" and (kind != "end" or not coords))):
                        raise ValueError(
                            f"表{i + 1} [{variant}] {kind} 链未生成操作（{action}），"
                            "请检查动作配置及 agent/assets/resource/coords.json")
        out["tables"][i]["compiled"] = compiled

        # 日志里摘要一下，方便保存时肉眼核对
        for variant in ("normal", "boss"):
            ov = compiled[variant]
            kinds = []
            for node, body in ov.items():
                d = body.get("custom_action_param")
                if isinstance(d, str):
                    kinds.append(f"{node}({len(_dsl.split_dsl_pieces(d, actions_only=True))}动作)")
                elif isinstance(d, dict) and "chain_blocks" in d:
                    blocks = d["chain_blocks"]["blocks"]
                    kinds.append(f"自由链({len(blocks)}板块/{sum(len(b['actions']) for b in blocks)}步)")
            log(f"  表{t.index + 1} [{variant}] {len(ov)} 节点: "
                + (", ".join(kinds) if kinds else "(无动作节点)"))
    # 确保 JSON 可序列化（compile 产物全是 dict/list/str/int/bool，这里只是兜底）
    _json.dumps(out, ensure_ascii=False)
    return out

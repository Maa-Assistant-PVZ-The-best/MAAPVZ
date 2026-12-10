"""作业集 -> pipeline override 的**纯函数编译器**（无 maa 依赖）。

★ 这是「保存时预编译」与「运行时现编译」共用的唯一编译入口：

  - pvz.py（网页端保存接口）：存盘前给每张表编译出 compiled.normal / compiled.boss
    -> 作业集文件里直接带「成品 override 字典」，运行时零翻译。
  - runtime.py（JobSetFight）：作业集没有 compiled 块（旧格式）时的回退路径。

  两边跑同一份代码、同一份输入 -> 同一份输出，保证双轨一致。

为什么编译器放这里而不是 HTML 的 JS：
  DSL 语法（swipe/click/sleep/every/ref/@间隔）的规则都在 Python 的 dsl.py 里，
  移植到 JS 必然漂移。pvz.py 本来就是 Python，保存时顺手编译即可，
  「HTML 一次编译好」= 存进文件的 JSON 一次到位，不要求在浏览器里算。
"""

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
    """三条链各生成**一个**节点（整条链拼成一条 DSL）。

    返回 {"once": {"node": 节点名, "kind": "once", "dsl": "..."} 或 None,
          "loop": ..., "end": ...}
    链为空时对应项为 None（不生成节点）。

    ★ 为什么整条链一个节点（而不是旧做法的「每段一个节点」）：
      旧做法节点数随链长膨胀（20+），每段跑完都要回「继续挑战」识别一次。
      现在整条链一次跑完，中途靠 every:N 定期识别结算，
      命中即停本批、跟随 next —— 既省节点又不容易乱点。
    """
    out: Dict[str, Optional[Dict[str, Any]]] = {"once": None, "loop": None, "end": None}

    for kind, field in (
        ("once", "once_chain"),
        ("loop", "loop_chain"),
        ("end", "end_chain"),
    ):
        chain = rules.get(field) or []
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
                log(f"  ⏳ 预留动作跳过：{_reserved.RESERVED_SEG_TYPES[typ]}"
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
                    _emit(seg, [p for p in r["dsl"].split(";") if p.strip()])
                for m in r["missing"]:
                    log(f"  ⚠️ 通用动作跳过：{m}")
                continue

            # ★ 只对**植物槽**做白名单校验。
            #   落子动作（feed/shovel/tapcell/未来扩展）不在 _SLOT_NODE_NAME 里，
            #   一刀切 continue 会把它们**静默丢弃** ——
            #   表现为「网页端配了、跑起来没执行」，非常难查。
            #   现在：植物槽必须有名（否则是真错误），其余交给下面的
            #   通用起点逻辑处理（找不到起点 -> 编译成 click:格子）。
            _is_plant_slot = key.startswith("card") or key.startswith("patch_slot")
            if _is_plant_slot and key not in _SLOT_NODE_NAME:
                log(f"  ⚠️ 未知植物槽 {key!r}，跳过")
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
                        log(f"  ⚠️ {key} 的 dslFrom「{_from}」不在坐标表里，按类型兜底")
                    else:
                        src = _k
                if src is None and "{src}" in tpl:
                    log(f"  ⚠️ {key} 的 DSL 模板要 {{src}} 但算不出起点，该步退化为 click")
            # ★ feed/shovel/artifactswipe 本该有起点；缺起点会静默退化成
            #   「点击格子」（点格子不拖豆子/不放神器 = 什么都没做），必须告警。
            if not tpl and src is None and typ in ("feed", "shovel", "artifactswipe"):
                log(f"  ⚠️ {typ}:{seg.get('label') or key} 无起点坐标，退化为 click")

            # 该段每个落点的「动作后等待」秒数（与 cells 等长，来自 waitAfter）
            waits = seg.get("waits") or []

            # ★ 滑动时长（每步独立，2026-12-03）：段上 ms 优先（0 = 瞬滑），
            #   段上没有（旧作业集/手写 JSON）才回落作业集缺省 swipe_ms。
            #   以前这里一律用 swipe_ms —— 编辑器改一个步的滑动时长会让
            #   所有滑动一起变，而滑飞弹/自定义滑动又根本不听它。
            seg_swipe_ms = min(5000, max(0, _num(seg.get("ms"), swipe_ms)))

            for i, cell in enumerate(seg.get("cells") or []):
                dst = _dsl.find_grass_point(coords, str(cell))
                if dst is None:
                    continue
                seg_parts: List[str] = []
                # ★ 连击：所有动作通用（点击/滑动都 ×N = 连做 N 次）
                n_rep = _num(seg.get("times"), 1)
                n_rep = min(9999, max(1, n_rep))
                # ★ 连击间隔 comboMs（默认 0 = 紧挨着；>0 时相邻两次间插 sleep）
                gap_rep = _num(seg.get("comboMs"), 0)
                gap_rep = min(10000, max(0, gap_rep))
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
                        log(f"  ⚠️ {key} 的 DSL 编译失败，这一步跳过：" + "；".join(_cmiss))
                        continue
                    # ★ 规格可能是多条（如 "swipe:...;sleep:0.3"）：
                    #   先拆开，再对每个片段做连击展开，避免拼出 "a;b*n" 这种坏串。
                    _pieces = [p for p in one.split(";") if p.strip()]
                    if len(_pieces) <= 1:
                        seg_parts.extend(_dsl.rep_parts(one, n_rep, gap_rep, watch_rep))
                    else:
                        for _i in range(max(1, n_rep)):
                            if _i and gap_rep > 0:
                                seg_parts.append(f"sleep:{gap_rep / 1000:g}")
                            seg_parts.extend(p.strip() for p in _pieces)
                elif src is None:
                    seg_parts.extend(_dsl.rep_parts(f"click:{dst}", n_rep, gap_rep, watch_rep))
                else:
                    seg_parts.extend(_dsl.rep_parts(f"swipe:{src},{dst},{seg_swipe_ms}", n_rep, gap_rep, watch_rep))
                # 等待：这个动作之后插入 sleep:N（BatchSwipe 支持 sleep:秒）
                try:
                    sec = float(waits[i]) if i < len(waits) else 0.0
                except (TypeError, ValueError):
                    sec = 0.0
                if sec > 0:
                    seg_parts.append(f"sleep:{sec:g}")
                _emit(seg, seg_parts)

        _flush_noint()   # 链尾：把末尾的无间隔组收进「」
        body = ";".join(parts)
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
        if kind != "end" and has_end and not loops_mode:
            refs.append(REF_LAST_WAVE)
        refs.append(REF_FAILED)
        refs.append(REF_TRAIN)
        body = "ref:" + "|".join(refs) + ";" + body

        # ★ 误触守卫：三条链固定带 guard 声明（触点/路径进「继续挑战/返回入口」区
        #   的动作，执行前先识别结算节点）
        body = GUARD_TOKEN + ";" + body

        # ★ every:N —— 每 N 个动作识别一遍「有无结算」（识别结算速率）
        if every_n and every_n > 1:
            body = f"every:{every_n};{body}"
        if interval not in (None, ""):
            body = f"@{interval};{body}"

        out[kind] = {
            "node": CHAIN_NODE_TPL.format(kind=KIND_CN[kind]),
            "kind": kind,
            "dsl": body,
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
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def build_fight_override(
    table: Any,
    is_boss: bool,
    coords: Dict[str, Any],
    every_n: int,
    swipe_ms: int = SWIPE_MS_DEFAULT,
    interval: Any = None,
    log: LogFn = _noop,
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """把一张表（普通关或 boss 关）的种植配置编译成**完整的 override 字典**。

    返回 (override, chain_nodes)：
        chain_nodes 为 None 表示走了「boss 关未配置」短路
        （此时 override 只有 3 个节点：两个链首都指去等结算）。

    这就是「粒度 B」的 compiled 变体：节点名 -> 要覆盖的字段，
    runtime 拿到直接 override_pipeline()，零翻译。
    """
    rules = table.rules(is_boss)

    # ★ boss 关未配置（作业集里没有 bossSlotOrder/bossLoopOrder）时：
    #   不做任何种植，**和普通关「空循环」一样等待结算** ——
    #   单次种植 -> 循环种植 -> 组合动作_循环（sleep:5 自循环，
    #   next 挂「继续挑战 / 失败 / 自己」），识别到结算/失败才走。
    #   ⚠️ 不能再像以前那样直接 next=[继续挑战]：那个节点识别 ~20 次
    #   失败就 PipelineNode.Failed -> 整个任务暴毙（2026-10-07 日志实锤）。
    if is_boss:
        has_boss_cfg = bool(
            table.raw.get("bossSlotOrder")
            or table.raw.get("bossLoopOrder")
            or rules.get("once_chain")
            or rules.get("loop_chain")
        )
        if not has_boss_cfg:
            log("★ boss 关未配置种植链 -> 不种植，走「空循环等结算」"
                "（与普通关空循环同款：sleep:5 自循环 + 结算/失败识别）")
            # 不 return —— 空 rules 走正常路径产出的正好就是这个形态：
            #   once_node=None -> 单次种植.next=[循环种植]
            #   loop_node=None -> 组合动作_循环=EMPTY_LOOP_DSL 自循环

    if every_n < 1:
        every_n = 10

    # 收尾链是否存在
    # ★ 2026-12-07 用户定稿：**普通关与 boss 走同一套触发** = 「循环链跑满 N 圈」
    #   （普通关另可选「识别最后一波」，boss 没有那个标志所以强制圈数）。
    #   ★ 「boss 关重开满 N 次 → 收尾」这个触发**已删除**（用户 2026-12-07 要求）：
    #     它需要先真的重开过 N 次，而重开又只能由收尾链产生 —— 自锁，永远触发不了。
    _end_chain = rules.get("end_chain") or []
    has_end = bool(_end_chain)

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
    end_post_delay = _num(table.raw.get("endPostDelay"), 15000)
    # ★ 2026-12-07：N 的口径统一到 engine 的 `end_loop_rounds`（见 build_fight_override 上方）。
    end_loop_count = int(getattr(table, "end_loop_rounds", 3) or 0)
    end_after_action = str(table.raw.get("endAfterAction") or "sub").strip()
    end_settle_ms = _num(table.raw.get("endSettleMs"), 15000)
    end_sub_action = str(table.raw.get("endSubAction") or "loop").strip()
    # ★ 2026-12-06：boss 收尾参数按关别分开（bossEndXxx；空/非法 -> 沿用普通关）。
    if is_boss:
        _ba = str(table.raw.get("bossEndAfterAction") or "").strip()
        if _ba in ("sub", "restart", "settle"):
            end_after_action = _ba
        _bs = str(table.raw.get("bossEndSubAction") or "").strip()
        if _bs in ("once", "loop", "end"):
            end_sub_action = _bs
        _bm = table.raw.get("bossEndSettleMs")
        if isinstance(_bm, (int, float)) and _bm >= 0:
            end_settle_ms = _bm
    if end_sub_action not in ("once", "loop", "end"):
        end_sub_action = "loop"
    # ★★ 2026-12-07（用户定稿）：「循环链跑几圈」普通关与 boss 读的是**同一个配置出口**
    #   （engine 的 `table.end_loop_rounds`，两边都来自 `endLoopCount`）。
    #   · N >= 1：跑满 N 圈再收尾；
    #   · N == 0：**单次链跑完直接进收尾链，一圈都不跑**（闸门整条旁路）。
    loop_rounds = int(getattr(table, "end_loop_rounds", 3) or 0)
    if loop_rounds < 0:
        loop_rounds = 0
    gate_off = bool(has_end) and loop_rounds <= 0
    # ★ loops 模式（普通关）：循环链自循环改走「循环种植入口」（JobSetFight 数圈），
    #   且不再挂收尾检测；N=0 时整条闸门旁路（gate_off），不算 loops_gate。
    loops_gate = (end_type == "loops") and bool(has_end) and not is_boss and not gate_off

    chain_nodes = build_chain_nodes(
        rules, coords, swipe_ms, interval, every_n,
        # ★ 2026-12-06：boss 的收尾链**不带**「最后一波」ref（它的触发是重开计数）
        has_end=(has_end and not is_boss), log=log,
        loops_mode=loops_gate)

    once_node = chain_nodes.get("once")
    loop_node = chain_nodes.get("loop")
    end_node = chain_nodes.get("end")

    # ★ 2026-12-06：boss 关的收尾链用**独立节点名**（与普通收尾链互不覆盖；
    #   双变体预灌注时两边节点不相交，谁也不会顶掉谁）。
    if is_boss and end_node:
        end_node = dict(end_node)
        end_node["node"] = NODE_END_CHAIN_BOSS
        chain_nodes["end"] = end_node
    # ★ 2026-12-07：N=0 旁路时「单次链 → 收尾链」要用到收尾节点名，放在这里一起取。
    _end_node_name = (end_node or {}).get("node") or (
        NODE_END_CHAIN_BOSS if is_boss else NODE_END_CHAIN)

    override: Dict[str, Any] = {}

    # ★ v3 布局：单次链灌进「能量豆识别」节点；循环链普通/boss 各一个节点。
    enter_node = NODE_ENTER_GAME_BOSS if is_boss else NODE_ENTER_GAME
    loop_chain = NODE_LOOP_CHAIN_BOSS if is_boss else NODE_LOOP_CHAIN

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
    nxt = [REF_SETTLE]
    # ★ 2026-12-06：boss 关**不挂**「最后一波」检测 —— 它的收尾由重开计数触发；
    #   挂上的话 boss 的 next 会指向普通收尾链（`组合动作_收尾`），跑错链。
    if has_end and not loops_gate and not is_boss:
        nxt.append(NODE_END_DETECT)
    nxt.append(REF_FAILED)
    # ★★ N=0（2026-12-07 用户定稿）：**单次链跑完直接进收尾链，一圈都不跑**。
    #   改前 N=0 是「跑完首圈再收尾」；用户要的是「只跑单次链」。
    #   闸门节点整个旁路 —— 普通关（loops, endLoopCount=0）与 boss
    #   （N=0）走同一条路，语义完全一致。
    #   ⚠️ 只有确实配了收尾链才旁路（`gate_off` 里已判 has_end），否则没有落点。
    if gate_off:
        nxt.append(_end_node_name)
    else:
        nxt.append(loop_chain)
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

    # ★★ 2026-12-07（N=0 旁路）：单次链已经直接落收尾链了 —— 循环链和闸门
    #   **整个不注入**（不写 override = 保持 pipe 里的壳，谁也不会走到它）。
    #   否则 pipe 里那个「循环 → 自己」的兜底 next 仍然可能被踩到。
    if gate_off:
        pass
    elif loop_node:
        nxt = [REF_SETTLE]
        if has_end and not loops_gate and not is_boss:
            nxt.append(NODE_END_DETECT)
        nxt.append(REF_FAILED)
        # ★ loops 收尾：自循环改走循环计数门（JobSetFight 数次数，数够 N 掰向收尾链）；
        #   detect 收尾：直接自循环（省一道工序）。
        # ★ 2026-12-06：boss 有收尾链时也走**圈数闸门**（每圈回来数一次）——
        #   boss 打不死时循环链会无限自转，光靠"重开计数"永远等不到。
        nxt.append(NODE_LOOP_ENTRY_BOSS if (is_boss and has_end)
                   else (NODE_LOOP_ENTRY if loops_gate else loop_chain))
        override[loop_chain] = {
            "action": "Custom",
            "custom_action": "BatchSwipe",
            "custom_action_param": loop_node["dsl"],
            "pre_delay": 0,
            "post_delay": 0,
            "next": nxt,
        }
    else:
        # ★ 循环链为空：节点仍然存在，只是 DSL 是一个空动作（sleep:5）
        #   靠 next 自循环等待结算/收尾。
        nxt = [REF_SETTLE]
        if has_end and not loops_gate and not is_boss:
            nxt.append(NODE_END_DETECT)
        nxt.append(REF_FAILED)
        # loops 收尾同样改走循环计数门（空循环也要数次数）；boss 同理
        nxt.append(NODE_LOOP_ENTRY_BOSS if (is_boss and has_end)
                   else (NODE_LOOP_ENTRY if loops_gate else loop_chain))
        override[loop_chain] = {
            "action": "Custom",
            "custom_action": "BatchSwipe",
            "custom_action_param": EMPTY_LOOP_DSL,
            "pre_delay": 0,
            "post_delay": 0,
            "next": nxt,
        }

    # ★ 2026-12-06：boss 圈数闸门节点（每圈回来进一次门，数够 N 进收尾链）
    # ★ 2026-12-07：N=0 时整条闸门旁路 —— 这个节点**不注入**（见上面的 gate_off）。
    if is_boss and has_end and not gate_off:
        override[NODE_LOOP_ENTRY_BOSS] = {
            "action": "Custom",
            "custom_action": "JobSetFight",
            "custom_action_param": {"计数门": True, "是boss关": True},
            "pre_delay": 0,
            "post_delay": 0,
            "next": [loop_chain],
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
        if end_after_action == "restart":
            after = [NODE_END_RESTART]
        elif end_sub_action == "once":
            after = [NODE_ENTER_GAME_BOSS if is_boss else NODE_ENTER_GAME]
        elif end_sub_action == "end":
            # ★ 2026-12-06：boss 的「再跑一次收尾」指向 boss 收尾节点
            #   （普通关仍指向「最后一波」检测节点）。
            after = [NODE_END_CHAIN_BOSS] if is_boss else [NODE_END_DETECT]
        else:
            after = [loop_chain]
        if end_after_action == "settle":
            end_next = [REF_SETTLE, REF_FAILED]
        else:
            end_next = [REF_SETTLE, REF_FAILED] + after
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

    # ---- 2) 循环计数门（仅 loops 收尾模式的普通关需要）----
    #
    # ★ v3：调度入口节点（单次种植/循环种植）已退役 —— 单次链直灌能量豆节点、
    #   循环链自循环。只有 loops 收尾模式还需要「循环种植」当计数门：
    #   循环链每圈回来进一次门，JobSetFight（计数门模式）数满 N 圈把
    #   next 掰向收尾链。
    # ★ 2026-12-07：N=0（gate_off）时循环链与闸门都已旁路，这里不再注入。
    if loops_gate and not gate_off:
        override[NODE_LOOP_ENTRY] = {
            "action": "Custom",
            "custom_action": "JobSetFight",
            "custom_action_param": {"计数门": True},   # 只数圈，不重灌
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
    # ★ v3：boss 变体**完全不写**收尾节点（boss 关本来就没有收尾）——
    #   双变体合并灌注时，boss 的 enabled:False 会把普通变体的收尾配置顶掉。
    if not is_boss:
        if has_end and not loops_gate:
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

    return override, chain_nodes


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

    coords = _dsl.load_coords()
    if not coords:
        log("⚠️ 坐标表为空（agent/assets/resource/coords.json 未找到），编译会跳过所有落点")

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
        except (TypeError, ValueError):
            interval = None

    out = copy.deepcopy(raw)
    out["format"] = 2

    for i, t in enumerate(js.tables):
        # ★ v3 布局标记：runtime 认版本灌注，旧 compiled（无 v）会被要求重存
        compiled = {"v": COMPILED_V}
        for variant, is_boss in (("normal", False), ("boss", True)):
            ov, _chains = build_fight_override(
                t, is_boss, coords, every_n,
                swipe_ms=swipe_ms, interval=interval, log=log)
            compiled[variant] = ov
        out["tables"][i]["compiled"] = compiled

        # 日志里摘要一下，方便保存时肉眼核对
        for variant in ("normal", "boss"):
            ov = compiled[variant]
            kinds = []
            for node, body in ov.items():
                d = body.get("custom_action_param")
                if isinstance(d, str):
                    kinds.append(f"{node}({len([x for x in d.split(';') if x.strip()])}动作)")
            log(f"  表{t.index + 1} [{variant}] {len(ov)} 节点: "
                + (", ".join(kinds) if kinds else "(无动作节点)"))
    # 确保 JSON 可序列化（compile 产物全是 dict/list/str/int/bool，这里只是兜底）
    _json.dumps(out, ensure_ascii=False)
    return out

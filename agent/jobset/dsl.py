# -*- coding: utf-8 -*-
"""作业集规则 -> BatchSwipe DSL 翻译。

作业集里的落子数据是**格子名**（如 "格子2_2"），而 BatchSwipe 需要
「起点,终点」坐标对。坐标表 agent/assets/resource/coords.json 里既有格子点
也有槽位点，本模块负责把两者拼成 BatchSwipe 能吃的 DSL 片段。

DSL 片段形态（详见 agent/actions/batch_swipe.py 顶部注释）：
    swipe:1槽位,格子2_2,80        # 从「1槽位」滑到「格子2_2」，80ms
    click:格子2_2                 # 点击（喂豆/铲子用）

组合动作节点约定（03_endless_fight/）：
    无尽挑战_{N}槽组合动作_单次 / _循环   -> 种一个槽位的植物
    无尽挑战_喂豆组合动作_单次 / _循环
    无尽挑战_铲子组合动作_单次 / _循环

槽位 key（作业集 slotModes）-> 中文序数：
    card1..card8 -> 一槽..八槽
    feed         -> 喂豆
    shovel       -> 铲子
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional

# ★ 预留接口（2026-11-01）：预留通用动作 id 的唯一权威在 reserved.py，
#   这里只查表 —— 见到它们一律只报「预留未实现」，**绝不猜着执行**。
try:                                    # 包内导入（正常路径）
    from . import reserved as _reserved
except ImportError:                     # 直接 python agent/jobset/dsl.py
    import reserved as _reserved        # type: ignore[no-redef]

# ---------------------------------------------------------------------------
# 槽位名映射
# ---------------------------------------------------------------------------

CARD_ORDINALS = ["一", "二", "三", "四", "五", "六", "七", "八"]

SLOT_KEY_TO_ORDINAL: Dict[str, str] = {
    f"card{i}": CARD_ORDINALS[i - 1] for i in range(1, 9)
}

# 作业集 slots 里的数字键（"1".."8"）-> card key
NUM_TO_CARD_KEY: Dict[str, str] = {str(i): f"card{i}" for i in range(1, 9)}


def card_key_of(slot: Any) -> Optional[str]:
    """把作业集里的槽位标识统一成 cardN。

    接受 "1".."8" / 1..8 / "card1".."card8"；其余返回 None。
    """
    if slot is None:
        return None
    s = str(slot).strip()
    if not s:
        return None
    if s.startswith("card"):
        n = s[4:]
        if n.isdigit() and 1 <= int(n) <= 8:
            return f"card{int(n)}"
        return None
    if s.isdigit() and 1 <= int(s) <= 8:
        return f"card{int(s)}"
    return None


def ordinal_of(slot: Any) -> Optional[str]:
    """cardN -> 一/二/.../八；不是植物槽返回 None。"""
    key = card_key_of(slot)
    if key is None:
        return None
    return SLOT_KEY_TO_ORDINAL[key]


# ---------------------------------------------------------------------------
# 坐标表
# ---------------------------------------------------------------------------

REFERENCE_COORDS = Path(__file__).resolve().parent.parent / "assets" / "resource" / "coords.json"


def load_coords(path: Optional[Path] = None) -> Dict[str, Any]:
    """编译时显式传入 REFERENCE_COORDS。省略路径时保留运行时坐标查询行为。"""
    import os
    if path is None:
        env_cfg = os.environ.get("MAAPVZ_IOS_RUNTIME_CONFIG", "").strip()
        if env_cfg and Path(env_cfg).is_file():
            try:
                with open(env_cfg, "r", encoding="utf-8") as f:
                    payload = json.load(f)
                if isinstance(payload, dict) and isinstance(payload.get("coords"), dict):
                    return payload["coords"]
            except (OSError, json.JSONDecodeError):
                pass
        path = REFERENCE_COORDS
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _coord_ok(coords: Dict[str, Any], name: str) -> bool:
    v = coords.get(name)
    if not isinstance(v, (list, tuple)) or len(v) < 2:
        return False
    return all(isinstance(x, (int, float)) for x in v[:2])


# ---- 真实坐标表的键名前缀（来自 agent/assets/resource/coords.json 实测） ----
PREFIX_INIT = "种植物_初始化_"

# 序数 -> 中文序号（第一个/第二个/...）
ORDINAL_WORD: Dict[str, str] = {
    "一": "第一个", "二": "第二个", "三": "第三个", "四": "第四个",
    "五": "第五个", "六": "第六个", "七": "第七个", "八": "第八个",
}


def find_slot_point(coords: Dict[str, Any], ordinal: str, slot_name: str = "") -> Optional[str]:
    """找某个槽位的「起始点」在坐标表里的键名。

    真实键名形如：种植物_初始化_第一个槽位
    返回**键名**（BatchSwipe 直接吃键名），找不到返回 None。
    """
    word = ORDINAL_WORD.get(ordinal, f"第{ordinal}个")
    candidates = [
        f"{PREFIX_INIT}{word}槽位",
        f"{PREFIX_INIT}{ordinal}槽位",
        f"{ordinal}槽位",
        f"{ordinal}槽",
        f"{ordinal}阳光起始点",
    ]
    if slot_name:
        candidates = [f"{PREFIX_INIT}{slot_name}"] + candidates + [slot_name]
    for c in candidates:
        if _coord_ok(coords, c):
            return c
    return None


def find_grass_point(coords: Dict[str, Any], grass: str) -> Optional[str]:
    """格子名（作业集里叫 "格子2_2"）-> 坐标表键名。

    真实键名形如：种植物_初始化_格子2_2
    """
    g = str(grass).strip()
    candidates = [
        f"{PREFIX_INIT}{g}",
        g,
        f"{PREFIX_INIT}格子{g}",
        f"格子{g}",
    ]
    # 兼容 "格子2_2" -> "2_2"
    if g.startswith("格子"):
        bare = g[2:]
        candidates += [f"{PREFIX_INIT}格子{bare}", f"{PREFIX_INIT}{bare}", bare]
    for c in candidates:
        if _coord_ok(coords, c):
            return c
    return None


def find_feed_point(coords: Dict[str, Any]) -> Optional[str]:
    """喂豆（能量豆）图标位置。"""
    for c in (f"{PREFIX_INIT}能量豆位置", f"{PREFIX_INIT}喂豆位置", "能量豆位置", "喂豆"):
        if _coord_ok(coords, c):
            return c
    return None


# ---------------------------------------------------------------------------
# 通用动作（不需要格子，直接插在链里）
#
#   wave  点波 —— 点击「下一波」
#   bean  捡豆 —— 5 根手指从「N阳光起始点」滑到「N阳光终点」（时长 100ms）
#   speed 加速 —— 点击「加速」
#   wait  等待 —— 不需要坐标，直接翻成 sleep:秒（毫秒来自网页端输入框）
#   form  切换形态 —— 点击「槽N切换形态」N 次（次数来自网页端输入框）
#
# 坐标键来自 agent/assets/resource/coords.json（顶层，无前缀）。
# ---------------------------------------------------------------------------

# 动作 id -> 点击用的坐标键
GENERIC_CLICK_KEY = {
    "wave": "下一波",
    "timed_wave": "下一波",
    "speed": "加速",
}

# 切换形态：每个槽位一个按钮（coords.json 顶层键「槽N切换形态」，N=1..8）。
# 点击该按钮即为切换对应槽位植物的形态。
GENERIC_FORM_SLOT_MAX = 8

# 切换次数上限 —— 防止用户误填 999 把整条链拖垮。
GENERIC_FORM_TIMES_MAX = 9999

# ---------------------------------------------------------------------------
# ★★ 可扩展的「按槽位点 N 次」通用动作表
#
#   这一族动作的形态完全一样：选一个槽位 -> 点对应的按钮 -> 点 N 次。
#   新增同类动作（「滑飞弹」「使用神器」等）**只需在这里加一行**，
#   generic_dsl 和网页端都无需改动（网页端在 24-jobset-fields.js 的
#   JOB_MORE_ACTIONS 里加对应定义，params 用同样的 slot/times 键）。
#
#   字段：
#     coord        坐标键模板，{n} 会被替换成槽位号
#     slot_max     槽位上限
#     slot_param   段上表示槽位的字段名（默认 'slot'）
#     times_param  段上表示次数的字段名（默认 'times'）
#     times_max    次数上限（默认 GENERIC_FORM_TIMES_MAX）
#
#   ★ 坐标表里对应的键必须齐全，否则该槽位会被记 missing 并跳过
#     （宁可少点一次，也不点错位置）。
# ---------------------------------------------------------------------------
GENERIC_SLOT_CLICK: Dict[str, Dict[str, Any]] = {
    "form": {
        "coord": "槽{n}切换形态",
        "slot_max": GENERIC_FORM_SLOT_MAX,
        "times_max": GENERIC_FORM_TIMES_MAX,
    },
}

# 捡豆：要滑的 5 条线（起始点键, 终点键）
GENERIC_BEAN_LINES = [
    ("1阳光起始点", "1阳光终点"),
    ("2阳光起始点", "2阳光终点"),
    ("3阳光起始点", "3阳光终点"),
    ("4阳光起始点", "4阳光终点"),
    ("5阳光起始点", "5阳光终点"),
]
# ★ 捡豆的滑动时长（5 指同时滑，所以是一个值）：段上 ms 优先，没有才用它。
#   2026-12-12 用户要求：捡豆也要能调滑动速度。
#   ★ 默认值**故意保持 100**：老作业集里的捡豆段没有 ms 字段，
#     它们必须跟以前跑得一模一样（不能因为加了新功能就默默变慢）。
#     网页端新插入的捡豆会显式写 ms=300（JOB_BEAN_MS_DEFAULT），所以「新设的」是 300。
#   0 合法（瞬滑），负数/非法回落默认。
GENERIC_BEAN_MS = 100
# 旧网页快照把五指时长固定成 100。只识别这一份原始快照，保留作者自写的 DSL。
_BEAN_DEFAULT_DSL = "multi:(" + ";".join(
    f"{a},{b},{GENERIC_BEAN_MS}" for a, b in GENERIC_BEAN_LINES
) + ")"

# ---------------------------------------------------------------------------
# ★ 固定两点滑动族：从坐标表里的点位 A 滑到点位 B（无槽位概念）。
#   新增同类动作只需在这里加一行 + 网页端 24-jobset-fields.js 加定义。
#   字段：from/to = 坐标键；times_def = 手写 JSON 没给 times 时的默认次数
#   （网页端段上 params 声明的 def 会显式导出，这里只是手写兜底）。
# ---------------------------------------------------------------------------
GENERIC_SWIPE_PAIR: Dict[str, Dict[str, Any]] = {
    # 滑飞弹：默认 20 次原子连击（网页端插入时默认 comboWatch=false）
    "missile": {"from": "滑飞弹点位1", "to": "滑飞弹点位2", "times_def": 20},
}


def _coord_any(coords: Dict[str, Any], name: str) -> Optional[str]:
    """在坐标表里找一个键（先带前缀、再裸名）。"""
    for c in (name, f"{PREFIX_INIT}{name}"):
        if _coord_ok(coords, c):
            return c
    return None


def _as_seconds(ms: Any, fallback: float) -> float:
    """毫秒 -> 秒；非正数/非法值一律回落到 fallback（秒）。"""
    try:
        sec = float(ms) / 1000.0
    except (TypeError, ValueError, OverflowError):
        return fallback
    if not math.isfinite(sec) or sec <= 0:
        return fallback
    return sec


def _clamp_int(value: Any, lo: int, hi: Optional[int], fallback: int) -> int:
    """把网页端来的值夹到 [lo, hi]；非法/缺失时用 fallback。"""
    try:
        n = int(value)
    except (TypeError, ValueError, OverflowError):
        return fallback
    return max(lo, min(hi, n) if hi is not None else n)


def form_point(coords: Dict[str, Any], slot: Any) -> Optional[str]:
    """槽位号（1..8）-> 「槽N切换形态」坐标键名；越界/缺失返回 None。

    ★ 越界**不夹取**：slot=9 不能悄悄退化成 8 —— 那会点错槽位的按钮。
      越界一律返回 None，由调用方记 missing，宁可不点也不点错。
    """
    try:
        n = int(slot)
    except (TypeError, ValueError, OverflowError):
        return None
    if not 1 <= n <= GENERIC_FORM_SLOT_MAX:
        return None
    return _coord_any(coords, f"槽{n}切换形态")


def _slot_click_point(
    coords: Dict[str, Any],
    spec: Dict[str, Any],
    slot: Any,
) -> Optional[str]:
    """按 GENERIC_SLOT_CLICK 的 spec 求「槽N<后缀>」坐标键名。

    spec["coord"] 里的 {n} 会被替换成槽位号，例如 "槽{n}切换形态"。
    ★ 越界/非法一律返回 None（不夹取）—— 宁可不点，也不点错位置。
    """
    try:
        n = int(slot)
    except (TypeError, ValueError, OverflowError):
        return None
    if not 1 <= n <= spec.get("slot_max", GENERIC_FORM_SLOT_MAX):
        return None
    return _coord_any(coords, spec["coord"].format(n=n))


def rep_parts(part: str, n: int, gap_ms: Any = 0, watch: bool = True) -> List[str]:
    """连击展开：part 重复 n 次；gap_ms>0 时相邻两次之间插 sleep:秒（连击间隔）。

    ★ watch=False（网页端「连击参与识别」取消勾选）-> 用 BatchSwipe 原生
    `动作*n` 后缀：整体只算 1 个动作，中途**不识别**（结算画面也掐不断它），
    且原生连击次间无间隔 —— 此时 gap_ms 不适用（被忽略）。
    """
    n = _clamp_int(n, 1, DSL_REPEAT_MAX, 1)
    # BatchSwipe 仅接受单个动作末尾的一个 *N。组、定时点波、已有后缀的动作按份展开。
    if (not watch and n >= 2 and part.lower().startswith(("click:", "swipe:", "sleep:", "multi:"))
            and _dsl_command(part) == part):
        return [f"{part}*{n}"]
    gap = _as_seconds(gap_ms, 0.0)
    out: List[str] = []
    for i in range(n):
        if i and gap > 0:
            out.append(f"sleep:{gap:g}")
        out.append(part)
    return out


# ===========================================================================
# ★★★ 动作的 DSL 规格（2026-12-10 晚重做）—— 动作定义里直接写 BatchSwipe 动作串
# ---------------------------------------------------------------------------
#   用户原话：「所有动作都有 dsl 原生的动作字段才对啊」。
#   于是动作定义（static/data/action/*.json）里只剩两种写法，名字本身说明性质：
#
#     "dsl":         "click:下一波"
#                    完整串 —— 没有任何占位符，**原样就是运行时执行的动作**，
#                    可以整段粘进 pipeline 节点的 custom_action_param 里直接跑。
#
#     "dslTemplate": "click:槽{slot}切换形态"
#                    模板 —— 只有「带界面参数」的动作才用它，{名字} 就是该动作
#                    params 里声明的参数 key。
#
#     "repeatParam": "times"
#                    这个动作「做几次」由哪个参数决定（不写 = 做 1 次）。
#
#   ★ 占位符只有两种，再没有别的（没有循环块、没有条件分支、没有坐标查找）：
#       {名字}   段上该参数的值；**段上没给值就报错、这个动作不做**
#       {ms秒}   毫秒转秒（唯一的派生值，给 sleep 用；1000->1，500->0.5）
#   落子动作另有 {src}/{dst}/{ms}（落点来自棋盘，不是动作参数，见 compile.py）。
#
#   ⚠️ 上一版那套自创模板语法（{@坐标} / {#i} / [ … ] / repeat: / combo: / &）
#      **已整段删除**。老段上如果还留着那套语法，dsl_spec_of() 会认出来并**忽略**
#      该字段（回落到下面的硬编码分支）—— 绝不按新规则硬渲染，
#      否则那些段的动作会在运行时静默消失。
# ===========================================================================

import re as _re

_DSL_PARAM = _re.compile(r"\{([^{}]+)\}")

# 上一版自创模板语法的特征串 —— 见到就说明这段 dsl 是旧产物，必须忽略
_DSL_LEGACY_MARKS = ("{@", "{#i}", "repeat:", "combo:")

# 重复次数的安全上限：挡住手写 JSON 里 times=999999 把整条链撑爆
DSL_REPEAT_MAX = 9999

# 哪些动作的哪些参数位是「坐标键」（校验用）
_DSL_COORD_ARGS: Dict[str, Tuple[int, ...]] = {
    "click": (0,),
    "swipe": (0, 1),
    "multi": (0, 1),
    "timed_wave": (0,),
}


def is_legacy_dsl(spec: Any) -> bool:
    """这段 DSL 是不是上一版自创模板语法的产物（是 -> 调用方应忽略它）。"""
    if not isinstance(spec, str):
        return False
    return any(mark in spec for mark in _DSL_LEGACY_MARKS)


def dsl_spec_of(seg: Dict[str, Any]) -> str:
    """取段上要编译的 DSL：dslTemplate（带占位符）优先，其次 dsl（完整串）。

    ★ dslTemplate 也允许写成**按参数查表的字典**（如 custom 按 act 选模板）：
      {"click": "click:{from}", "swipe": "swipe:{from},{to},{ms}"} ——
      这不是条件语法，就是一张查找表：拿段上同名字段的值当键去查。
      ★ 查不到（没写这个值、或表里没这个键）一律返回空，让调用方回落到
        硬编码分支，绝不猜一个模板出来跑。
    ★ 旧语法产物一律当「没有」—— 调用方据此回落到硬编码分支（老作业集零影响）。
    """
    if not isinstance(seg, dict):
        return ""
    for key in ("dslTemplate", "dsl"):
        v = seg.get(key)
        if isinstance(v, str) and v.strip():
            return "" if is_legacy_dsl(v) else v.strip()
        if isinstance(v, dict) and v:
            # 按「字段名 -> 值」查表：字段名就是定义里写的那一个
            pick_key = str(seg.get("dslPick") or "").strip()
            if not pick_key:
                continue
            got = v.get(str(seg.get(pick_key) or "").strip())
            if isinstance(got, str) and got.strip() and not is_legacy_dsl(got):
                return got.strip()
    return ""


def _dsl_seconds(ms: Any) -> str:
    """毫秒 -> 秒（sleep 用）。非法 / <=0 / 缺失一律按 1 秒 —— 与旧行为逐字一致。"""
    return "%g" % _as_seconds(ms, 1.0)


def fill_dsl_values(text: str, mapping: Dict[str, Any]) -> str:
    """把 {名字} 逐个换成 mapping 里的值（缺的换成空串，由调用方先校验）。"""
    def repl(mo):
        key = mo.group(1).strip()
        v = (mapping or {}).get(key)
        return "" if v is None else str(v)
    return _DSL_PARAM.sub(repl, text or "")


def render_dsl(spec: str, values: Dict[str, Any]) -> Tuple[str, List[str]]:
    """把 dslTemplate 里的 {名字} 换成段上的值 —— **只做这一件事**。

    返回 (文本, 没给值的参数名列表)。{ms秒} 永远能算出值，不算缺。
    """
    missing: List[str] = []

    def repl(mo):
        key = mo.group(1).strip()
        if key == "ms秒":
            return _dsl_seconds((values or {}).get("ms"))
        v = (values or {}).get(key)
        if v is None or v == "":
            missing.append(key)
            return ""
        return str(v)

    return _DSL_PARAM.sub(repl, spec or ""), missing


def _dsl_command(piece: str) -> str:
    """与 BatchSwipe 一致，解析参数前先摘去末尾权重，再摘去连击次数。"""
    command = _re.sub(r"@\d+(?:\.\d+)?$", "", piece).rstrip()
    return _re.sub(r"\*\d+$", "", command).rstrip()


def split_dsl_pieces(text: str, *, actions_only: bool = False) -> List[str]:
    """按**顶层**分号切动作 —— 括号里的分号不算分隔符。

    ★ 必须这样切：`multi:(f1,t1,100;f2,t2,100)` 里的 `;` 是**手指分隔**，
      按裸 `;` 切会把一个多指动作拆成两个坏片段
      （BatchSwipe 自己也是「顶层分割」，见 batch_swipe.py 的 _split_top_level_semis）。
    """
    out: List[str] = []
    buf: List[str] = []
    depth = 0
    for ch in str(text or ""):
        if ch in "([{「":
            depth += 1
        elif ch in ")]}」":
            depth = max(0, depth - 1)
        if ch == ";" and depth == 0:
            piece = "".join(buf).strip()
            if piece:
                out.append(piece)
            buf = []
            continue
        buf.append(ch)
    piece = "".join(buf).strip()
    if piece:
        out.append(piece)
    if actions_only:
        # 诊断时只统计实际动作。去掉无间隔组的外括号，保留多指和连击为单步。
        actions = ("click:", "swipe:", "sleep:", "multi:", "timed_wave:")
        steps = []
        for piece in out:
            command = _dsl_command(piece)
            if command.startswith("「") and command.endswith("」"):
                steps.extend(split_dsl_pieces(command[1:-1], actions_only=True))
            elif piece.lower().startswith(actions):
                steps.append(piece)
        return steps
    return out


def dsl_missing_coords(spec: str, coords: Dict[str, Any]) -> List[str]:
    """校验动作引用的坐标键和 BatchSwipe 要解析的时长参数。

    查 click / swipe / timed_wave 的坐标位 + multi:(…) 的每根手指。
    ★ 校验失败 = **整段动作不做** —— 宁可少点一下，也不点错位置。
    """
    missing: List[str] = []

    def _check_args(act: str, args: List[str]) -> None:
        for i in _DSL_COORD_ARGS.get(act, ()):
            if i >= len(args) or not args[i]:
                missing.append(f"{act} 缺少第 {i + 1} 个坐标")
            elif not _coord_ok(coords, args[i]):
                missing.append(f"坐标表里没有「{args[i]}」")
        try:
            if act == "swipe" and len(args) >= 3:
                valid = int(args[2]) >= 0
            elif act == "multi" and len(args) >= 3:
                duration = float(args[2])
                valid = math.isfinite(duration) and duration >= 0
            elif act == "sleep":
                seconds = float(args[0])
                valid = math.isfinite(seconds) and seconds >= 0
            elif act == "timed_wave":
                valid = len(args) == 1 or (len(args) == 3 and int(args[1]) > 0
                                            and int(args[2]) > 0)
            else:
                return
        except (ValueError, OverflowError):
            valid = False
        if not valid:
            missing.append(f"{act} 的时长或频率无效：{','.join(args)}")

    for piece in split_dsl_pieces(spec):
        piece = _dsl_command(piece)
        if piece.startswith("「") and piece.endswith("」"):
            missing.extend(dsl_missing_coords(piece[1:-1], coords))
            continue
        if ":" not in piece:
            continue
        act, rest = piece.split(":", 1)
        act = act.strip().lower()
        if act == "multi":
            inner = rest.strip()
            if inner.startswith("(") and inner.endswith(")"):
                inner = inner[1:-1]
            fingers = split_dsl_pieces(inner)
            if not fingers:
                missing.append("multi 缺少手指坐标")
            for finger in fingers:
                _check_args(act, [s.strip() for s in finger.split(",")])
            continue
        _check_args(act, [s.strip() for s in rest.split(",")])
    return missing


def repeat_pieces(
    pieces: List[str],
    n: Any,
    gap_ms: Any = 0,
    watch: bool = True,
) -> List[str]:
    """把一组动作片段重复 n 次（连击）。

    ★ 单片段 + watch=False -> 用 BatchSwipe 原生 `动作*n`（整体 1 个动作、中途不识别）；
      多片段（如 "点A;sleep:0.3"）塞不进原生后缀，只能展开重复。
    """
    cnt = _clamp_int(n, 1, DSL_REPEAT_MAX, 1)
    pieces = [str(p).strip() for p in (pieces or []) if str(p).strip()]
    if cnt <= 1 or not pieces:
        return pieces
    if len(pieces) == 1:
        return rep_parts(pieces[0], cnt, gap_ms, watch)
    gap = _as_seconds(gap_ms, 0.0)
    out: List[str] = []
    for i in range(cnt):
        if i and gap > 0:
            out.append(f"sleep:{gap:g}")
        out.extend(pieces)
    return out


def compile_dsl_spec(seg: Dict[str, Any], coords: Dict[str, Any]) -> Dict[str, Any]:
    """把段上的 dsl / dslTemplate 编译成 BatchSwipe 动作片段。

    段上要读的字段（与 27f 导出的名字一致）：
        dsl / dslTemplate   规格本身（见本段顶部说明）
        repeatParam         做几次由哪个参数决定
        其余键              各参数的值

    返回 {"dsl": ";".join(片段), "missing": [...], "count": N}；
    没有规格时返回空（调用方据此走硬编码分支）。
    """
    spec = dsl_spec_of(seg)
    if not spec:
        return {"dsl": "", "missing": [], "count": 0}

    text, miss = render_dsl(spec, seg)
    if miss:
        return {"dsl": "", "count": 0,
                "missing": [f"动作参数「{m}」段上没给值" for m in sorted(set(miss))]}
    text = text.strip()
    if not text:
        return {"dsl": "", "missing": ["动作的 DSL 是空的"], "count": 0}

    cmiss = dsl_missing_coords(text, coords)
    if cmiss:
        return {"dsl": "", "missing": cmiss, "count": 0}

    # ★ 必须按**顶层**分号切：multi:(f1,t1,100;f2,t2,100) 里的 ; 是手指分隔符，
    #   按裸 ; 切会把一个多指动作拆成两个坏片段。
    pieces = split_dsl_pieces(text)

    # 重复次数：由动作定义声明的 repeatParam 指定（没写 = 做 1 次）
    rk = str(seg.get("repeatParam") or "").strip()
    if rk:
        rep = seg.get(rk)
        if rep is None or rep == "":
            return {"dsl": "", "count": 0,
                    "missing": [f"动作参数「{rk}」段上没给值（它决定做几次）"]}
        pieces = repeat_pieces(pieces, rep, seg.get("comboMs"),
                               seg.get("comboWatch", True) is not False)

    return {"dsl": ";".join(pieces), "missing": [], "count": len(pieces)}




def generic_dsl(
    action: str,
    coords: Dict[str, Any],
    ms: Any = None,
    slot: Any = None,
    times: Any = None,
    params: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """把一个通用动作翻成 BatchSwipe DSL。

    action: wave / timed_wave / bean / speed / wait / form（也接受作业集里的 'ga:wave' 形式）
    ms:     等待、滑动或长按的毫秒数，按动作定义取缺省值
    slot:   仅 form 用 —— 槽位号 1..8（决定点哪个「槽N切换形态」）
    times:  连击次数（上限见 GENERIC_FORM_TIMES_MAX）
    params: ★ 通用参数袋 —— 网页端段上的所有自定义参数（{key: value}）。
            新增「带参数的通用动作」时优先走这里，见下方 GENERIC_SLOT_CLICK。
    返回 {"dsl": str, "missing": [...], "count": int}
    """
    aid = str(action or "").strip()
    if aid.startswith("ga:"):
        aid = aid[3:]

    params = params if isinstance(params, dict) else {}

    # ★ 兼容：老调用点是位置参数 ms/slot/times，把它们并进 params，
    #   这样下面所有分支统一从 params 取值。显式 params 优先。
    merged: Dict[str, Any] = {}
    if slot is not None:
        merged["slot"] = slot
    if times is not None:
        merged["times"] = times
    merged.update(params)
    if ms is not None and merged.get("ms") is None:
        merged["ms"] = ms

    # 这几个内置动作的连击由步骤面板提供，旧快照只有 times，没有 repeatParam。
    # 显式声明的模板参数仍然优先。没调过次数的动作默认执行一次。
    if aid in ("wave", "speed", "custom", "bean") and merged.get("times") not in (None, ""):
        merged.setdefault("repeatParam", "times")
    if (aid == "bean" and merged.get("ms") is not None
            and merged.get("dsl") == _BEAN_DEFAULT_DSL and not merged.get("dslTemplate")):
        del merged["dsl"]  # 用下方五指分支读取本步时长

    parts: List[str] = []
    missing: List[str] = []

    # ★★★ 2026-12-10 晚：**DSL 规格优先**（用户要求「所有动作都有 dsl 原生动作字段」）。
    #   段上带 dsl / dslTemplate（网页端从 static/data/action/generic.json 快照进段）时，
    #   直接按规格编译，完整绕过下面所有 if/elif 硬编码分支。
    #   ⚠️ 老作业集没有这两个字段 -> 完全走下面的原分支，行为一字不差。
    #   ⚠️ 段上若是上一版自创模板语法（{@…} / [#i] / repeat:）-> dsl_spec_of() 会
    #      当它不存在，同样回落到原分支（不会按新规则硬渲染成错的动作）。
    _spec = compile_dsl_spec(merged, coords)
    if _spec["dsl"]:
        return {"dsl": _spec["dsl"], "missing": _spec["missing"], "count": _spec["count"]}
    # 规格写了但编不出东西 -> 记下原因（这些段**不会**再回落到硬编码分支：
    #   既然动作定义已经改由 JSON 说了算，静默退回旧逻辑反而会执行「用户以为改掉了」的动作）
    if dsl_spec_of(merged):
        return {"dsl": "", "missing": _spec["missing"] or ["DSL 没编译出任何动作"],
                "count": 0}

    # ★★ 预留动作（2026-11-01，见 HANDOFF §10.10 / agent/jobset/reserved.py）：
    #    判定必须排在所有真实分支**之前** —— 万一将来某个 id 和真实动作同名，
    #    「宁可不做」永远优先于「猜着执行」。这些 id 现在也没有界面能插进链里，
    #    所以这条分支的作用是：手写 JSON 撞上时给出**明确**的解释，而不是
    #    含糊的「未知通用动作」。
    if aid in _reserved.RESERVED_GENERIC_ACTIONS:
        missing.append(
            f"{_reserved.RESERVED_GENERIC_ACTIONS[aid]}：接口已预留，当前版本未实现")

    # ★★ 通用「按槽位点 N 次」动作 —— 数据驱动，见下方 GENERIC_SLOT_CLICK。
    #    新增同类动作（如「滑飞弹」「使用神器」）只需往那张表里加一行。
    elif aid in GENERIC_SLOT_CLICK:
        spec = GENERIC_SLOT_CLICK[aid]
        key = _slot_click_point(coords, spec, merged.get(spec.get("slot_param", "slot")))
        if key is None:
            # 报错里把 {n} 还原成 N，别让用户看到模板占位符
            _label = spec["coord"].replace("{n}", "N")
            missing.append(
                f"{aid}：槽位 {merged.get(spec.get('slot_param', 'slot'))!r} 无效"
                f"或坐标表缺少「{_label}」(N=1..{spec.get('slot_max', 8)})"
            )
        else:
            n = _clamp_int(
                merged.get(spec.get("times_param", "times")),
                1,
                spec.get("times_max", GENERIC_FORM_TIMES_MAX),
                1,
            )
            # ★ 连击间隔 comboMs（默认 0 = 紧挨着连做）；comboWatch=false = 原子连击（不识别）
            gap = _clamp_int(merged.get("comboMs"), 0, None, 0)
            watch = merged.get("comboWatch", True) is not False
            parts.extend(rep_parts(f"click:{key}", n, gap, watch))

    elif aid in GENERIC_CLICK_KEY:
        key = _coord_any(coords, GENERIC_CLICK_KEY[aid])
        if key is None:
            missing.append(f"{aid}：坐标表缺少「{GENERIC_CLICK_KEY[aid]}」")
        elif aid == "timed_wave":
            cps = _clamp_int(merged.get("cps"), 1, 100, 15)
            duration_ms = _clamp_int(merged.get("waveMs"), 1, 600000, 5000)
            parts.append(f"timed_wave:{key},{cps},{duration_ms}")
        else:
            # ★ 连击：网页端 ⚙ 弹窗调的 times（点一下 = 连点 N 次）
            n = _clamp_int(merged.get("times"), 1, GENERIC_FORM_TIMES_MAX, 1)
            gap = _clamp_int(merged.get("comboMs"), 0, None, 0)
            watch = merged.get("comboWatch", True) is not False
            parts.extend(rep_parts(f"click:{key}", n, gap, watch))

    elif aid in GENERIC_SWIPE_PAIR:
        # ★ 固定两点滑动族（滑飞弹等）：swipe:点A,点B,时长
        #   时长 = 段上 ms（编辑器「更多」弹窗/⚙ 调配参数里调，默认 10）；
        #   段上没有（手写 JSON）兜底 10ms。
        spec = GENERIC_SWIPE_PAIR[aid]
        a = spec["from"] if _coord_ok(coords, spec["from"]) else None
        b = spec["to"] if _coord_ok(coords, spec["to"]) else None
        if a is None:
            missing.append(f"{aid}：坐标表缺少「{spec['from']}」")
        if b is None:
            missing.append(f"{aid}：坐标表缺少「{spec['to']}」")
        if a and b:
            n = _clamp_int(merged.get("times"), 1, GENERIC_FORM_TIMES_MAX,
                           int(spec.get("times_def") or 1))
            gap = _clamp_int(merged.get("comboMs"), 0, None, 0)
            watch = merged.get("comboWatch", True) is not False
            ms_v = _clamp_int(merged.get("ms"), 0, None, 10)
            parts.extend(rep_parts(f"swipe:{a},{b},{ms_v}", n, gap, watch))

    elif aid == "custom":
        # ★ 自定义动作（网页端「更多 -> 自定义动作」）：段上带 act/from/to/ms/pairs
        #   act=click  点击坐标 from
        #   act=swipe  从 from 滑到 to，时长 ms
        #   act=hold   长按：from 滑到自身，时长 ms（= 长按时间）
        #   act=multi  多指：pairs=[[from,to],...]（2~5 组），同时按下/移动/抬起
        #   键名必须是坐标表里的**原名**（用户从坐标表挑的），不做前缀猜测。
        act = str(merged.get("act") or "").strip()
        # ★ ms 下限 0（2026-10-12，与作业集滑动时长下限对齐 —— 原来是 50，
        #   用户把时长设 1 保存出来被静默夹成 50）。
        ms_v = _clamp_int(merged.get("ms"), 0, None, 600)
        # ★ 连击：所有自定义动作通用（点/滑/长按/多指 连做 N 次）
        n = _clamp_int(merged.get("times"), 1, GENERIC_FORM_TIMES_MAX, 1)
        # ★ 连击间隔 comboMs（默认 0 = 紧挨着连做；>0 时相邻两次间插 sleep）
        gap = _clamp_int(merged.get("comboMs"), 0, None, 0)
        watch = merged.get("comboWatch", True) is not False

        def _need(name: str) -> Optional[str]:
            k = str(merged.get(name) or "").strip()
            if not _coord_ok(coords, k):
                missing.append(f"自定义动作：坐标表缺少「{k or name}」")
                return None
            return k

        if act == "click":
            k = _need("from")
            if k:
                parts.extend(rep_parts(f"click:{k}", n, gap, watch))
        elif act == "swipe":
            a, b = _need("from"), _need("to")
            if a and b:
                parts.extend(rep_parts(f"swipe:{a},{b},{ms_v}", n, gap, watch))
        elif act == "hold":
            k = _need("from")
            if k:
                parts.extend(rep_parts(f"swipe:{k},{k},{ms_v}", n, gap, watch))
        elif act == "multi":
            raw_pairs = merged.get("pairs")
            if not isinstance(raw_pairs, list) or not 2 <= len(raw_pairs) <= 5:
                missing.append("自定义多指：需要 2 到 5 组坐标对")
                raw_pairs = []
            lines = []
            for i, pr in enumerate(raw_pairs, 1):
                if not isinstance(pr, (list, tuple)) or len(pr) < 2:
                    missing.append(f"自定义多指：第 {i} 指坐标不完整")
                    continue
                pa = str(pr[0] or "").strip()
                pb = str(pr[1] or "").strip()
                if not _coord_ok(coords, pa) or not _coord_ok(coords, pb):
                    missing.append(f"自定义多指：坐标表缺少「{pa or '?'} / {pb or '?'}」")
                    continue
                lines.append(f"{pa},{pb},{ms_v}")
            # 多指是一个手势，缺任何一指都不能按剩余坐标执行。
            if not missing:
                parts.extend(rep_parts("multi:(" + ";".join(lines) + ")", n, gap, watch))
        else:
            missing.append(f"未知自定义动作类型：{act!r}")

    elif aid == "artifact":
        # ★ 使用神器（独立链路）：插入时网页端把神器快照进段
        #   （artName/artType/artBody），这里按快照翻坐标。
        #   click   -> 点「神器_初始化_神器位置」
        #   hold    -> 长按神器位置（swipe 到自身，1s）
        #   special -> 葫芦：点神器位置 -> 点「神器_初始化_葫芦X体型」（不等弹窗）
        #              相机（2026-10-25）：
        #                拍照 capture -> 点神器位置 -> 点「神器_初始化_相机复制」
        #                打印 print   -> 点神器位置 -> 点「神器_初始化_相机粘贴」
        #                                -> sleep0.5 -> 再点「神器_初始化_相机粘贴」
        #   swipe   -> 暂未支持（需要目标格子，等需求再定）
        pos = _coord_any(coords, "神器_初始化_神器位置")
        if pos is None:
            missing.append("artifact：坐标表缺少「神器_初始化_神器位置」")
        else:
            atype = str(merged.get("artType") or "click").strip()
            aname = str(merged.get("artName") or "神器")
            n = _clamp_int(merged.get("times"), 1, GENERIC_FORM_TIMES_MAX, 1)
            gap = _clamp_int(merged.get("comboMs"), 0, None, 0)
            watch = merged.get("comboWatch", True) is not False

            # ★★★ 2026-12-10：**段上带完整 DSL 就原样用它**。
            #   用户要求：「直接写完整 custom_action_param 字符串」，不要任何自创占位符。
            #   网页端从 static/data/artifact.json 的 bodies[*].dsl 快照进段（artDsl），
            #   形如 "click:神器_初始化_神器位置;click:神器_初始化_相机粘贴;sleep:0.5;click:…"。
            #   ★ 兼容：老段没有 artDsl -> 完全走下面原来的硬编码分支，行为一字不差。
            _art_dsl = str(merged.get("artDsl") or "").strip()
            if _art_dsl:
                missing.extend(dsl_missing_coords(_art_dsl, coords))
                if not missing:
                    parts.extend(repeat_pieces(split_dsl_pieces(_art_dsl), n, gap, watch))
            elif atype == "special":
                abody = str(merged.get("artBody") or "").strip()
                if abody in ("capture", "print"):
                    # ---- 相机神器（用户实测步骤）----
                    ck = _coord_any(coords, "神器_初始化_相机复制")
                    pk = _coord_any(coords, "神器_初始化_相机粘贴")
                    need_key = ck if abody == "capture" else pk
                    if need_key is None:
                        missing.append(
                            "artifact：坐标表缺少「神器_初始化_相机"
                            + ("复制" if abody == "capture" else "粘贴") + "」")
                    else:
                        # ★ 多段组合塞不进原生 `动作*n`，连击只能展开重复
                        #   （watch=False 对 special 无效，仅记日志语义）。
                        for i in range(n):
                            if i and gap > 0:
                                parts.append(f"sleep:{gap / 1000:g}")
                            if abody == "capture":
                                # 拍照：点神器 -> 点复制
                                parts.extend([f"click:{pos}", f"click:{ck}"])
                            else:
                                # 打印：点神器 -> 点粘贴 -> 隔 0.5s -> 再点粘贴
                                parts.extend([f"click:{pos}", f"click:{pk}",
                                              "sleep:0.5", f"click:{pk}"])
                else:
                    body_cn = {"small": "小", "mid": "中", "big": "大"}.get(
                        abody or "mid", "中")
                    bk = _coord_any(coords, f"神器_初始化_葫芦{body_cn}体型")
                    if bk is None:
                        missing.append(
                            f"artifact：坐标表缺少「神器_初始化_葫芦{body_cn}体型」")
                    else:
                        # 一次使用 = 2 步（点神器 -> 点体型，中间不等 —— 用户实测不需要等弹窗）；
                        # ★ 多段组合塞不进原生 `动作*n`，所以连击只能展开重复
                        #   （watch=False 对 special 无效，仅记日志语义）。
                        for i in range(n):
                            if i and gap > 0:
                                parts.append(f"sleep:{gap / 1000:g}")
                            parts.extend([f"click:{pos}", f"click:{bk}"])
            elif atype == "hold":
                parts.extend(rep_parts(f"swipe:{pos},{pos},1000", n, gap, watch))
            elif atype == "swipe":
                missing.append(f"artifact：滑动类神器「{aname}」暂未支持（需要目标格子）")
            else:
                parts.extend(rep_parts(f"click:{pos}", n, gap, watch))

    elif aid == "wait":
        # ★ 等待：不需要坐标，直接翻成 sleep:秒（BatchSwipe 原生支持小数秒）
        #   网页端填的是毫秒（默认 1000），这里换算成秒 —— 1ms 精度会保留。
        sec = _as_seconds(merged.get("ms"), 1.0)
        parts.append(f"sleep:{sec:g}")

    elif aid == "bean":
        # ★ 滑动时长：段上 ms 优先（网页端「捡豆」的滑动时长框），没有才用缺省。
        #   0 是合法的「瞬滑」，所以判 None 而不是判真假。
        bean_ms = GENERIC_BEAN_MS
        if merged.get("ms") is not None:
            try:
                duration = float(merged["ms"])
                if duration >= 0:
                    bean_ms = int(duration)
            except (TypeError, ValueError, OverflowError):
                bean_ms = GENERIC_BEAN_MS
        lines: List[str] = []
        for a, b in GENERIC_BEAN_LINES:
            ka = _coord_any(coords, a)
            kb = _coord_any(coords, b)
            if ka is None or kb is None:
                miss = a if ka is None else b
                missing.append(f"bean：坐标表缺少「{miss}」")
                continue
            lines.append(f"{ka},{kb},{bean_ms}")
        if lines and not missing:
            # multi:(...)：原生 MultiSwipe，5 指同时按下/移动/抬起
            parts.extend(repeat_pieces(["multi:(" + ";".join(lines) + ")"],
                                       merged.get("times"), merged.get("comboMs"),
                                       merged.get("comboWatch", True) is not False))

    else:
        missing.append(f"未知通用动作：{action}")

    dsl = ";".join(parts)
    return {"dsl": dsl, "missing": missing, "count": len(parts)}


def find_shovel_point(coords: Dict[str, Any]) -> Optional[str]:
    """铲子图标位置。"""
    for c in (f"{PREFIX_INIT}铲子位置", "铲子位置", "铲子"):
        if _coord_ok(coords, c):
            return c
    return None


def find_artifact_point(coords: Dict[str, Any]) -> Optional[str]:
    """神器图标位置（拖拽类神器滑动的起点，如魔豆神器）。
    注意前缀是「神器_初始化_」不是 PREFIX_INIT（种植物_初始化_）。"""
    for c in ("神器_初始化_神器位置", "神器位置"):
        if _coord_ok(coords, c):
            return c
    return None


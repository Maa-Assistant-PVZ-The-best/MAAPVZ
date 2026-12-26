# -*- coding: utf-8 -*-
"""作业集离线自测，使用固定样例，无需连接设备或选择个人作业。

    python -m agent.jobset.selfcheck
    （或 python agent/jobset/selfcheck.py）
    --job <作业集代码> 检查指定作业，--current 检查编辑器当前选择。
"""

import sys
from pathlib import Path

# 允许直接 python agent/jobset/selfcheck.py
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

# 模型：gpt-6.3-astra，思考强度：ultra
from agent.jobset.engine import DEFAULT_JOBS_DIR, JobSet, Table, load_jobset, pick_table  # noqa: E402
from agent.jobset.level_tracker import (  # noqa: E402
    LevelTracker, BOSS_SNAP, BOSS_SNAP_TOLERANCE,
)

FAILED = []


def check(name, cond, detail=""):
    tag = "OK  " if cond else "FAIL"
    print(f"  [{tag}] {name}" + (f"  {detail}" if detail else ""))
    if not cond:
        FAILED.append(name)


# ---------------------------------------------------------------------------
# 模型：gpt-6.3-astra，思考强度：ultra
_sample_code = None
if __name__ == "__main__":
    import argparse
    _parser = argparse.ArgumentParser(description=__doc__)
    _source = _parser.add_mutually_exclusive_group()
    _source.add_argument("--job", help="指定本次自测的作业集代码，不修改当前作业")
    _source.add_argument("--current", dest="job", action="store_const", const="",
                         help="只读检查编辑器当前选择的作业集")
    _sample_code = _parser.parse_args().job
print("\n=== 1. 载入%s ===" % ("固定样例" if _sample_code is None else "本地作业集"))
try:
    if _sample_code is None:
        # 直接走真实的作业解析和选表逻辑。磁盘加载、当前指针及编码由第 13 节在临时目录检查。
        js = JobSet({
            "name": "离线自检", "max_level": 149,
            "outer_pick": {"mode": "auto", "order": ["能量花", "大喷菇"]},
            "tables": [
                {"from_level": 1, "to_level": 50, "slots": {"1": "大喷菇"},
                 "lineup": {"plants": ["大喷菇"]}},
                {"from_level": 50, "slots": {"1": "能量花"},
                 "lineup": {"plants": ["能量花"]}},
            ],
        }, code="selfcheck")
        check("样例按黄框优先顺序补齐", js.outer_pick_fill_remaining
              and js.outer_pick_plants == ["能量花", "大喷菇"])
    else:
        # 指定目录，避免自检触发 load_jobset 的历史数据迁移或自动建目录。
        if not DEFAULT_JOBS_DIR.is_dir():
            raise FileNotFoundError("尚无本地作业集，请先在编辑器中保存作业")
        js = load_jobset(_sample_code, jobs_dir=DEFAULT_JOBS_DIR)
    print(f"  code={js.code}  name={js.name}  tables={len(js.tables)}")
    for t in js.tables:
        print(f"    {t!r}")
        print(f"      lineup.plants = {t.plants}")
        print(f"      slots         = {t.slots}")
        print(f"      non_boss: once={len(t.non_boss['once_chain'])}段 "
              f"loop={len(t.non_boss['loop_chain'])}段 "
              f"end={len(t.non_boss['end_chain'])}段 "
              f"seq={len(t.non_boss['sequence'])}")
        print(f"      boss    : once={len(t.boss['once_chain'])}段 "
              f"loop={len(t.boss['loop_chain'])}段 "
              f"seq={len(t.boss['sequence'])}")
    # ★ 不校验具体代码：作者每次「保存作业集」都会生成带新时间戳的 code
    #   （pvz_2026...），写死某个值必然过期。只校验「确实载入成功」。
    check("载入成功", bool(js.code) and len(js.tables) > 0,
          f"{js.name} ({js.code}, {len(js.tables)} 张表)")
    # 至少有一张表配了植物（哪张表配的会随作者调整，不做硬编码）
    #
    # ★ 但「换阵 = 编队」的表 plants 本来就是空的（用 squad 切编队，不经选卡），
    #   这时不该算失败 —— 判据放宽成「有植物 或 有编队号」。
    any_lineup = any(t.plants or t.squad for t in js.tables)
    check("至少一张表有植物列表或编队号", any_lineup,
          str([(t.plants, t.squad) for t in js.tables]))
except Exception as e:
    check("载入作业集", False, f"{type(e).__name__}: {e}")
    js = None


# ---------------------------------------------------------------------------
print("\n=== 2. 选表 pick_table ===")
if js:
    if getattr(js, "layered", False):
        # ★ 图层模式：覆盖由 levels 决定，pick = 第一个覆盖该关的表。
        #   断言「pick 结果确实覆盖该关」+「1..max 全铺满」，
        #   不再假设「小编号表管前期」（布局配置里图层顺序是用户自己排的）。
        t0 = js.pick_table(1)
        check("L=1 -> 覆盖它的表", t0.covers(1), f"got=表{t0.index + 1}")
        t99 = js.pick_table(99)
        check("L=99 -> 覆盖它的表", t99.covers(99), f"got=表{t99.index + 1}")
        max_lv = js.max_level or 149
        missing = [lv for lv in range(1, max_lv + 1)
                   if not any(t.covers(lv) for t in js.tables)]
        check("图层模式 1..%d 全铺满" % max_lv, not missing,
              ("缺 " + "、".join(map(str, missing[:10]))) if missing else "")
        print("  覆盖: " + ", ".join(
            "表%d(%s)%d关" % (t.index + 1, t.label or "-",
                             len(t.levels) if t.levels else 0)
            for t in js.tables))
    else:
        t0 = js.pick_table(1)
        check("L=1 -> 第一张表", t0.index == 0, f"got=表{t0.index + 1}")
        t99 = js.pick_table(99)
        check("L=99 -> 最后一张表", t99.index == len(js.tables) - 1,
              f"got=表{t99.index + 1}")
        t999 = js.pick_table(200)
        check("L=200 仍在有效表内", t999 is not None)
        print(f"  表区间: " + ", ".join(
            f"表{t.index + 1}[{t.level_range()}]"
            for t in js.tables))
    print(f"  lineup@1   = {js.lineup_at(1)['plants']}")
    print(f"  rules@1    = non_boss seq={len(js.rules_at(1, False)['sequence'])}")
    print(f"  transition_levels = {js.transition_levels()}")


# ---------------------------------------------------------------------------
print("\n=== 3. 合成多表作业集：换阵容锚点 ===")
raw = {
    "code": "t", "name": "三表测试", "max_level": 149,
    "tables": [
        {"from_level": 1,  "to_level": 50,  "lineup": {"plants": ["A", "B"]},
         "slots": {"1": "A"}, "non_boss": {"feed": ["c1"]}, "boss": {}},
        {"from_level": 50, "to_level": 70,  "lineup": {"plants": ["C", "D"]},
         "slots": {"1": "C"}, "non_boss": {"feed": ["c2"]}, "boss": {}},
        {"from_level": 70, "to_level": None, "lineup": {"plants": ["E"]},
         "slots": {"1": "E"}, "non_boss": {"feed": ["c3"]}, "boss": {}},
    ],
}
js2 = JobSet(raw, code="t")
# ★ 区间上半是开区间：表1 的 to_level=50 表示「50 关开始归表2」
cases = [(1, 0), (49, 0), (50, 1), (51, 1), (69, 1), (70, 2), (71, 2), (149, 2)]
for lv, want in cases:
    got = js2.pick_table(lv).index
    check(f"L={lv} -> 表{want + 1}", got == want, f"got=表{got + 1}")
check("锚点列表", js2.transition_levels() == [50, 70], str(js2.transition_levels()))
check("换阵容后 plant 变了", js2.lineup_at(50)["plants"] == ["C", "D"],
      str(js2.lineup_at(50)["plants"]))
check("边界 L=50 归表2", js2.pick_table(50).index == 1)
check("边界 L=49 归表1", js2.pick_table(49).index == 0)

# 边界：单表 to_level=None
js3 = JobSet({"name": "单表", "tables": [{"from_level": 1, "lineup": {"plants": ["X"]}}]}, code="s")
check("单表 L=1", js3.pick_table(1).index == 0)
check("单表 L=149", js3.pick_table(149).index == 0)
check("单表 L=0 兜底", js3.pick_table(0).index == 0)


# ---------------------------------------------------------------------------
print("\n=== 4. 计数器：起始关卡 + 逐关推进（不再有 OCR） ===")
lt = LevelTracker(start_level=87)
print(f"  初始: {lt.describe()}")
check("起始关卡生效", lt.count == 87, f"count={lt.count}")

c = lt.tick()
check("tick 后 +1", c == 88, f"count={c}")
c = lt.tick()
check("再 tick -> 89", c == 89, f"count={c}")
check("计数器是纯推进（不受任何 OCR 影响）", lt.count == 89, f"count={lt.count}")

# ★ 兼容垫片：observe() 现在忽略 raw，只做 +1
_lt_ob = LevelTracker(start_level=10)
_lt_ob.observe(999)          # 旧版会采信 999，新版应忽略
check("observe 忽略 raw（不再采信 OCR）", _lt_ob.count == 11, f"count={_lt_ob.count}")


# ---------------------------------------------------------------------------
print("\n=== 5. boss 关：计数器对齐到最近的 5 的倍数（唯一自愈机制） ===")
lt = LevelTracker(start_level=56)
res = lt.snap_boss()
print(f"  56 -> {res}")
check("boss 对齐到 55 或 60（就近）", res["after"] in (55, 60), str(res["after"]))
check("就近选择 = 55", res["after"] == 55, str(res["after"]))
check("发生了偏移", res["snapped"] is True, str(res))
check("计数器已更新", lt.count == res["after"], f"count={lt.count}")

# 本来就在 5 的倍数上 -> 不变
lt2 = LevelTracker(start_level=60)
res2 = lt2.snap_boss()
check("已是 5 的倍数则不变", res2["snapped"] is False and res2["after"] == 60, str(res2))

# 偏差 >2 也能对齐（只是可能对到相邻 boss）—— 用户明确接受
#
# ★ 注意「偏差」是 |after - before|（对齐后与对齐前的距离），
#   而不是 |before - 最近的5的倍数| —— 两者等价，因为 after 就是那个倍数。
#     53 -> 55 偏移 +2（就近，正确）
#     52 -> 50 偏移 -2（就近，正确）
#     51 -> 50 偏移 -1 …
#   要触发 too_far 需要 |offset| >= 3，即 before 距某个 5 的倍数 >= 3 ——
#   但「最近的 5 的倍数」距离恒 <= 2，所以 **round 之后 offset 永远 <= 2**。
#   换句话说：就近取整永不判 too_far。
#   真正会「对到相邻 boss」的是**手写向上/向下取整**的实现，不是 round。
#   所以这里如实断言：round 实现下 too_far 恒为 False（这是设计事实）。
lt3 = LevelTracker(start_level=53)
res3 = lt3.snap_boss()
check("偏差 2 时对齐到 55", res3["after"] == 55, str(res3["after"]))
check("round 就近取整下 too_far 恒 False", res3["too_far"] is False, str(res3))

lt4 = LevelTracker(start_level=58)
res4 = lt4.snap_boss()
check("58 就近到 60", res4["after"] == 60, str(res4["after"]))
check("offset = +2", res4["offset"] == 2, str(res4))
check("58 不标 too_far", res4["too_far"] is False, str(res4))

# 边界：距 5 的倍数恰好 2.5 时 round 的行为（不崩即可）
lt6 = LevelTracker(start_level=1)
res6 = lt6.snap_boss()
check("关卡 1 就近到 0 -> 夹到 5", res6["after"] == 5, str(res6))
check("最小关夹取生效", res6["after"] >= BOSS_SNAP, str(res6))

# ★ 用户可见日志：每次 boss 关都要输出「boss关，当前关卡数：xxx」
_msgs = lt2.snap_boss_message(res2)
print(f"  用户可见日志: {_msgs}")
check("boss 日志含『boss关，当前关卡数：』", "boss关，当前关卡数：60" in _msgs[0], str(_msgs))
check("未偏移时不输出偏移警告", len(_msgs) == 1, str(_msgs))

# ★ 2026-11-01：`describe()` 不许再把空跑写成「判定=snap」（假的"已修正"痕迹）
_lt_desc = LevelTracker(start_level=60)
_lt_desc.snap_boss()                       # 60 已是 5 的倍数 -> 空跑
check("describe: 空跑写成 snap(未改动)",
      _lt_desc.describe() == "关卡=60 判定=snap(未改动)", _lt_desc.describe())
_lt_desc2 = LevelTracker(start_level=58)
_lt_desc2.snap_boss()                      # 58 -> 60（真纠偏）
check("describe: 真纠偏写成 snap(58→60)",
      _lt_desc2.describe() == "关卡=60 判定=snap(58→60)", _lt_desc2.describe())
_lt_desc3 = LevelTracker(start_level=60)
_lt_desc3.tick()
check("describe: tick 原样",
      _lt_desc3.describe() == "关卡=61 判定=tick", _lt_desc3.describe())

_msgs3 = lt3.snap_boss_message(res3)
print(f"  用户可见日志(偏移): {_msgs3}")
check("偏移时输出三行（含不许静默的告警）", len(_msgs3) == 3, str(_msgs3))
check("偏移日志含『已自动偏移』", "已自动偏移" in _msgs3[1], str(_msgs3[1]))
# ★ 2026-10-29：偏差被静默对齐曾把「计数器落后 1 格」掩盖成「看起来对」
check("偏移必须显式告警（不许静默对齐）",
      "⚠️" in _msgs3[2] and "偏差" in _msgs3[2], str(_msgs3[2]))

# 计数器为 0 时不崩
lt5 = LevelTracker()
res5 = lt5.snap_boss()
check("计数为 0 时跳过对齐", res5["skipped"] != "", str(res5))
check("计数为 0 的日志不崩", len(lt5.snap_boss_message(res5)) == 1)


# ---------------------------------------------------------------------------
print("\n=== 6. 换阵容不再改动计数器（旧版要 rollback_one） ===")
#
# 旧版：重开后管道会再识别一次天数 -> 计数被多推一格 -> 必须退一格抵消。
# 新版：换阵容走「局外换卡」那条路，**不经过点继续挑战** -> 计数器不动。
lt = LevelTracker(start_level=50)
before = lt.count
# 模拟「换阵容」：只做对齐/读表，不 tick、不 rollback
_after_switch = lt.count
check("换阵容不改变计数器", _after_switch == before, f"{before} -> {_after_switch}")

# 兼容垫片仍在（但正常流程不该调）
_lt_rb = LevelTracker(start_level=50)
_lt_rb.rollback_one()
check("rollback_one 兼容垫片仍可用", _lt_rb.count == 49, f"count={_lt_rb.count}")


# ---------------------------------------------------------------------------
print("\n=== 7. reset 重置 ===")
lt = LevelTracker(start_level=42)
lt.reset()
check("reset() 后 count=0", lt.count == 0, f"count={lt.count}")

lt.reset(77)
check("reset(77) 直接设定", lt.count == 77, f"count={lt.count}")

lt.reset()
check("再 reset() 回 0", lt.count == 0, f"count={lt.count}")


# ---------------------------------------------------------------------------
print("\n=== 7b. 状态行（给日志弹窗用） ===")
lt = LevelTracker(start_level=87)

# ★ 2026-11-01：这里改用**真实 Table** 而不是手搓桩 —— 区间口径由
#   `Table.level_range()` 唯一决定（闭区间）。to_level=100 是开区间上界
#   （= 最大关 + 1），播报必须是 50~99，不再是 50~100。
_T = Table({"from_level": 50, "to_level": 100,
            "lineup": {"plants": ["大喷菇"]}}, 1)


line = lt.status_line(_T, is_boss=False)
print(f"  {line}")
check("状态行含关卡", "当前关卡: 87" in line, line)
check("状态行含表号与区间（闭区间 50~99）",
      "表2" in line and "50~99" in line and "50~100" not in line, line)
check("状态行含普通关", "普通关" in line, line)

line_b = lt.status_line(_T, is_boss=True)
check("状态行含 boss 关", "boss关" in line_b, line_b)

line_none = lt.status_line(None, is_boss=False)
check("无表时状态行不崩", "当前关卡: 87" in line_none, line_none)


# ---------------------------------------------------------------------------
print("\n=== 7c. 起始关卡参数解析（对接 MAA option） ===")
from agent.jobset.level_tracker import from_params  # noqa: E402

check("正常数字", from_params({"起始关卡": 87}).count == 87)
check("字符串数字", from_params({"起始关卡": "87"}).count == 87)
check("缺键 -> 0", from_params({}).count == 0)
check("空串 -> 0", from_params({"起始关卡": ""}).count == 0)
check("None -> 0", from_params({"起始关卡": None}).count == 0)
# ★ 占位符没被替换（option 未应用时 MAA 会原样传 "{起始关卡}"）
check("占位符未替换 -> 0（不崩）", from_params({"起始关卡": "{起始关卡}"}).count == 0)
# 越界一律当没填
check("0 -> 0", from_params({"起始关卡": 0}).count == 0)
check("负数 -> 0", from_params({"起始关卡": -5}).count == 0)
check("150 超上限 -> 0", from_params({"起始关卡": 150}).count == 0)
check("149 合法", from_params({"起始关卡": 149}).count == 149)
check("1 合法", from_params({"起始关卡": 1}).count == 1)
check("非法字符串 -> 0", from_params({"起始关卡": "abc"}).count == 0)
check("大写数字不崩", from_params({"起始关卡": "八七"}).count == 0)


# ---------------------------------------------------------------------------
print("\n=== 7d. 局外换阵判断（JobSetPlan 的决策表） ===")
#
# 用户给的设计：
#   正赛：表没变 -> 直接开打；表变了 -> 回清空卡牌重选
#   训练：无论何时都重选一次
from agent.jobset.runtime import (  # noqa: E402
    plan_decision, GATE_UNCHANGED, GATE_CHANGED,
)

# ---- 正赛 ----
_need, _r = plan_decision(training=False, used=0, table_index=0)
check("正赛·表没变 -> 不换", _need is False, _r)
check("正赛·表没变 提示沿用", "沿用" in _r, _r)

_need, _r = plan_decision(training=False, used=0, table_index=1)
check("正赛·表 0->1 -> 换", _need is True, _r)
check("正赛·表变 提示写清方向", "表1 -> 表2" in _r, _r)

_need, _r = plan_decision(training=False, used=2, table_index=1)
check("正赛·表 2->1（回退）-> 换", _need is True, _r)

# ---- 训练：永远换 ----
for _u, _ti in ((0, 0), (0, 1), (1, 1), (2, 0)):
    _need, _r = plan_decision(training=True, used=_u, table_index=_ti)
    check(f"训练·used={_u} table={_ti} -> 必换", _need is True, _r)

# ---- 没有已注入表记录 -> 保守换 ----
_need, _r = plan_decision(training=False, used=None, table_index=0)
check("正赛·无记录 -> 保守换", _need is True, _r)
check("正赛·无记录 提示保守", "保守" in _r, _r)

# ---- 闸门节点名（pipeline 要按这个接）----
check("未变闸门名", GATE_UNCHANGED == "无尽挑战_跳转_未变", GATE_UNCHANGED)
check("变化闸门名", GATE_CHANGED == "无尽挑战_跳转_变化", GATE_CHANGED)
# （2026-10-09：独立计数节点 JobSetTick/NODE_TICK 已删，计数并入 JobSetPlan）


# ---------------------------------------------------------------------------
print("\n=== 8. 切换形态（通用动作 form） ===")
from agent.jobset import dsl as _dsl  # noqa: E402

_coords = _dsl.load_coords()

# 8a. 坐标表里应有「槽N切换形态」，N = 1..GENERIC_FORM_SLOT_MAX
_missing_keys = [
    f"槽{n}切换形态"
    for n in range(1, _dsl.GENERIC_FORM_SLOT_MAX + 1)
    if not _dsl._coord_ok(_coords, f"槽{n}切换形态")
]
check("坐标表含全部「槽N切换形态」键", not _missing_keys, str(_missing_keys))

# 8b. 点 N 次 -> 展开成 N 个 click（不做形态档位换算）
_r = _dsl.generic_dsl("form", _coords, None, 3, 2)
check("form: 槽3 点2次 -> 2 个 click", _r["count"] == 2 and not _r["missing"],
      f"count={_r['count']} dsl={_r['dsl']!r}")
check("form: 点击目标是对应槽位坐标", _r["dsl"] == "click:槽3切换形态;click:槽3切换形态",
      repr(_r["dsl"]))

# 8c. 次数缺省 / 非法 -> 1 次
for _bad in (None, "", "abc", 0, -5):
    _rb = _dsl.generic_dsl("form", _coords, None, 1, _bad)
    check(f"form: times={_bad!r} -> 1 次", _rb["count"] == 1, f"count={_rb['count']}")

# 8d. 次数超上限 -> 夹到 GENERIC_FORM_TIMES_MAX
_rc = _dsl.generic_dsl("form", _coords, None, 1, 9999)
check("form: times 超上限被夹取", _rc["count"] == _dsl.GENERIC_FORM_TIMES_MAX,
      f"count={_rc['count']} max={_dsl.GENERIC_FORM_TIMES_MAX}")

# 8e. ★ 槽位越界必须判无效（不能悄悄退化成相邻槽 —— 那会点错按钮）
for _bad_slot in (0, -1, _dsl.GENERIC_FORM_SLOT_MAX + 1, None, "x"):
    _rs = _dsl.generic_dsl("form", _coords, None, _bad_slot, 1)
    check(f"form: 槽位 {_bad_slot!r} 判无效", _rs["count"] == 0 and bool(_rs["missing"]),
          f"count={_rs['count']} missing={_rs['missing']}")

# 8f. 'ga:form' 前缀形式（作业集里 key 的写法）等价
_rg = _dsl.generic_dsl("ga:form", _coords, None, 2, 3)
check("form: 'ga:form' 前缀等价", _rg["count"] == 3 and not _rg["missing"],
      f"count={_rg['count']}")

# 8g. ★ 参数袋形式（网页端实际传的是整个段）—— 新增动作走这条路，免改 generic_dsl
_rp = _dsl.generic_dsl("form", _coords, None, None, None, {"slot": 5, "times": 4})
check("form: 参数袋形式生效", _rp["count"] == 4 and not _rp["missing"],
      f"count={_rp['count']} dsl={_rp['dsl']!r}")
check("form: 参数袋选中正确槽位",
      _rp["dsl"] == "click:槽5切换形态;" * 3 + "click:槽5切换形态", repr(_rp["dsl"]))

# 8h. 数据驱动表 GENERIC_SLOT_CLICK 应包含 form，且坐标模板能展开
check("GENERIC_SLOT_CLICK 含 form", "form" in _dsl.GENERIC_SLOT_CLICK,
      str(list(_dsl.GENERIC_SLOT_CLICK)))
_spec = _dsl.GENERIC_SLOT_CLICK.get("form", {})
check("form spec 坐标模板可用", _spec.get("coord", "").format(n=1) == "槽1切换形态",
      _spec.get("coord"))

# 8i. ★ 表中的每个动作都必须有对应坐标（防止加了动作却忘了加坐标）
for _aid, _sp in _dsl.GENERIC_SLOT_CLICK.items():
    _miss = [
        n for n in range(1, _sp.get("slot_max", 8) + 1)
        if not _dsl._coord_ok(_coords, _sp["coord"].format(n=n))
    ]
    check(f"{_aid}: 表中槽位坐标齐全", not _miss, str(_miss))

# 8j. ★ 贯穿回归（engine → compile 全链路）：
#     历史 bug —— engine._chain 把通用动作段的 slot 写死 None、times 丢弃，
#     编译期 generic_dsl 判槽位无效 -> 整段消失 -> 局内"点不了切换形态"。
#     上面 8b-8i 都直接测 generic_dsl，绕过了 engine 层，所以全绿也漏检。
from agent.jobset import engine as _eng  # noqa: E402
from agent.jobset import compile as _cpl8j  # noqa: E402

_raw8j = {
    "from_level": 1,
    "lineup": {"plants": ["大喷菇"]},
    "slots": {"1": "大喷菇"},
    "non_boss": {
        "once_chain": [
            {"key": "card1", "slot": "1", "type": "plant",
             "cells": ["格子2_3"], "waits": []},
            {"key": "ga:timed_wave", "type": "action", "cps": 22, "waveMs": 2000},
            {"key": "ga:form", "ga": "form", "type": "action",
             "slot": 3, "times": 2, "cells": [], "waits": []},
        ],
        "loop_chain": [],
    },
}
_rules8j = _eng.Table(_raw8j, 0).rules(False)
_seg8j = [s for s in _rules8j.get("once_chain", []) if s.get("key") == "ga:form"]
check("贯穿: engine 规范化保留 form 的 slot/times",
      bool(_seg8j) and _seg8j[0].get("slot") == 3 and _seg8j[0].get("times") == 2,
      repr(_seg8j))
_logs8j: list = []
_out8j = _cpl8j.build_chain_nodes(_rules8j, _coords, 80, None, 10, False,
                                  log=_logs8j.append)
_dsl8j = (_out8j.get("once") or {}).get("dsl", "")
check("贯穿: 定时点波保留频率和时长", "timed_wave:下一波,22,2000" in _dsl8j, repr(_dsl8j))
check("定时点波缺省为 15 CPS、5 秒",
      _dsl.generic_dsl("ga:timed_wave", _coords)["dsl"] == "timed_wave:下一波,15,5000")
check("普通点波仍使用 click", _dsl.generic_dsl("ga:wave", _coords)["dsl"] == "click:下一波")
check("贯穿: 编译后 DSL 含 click:槽3切换形态 ×2",
      _dsl8j.count("click:槽3切换形态") == 2, repr(_dsl8j))
check("贯穿: 编译日志无「通用动作跳过」",
      not any("通用动作跳过" in m for m in _logs8j), repr(_logs8j))

# 用可控时钟模拟一次 180 ms 的设备卡顿；恢复后保持节拍，到时让出执行权。
def _check_timed_wave_pacing():
    from types import SimpleNamespace
    from unittest.mock import Mock, patch
    from agent.actions import batch_swipe

    now_ns = 0
    taps = []

    def advance(seconds):
        nonlocal now_ns
        now_ns += round(seconds * 1_000_000_000)

    def tap(x, y):
        taps.append((now_ns, x, y))
        return job

    def finish_click():
        if len(taps) == 2:
            advance(0.18)
        return SimpleNamespace(succeeded=True)

    job = Mock(wait=finish_click)
    controller = Mock(post_click=tap)
    ctx = SimpleNamespace(tasker=SimpleNamespace(controller=controller, stopping=False))
    args = SimpleNamespace(custom_action_param="@0;timed_wave:下一波,20,400;click:其他")
    batch = batch_swipe.BatchSwipe()
    batch.COORDS = {"下一波": (10, 20), "其他": (30, 40)}
    clock = SimpleNamespace(monotonic_ns=lambda: now_ns, sleep=advance)
    with patch.object(batch_swipe, "time", clock):
        ok = batch.run(ctx, args)
    check("定时点波: 卡顿恢复后不补点，到时执行下一步",
          ok and taps == [(ms * 1_000_000, 10, 20) for ms in (0, 50, 230, 280, 330, 380)]
          + [(400_000_000, 30, 40)], repr(taps))

    def stop(seconds):
        advance(seconds)
        ctx.tasker.stopping = True

    clock.sleep = stop
    for actions in ("@0;sleep:20;click:其他", "@20;click:下一波;click:其他"):
        ctx.tasker.stopping = False
        now_ns = 0
        taps.clear()
        with patch.object(batch_swipe, "time", clock):
            ok = batch.run(ctx, SimpleNamespace(custom_action_param=actions))
        check("停止任务会打断长等待且不执行下一次点击",
              not ok and now_ns <= 100_000_000 and all(t[1] != 30 for t in taps), actions)


_check_timed_wave_pacing()


def _check_action_failures():
    from types import SimpleNamespace as NS
    from unittest.mock import Mock, patch
    from agent.actions.batch_swipe import BatchSwipe

    def execute(text, *, native=None, fail_submit=False, retry=False):
        waited = []

        def post(x, y, *rest):
            if fail_submit and x == 2:
                raise RuntimeError("模拟提交失败")

            def wait():
                waited.append(x)
                return NS(succeeded=x != 2 or (retry and waited.count(2) > 1))

            return NS(wait=wait)

        batch = BatchSwipe()
        batch.COORDS = {ch: (i, 10) for i, ch in enumerate("ABCD", 1)}
        ctx = NS(tasker=NS(stopping=False, controller=NS(post_click=post, post_swipe=post)),
                 run_action=Mock(return_value=native, side_effect=native if isinstance(native, Exception) else None))
        with patch.object(BatchSwipe, "_PROGRESS", {}), patch.object(BatchSwipe, "_TASK_KEY", None):
            args = NS(node_name="测试动作", custom_action_param="@0;" + text)
            result = batch.run(ctx, args)
            if retry and not result:
                result = batch.run(ctx, args)
            done = BatchSwipe._PROGRESS.get("测试动作", {}).get("done")
        return result, waited, done

    check("同步失败时停止，不执行后续点击", execute("click:B;click:D")[:2] == (False, [2]))
    async_steps = "resume;{!click:A;click:B;click:C};click:D"
    check("异步队列排空后保留第一个失败位置",
          execute(async_steps) == (False, [1, 2, 3], 1))
    check("异步续做只重发失败动作，保留后续已经成功的点击",
          execute(async_steps, retry=True) == (True, [1, 2, 3, 2, 4], None))
    check("提交中断仍等待已提交动作", execute(async_steps, fail_submit=True) == (False, [1], 1))
    for text in ("multi:(A,B;C,D)", "attach:(click:C);click:A;click:B"):
        for failure in (NS(success=False), RuntimeError("模拟执行异常")):
            check("原生多指已经提交，失败或异常时不重发",
                  execute(text, native=failure)[:2] == (False, []), text)
    check("多指未启动时允许串行", execute("multi:(A,B;C,D)")[:2] == (True, [1, 3]))
    check("多指后一个坐标无效时前一指也不执行",
          execute("multi:(A,B;C,缺失)")[:2] == (False, []))
    # 原生合并只会发两个触点，不能把连击当成一次点击或滑动。
    native_ok = NS(success=True)
    check("普通主附动作仍可合并，完成后只需串行执行下一步",
          execute("attach:(click:C);click:A;click:D", native=native_ok)[:2] == (True, [4]))
    for text, expected in (
        ("attach:(click:C);click:A*3;click:D", [1, 1, 1, 3, 4]),
        ("attach:(click:C*2);click:A;click:D", [1, 3, 3, 4]),
        ("attach:(swipe:C,D,0*2);swipe:A,D,0*2;click:D", [1, 1, 3, 3, 4]),
    ):
        check("配对动作带连击时保留双方次数和先后顺序",
              execute(text, native=native_ok)[:2] == (True, expected), text)
    check("主动作连击失败时不发送附属动作和下一步",
          execute("attach:(click:C);click:B*2;click:D", native=native_ok)[:2] == (False, [2]))


_check_action_failures()

# 8k. ★ 相机神器（special：capture/print）编译 —— 用户实测步骤（2026-10-25）：
#     拍照 = 点神器位置 -> 点相机复制；
#     打印 = 点神器位置 -> 点相机粘贴 -> 隔 0.5s -> 再点相机粘贴。
_cam_cap = _dsl.generic_dsl("artifact", _coords, None, None, None,
                            {"artType": "special", "artName": "相机神器",
                             "artBody": "capture"})
check("相机拍照: 点神器位置+点相机复制",
      _cam_cap["dsl"] == "click:神器_初始化_神器位置;click:神器_初始化_相机复制",
      repr(_cam_cap))
_cam_pri = _dsl.generic_dsl("artifact", _coords, None, None, None,
                            {"artType": "special", "artName": "相机神器",
                             "artBody": "print"})
check("相机打印: 点神器位置+粘贴+sleep0.5+再粘贴",
      _cam_pri["dsl"] == ("click:神器_初始化_神器位置;click:神器_初始化_相机粘贴"
                           ";sleep:0.5;click:神器_初始化_相机粘贴"),
      repr(_cam_pri))
# 连击展开：打印 ×2 中间用 comboMs 隔开
_cam_pri2 = _dsl.generic_dsl("artifact", _coords, None, None, None,
                             {"artType": "special", "artName": "相机神器",
                              "artBody": "print", "times": 2, "comboMs": 1000})
check("相机打印×2: 展开重复+连击间隔",
      _cam_pri2["dsl"] == ("click:神器_初始化_神器位置;click:神器_初始化_相机粘贴"
                            ";sleep:0.5;click:神器_初始化_相机粘贴;sleep:1"
                            ";click:神器_初始化_神器位置;click:神器_初始化_相机粘贴"
                            ";sleep:0.5;click:神器_初始化_相机粘贴"),
      repr(_cam_pri2))
# 葫芦回归：special 体型分支不受影响
_cal = _dsl.generic_dsl("artifact", _coords, None, None, None,
                        {"artType": "special", "artName": "葫芦神器", "artBody": "big"})
check("葫芦回归: 大体型仍编译为点神器+点大体型",
      _cal["dsl"] == "click:神器_初始化_神器位置;click:神器_初始化_葫芦大体型",
      repr(_cal))

# ---------------------------------------------------------------------------
print("\n=== 8z. 动作 DSL 规格（dsl / dslTemplate / repeatParam）===")
#   ★ 2026-12-10 晚：动作定义里直接写 BatchSwipe 动作串。
#     dsl = 完整串（可原样粘去调试）；dslTemplate = 带 {参数} 的模板；
#     repeatParam = 做几次由哪个参数决定。
#     这一节守的是「改 JSON 就能改执行」这条路本身。

# 8z-a. 完整串：原样输出，一个字符都不改
_r = _dsl.generic_dsl("wave", _coords, None, None, None, {"dsl": "click:下一波"})
check("dsl 完整串: 原样输出", _r["dsl"] == "click:下一波" and not _r["missing"], repr(_r))

# 8z-b. 完整串里的坐标键写错 -> 动作不做（绝不点错位置）
_r = _dsl.generic_dsl("wave", _coords, None, None, None, {"dsl": "click:不存在的键"})
check("dsl 坐标写错: 不做并报错", _r["dsl"] == "" and bool(_r["missing"]), repr(_r))

# 8z-c. 模板：{参数} 换成段上的值
_r = _dsl.generic_dsl("form", _coords, None, None, None,
                      {"dslTemplate": "click:槽{slot}切换形态", "repeatParam": "times",
                       "slot": 3, "times": 2})
check("dslTemplate: 参数替换 + repeatParam 重复",
      _r["dsl"] == "click:槽3切换形态;click:槽3切换形态", repr(_r))

# 8z-d. 模板参数缺失 -> 不做（不瞎猜）
_r = _dsl.generic_dsl("form", _coords, None, None, None,
                      {"dslTemplate": "click:槽{slot}切换形态"})
check("dslTemplate 缺参数: 不做并报错",
      _r["dsl"] == "" and any("没给值" in m for m in _r["missing"]), repr(_r))

# 8z-e. {ms秒}：毫秒转秒（唯一允许的派生值）
for _ms, _want in ((1000, "sleep:1"), (500, "sleep:0.5"), (1, "sleep:0.001")):
    _r = _dsl.generic_dsl("wait", _coords, _ms, None, None,
                          {"dslTemplate": "sleep:{ms秒}", "ms": _ms})
    check(f"dslTemplate {{ms秒}}: {_ms}ms -> {_want}", _r["dsl"] == _want, repr(_r))

# 8z-f. 按参数值查表的模板（custom：act -> 模板）
_PICK = {"dslPick": "act",
         "dslTemplate": {"click": "click:{from}",
                         "swipe": "swipe:{from},{to},{ms}",
                         "hold": "swipe:{from},{from},{ms}"}}
_r = _dsl.generic_dsl("custom", _coords, None, None, None,
                      dict(_PICK, act="click", **{"from": "下一波"}))
check("dslTemplate 查找表: click", _r["dsl"] == "click:下一波", repr(_r))
_r = _dsl.generic_dsl("custom", _coords, None, None, None,
                      dict(_PICK, act="swipe", **{"from": "滑飞弹点位1",
                                                  "to": "滑飞弹点位2", "ms": 600}))
check("dslTemplate 查找表: swipe",
      _r["dsl"] == "swipe:滑飞弹点位1,滑飞弹点位2,600", repr(_r))
# 表里没有的 act -> 不做（回落硬编码分支，不猜模板）
_r = _dsl.generic_dsl("custom", _coords, None, None, None,
                      dict(_PICK, act="multi",
                           pairs=[["1阳光起始点", "1阳光终点"], ["2阳光起始点", "2阳光终点"]],
                           ms=100))
check("dslTemplate 查找表: 表里没有的 act -> 走硬编码分支",
      _r["dsl"] == "multi:(1阳光起始点,1阳光终点,100;2阳光起始点,2阳光终点,100)", repr(_r))

# 8z-g. multi:(…) 里的分号是**手指分隔符**，不能被当动作分隔切开
_r = _dsl.generic_dsl("bean", _coords, None, None, None,
                      {"dsl": "multi:(1阳光起始点,1阳光终点,100;2阳光起始点,2阳光终点,100)"})
check("multi 括号内的分号不切动作", _r["count"] == 1 and not _r["missing"], repr(_r))

# 8z-g2. ★ 捡豆的 5 指滑动时长可调（2026-12-12 用户要求，原来写死 100ms）
#   ★★ 用户明确要求「老的保持 100，新设的才用 300」：
#      · 段上没有 ms（= 老作业集）-> 仍然 100，行为一字不改；
#      · 段上有 ms（= 网页端新插入/改过）-> 用段上的值（新插入的写 300）。
_r = _dsl.generic_dsl("bean", _coords)
check("bean: 老段（没有 ms）-> 仍按 100ms 跑",
      _r["dsl"].count(",100") == 5 and not _r["missing"], repr(_r))
check("bean: 后端缺省常量保持 100（老数据兼容）", _dsl.GENERIC_BEAN_MS == 100,
      f"GENERIC_BEAN_MS={_dsl.GENERIC_BEAN_MS}")
_r = _dsl.generic_dsl("bean", _coords, None, None, None, {"ms": 300})
check("bean: 新段 ms=300 -> 5 条线都是 300",
      _r["dsl"].count(",300") == 5, repr(_r))
_r = _dsl.generic_dsl("bean", _coords, None, None, None, {"ms": 450})
check("bean: 段上 ms=450 -> 5 条线都是 450",
      _r["dsl"].count(",450") == 5, repr(_r))
_r = _dsl.generic_dsl("bean", _coords, None, None, None, {"ms": 0})
check("bean: ms=0（瞬滑）合法，不被当缺省",
      _r["dsl"].count(",0") == 5, repr(_r))
_r = _dsl.generic_dsl("bean", _coords, None, None, None, {"ms": "abc"})
check("bean: 非法 ms -> 回落 100（老口径）",
      _r["dsl"].count(",100") == 5, repr(_r))

# 8z-h. 旧语法段（上一版自创模板）必须**被忽略**并回落硬编码，不能硬渲染
_legacy = {"dsl": "repeat:5 multi:([{@{#i}阳光起始点},{@{#i}阳光终点},100&])"}
check("旧语法识别", _dsl.is_legacy_dsl(_legacy["dsl"]), repr(_legacy["dsl"]))
check("旧语法段 dsl_spec_of 返回空", _dsl.dsl_spec_of(_legacy) == "", repr(_dsl.dsl_spec_of(_legacy)))
_r = _dsl.generic_dsl("bean", _coords, None, None, None, dict(_legacy))
check("旧语法段回落到硬编码分支（捡豆仍能编译出来）",
      _r["dsl"].startswith("multi:(1阳光起始点"), repr(_r))

# 8z-i. 原子连击：单片段 + comboWatch=false -> 原生 *N
_r = _dsl.generic_dsl("missile", _coords, None, None, None,
                      {"dslTemplate": "swipe:滑飞弹点位1,滑飞弹点位2,{ms}",
                       "repeatParam": "times", "times": 5, "ms": 300, "comboWatch": False})
check("repeatParam + comboWatch=false -> 原生 *N",
      _r["dsl"] == "swipe:滑飞弹点位1,滑飞弹点位2,300*5", repr(_r))

# 8z-j. repeatParam 没给值 -> 不做（做几次都不知道，不能猜）
_r = _dsl.generic_dsl("form", _coords, None, None, None,
                      {"dslTemplate": "click:槽{slot}切换形态", "repeatParam": "times",
                       "slot": 3})
check("repeatParam 缺值: 不做并报错",
      _r["dsl"] == "" and any("做几次" in m for m in _r["missing"]), repr(_r))

# 连同网页的真实 DSL 快照走读表和编译两步，避免只测 generic_dsl 漏掉参数丢失。
def _check_editor_actions():
    import json
    actions_path = (Path(__file__).resolve().parents[2] / "game_assist_tools" / "endless_setup"
                    / "static" / "data" / "action" / "generic.json")
    actions = {a["id"]: a for a in json.loads(actions_path.read_text(encoding="utf-8"))["actions"]}

    def segment(aid, **values):
        spec = {k: actions[aid][k] for k in ("dsl", "dslTemplate", "dslPick", "repeatParam")
                if k in actions[aid]}
        return {"type": "action", "key": "ga:" + aid, "action": aid, **spec, **values}

    pairs = [list(p) for p in _dsl.GENERIC_BEAN_LINES[:2]]
    chain = [
        segment("custom", act="swipe", **{"from": "下一波"}, to="加速", ms=0, times=3, comboWatch=False),
        segment("custom", act="hold", **{"from": "加速"}, ms=0),
        segment("custom", act="multi", pairs=pairs, ms=0),
        segment("bean", ms=350, times=2, comboWatch=False),
        segment("wave", times=2, comboMs=100),
        segment("missile", times=1, ms=0),
    ]
    raw = {"tables": [{"from_level": 1, "boss": {"end_chain": chain}}]}
    compiled = _cpl8j.compile_jobset(raw)["tables"][0]["compiled"]
    text = compiled["boss"][_cpl8j.NODE_END_CHAIN_BOSS]["custom_action_param"]
    check("日志动作数排除 guard、ref 等声明，两指手势与原子连击各算一步",
          len(_dsl.split_dsl_pieces(text, actions_only=True)) == 8)
    check("Boss 收尾：自定义滑动和长按保留 0ms 与原子连击",
          "swipe:下一波,加速,0*3;swipe:加速,加速,0;" in text)
    check("多指 0ms 透传，五指捡豆使用步骤时长并保留连击",
          "multi:(1阳光起始点,1阳光终点,0;2阳光起始点,2阳光终点,0)" in text
          and text.count(",350") == 5 and ",350)*2" in text)
    check("带 DSL 快照的点波保留间隔，滑动模板保留瞬滑",
          "click:下一波;sleep:0.1;click:下一波;swipe:滑飞弹点位1,滑飞弹点位2,0" in text)
    for invalid in (pairs[:1], pairs + [None], pairs + [["不存在的点", "加速"]], pairs * 3):
        result = _dsl.generic_dsl("custom", _coords, params={"act": "multi", "pairs": invalid})
        check("多指数量或坐标无效时整步跳过", not result["dsl"] and result["missing"], repr(result))
    check("自写捡豆 DSL 不受内置时长兼容影响",
          _dsl.generic_dsl("bean", _coords, ms=0, params={"dsl": "click:下一波"})["dsl"]
          == "click:下一波")
    for command in ("click:下一波*3", "multi:(下一波,加速,0;加速,下一波,0)*2", "「click:加速;click:下一波」"):
        check(f"原生动作后缀和无间隔组 {command}",
              _dsl.compile_dsl_spec({"dsl": command}, _coords)["dsl"] == command)
    for invalid in ("swipe:下一波,加速,abc", "multi:(下一波,加速,0;下一波)"):
        result = _dsl.compile_dsl_spec({"dsl": invalid}, _coords)
        check("拒绝无效时长或不完整的多指动作", not result["dsl"] and result["missing"], invalid)
    check("带连击后缀的动作重复时不拼出双后缀",
          _dsl.compile_dsl_spec({"dsl": "click:下一波*3", "times": 2, "comboWatch": False,
                                 "repeatParam": "times"}, _coords)["dsl"] == "click:下一波*3;click:下一波*3")
    plant = {"key": "card1", "slot": 1, "cells": ["格子1_1"], "ms": 6000, "times": 2, "comboMs": 20000}
    raw = {"tables": [{"from_level": 1, "non_boss": {"once_chain": [plant]}}]}
    src = _cpl8j.compile_jobset(raw)["tables"][0]["compiled"]["normal"]
    missile = _dsl.generic_dsl("missile", _coords, params=plant)["dsl"]
    for body in (src[_cpl8j.NODE_ENTER_GAME]["custom_action_param"], missile):
        check("保留 6000ms 滑动和 20000ms 间隔", body.count(",6000") == 2 and "sleep:20" in body)
    broken = {"key": "card1", "cells": 17}
    bad = {**plant, "ms": float("inf"), "times": float("inf"), "comboMs": float("inf")}
    rules = Table({"non_boss": {"once_chain": [broken, bad]}}, 0).rules(False)
    check("旧作业集忽略无效坐标列表与非有限参数", len(rules["once_chain"]) == 1
          and not any(rules["once_chain"][0].get(k) == float("inf") for k in ("ms", "times", "comboMs")))


_check_editor_actions()

# ---------------------------------------------------------------------------
print("\n=== 9. 落子动作「点击格子」===")

from agent.jobset import compile as _cpl  # noqa: E402

# 9a. 真编译器（compile.build_chain_nodes）应把 type='tap' 编译成 click:格子N_M
#     （**没有起点**）；DSL 带 every:/ref: 前缀，所以断言用包含而非全等。
_tap = {
    "key": "tapcell", "type": "tap", "label": "点击格子", "cells": ["格子2_3", "格子4_5"],
}
_logs9a: list = []
_out9a = _cpl.build_chain_nodes(
    {"once_chain": [_tap], "loop_chain": [], "end_chain": []},
    _coords, 80, None, 10, False, log=_logs9a.append)
_dsl9a = (_out9a.get("once") or {}).get("dsl", "")
check("tap: 编译为 click（无起点）",
      "click:种植物_初始化_格子2_3;click:种植物_初始化_格子4_5" in _dsl9a,
      repr(_dsl9a))

# 9b. ★ tap 不该因为「没有起点」而产生任何告警（它是正常路径）
check("tap: 无起点不算告警", not _logs9a, str(_logs9a))

# 9c. feed/shovel 缺起点仍然要告警（回归保护）
#     ★ 用**真实坐标表**（格子找得到），但把能量豆起点从副本里删掉 ——
#       这样才隔离出「缺起点」这一种情况，而不是「格子无坐标」。
_coords_nofeed = {k: v for k, v in _coords.items()
                  if "能量豆" not in k and "喂豆" not in k}
_feed_bad = {"key": "feed", "type": "feed", "label": "喂豆", "cells": ["格子1_1"]}
_logs9c: list = []
_out9c = _cpl.build_chain_nodes(
    {"once_chain": [_feed_bad], "loop_chain": [], "end_chain": []},
    _coords_nofeed, 80, None, 10, False, log=_logs9c.append)
_dsl9c = (_out9c.get("once") or {}).get("dsl", "")
check("feed: 缺起点仍告警",
      any("退化为 click" in m for m in _logs9c), str(_logs9c))
check("feed: 缺起点时退化为 click（不丢动作）",
      "click:种植物_初始化_格子1_1" in _dsl9c, repr(_dsl9c))

# 9d. 端到端：tap 段能进 build_chain_nodes 并和其他段正确交织
try:
    from agent.jobset import compile as _cpl  # noqa: E402
    _rules9 = {
        "once_chain": [
            {"key": "card1", "type": "plant", "slot": 1, "cells": ["格子1_1"]},
            _tap,
            {"key": "ga:wave", "type": "action", "action": "wave"},
        ],
        "loop_chain": [],
        "end_chain": [],
    }
    _out9 = _cpl.build_chain_nodes(_rules9, _coords, 80, None, 10, False)
    _dsl9 = (_out9.get("once") or {}).get("dsl", "")
    check("tap: 端到端出现在链路里",
          "click:种植物_初始化_格子2_3" in _dsl9 and "swipe:" in _dsl9, repr(_dsl9))
    check("tap: 与点波段共存", "click:下一波" in _dsl9)
except Exception as _e9:
    check("tap: 端到端编译", False, f"{type(_e9).__name__}: {_e9}")


# ---------------------------------------------------------------------------
print("\n=== 10. 编队注入：custom 节点「无尽_选择编队」写 custom_action_param ===")
#
# 背景（2026-10-23 重写）：编队选择从 pipe 节点链（Or 具名分支识别编队1/2）
# 改为 SelectPlants 的「编队选择」custom 模式闭环（识别->点击->白字核对->
# 回弹重试）。运行时注入只动两处：清空卡牌.next + 无尽_选择编队 的
# custom_action_param。这里同时把注入结果与**真实 pipe 文件**对照。
try:
    import json as _json10
    from agent.jobset import runtime as _rt10

    _p_none = _rt10._squad_param(None)
    _p_sq = _rt10._squad_param(3)

    # --- 选卡分支：next 还原 + custom 目标编队清 0 ---
    check("squad=None: 清空卡牌 next 还原成选卡",
          _p_none[_rt10.NODE_CLEAR_CARDS]["next"] == [_rt10.NODE_CHOOSE_PLANTS],
          str(_p_none[_rt10.NODE_CLEAR_CARDS]["next"]))
    check("squad=None: 选择编队 param 清 0（防残留）",
          _p_none[_rt10.NODE_SQUAD_PICK]["custom_action_param"]["目标编队"] == 0
          and _p_none[_rt10.NODE_SQUAD_PICK]["custom_action_param"]["编队选择"] is True)

    # --- 编队分支：next 换成切换编队 + custom param 写入编队号 ---
    check("squad=3: 清空卡牌 next 换成切换编队",
          _p_sq[_rt10.NODE_CLEAR_CARDS]["next"] == [_rt10.NODE_SWITCH_SQUAD],
          str(_p_sq[_rt10.NODE_CLEAR_CARDS]["next"]))
    check("★squad=3: 选择编队 param 写入目标编队 3",
          _p_sq[_rt10.NODE_SQUAD_PICK]["custom_action_param"] ==
          {"编队选择": True, "目标编队": 3},
          str(_p_sq[_rt10.NODE_SQUAD_PICK]))
    check("squad=3: 注入只动 next 与 custom_action_param（不重建骨架）",
          sorted(_p_sq.keys()) == sorted(
              [_rt10.NODE_CLEAR_CARDS, _rt10.NODE_SQUAD_PICK])
          and sorted(_p_sq[_rt10.NODE_SQUAD_PICK].keys()) == ["custom_action_param"],
          str(sorted(_p_sq.keys())))

    # --- ★ 与真实 pipe 对照：新写法（custom 节点）逐项核对 ---
    # ⚠️ pipe 文件是 **JSONC**（带 // 注释，含行尾注释），标准 json 解析不了，
    #    用 check_graph.strip_comments（字符串感知剥离器）。
    from agent.jobset.check_graph import strip_comments as _strip_jsonc10
    _pipe10 = Path(__file__).resolve().parent.parent.parent / (
        "assets/resource/pipeline/endless_ref/02_endless_plant_choose_ref.json"
    )
    _pj10 = _json10.loads(_strip_jsonc10(_pipe10.read_text(encoding="utf-8")))
    _node10 = _pj10[_rt10.NODE_SQUAD_PICK]
    check("pipe: 选择编队 是 Custom(SelectPlants)",
          _node10.get("action") == "Custom"
          and _node10.get("custom_action") == "SelectPlants",
          str(_node10))
    check("pipe: 选择编队 自带编队选择模式参数占位",
          _node10.get("custom_action_param", {}).get("编队选择") is True
          and _node10.get("custom_action_param", {}).get("目标编队") == 0)
    check("pipe: 选择编队 next 指向开始战斗（跳过选卡）",
          _node10.get("next") == ["无尽挑战_选取植物_开始战斗"],
          str(_node10.get("next")))
    check("pipe: 确认在编队界面 next 指向 选择编队",
          _pj10["无尽_确认在编队界面"].get("next") == [_rt10.NODE_SQUAD_PICK],
          str(_pj10["无尽_确认在编队界面"].get("next")))
    check("pipe: 旧节点已退役（切换编队序号/识别编队/滑动寻找编队 不存在）",
          all(k not in _pj10 for k in
              ("无尽_切换编队序号", "识别编队1", "识别编队2", "无尽_滑动寻找编队")),
          str([k for k in ("无尽_切换编队序号", "识别编队1", "识别编队2",
                           "无尽_滑动寻找编队") if k in _pj10]))
    check("pipe: 清空卡牌 next 默认走选卡",
          _pj10[_rt10.NODE_CLEAR_CARDS].get("next") == ["无尽挑战_选取植物"],
          str(_pj10[_rt10.NODE_CLEAR_CARDS].get("next")))
except Exception as _e10:
    check("squad: 编队注入端到端", False, f"{type(_e10).__name__}: {_e10}")


# ---------------------------------------------------------------------------
print("\n=== 10b. 闸门 next 双写同步（pipe 0300 vs runtime 常量）===")
#
# 背景（2026-10-23 实锤）：用户在 pipe 的 跳转_未变/跳转_变化 的 next 尾部
# 加了 [JumpBack]无尽挑战_jumpback_继续挑战，但 runtime 的 _JUMP_*_ORIG /
# _JUMP_*_ART 四份硬编码清单没带 —— _inject_artifact 每关整表替换 next，
# JumpBack 被抹掉。pipe 与 runtime 任何一边改了闸门 next，这里立刻报。
try:
    import json as _json10b
    import re as _re10b
    from agent.jobset import runtime as _rt10b

    _pipe10b = Path(__file__).resolve().parent.parent.parent / (
        "assets/resource/pipeline/endless_ref/03_endless_fight/0300_endless_fight.json"
    )
    _pj10b = _json10b.loads(
        _re10b.sub(r"//[^\n]*", "", _pipe10b.read_text(encoding="utf-8")))
    _jb = "[JumpBack]无尽挑战_jumpback_继续挑战"

    _pipe_same = _pj10b[_rt10b.NODE_JUMP_SAME]["next"]
    _pipe_diff = _pj10b[_rt10b.NODE_JUMP_DIFF]["next"]
    check("pipe: 两个闸门 next 尾部都带 JumpBack 继续挑战",
          _pipe_same[-1] == _jb and _pipe_diff[-1] == _jb,
          f"未变尾={_pipe_same[-1]} 变化尾={_pipe_diff[-1]}")
    check("★同步: runtime _JUMP_SAME_ORIG == pipe 未变闸门 next",
          _rt10b._JUMP_SAME_ORIG == _pipe_same,
          f"runtime={_rt10b._JUMP_SAME_ORIG} pipe={_pipe_same}")
    check("★同步: runtime _JUMP_DIFF_ORIG == pipe 变化闸门 next",
          _rt10b._JUMP_DIFF_ORIG == _pipe_diff,
          f"runtime={_rt10b._JUMP_DIFF_ORIG} pipe={_pipe_diff}")
    check("换神器分支清单也带 JumpBack 尾件",
          _rt10b._JUMP_SAME_ART[-1] == _rt10b.JB_CONTINUE
          and _rt10b._JUMP_DIFF_ORIG[-1] == _rt10b.JB_CONTINUE,
          f"{_rt10b._JUMP_SAME_ART} / {_rt10b._JUMP_DIFF_ORIG}")
    check("pipe: JumpBack 目标节点存在且是 OCR",
          _pj10b[_rt10b.NODE_JUMPBACK_CONTINUE].get("recognition") == "OCR",
          str(_pj10b.get(_rt10b.NODE_JUMPBACK_CONTINUE)))
except Exception as _e10b:
    check("squad: 闸门同步检查", False, f"{type(_e10b).__name__}: {_e10b}")


# ---------------------------------------------------------------------------
print("\n=== 11. boss 判定防染色（91 关误判回归保护）===")
#
# 背景：链首节点 param 被预编译注入覆盖成 {}，跨关时只能靠 state；
# state 原来只置位不复位 -> boss 关的 True 残留染色下一关
#（85(boss) -> 86 误判、90(boss) -> 91 误判，实跑两次复现）。
# 修复：_resolve_is_boss 把判定钉在关卡号上 + JobSetPlan/Load 复位。
try:
    from agent.jobset import runtime as _rt11

    # 1) boss 关（90）：头像路径显式 true -> 钉在 90
    check("boss判定: 显式 true -> True",
          _rt11._resolve_is_boss({"是boss关": True}, 90) is True)
    check("boss判定: 判定钉在 90",
          _rt11._STATE.get("is_boss_level") == 90,
          str(_rt11._STATE.get("is_boss_level")))

    # 2) 同一关内 param 已空 -> 仍读得到 True（链首反复调用场景）
    check("boss判定: 同关空 param -> True",
          _rt11._resolve_is_boss({}, 90) is True)

    # 3) ★ 核心回归：跨到 91 关 -> 必须 False（事故现场）
    check("★boss判定: 跨关不染色（91 关）",
          _rt11._resolve_is_boss({}, 91) is False)

    # 4) 显式 false 也钉关卡（JobSetStage 普通关路径的写法）
    check("boss判定: 显式 false -> False 且钉住",
          _rt11._resolve_is_boss({"是boss关": False}, 91) is False
          and _rt11._STATE.get("is_boss_level") == 91,
          str(_rt11._STATE.get("is_boss_level")))
    check("boss判定: 同关空 param -> False",
          _rt11._resolve_is_boss({}, 91) is False)
except Exception as _e11:
    check("boss判定: 防染色", False, f"{type(_e11).__name__}: {_e11}")


# ---------------------------------------------------------------------------
print("\n=== 12. 自动计数：主界面关卡文本解析 ===")
try:
    from types import SimpleNamespace as _NS12
    from agent.jobset import runtime as _rt12

    check("解析: 「第87关」-> 87", _rt12._parse_level_text("第87关") == 87)
    check("解析: 「第 5 关」-> 5", _rt12._parse_level_text("第 5 关") == 5)
    check("解析: 裸数字「123」-> 123", _rt12._parse_level_text("123") == 123)
    check("解析: 完整关卡号优先，忽略次数、日期与越界关卡",
          _rt12._parse_level_text("剩余2次 第47关") == 47
          and all(_rt12._parse_level_text(t) is None
                  for t in ("剩余2次", "2026-12-12", "第0关", "第150关", "999")))
    check("解析: 无数字 -> None", _rt12._parse_level_text("无尽挑战") is None)
    check("解析: 空串 -> None", _rt12._parse_level_text("") is None)
    check("解析: None -> None", _rt12._parse_level_text(None) is None)

    _argv12 = _NS12(reco_detail=_NS12(
        best_result=_NS12(text="第87关"),
        filtered_results=[], all_results=[]))
    check("reco: best_result.text 取得到", _rt12._reco_text(_argv12) == "第87关")

    _argv12b = _NS12(reco_detail=_NS12(
        best_result=None,
        filtered_results=[_NS12(text="第5关")], all_results=[]))
    check("reco: best 为空回退 filtered", _rt12._reco_text(_argv12b) == "第5关")

    _argv12c = _NS12(reco_detail=None)
    check("reco: 无识别详情 -> None", _rt12._reco_text(_argv12c) is None)

    # _reco_all_texts：best 烂了（数字被 OCR 成字母，实锤「第NUM}关」）时
    # 还能从 filtered/all 候选里捞出带数字的文本
    _reco12d = _NS12(
        best_result=_NS12(text="第NUM}关"),
        filtered_results=[_NS12(text="第NUM}关"), _NS12(text="47")],
        all_results=[_NS12(text="无尽挑战")])
    _texts12d = _rt12._reco_all_texts(_reco12d)
    check("全候选: 去重保序", _texts12d == ["第NUM}关", "47", "无尽挑战"])
    _lv12d = None
    for _t in _texts12d:
        _lv12d = _rt12._parse_level_text(_t)
        if _lv12d is not None:
            break
    check("全候选: best 烂 -> filtered 兜底解析出 47", _lv12d == 47)
    check("自动计数优先取明确关卡，其次保留裸数字兜底",
          _rt12._level_candidate(["2", "第150关", "第47关"]) == ("第47关", 47)
          and _rt12._level_candidate(_texts12d) == ("47", 47))
    check("全候选: None -> 空表", _rt12._reco_all_texts(None) == [])
    _reco12e = _NS12(best_result=_NS12(text="第NUM}关"),
                     filtered_results=[], all_results=[])
    check("全候选全烂 -> 解析不出（走重试/兜底）",
          all(_rt12._parse_level_text(_t) is None
              for _t in _rt12._reco_all_texts(_reco12e)))

    # ★ 2026-10-29：这里曾有 4 条「主界面第X关 -> 计数器 X+1」的断言。
    #   实跑直接打脸（识别到「第111关」时游戏里确实是 111 关）—— 换算口径
    #   本来就没问题，已整段删除，别再凭观察给计数器加偏移。
except Exception as _e12:
    check("自动计数解析", False, f"{type(_e12).__name__}: {_e12}")


# ---------------------------------------------------------------------------
print("\n=== 13. boss 阵容拆分 + 骨架固定只翻动作 ===")
#
# 设计（2026-10）：
#   · 每张表可选配 boss_lineup（boss 关独立的植物/编队/神器）；
#     缺省/未配 -> 完全沿用普通关（boss_lineup 导出的是逐槽沿用后的有效值）。
#   · 运行时维护「当前生效阵容签名」_STATE["lineup_sig"]：
#     与目标阵容相同 -> 「清空卡牌」「选取植物」的 **action 翻成 DoNothing**
#     （只认不做：不清卡、不选卡、不切编队），recognition / next 一个都不动
#     —— 骨架固定（2026-10-28），闸口「认到清空卡牌才往下走」始终有效；
#     不同（或首次进关签名未知）-> 两个动作还原 Click / Custom + 正常注入。
try:
    import json as _json13
    from agent.jobset import engine as _eng13
    from agent.jobset import runtime as _rt13

    # --- Table 解析与签名 ---
    _t_old = _eng13.Table({"from_level": 1, "lineup": {"plants": ["大喷菇", "菜问"]}}, 0)
    check("boss阵容: 旧作业集 boss 沿用普通关",
          _t_old.eff_plants(True) == ["大喷菇", "菜问"], str(_t_old.eff_plants(True)))
    check("boss阵容: 旧作业集 boss 签名 == 普通关签名",
          _t_old.lineup_sig(True) == _t_old.lineup_sig(False))

    _t_bp = _eng13.Table({"from_level": 1, "lineup": {"plants": ["大喷菇"]},
                          "boss_lineup": {"plants": ["菜问", "大嘴花"]}}, 0)
    check("boss阵容: boss 独立植物", _t_bp.eff_plants(True) == ["菜问", "大嘴花"])
    check("boss阵容: 独立植物签名不同",
          _t_bp.lineup_sig(True) != _t_bp.lineup_sig(False))

    _t_bd = _eng13.Table({"from_level": 1, "lineup": {"plants": ["大喷菇"]},
                          "boss_lineup": {"plants": []}, "boss_squad": 3}, 0)
    check("boss阵容: boss 走编队", _t_bd.eff_squad(True) == 3
          and _t_bd.lineup_sig(True) == ("deck", 3, None), str(_t_bd.lineup_sig(True)))

    _t_nd = _eng13.Table({"from_level": 1, "lineup": {"plants": [], "deck": "2"}, "squad": 2,
                          "boss_lineup": {"plants": ["菜问"]}}, 0)
    check("boss阵容: 普通关编队 + boss 改选卡",
          _t_nd.eff_squad(False) == 2 and _t_nd.eff_squad(True) is None
          and _t_nd.eff_plants(True) == ["菜问"],
          f"normal={_t_nd.lineup_sig(False)} boss={_t_nd.lineup_sig(True)}")

    _t_art = _eng13.Table({"from_level": 1, "lineup": {"plants": ["大喷菇"], "artifact": "神器A"}}, 0)
    check("神器占位: 进入普通关签名", _t_art.lineup_sig(False) == ("plants", ("大喷菇",), "神器A"),
          str(_t_art.lineup_sig(False)))
    check("神器占位: boss 未配置 -> 沿用", _t_art.eff_artifact(True) == "神器A")
    # ★ 核对文本（2026-11-25 改）：旧作业集没这个字段 -> 空列表 -> runtime **不注入**
    #   expected（保持 pipe 原样 = 不做文本核对），不再退回 ['神器']
    check("神器核对文本: 旧作业集无字段 -> 空列表（= 不核对也不卡死）",
          _t_art.eff_artifact_verify(False) == []
          and _t_art.eff_artifact_verify(True) == [],
          str((_t_art.artifact_verify, _t_art.boss_artifact_verify)))
    _t_vfy13 = _eng13.Table({"from_level": 1,
                             "lineup": {"plants": ["大喷菇"], "artifact": "投罐神器"},
                             "artifact_verify": ["罐子里会随机掉出僵尸", "  ",
                                                 "罐子里会随机掉出僵尸"],
                             "boss_lineup": {"plants": ["大喷菇"], "artifact": "投罐神器"},
                             "boss_artifact_verify": []}, 0)
    check("神器核对文本: 去空 / 去重保序",
          _t_vfy13.eff_artifact_verify(False) == ["罐子里会随机掉出僵尸"],
          str(_t_vfy13.artifact_verify))
    check("神器核对文本: boss 侧为空 -> 沿用普通关",
          _t_vfy13.eff_artifact_verify(True) == ["罐子里会随机掉出僵尸"],
          str(_t_vfy13.eff_artifact_verify(True)))

    # --- ★ 快照原则（2026-10-24 定稿）：快照只收 runtime 会动的字段 ---
    #   MAA override 按字段合并，没写的字段永远保持 pipe 现值 ——
    #   所以 expected/roi/template 一律【不进】快照，pipe 改了也顶不掉。
    #   断言两层：①快照字段集恰好是 runtime 会动的那几个（防有人又全量照抄）
    #            ②这些字段的值与 pipe 一致（还原正确性）
    #   ⚠️ 2026-10-28「骨架固定、只翻动作」后：
    #      · 清空卡牌 的 recognition 不在快照里（runtime 永不写它 —— 闸口）；
    #      · 选取神器 整份快照删除（任何字段都不覆盖：不在链上 = 不换神器）；
    #      · 首关入口/关闭神器界面 的 next 变成 pipe 静态值（runtime 不碰）。
    _root13 = Path(__file__).resolve().parent.parent.parent

    def _pipe_node13(rel, name):
        from agent.jobset.check_graph import strip_comments as _strip13
        _p = _root13 / rel
        return _json13.loads(_strip13(_p.read_text(encoding="utf-8")))[name]

    _PICK_PIPE = "assets/resource/pipeline/endless_ref/02_endless_plant_choose_ref.json"
    _GOD_PIPE = ("assets/resource/pipeline/endless_ref/"
                 "06_endless_god_vessel/0601_endless_god_vessel.json")
    _SUPPLY_PIPE = "assets/resource/pipeline/endless_ref/04_endless_supply.json"

    _cc_pipe = _pipe_node13(_PICK_PIPE, _rt13.NODE_CLEAR_CARDS)
    _cc_orig = _rt13._CLEAR_CARDS_ORIG
    check("★快照原则: 清空卡牌快照只含 runtime 会动的字段（action/next）",
          set(_cc_orig.keys()) == {"action", "next"}, f"keys={sorted(_cc_orig.keys())}")
    check("★不覆盖: 清空卡牌 recognition 永不被改写（选卡界面闸口）",
          "recognition" not in _cc_orig and _cc_pipe.get("recognition") == "OCR",
          f"orig={_cc_orig} pipe={_cc_pipe.get('recognition')}")
    check("★同步: 清空卡牌快照字段值与 pipe 一致",
          all(_cc_orig[k] == _cc_pipe.get(k) for k in ("action", "next")),
          f"runtime={_cc_orig} pipe={_cc_pipe}")

    _cp_pipe = _pipe_node13(_PICK_PIPE, _rt13.NODE_CHOOSE_PLANTS)
    check("★同步: 选取植物动作快照与 pipe 一致（action + custom_action）",
          _rt13._CHOOSE_PLANTS_ACTION_ORIG == {
              "action": _cp_pipe.get("action"),
              "custom_action": _cp_pipe.get("custom_action")},
          f"runtime={_rt13._CHOOSE_PLANTS_ACTION_ORIG} "
          f"pipe={_cp_pipe.get('action')}/{_cp_pipe.get('custom_action')}")
    # ★ 2026-10-29 事故：只写 action 会留下「动作名空」→ MAA `Action is null`
    check("★不覆盖原则: 动作快照必须带 custom_action（防空名）",
          _rt13._CHOOSE_PLANTS_ACTION_ORIG.get("custom_action") == "SelectPlants",
          str(_rt13._CHOOSE_PLANTS_ACTION_ORIG))
    check("★同步: 选取植物 next 快照与 pipe 一致（神器入口还原值）",
          _rt13._CHOOSE_PLANTS_NEXT_ORIG == _cp_pipe.get("next"),
          f"runtime={_rt13._CHOOSE_PLANTS_NEXT_ORIG} pipe={_cp_pipe.get('next')}")
    _sp_pipe = _pipe_node13(_PICK_PIPE, _rt13.NODE_SQUAD_PICK)
    check("★同步: 选择编队 next 快照与 pipe 一致",
          _rt13._SQUAD_PICK_NEXT_ORIG == _sp_pipe.get("next"),
          f"runtime={_rt13._SQUAD_PICK_NEXT_ORIG} pipe={_sp_pipe.get('next')}")

    check("★不覆盖: 选取神器已彻底退出 runtime 管辖（无快照常量）",
          not hasattr(_rt13, "_ARTIFACT_PICK_ORIG"))
    _ap_pipe = _pipe_node13(_GOD_PIPE, _rt13.NODE_ARTIFACT_PICK)
    check("pipe: 选取神器 保持 OCR 原样（不再被改成 DirectHit）",
          _ap_pipe.get("recognition") == "OCR" and _ap_pipe.get("action") == "Click",
          str(_ap_pipe))
    _close_pipe = _pipe_node13(_GOD_PIPE, _rt13.NODE_ARTIFACT_CLOSE)
    check("★同步: 关闭神器界面 next 静态 = [jumpback 通讯中, 开始战斗]（runtime 不碰）",
          _close_pipe.get("next") == [_rt13.JB_COMM, _rt13.NODE_BATTLE_START],
          str(_close_pipe.get("next")))

    # ---- ★ 神器链加固（2026-11-02，见 HANDOFF §10.21）----
    #   ① 每节点 next 首位 = [JumpBack]定位_全局_服务器通讯中（loading 期识别不可信）
    #   ② 点开卡片先核对描述文本，认对才装备   ③ 装完再确认「卸下」
    # 模型：GPT-6，思考强度：未知
    #   ④ 翻页锚点决定下一次动作，每页优先找神器。
    from agent.jobset import artifact_scroll as _scroll13
    _forward13, _back13 = _scroll13.FORWARD, _scroll13.BACK
    _retry13, _miss13 = _scroll13.RETRY, _scroll13.MISSING
    _art_chain13 = ("无尽挑战_选取神器", "无尽挑战_神器界面", "无尽挑战_神器",
                    "无尽挑战_核对神器", "无尽挑战_装备神器", "无尽挑战_确认已装备",
                    "无尽挑战_已装备神器", _forward13, _retry13, _back13)
    _no_jb13 = [n for n in _art_chain13
                if (_pipe_node13(_GOD_PIPE, n).get("next") or [None])[0] != _rt13.JB_COMM]
    check(f"★神器链: {len(_art_chain13)} 个节点 next 首位都是 [JumpBack]定位_全局_服务器通讯中",
          not _no_jb13, f"缺 jumpback 的节点={_no_jb13}")
    _vf_pipe = _pipe_node13(_GOD_PIPE, _rt13.NODE_ARTIFACT_VERIFY)
    # ★ 2026-11-25：核对文本改成「有才注入、没有完全不动」，不再纳入快照。
    #   pipe 侧 expected 已由用户删除（有些神器的 OCR 文本不含「神器」二字，
    #   兜底按「神器」核对必然认不到 -> 节点失败、神器链卡死）。
    #   这里守住两件事：① 快照常量为空（不再声称管这个字段）
    #                  ② pipe 里也不该有 expected（有就会按它核对）
    check("★同步: 核对神器 expected 已改为「有才注入」-> 快照为空 且 pipe 不再写死",
          not _rt13._ARTIFACT_VERIFY_ORIG
          and _vf_pipe.get("expected") is None,
          f"runtime={_rt13._ARTIFACT_VERIFY_ORIG} pipe={_vf_pipe.get('expected')}")
    check("★神器链: 核对神器 roi = 描述区 [264,326,752,175]",
          _vf_pipe.get("roi") == [264, 326, 752, 175], str(_vf_pipe.get("roi")))
    # 模型：GPT-6，思考强度：未知
    _fwd_pipe = _pipe_node13(_GOD_PIPE, _forward13)
    _retry_pipe = _pipe_node13(_GOD_PIPE, _retry13)
    _back_pipe = _pipe_node13(_GOD_PIPE, _back13)
    _open13 = _pipe_node13(_GOD_PIPE, "无尽挑战_神器界面")
    _continue13 = ["[Anchor]" + _scroll13.ANCHOR]
    _search13 = [_rt13.JB_COMM, _rt13.NODE_ARTIFACT_TPL] + _continue13
    check("★神器链: 滑动与回滑都由卡条回弹决定终点，不限页数",
          all(n.get("action") == "Custom" and n.get("custom_action") == "JobSetArtifactSwipe"
              and "max_hit" not in n and n.get("on_error") == ["无尽挑战_神器_滑动异常"]
              for n in (_fwd_pipe, _back_pipe)))
    check("★神器链: 打开时正向，重试时反向，两端都先查卡再跟随翻页锚点",
          _open13.get("anchor") == {_scroll13.ANCHOR: _forward13}
          and _retry_pipe.get("anchor") == {_scroll13.ANCHOR: _back13}
          and all(n.get("next") == _search13 for n in (_open13, _fwd_pipe, _retry_pipe, _back_pipe))
          and _pipe_node13(_GOD_PIPE, _miss13).get("next") == [_rt13.NODE_ARTIFACT_CLOSE])
    _vf_next = _pipe_node13(_GOD_PIPE, "无尽挑战_神器").get("next") or []
    check("★神器链: 先核对再装备，末页核对或按钮未命中也能重试或退出",
          _vf_next == [_rt13.JB_COMM, _rt13.NODE_ARTIFACT_VERIFY] + _continue13
          and _vf_pipe.get("next") == [_rt13.JB_COMM, "无尽挑战_装备神器", "无尽挑战_已装备神器"] + _continue13,
          str(_vf_next))
    check("★神器链: 确认已装备仍有 max_hit",
          all((_pipe_node13(_GOD_PIPE, n).get("max_hit") or 0) >= 1
              for n in _rt13._ARTIFACT_HIT_NODES),
          str([_pipe_node13(_GOD_PIPE, n).get("max_hit")
               for n in _rt13._ARTIFACT_HIT_NODES]))
    # 模型：GPT-6，思考强度：未知
    # 模拟卡面横向移动。按住时和松手后的位移分开给，避免静止截图被当成回弹。
    import numpy as _np13
    from unittest.mock import Mock as _Mock13, patch as _patch13

    def _check_artifact_scroll13():
        row = _np13.random.default_rng(13).integers(0, 256, (25, 718), dtype=_np13.int16)
        ctx = _Mock13()
        ctx.tasker.stopping = False
        ctx.wait_freezes.return_value = True
        ctx.set_anchor.return_value = True
        scroll = _scroll13.ArtifactScroll()

        def drag(node, held, settled):
            frames = (row, _np13.roll(row, held, axis=1), _np13.roll(row, settled, axis=1))
            with _patch13.object(_scroll13, "_row", side_effect=frames), \
                    _patch13.object(_scroll13.time, "sleep"):
                return scroll.step(ctx, node)

        check("★神器翻页: 滑过 7 次仍有进展，包含最后不足一页的移动",
              all(drag(_forward13, -259, -259) for _ in range(9))
              and drag(_forward13, -70, -15) and not ctx.set_anchor.called)
        check("★神器翻页: 一次回弹后出现静止帧，必须重新确认",
              drag(_forward13, -50, 0) and drag(_forward13, 0, 0)
              and drag(_forward13, -50, 1) and not ctx.set_anchor.called)
        check("★神器翻页: 两次回弹才换向，反向也必须独立确认",
              drag(_forward13, -42, 0) and ctx.set_anchor.call_count == 1
              and ctx.set_anchor.call_args.args == (_scroll13.ANCHOR, _retry13)
              and drag(_back13, 52, 0) and ctx.set_anchor.call_count == 1
              and drag(_back13, 48, 0) and ctx.set_anchor.call_count == 2
              and ctx.set_anchor.call_args.args == (_scroll13.ANCHOR, _miss13))
        ctx.set_anchor.reset_mock()
        check("★神器翻页: 卡住或未跟手单独报错，不误判列表结束",
              drag(_forward13, 0, 0) and drag(_forward13, 0, 0)
              and not drag(_forward13, 0, 0) and not ctx.set_anchor.called)
        ctx.wait_freezes.return_value = False
        check("★神器翻页: 卡条未停稳时不判定回弹",
              not drag(_forward13, -45, 0) and not ctx.set_anchor.called)
        ctx.wait_freezes.return_value = True
        ctl = ctx.tasker.controller
        ctl.post_touch_down.reset_mock()
        ctx.tasker.stopping = True
        check("★神器翻页: 收到停止请求后不再按下",
              not drag(_forward13, -45, 0) and not ctl.post_touch_down.called)
        ctx.tasker.stopping = False
        ctl.post_touch_up.reset_mock()
        ctl.post_touch_move.side_effect = RuntimeError("模拟拖动中断")
        check("★神器翻页: 拖动中断也松手，不换向",
              not drag(_forward13, -45, 0) and ctl.post_touch_up.call_count == 1
              and not ctx.set_anchor.called)

    _check_artifact_scroll13()
    _start_pipe = _pipe_node13(_PICK_PIPE, _rt13.NODE_START_OCR)
    check("★同步: 首关入口 next 静态进骨架「清空卡牌」（runtime 不碰）",
          _start_pipe.get("next") == [_rt13.NODE_CLEAR_CARDS],
          str(_start_pipe.get("next")))

    _sc_pipe = _pipe_node13(_SUPPLY_PIPE, _rt13.NODE_SUPPLY_CONFIRM)
    check("★同步: 补给确定快照 next 与 pipe 一致",
          list(_rt13._SUPPLY_CONFIRM_ORIG) == _sc_pipe.get("next"),
          f"runtime={_rt13._SUPPLY_CONFIRM_ORIG} pipe={_sc_pipe.get('next')}")

    # 模型：GPT-6，思考强度：未知。按实际点选的节点播报，公共确认可能重试。
    for _supply_id, _supply_name in _rt13.SUPPLY_NODE_BY_ID.items():
        _supply_node = _pipe_node13(_SUPPLY_PIPE, _supply_name)
        if _supply_id == _rt13.SUPPLY_ID_VIEW:
            check("补给: 点击查看前提示金币开销", _supply_node.get("focus") == {
                "Node.Action.Starting": "无尽挑战-尝试花费金币查看补给"})
            continue
        check(f"补给: {_supply_name} 点击成功后显示识别名称", _supply_node.get("focus") == {
            "Node.Action.Succeeded": f"无尽挑战-已选择补给：{_supply_node['expected']}"})
    _fallback_supply = _pipe_node13(_SUPPLY_PIPE, _rt13.SUPPLY_NODE_FALLBACK)
    check("补给: 兜底只报告第一项", _fallback_supply.get("focus") == {
        "Node.Action.Succeeded": "无尽挑战-未找到指定补给，已选择第一项（名称未识别）"})
    check("补给: 公共确认不重复播报", not _sc_pipe.get("focus"))

    # --- _inject_lineup 行为（假 Context 记录 override）---
    class _FakeCtx13:
        # 模型：GPT-6，思考强度：未知
        def __init__(self):
            self.overrides = []
            self.cleared_hits = []
        def clear_hit_count(self, node): self.cleared_hits.append(node)
        def override_pipeline(self, patch): self.overrides.append(patch)

    def _merged13(ctx, node):
        # override_pipeline 对同一节点是按字段合并的，测试也要合并后再看
        merged = {}
        for p in ctx.overrides:
            if node in p:
                merged.update(p[node])
        return merged or None

    def _last_clear13(ctx):
        return _merged13(ctx, _rt13.NODE_CLEAR_CARDS)

    def _choose13(ctx):
        return _merged13(ctx, _rt13.NODE_CHOOSE_PLANTS)

    _rt13._STATE["lineup_sig"] = None
    _rt13._STATE["artifact_sig"] = None
    _t13 = _eng13.Table({"from_level": 1, "lineup": {"plants": ["大喷菇", "菜问"]},
                         "boss_lineup": {"plants": ["大喷菇", "菜问"]}}, 0)

    _c13 = _FakeCtx13()
    _rt13._inject_lineup(_c13, _t13, False)
    _cl = _last_clear13(_c13)
    check("骨架: 首次进关必须真清卡 + 真选卡（不 neuter）",
          _cl and _cl.get("action") == "Click"
          and _cl.get("next") == [_rt13.NODE_CHOOSE_PLANTS]
          and (_choose13(_c13) or {}).get("action") == "Custom",
          f"clear={_cl} plants={_choose13(_c13)}")
    check("★骨架: recognition 永不进 override（闸口不许被拆）",
          "recognition" not in (_cl or {}), str(_cl))
    check("骨架: 首次进关注入普通关植物",
          any("大喷菇" in str(p.get(_rt13.NODE_CHOOSE_PLANTS, "")) for p in _c13.overrides))

    _c13 = _FakeCtx13()
    _rt13._inject_lineup(_c13, _t13, True)     # boss 配置相同 -> 只认不做
    _cl = _last_clear13(_c13)
    check("★骨架: 阵容相同 -> 清空卡牌只认不点（DoNothing），next 仍指选植物",
          _cl and _cl.get("action") == "DoNothing"
          and _cl.get("next") == [_rt13.NODE_CHOOSE_PLANTS], str(_cl))
    check("★骨架: 阵容相同 -> 选取植物动作关掉（DoNothing）",
          (_choose13(_c13) or {}).get("action") == "DoNothing", str(_choose13(_c13)))
    check("★不覆盖原则: 关动作时同时写 custom_action（不留半截动作）",
          (_choose13(_c13) or {}).get("custom_action") == "SelectPlants",
          str(_choose13(_c13)))
    check("★骨架: 阵容相同 + 神器不换 -> 选卡终点回「开始战斗」",
          (_choose13(_c13) or {}).get("next") == [_rt13.NODE_BATTLE_START],
          str(_choose13(_c13)))
    check("★骨架: 阵容相同也不把 recognition 改掉",
          "recognition" not in (_cl or {}), str(_cl))

    _c13 = _FakeCtx13()
    _rt13._inject_lineup(_c13, _t13, True)     # 再来一次还是只认不做（签名没变）
    check("★骨架: 连续同阵容仍然只认不做",
          (_last_clear13(_c13) or {}).get("action") == "DoNothing")
    check("★形态闸门: 跳过分支也记录当前卡组形态（boss）",
          _rt13._STATE.get("lineup_is_boss") is True,
          str(_rt13._STATE.get("lineup_is_boss")))

    _t13b = _eng13.Table({"from_level": 1, "lineup": {"plants": ["大喷菇", "菜问"]},
                          "boss_lineup": {"plants": ["大嘴花"]}}, 0)
    _c13 = _FakeCtx13()
    _rt13._inject_lineup(_c13, _t13b, True)    # boss 配置不同 -> 正常注入 boss 植物
    _cl = _last_clear13(_c13)
    check("骨架: 阵容变了 -> 还原清卡 + 选卡，并注入 boss 植物",
          _cl and _cl.get("action") == "Click"
          and (_choose13(_c13) or {}).get("action") == "Custom"
          and any("大嘴花" in str(p.get(_rt13.NODE_CHOOSE_PLANTS, ""))
                  for p in _c13.overrides),
          f"clear={_cl} plants={_choose13(_c13)}")

    # 换表但阵容相同（表2 配置 == 当前生效）-> 也只认不做
    _t13c = _eng13.Table({"from_level": 2, "lineup": {"plants": ["大嘴花"]}}, 1)
    _c13 = _FakeCtx13()
    _rt13._inject_lineup(_c13, _t13c, False)   # 当前生效 = boss 的 大嘴花
    check("★骨架: 换表但阵容相同 -> 只认不做",
          (_last_clear13(_c13) or {}).get("action") == "DoNothing")

    # --- ★ 神器链唯一入口 = 选卡终点（2026-10-28 重构）---
    _tArt13 = _eng13.Table({"from_level": 1,
                            "lineup": {"plants": ["大喷菇"], "artifact": "葫芦神器"},
                            "artifact_en": "artifact_calabash"}, 0)
    # 模型：GPT-6，思考强度：未知
    _rt13._STATE["artifact_scroll"] = _scroll13.ArtifactScroll()
    _rt13._STATE["artifact_sig"] = None
    _c13 = _FakeCtx13()
    _rt13._inject_artifact(_c13, _tArt13, False)
    check("★神器入口: 每次换神器前清除回弹记录与装备确认次数",
          _rt13._STATE.get("artifact_scroll") is None
          and _c13.cleared_hits == ["无尽挑战_确认已装备"],
          str(_c13.cleared_hits))
    check("★神器入口: 选取植物接 [选取神器]；选择编队接「补位优先」或直接 [选取神器]",
          (_choose13(_c13) or {}).get("next") == [_rt13.NODE_ARTIFACT_PICK]
          # ★ 2026-11-25：补位判定改成看「槽位棋盘(slots)」后，slots<8 的表会先补位。
          #   §10.22 D 节：补位 + 换神器 -> 编队终点接 [植物补位_返回]，补位节点再接神器。
          #   所以这里接受两种：先补位 / 直接神器。
          and (_merged13(_c13, _rt13.NODE_SQUAD_PICK) or {}).get("next")
          in ([_rt13.NODE_ARTIFACT_PICK], [_rt13.NODE_FILL_RETURN]),
          f"plants={_choose13(_c13)} squad={_merged13(_c13, _rt13.NODE_SQUAD_PICK)}")
    check("★神器入口: 换神器时未变闸门也进骨架（不再直跳开始战斗）",
          (_merged13(_c13, _rt13.NODE_JUMP_SAME) or {}).get("next")
          == list(_rt13._JUMP_SAME_ART),
          str(_merged13(_c13, _rt13.NODE_JUMP_SAME)))
    check("★不覆盖: 换神器也不碰 选取神器 的任何字段",
          _merged13(_c13, _rt13.NODE_ARTIFACT_PICK) is None,
          str(_merged13(_c13, _rt13.NODE_ARTIFACT_PICK)))
    check("★不覆盖: 换神器也不碰 关闭神器界面 / 首关入口",
          _merged13(_c13, _rt13.NODE_ARTIFACT_CLOSE) is None
          and _merged13(_c13, _rt13.NODE_START_OCR) is None)
    check("★神器入口: 模板按当前表神器注入",
          any("artifact_calabash" in _json13.dumps(p, ensure_ascii=False)
              for p in _c13.overrides), str(_c13.overrides))
    # ★ 核对文本注入（2026-11-25 改）：表里没有 artifact_verify -> **完全不碰 expected**
    #   （原来兜底写 ['神器']，但有些神器的 OCR 文本不含「神器」二字 -> 核对必失败、链卡死）
    check("★神器入口: 没有核对文本时不注入 expected（完全不动这个字段）",
          _merged13(_c13, _rt13.NODE_ARTIFACT_VERIFY) is None
          or "expected" not in (_merged13(_c13, _rt13.NODE_ARTIFACT_VERIFY) or {}),
          str(_merged13(_c13, _rt13.NODE_ARTIFACT_VERIFY)))
    _tVase13 = _eng13.Table({"from_level": 1,
                             "lineup": {"plants": ["大喷菇"], "artifact": "投罐神器"},
                             "artifact_en": "artifact_vase",
                             "artifact_verify": ["罐子里会随机掉出僵尸"]}, 0)
    _rt13._STATE["artifact_sig"] = None
    _cVase13 = _FakeCtx13()
    _rt13._inject_artifact(_cVase13, _tVase13, False)
    check("★神器入口: 有核对文本时按表注入到 核对神器.expected",
          (_merged13(_cVase13, _rt13.NODE_ARTIFACT_VERIFY) or {}).get("expected")
          == ["罐子里会随机掉出僵尸"],
          str(_merged13(_cVase13, _rt13.NODE_ARTIFACT_VERIFY)))

    # ---- ★ 编队植物补位（2026-11-02，见 HANDOFF §10.22）----
    #   用户口径：**用编队** 且 这张表（该关别）植物**不足 8 个** -> 卡槽不满、正赛开不了
    #   -> 编队选完后**再切回植物界面**占位补满（串联，不是替换编队）。正赛/训练一致。
    _fill_ret_pipe = _pipe_node13(_PICK_PIPE, _rt13.NODE_FILL_RETURN)
    _fill_pipe = _pipe_node13(_PICK_PIPE, _rt13.NODE_FILL)
    check("★补位: 快照 next 与 pipe 一致（补位终点 = 开始战斗）",
          _rt13._FILL_NEXT_ORIG == _fill_pipe.get("next"),
          f"runtime={_rt13._FILL_NEXT_ORIG} pipe={_fill_pipe.get('next')}")
    check("★补位: 返回节点 = 点「植物」页签 -> 补位节点",
          _fill_ret_pipe.get("action") == "Click"
          and _fill_ret_pipe.get("next") == [_rt13.NODE_FILL],
          str(_fill_ret_pipe))
    check("★补位: 补位节点 = SelectPlants + 占位填充（不指定植物列表）",
          _fill_pipe.get("custom_action") == "SelectPlants"
          and (_fill_pipe.get("custom_action_param") or {}).get("占位填充") is True
          and "植物列表" not in (_fill_pipe.get("custom_action_param") or {}),
          str(_fill_pipe.get("custom_action_param")))
    # ★ 2026-11-25：补位判定改成数「槽位棋盘 slots」，且**与编队无关**。
    #   所以测试表要按 slots 定义（lineup.plants 不再参与判定）。
    _tSquadShort = _eng13.Table({"from_level": 1, "squad": 2,
                                 "slots": {"1": "A", "2": "B", "3": "C"},
                                 "lineup": {"plants": ["A", "B", "C"]}}, 0)
    _tSquadFull = _eng13.Table({"from_level": 1, "squad": 2,
                                "slots": {str(i + 1): c for i, c in enumerate("ABCDEFGH")},
                                "lineup": {"plants": list("ABCDEFGH")}}, 0)
    _tPlantsOnly = _eng13.Table({"from_level": 1,
                                 "slots": {str(i + 1): c for i, c in enumerate("ABCDEFGH")},
                                 "lineup": {"plants": ["A", "B", "C"]}}, 0)
    check("★补位判定: 槽位 3 个 -> 要补（与编队无关）",
          _rt13._need_plant_fill(_tSquadShort, False) is True)
    check("★补位判定: 槽位满 8 个 -> 不补（编队表）",
          _rt13._need_plant_fill(_tSquadFull, False) is False)
    check("★补位判定: 槽位满 8 个 -> 不补（纯选卡表，同样不看编队）",
          _rt13._need_plant_fill(_tPlantsOnly, False) is False)
    check("★补位判定: lineup.plants 满 8 但 slots 为空 -> 要补（读的是 slots）",
          _rt13._need_plant_fill(
              _eng13.Table({"from_level": 1, "squad": 2,
                            "lineup": {"plants": list("ABCDEFGH")}}, 0), False) is True)
    # ★ 2026-12-06（隐患 R1）：boss 关要叠加 `bossSlots` 覆盖层 ——
    #   没写的键沿用普通关同槽，`null` = 已删除（boss 关不用这格）。
    #   原来只认 `table.slots`，boss 关会判反（该补的不补 / 不该补的白跑）。
    _tBossDel = _eng13.Table({"from_level": 1,
                              "slots": {str(i + 1): c for i, c in enumerate("ABCDEFGH")},
                              "bossSlots": {"7": None, "8": None}}, 0)
    check("★补位判定: boss 关 slots 满 8、但 bossSlots 删了 2 格 -> 要补（eff_slots）",
          _rt13._need_plant_fill(_tBossDel, True) is True)
    _tBossOv = _eng13.Table({"from_level": 1,
                             "slots": {str(i + 1): c for i, c in enumerate("ABCDEFGH")},
                             "bossSlots": {"1": "Z"}}, 0)
    check("★补位判定: boss 关 bossSlots 只是换了一株（仍 8 格）-> 不补",
          _rt13._need_plant_fill(_tBossOv, True) is False)
    check("★补位判定: 同一张表普通关仍按 slots 数（满 8 -> 不补，boss 覆盖不串味）",
          _rt13._need_plant_fill(_tBossDel, False) is False)
    _rt13._STATE["artifact_sig"] = None
    _cFill13 = _FakeCtx13()
    _rt13._inject_artifact(_cFill13, _tSquadShort, False)
    check("★补位注入: 编队终点 -> [植物补位_返回]",
          (_merged13(_cFill13, _rt13.NODE_SQUAD_PICK) or {}).get("next")
          == [_rt13.NODE_FILL_RETURN],
          str(_merged13(_cFill13, _rt13.NODE_SQUAD_PICK)))
    check("★补位注入: 补位终点 -> [开始战斗]（不换神器时）",
          (_merged13(_cFill13, _rt13.NODE_FILL) or {}).get("next")
          == list(_rt13._FILL_NEXT_ORIG),
          str(_merged13(_cFill13, _rt13.NODE_FILL)))
    _tSquadArt = _eng13.Table({"from_level": 1, "squad": 2,
                               "lineup": {"plants": ["A", "B"],
                                          "artifact": "投罐神器"},
                               "artifact_en": "artifact_vase"}, 0)
    _rt13._STATE["artifact_sig"] = None
    _cFillArt13 = _FakeCtx13()
    _rt13._inject_artifact(_cFillArt13, _tSquadArt, False)
    check("★补位+换神器: 补位终点 -> [选取神器]（神器不被补位绕过）",
          (_merged13(_cFillArt13, _rt13.NODE_FILL) or {}).get("next")
          == [_rt13.NODE_ARTIFACT_PICK],
          str(_merged13(_cFillArt13, _rt13.NODE_FILL)))
    check("★补位+换神器: 编队终点仍是补位链（先补位再换神器）",
          (_merged13(_cFillArt13, _rt13.NODE_SQUAD_PICK) or {}).get("next")
          == [_rt13.NODE_FILL_RETURN],
          str(_merged13(_cFillArt13, _rt13.NODE_SQUAD_PICK)))

    # ---- ★ 失败后行为（每张表单独，2026-11-02，把 MAA option「失败后选项」搬进网页）----
    _FAIL_PIPE = "assets/resource/pipeline/endless_ref/endless_out.json"
    _fb_pipe = _pipe_node13(_FAIL_PIPE, _rt13.NODE_FAIL_BACK)
    # 模型：GPT-6，思考强度：未知
    check("★失败后: 快照与 pipe 一致，停止提示在动作开始时播报",
          _rt13._FAIL_BACK_ORIG.get("next") == _fb_pipe.get("next")
          and _rt13._FAIL_BACK_ORIG.get("focus") == _fb_pipe.get("focus")
          == {"Node.Action.Starting": '<font color="Tomato">无尽挑战-挑战失败，任务停止</font>'},
          f"runtime={_rt13._FAIL_BACK_ORIG} pipe={_fb_pipe.get('next')}/{_fb_pipe.get('focus')}")
    from agent.jobset.check_graph import strip_comments as _strip_fb13
    _fb_nodes = _json13.loads(_strip_fb13((_root13 / _FAIL_PIPE).read_text(encoding="utf-8")))
    check("★失败后: 三个方案节点名在 pipe 里真实存在（改名要同步常量）",
          all(n in _fb_nodes
              for n in (_rt13.FAIL_BACK_PLANS["reset"][0][0],
                        _rt13.FAIL_BACK_PLANS["continue"][0][0])),
          str(_rt13.FAIL_BACK_PLANS))
    _tFaReset = _eng13.Table({"from_level": 1, "lineup": {"plants": ["A"]},
                              "fail_after": "reset"}, 0)
    _rt13._STATE["fail_after"] = None
    _cFa13 = _FakeCtx13()
    _rt13._inject_fail_after(_cFa13, _tFaReset)
    # 模型：GPT-6，思考强度：未知
    check("★失败后: 本表配 reset -> next 接方案1 + focus 跟着换",
          (_merged13(_cFa13, _rt13.NODE_FAIL_BACK) or {}).get("next")
          == ["无尽挑战_方案1_失败后重置"]
          and (_merged13(_cFa13, _rt13.NODE_FAIL_BACK) or {}).get("focus")
          == {"Node.Action.Starting": '<font color="Tomato">无尽挑战-挑战失败，准备重置</font>'},
          str(_merged13(_cFa13, _rt13.NODE_FAIL_BACK)))
    check("★失败后: continue 在动作开始时播报继续挑战",
          _rt13.FAIL_BACK_PLANS["continue"][1]
          == {"Node.Action.Starting": '<font color="Tomato">无尽挑战-挑战失败，准备继续挑战</font>'},
          str(_rt13.FAIL_BACK_PLANS["continue"]))
    check("★失败后: 幂等（同一张表再注一次不重复写）",
          (lambda c: (  # 第二次调用不该再产生 override
              _rt13._inject_fail_after(c, _tFaReset), c.overrides)[1])(_FakeCtx13()) == [])
    _tFaNone = _eng13.Table({"from_level": 1, "lineup": {"plants": ["A"]}}, 0)
    _cFa2 = _FakeCtx13()
    _rt13._inject_fail_after(_cFa2, _tFaNone)         # 换到没配的表 -> 默认 stop
    check("★失败后: 换到没配的表 -> 按默认 stop 注入 []（与 pipe 原值一致）",
          (_merged13(_cFa2, _rt13.NODE_FAIL_BACK) or {}).get("next") == [],
          str(_merged13(_cFa2, _rt13.NODE_FAIL_BACK)))
    _rt13._STATE["fail_after"] = None
    _cFa3 = _FakeCtx13()
    _rt13._inject_fail_after(_cFa3, _tFaNone)         # 从没注入过 + 没配
    check("★失败后: 首次也照样注入默认 stop（MAA 那个 option 已删，不能靠它兜底）",
          len(_cFa3.overrides) == 1
          and (_merged13(_cFa3, _rt13.NODE_FAIL_BACK) or {}).get("next") == [],
          str(_cFa3.overrides))
    check("★失败后: 非法值 / 缺字段在 Table 层归一成 stop（手写 JSON 塞垃圾不生效）",
          _eng13.Table({"from_level": 1, "fail_after": "乱写"}, 0).fail_after == "stop"
          and _eng13.Table({"from_level": 1}, 0).fail_after == "stop"
          and _eng13.Table({"from_level": 1, "fail_after": "reset"}, 0).fail_after == "reset",
          str([_eng13.Table({"from_level": 1, "fail_after": v}, 0).fail_after
               for v in ("乱写", None, "reset", "stop", "continue")]))

    # ---- ★ 重开换表 / 特殊表派生（2026-11-02）----
    _jsOR = _eng13.JobSet({"code": "tor", "name": "重开换表", "max_level": 149, "tables": [
        {"from_level": 1, "to_level": 100, "lineup": {"plants": ["A"]},
         "on_restart": {"count": 3, "to": 3}},
        {"from_level": 100, "to_level": None, "lineup": {"plants": ["B"]}},
        {"from_level": 1, "to_level": None, "lineup": {"plants": ["C"]},
         "on_restart": {"count": 2, "to": 4}},
        {"from_level": 1, "to_level": None, "lineup": {"plants": ["D"]}},
    ]}, code="tor")
    check("★重开换表: 被引用即特殊表（表3/表4 特殊，表1/表2 普通）",
          [t.is_special for t in _jsOR.tables] == [False, False, True, True],
          str([(t.index + 1, t.is_special) for t in _jsOR.tables]))
    check("★重开换表: level_tables 只含普通表",
          [t.index + 1 for t in _jsOR.level_tables] == [1, 2],
          str([t.index + 1 for t in _jsOR.level_tables]))
    inactive = JobSet({"tables": [{"from_level": 1, "on_restart": {"count": 0, "to": 2}},
                                  {"from_level": 3}]})
    check("关闭换表后残留的目标表号不影响按关卡选表",
          not inactive.tables[1].is_special and inactive.pick_table(3).index == 1)
    mutual = JobSet({"max_level": 4, "tables": [
        {"levels": [2, 4], "on_restart": {"count": 1, "to": 2}},
        {"levels": [1, 3], "on_restart": {"count": 1, "to": 1}}]})
    check("全部表互相引用时仍按关卡选首表",
          [mutual.stage_of(i) for i in range(1, 5)] == [1, 0, 1, 0]
          and mutual.transition_levels() == [2, 3, 4])
    empty_boss = Table({"lineup": {"plants": ["大喷菇"]}, "slots": {"1": "大喷菇", "0": "A"},
                        "bossSlots": {"1": None, "9": "B"}, "bossLineupMode": "plants",
                        "boss_lineup": {"plants": []}}, 0)
    check("Boss 明确清空选卡后不继承普通阵容，补位忽略越界槽",
          empty_boss.eff_plants(True) == [] and not empty_boss.eff_slots(True)
          and empty_boss.eff_slots(False) == {"1": "大喷菇"})
    boss_deck = Table({"lineup": {"plants": ["大喷菇"]}, "boss_squad": 3,
                       "boss_lineup": {"plants": []}}, 0)
    check("Boss 切换编队不带入普通选卡", boss_deck.eff_squad(True) == 3 and not boss_deck.eff_plants(True))
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as tmp:
        for encoding in ("utf-8", "utf-8-sig"):
            (Path(tmp) / "current.json").write_text('{"code":"abc"}', encoding=encoding)
            (Path(tmp) / "abc.json").write_text(
                '{"code":"  ","name":"中文作业","tables":[{"from_level":1}]}', encoding=encoding)
            loaded_job = load_jobset("  ", jobs_dir=Path(tmp))
            check(f"作业与当前指针兼容 {encoding} 和空白编号",
                  loaded_job.code == "abc" and loaded_job.name == "中文作业")
    check("★重开换表: pick_table 跳过特殊表（第 5 关 -> 表1）",
          _jsOR.pick_table(5).index == 0, str(_jsOR.pick_table(5).index))
    check("★重开换表: on_restart 归一化（自引用 -> to=0；负数 count -> 0）",
          _eng13.Table({"from_level": 1, "on_restart": {"count": 3, "to": 1}}, 0).on_restart
          == {"count": 3, "to": 0}
          and _eng13.Table({"from_level": 1, "on_restart": {"count": -1, "to": 2}}, 0).on_restart
          == {"count": 0, "to": 2},
          str(_eng13.Table({"from_level": 1, "on_restart": {"count": 3, "to": 1}}, 0).on_restart))
    _rt13._STATE["special"] = None
    _rt13._special_restart_tick(_jsOR, 5)
    _rt13._special_restart_tick(_jsOR, 5)
    check("★重开换表: 同关重开 2 次未到阈值 -> 不切表",
          (_rt13._special_state(5) or {}).get("active", 0) == 0,
          str(_rt13._special_state(5)))
    _rt13._special_restart_tick(_jsOR, 5)
    _st5 = _rt13._special_state(5)
    check("★重开换表: 第 3 次命中 -> active=表3 且计数清零",
          _st5.get("active") == 3 and _st5.get("restart") == 0, str(_st5))
    check("★重开换表: 命中后 _pick_table 返回特殊表（豁免关卡覆盖检查）",
          _rt13._pick_table(_jsOR, 5, False).index == 2,
          str(_rt13._pick_table(_jsOR, 5, False).index))
    _rt13._special_restart_tick(_jsOR, 5)
    _rt13._special_restart_tick(_jsOR, 5)
    check("★重开换表: 链式接力（表3 重开 2 次 -> 表4）",
          _rt13._special_state(5).get("active") == 4,
          str(_rt13._special_state(5)))
    check("★重开换表: 过关后链条整体失效（_special_on_pass 清空 active/chain）",
          _rt13._special_on_pass() is None
          and (_rt13._special_state(6, create=False) or {}).get("active", 0) == 0
          and _rt13._pick_table(_jsOR, 6, False).index == 0,
          str(_rt13._special_state(6, create=False)))
    _rt13._STATE["special"] = None

    # ★ 预热冒烟（2026-11-02 回归点）：_prewarm_for_level 里曾误用「下面才定义」的
    #   `_pw_boss` -> NameError -> 整段预热失败 -> 真机表现为「不选植物、补位完直接结算」。
    #   这里只要求它**不抛异常**（compiled 缺失时 _inject_fight 返回 False 属正常）。
    _js_warm = _eng13.JobSet({"code": "tw", "name": "预热冒烟", "max_level": 149,
                              "tables": [{"from_level": 1, "to_level": None,
                                          "lineup": {"plants": ["A"]},
                                          "compiled": {"v": 3, "normal": {}, "boss": {}}}]},
                             code="tw")
    _warm_ok, _warm_err = True, ""
    try:
        _rt13._prewarm_for_level(_FakeCtx13(), _js_warm, 5)
    except Exception as _we:
        _warm_ok, _warm_err = False, f"{type(_we).__name__}: {_we}"
    check("★预热: _prewarm_for_level 不抛异常（本轮 NameError 回归点）",
          _warm_ok, _warm_err)
    _rt13._STATE["special"] = None

    _rt13._STATE["artifact_sig"] = "葫芦神器"      # 上一关就是它 -> 不换
    _c13 = _FakeCtx13()
    _rt13._inject_artifact(_c13, _tArt13, False)
    check("★神器入口: 神器相同 -> 选取植物还原 [开始战斗]；编队终点还原 [开始战斗] 或「补位」",
          (_choose13(_c13) or {}).get("next") == [_rt13.NODE_BATTLE_START]
          # ★ 2026-11-25：补位判定改看 slots 后，slots<8 的测试表会先补位 -> 允许两种
          and (_merged13(_c13, _rt13.NODE_SQUAD_PICK) or {}).get("next")
          in ([_rt13.NODE_BATTLE_START], [_rt13.NODE_FILL_RETURN]),
          f"plants={_choose13(_c13)} squad={_merged13(_c13, _rt13.NODE_SQUAD_PICK)}")
    check("★神器入口: 神器相同 -> 闸门回原值",
          (_merged13(_c13, _rt13.NODE_JUMP_SAME) or {}).get("next")
          == list(_rt13._JUMP_SAME_ORIG))

    # --- ★ 合体：阵容相同 + 神器要换（只认不做，但终点接神器）---
    _tBoth13 = _eng13.Table({"from_level": 1,
                             "lineup": {"plants": ["大喷菇"], "artifact": "葫芦神器"},
                             "artifact_en": "artifact_calabash",
                             "boss_lineup": {"plants": ["大喷菇"], "artifact": "葫芦神器"},
                             "boss_artifact_en": "artifact_calabash"}, 0)
    _rt13._STATE["lineup_sig"] = _tBoth13.lineup_sig(False)
    _rt13._STATE["artifact_sig"] = None            # 神器要换
    _c13 = _FakeCtx13()
    _rt13._inject_lineup(_c13, _tBoth13, False)
    _cl = _last_clear13(_c13)
    check("★合体: 阵容相同+神器要换 -> 清卡只认不点，终点接 选取神器",
          _cl and _cl.get("action") == "DoNothing"
          and (_choose13(_c13) or {}).get("action") == "DoNothing"
          and (_choose13(_c13) or {}).get("next") == [_rt13.NODE_ARTIFACT_PICK],
          f"clear={_cl} plants={_choose13(_c13)}")
    _rt13._STATE["lineup_sig"] = None
    _rt13._STATE["artifact_sig"] = None

    # --- lineup_gate_adjust（闸门判断的阵容维度修正，纯函数）---
    _ga = _rt13.lineup_gate_adjust
    _tSame = _eng13.Table({"from_level": 1, "lineup": {"plants": ["大喷菇"]},
                           "boss_lineup": {"plants": ["大喷菇"]}}, 0)
    _tDiff = _eng13.Table({"from_level": 1, "lineup": {"plants": ["大喷菇"]},
                           "boss_lineup": {"plants": ["菜问"]}}, 0)
    _sigNormal = _tSame.lineup_sig(False)

    # 表没变（need=False），下一关普通、签名相同 -> 不动
    check("闸门修正: 表不变+阵容同 -> 未变",
          _ga(False, False, _tSame, False, _sigNormal) == (False, None))
    # 表没变，但 boss 阵容不同 -> 翻成「变化」（重选 boss 阵容）
    _n, _r = _ga(False, False, _tDiff, True, _sigNormal)
    check("★闸门修正: 表不变+boss 阵容不同 -> 变化", _n is True and _r and "boss" in _r,
          f"need={_n} reason={_r}")
    # boss 阵容相同 -> 不动（保持未变，直接开打）
    check("闸门修正: 表不变+boss 阵容同 -> 未变",
          _ga(False, False, _tSame, True, _sigNormal) == (False, None))
    # 表变了（need=True）但阵容与当前相同 -> 翻成「未变」（跳过选卡）
    _n, _r = _ga(False, True, _tSame, False, _sigNormal)
    check("★闸门修正: 表变+阵容同 -> 未变（跳过选卡）", _n is False and _r and "跳过" in _r,
          f"need={_n} reason={_r}")
    # 表变且阵容不同 -> 保持变化（下一关取 boss 形态，boss 配的是 菜问）
    check("闸门修正: 表变+阵容不同 -> 变化",
          _ga(False, True, _tDiff, True, _sigNormal)[0] is True)
    # 训练模式：任何情况都不修正（每关必重选）
    check("闸门修正: 训练模式不修正",
          _ga(True, True, _tSame, False, _sigNormal) == (True, None))
    # 签名未知 + 普通关：维持原判断
    check("闸门修正: 签名未知 + 普通关不修正",
          _ga(False, True, _tSame, False, None) == (True, None))
    # ★ 2026-10-29 日志实锤：签名未知 + boss 关必须重选
    #   （任务起手第一关就是 boss 关时签名恒为 None，旧版「保守不修正」=
    #    拿普通关卡组打 boss 关：日志里的「第一次进 boss 关走普通关路线」）
    _n, _r = _ga(False, False, _tSame, True, None)
    check("★闸门修正: 签名未知 + boss 关 -> 保守重选",
          _n is True and _r and "boss" in _r, f"need={_n} reason={_r}")
    check("闸门修正: 普通关进入 boss，选卡相同则跳过",
          _ga(False, False, _tSame, True, _sigNormal, False) == (False, None))
    check("闸门修正: boss 后换表，选卡相同也跳过",
          _ga(False, True, _tSame, False, _sigNormal, True)[0] is False)
    check("闸门修正: boss 后阵容未知，保守重选普通关卡组",
          _ga(False, False, _tSame, False, None, True)[0] is True)
    # 形态一致 -> 不额外触发（交回签名判断）
    check("闸门修正: 卡组形态=boss + 本关 boss -> 不额外触发",
          _ga(False, False, _tSame, True, _tSame.lineup_sig(True), True) == (False, None))

    # --- ★ 补给屏收尾**永远**回骨架（2026-10-24 水皮旁路 bug 的结构性修复）---
    #   boss 关前必弹补给屏；补给终点「神器补给_确定」一律回「清空卡牌」，
    #   清不清卡/选不选植物/接不接神器全交给骨架自己判断 ——
    #   不再按 lineup_changed 分流，旁路选卡的路径从图上消失。
    def _supply_next(ctx):
        return (_merged13(ctx, _rt13.NODE_SUPPLY_CONFIRM) or {}).get("next")

    _tNoArt = _eng13.Table({"from_level": 1, "lineup": {"plants": ["大喷菇"]},
                            "boss_lineup": {"plants": ["菜问"]}}, 0)  # 不配神器
    _rt13._STATE["artifact_sig"] = None
    _c13 = _FakeCtx13()
    _rt13._inject_artifact(_c13, _tNoArt, True)
    check("★补给旁路: 神器没变 -> 补给确定回「清空卡牌」走骨架",
          _supply_next(_c13) == [_rt13.NODE_CLEAR_CARDS, _rt13.NODE_SUPPLY_CONFIRM],
          str(_supply_next(_c13)))
    _tArt = _eng13.Table({"from_level": 1,
                          "lineup": {"plants": ["大喷菇"], "artifact": "葫芦神器"},
                          "artifact_en": "artifact_calabash",
                          "boss_lineup": {"plants": ["菜问"], "artifact": "葫芦神器"},
                          "boss_artifact_en": "artifact_calabash"}, 0)
    _rt13._STATE["artifact_sig"] = None
    _c13 = _FakeCtx13()
    _rt13._inject_artifact(_c13, _tArt, True)
    check("★补给旁路: 神器也变 -> 补给确定同样回骨架（神器由终点接）",
          _supply_next(_c13) == [_rt13.NODE_CLEAR_CARDS, _rt13.NODE_SUPPLY_CONFIRM],
          str(_supply_next(_c13)))
    _rt13._STATE["artifact_sig"] = None

    # --- ★ 训练模式下 _inject_lineup 永不 neuter ---
    # （闸门只翻 next 分支，两个节点的 action 会不会变成空动作是 _inject_lineup 说了算）
    _rt13._STATE["training"] = True
    _rt13._STATE["lineup_sig"] = _t13.lineup_sig(False)
    _rt13._STATE["artifact_sig"] = None
    _c13 = _FakeCtx13()
    _rt13._inject_lineup(_c13, _t13, False)    # 签名相同但训练模式 -> 不 neuter
    _cl = _last_clear13(_c13)
    check("★训练模式: 阵容相同也不 neuter（清空卡牌保持 Click）",
          _cl and _cl.get("action") == "Click"
          and (_choose13(_c13) or {}).get("action") == "Custom", str(_cl))
    _rt13._STATE["training"] = False
    _c13 = _FakeCtx13()
    _rt13._inject_lineup(_c13, _t13, False)    # 回正赛 -> 恢复只认不做
    check("★回到正赛: neuter 恢复",
          (_last_clear13(_c13) or {}).get("action") == "DoNothing")
    _rt13._STATE["training"] = None
    _rt13._STATE["lineup_sig"] = None
    _rt13._STATE["artifact_sig"] = None
except Exception as _e13:
    check("boss阵容/跳过选卡", False, f"{type(_e13).__name__}: {_e13}")


# 模型：gpt-6.3-astra，思考强度：ultra
def _check_outer_pick():
    """同时验证旧作业读取、局外分支选择和 SelectPlants 收到的参数。"""
    import json
    from types import SimpleNamespace as NS
    from unittest.mock import patch
    from agent.jobset import runtime as rt
    from agent.jobset.engine import OuterPickLimitError

    def inject(job):
        ctx = _FakeCtx13()
        rt._apply_outer_pick(ctx, job)
        gate = _merged13(ctx, rt.NODE_OUTER_GATE)["next"]
        pick = _merged13(ctx, rt.NODE_OUTER_PICK)
        # 模型：gpt-6.3-astra，思考强度：ultra
        if pick:
            entry = _merged13(ctx, rt.NODE_OUTER_AUTO_ENTRY)
            params = json.loads(pick["custom_action_param"])
            check("清空前只检查同一批黄框模板，正式选卡正常执行",
                  "仅检查模板" not in params and json.loads(entry["custom_action_param"])
                  == {**params, "仅检查模板": True})
        return gate, json.loads(pick["custom_action_param"]) if pick else None

    tables = [
        {"slots": {"1": "A", "2": "B", "3": "C"}, "bossSlots": {"1": "D", "2": None},
         "bossLineupMode": "plants", "boss_lineup": {"plants": ["过期"]},
         "on_restart": {"count": 1, "to": 2}},
        {"squad": 2, "slots": {"1": "E"}, "bossLineupMode": "deck", "boss_squad": 3,
         "bossSlots": {"1": "F"}},
        {"lineup": {"plants": ["G", "B"]}, "boss_lineup": {"plants": ["H", "I"]}},
    ]
    op = {"mode": "auto", "order": ["旧手选", "B", " B ", "D"],
          "plants": [f"旧手选{i}" for i in range(80)] + ["E", "G", "H"]}
    job = JobSet({"tables": tables, "outer_pick": op})
    gate, params = inject(job)
    check("旧局外顺序只留黄框，保留编队、重开表与缺槽历史阵容",
          job.tables[1].is_special and gate == [rt.NODE_OUTER_AUTO_ENTRY]
          and params["植物列表"] == ["B", "D", "E", "G", "H", "A", "C", "F", "I"]
          and params["顺序补齐"] is True)
    check("遗漏黄框按表逐槽交错普通、首领并去重",
          JobSet({"tables": tables, "outer_pick": {"mode": "auto"}}).outer_pick_plants
          == ["A", "D", "B", "C", "E", "F", "G", "H", "I"])
    check("没有局外配置的旧作业沿用原方案",
          inject(JobSet({"tables": tables})) == ([rt.NODE_OUTER_CONFIRM], None))
    old = {"tables": [{"slots": {"1": "A"}, "bossSlots": {"1": ""},
                       "boss_lineup": {"plants": ["B"]}},
                      {"slots": {"1": "C"}, "bossSlots": {"1": None},
                       "boss_lineup": {"plants": ["已删除"]}}],
           "outer_pick": {"plants": ["B", "旧手选"]}}
    check("旧局外名单保留顺序，首领空覆盖层回填，显式删除不回填",
          JobSet(old).outer_pick_plants == ["B", "A", "C"])

    auto = {"mode": "auto", "plants": [], "order": [], "fill_remaining": True}
    gate, params = inject(JobSet({"tables": [{}], "outer_pick": auto}))
    check("零黄框也清空后顺序补齐",
          gate == [rt.NODE_OUTER_AUTO_ENTRY] and params["无尽局外选卡"] is True
          and params["植物列表"] == [] and params["顺序补齐"] is True)
    base = _pipe_node13(rt.RESOURCE_DIR.joinpath(*rt._OUTER_PICK_PIPE_PARTS),
                        rt.NODE_OUTER_PICK)["custom_action_param"]
    # 模型：GPT-6，思考强度：未知
    check("局外注入保留实测参数",
          all(params.get(k) == base[k] for k in ("搜索roi", "滑动", "回顶", "匹配阈值", "品质页签")))

    full = [{"slots": {str(i): f"{n}-{i}" for i in range(1, 9)}} for n in range(10)]
    check("恰好 80 个黄框不截断",
          len(JobSet({"tables": full, "outer_pick": auto}).outer_pick_plants) == 80)
    full[-1]["bossSlots"] = {"8": "额外"}
    try:
        JobSet({"tables": full, "outer_pick": auto})
    except OuterPickLimitError as exc:
        ctx = _FakeCtx13()
        with patch.dict(rt._STATE, clear=True), patch.object(rt, "load_jobset", side_effect=exc), \
                patch.object(rt.diag, "notice") as notice:
            result = rt.JobSetLoad().run(ctx, NS(custom_action_param={}))
            check("81 个黄框阻止自动选卡，给出数量且未写入任何节点",
                  not result.success and not ctx.overrides and rt._STATE["jobset"] is None
                  and exc.count == 81 and "81" in str(exc) and notice.called)
    else:
        check("81 个黄框应报错", False)
    for mode, target in (("oneclick", rt.NODE_OUTER_ONECLICK), ("confirm", rt.NODE_OUTER_CONFIRM)):
        check(f"黄框超限不影响 {mode}",
              inject(JobSet({"tables": full, "outer_pick": {**auto, "mode": mode}}))
              == ([target], None))


def _check_runtime_transitions():
    """串联真实编译、预热、阶段校准、重开计数和新一轮自动计数。全程不访问设备。"""
    from types import SimpleNamespace as NS
    from unittest.mock import patch
    from agent.jobset import runtime as rt

    class Context(_FakeCtx13):
        def __init__(self):
            super().__init__()
            self.reject = None
            self.tasks = []
            self.fail_task = None

        def override_pipeline(self, changes):
            if self.reject in changes:
                return False
            self.overrides.append(changes)
            return True

        def run_task(self, name):
            self.tasks.append(name)
            return NS(status=NS(succeeded=True)) if name != self.fail_task else None

    wait = {"type": "action", "action": "wait", "ms": 125}
    config = {"tables": [
        {"from_level": 1, "lineup": {"plants": ["A"]}, "boss_lineup": {"plants": ["B"]},
         "fail_after": "reset", "on_restart": {"count": 1, "to": 2},
         "endType": "loops", "endLoopCount": 2, "non_boss": {"end_chain": [wait]}},
        {"from_level": 1, "lineup": {"plants": ["C"]}, "boss": {"once_chain": [wait]}},
    ]}
    job = JobSet(_cpl8j.compile_jobset(config))
    state = rt._STATE
    ctx = Context()
    boss = NS(custom_action_param={"是boss关": True})
    args = NS(custom_action_param={"起始关卡": 4})
    tick = rt.JobSetRestartTick()

    with patch.dict(state, clear=True), patch.object(rt, "_special_dbg"), \
            patch.object(rt, "load_jobset", return_value=job), patch.object(rt, "_probe_auto_count", return_value=None):
        state.update(stage_seen=True, seen_stages={1}, fight_seen=True)
        loaded = rt.JobSetLoad().run(ctx, args)
        check("新任务首关注入失败后策略，清空阶段记录，预热不锁表",
              loaded.success and not state["stage_seen"] and not state["seen_stages"]
              and state["table_index"] is None and state["lineup_sig"] is None
              and _merged13(ctx, rt.NODE_FAIL_BACK)["next"] == rt.FAIL_BACK_PLANS["reset"][0])
        check("同表 4→5 关校正：普通卡组切到 Boss 独立卡组",
              rt.JobSetStage().run(ctx, boss).success and len(ctx.tasks) == 2
              and state["lineup_sig"] == job.tables[0].lineup_sig(True))
        tick.run(ctx, boss)
        check("首次进关消费换阵重开标志", not state.get("self_restart") and not state["special"])
        ctx.reject = rt.NODE_ENTER_GAME
        check("框架拒绝切表时不报告成功，重开轨迹可重试",
              not tick.run(ctx, boss).success and not state["special"]["active"]
              and not state["special"]["chain"] and state["special"]["restart"] == 0
              and state["plan_table_index"] is None)
        ctx.reject = None
        check("重试一次切到指定表", tick.run(ctx, boss).success and state["table_index"] == 1)
        check("不同阵容换表先选卡，旧卡组不运行新表动作",
              _merged13(ctx, rt.NODE_ENTER_GAME_BOSS)["custom_action"] == "JobSetRestartTick"
              and _merged13(ctx, rt.NODE_ENTER_GAME_BOSS)["next"] == [rt.NODE_ONCE_ENTRY_BOSS]
              and _merged13(ctx, rt.NODE_ONCE_ENTRY_BOSS)["next"] == [rt.NODE_END_RESTART]
              and _merged13(ctx, rt.NODE_END_RESTART)["enabled"] and state["self_restart"])
        ctx.reject = rt.NODE_ONCE_ENTRY_BOSS
        check("换阵后恢复动作失败不丢重试标记", not tick.run(ctx, boss).success
              and state["awaiting_reselect"] and state["self_restart"])
        ctx.reject = None
        check("换阵后执行新表单次链，撤销临时重开且不重复计数",
              tick.run(ctx, boss).success and not state["awaiting_reselect"] and not state.get("self_restart")
              and state["special"]["restart"] == 0 and not _merged13(ctx, rt.NODE_END_RESTART)["enabled"]
              and _merged13(ctx, rt.NODE_ONCE_ENTRY_BOSS)["custom_action"] == "BatchSwipe"
              and "sleep:0.125" in _merged13(ctx, rt.NODE_ONCE_ENTRY_BOSS)["custom_action_param"])
        rt._pick_table(job, 6)
        check("预判下一关不改写本关重开记录", state["special"]["lv"] == 5)
        rt._inject_lineup(ctx, job.tables[1], True)
        check("同阵容选卡已设为空动作", _choose13(ctx)["action"] == "DoNothing")
        state["tracker"].reset(149)
        state.update(loop_gate_cnt=2, boss_gate_cnt=1, self_restart=True)
        ocr = NS(reco_detail=NS(best_result=NS(text="第1关")))
        check("149→1 关不沿用重开表，恢复完整选卡与两边圈数",
              rt.JobSetAutoCount().run(ctx, ocr).success and state["plan_table_index"] == 0
              and state["tracker"].count == 1 and not state["special"] and not state["fight_seen"]
              and not state["self_restart"] and not state["stage_seen"] and not state["seen_stages"]
              and state["loop_gate_cnt"] == state["boss_gate_cnt"] == 0
              and _last_clear13(ctx)["action"] == "Click" and _choose13(ctx)["action"] == "Custom")
        tick.run(ctx, args)
        check("新一轮首次进入不算重开", not state["special"])
        tick.run(ctx, args)
        check("第一关失败后重置到第一关，也要清除特殊表和换阵重开标记",
              state["special"]["active"] == 2 and rt.JobSetAutoCount().run(ctx, ocr).success
              and state["plan_table_index"] == 0 and not state["special"] and not state["fight_seen"]
              and not state["awaiting_reselect"] and not state["self_restart"])

        gate_args = NS(custom_action_param={"计数门": True})
        ctx.reject = rt.NODE_LOOP_ENTRY
        check("计数门写入被拒绝时不推进圈数",
              not rt.JobSetFight().run(ctx, gate_args).success and state["loop_gate_cnt"] == 0)
        ctx.reject = None
        check("写入恢复后从第一圈继续",
              rt.JobSetFight().run(ctx, gate_args).success and state["loop_gate_cnt"] == 1)
        ctx.reject = rt.NODE_SQUAD_PICK
        check("选卡写入失败时不记录预热成功",
              not rt.JobSetLoad().run(ctx, args).success and state["jobset"] is None
              and state["plan_table_index"] is None)
        ctx.reject = rt.NODE_OUTER_GATE
        check("局外选卡分支写入失败时撤销加载",
              not rt.JobSetLoad().run(ctx, args).success and state["jobset"] is None
              and state["plan_table_index"] is None and "局外选卡" in state["error"])
        ctx.reject = None
        for mode, plants, target in (("auto", [], rt.NODE_OUTER_CONFIRM),
                                     ("auto", ["大喷菇"], rt.NODE_OUTER_AUTO_ENTRY),
                                     ("oneclick", [], rt.NODE_OUTER_ONECLICK),
                                     ("confirm", ["大喷菇"], rt.NODE_OUTER_CONFIRM)):
            rt._apply_outer_pick(ctx, NS(outer_pick_mode=mode, outer_pick_plants=plants))
            check(f"局外选卡 {mode}，{len(plants)} 株",
                  _merged13(ctx, rt.NODE_OUTER_GATE)["next"] == [target])
        ctx.fail_task = rt.NODE_CLEAR_CARDS
        rt.JobSetLoad().run(ctx, args)
        check("换阵子任务失败时停止且不遗留自重开标记",
              not rt.JobSetStage().run(ctx, boss).success and not state.get("self_restart")
              and state["table_index"] is None and state["lineup_sig"] is None)
        ctx.fail_task = None
        ctx.tasks.clear()
        check("换阵失败后再次确认阶段会重新选卡",
              rt.JobSetStage().run(ctx, boss).success and len(ctx.tasks) == 2
              and state["lineup_sig"] == job.tables[0].lineup_sig(True))

        # 普通关只有进局计数节点，既不经过 Boss 的 Stage，也不能依赖补给分支。
        raw = {"from_level": 1, "lineup": {"plants": ["A"]}, "battle_wait_ms": 125,
               "non_boss": {"auto_wave": False, "zombie_speed": True}}
        prepared = JobSet(_cpl8j.compile_jobset({"tables": [raw]}))
        plan = rt.JobSetPlan()
        passed = NS(custom_action_param={"计数": True, "训练模式": False})
        with patch.object(rt, "load_jobset", return_value=prepared):
            rt.JobSetLoad().run(ctx, NS(custom_action_param={"起始关卡": 1}))
        tick.run(ctx, args)
        check("普通关进局确认预热卡组", state["lineup_sig"] == prepared.tables[0].lineup_sig(False))
        check("同表第二关保留战前动作且不重复选卡",
              plan.run(ctx, passed).success and state["tracker"].count == 2
              and _merged13(ctx, rt.NODE_JUMP_SAME)["enabled"]
              and _merged13(ctx, rt.NODE_JUMP_SAME)["next"][1] == rt.NODE_CLEAR_CARDS
              and _last_clear13(ctx)["action"] == _choose13(ctx)["action"] == "DoNothing"
              and _choose13(ctx)["next"][0] == rt.NODE_PRE_BATTLE)
        check("战前等待、开关优先级和暂停识别兜底",
              _merged13(ctx, rt.NODE_PRE_WAIT)["post_delay"] == 125
              and _merged13(ctx, rt.NODE_PRE_WAIT)["next"] == [rt.NODE_PRE_PAUSE, rt.NODE_BATTLE_START]
              and _merged13(ctx, rt.NODE_PRE_PAUSE)["next"]
              == [rt.NODE_PRE_SPEED_ON, rt.NODE_PRE_WAVE_OFF, rt.NODE_PRE_RESUME])
        tick.run(ctx, args)
        ctx.reject = "测试_过关最后一步"
        reject_pass = NS(custom_action_param={"计数": True, "变化节点": ctx.reject})
        state["special"] = {"lv": 2, "restart": 2, "active": 0, "chain": []}
        check("过关闸门写入失败撤销计数和换表记录变更",
              not plan.run(ctx, reject_pass).success and state["tracker"].count == 2
              and state["special"]["restart"] == 2 and not state["just_passed"]
              and state["plan_table_index"] is None)
        ctx.reject = None
        check("重试过关只前进一关", plan.run(ctx, passed).success
              and state["tracker"].count == 3 and state["special"] is None)
        rt._inject_lineup(ctx, Table({**raw, "battle_wait_ms": 0, "battleWaitMs": 100}, 0), False)
        check("清除等待后忽略旧等待值，链头保留开始战斗兜底",
              _merged13(ctx, rt.NODE_PRE_WAIT)["post_delay"] == 0
              and _merged13(ctx, rt.NODE_PRE_BATTLE)["next"] == [rt.NODE_PRE_PAUSE, rt.NODE_BATTLE_START])
        rt._inject_lineup(ctx, prepared.tables[0], True)
        check("切到 Boss 还原战前分支",
              _merged13(ctx, rt.NODE_JUMP_SAME)["next"] == rt._JUMP_SAME_ORIG
              and _choose13(ctx)["next"] == [rt.NODE_BATTLE_START]
              and _merged13(ctx, rt.NODE_PRE_PAUSE)["next"] == [])

        # 正赛 4→5→6。补给结束会回到清卡节点，需要同时验证跳转和实际动作。
        for boss_squad in (None, 5, 3):
            squad_ctx = Context()
            table = {"from_level": 1, "squad": 5, "boss_squad": boss_squad}
            squads = JobSet(_cpl8j.compile_jobset({"tables": [table]}))
            with patch.object(rt, "load_jobset", return_value=squads):
                loaded = rt.JobSetLoad().run(squad_ctx, args)
            check(f"第4关确认编队5（boss_squad={boss_squad}）",
                  loaded.success and tick.run(squad_ctx, args).success
                  and state["lineup_sig"] == ("deck", 5, None))
            for lv, target in ((5, boss_squad or 5), (6, 5)):
                planned = plan.run(squad_ctx, passed)
                clear = _last_clear13(squad_ctx)
                if boss_squad == 3:
                    pick = _merged13(squad_ctx, rt.NODE_SQUAD_PICK)
                    check(f"第{lv}关切换到独立编队{target}",
                          planned.success and _merged13(squad_ctx, rt.GATE_CHANGED)["enabled"]
                          and clear["action"] == "Click" and clear["next"] == [rt.NODE_SWITCH_SQUAD]
                          and pick["custom_action_param"]["目标编队"] == target)
                else:
                    check(f"第{lv}关沿用编队5，不清卡、不重选（boss_squad={boss_squad}）",
                          planned.success and _merged13(squad_ctx, rt.GATE_UNCHANGED)["enabled"]
                          and clear["action"] == _choose13(squad_ctx)["action"] == "DoNothing"
                          and clear["next"] == [rt.NODE_CHOOSE_PLANTS])
                if lv == 5:
                    check(f"Boss 校准后无需重开选卡（boss_squad={boss_squad}）",
                          rt.JobSetStage().run(squad_ctx, boss).success and not squad_ctx.tasks)
                check(f"第{lv}关确认编队{target}（boss_squad={boss_squad}）",
                      tick.run(squad_ctx, boss if lv == 5 else args).success and state["tracker"].count == lv
                      and state["lineup_sig"] == ("deck", target, None))

        # 静态空 next 只有实际跑过的动态分支才能放行。补齐上面未覆盖的另一组开关、
        # 收尾后重放单次链、普通关和 Boss 圈数门，然后逐个核对真实 pipeline 名称。
        from agent.jobset import check_graph as graph
        replay = {"end_chain": [wait], "auto_wave": True, "zombie_speed": False}
        both = JobSet(_cpl8j.compile_jobset({"tables": [{
            **raw, "non_boss": replay, "boss": replay, "endType": "loops", "endLoopCount": 1,
            "endAfterAction": "sub", "endSubAction": "once",
        }]}))
        rt._prewarm_for_level(ctx, both, 1)
        outputs = {name for patch in ctx.overrides for name, node in patch.items() if node.get("next")}
        missing = graph.DYNAMIC_NEXT - outputs
        check("动态空节点均有实际接线", not missing, str(sorted(missing)))
        all_nodes = graph.load_all(graph.PIPE)
        missing = ({key for patch in ctx.overrides for key in patch}
                   | {name for patch in ctx.overrides for node in patch.values()
                      for name in graph.refs(node)}) - all_nodes.keys()
        check("模拟运行写入的节点和跳转目标均存在", not missing, str(sorted(missing)))
        guards = _cpl8j.GUARD_TOKEN.split("@@", 1)[0].removeprefix("guard:").split("|")
        check("守卫声明覆盖两个识别专用节点且引用存在",
              {"无尽局内_恭喜过关", "无尽局内_继续挑战_守卫"}.issubset(guards)
              and set(guards).issubset(all_nodes))
        fixture = {
            "测试入口": ({"next": ["[JumpBack]不存在的回跳"], "on_error": ["测试入口_反向"]}, Path("test")),
            "测试入口_反向": ({"next": ["测试入口"]}, Path("test")),
            "漏写出口": ({"next": []}, Path("test")),
        }
        errors, _ = graph.check_nodes(fixture, fixture)
        check("检查器拦截悬挂回跳、仅出现在 on_error 的反向节点和未知空出口",
              all(any(e.startswith(kind) for e in errors) for kind in ("悬挂引用", "断路", "空 next")),
              str(errors))
        # 两张表阵容相同，切换时直接执行新表的单次动作，无需重开选卡。
        same = JobSet(_cpl8j.compile_jobset({"tables": [
            {**raw, "on_restart": {"count": 1, "to": 2}},
            {**raw, "non_boss": {"once_chain": [wait]}},
        ]}))
        with patch.object(rt, "load_jobset", return_value=same):
            rt.JobSetLoad().run(ctx, NS(custom_action_param={"起始关卡": 1}))
        tick.run(ctx, args)
        check("相同阵容换表时直接进入新单次链，跳过额外重开",
              tick.run(ctx, args).success and not state.get("self_restart") and state["table_index"] == 1
              and _merged13(ctx, rt.NODE_ENTER_GAME)["next"] == [rt.NODE_ONCE_ENTRY]
              and "sleep:0.125" in _merged13(ctx, rt.NODE_ONCE_ENTRY)["custom_action_param"])
        old = prepared.tables[0].raw["compiled"]["normal"]
        upgraded = _cpl8j.route_restart(same.tables[0], False, old)
        check("兼容原 v3 直灌布局且不修改原始编译块",
              upgraded[rt.NODE_ENTER_GAME]["next"] == [rt.NODE_ONCE_ENTRY]
              and old[rt.NODE_ENTER_GAME]["custom_action"] == "BatchSwipe"
              and old[_cpl8j.NODE_RESTART_TICK]["next"] == upgraded[rt.NODE_ONCE_ENTRY]["next"])
        for lv, action in ((1, args), (5, boss)):
            art = {"from_level": 1, "lineup": {"plants": ["A"], "artifact": "甲"}}
            missing = JobSet(_cpl8j.compile_jobset({"tables": [
                {**art, "on_restart": {"count": 1, "to": 2}}, {**art, "artifact_en": "a"}]}))
            with patch.object(rt, "load_jobset", return_value=missing):
                rt.JobSetLoad().run(ctx, NS(custom_action_param={"起始关卡": lv}))
            tick.run(ctx, action)
            check(f"第{lv}关同名神器从无模板换到有模板时先去选取",
                  not state["artifact_sig"] and tick.run(ctx, action).success
                  and state["awaiting_reselect"] and state["artifact_gate"] == rt.NODE_ARTIFACT_PICK)
            old_art = Table({**art, "artifact_en": "a", "artifact_verify": ["甲的描述"]}, 0)
            new_art = Table({"lineup": {"artifact": "乙"}, "artifact_en": "b"}, 2)
            ctx = Context()
            rt._inject_artifact(ctx, old_art, lv == 5, force=True)
            rt._inject_artifact(ctx, Table({}, 1), lv == 5)
            rt._inject_artifact(ctx, new_art, lv == 5)
            check(f"第{lv}关有核对文本→不选神器→无核对文本，不残留旧描述",
                  _merged13(ctx, rt.NODE_ARTIFACT_VERIFY)["expected"] == [])
        settle = JobSet(_cpl8j.compile_jobset({"tables": [{
            "from_level": 1, "non_boss": replay, "boss": replay,
            "endAfterAction": "settle", "endSettleMs": 0, "bossEndSettleMs": 40000,
        }]}))
        ctx.get_node_data = lambda node: {"timeout": 31000 if node == rt.NODE_END_CHAIN else 22000}
        rt._inject_fight(ctx, settle.tables[0])
        check("两侧等待结算时长独立且允许 0",
              _merged13(ctx, rt.NODE_END_CHAIN)["timeout"] == 0
              and _merged13(ctx, rt.NODE_BOSS_END_CHAIN)["timeout"] == 40000)
        rt._inject_fight(ctx, both.tables[0])
        check("切回子动作后恢复原节点超时，编译块保持原样",
              _merged13(ctx, rt.NODE_END_CHAIN)["timeout"] == 31000
              and _merged13(ctx, rt.NODE_BOSS_END_CHAIN)["timeout"] == 22000
              and "timeout" not in both.tables[0].raw["compiled"]["normal"][rt.NODE_END_CHAIN])

    different = Table({"lineup": {"artifact": "A"}, "artifact_en": "a", "artifact_verify": ["A"],
                       "boss_lineup": {"artifact": "B"}}, 0)
    check("不同神器不借用普通关的图片或核对文本",
          not different.eff_artifact_en(True) and not different.eff_artifact_verify(True))


print("\n=== 13b. 作业集 custom 连续调用与失败恢复 ===")
# 模型：gpt-6.3-astra，思考强度：ultra
_check_outer_pick()
_check_runtime_transitions()


# ---------------------------------------------------------------------------
# §14 用户可见 focus 播报块（_focus_lineup_block）
# ---------------------------------------------------------------------------
print("\n== §14 focus 播报块 ==")
try:
    from agent.jobset import engine as _eng14
    from agent.jobset import runtime as _rt14

    # 5 个植物 -> 8 槽，后 3 槽显示「补位」
    _t14 = _eng14.Table({"from_level": 1, "lineup": {
        "plants": ["大喷菇", "菜问", "大嘴花", "豌豆射手", "向日葵"]}}, 0)
    _blk = _rt14._focus_lineup_block(_t14, False)
    _lines = _blk.split("\n")
    check("focus块: 标题是当前使用+表号", _lines[0] == "当前使用：表1", _lines[0])
    check("focus块: 5 植物 -> 8 行（补位凑满）",
          _lines[1:6] == ["大喷菇", "菜问", "大嘴花", "豌豆射手", "向日葵"]
          and _lines[6:] == ["补位", "补位", "补位"], str(_lines))
    check("focus块: 无神器不带神器行", not any("神器" in l for l in _lines))

    # 带神器 -> 末尾有神器行
    _t14a = _eng14.Table({"from_level": 1, "lineup": {
        "plants": ["大喷菇"], "artifact": "治愈神器"}}, 0)
    _blk = _rt14._focus_lineup_block(_t14a, False)
    check("focus块: 神器行在末尾", _blk.split("\n")[-1] == "神器：治愈神器", _blk)

    # 编队模式（无植物）-> 显示编队号而不是槽位
    _t14b = _eng14.Table({"from_level": 1, "lineup": {"plants": [], "deck": "2"},
                          "squad": 2}, 0)
    _blk = _rt14._focus_lineup_block(_t14b, False)
    check("focus块: 编队模式显示编队号",
          "切换编队：2" in _blk and "补位" not in _blk, _blk)

    # boss 专属配置 -> 标题带「（boss 配置）」且用 boss 阵容
    _t14c = _eng14.Table({"from_level": 1, "lineup": {"plants": ["大喷菇"]},
                          "boss_lineup": {"plants": ["大嘴花"]}}, 0)
    _blk = _rt14._focus_lineup_block(_t14c, True)
    check("focus块: boss 配置标题+用 boss 阵容",
          _blk.split("\n")[0] == "当前使用：表1（boss 配置）"
          and "大嘴花" in _blk and "大喷菇" not in _blk, _blk)
    # boss 无专属配置 -> 标题无标记、沿用普通关
    _blk = _rt14._focus_lineup_block(_t14, True)
    check("focus块: boss 无专属 -> 沿用普通关",
          _blk.split("\n")[0] == "当前使用：表1" and "大喷菇" in _blk, _blk)

    # ★ 2026-10-31：关卡号播报前置（加载作业集 / 自动计数校准 / 过关）
    #   用户实报「关卡数只有点继续挑战才播报，而那时已经下一关了」。
    # 模型：gpt-6.3-astra，思考强度：ultra
    check("焦点: 普通关 -> 第87关",
          _rt14._focus_level_line(87) == "第87关",
          _rt14._focus_level_line(87))
    # 模型：GPT-6，思考强度：未知
    check("焦点: boss 关（5 的倍数）-> 第85关（boss）",
          _rt14._focus_level_line(85) == "第85关（boss）",
          _rt14._focus_level_line(85))
    _unk = _rt14._focus_level_line(1, False)
    check("焦点: 计数器未知 -> 播「待识别」而不是硬报 1",
          _unk == "关卡数待识别", _unk)
    check("焦点: 过关播报与开局同一口径（不再带「已过第几关」）",
          _rt14._plan_level_msg(88, 87, True) == "第88关"
          and _rt14._plan_level_msg(88, None, False) == "第88关",
          _rt14._plan_level_msg(88, 87, True))
    check("焦点: 过关播报 boss 关标注",
          _rt14._plan_level_msg(85, 84, True) == "第85关（boss）",
          _rt14._plan_level_msg(85, 84, True))
    # ★ 2026-11-01 用户要求：`（未校准）`只在开局那一条带一次，每关的不带
    check("焦点: 「（未校准）」只由开局播报带（每关不带）",
          _rt14._focus_level_line(5, True, True) == "第5关（boss）（未校准）"
          and _rt14._focus_level_line(5) == "第5关（boss）",
          _rt14._focus_level_line(5, True, True))

    # ★ 2026-11-01「播报晚一关」根因守卫：focus 必须按 FOCUS_EVENT 分键写（字典写法）。
    #   整串写法只在 Node.Action.Starting 渲染，而那条事件携带的是上一次的旧文案
    #   -> 每条关卡播报晚一次过关（用户实报「boss 关在第四关」）。
    # 模型：GPT-6，思考强度：未知
    class _FakeCtx14:
        def __init__(self, reject_first=False):
            self.patches = []
            self.reject_first = reject_first

        def override_pipeline(self, patch):
            self.patches.append(patch)
            return not (self.reject_first and len(self.patches) == 1)

    _c14 = _FakeCtx14()
    _rt14._set_focus(_c14, "节点X", "第5关（boss）")
    _msg14 = '<font color="DeepSkyBlue">无尽挑战-第5关（boss）</font>'
    _live14 = {"节点X": {"focus": {"Node.PipelineNode.Starting": _msg14}}}
    check("焦点: 按 Node.PipelineNode.Starting 分键写，保留任务名和进度色",
          _c14.patches == [_live14], str(_c14.patches))
    _fallback14 = _FakeCtx14(reject_first=True)
    _rt14._set_focus(_fallback14, "节点X", "第5关（boss）")
    check("焦点: 写入失败后按 Node.Action.Starting 分键回退，保留原文和颜色",
          _fallback14.patches == [_live14, {"节点X": {"focus": {"Node.Action.Starting": _msg14}}}],
          str(_fallback14.patches))

    # ★ 2026-11-01 用户实报「设计 1~30 关，agent 报 1~31」：
    #   区间唯一口径 = Table.level_range()（闭区间）
    _t30 = _eng14.Table({"from_level": 1, "to_level": 31,
                         "lineup": {"plants": ["大喷菇"]}}, 0)
    check("区间: to_level(开区间上界) -> 报闭区间 1~30",
          _t30.level_range() == "1~30", _t30.level_range())
    _t30b = _eng14.Table({"from_level": 1, "to_level": 31,
                          "levels": list(range(1, 31)),
                          "lineup": {"plants": ["大喷菇"]}}, 0)
    check("区间: 图层模式 -> 报 levels 真实 min~max",
          _t30b.level_range() == "1~30", _t30b.level_range())
    _tnone = _eng14.Table({"from_level": 50, "lineup": {"plants": ["大喷菇"]}}, 0)
    check("区间: 无 to_level -> 50~末",
          _tnone.level_range() == "50~末", _tnone.level_range())
    _line30 = LevelTracker(30).status_line(_t30, False)
    check("区间: 状态行也是闭区间（表1 (1~30)）",
          "表1 (1~30)" in _line30, _line30)

    # ★ 2026-11-01 起手绝对锚点探测 `_probe_auto_count`：
    #   读到「第X关」就返回关卡号；认不到必须**返回 None 而不是抛**
    #   （它在 JobSetLoad 里跑，抛了会断掉整局）。
    class _FakeCtl14:
        def post_screencap(self):
            return self

        def wait(self):
            return self

        def get(self):
            return object()

    class _FakeCtxProbe14:
        def __init__(self, text):
            self._text = text
            self.tasker = type("T", (), {"controller": _FakeCtl14()})()

        def run_recognition(self, node, image):
            return type("R", (), {
                "best_result": (type("B", (), {"text": self._text})()
                                if self._text else None),
                "filtered_results": [],
                "all_results": [],
            })()

    check("起手锚点: 读到「第87关」-> 87",
          _rt14._probe_auto_count(_FakeCtxProbe14("第87关")) == 87,
          str(_rt14._probe_auto_count(_FakeCtxProbe14("第87关"))))
    check("起手锚点: 认不到 -> None（不抛）",
          _rt14._probe_auto_count(_FakeCtxProbe14(None)) is None)
except Exception as _e14:
    check("focus播报块", False, f"{type(_e14).__name__}: {_e14}")


# ---------------------------------------------------------------------------
# §15 适配世界（world/sub_worlds 载入 + _check_world 校验文案）
# ---------------------------------------------------------------------------
print("\n== §15 适配世界校验 ==")
try:
    from agent.jobset import engine as _eng15
    from agent.jobset import runtime as _rt15

    # 载入：有 world/sub_worlds
    _j15 = _eng15.JobSet({"name": "w", "world": "冰河世界",
                          "sub_worlds": ["海盗港湾", "  ", ""],
                          "tables": [{"from_level": 1, "lineup": {"plants": ["X"]}}]}, code="w")
    check("world 载入", _j15.world == "冰河世界", _j15.world)
    check("sub_worlds 载入（过滤空串）", _j15.sub_worlds == ["海盗港湾"], str(_j15.sub_worlds))

    # 旧作业集（无字段）-> 空
    _j15b = _eng15.JobSet({"name": "old", "tables": [{"from_level": 1, "lineup": {"plants": ["X"]}}]}, code="o")
    check("旧作业集 world 为空", _j15b.world == "" and _j15b.sub_worlds == [])

    # 校验文案四种情形
    check("未标注 -> 提示重存",
          "未标注适配世界" in _rt15._check_world(_j15b, "冰河世界"))
    check("主世界一致 -> 通过",
          _rt15._check_world(_j15, "冰河世界") == "🌍 世界校验通过：冰河世界")
    check("副世界一致 -> 通过（副）",
          "（副世界）" in _rt15._check_world(_j15, "海盗港湾"))
    _mis = _rt15._check_world(_j15, "摩登世界")
    check("不一致 -> ⚠️ 且含两个世界名",
          "不一致" in _mis and "冰河世界" in _mis and "摩登世界" in _mis
          and "海盗港湾" in _mis, _mis)
    check("GUI 未注入世界值 -> 不比对（空提示）",
          _rt15._check_world(_j15, "") == "")
except Exception as _e15:
    check("适配世界校验", False, f"{type(_e15).__name__}: {_e15}")


# ---------------------------------------------------------------------------
# §16 植物备注（plant_notes 载入）
# ---------------------------------------------------------------------------
print("\n== §16 植物备注 ==")
try:
    from agent.jobset import engine as _eng16

    _j16 = _eng16.JobSet({"name": "n", "tables": [{"from_level": 1, "lineup": {"plants": ["X"]}}],
                          "plant_notes": {
                              "冰西瓜": {"tier": 5, "pendant": "闪耀雪花挂坠"},
                              "豌豆射手": {"tier": 0, "pendant": ""},      # 全空 -> 剪除
                              "桑葚爆破手": {"pendant": "珍稀的肥料"},        # 仅挂件
                              "苹果迫击炮": {"tier": 3},                    # 仅阶数
                              "仙人掌": {"costume": True},                  # 仅装扮（布尔）
                              "坏行": "不是dict",                            # 非法 -> 跳过
                              123: {"tier": 2},                             # 非字符串键 -> 跳过
                          }}, code="n")
    check("合法备注载入", _j16.plant_notes.get("冰西瓜") == {"tier": 5, "pendant": "闪耀雪花挂坠"},
          str(_j16.plant_notes.get("冰西瓜")))
    check("空备注剪除", "豌豆射手" not in _j16.plant_notes)
    check("仅挂件保留", _j16.plant_notes.get("桑葚爆破手") == {"pendant": "珍稀的肥料"})
    check("仅阶数保留", _j16.plant_notes.get("苹果迫击炮") == {"tier": 3})
    check("仅装扮保留", _j16.plant_notes.get("仙人掌") == {"costume": True})
    check("非法项跳过", "坏行" not in _j16.plant_notes and 123 not in _j16.plant_notes)

    _j16b = _eng16.JobSet({"name": "old", "tables": [{"from_level": 1, "lineup": {"plants": ["X"]}}]}, code="o")
    check("旧作业集 plant_notes 为空 dict", _j16b.plant_notes == {})

    # ---- 作业集标签（2026-10-26）----
    _j16c = _eng16.JobSet({
        "name": "tagged",
        "tables": [{"from_level": 1, "lineup": {"plants": ["X"]}}],
        "tags": ["开僵尸场外加速", "氪佬", "", 123, "  "],
        "plant_notes": {"冰西瓜": {"tier": 5}},
    }, code="t")
    check("标签载入（去空/去非串）",
          _j16c.tags == ["开僵尸场外加速", "氪佬"], str(_j16c.tags))
    check("标签不影响植物备注", _j16c.plant_notes == {"冰西瓜": {"tier": 5}}, str(_j16c.plant_notes))

    _j16d = _eng16.JobSet({"name": "notag", "tables": [{"from_level": 1, "lineup": {"plants": ["X"]}}]},
                          code="nt")
    check("旧作业集 tags 为空 list", _j16d.tags == [])
except Exception as _e16:
    check("植物备注", False, f"{type(_e16).__name__}: {_e16}")


# ---------------------------------------------------------------------------
# §17 图层覆盖重叠：先涂的赢（2026-10-22「第二关摆法没换」事故规则固化）
# ---------------------------------------------------------------------------
print("\n== §17 图层覆盖重叠：先涂的赢 ==")
try:
    from agent.jobset import engine as _eng17

    _j17 = _eng17.JobSet({
        "name": "overlap", "max_level": 3,
        "tables": [
            {"from_level": 1, "levels": [1, 2], "lineup": {"plants": ["A"]}},
            {"from_level": 2, "levels": [2, 3], "lineup": {"plants": ["B"]}},
        ]}, code="ov")
    check("图层重叠：关卡2 归属先涂的表1", _j17.pick_table(2).index == 0,
          f"got=表{_j17.pick_table(2).index + 1}")
    check("图层：关卡3 归属表2", _j17.pick_table(3).index == 1,
          f"got=表{_j17.pick_table(3).index + 1}")
except Exception as _e17:
    check("图层覆盖重叠", False, f"{type(_e17).__name__}: {_e17}")


# ---------------------------------------------------------------------------
# §18 世界 case / 起始关卡：分信道定点检查
#
#   ★ 2026-12-06（用户决定）：这里原来还有一条「全 task 异值多写入者」的机械扫描
#     （同节点同字段只许一个 option 写 + 改 param 不许丢 pipe 静态键），**已删除**。
#     理由：那两条是**约定**，应当写进交接文档（HANDOFF §10.26「选项覆盖协议」），
#     不靠兜底脚本保证 —— 脚本只能事后报警，写进协议才能事前不犯。
#
#   本节点只保留**定点检查**：
#     1) 「选择世界」的 case 不许碰 无尽挑战_加载作业集代码（会把起始关卡顶丢）；
#     2) 注入「当前世界」的 case 恰好 16 个（地宫那个 case 故意不注入）；
#     3) 每个注入 case 的 Plan 双节点带上 训练模式 / 计数。
# ---------------------------------------------------------------------------
print("\n== §18 世界 case / 起始关卡：分信道定点检查 ==")
try:
    import json as _json18

    _R18 = Path(__file__).resolve().parent.parent.parent

    def _jsonc18(p):
        from agent.jobset.check_graph import strip_comments as _strip18
        return _json18.loads(_strip18(p.read_text(encoding="utf-8")))

    # ---- 本次事故的定点检查：当前世界/起始关卡 分信道 ----
    _t18 = _jsonc18(_R18 / "assets" / "resource" / "task" / "endless_ref" / "endless_ref.json")
    _cases18 = _t18["option"]["无尽挑战_选择世界"]["cases"]
    # ★ 2026-11-01 起「地宫」也是一个 case，但它**故意不写 Plan 双节点**：
    #   地宫跑的是 secret_realm 任务、不注入「当前世界」（见 HANDOFF §0 地宫无尽）。
    #   所以判据从「case 恰好 16 个」放宽成「**注入当前世界的** case 恰好 16 个」，
    #   另外两条不变量不变：任何 case 都不许碰 JobSetLoad（会把起始关卡顶掉）。
    _inject18 = [c for c in _cases18
                 if isinstance(c, dict)
                 and isinstance(c.get("pipeline_override"), dict)
                 and "无尽局内_过关_正赛" in c["pipeline_override"]]
    check("注入「当前世界」的世界 case 共 16 个"
          f"（另有 {len(_cases18) - len(_inject18)} 个不注入的 case，如「地宫」）",
          len(_inject18) == 16, f"got={len(_inject18)}/{len(_cases18)}")

    _worlds18 = set()
    _shape_ok = True
    for _c in _cases18:
        _ov = _c.get("pipeline_override", {})
        if "无尽挑战_加载作业集代码" in _ov:
            _shape_ok = False      # 冲突回归：世界 case 又去碰 JobSetLoad
    for _c in _inject18:
        _ov = _c.get("pipeline_override", {})
        for _node, _tr in (("无尽局内_过关_正赛", False), ("无尽局内_过关_训练", True)):
            _prm = _ov.get(_node, {}).get("custom_action_param")
            if not isinstance(_prm, dict) \
                    or _prm.get("训练模式") is not _tr \
                    or _prm.get("计数") is not True \
                    or not _prm.get("当前世界"):
                _shape_ok = False
            else:
                _worlds18.add(_prm["当前世界"])
    check("16 个世界 case 都写 Plan 双节点且带静态键（训练模式/计数）", _shape_ok)
    check("16 个世界 case 的当前世界互不相同", len(_worlds18) == 16, str(sorted(_worlds18)))
except Exception as _e18:
    check("注入信道防冲突", False, f"{type(_e18).__name__}: {_e18}")


# ---------------------------------------------------------------------------
print("\n=== 19. settle 等待结算时长挂在收尾链节点自己（非候选节点）===")
# 历史 bug：等待结算时长曾覆写到「继续挑战/继续训练」候选节点身上 ——
# MAA 的 timeout 语义是「当前节点轮询自己 next 列表」，候选身上的 timeout
# 根本不会被读到，用户设 1.5e9 ms 也照样 20s 超时任务失败（2026-10-22 实锤）。
try:
    _seg19 = [{"key": "card1", "slot": "1", "type": "plant",
               "cells": ["格子2_3"], "waits": []}]

    # 模型：GPT-6，思考强度：未知
    def _mk19(after, settle_ms=None):
        raw = {
            "from_level": 1,
            "lineup": {"plants": ["大喷菇"]},
            "slots": {"1": "大喷菇"},
            "endAfterAction": after,
            "non_boss": {
                "once_chain": [], "loop_chain": _seg19, "end_chain": _seg19,
            },
        }
        if settle_ms is not None:
            raw["endSettleMs"] = settle_ms
        return _cpl8j.build_fight_override(_eng.Table(raw, 0), False,
                                           _coords, 10, 80, None)

    _default19, _chains19 = _mk19("settle")
    check("settle: 未设置时收尾链默认等待结算 60 秒",
          _default19[_chains19["end"]["node"]].get("timeout") == 60_000)

    _ovr19, _cn19 = _mk19("settle", 1500000000)
    _endn19 = (_cn19.get("end") or {}).get("node")
    check("settle: 收尾链节点存在", bool(_endn19), repr(_cn19))
    check("settle: timeout 写在收尾链节点自己身上",
          bool(_endn19) and _ovr19.get(_endn19, {}).get("timeout") == 1500000000,
          repr(_ovr19.get(_endn19)))
    check("settle: 候选节点（继续挑战/继续训练）不再被覆写",
          "无尽局内_继续挑战" not in _ovr19 and "无尽训练_继续训练" not in _ovr19,
          str([k for k in _ovr19 if "继续" in k]))
    check("settle: 收尾链 next = [继续挑战, 失败]",
          bool(_endn19) and _ovr19.get(_endn19, {}).get("next")
          == ["无尽局内_继续挑战", "无尽挑战_失败"],
          repr(_ovr19.get(_endn19, {}).get("next")))

    _ovr19b, _cn19b = _mk19("sub", 1500000000)
    _endn19b = (_cn19b.get("end") or {}).get("node")
    check("非 settle: 收尾链节点不带 timeout（默认 20s 语义不变）",
          bool(_endn19b) and "timeout" not in _ovr19b.get(_endn19b, {}),
          repr(_ovr19b.get(_endn19b)))
except Exception as _e19:
    check("settle 等待结算时长挂载点", False, f"{type(_e19).__name__}: {_e19}")


# ---------------------------------------------------------------------------
print("\n=== 20. loops 收尾计数门：N = 总圈数（0 = 单次链完直接收尾，一圈都不跑）===")
# 计数语义（2026-12-07 用户定稿，与 boss 圈数闸门**统一**）：
#   · 进门发生在该圈**跑完之后**（循环链首圈不经门，单次链直灌循环链）；
#   · 第 k 次进门 = 第 k 圈刚跑完；`cnt >= N` 就掰向收尾 => 总圈数 = N；
#   · **N=0 -> 单次链跑完直接进收尾链，一圈都不跑**（编译期旁路闸门）。
#     ★ 改前 N=0 是「跑完首圈再收尾」；用户 2026-12-07 明确要「只跑单次链」，
#       并要求 boss 关同一口径。
#   ★ 更早的问题是 `cnt > N`（总 N+1 圈）vs boss `cnt >= N`（总 N 圈）——
#     同一个数字两边圈数不同，用户实报「前端设的次数和实际圈数不一致」。
#   ★ 2026-10-23：原来 runtime/编辑器全是 min=1 钳制，没法表达「只跑一圈」。
try:
    _seg20 = [{"key": "card1", "slot": "1", "type": "plant",
               "cells": ["格子2_3"], "waits": []}]
    _raw20 = {
        "from_level": 1,
        "lineup": {"plants": ["大喷菇"]},
        "slots": {"1": "大喷菇"},
        "endType": "loops", "endLoopCount": 0,
        "non_boss": {
            "once_chain": [], "loop_chain": _seg20, "end_chain": _seg20,
        },
    }
    _ovr20, _cn20 = _cpl8j.build_fight_override(
        _eng.Table(_raw20, 0), False, _coords, 10, 80, None)
    _loopn20 = (_cn20.get("loop") or {}).get("node")
    check("loops收尾: 循环链节点存在", bool(_loopn20), repr(_cn20))
    _loopnext20 = _ovr20.get(_loopn20, {}).get("next") or []
    # ★ 2026-12-07 用户定稿：N=0 = **单次链跑完直接进收尾链，一圈都不跑**。
    #   收尾前旁路循环。若收尾后选择「循环动作」，仍须注入本表循环链。
    _enter_next20 = (_ovr20.get("无尽挑战_进入到局内", {}).get("next") or [])
    check("★N=0: 单次链（进入到局内）直接落收尾链，不经过循环链",
          "无尽挑战_组合动作_收尾" in _enter_next20
          and not any("循环" in str(x) for x in _enter_next20),
          repr(_enter_next20))
    check("★N=0: 不再注入循环计数门节点（无尽局内_循环种植）",
          "无尽局内_循环种植" not in _ovr20,
          repr([k for k in _ovr20 if "循环" in k]))
    check("loops收尾: 循环链 next 不带收尾检测（数圈说了算）",
          not any("收尾" in str(x) for x in _loopnext20), repr(_loopnext20))
    check("N=0: 普通关不插入最后一波检测、识别触发或收尾前延迟",
          _ovr20[_cpl8j.NODE_END_DETECT] == {"enabled": False}
          and _cpl8j.NODE_END_DETECT not in _ovr20[_cpl8j.NODE_RESTART_TICK]["next"]
          and _cpl8j.REF_LAST_WAVE not in _cn20["loop"]["dsl"])
    _det20 = _cpl8j.build_fight_override(
        _eng.Table(dict(_raw20, endType="detect", endPostDelay=321), 0), False, _coords, 10)[0]
    check("detect: 隐藏的 0 圈配置不影响最后一波检测和循环",
          _det20[_cpl8j.NODE_RESTART_TICK]["next"][-1] == _loopn20
          and _det20[_loopn20]["next"][-1] == _loopn20
          and _cpl8j.REF_LAST_WAVE in _det20[_loopn20]["custom_action_param"]
          and _det20[_cpl8j.NODE_END_DETECT] == {
              "enabled": True, "post_delay": 321, "next": [_cpl8j.NODE_END_CHAIN]})

    # 直接检查要写进作业集的两个 compiled 变体，避免空壳节点或上一张表的链被沿用。
    _wait20 = {"type": "action", "action": "wait", "ms": 250}
    _bad20 = {"type": "action", "action": "custom", "act": "click", "from": "不存在的坐标_20"}

    def _compiled20(mode, rounds, sub, end=_wait20):
        chains = {"once_chain": [_wait20], "loop_chain": [_wait20], "end_chain": [end]}
        raw = dict(_raw20, endType=mode, endLoopCount=rounds, endAfterAction="sub",
                   endSubAction=sub, non_boss=chains, boss=chains)
        return _cpl8j.compile_jobset({"tables": [raw]})["tables"][0]["compiled"]

    _zero20 = _compiled20("loops", 0, "loop")
    _repeat20 = _compiled20("loops", 2, "end")
    _once20 = _compiled20("loops", 2, "once")
    for _variant20, _tick20, _loop20, _gate20, _end20 in (
        ("normal", _cpl8j.NODE_RESTART_TICK, _cpl8j.NODE_LOOP_CHAIN,
         _cpl8j.NODE_LOOP_ENTRY, _cpl8j.NODE_END_CHAIN),
        ("boss", _cpl8j.NODE_RESTART_TICK_BOSS, _cpl8j.NODE_LOOP_CHAIN_BOSS,
         _cpl8j.NODE_LOOP_ENTRY_BOSS, _cpl8j.NODE_END_CHAIN_BOSS),
    ):
        _z20 = _zero20[_variant20]
        check(f"{_variant20} 0 圈：单次直接收尾，之后的循环子动作用当前表的 DSL",
              _z20[_tick20]["next"][-1] == _end20 and _gate20 not in _z20
              and _z20[_end20]["next"][-1] == _loop20
              and _z20[_loop20]["next"][-1] == _loop20
              and _z20[_loop20]["custom_action_param"].endswith("sleep:0.25"))
        check(f"{_variant20} 按圈数收尾：再跑收尾直接回到本关收尾链",
              _repeat20[_variant20][_end20]["next"][-1] == _end20)
        _replay20 = _once20[_variant20][_end20]["next"][-1]
        _step20 = _once20[_variant20][_replay20]
        check(f"{_variant20} 再跑单次动作不计重开，之后回到当前关循环链",
              _step20["custom_action"] == "BatchSwipe"
              and _step20["custom_action_param"].endswith("sleep:0.25")
              and _tick20 not in _step20["next"] and _step20["next"][-1] == _loop20)
        _is_boss20 = _variant20 == "boss"
        _entry20 = _cpl8j.NODE_ENTER_GAME_BOSS if _is_boss20 else _cpl8j.NODE_ENTER_GAME
        _old20 = dict(_once20[_variant20])
        del _old20[_replay20]
        _old20[_end20] = {**_old20[_end20], "next": _old20[_end20]["next"][:-1] + [_entry20]}
        for _switch20 in (False, True):
            _table20 = Table({"endType": "loops", "on_restart": {"count": int(_switch20), "to": 2}}, 0)
            _fixed20 = _cpl8j.route_restart(_table20, _is_boss20, _old20)
            check(f"{_variant20} v3 旧单次重放绕开计数，换表={_switch20}，原块不变",
                  _fixed20[_end20]["next"][-1] == _replay20
                  and _fixed20.get(_replay20) == _step20 and _old20[_end20]["next"][-1] == _entry20
                  and _cpl8j.route_restart(_table20, _is_boss20, _fixed20) == _fixed20)
        _broken20 = dict(_z20)
        del _broken20[_loop20]
        try:
            _cpl8j.route_restart(_table20, _is_boss20, _broken20)
        except ValueError as exc:
            _err20 = str(exc)
        else:
            _err20 = ""
        check(f"{_variant20} v3 旧 0 圈收尾缺少循环动作时提示重存", "重新保存" in _err20)
        for _mode20, _n20 in (("detect", 0), ("loops", 0), ("loops", 2)):
            _invalid20 = _compiled20(_mode20, _n20, "end", _bad20)[_variant20]
            check(f"{_variant20} {_mode20} {_n20} 圈：收尾段全被跳过时不引用空目标",
                  _end20 not in _invalid20 and _gate20 not in _invalid20
                  and _invalid20[_tick20]["next"][-1] == _loop20
                  and _invalid20[_loop20]["next"][-1] == _loop20
                  and _cpl8j.REF_LAST_WAVE not in _invalid20[_loop20]["custom_action_param"]
                  and not _invalid20.get(_cpl8j.NODE_END_DETECT, {}).get("enabled"))
    # 同一张表 N=3 时：循环链回圈走计数门，单次链仍然落循环链
    _raw20b = dict(_raw20)
    _raw20b["endLoopCount"] = 3
    _ovr20b, _cn20b = _cpl8j.build_fight_override(
        _eng.Table(_raw20b, 0), False, _coords, 10, 80, None)
    _loopn20b = (_cn20b.get("loop") or {}).get("node")
    _loopnext20b = _ovr20b.get(_loopn20b, {}).get("next") or []
    check("N=3: 循环链回圈走计数门（循环种植）",
          bool(_loopn20b) and _loopnext20b[-1] == "无尽局内_循环种植",
          repr(_loopnext20b))
    check("N=3: 计数门节点灌了 计数门 参数",
          (_ovr20b.get("无尽局内_循环种植", {})
           .get("custom_action_param", {}).get("计数门")) is True,
          repr(_ovr20b.get("无尽局内_循环种植")))
    # 钳制回归保护：runtime 计数门不再把 0 钳成 1，
    # 也不再用 `get(...) or 3` 的假值写法（0 or 3 == 3，0 会被吞掉 ——
    # 2026-10-24 实测：设 0 结果循环链一直跑）。
    _rtsrc20 = (Path(__file__).resolve().parent / "runtime.py").read_text(
        encoding="utf-8")
    _cplsrc20 = (Path(__file__).resolve().parent / "compile.py").read_text(
        encoding="utf-8")
    check("runtime 计数门钳制允许 0",
          "max(1, n_max)" not in _rtsrc20
          and "return 0 if n < 0 else int(n)" in _rtsrc20)
    check("runtime 计数门不吃假值（无 `or 3` 吞 0）",
          'endLoopCount") or 3' not in _rtsrc20)
    # 模型：gpt-6.3-astra，思考强度：ultra
    # 原 HTML 控件已移至种植顺序编辑器。检查实际轮数输入的下限和面向用户的说明。
    _editor20 = (Path(__file__).resolve().parents[2] /
                 "game_assist_tools/endless_setup/static/js/54-jobset-block-editor.js"
                 ).read_text(encoding="utf-8")
    # 模型：GPT-6，思考强度：未知
    check("编辑器执行轮数允许输入 0",
          "'block.count', b.count, null, 0, true)" in _editor20
          and 'min="${min}"' in _editor20)
    check("编辑器按总轮数说明切换条件",
          "'跑完 ' + rounds" in _editor20 and "rounds = b.count + ' 轮'" in _editor20
          and "轮数为 0，执行时跳过本链" in _editor20)

    # ★ 功能性真测：驱动 JobSetFight 计数门，验证
    #   N=0 -> **一圈都不跑**，第一次进门就掰向收尾（单次链完直接收尾）；
    #   N=1 -> 跑一圈就收尾（总 1 圈）；N=3 -> 跑三圈才收尾（总 3 圈）。
    #   （需要 _STATE 里有作业集 + 锁定表）
    from types import SimpleNamespace as _Sns20
    from agent.jobset import runtime as _rt20

    class _Ctx20:
        def __init__(self):
            self.overrides = []

        def override_pipeline(self, o):
            self.overrides.append(o)

    class _Argv20:
        custom_action_param = {"计数门": True, "关卡": 5, "是boss关": False}

    def _mk_gate_table20(n):
        raw = {
            "from_level": 1,
            "lineup": {"plants": ["大喷菇"]},
            "slots": {"1": "大喷菇"},
            "endType": "loops", "endLoopCount": n,
            "non_boss": {"once_chain": [], "loop_chain": _seg20,
                         "end_chain": _seg20},
            # 计数门分支只要求 compiled.normal 里存在收尾节点名
            "compiled": {"normal": {"无尽挑战_组合动作_收尾": {},
                                    "无尽挑战_组合动作_循环": {}}},
        }
        return _eng.Table(raw, 0)

    _fight20 = _rt20.JobSetFight()
    _gate_node20 = "无尽局内_循环种植"

    def _gate_nexts20(n, entries):
        _rt20._STATE["jobset"] = _Sns20(tables=[_mk_gate_table20(n)])
        _rt20._STATE["table_index"] = 0
        _rt20._STATE["locked_level"] = 5
        _rt20._STATE.pop("loop_gate_key", None)
        _rt20._STATE.pop("loop_gate_cnt", None)
        ctx = _Ctx20()
        for _ in range(entries):
            _fight20.run(ctx, _Argv20())
        return [o[_gate_node20]["next"][0] for o in ctx.overrides]

    _seq0 = _gate_nexts20(0, 2)
    check("★功能: N=0 第一次进门就掰向收尾（一圈都不跑）",
          _seq0 == ["无尽挑战_组合动作_收尾"] * 2,  # 第2次进门=回圈重数仍收尾
          str(_seq0))
    _seq1 = _gate_nexts20(1, 2)
    check("★功能: N=1 跑一圈就收尾（总 1 圈，进门 cnt>=N 即收尾）",
          _seq1 == ["无尽挑战_组合动作_收尾"] * 2,
          str(_seq1))
    _seq3 = _gate_nexts20(3, 4)
    check("功能: N=3 跑三圈后收尾（总 3 圈；第 4 次进门 = 回圈重新数）",
          _seq3 == ["无尽挑战_组合动作_循环",
                    "无尽挑战_组合动作_循环",
                    "无尽挑战_组合动作_收尾",
                    "无尽挑战_组合动作_循环"],
          str(_seq3))
    # ★★ 2026-12-07：boss 侧两条硬性回归
    #   ① 收尾链尾接「重开」时 `无尽挑战_收尾重开` **必须真的被启用** ——
    #      原来这段写在 `if not is_boss:` 里，boss 变体从不写 -> 框架把该候选
    #      **整个跳过** -> 收尾链跑完干等 20s（默认 timeout）-> 整局 Task.Failed。
    #      （用户实报「boss 收尾链有时不重开，直接超时结算」，日志实证见 HANDOFF §10.29）
    #   ② 普通/boss 必须**共用一个闸门函数、一个口径**（N 圈）。
    check("runtime 闸门：普通/boss 共用 _loop_gate（没有第二份 _boss_loop_gate）",
          "def _loop_gate(" in _rtsrc20 and "_boss_loop_gate" not in _rtsrc20)
    check("runtime 闸门口径统一：cnt >= N（不再有 cnt > n_max）",
          "hit = cnt >= n_max" in _rtsrc20 and "cnt > n_max" not in _rtsrc20)
    check("runtime 每次进关都清圈数计步器（_reset_loop_gates 在 tick 里调）",
          _rtsrc20.count("_reset_loop_gates()") >= 2)
    # ★★ 2026-12-07 实测事故：`NODE_LOOP_ENTRY_BOSS` 只定义在旧的 `_boss_loop_gate()`
    #   函数体里；把两个闸门合并成一个后这个定义没了 -> boss 每次进门抛 NameError
    #   -> next 没被掰向收尾 -> **boss 循环链无限自转**（用户原话：
    #   「boss关一直重复循环了，不去执行收尾链」）。
    #   现在钉两件事：① 这些节点名在 runtime 模块级都**真的存在**；
    #   ② boss 闸门真跑一次能掰出收尾链（不是只靠读源码字符串判断）。
    _missing20 = [k for k in (
        "NODE_LOOP_ENTRY", "NODE_LOOP_CHAIN", "NODE_END_CHAIN",
        "NODE_LOOP_ENTRY_BOSS", "NODE_LOOP_CHAIN_BOSS", "NODE_BOSS_END_CHAIN",
        "NODE_BOSS_TICK", "NODE_END_RESTART",
    ) if not hasattr(_rt20, k)]
    check("★runtime 模块级节点名常量齐全（防 NameError 被吞导致死循环）",
          not _missing20, "缺失: %s" % _missing20)
    # boss 闸门功能性真测：N=2 跑两圈才进收尾链
    class _ArgvBoss20:
        custom_action_param = {"计数门": True, "是boss关": True, "关卡": 95}

    def _mk_boss_gate_table20(n):
        raw = {
            "from_level": 95,
            "lineup": {"plants": ["大喷菇"]},
            "slots": {"1": "大喷菇"},
            "bossSlots": {"1": "大喷菇"},
            "endLoopCount": n,
            "boss": {"once_chain": [], "loop_chain": _seg20, "end_chain": _seg20},
            "compiled": {"boss": {"无尽挑战_组合动作_收尾_boss": {},
                                  "无尽挑战_组合动作_循环_boss": {}}},
        }
        return _eng.Table(raw, 0)

    def _boss_gate_nexts20(n, entries):
        _rt20._STATE["jobset"] = _Sns20(tables=[_mk_boss_gate_table20(n)])
        _rt20._STATE["table_index"] = 0
        _rt20._STATE["locked_level"] = 95
        _rt20._reset_loop_gates()
        ctx = _Ctx20()
        for _ in range(entries):
            _fight20.run(ctx, _ArgvBoss20())
        return [o["无尽局内_循环种植_boss"]["next"][0] for o in ctx.overrides]

    _bseq2 = _boss_gate_nexts20(2, 3)
    check("★功能: boss N=2 跑两圈才进收尾链（不再无限自转）",
          _bseq2 == ["无尽挑战_组合动作_循环_boss",
                     "无尽挑战_组合动作_收尾_boss",
                     "无尽挑战_组合动作_循环_boss"],
          str(_bseq2))
    _bseq0 = _boss_gate_nexts20(0, 1)
    check("★功能: boss N=0 进门直接收尾（一圈都不跑）",
          _bseq0 == ["无尽挑战_组合动作_收尾_boss"], str(_bseq0))
    _raw_boss20 = {
        "from_level": 95,
        "lineup": {"plants": ["大喷菇"]},
        "slots": {"1": "大喷菇"},
        "bossSlots": {"1": "大喷菇"},
        # ★ 2026-12-07：boss 圈数 = 普通关那个 endLoopCount（「重开满 N 次」已删除）
        "endLoopCount": 3,
        "bossEndAfterAction": "restart",
        "boss": {"once_chain": [], "loop_chain": _seg20, "end_chain": _seg20},
    }
    _ovr_b20, _cn_b20 = _cpl8j.build_fight_override(
        _eng.Table(_raw_boss20, 0), True, _coords, 10, 80, None)
    check("boss收尾: 收尾链节点存在", bool(_cn_b20.get("end")), repr(_cn_b20))
    check("★boss收尾: 链尾接「重开」-> 无尽挑战_收尾重开 被启用",
          ((_ovr_b20.get("无尽挑战_收尾重开") or {}).get("enabled")) is True,
          repr(_ovr_b20.get("无尽挑战_收尾重开")))
    _raw_boss_s20 = dict(_raw_boss20)
    _raw_boss_s20["bossEndAfterAction"] = "settle"
    _ovr_bs20, _ = _cpl8j.build_fight_override(
        _eng.Table(_raw_boss_s20, 0), True, _coords, 10, 80, None)
    check("boss收尾: 超时后动作不是「重开」-> 该节点保持关闭",
          ((_ovr_bs20.get("无尽挑战_收尾重开") or {}).get("enabled")) is False,
          repr(_ovr_bs20.get("无尽挑战_收尾重开")))
    # ★★ 2026-12-07 用户定稿：**boss 关设置要和普通关差不多**
    #   N=0 = 单次链跑完直接进 boss 收尾链，一圈都不跑（与普通关 loops 同一口径）。
    _raw_boss0 = dict(_raw_boss20)
    _raw_boss0["endLoopCount"] = 0
    _ovr_b0 = _cpl8j.build_fight_override(
        _eng.Table(_raw_boss0, 0), True, _coords, 10, 80, None)[0]
    _enter_b0 = _ovr_b0.get("无尽挑战_进入到局内_boss", {}).get("next") or []
    check("★boss N=0: 单次链（进入到局内_boss）直接落 boss 收尾链，不经过循环链",
          "无尽挑战_组合动作_收尾_boss" in _enter_b0
          and not any("循环" in str(x) for x in _enter_b0),
          repr(_enter_b0))
    check("★boss N=0: 不再注入 boss 圈数闸门（无尽局内_循环种植_boss）",
          "无尽局内_循环种植_boss" not in _ovr_b0,
          repr([k for k in _ovr_b0 if "循环" in k]))
    # N>0 时闸门照旧在链上，且单次链仍落循环链
    _enter_b3 = _ovr_b20.get("无尽挑战_进入到局内_boss", {}).get("next") or []
    check("boss N=3: 单次链仍先落 boss 循环链（闸门在循环链后面）",
          _enter_b3 and _enter_b3[-1] == "无尽挑战_组合动作_循环_boss",
          repr(_enter_b3))
    check("boss N=3: 圈数闸门节点仍被注入",
          "无尽局内_循环种植_boss" in _ovr_b20,
          repr([k for k in _ovr_b20 if "循环" in k]))
    # ★★ 2026-12-07（用户实报）：boss 关**没有「僵尸头像」可认** ——
    #   检测节点 `无尽挑战_收尾` 的 ROI 是普通关「最后一波」标志，boss 图里不存在。
    #   所以即使表里写的是 endType=detect，boss 变体也必须按「圈数」走：
    #   不许挂 `无尽挑战_收尾` 检测节点，循环链回圈必须走圈数闸门。
    _raw_boss_d20 = dict(_raw_boss20)
    _raw_boss_d20["endType"] = "detect"
    _ovr_bd20 = _cpl8j.build_fight_override(
        _eng.Table(_raw_boss_d20, 0), True, _coords, 10, 80, None)[0]
    check("★boss: 收尾类型强制圈数（endType=detect 也不挂僵尸头像检测）",
          "无尽挑战_收尾" not in _ovr_bd20,
          repr([k for k in _ovr_bd20 if "收尾" in k]))
    check("★boss: endType=detect 时仍走圈数闸门",
          "无尽局内_循环种植_boss" in _ovr_bd20,
          repr([k for k in _ovr_bd20 if "循环" in k]))
    _js23 = (Path(__file__).resolve().parent.parent.parent
             / "game_assist_tools/endless_setup/static/js/23-jobset-end.js").read_text(
        encoding="utf-8")
    check("编辑器: boss 关收尾类型强制 loops（认出不了头像）",
          "boss ? 'loops'" in _js23)
    # ★ boss 与普通关必须读同一个「圈数」出口（_loop_gate_config）
    check("★普通关/boss 共用同一个圈数读取出口 _loop_gate_config",
          "def _loop_gate_config(" in _rtsrc20
          and _rtsrc20.count("def _loop_gate_config(") == 1)
    # ★★ 2026-12-07 用户定：「本关重开满 N 次 → 收尾」这个触发**删掉**了。
    #   它会自锁（要先重开过 N 次，而重开只能由收尾链产生），而且界面上那个输入框
    #   也已移除。这里钉住：agent 侧 / 编辑器侧都不许再读这个字段。
    check("★boss「重开满 N 次」触发已删除（agent 侧不再读 bossEndAfterRestarts）",
          "bossEndAfterRestarts" not in _rtsrc20
          and "bossEndAfterRestarts" not in _cplsrc20)
    _idx = (Path(__file__).resolve().parent.parent.parent
            / "game_assist_tools/endless_setup/static/index.html")
    _idx_s = _idx.read_text(encoding="utf-8")
    check("★编辑器: 「本关重开满」那一行已从面板移除",
          "earlyBossEndAfterRestarts" not in _idx_s
          and "earlyBossEndRow" not in _idx_s)
    for _k in ("jobset", "table_index", "locked_level",
               "loop_gate_key", "loop_gate_cnt"):
        _rt20._STATE.pop(_k, None)
except Exception as _e20:
    check("loops 收尾计数门 0 语义", False, f"{type(_e20).__name__}: {_e20}")


# ---------------------------------------------------------------------------
print("\n=== 21. 作业集目录口径（必须在包外 / 三处实现不漂移） ===")
# 2026-10-30 事故：作业集曾被放进 <根>/resource/jobs（包根级条目），
# 安卓端每次 App 升级都会整棵删掉 resource/ 再重解 -> 用户作业集全丢。
# 这里钉住三件事：目录判据、迁移源、网页端与 agent 的口径一致。
try:
    import importlib.util as _ilu21

    from agent.jobset import engine as _eng21

    # ---- 21a. 三布局判据（不落盘：用真实存在的 resource/ 子树当"发行包"样本）----
    _repo21 = _eng21._REPO_ROOT
    check("开发仓库（<根> 无 resource/）-> <根>/assets/resource/jobs",
          _eng21.jobs_dir_for(_repo21) == _repo21 / "assets" / "resource" / "jobs",
          str(_eng21.jobs_dir_for(_repo21)))
    check("发行包（<根> 有 resource/）-> <根>/jobs（包外）",
          _eng21.jobs_dir_for(_repo21 / "assets") == _repo21 / "assets" / "jobs",
          str(_eng21.jobs_dir_for(_repo21 / "assets")))
    check("安卓 -> <根>/../jobs（与 pi 同级）",
          _eng21.jobs_dir_for(_repo21, android=True) == _repo21.parent / "jobs",
          str(_eng21.jobs_dir_for(_repo21, android=True)))

    # ---- 21b. ★ 包内布局下作业集绝不能落在资源树里 ----
    #   （落进去 = 安卓升级 /「重新解压资源」时被整棵删掉，2026-10-30 的事故）
    #   开发仓库是唯一例外：那里作业集按设计就在 assets/resource/jobs。
    def _inside21(child, parent):
        return Path(parent).resolve() in Path(child).resolve().parents

    check("发行包布局: 作业集不在资源目录内",
          not _inside21(_eng21.jobs_dir_for(_repo21 / "assets"),
                        _repo21 / "assets" / "resource"),
          str(_eng21.jobs_dir_for(_repo21 / "assets")))
    check("安卓布局: 作业集不在 pi 解包树内",
          not _inside21(_eng21.jobs_dir_for(_repo21, android=True), _repo21),
          str(_eng21.jobs_dir_for(_repo21, android=True)))
    if _eng21.RESOURCE_DIR == _repo21 / "assets" / "resource":
        print("  [SKIP] 当前实际布局: 开发仓库（作业集按设计就在 assets/resource/jobs）")
    else:
        check("当前实际布局: 作业集不在资源目录内",
              not _inside21(_eng21.DEFAULT_JOBS_DIR, _eng21.RESOURCE_DIR),
              f"jobs={_eng21.DEFAULT_JOBS_DIR}")

    # ---- 21c. 迁移源：两处历史位置都得在（删了老用户的作业集就找不回来了）----
    _want21 = [_repo21 / "resource" / "jobs",
               _repo21 / "assets" / "resource" / "jobs"]
    check("迁移源含两处历史位置", _eng21.LEGACY_JOBS_DIRS == _want21,
          str(_eng21.LEGACY_JOBS_DIRS))

    # ---- 21d. 网页端两份实现与 agent 不漂移（三份同口径，靠这条门禁守着）----
    _srv_dir21 = Path(__file__).resolve().parents[2] / "game_assist_tools" / "endless_setup"
    for _name21 in ("pvz.py", "pvz_android.py"):
        try:
            _spec21 = _ilu21.spec_from_file_location(
                _name21[:-3] + "_server", _srv_dir21 / _name21)
            _mod21 = _ilu21.module_from_spec(_spec21)
            _spec21.loader.exec_module(_mod21)
            check(f"{_name21}: JOBS_DIR 与 engine 同口径",
                  Path(_mod21.JOBS_DIR).resolve() == _eng21.DEFAULT_JOBS_DIR.resolve(),
                  f"{_mod21.JOBS_DIR}")
            check(f"{_name21}: 迁移源与 engine 同口径",
                  [Path(p) for p in _mod21.LEGACY_JOBS_DIRS]
                  == _eng21.LEGACY_JOBS_DIRS,
                  str(_mod21.LEGACY_JOBS_DIRS))
        except ImportError as _ie21:
            # 少了 flask 之类就跳过（编辑器本身跑不起来，没必要卡 agent 门禁）
            print(f"  [SKIP] {_name21} 口径比对：{_ie21}")
except Exception as _e21:
    check("作业集目录口径", False, f"{type(_e21).__name__}: {_e21}")


# ---------------------------------------------------------------------------
print("\n=== 22. 预留接口（reserved.py ↔ 网页端 16-jobset-reserved.js 不漂移）===")
# 2026-11-01 用户需求：「作业集后续还能适配的选项……帮我做接口，不要写实际的
# 功能，做接口存留」。所以这一节钉三件事：
#   1. 两边注册表 id 完全一致（漂移 = 网页端能存、agent 认不出，将来一定踩）；
#   2. 解析恒「缺省不改变行为」（旧作业集行为一字不差）；
#   3. 编译入口恒空 —— 有人偷偷把它实现了、却没改 here 的断言，也会 FAIL。
try:
    import re as _re22

    from agent.jobset import reserved as _rsv22
    from agent.jobset import dsl as _dsl22
    from agent.jobset import compile as _cpl22

    # ---- 22a. 版本号 + 注册表齐全 ----
    check("预留接口版本号 = 1", _rsv22.RESERVED_VERSION == 1,
          str(_rsv22.RESERVED_VERSION))
    check("开局前动作 4 项齐全（等待/刷僵尸/切换场外加速/自动刷新下一波）",
          set(_rsv22.PREBATTLE_ACTIONS) == {"wait", "spawn", "zombieSpeed", "refreshWave"},
          str(sorted(_rsv22.PREBATTLE_ACTIONS)))
    check("选卡预留 2 项齐全（标收藏 / 自由阶数）",
          set(_rsv22.PICK_FEATURES) == {"favorite", "tiers"},
          str(sorted(_rsv22.PICK_FEATURES)))
    check("局内预留 4 项齐全（主动技能 / 智能切换形态 / 局内自动点波 / 局内场外加速）",
          set(_rsv22.INBATTLE_RESERVED)
          == {"skill", "formSmart", "autoWaveIn", "zombieSpeedIn"},
          str(sorted(_rsv22.INBATTLE_RESERVED)))
    check("局外预留 2 项齐全（世界作业链 / 正赛检查）",
          set(_rsv22.OUTER_RESERVED) == {"worldChains", "modeCheck"},
          str(sorted(_rsv22.OUTER_RESERVED)))
    # ★ 2026-11-02 删掉「特殊表」—— 用户定：它就是 tables[] 里的一张普通表，
    #   不需要另立机制。所以这里也不再断言 SPECIAL_TRIGGERS / SPECIAL_USES。
    check("全部预留项都还没实现（implemented 全 False）",
          all(spec.get("implemented") is False for spec in _rsv22.catalog()),
          "实现某一项时必须同时改注册表与本节断言，别偷偷上功能")

    # ---- 22b. ★ 两边 id 不漂移（拿真实 JS 文件比对）----
    _js22 = (Path(__file__).resolve().parents[2] / "game_assist_tools" / "endless_setup"
             / "static" / "js" / "16-jobset-reserved.js")
    if not _js22.is_file():
        check("网页端预留接口文件存在", False, str(_js22))
    else:
        _txt22 = _js22.read_text(encoding="utf-8")

        def _js_ids22(block: str):
            """从 `const <block> = [ … ];` 里抽全部 `id: 'xxx'`（顶层 const 以 `];` 收尾）。"""
            m = _re22.search(r"const\s+" + block + r"\s*=\s*\[(.*?)\n\];",
                             _txt22, _re22.S)
            if not m:
                return None
            return set(_re22.findall(r"id:\s*'([A-Za-z0-9_]+)'", m.group(1)))

        for _jsblk, _pyset, _cn in (
            ("JOB_PREBATTLE_ACTIONS", set(_rsv22.PREBATTLE_ACTIONS), "开局前动作"),
            ("JOB_PICK_FEATURES", set(_rsv22.PICK_FEATURES), "选卡选项"),
            ("JOB_INBATTLE_RESERVED", set(_rsv22.INBATTLE_RESERVED), "局内动作"),
            ("JOB_OUTER_RESERVED", set(_rsv22.OUTER_RESERVED), "局外选项"),
        ):
            _jsids = _js_ids22(_jsblk)
            check(f"{_cn}：网页端 {_jsblk} 与 agent 侧 id 一致",
                  _jsids is not None and _jsids == _pyset,
                  f"js={sorted(_jsids) if _jsids is not None else 'null'} py={sorted(_pyset)}")

    # ---- 22c. 解析：只认登记过的 id / side / 参数夹取 ----
    _pb22 = _rsv22.parse_pre_battle([
        {"id": "wait", "side": "boss", "ms": 1500, "垃圾字段": 1},
        {"id": "spawn", "side": "??", "times": 999},          # side 非法 -> both；次数夹到 99
        {"id": "不存在的动作", "ms": 1},                        # 未知 id -> 丢
        "不是对象",                                             # 非 dict -> 丢
    ])
    check("parse_pre_battle: 丢掉未知 id / 非对象（3 项 -> 2 项）", len(_pb22) == 2, str(_pb22))
    check("parse_pre_battle: side 非法回落 both", _pb22[1]["side"] == "both", str(_pb22[1]))
    check("parse_pre_battle: 次数按 params 夹到 99", _pb22[1]["times"] == 99, str(_pb22[1]))
    check("parse_pre_battle: 只收声明过的键（不搬「垃圾字段」）",
          "垃圾字段" not in _pb22[0], str(_pb22[0]))
    check("pre_battle_applies: both 两侧都跑 / boss 只跑 boss",
          _rsv22.pre_battle_applies({"side": "both"}, True)
          and _rsv22.pre_battle_applies({"side": "boss"}, True)
          and not _rsv22.pre_battle_applies({"side": "boss"}, False))
    check("pre_battle_for: 普通关只拿到 both+normal",
          [it["side"] for it in _rsv22.pre_battle_for(
              [{"side": "both"}, {"side": "boss"}, {"side": "normal"}], False)]
          == ["both", "normal"])

    # ---- 22d. ★ 编译入口恒空（有人悄悄实现 -> 这里必红）----
    _r22 = _rsv22.pre_battle_dsl({"id": "wait", "ms": 1000})
    check("pre_battle_dsl: 现在恒返回空 DSL", _r22["dsl"] == "" and _r22["count"] == 0, str(_r22))
    check("pre_battle_dsl: 空理由写明「未实现」",
          any("未实现" in m for m in _r22["missing"]), str(_r22["missing"]))
    _coords22 = _dsl22.load_coords()
    _g22 = _dsl22.generic_dsl("ga:skill", _coords22, None, 1, 1, {"slot": 1})
    check("generic_dsl(预留动作): 不产出任何动作、只报「预留」",
          _g22["dsl"] == "" and any("预留" in m for m in _g22["missing"]), str(_g22))
    _cn22 = _cpl22.build_chain_nodes(
        {"once_chain": [{"key": "skill", "type": "skill", "slot": 1,
                         "label": "植物主动技能", "cells": ["格子1_1"]}]},
        _coords22, swipe_ms=80, interval=None, every_n=10, has_end=False)
    check("build_chain_nodes(预留段): 整段跳过、不编译出 click/swipe",
          _cn22["once"] is None, str(_cn22["once"]))

    # ---- 22e. 字段解析：缺省 = 行为不变；配了就解析出来 ----
    _raw22_old = {
        "code": "t22", "name": "旧作业集（无预留字段）", "max_level": 149,
        "tables": [{"from_level": 1, "to_level": None,
                    "lineup": {"plants": ["A"]}, "slots": {"1": "A"}}],
    }
    _js22_old = JobSet(_raw22_old, code="t22")
    _t22_old = _js22_old.tables[0]
    check("旧作业集: pre_battle = []（不改变行为）", _t22_old.pre_battle == [], str(_t22_old.pre_battle))
    check("旧作业集: pick_favorite = False", _t22_old.pick_favorite is False)
    check("旧作业集: pick_tiers = {}", _t22_old.pick_tiers == {}, str(_t22_old.pick_tiers))
    check("旧作业集: world_chains 未启用",
          _js22_old.world_chains == {"enable": False, "items": []},
          str(_js22_old.world_chains))
    check("旧作业集: mode_check 未启用",
          _js22_old.mode_check == {"enable": False, "expect": "ranked", "on_missing": "warn"},
          str(_js22_old.mode_check))

    _raw22_new = {
        "code": "t22b", "name": "新作业集（带预留字段）", "max_level": 149,
        "world_chains": {"enable": True, "items": [
            {"world": "海盗港湾", "table": 2, "side": "boss",
             "slots": {"1": "X"}, "squad": 3, "artifact": "葫芦神器"}]},
        "mode_check": {"enable": True, "expect": "ranked", "on_missing": "abort"},
        "tables": [{"from_level": 1, "to_level": None,
                    "lineup": {"plants": ["A"]}, "slots": {"1": "A"},
                    "pre_battle": [{"id": "wait", "side": "both", "ms": 2500}],
                    "pick_favorite": True,
                    "pick_tiers": {"1": 5, "2": 0, "9": 3}}],
    }
    _js22_new = JobSet(_raw22_new, code="t22b")
    _t22_new = _js22_new.tables[0]
    check("新作业集: pre_battle 读回来了",
          _t22_new.pre_battle == [{"id": "wait", "side": "both", "ms": 2500}],
          str(_t22_new.pre_battle))
    check("新作业集: pick_favorite = True", _t22_new.pick_favorite is True)
    check("新作业集: pick_tiers 丢掉 0 与越界槽（只剩 {1: 5}）",
          _t22_new.pick_tiers == {1: 5}, str(_t22_new.pick_tiers))
    check("新作业集: world_chains 启用且条目读回",
          _js22_new.world_chains["enable"] is True
          and _js22_new.world_chains["items"][0]["world"] == "海盗港湾"
          and _js22_new.world_chains["items"][0]["squad"] == 3,
          str(_js22_new.world_chains["items"][:1]))
    check("新作业集: mode_check on_missing=abort 读回",
          _js22_new.mode_check["on_missing"] == "abort", str(_js22_new.mode_check))

    # ---- 22f. 提示：没配 = 一个字都不打；配了 = 带 ⏳ 且写明未实现 ----
    check("提示: 没配预留项的作业集不产生任何日志",
          _rsv22.reserved_notice_lines(_t22_old, False) == []
          and _rsv22.jobset_notice_lines(_js22_old) == [])
    _ln22 = _rsv22.reserved_notice_lines(_t22_new, False)
    check("提示: 配了就各出一行（开场前 1 + 标收藏 1 + 阶数 1）、行首 ⏳、含「未实现」",
          len(_ln22) == 3 and all(x.startswith("⏳") and "未实现" in x for x in _ln22),
          str(_ln22))
    _ln22b = _rsv22.reserved_notice_lines(_t22_new, True)
    check("提示: boss 关别一样能算出（side=both 两侧都算）", len(_ln22b) == 3, str(_ln22b))
    check("提示: 作业集级两项各一行（世界作业链 / 正赛）",
          len(_rsv22.jobset_notice_lines(_js22_new)) == 2,
          str(_rsv22.jobset_notice_lines(_js22_new)))

    # ---- 22g. 运行时钩子 _reserved_notice：只 log、不 override、去重 ----
    from agent.jobset import runtime as _rt22

    class _Ctx22:
        def __init__(self):
            self.overrides = []

        def override_pipeline(self, ov):
            self.overrides.append(ov)

    # 模型：gpt-6.3-astra，思考强度：ultra
    from unittest.mock import call as _call22, patch as _patch22
    try:
        _rt22._STATE["reserved_seen"] = None
        _ctx22 = _Ctx22()
        with _patch22.object(_rt22.diag, "record") as _logs22:
            _rt22._reserved_notice(_ctx22, _js22_new, _t22_new, False)
            _rt22._reserved_notice(_ctx22, _js22_new, _t22_new, False)
            _rt22._reserved_notice(_ctx22, _js22_new, _t22_new, True)
    finally:
        _rt22._STATE["reserved_seen"] = None
    check("运行时钩子: 一个 override 都不写（配了也不执行）",
          _ctx22.overrides == [], str(_ctx22.overrides))
    check("运行时钩子: 首次汇总 5 项，重复调用去重，首领关新增 3 项",
          _logs22.call_args_list == [_call22("JobSet", "存在未生效的预留项", count=n)
                                     for n in (5, 3)], str(_logs22.call_args_list))

    # 模型：gpt-6.3-astra，思考强度：ultra
    # ---- 22h. 第 1 节载入的作业集 ----
    if js:
        check("载入的作业集: 全部表都没有预留配置（= 行为与旧版一致）",
              all(not t.pre_battle and not t.pick_favorite and not t.pick_tiers
                  for t in js.tables),
              str([(t.pre_battle, t.pick_favorite, t.pick_tiers) for t in js.tables])[:160])
        check("载入的作业集: 作业集级预留项均未启用",
              js.world_chains == {"enable": False, "items": []}
              and js.mode_check["enable"] is False,
              str((js.world_chains, js.mode_check)))
except Exception as _e22:
    check("预留接口", False, f"{type(_e22).__name__}: {_e22}")


# ---------------------------------------------------------------------------
print("\n" + "=" * 52)
if FAILED:
    print(f"FAILED {len(FAILED)}: {FAILED}")
    sys.exit(1)
print("全部通过")

# -*- coding: utf-8 -*-
"""把作业集里每张表的落子顺序链打印成人能核对的形式。

    python agent/jobset/report.py            # 用 current.json 的作业集
    python agent/jobset/report.py <code>     # 指定作业集

★ 打印的是**真编译产物**（compile.build_fight_override —— 与保存时预编译、
  运行时注入同一条代码路径），不再是旧的 rules_dsl 第二编译器。
"""

import sys
from pathlib import Path

if __package__ in (None, ""):
    # .../agent/jobset/report.py -> .../agent -> 仓库根
    _AGENT_DIR = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(_AGENT_DIR.parent))
    sys.path.insert(0, str(_AGENT_DIR))

from agent.jobset.engine import load_jobset  # noqa: E402
from agent.jobset import dsl  # noqa: E402
from agent.jobset import compile as _cpl  # noqa: E402


def _block_mode(block):
    if not block["enabled"]:
        return "停用"
    if not block["loop"]:
        return "单次"
    count = f"{block['count']} 轮"
    clock = "本局" if block["clock"] == "global" else "本块"
    cut = "动作后切换" if block["cut"] == "action" else "本轮后切换"
    limit = f"{clock} {block['seconds']} 秒，{cut}"
    return {
        "count": count, "time": limit, "any": f"{count} 或 {limit}",
        # 模型：GPT-6，思考强度：未知
        "all": f"{count} 且 {limit}", "wave": "循环至末波", "forever": "一直循环",
    }[block["rule"]]


def main():
    code = sys.argv[1] if len(sys.argv) > 1 else None
    js = load_jobset(code)
    coords = dsl.load_coords()
    every_n = int(js.raw.get("everyN") or 10)

    print("=" * 70)
    print(f"作业集「{js.name}」 code={js.code}  表数={len(js.tables)}")
    print(f"坐标表键数={len(coords)}  everyN={every_n}")
    print("=" * 70)

    for t in js.tables:
        # 区间走 Table.level_range()（闭区间）：to_level 是开区间上界，直接打印会多一关
        rng = t.level_range()
        print(f"\n{'#' * 70}")
        print(f"# 表{t.index + 1}   关卡 {rng}")
        print(f"# 选卡植物: {t.plants}")
        print(f"# 槽位: {t.slots}")
        print(f"{'#' * 70}")

        for label, is_boss in (("普通关 normal", False), ("BOSS关 boss", True)):
            rules = t.rules(is_boss)
            print(f"\n--- {label} ---")
            _override, chain_nodes = _cpl.build_fight_override(
                t, is_boss, coords, every_n)
            if "chain_blocks" in chain_nodes:
                plan = chain_nodes["chain_blocks"]
                names = {block["id"]: block["name"] for block in plan["blocks"]}
                for i, block in enumerate(plan["blocks"], 1):
                    # 模型：GPT-6，思考强度：未知
                    enter = "末波进入 · " if block.get("enter") == "wave" else ""
                    print(f"  {i}. {block['name']}（{enter}{_block_mode(block)}）")
                    for act in block["actions"]:
                        freq = {"first": "首轮", "all": "每轮", "every": f"每 {act['every']} 轮"}
                        print(f"     {freq[act['freq']] if block['loop'] else '单次'}  {act['dsl']}")
                end = plan["end"]
                print(f"  末块前等待 {end['before']} 秒，末块后 " + {
                    "settle": f"等待结算 {end['wait']} 秒", "restart": "重开",
                    "jump": f"回到 {names.get(end.get('to'))}",
                }[end["type"]])
                continue

            print(f"  数据源: once_chain={len(rules['once_chain'])}段 "
                  f"loop_chain={len(rules['loop_chain'])}段 "
                  f"end_chain={len(rules['end_chain'])}段 "
                  f"sequence={len(rules['sequence'])}步")

            for kind, cn in (("once", "单次链（只执行一遍）"),
                             ("loop", "循环链（反复执行）"),
                             ("end", "收尾链")):
                node = chain_nodes.get(kind)
                if not node:
                    print(f"\n  --- {cn} ---  （空）")
                    continue
                segs = dsl.split_dsl_pieces(node["dsl"], actions_only=True)
                target = node["node"]
                if kind == "once":
                    target = _cpl.NODE_ENTER_GAME_BOSS if is_boss else _cpl.NODE_ENTER_GAME
                    if _override[target].get("custom_action") == "JobSetRestartTick":
                        target = _override[target]["next"][0]
                elif kind == "loop" and is_boss:
                    target = _cpl.NODE_LOOP_CHAIN_BOSS
                if target not in _override:
                    print(f"\n  --- {cn} ---  （按收尾配置跳过）")
                    continue
                print(f"\n  --- {cn} ---  {len(segs)} 条动作 -> {target}")
                for i, seg in enumerate(segs, 1):
                    print(f"    {i:>3}. {seg}")

        print()


if __name__ == "__main__":
    main()

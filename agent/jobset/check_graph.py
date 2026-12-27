# -*- coding: utf-8 -*-
"""反模式检查：找出「有反向兄弟节点、但正向节点的 next 里没引用它」的断路。

这类 bug 的症状：正向识别未命中时没有任何后继 -> 节点一直重试/卡死。
（本项目真实踩过：第一次进关卡在「局内跳过识别」处。）

    python agent/jobset/check_graph.py [--strict-empty]
    --strict-empty 逐项列出包括已知动态节点和终点在内的全部空 next。
"""

import argparse
import json
import re
import sys
from pathlib import Path

# <仓库根>/agent/jobset/check_graph.py -> <仓库根>
ROOT = Path(__file__).resolve().parent.parent.parent
PIPE = ROOT / "assets" / "resource" / "pipeline"

# 只列有明确用途的节点。动态节点必须在 selfcheck 的模拟运行中实际写入 next。
DYNAMIC_NEXT = {
    "无尽挑战_检查是否需要选植物", "无尽局内_单次种植",
    "无尽局内_循环种植", "无尽局内_循环种植_boss",
    "无尽挑战_战前动作_等待", "无尽挑战_战前动作_暂停", "无尽挑战_战前动作_继续",
    "无尽挑战_战前动作_关场外加速", "无尽挑战_战前动作_开场外加速",
    "无尽挑战_战前动作_关刷新下一波", "无尽挑战_战前动作_开刷新下一波",
}
TERMINALS = {
    "无尽挑战_结束": "任务结束",
    "无尽挑战_编辑作业集": "独立编辑器入口",
    "无尽挑战_完成": "默认结束，多轮选项指定下一步",
    "无尽挑战_提示_返回地图": "默认停止，fail_after 指定下一步",
}


def strip_comments(s: str) -> str:
    """真 JSONC 剥离：去掉 // 行注释（含行尾注释）与 /* */ 块注释，
    字符串值内部的 // 不受影响；顺带容忍尾逗号。
    （2026-10-25 起 pipe 允许在字段后写行尾注释，如 `//会被覆盖` 标记。）"""
    out, i, n = [], 0, len(s)
    in_str = False
    while i < n:
        ch = s[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:          # 转义对原样保留
                out.append(s[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
        elif ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif ch == "/" and i + 1 < n and s[i + 1] == "/":   # 行注释 -> 吃到换行
            i += 2
            while i < n and s[i] != "\n":
                i += 1
        elif ch == "/" and i + 1 < n and s[i + 1] == "*":   # 块注释
            i += 2
            while i + 1 < n and not (s[i] == "*" and s[i + 1] == "/"):
                i += 1
            i += 2
        else:
            out.append(ch)
            i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def load_all(base: Path, problems=None):
    nodes = {}
    for f in sorted(base.rglob("*.json")):
        if not f.is_file():
            continue
        try:
            j = json.loads(strip_comments(f.read_text(encoding="utf-8")))
        except (UnicodeError, json.JSONDecodeError) as exc:
            if problems is not None:
                problems.append(f"未能解析: {f.name}  {exc}")
            continue
        if isinstance(j, dict):
            for k, v in j.items():
                if problems is not None and k in nodes:
                    problems.append(f"节点重复: {nodes[k][1].name} / {f.name}  {k}")
                nodes[k] = (v, f)
        elif problems is not None:
            problems.append(f"根节点不是对象: {f.name}")
    return nodes


def refs(v, fields=("next", "on_error", "interrupt")):
    out = []
    if isinstance(v, dict):
        for fld in fields:
            t = v.get(fld)
            if isinstance(t, str):
                out.append(t)
            elif isinstance(t, list):
                out += [x for x in t if isinstance(x, str)]
    # JumpBack 仍然指向具体节点。Anchor 是运行时解析的锚名。
    return [x.removeprefix("[JumpBack]") for x in out if not x.startswith(("[Anchor]", "@"))]


def check_nodes(local, allnodes, *, strict_empty=False):
    """返回实际问题和有明确用途的空节点。与文件读写分开，方便注入断路用例。"""
    problems = []
    known = {}
    jumpbacks = set()
    regular = set()
    # 模型：GPT-6，思考强度：未知。JobSetLoad 只读取识别结果，子节点来自实际引用，动作节点仍须有后继。
    world_probe = "无尽挑战_识别正赛世界"
    world_nodes = {world_probe, *refs(local.get(world_probe, ({}, None))[0], ("any_of",))}

    # ---- 1) 悬挂引用 ----
    for n, (v, f) in local.items():
        if not isinstance(v, dict):
            problems.append(f"节点不是对象: {f.name}  {n}")
            continue
        nx = v.get("next", [])
        if not isinstance(nx, (list, str)) or (isinstance(nx, str) and not nx.strip()):
            problems.append(f"next 格式错误: {f.name}  {n}")
        for item in ([nx] if isinstance(nx, str) else nx if isinstance(nx, list) else []):
            if isinstance(item, str) and item.startswith("[JumpBack]"):
                jumpbacks.add(item.removeprefix("[JumpBack]"))
            elif isinstance(item, str):
                regular.add(item)
        for t in refs(v, ("next", "on_error", "interrupt", "any_of", "all_of")):
            if t not in allnodes:
                problems.append(f"悬挂引用: {f.name}  {n} -> {t}")

    # ---- 2) inverse 兄弟节点断路 ----
    # 约定：名字以「_反向」结尾的节点是反向兄弟；
    #       与之配对的「正向」节点必须在自己的 next 里引用它。
    for n, (v, f) in local.items():
        if not n.endswith("_反向"):
            continue
        fwd = n[: -len("_反向")]
        if fwd not in local:
            problems.append(f"孤立反向节点: {f.name}  {n}（找不到正向 {fwd}）")
            continue
        fwd_next = refs(local[fwd][0], ("next",))
        if n not in fwd_next:
            problems.append(
                f"断路: {f.name}  「{fwd}」的 next 里没有「{n}」"
                f" -> 正向未命中时会卡死"
            )
        else:
            # 正向命中分支不能是空的
            hit = [x for x in fwd_next if x != n]
            if not hit:
                problems.append(f"空闲: {f.name}  「{fwd}」命中后没有后继")

    # ---- 3) 节点 next 全空（可能是漏写） ----
    for n, (v, f) in local.items():
        if not isinstance(v, dict):
            continue
        if v.get("enabled") is False:
            continue
        nx = v.get("next")
        if nx != [] and nx is not None:
            continue
        if n in DYNAMIC_NEXT:
            known[n] = "运行时接线"
        elif n in TERMINALS:
            known[n] = TERMINALS[n]
        elif n in jumpbacks and n not in regular:
            known[n] = "仅 JumpBack 回跳"
        elif n in world_nodes and n not in regular and v.get("recognition") and not v.get("action"):
            known[n] = "仅供作业链识别世界"
        elif (n in {"无尽局内_恭喜过关", "无尽局内_继续挑战_守卫"}
              and n not in regular and v.get("recognition") and not v.get("action")):
            known[n] = "仅 BatchSwipe 守卫识别"
        if strict_empty or n not in known:
            problems.append(f"空 next: {f.name}  {n}（{known.get(n, '用途未确认')}）")
    return problems, known


def main():
    parser = argparse.ArgumentParser(description="检查无尽节点的引用、反向分支和空 next")
    parser.add_argument("--strict-empty", action="store_true", help="所有空 next 都按问题报告")
    args = parser.parse_args()
    problems = []
    local = load_all(PIPE / "endless_ref", problems)
    allnodes = load_all(PIPE)
    if not local:
        problems.append("endless_ref 目录为空或不存在")
    issues, known = check_nodes(local, allnodes, strict_empty=args.strict_empty)
    problems.extend(issues)

    print(f"endless_ref 节点 {len(local)} / 全局 {len(allnodes)}")
    print(f"已识别用途的空 next 共 {len(known)} 个（--strict-empty 查看明细）")
    if not problems:
        print("✅ 未发现断路 / 悬挂引用")
        return 0

    print(f"❌ 发现 {len(problems)} 个问题：")
    for p in problems:
        print("  -", p)
    return 1


if __name__ == "__main__":
    sys.exit(main())

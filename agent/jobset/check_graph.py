# -*- coding: utf-8 -*-
"""检查所有 Pipeline 和任务选项中的静态节点引用。仅无尽检查反向兄弟节点和空 next。

这类 bug 的症状：正向识别未命中时没有任何后继 -> 节点一直重试/卡死。
（本项目真实踩过：第一次进关卡在「局内跳过识别」处。）

    python agent/jobset/check_graph.py [--strict-empty]
    --strict-empty 逐项列出无尽中包括已知动态节点和终点在内的全部空 next。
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
    "无尽挑战_神器_中止": "神器重试耗尽，停止任务",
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


# 主 PI、导入的任务片段和 Pipeline 共用 JSONC 读取和错误报告。
def read_object(path, problems):
    try:
        data = json.loads(strip_comments(path.read_text(encoding="utf-8-sig")))
        if isinstance(data, dict):
            return data
        problems.append(f"根节点不是对象: {path.name}")
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        problems.append(f"未能解析: {path.name}  {exc}")
    return {}


def load_all(base: Path, problems=None):
    if problems is None:
        problems = []
    nodes = {}
    for f in sorted(base.rglob("*.json*")):
        if f.suffix.lower() not in (".json", ".jsonc") or not f.is_file():
            continue
        for k, v in read_object(f, problems).items():
            if k in nodes:
                problems.append(f"节点重复: {nodes[k][1].name} / {f.name}  {k}")
            nodes[k] = (v, f)
    return nodes


# 只解析静态边，不把运行时锚点、参数占位符或坐标当作节点名。
def as_list(value):
    return value if isinstance(value, list) else [value]


def static_name(value):
    if not isinstance(value, str):
        return None
    name = value.removeprefix("[JumpBack]")
    if name.startswith(("[Anchor]", "@")) or re.search(r"\{[^{}]+\}", name):
        return None
    return name


def refs(v, fields=("next", "on_error", "interrupt")):
    out = []
    if isinstance(v, dict):
        for fld in fields:
            for value in as_list(v.get(fld, [])):
                if isinstance(value, dict) and fld in ("next", "on_error", "interrupt"):
                    value = None if value.get("anchor") else value.get("name")
                if (name := static_name(value)) is not None:
                    out.append(name)
    return out


def check_overrides(overrides, origin, nodes, problems):
    if not isinstance(overrides, dict):
        problems.append(f"覆盖配置不是对象: {origin}")
        return
    for name, patch in overrides.items():
        if (target := static_name(name)) is not None and target not in nodes:
            problems.append(f"覆盖目标不存在: {origin} -> {name}")
        check_links(patch, f"{origin}.{name}", nodes, problems)


def check_links(v, origin, nodes, problems):
    """只遍历协议定义的引用位置，不递归猜测任意 Custom 参数、文本或图片路径。"""
    if not isinstance(v, dict):
        problems.append(f"节点不是对象: {origin}")
        return
    for field in ("next", "on_error", "interrupt"):
        for item in as_list(v.get(field, [])):
            name = item.get("name") if isinstance(item, dict) else item
            if not isinstance(name, str) or not name.strip():
                problems.append(f"{field} 格式错误: {origin}")
    for field in ("next", "on_error", "interrupt", "any_of", "all_of", "roi",
                  "color_filter", "target", "begin", "end"):
        for name in refs(v, (field,)):
            if name and name not in nodes:
                problems.append(f"悬挂引用: {origin}.{field} -> {name}")
    for field in ("recognition", "action", "param", "any_of", "all_of", "swipes"):
        for child in as_list(v.get(field, [])):
            if isinstance(child, dict):
                check_links(child, f"{origin}.{field}", nodes, problems)
    # anchor 对象的值是具体跳转目标，空字符串用于清除。字符串或数组只声明锚点。
    if isinstance(v.get("anchor"), dict):
        for key, value in v["anchor"].items():
            name = static_name(value)
            if name and name not in nodes:
                problems.append(f"悬挂引用: {origin}.anchor.{key} -> {name}")
    # run_and_back 的选项可能只覆盖参数，保留原节点上的 custom_action。
    params = v.get("custom_action_param")
    if isinstance(params, dict) and (v.get("custom_action") == "run_and_back" or "pipe_over" in params):
        for name in refs(params, ("run", "back")):
            if name and name not in nodes:
                problems.append(f"悬挂引用: {origin}.run_and_back -> {name}")
        check_overrides(params.get("pipe_over", {}), f"{origin}.pipe_over", nodes, problems)


# 先合并主 PI 与 import 的名称，再校验跨文件选项和每个 case。
def check_interface(path, nodes, problems):
    main = read_object(path, problems)
    files = [(path, main)]
    for rel in as_list(main.get("import", [])):
        if not isinstance(rel, str) or not rel:
            problems.append(f"导入路径错误: {path.name}  {rel!r}")
            continue
        f = path.parent / rel
        files.append((f, read_object(f, problems)))
    options = {key for _, data in files for key in data.get("option", {})}
    tasks = {t.get("name") for _, data in files for t in data.get("task", [])}

    def check_config(config, origin):
        for key in as_list(config.get("option", [])):
            if not isinstance(key, str) or key not in options:
                problems.append(f"选项不存在: {origin} -> {key}")
        if "pipeline_override" in config:
            check_overrides(config["pipeline_override"], f"{origin}.pipeline_override", nodes, problems)

    check_config({"option": main.get("global_option", [])}, f"{path.name}  global_option")
    for f, data in files:
        for field in ("controller", "resource", "setting", "task"):
            for config in data.get(field, []):
                origin = f"{f.name}  {field}.{config.get('name')}"
                check_config(config, origin)
                if field == "task":
                    entry = config.get("entry")
                    if not isinstance(entry, str) or entry not in nodes:
                        problems.append(f"任务入口不存在: {origin} -> {entry}")
        for name, option in data.get("option", {}).items():
            origin = f"{f.name}  option.{name}"
            check_config(option, origin)
            for case in option.get("cases", []):
                check_config(case, f"{origin}.{case.get('name')}")
        for preset in data.get("preset", []):
            for task in preset.get("task", []):
                origin = f"{f.name}  preset.{preset.get('name')}.{task.get('name')}"
                if task.get("name") not in tasks:
                    problems.append(f"预设任务不存在: {origin}")
                check_config({"option": list(task.get("option", {}))}, origin)
    return len(tasks), len(options)


def check_nodes(local, allnodes, *, strict_empty=False):
    """返回实际问题和有明确用途的空节点。与文件读写分开，方便注入断路用例。"""
    problems = []
    known = {}
    jumpbacks = set()
    regular = set()
    # JobSetLoad 只读取识别结果，子节点来自实际引用，动作节点仍须有后继。
    world_probe = "无尽挑战_识别正赛世界"
    world_nodes = {world_probe, *refs(local.get(world_probe, ({}, None))[0], ("any_of",))}

    # 全局检查引用，仅无尽内部的边参与空 next 分类。
    for n, (v, f) in allnodes.items():
        check_links(v, f"{f.name}  {n}", allnodes, problems)
        if n not in local or not isinstance(v, dict):
            continue
        for item in as_list(v.get("next", [])):
            jump = item.get("jump_back") if isinstance(item, dict) else str(item).startswith("[JumpBack]")
            (jumpbacks if jump else regular).update(refs({"next": item}))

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
        elif (n == "无尽挑战_关闭神器界面" and n not in regular
              and not v.get("action") and v.get("recognition") == "TemplateMatch"):
            known[n] = "仅供启动面板和开战前识别关闭按钮"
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
    # 一次加载全部节点，避免无尽重复解析和重复报错。
    parser = argparse.ArgumentParser(description="检查全局节点和任务引用，以及无尽的反向分支和空 next")
    parser.add_argument("--strict-empty", action="store_true", help="无尽的所有空 next 都按问题报告")
    args = parser.parse_args()
    problems = []
    allnodes = load_all(PIPE, problems)
    local = {k: (v, f) for k, (v, f) in allnodes.items() if f.is_relative_to(PIPE / "endless_ref")}
    tasks, options = check_interface(ROOT / "assets" / "interface.json", allnodes, problems)
    if not local:
        problems.append("endless_ref 目录为空或不存在")
    issues, known = check_nodes(local, allnodes, strict_empty=args.strict_empty)
    problems.extend(issues)

    print(f"endless_ref 节点 {len(local)} / 全局 {len(allnodes)} / 任务 {tasks} / 选项 {options}")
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

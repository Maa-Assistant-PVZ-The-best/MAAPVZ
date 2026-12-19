"""Full Pipeline Node Index, Dependency Graph, and iOS Coverage Audit Tool."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter, deque
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

HERE = Path(__file__).resolve().parent
IOS_DIR = HERE.parent
ROOT = IOS_DIR.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ios.resource_adapter import _strip_json_comments, ResourceAdapter, Size
from ios.calibration import SECOND_PASS, reusable, measured

ASSETS = ROOT / "assets" if (ROOT / "assets/interface.json").is_file() else ROOT
ANDROID_PIPELINE_DIR = ASSETS / "resource" / "pipeline"
INTERFACE_PATH = ASSETS / "interface.json"
IOS_PIPELINE_DIR = IOS_DIR / "resources" / "pipeline"
IOS_PLATFORM_GUARD = IOS_DIR / "profiles" / "platform.json"
IOS_NODE_REGISTRY = IOS_DIR / "profiles" / "node_registry.json"
EVIDENCE_DIR = IOS_DIR / "evidence" / "universal"

GEOM_FIELDS = ("roi", "target", "begin", "end", "swipes")
OFFSET_FIELDS = ("roi_offset", "target_offset")

ANDROID_ONLY_KEYWORDS = (
    "渠道服",
    "悬浮球",
    "官服",
    "联想",
    "4399",
    "小米",
    "应用宝",
    "b服",
    "荣耀",
    "vivo",
    "九游",
    "OPPO",
    "好游快报",
    "百度",
    "360",
    "华为",
    "TapTap",
    "粘贴",
    "剪贴板",
)

ANDROID_ONLY_CUSTOM = {
    "PasteClipboard",
    "ShareClickLevelPublish",
    "CleanupMaafwBakLogs",
}

KNOWN_ADAPTED_CUSTOM = {
    "BatchSwipe",
    "SelectPlants",
    "JobSetLoad",
    "JobSetPlan",
    "JobSetStage",
    "JobSetFight",
    "JobSetAutoCount",
    "JobSetRestartTick",
    "run_and_back",
    "DayLatchReset",
    "DayLatchCheck",
    "returnOCR",
    "returnOCRReco",
    "PlantMatch",
    "ExpressionRecognition",
    "get_ui",
    "my_reco_222",
    "ResetOffset",
    "ResetAllOffsets",
    "OffsetClick_x",
    "OffsetClick_y",
    "ClickAndCount",
    "TakeCountScreenshot",
    "ResetPlantCount",
    "ResetCounts",
    "SaveScreenshot",
    "CreateYardOCRLevelID",
    "CreateYardInputLevelID",
    "OpenJobEditor",
}


def loads_jsonc(text: str) -> Any:
    """Parse JSONC (//, /* */ comments + trailing commas)."""
    cleaned = _strip_json_comments(text)
    cleaned = re.sub(r",(\s*[}\]])", r"\1", cleaned)
    return json.loads(cleaned)


def _strip_node_prefix(ref: str) -> str:
    for prefix in ("[JumpBack]", "[Anchor]"):
        if ref.startswith(prefix):
            return ref[len(prefix) :]
    return ref


def _extract_dsl_refs(dsl: str) -> List[str]:
    refs: List[str] = []
    for m in re.finditer(r"(?:ref|guard|watch|gateref):([^\s;]+)", dsl):
        chunk = m.group(1).split("@@")[0]
        for name in chunk.split("|"):
            name = name.strip()
            if name:
                refs.append(name)
    return refs


def load_interface_and_tasks() -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Load assets/interface.json and all imported task files."""
    if not INTERFACE_PATH.is_file():
        return [], {}
    iface = loads_jsonc(INTERFACE_PATH.read_text(encoding="utf-8"))
    tasks = list(iface.get("task", []))
    options: Dict[str, Any] = dict(iface.get("option", {}))
    for imp in iface.get("import", []):
        imp_path = (ASSETS / imp.lstrip("./")).resolve()
        if not imp_path.is_file():
            continue
        data = loads_jsonc(imp_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            tasks.extend(data.get("task", []))
            options.update(data.get("option", {}))
    return tasks, options


def load_android_nodes() -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """Scan all JSONC files under assets/resource/pipeline."""
    nodes: Dict[str, Dict[str, Any]] = {}
    errors: List[str] = []
    for path in sorted(ANDROID_PIPELINE_DIR.rglob("*.json")):
        rel = path.relative_to(ROOT).as_posix()
        try:
            data = loads_jsonc(path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"{rel}: {exc}")
            continue
        if not isinstance(data, dict):
            continue
        for node_name, body in data.items():
            if not isinstance(body, dict):
                continue
            nodes[node_name] = {
                "name": node_name,
                "source_file": rel,
                "body": body,
            }
    return nodes, errors


def load_ios_overrides() -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any], Dict[str, Dict[str, Any]]]:
    """Load ios/resources/pipeline/*.json, platform.json, and node_registry.json."""
    ios_nodes: Dict[str, Dict[str, Any]] = {}
    if IOS_PIPELINE_DIR.is_dir():
        for path in sorted(IOS_PIPELINE_DIR.glob("*.json")):
            if path.name.startswith("projected_"):
                continue
            rel = path.relative_to(ROOT).as_posix()
            data = loads_jsonc(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for name, body in data.items():
                    if isinstance(body, dict):
                        # 与 ResourceAdapter.build_overrides 一致：同名节点按字段合并
                        slot = ios_nodes.setdefault(name, {"file": rel, "body": {}})
                        slot["body"].update(body)
    platform_guard: Dict[str, Any] = {}
    if IOS_PLATFORM_GUARD.is_file():
        platform_guard = loads_jsonc(IOS_PLATFORM_GUARD.read_text(encoding="utf-8"))
    registry: Dict[str, Dict[str, Any]] = {}
    if IOS_NODE_REGISTRY.is_file():
        raw = loads_jsonc(IOS_NODE_REGISTRY.read_text(encoding="utf-8"))
        registry = raw.get("nodes", raw) if isinstance(raw, dict) else {}
    return ios_nodes, platform_guard, registry


def _collect_agent_dynamic_refs() -> Set[str]:
    """Scan agent/ Python files for referenced pipeline node names."""
    refs: Set[str] = set()
    for py_path in (ROOT / "agent").rglob("*.py"):
        txt = py_path.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r'["\']([\u4e00-\u9fffA-Za-z0-9_]+(?:_[\u4e00-\u9fffA-Za-z0-9_]+)+)["\']', txt):
            refs.add(m.group(1))
    return refs


def build_dependency_graph(
    android_nodes: Dict[str, Dict[str, Any]],
    ios_nodes: Dict[str, Dict[str, Any]],
    tasks: List[Dict[str, Any]],
    options: Dict[str, Any],
) -> Tuple[Dict[str, Set[str]], Dict[str, Set[str]], Set[str]]:
    """Build task reachability and anchor map across all task entries and options."""
    merged_bodies: Dict[str, Dict[str, Any]] = {
        k: dict(v["body"]) for k, v in android_nodes.items()
    }
    for k, v in ios_nodes.items():
        merged_bodies.setdefault(k, {}).update(v["body"])

    # Collect option overrides and disabled nodes re-enabled by options
    option_overrides: List[Dict[str, Any]] = []
    enabled_by_option: Set[str] = set()
    for opt in options.values():
        if not isinstance(opt, dict):
            continue
        top_ov = opt.get("pipeline_override")
        if isinstance(top_ov, dict):
            option_overrides.append(top_ov)
            for nname, nbody in top_ov.items():
                if isinstance(nbody, dict) and nbody.get("enabled") is True:
                    enabled_by_option.add(nname)
        for case in opt.get("cases", []):
            if not isinstance(case, dict):
                continue
            ov = case.get("pipeline_override")
            if isinstance(ov, dict):
                option_overrides.append(ov)
                for nname, nbody in ov.items():
                    if isinstance(nbody, dict) and nbody.get("enabled") is True:
                        enabled_by_option.add(nname)

    agent_refs = _collect_agent_dynamic_refs()
    node_tasks: Dict[str, Set[str]] = {k: set() for k in merged_bodies}
    global_anchors: Dict[str, Set[str]] = {}

    def _collect_anchors_into(body: Dict[str, Any], target_map: Dict[str, Set[str]]) -> List[Tuple[str, str]]:
        added: List[Tuple[str, str]] = []
        anc = body.get("anchor")
        if isinstance(anc, dict):
            for k, v in anc.items():
                if isinstance(v, str):
                    s = target_map.setdefault(k, set())
                    if v not in s:
                        s.add(v)
                        added.append((k, v))
        elif isinstance(anc, list):
            for k in anc:
                if isinstance(k, str):
                    target_map.setdefault(k, set())
        return added

    for body in merged_bodies.values():
        _collect_anchors_into(body, global_anchors)
    for ov in option_overrides:
        for nbody in ov.values():
            if isinstance(nbody, dict):
                _collect_anchors_into(nbody, global_anchors)

    # Extra option-level next overrides per node
    extra_next_by_node: Dict[str, List[Dict[str, Any]]] = {}
    for ov in option_overrides:
        for nname, nbody in ov.items():
            if isinstance(nbody, dict):
                extra_next_by_node.setdefault(nname, []).append(nbody)

    for task in tasks:
        tname = task.get("name", "")
        entry = task.get("entry")
        if not entry:
            continue
        q = deque([entry])
        t_ov = task.get("pipeline_override")
        if isinstance(t_ov, dict):
            for nname, nbody in t_ov.items():
                if isinstance(nbody, dict):
                    q.append(nname)
        seen: Set[str] = set()
        local_anchors: Dict[str, Set[str]] = {}
        pending_anchor_refs: Set[str] = set()

        def _neighbors_scoped(body: Dict[str, Any]) -> Iterable[str]:
            for k, v in _collect_anchors_into(body, local_anchors):
                if k in pending_anchor_refs and v not in seen:
                    yield v
            for field in ("next", "on_error", "interrupt"):
                vals = body.get(field)
                if isinstance(vals, str):
                    vals = [vals]
                if isinstance(vals, list):
                    for ref in vals:
                        if not isinstance(ref, str):
                            continue
                        if ref.startswith("[Anchor]"):
                            aname = ref[len("[Anchor]") :]
                            pending_anchor_refs.add(aname)
                            for target in local_anchors.get(aname, ()):
                                yield target
                        else:
                            yield _strip_node_prefix(ref)
            for field in ("any_of", "all_of"):
                vals = body.get(field)
                if isinstance(vals, list):
                    for item in vals:
                        if isinstance(item, str):
                            yield item
            for field in ("roi", "target"):
                val = body.get(field)
                if isinstance(val, str):
                    yield val
            cap = body.get("custom_action_param")
            if isinstance(cap, dict):
                if isinstance(cap.get("run"), str):
                    yield cap["run"]
                if isinstance(cap.get("通用重开节点"), str):
                    yield cap["通用重开节点"]
                if isinstance(cap.get("重开后回跳节点"), str):
                    yield cap["重开后回跳节点"]
                pipe_over = cap.get("pipe_over")
                if isinstance(pipe_over, dict):
                    for pn, pb in pipe_over.items():
                        yield pn
                        if isinstance(pb, dict):
                            yield from _neighbors_scoped(pb)
            elif isinstance(cap, str):
                for ref in _extract_dsl_refs(cap):
                    yield ref

        while q:
            cur = q.popleft()
            if cur in seen or cur not in merged_bodies:
                continue
            seen.add(cur)
            node_tasks.setdefault(cur, set()).add(tname)
            body = merged_bodies[cur]
            for nb in _neighbors_scoped(body):
                if nb not in seen:
                    q.append(nb)
            for ov_body in extra_next_by_node.get(cur, ()):
                for nb in _neighbors_scoped(ov_body):
                    if nb not in seen:
                        q.append(nb)

    # Also attach Agent dynamically referenced & Endless_ref nodes
    for ref in agent_refs:
        if ref in merged_bodies and not node_tasks.get(ref):
            if "无尽" in ref or "神器" in ref:
                node_tasks.setdefault(ref, set()).add("无尽挑战(beta)[Agent动态]")
    for nname, ninfo in android_nodes.items():
        if not node_tasks.get(nname):
            sf = ninfo["source_file"]
            if "endless_ref/" in sf.casefold() or nname in ("寻找植物_滑动", "滑回最顶上"):
                node_tasks.setdefault(nname, set()).add("无尽挑战(beta)[Agent动态]")

    return node_tasks, global_anchors, enabled_by_option


def _has_fixed_geom(body: Dict[str, Any]) -> List[str]:
    fields: List[str] = []
    for f in GEOM_FIELDS:
        val = body.get(f)
        if f in ("roi", "target") and isinstance(val, list) and len(val) >= 2:
            fields.append(f)
        elif f in ("begin", "end") and isinstance(val, list) and len(val) >= 2:
            fields.append(f)
        elif f == "swipes" and isinstance(val, list) and val:
            fields.append(f)
    for sub_key in ("all_of", "any_of"):
        sub = body.get(sub_key)
        if isinstance(sub, list):
            for item in sub:
                if isinstance(item, dict) and _has_fixed_geom(item):
                    fields.append(f"{sub_key}.geom")
                    break
    return fields


def classify_all_nodes(
    android_nodes: Dict[str, Dict[str, Any]],
    ios_nodes: Dict[str, Dict[str, Any]],
    platform_guard: Dict[str, Any],
    registry: Dict[str, Dict[str, Any]],
    node_tasks: Dict[str, Set[str]],
    enabled_by_option: Set[str],
) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    all_names = sorted(set(android_nodes.keys()) | set(ios_nodes.keys()))

    for name in all_names:
        a_info = android_nodes.get(name)
        i_info = ios_nodes.get(name)
        body = a_info["body"] if a_info else i_info["body"]
        source_file = a_info["source_file"] if a_info else i_info["file"]
        rec_type = body.get("recognition", "DirectHit")
        act_type = body.get("action", "DoNothing")
        geom_fields = _has_fixed_geom(body)
        offset_fields = [f for f in OFFSET_FIELDS if f in body]
        custom_act = body.get("custom_action")
        custom_rec = body.get("custom_recognition")
        reg = registry.get(name, {})
        if "投影" in reg.get("reason", ""):
            reg = {}  # a draft is not field evidence
        tasks_list = sorted(node_tasks.get(name, set()))
        guard_entry = platform_guard.get(name)
        option_override = name in enabled_by_option

        # Determine category & status strictly without inflating unverified geometry
        if guard_entry is not None and isinstance(guard_entry, dict) and guard_entry.get("enabled") is False:
            if any(kw in name for kw in ANDROID_ONLY_KEYWORDS) or custom_act in ANDROID_ONLY_CUSTOM:
                category = "E:platform_specific"
                status = reg.get("status", "unsupported")
                reason = reg.get("reason", "Android 渠道服/悬浮球/剪贴板专属，iOS 禁用")
            elif source_file.casefold().endswith("mini_tools/detection_order.json") or "/pipeline/dbug/" in source_file:
                category = "E:platform_specific"
                status = reg.get("status", "unsupported")
                reason = reg.get("reason", "原版已下架工具/调试专属节点，iOS 禁用")
            else:
                category = "E:platform_specific"
                status = reg.get("status", "adapted")
                reason = reg.get("reason", "iOS 安全护栏禁用（防误氪/防存档覆盖）")
            ios_loc = "ios/profiles/platform.json"
        elif custom_act in ANDROID_ONLY_CUSTOM:
            category = "E:platform_specific"
            status = reg.get("status", "unsupported")
            reason = reg.get("reason", f"依赖 Windows/Android 专属能力 ({custom_act})")
            ios_loc = reg.get("ios_override", "")
        elif guard_entry is None and i_info is None and any(kw in name for kw in ANDROID_ONLY_KEYWORDS):
            category = "E:platform_specific"
            status = reg.get("status", "unsupported")
            reason = reg.get("reason", "Android 渠道服/设备专属节点")
            ios_loc = reg.get("ios_override", "")
        elif i_info is not None:
            ibody = i_info["body"]
            # Check field-by-field completeness against Android fixed geometry
            missing_geom: List[str] = []
            replaced_by_composite = (
                ibody.get("recognition") in ("Or", "And")
                and any(
                    isinstance(ibody.get(ck), list)
                    and ibody[ck]
                    and all(
                        (isinstance(ch, str) and ch in ios_nodes)
                        or (isinstance(ch, dict) and ("roi" in ch or ch.get("recognition") == "DirectHit"))
                        for ch in ibody[ck]
                    )
                    for ck in ("any_of", "all_of")
                )
            )
            if a_info is not None:
                for gf in geom_fields:
                    if gf == "roi" and replaced_by_composite:
                        continue
                    if gf.endswith(".geom") and ("all_of" in ibody or "any_of" in ibody):
                        continue
                    if gf not in ibody:
                        missing_geom.append(gf)
            has_ios_res = "template" in ibody or "expected" in ibody or "lower" in ibody
            if missing_geom:
                category = "F:pending_calibration"
                status = "pending-calibration"
                reason = f"部分字段未完成适配，仍沿用 Android 坐标: {missing_geom}"
                ios_loc = i_info["file"]
            else:
                category = "C:ios_resource" if has_ios_res else "B:geometry"
                status = reg.get("status", "adapted")
                reason = reg.get("reason", "已在 iOS Pipeline 覆盖配置中完成适配")
                ios_loc = i_info["file"]
        elif guard_entry is not None:
            category = "B:geometry"
            status = reg.get("status", "adapted")
            reason = reg.get("reason", "已在 ios/profiles/platform.json 配置")
            ios_loc = "ios/profiles/platform.json"
        elif custom_act in KNOWN_ADAPTED_CUSTOM or custom_rec in KNOWN_ADAPTED_CUSTOM:
            category = "D:agent_platform"
            status = reg.get("status", "adapted")
            reason = reg.get("reason", f"Agent 扩展 ({custom_act or custom_rec})")
            ios_loc = reg.get("ios_override", "agent/")
        elif geom_fields:
            category = "F:pending_calibration"
            status = reg.get("status", "pending-calibration")
            reason = reg.get(
                "reason",
                f"含 Android 固定几何字段 {geom_fields}，尚缺真实 iOS 截图校准",
            )
            ios_loc = reg.get("ios_override", "")
        else:
            category = "A:reused"
            status = reg.get("status", "reused")
            reason = reg.get("reason", "无固定坐标或平台差异，直接复用原版节点")
            ios_loc = ""

        records.append(
            {
                "name": name,
                "source_file": source_file,
                "tasks": tasks_list,
                "reachable": bool(tasks_list),
                "recognition": rec_type,
                "action": act_type,
                "custom_action": custom_act or "",
                "custom_recognition": custom_rec or "",
                "geom_fields": geom_fields,
                "offset_fields": offset_fields,
                "option_re_enabled": option_override,
                "category": category,
                "status": status,
                "ios_override": ios_loc,
                "evidence": reg.get("evidence", ""),
                "reason": reason,
            }
        )
    return records


def summarize(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_status = Counter(r["status"] for r in records)
    by_cat = Counter(r["category"] for r in records)
    endless_recs = [r for r in records if any("无尽挑战" in t for t in r["tasks"])]
    endless_status = Counter(r["status"] for r in endless_recs)
    general_recs = [r for r in records if r["source_file"].casefold().startswith("assets/resource/pipeline/general_action/")]
    general_status = Counter(r["status"] for r in general_recs)
    task_stats: Dict[str, Dict[str, int]] = {}
    for r in records:
        for t in r["tasks"]:
            st = task_stats.setdefault(t, Counter())
            st["total"] += 1
            st[r["status"]] += 1
    return {
        "total_nodes": len(records),
        "unaudited_count": by_status.get("unaudited", 0),
        "by_status": dict(sorted(by_status.items())),
        "by_category": dict(sorted(by_cat.items())),
        "endless_total": len(endless_recs),
        "endless_by_status": dict(sorted(endless_status.items())),
        "general_total": len(general_recs),
        "general_by_status": dict(sorted(general_status.items())),
        "by_task": {k: dict(v) for k, v in sorted(task_stats.items())},
    }


def write_reports(records: List[Dict[str, Any]], summary: Dict[str, Any], parse_errors: List[str]) -> None:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    cov_json = EVIDENCE_DIR / "node_coverage.json"
    cov_csv = EVIDENCE_DIR / "node_coverage.csv"
    cov_md = EVIDENCE_DIR / "NODE_COVERAGE_REPORT.md"

    cov_json.write_text(
        json.dumps({"summary": summary, "parse_errors": parse_errors, "nodes": records}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    with cov_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "name",
                "source_file",
                "tasks",
                "reachable",
                "recognition",
                "action",
                "geom_fields",
                "category",
                "status",
                "ios_override",
                "evidence",
                "reason",
            ],
        )
        writer.writeheader()
        for r in records:
            writer.writerow(
                {
                    "name": r["name"],
                    "source_file": r["source_file"],
                    "tasks": ";".join(r["tasks"]),
                    "reachable": r["reachable"],
                    "recognition": r["recognition"],
                    "action": r["action"],
                    "geom_fields": ";".join(r["geom_fields"]),
                    "category": r["category"],
                    "status": r["status"],
                    "ios_override": r["ios_override"],
                    "evidence": r["evidence"],
                    "reason": r["reason"],
                }
            )

    lines = [
        "# MAAPVZ iOS 全量 Pipeline 节点覆盖率报告",
        "",
        "## 一、总体统计",
        "",
        f"- 原版 + iOS 节点总数：**{summary['total_nodes']}**（JSONC 解析错误：{len(parse_errors)}）",
        f"- 未审计节点数（`unaudited`）：**{summary['unaudited_count']}**",
        f"- 审计完成率：**{100.0 * (summary['total_nodes'] - summary['unaudited_count']) / max(1, summary['total_nodes']):.2f}%**",
        "",
        "### 按状态分布",
        "",
        "| 状态 | 数量 | 占比 |",
        "|---|---:|---:|",
    ]
    for st, cnt in summary["by_status"].items():
        pct = 100.0 * cnt / max(1, summary["total_nodes"])
        lines.append(f"| `{st}` | {cnt} | {pct:.1f}% |")

    lines += [
        "",
        "### 按适配类别分布",
        "",
        "| 类别 | 数量 |",
        "|---|---:|",
    ]
    for cat, cnt in summary["by_category"].items():
        lines.append(f"| `{cat}` | {cnt} |")

    lines += [
        "",
        "## 二、无尽挑战 & 通用节点统计",
        "",
        f"- 无尽可达节点总数：**{summary['endless_total']}** -> {summary['endless_by_status']}",
        f"- `General_action/` 节点总数：**{summary['general_total']}** -> {summary['general_by_status']}",
        "",
        "## 三、各任务覆盖明细",
        "",
        "| 任务 | 可达节点 | reused | adapted | verified-offline | verified-live | pending-calibration | unsupported |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for tname, st in summary["by_task"].items():
        lines.append(
            f"| {tname} | {st.get('total',0)} | {st.get('reused',0)} | {st.get('adapted',0)} | "
            f"{st.get('verified-offline',0)} | {st.get('verified-live',0)} | "
            f"{st.get('pending-calibration',0)} | {st.get('unsupported',0)} |"
        )

    pending_endless = [
        r for r in records if r["status"] == "pending-calibration" and any("无尽挑战" in t for t in r["tasks"])
    ]
    lines += [
        "",
        f"## 四、无尽可达但待实机校准节点清单（共 {len(pending_endless)} 个）",
        "",
        "| 节点名 | 来源文件 | 几何字段 | 说明 |",
        "|---|---|---|---|",
    ]
    for r in pending_endless:
        lines.append(
            f"| `{r['name']}` | `{r['source_file']}` | `{','.join(r['geom_fields'])}` | {r['reason']} |"
        )

    cov_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_audit(*, write_files: bool = True, check_upstream: bool = False) -> Tuple[List[Dict[str, Any]], Dict[str, Any], List[str], List[str]]:
    tasks, options = load_interface_and_tasks()
    android_nodes, parse_errors = load_android_nodes()
    ios_nodes, platform_guard, registry = load_ios_overrides()
    node_tasks, _, enabled_by_option = build_dependency_graph(android_nodes, ios_nodes, tasks, options)
    records = classify_all_nodes(android_nodes, ios_nodes, platform_guard, registry, node_tasks, enabled_by_option)
    size = Size(1558, 720)
    observed = measured(android_nodes, size)
    adapter = ResourceAdapter()
    resolved = adapter.task_overrides(android_nodes, size)
    gaps = {item["node"]: item["missing_fields"]
            for item in adapter.audit_task_overrides(list(android_nodes), android_nodes, resolved)}
    gaps.update(adapter.blocked_fields)
    for row in records:
        name = row["name"]
        if name in gaps:
            row.update(status="pending-calibration", category="F:pending_calibration",
                       geom_fields=gaps[name], reason="尚无适配 " + ", ".join(gaps[name]))
        elif name in observed:
            row.update(status="adapted", category="B:geometry", reason="已录入 1558×720 截图测量值",
                       ios_override="ios/profiles/measurements")
        elif name in adapter.mapping_basis:
            if not row["geom_fields"]:
                row["geom_fields"] = ["custom_action_param.ios_points"]
            row.update(status="adapted", category="B:geometry", reason=adapter.mapping_basis[name],
                       ios_override="ios/profiles/scene_mapping.json")
        elif name in adapter.nested_rois and "recognition" in resolved.get(name, {}):
            reason = "嵌套识别区域按战斗坐标表、左侧卡槽或居中弹窗定位"
            if name.startswith("神器_初始化_相机"):
                reason = "以神器按钮为原点，按葫芦面板升高比例换算相机选项"
            row.update(status="adapted", category="B:geometry", geom_fields=["recognition.param.roi"],
                       reason=reason, ios_override="ios/calibration.py")
        elif row["category"].startswith("F:"):
            if reusable(android_nodes[name]["body"]) and name not in ios_nodes and name not in platform_guard:
                row.update(status="adapted", category="B:geometry", reason="同高面板点击保持原搜索宽度，纯识别覆盖左右锚点，复用原版命中",
                           ios_override="ios/calibration.py")
            else:
                row.update(status="pending-calibration", reason="需真机核准 " + ", ".join(row["geom_fields"]))
    # Keep personal screenshots and raw device logs local. A recorded touch
    # applies only to the exact upstream node and the measured iOS override.
    for filename in ("yard_live.json", "palace_duel_live.json"):
        proof = EVIDENCE_DIR / filename
        if not proof.is_file():
            continue
        touches = json.loads(proof.read_text(encoding="utf8"))["node_sha256"]
        for row in records:
            name = row["name"]
            if name not in touches or name in gaps or name not in android_nodes:
                continue
            spec = [android_nodes[name]["body"], resolved.get(name, {})]
            digest = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()
            if digest == touches[name]:
                row.update(status="verified-live", reason=f"1558×720 真机执行，见 {filename}")
                if name in platform_guard:
                    row["ios_override"] = "ios/resource_adapter.py"
    summary = summarize(records)
    summary["blocked"] = len(gaps)
    summary["scene_mapped"] = len(adapter.mapping_basis.keys() - observed.keys())
    summary["frame_measurements"] = len(observed)

    upstream_issues: List[str] = []
    if check_upstream:
        for name, info in ios_nodes.items():
            if not name.startswith("iOS_") and name not in android_nodes:
                upstream_issues.append(f"iOS 覆盖节点在原版中不存在: {name} ({info['file']})")
        if parse_errors:
            upstream_issues.extend(parse_errors)
        if summary["unaudited_count"] > 0:
            upstream_issues.append(f"存在 {summary['unaudited_count']} 个未审计节点")

    if write_files:
        write_reports(records, summary, parse_errors)
    return records, summary, parse_errors, upstream_issues


def write_matrix(records, output, *, all_nodes=False):
    """Compare the original pending/blocked union with today's actual runtime gate."""
    adapter = ResourceAdapter()
    nodes, errors = load_android_nodes()
    if errors:
        raise ValueError(errors)
    resolved = adapter.task_overrides(nodes, Size(1558, 720))
    blocked = {item["node"]: item["missing_fields"]
               for item in adapter.audit_task_overrides(list(nodes), nodes, resolved)}
    blocked.update(adapter.blocked_fields)
    by_name = {r["name"]: r for r in records}
    with (EVIDENCE_DIR / "MXU_36a000a.csv").open(encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    # Preserve the immutable baseline columns, including the original counts.
    # New safety findings are additional rows, never retroactive baseline hits.
    include = by_name.keys() if all_nodes else blocked.keys() | adapter.mapping_basis.keys()
    for name in sorted(include - {row["node"] for row in rows}):
        source = by_name[name]["source_file"]
        rows.append(dict(node=name, source=source, module=Path(source).parts[3] if len(Path(source).parts) > 3 else Path(source).stem,
                         pending="0", blocked_fields=""))
    for r in rows:
        name = r["node"]
        current = by_name[name]
        disabled = resolved.get(name, {}).get("enabled") is False
        status = current["status"]
        group = "X" if disabled or status == "unsupported" else "B" if status == "pending-calibration" else "A"
        fields = blocked.get(name, [])
        if fields and group != "B":
            raise ValueError(f"阻断分类不一致 {name}")
        override = resolved.get(name, {})
        geometry = {key: override[key] for key in ("roi", "target", "begin", "end", "swipes", "all_of", "any_of")
                    if key in override}
        for key in ("recognition", "action"):
            part = override.get(key)
            if isinstance(part, dict) and "param" in part:
                geometry[key] = part["param"]
        if SECOND_PASS in override.get("next", []):
            geometry["second_swipes"] = resolved[SECOND_PASS]["swipes"]
        r.update(group=group, gate="|".join(fields), fields="|".join(current["geom_fields"]),
                 tasks="|".join(current["tasks"]), basis=current["reason"],
                 verification="平台禁用" if disabled else "平台不适用" if status == "unsupported"
                 else "已真机验证" if status == "verified-live"
                 else "未真机测试", implementation=current["ios_override"],
                 override_1558x720=json.dumps(geometry, ensure_ascii=False, separators=(",", ":")) if geometry else "")
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit all MAAPVZ pipeline nodes for iOS adaptation")
    parser.add_argument("--check-upstream", action="store_true", help="Fail if parse errors, unaudited nodes, or stale iOS overrides exist")
    parser.add_argument("--no-write", action="store_true", help="Do not write report files")
    parser.add_argument("--matrix", type=Path, help="输出 36a000a 基线对照表")
    parser.add_argument("--all-nodes", action="store_true", help="矩阵中附加原版所有节点")
    args = parser.parse_args()

    records, summary, parse_errors, issues = run_audit(write_files=not args.no_write, check_upstream=args.check_upstream)
    if args.matrix:
        write_matrix(records, args.matrix, all_nodes=args.all_nodes)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if parse_errors:
        print("Parse errors:", parse_errors, file=sys.stderr)
    if args.check_upstream and issues:
        print("Upstream check issues:", issues, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Compare every official ProjectInterface document with the generated iOS MXU package."""
import argparse
from copy import deepcopy
import json
from pathlib import Path, PurePosixPath
import subprocess

import jsonc

# These options remain byte-for-byte semantically identical on Android, where
# the stock actions work. Their visibility constraint is the only PI exception.
ANDROID_OPTIONS = {
    "渠道服": "Android channel packages, not the iOS bundle identifier",
    "自定义包名": "Android package intent, not the iOS bundle identifier",
    "绑定设备": "Android login binding branch; iOS login handoff is manual",
    "开始登录_关闭广告": "Android UI tree / overlay window",
    "关闭悬浮窗": "Android channel overlay window",
    "全局_存档覆盖进度": "iOS save replacement requires on-device manual confirmation",
}
ANDROID_TASKS = {"测试1": "Uncalibrated Android diagnostic OCR and Click ROI"}
HOST_ONLY = {"cleanup_maafw_bak_logs": "CleanupMaafwBakLogs"}
DEVICE_BOOTSTRAP = {"启动游戏_选择渠道服", "关闭游戏_选择渠道服"}
IOS = "iOS 真机"
EDITOR = "无尽挑战_编辑作业集"
ENDLESS = "无尽挑战_前置检查_ref"


def canonical_path(rel):
    path = PurePosixPath(rel)
    if path.is_absolute() or ".." in path.parts or "\\" in rel:
        raise ValueError(f"Unsafe PI import {rel!r}")
    return path.as_posix()


def read_project(read):
    docs = {}

    def visit(rel):
        rel = canonical_path(rel)
        if rel in docs:
            return
        body = jsonc.loads(read(rel))
        if not isinstance(body, dict):
            raise ValueError(f"Not a PI dictionary: {rel}")
        docs[rel] = body
        for child in body.get("import", []):
            visit(child)

    visit("interface.json")
    return docs


def disk_project(folder):
    return read_project(lambda rel: (Path(folder) / rel).read_text(encoding="utf-8-sig"))


def git_project(ref):
    def read(rel):
        return subprocess.check_output(
            ["git", "show", f"{ref}:assets/{rel}"]
        ).decode("utf-8-sig")

    return read_project(read)


def named(items):
    if isinstance(items, list) and items and all(isinstance(x, dict) and
            isinstance(x.get("name"), str) for x in items):
        data = {x["name"]: x for x in items}
        if len(data) == len(items):
            return data
    return None


def differences(base, actual, path=""):
    """Report exact missing/extra/changed fields, including nested cases and order."""
    here = path or "/"
    if base == actual:
        return
    if isinstance(base, dict) and isinstance(actual, dict):
        for k in sorted(base.keys() | actual.keys()):
            p = f"{path}/{k}"
            if k not in actual:
                yield p, "原版功能缺失", base[k], None
            elif k not in base:
                yield p, "iOS 新增但可能不必要的功能", None, actual[k]
            else:
                yield from differences(base[k], actual[k], p)
    elif (bm := named(base)) is not None and (am := named(actual)) is not None:
        if set(bm) == set(am) and list(bm) != list(am):
            yield here + "/@order", "原版行为被修改", list(bm), list(am)
        yield from differences(bm, am, path)
    else:
        yield here, "原版行为被修改", base, actual


def effective_options(docs):
    result = {}
    for doc in docs.values():
        result.update(doc.get("option", {}))
    return result


def feature_links(docs):
    """Return every task→option→case→nested option path (including global settings)."""
    options = effective_options(docs)
    root = docs["interface.json"]
    global_options = list(dict.fromkeys(root.get("global_option", []) + [
        opt for cfg in root.get("setting", []) for opt in cfg.get("option", [])
    ]))
    links = {}

    def walk(task, key, path, seen):
        if key in seen:
            raise ValueError(f"Cycle: {task}/{path}/{key}")
        p = path + (key,)
        val = options[key]
        links[(task, *p)] = {k: v for k, v in val.items() if k != "cases"}
        for case in val.get("cases", []):
            c = p + ("case:" + case["name"],)
            links[(task, *c)] = case
            for child in case.get("option", []):
                walk(task, child, c, seen | {key})
        for child in val.get("option", []):
            walk(task, child, p, seen | {key})

    for doc in docs.values():
        for task in doc.get("task", []):
            name = task["name"]
            links[(name,)] = task
            for key in dict.fromkeys([*global_options, *task.get("option", [])]):
                walk(name, key, (), set())
    return links


def expected_project(official, observed):
    result = deepcopy(official)
    root = result["interface.json"]
    actual = observed["interface.json"]
    android = [ctrl["name"] for ctrl in root["controller"] if ctrl["type"].lower() == "adb"]
    candidates = [x for x in actual.get("controller", []) if x.get("name") == IOS]
    ctrl = {"name": IOS, "type": "IOS", "ios": {"connection": "USB"},
            "display_short_side": 720, "icon": root["icon"],
            "attach_resource_path": ["./ios/resources", "./ios/mxu"]}
    if candidates and candidates[0].get("ios", {}).get("config", {}).get("normalize_scaled_video") is True:
        ctrl["ios"]["config"] = {"normalize_scaled_video": True}
    root["controller"].append(ctrl)
    # Windows MXU host formatting, not an iOS task/option exception.
    root["agent"]["child_exec"] = "./python/python.exe"
    root["agent"]["child_args"] = ["-X", "utf8", "-u", "./agent/main.py"]
    root["agent"].pop("debug_session", None)
    if "version" in actual:
        root["version"] = actual["version"]
        root["title"] = f"MaaPVZ {root['version']} | 植物大战僵尸2小助手"
    for doc in result.values():
        for task in doc.get("task", []):
            if task["entry"] in ANDROID_TASKS:
                task["controller"] = android
        for name, option in doc.get("option", {}).items():
            if name in ANDROID_OPTIONS:
                option["controller"] = android
    return result


def audit(official, observed):
    expected = expected_project(official, observed)
    changes = list(differences(expected, observed))
    if not changes:
        # Check references are traversable, not just a top-level count.
        links = feature_links(official)
        assert set(links) == set(feature_links(observed))
    return changes


def check_package_nodes(package, official):
    engine = package / "ios/mxu/pipeline/entry.json"
    overlay = jsonc.loads(engine.read_text(encoding="utf-8"))
    nodes = {}
    for f in sorted((package / "resource/pipeline").rglob("*.json")):
        body = jsonc.loads(f.read_text(encoding="utf-8-sig"))
        if isinstance(body, dict):
            nodes.update(body)
    failures = []

    def fail(path, before, after):
        failures.append((path, "原版行为被修改", before, after))

    for doc in official.values():
        for task in doc.get("task", []):
            e = task["entry"]
            raw = nodes.get(e, {})
            hd = overlay.get(e, {})
            if not raw:
                failures.append((e, "原版功能缺失", "base pipeline entry", None))
            if e in ANDROID_TASKS:
                continue
            if e in HOST_ONLY:
                if raw.get("custom_action") != HOST_ONLY[e] or hd:
                    fail(e, HOST_ONLY[e], {"base": raw, "ios": hd})
                continue
            if hd.get("custom_action") != "IOSPrepare" or hd.get("action") != "Custom":
                fail(e, "iOS device bootstrap", hd)
            if e not in DEVICE_BOOTSTRAP:
                # Do not silently replace a newly-added upstream action, next, or timeout path.
                if raw.get("action", "DoNothing") != "DoNothing" or set(hd) != {"action", "custom_action"}:
                    fail(e, {"upstream_noop": raw.get("action","DoNothing"),
                             "ios_fields": ["action","custom_action"]}, hd)
    if nodes.get(EDITOR, {}).get("custom_action") != "OpenJobEditor" or EDITOR in overlay:
        fail(EDITOR, "upstream OpenJobEditor; no iOS overlay", overlay.get(EDITOR, nodes.get(EDITOR)))
    if not (package / "game_assist_tools/endless_setup/pvz.py").is_file():
        failures.append(("OpenJobEditor/pvz.py", "原版功能缺失", "stock Flask editor", None))
    if not (package / "game_assist_tools/endless_setup/static/index.html").is_file():
        failures.append(("OpenJobEditor/static/index.html", "原版功能缺失", "stock web entry", None))
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    baseline = parser.add_mutually_exclusive_group(required=True)
    baseline.add_argument("--reference", type=Path, help="Unmodified upstream PI assets directory")
    baseline.add_argument("--upstream-ref", help="Read Git blobs directly; no additional checkout")
    parser.add_argument("--package", required=True, type=Path)
    args = parser.parse_args()
    ref = disk_project(args.reference) if args.reference else git_project(args.upstream_ref)
    got = disk_project(args.package)
    problems = audit(ref, got) + check_package_nodes(args.package, ref)
    for problem in problems:
        print(json.dumps(problem, ensure_ascii=False))
    if problems:
        return 1
    paths = feature_links(ref)
    n = sum(len(d.get("task", [])) for d in ref.values())
    print(f"Interface parity OK: {n} tasks, {len(effective_options(ref))} named options, "
          f"{len(paths)-n} task-to-option/case paths, {len(ref)} PI documents")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

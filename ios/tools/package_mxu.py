"""Add iOS to the existing Windows MXU distribution, keeping PI tasks intact."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

import jsonc

ROOT = Path(__file__).resolve().parents[2]
IOS = ROOT / "ios"
OUTPUT = ROOT / "install-mxu"
CONTROLLER = "iOS 真机"
ANDROID_ONLY = {"渠道服", "全局_存档覆盖进度", "绑定设备", "开始登录_关闭广告", "关闭悬浮窗", "自定义包名"}


def write_json(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")


def package(dest=OUTPUT, *, local_jobs=None, native_ios_dll=None, native_ios_sha256=None):
    dest = Path(dest)
    if bool(native_ios_dll) != bool(native_ios_sha256):
        raise ValueError("原生 iOS DLL 与 SHA-256 必须一起提供")
    native_bytes = None
    dll_rel = (
        Path("maafw/MaaIOSControlUnit.dll"),
        Path("python/Lib/site-packages/maa/bin/MaaIOSControlUnit.dll"),
    )
    if native_ios_dll:
        if dest.resolve() == OUTPUT.resolve():
            raise ValueError("请在独立且未运行的 MXU 目录中打包原生 DLL")
        marker = dest / "python/Lib/site-packages/maafw-5.16.1.dist-info/METADATA"
        if not marker.is_file() or not all((dest / rel).is_file() for rel in dll_rel):
            raise ValueError("目标必须具有 MaaFramework 5.16.1 原生与 Python 两个 iOS 模块")
        if not re.fullmatch(r"[0-9A-Fa-f]{64}", native_ios_sha256):
            raise ValueError("原生 DLL SHA-256 格式不正确")
        native_bytes = Path(native_ios_dll).read_bytes()
        if not native_bytes.startswith(b"MZ") or hashlib.sha256(native_bytes).hexdigest() != native_ios_sha256.lower():
            raise ValueError("原生 iOS DLL 内容或 SHA-256 不匹配")

    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "agent"))
    jobs = dest / "jobs"
    if local_jobs is not None:
        # Explicit local build only. Never replace a selection or a saved job.
        source = Path(local_jobs)
        if not (source / "current.json").is_file():
            raise ValueError("未找到本地作业集选择文件")
        jobs.mkdir(exist_ok=True)
        for path in sorted(source.glob("*.json"), key=lambda p: p.name == "current.json"):
            target = jobs / path.name
            if not target.exists() and not path.is_symlink():
                content = path.read_bytes()
                with target.open("xb") as stream:
                    stream.write(content)
                if target.read_bytes() != content:
                    raise IOError(f"作业集复制校验失败 {target}")
    if any((dest / "ios/resources/pipeline").glob("projected_*.json")):
        raise ValueError("目标包已有未审核的投影文件，请使用干净的打包目录")
    interface = dest / "interface.json"
    pi = jsonc.loads(interface.read_text(encoding="utf-8"))
    controllers = [c for c in pi["controller"] if c["name"] != CONTROLLER]
    android = [c["name"] for c in controllers if c["type"].lower() == "adb"]
    if not android:
        raise ValueError("缺少原版 ADB 控制器")
    pi["controller"] = controllers + [{
        "name": CONTROLLER, "type": "IOS", "ios": {"connection": "USB", **(
            {"config": {"normalize_scaled_video": True}} if native_bytes else {})},
        "display_short_side": 720, "icon": pi["icon"],
        "attach_resource_path": ["./ios/resources", "./ios/mxu"],
    }]
    pi["agent"]["child_args"] = ["-X", "utf8", "-u", "./agent/main.py"]
    shutil.copytree(ROOT / "agent", dest / "agent", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("*.pyc", "__pycache__", "debug"))
    for name in ("profiles", "resources", "geometry", "scenes"):
        shutil.copytree(IOS / name, dest / "ios" / name, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("projected_*.json", "*.bak", "*.pyc", "__pycache__"))
    for name in ("runner.py", "interface.py", "config.json", "device.py", "controller.py",
                 "tasks.py", "resource_adapter.py", "task_outcomes.py", "training_menu.py",
                 "calibration.py", "daily_wood.py", "yard_share.py", "tools/audit_ios_nodes.py"):
        target = dest / "ios" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(IOS / name, target)
    # Only iOS loads this bundle. Reuse the original entry nodes and their PI next lists.
    overlay = json.loads((IOS / "profiles/platform.json").read_text(encoding="utf-8"))
    prepare = {"action": "Custom", "custom_action": "IOSPrepare"}
    for key in ("启动游戏_选择渠道服", "关闭游戏_选择渠道服"):
        overlay[key] = {field: overlay[key][field]
                        for field in ("next", "timeout", "on_error") if field in overlay[key]}
    # Traverse PI imports and inherit every task, option and case as-is.
    # Only amend the Android capabilities listed above and the upstream debug probe.
    seen = set()

    def adapt(document):
        changed = False
        for task in document.get("task", []):
            entry = task["entry"]
            if entry == "测试1":
                task["controller"] = android
                changed = True
            elif entry != "cleanup_maafw_bak_logs":
                overlay[entry] = {**overlay.get(entry, {}), **prepare}
        options = document.get("option", {})
        for name in ANDROID_ONLY.intersection(options):
            options[name]["controller"] = android
            changed = True
        for rel in document.get("import", []):
            path = (dest / rel).resolve()
            if not path.is_relative_to(dest.resolve()):
                raise ValueError(f"Interface 导入路径越界：{rel}")
            if path in seen:
                continue
            seen.add(path)
            fragment = jsonc.loads(path.read_text(encoding="utf-8"))
            if adapt(fragment):
                write_json(path, fragment)
        return changed

    adapt(pi)
    write_json(dest / "ios/mxu/pipeline/entry.json", overlay)
    write_json(interface, pi)
    if native_bytes:
        for rel in dll_rel:
            target = dest / rel
            target.write_bytes(native_bytes)
            if hashlib.sha256(target.read_bytes()).hexdigest() != native_ios_sha256.lower():
                raise OSError(f"原生 DLL 写入校验失败：{rel}")
        cfg = dest / "ios/config.json"
        data = json.loads(cfg.read_text(encoding="utf-8"))
        data["controller"]["normalize_scaled_video"] = True
        write_json(cfg, data)
        write_json(dest / "ios/native-runtime.json", {
            "maafw": "5.16.1", "upstream_commit": "ea944bd7b75f649851dc4807295966b3676bc821",
            "sha256": native_ios_sha256.lower(), "paths": [rel.as_posix() for rel in dll_rel],
            "normalize_scaled_video": True, "patch": "ios/native/MaaFramework-v5.16.1-normalize-scaled-video.patch",
        })
    print(f"[iOS] 已适配 {len(pi['task'])} 个原版入口的控制器配置", file=sys.stderr)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dest", type=Path, default=OUTPUT)
    parser.add_argument("--local-jobs", type=Path, help="仅用于本机验收包，禁止分发个人作业")
    parser.add_argument("--native-ios-dll", type=Path, help="从 ios/native 补丁构建的 iOS 控制器")
    parser.add_argument("--native-ios-sha256", help="选定原生模块的 SHA-256")
    args = parser.parse_args()
    package(args.dest, local_jobs=args.local_jobs, native_ios_dll=args.native_ios_dll,
            native_ios_sha256=args.native_ios_sha256)

"""作业集网页和启动器共用的本机服务版本检查。"""

# 网页文件刷新即可生效，已导入的 Python 模块必须比较启动时的版本。
import hashlib
import json
import os
import sys
from http.client import HTTPConnection, HTTPException
from pathlib import Path

AUTO_PLAY_PATH = "/auto-play"


def editor_revision(directory):
    directory = Path(directory).resolve()
    agent = directory.parent.parent / "agent"
    stamp = hashlib.sha256(os.fsencode(os.path.normcase(str(directory))))
    # 实现可能从兼容入口移到子包，按模块的相对路径和内容识别版本。
    # 网页静态文件按请求读取，不需要为 JS、图片或用户配置变化重启服务。
    root = agent.parent
    files = list(directory.glob("*.py"))
    for package in (agent / "actions", agent / "jobset", agent / "select_plant"):
        files.extend(package.rglob("*.py"))
    for path in sorted(files, key=lambda p: p.as_posix()):
        if path.is_file() and not path.is_symlink():
            stamp.update(path.relative_to(root).as_posix().encode("utf-8"))
            stamp.update(hashlib.sha256(path.read_bytes()).digest())
    return stamp.hexdigest()


# 仅在启动器核实过 PID 后尝试识别没有自动打关接口的旧版无尽编辑器。
def running_revision(host="127.0.0.1", port=5000, timeout=1.0, *, verify_legacy=False):
    """确认是本项目的旧服务返回空串，无法确认服务身份时返回 None。"""
    def get_json(path):
        conn = HTTPConnection(host, port, timeout=timeout)
        try:
            conn.request("GET", path)
            response = conn.getresponse()
            data = json.loads(response.read()) if response.status == 200 else None
            return response.status, data if isinstance(data, dict) else {}
        finally:
            conn.close()

    try:
        status, data = get_json(f"{AUTO_PLAY_PATH}/api")
        if status == 404 and verify_legacy:
            # 404 本身不能证明是旧服务。核对两个只读接口，不访问用户作业或调用关服接口。
            _, data = get_json("/coords")
            coords = data.get("coords")
            keys = {"种植物_初始化_第一个槽位", "种植物_初始化_第八个槽位", "神器_初始化_神器位置"}
            if data.get("status") != "success" or not isinstance(coords, dict) or not keys <= coords.keys():
                return None
            _, data = get_json("/artifacts")
            items = data.get("artifacts")
            if (data.get("status") == "success" and isinstance(items, list)
                    and any(isinstance(a, dict) and a.get("en") == "artifact_arcade"
                            and a.get("name") == "街机神器" and isinstance(a.get("has_img"), bool)
                            and isinstance(a.get("bodytypes"), list) for a in items)):
                return ""
            return None
        if (status == 200 and isinstance(data.get("examples"), dict)
                and {"simple", "script"} <= data["examples"].keys()
                and {"jobs", "current", "worlds", "plants"} <= data.keys()):
            version = data.get("editorRevision", "")
            return version if isinstance(version, str) else None
    except (HTTPException, OSError, ValueError, RecursionError):
        pass
    return None


# 仅在启动器已经核实 PID 后调用，探测失败时不终止进程。
def can_reuse_editor(host, port, directory):
    version = running_revision(host, port, verify_legacy=True)
    if version is None:
        print(f"[pvz] 无法确认端口 {port} 上的是 MaaPvz 作业集服务，未关闭任何进程。"
              "请检查端口占用，若旧版编辑器仍在运行，请先关闭它再重试。", file=sys.stderr, flush=True)
        raise SystemExit(2)
    return version == editor_revision(directory)

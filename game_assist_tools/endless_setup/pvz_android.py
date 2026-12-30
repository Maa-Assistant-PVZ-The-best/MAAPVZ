#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pvz_android.py
适配安卓端的python环境
"""

import json
import os
import re
import signal
import socket
import sys
import threading
import time

from flask import Flask, abort, jsonify, request, send_from_directory, url_for

# 以脚本所在目录为基准
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

# 项目根 = endless_setup/../..;可用环境变量 MAAPVZ_DIR 覆盖
PROJECT_DIR = os.environ.get("MAAPVZ_DIR", os.path.dirname(os.path.dirname(BASE_DIR)))


if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)
from agent.jobset import storage as job_store
from agent.jobset.editor_service import can_reuse_editor
from agent.select_plant.catalog import annotate_plant_templates
from game_assist_tools.endless_setup.auto_play import register_auto_play
from game_assist_tools.endless_setup.endless_jobs import register_endless_jobs

RESOURCE_DIR = str(job_store.resource_dir_for(PROJECT_DIR))
JOBS_DIR = str(job_store.jobs_dir_for(os.path.abspath(PROJECT_DIR), job_store.is_android()))
LEGACY_JOBS_DIRS = job_store.legacy_jobs_dirs(PROJECT_DIR)

app = Flask(__name__, static_folder=STATIC_DIR)
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")


@app.after_request
def _no_cache(resp):
    """静态资源一律禁缓存。"""
    resp.headers["Cache-Control"] = "no-store, must-revalidate"
    resp.headers["Pragma"] = "no-cache"
    return resp


register_auto_play(app, lambda: JOBS_DIR)
register_endless_jobs(app, lambda: JOBS_DIR)


def migrate_legacy_jobs():
    return job_store.migrate_legacy_jobs(JOBS_DIR, sources=LEGACY_JOBS_DIRS)


@app.route("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.route("/save_config", methods=["POST"])
def save_config():
    try:
        data = request.get_json()
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        return jsonify({"status": "success", "msg": "已保存"})
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 500


# ================= 作业集（JobSet）API =================

# 仅无尽局外 80 选卡按品质目录扫描。
PLANT_ENDLESS_DIR = os.path.join(
    RESOURCE_DIR, "image", "general", "plant", "plant_ref_endless"
)
PLANT_QUALITY_FOLDER = {
    "橙": "orange_card",
    "紫": "purple_card",
    "蓝": "blue_card",
    "绿": "green_card",
    "白": "white_card",
}


def _scan_plant_dir(root, rarity=None, en=None):
    """扫描模板，记录每株首选 PNG 相对路径和皮肤夹图片数。取单图时只查对应植物。"""
    out = {}
    for q, folder in PLANT_QUALITY_FOLDER.items():
        if rarity is not None and rarity != q:
            continue
        qdir = os.path.join(root, folder)
        if not os.path.isdir(qdir) or os.path.islink(qdir):
            continue
        images, subs = {}, {}
        with os.scandir(qdir) as entries:
            for entry in entries:
                name = entry.name.lower()
                if en is not None and name not in (en, en + ".png"):
                    continue
                if name.endswith(".png") and entry.is_file(follow_symlinks=False):
                    images[name[:-4]] = folder + "/" + entry.name
                elif entry.is_dir(follow_symlinks=False):
                    with os.scandir(entry.path) as files:
                        pngs = sorted(f.name for f in files if f.name.lower().endswith(".png")
                                      and f.is_file(follow_symlinks=False))
                    subs[name] = len(pngs)
                    if pngs:
                        images.setdefault(name, folder + "/" + entry.name + "/" + pngs[0])
        out[q] = {"images": images, "subs": subs}
    return out


def _dir_has_img(info, en):
    return bool(en and en in info.get("images", {}))


def _load_plants_json():
    """读植物清单 data/plants.json（唯一真源）。

    ★ 2026-12-11 迁移：从 static/plants.json 搬到 static/data/，旧文件已删除。
      加新植物 = 往 data/plants.json 加一条 + 放一张 static/plant/<en>.webp，不改代码。
    两种结构都认：[...] 或 {"plants": [...]}。
    """
    path = os.path.join(STATIC_DIR, "data", "plants.json")
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    plants = raw.get("plants") if isinstance(raw, dict) else raw
    return plants if isinstance(plants, list) else []


@app.route("/plants/endless/<en>.png")
def plant_endless_image(en):
    """URL 只接收清单内的植物名，品质和实际文件名均由服务端确定。"""
    if not re.fullmatch(r"[a-z0-9_]+", en):
        abort(404)
    rarity = next((str(p.get("rarity", "")).strip() for p in _load_plants_json()
                   if str(p.get("en") or "").strip().lower() == en), "")
    if rarity not in PLANT_QUALITY_FOLDER:
        abort(404)
    info = _scan_plant_dir(PLANT_ENDLESS_DIR, rarity, en).get(rarity, {})
    rel = info.get("images", {}).get(en)
    if not rel:
        abort(404)
    root = os.path.realpath(PLANT_ENDLESS_DIR)
    path = os.path.normpath(os.path.join(root, rel))
    if os.path.normcase(os.path.realpath(path)) != os.path.normcase(path):
        abort(404)
    return send_from_directory(root, rel, mimetype="image/png")


@app.route("/plants", methods=["GET"])
def list_plants():
    try:
        plants = _load_plants_json()
        # 局内绿幕模板与局外 80 选卡独立判断。
        annotate_plant_templates(plants)
        scan_e = _scan_plant_dir(PLANT_ENDLESS_DIR)
        for pl in plants:
            rarity = str(pl.get("rarity", "")).strip()
            en = str(pl.get("en") or "").strip().lower()
            pl["has_img_endless"] = _dir_has_img(scan_e.get(rarity) or {}, en)
            pl["img_endless"] = url_for("plant_endless_image", en=en) if pl["has_img_endless"] else ""
        return jsonify({"status": "success", "plants": plants})
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 500


# ---- 神器识别图目录 ----
GOD_VESSEL_DIR = os.path.join(RESOURCE_DIR, "image", "general", "god_vessel")


@app.route("/artifacts", methods=["GET"])
def list_artifacts():
    try:
        # ★ 2026-12-10：清单迁到 static/data/artifact.json（新结构 {"artifacts": [...]}）。
        #   旧 static/artifacts.json 留作兜底；两者都按「取 artifacts 数组」处理。
        arts = []
        for rel in ("data/artifact.json", "artifacts.json"):
            path = os.path.join(STATIC_DIR, *rel.split("/"))
            if not os.path.isfile(path):
                continue
            with open(path, encoding="utf-8") as f:
                raw = json.load(f)
            arts = raw.get("artifacts") if isinstance(raw, dict) else raw
            if isinstance(arts, list):
                break
            arts = []
        if not isinstance(arts, list):
            arts = []
        for a in arts:
            en = str(a.get("en") or "").strip()
            adir = os.path.join(GOD_VESSEL_DIR, en)
            has = False
            if en and os.path.isdir(adir):
                has = any(
                    fn.lower().endswith(".png")
                    and os.path.isfile(os.path.join(adir, fn))
                    for fn in os.listdir(adir)
                )
            a["has_img"] = has
            bdir = os.path.join(adir, "bodytype")
            bts = []
            if os.path.isdir(bdir):
                bts = sorted(
                    fn[:-4]
                    for fn in os.listdir(bdir)
                    if fn.lower().endswith(".png")
                    and os.path.isfile(os.path.join(bdir, fn))
                )
            a["bodytypes"] = bts
        return jsonify({"status": "success", "artifacts": arts})
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 500


COORDS_FILE = os.path.join(PROJECT_DIR, "agent", "assets", "resource", "coords.json")


@app.route("/coords", methods=["GET"])
def list_coords():
    try:
        with open(COORDS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
        return jsonify({"status": "success", "coords": data})
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e), "coords": {}}), 500


@app.route("/shutdown", methods=["POST"])
def shutdown():
    threading.Timer(0.4, os._exit, args=(0,)).start()
    return jsonify({"status": "success", "msg": "后端进程已关闭"})


# ============================================================
# PID 文件与端口接管（Android / POSIX 版）
# ============================================================


def _pidfile_path() -> str:
    env = os.environ.get("MAA_PVZ_EDITOR_PIDFILE")
    if env:
        return env
    home = os.environ.get("HOME")
    if home:
        return os.path.join(home, ".maapvz_pvz_editor.pid")
    return os.path.join(BASE_DIR, ".maapvz_pvz_editor.pid")


PID_FILE = _pidfile_path()
MY_ROOT = os.path.dirname(os.path.abspath(__file__))


def _read_pid_file():
    """-> (pid, root)；旧格式只有 pid 时 root=None。"""
    try:
        with open(PID_FILE, "r", encoding="utf-8") as f:
            parts = f.read().strip().split("|", 1)
        pid = int(parts[0])
        root = parts[1] if len(parts) > 1 else None
        return pid, root
    except Exception:
        return None, None


def _write_pid_file():
    try:
        with open(PID_FILE, "w", encoding="utf-8") as f:
            f.write(f"{os.getpid()}|{MY_ROOT}")
    except Exception as e:
        # 与 pvz.py 一致：警告里不要带 emoji，GBK 控制台 encode 不了
        print(f"[pvz] !! PID 标记文件写入失败（{PID_FILE}）：{e}", flush=True)


def _pid_alive(pid: int) -> bool:
    """os.kill(pid, 0) 判活；PermissionError 视为活着（不同 uid）。"""
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return False


def _pid_cmdline(pid: int) -> str:
    """读 /proc/<pid>/cmdline（Linux/Android 通用）。"""
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return (
                f.read().replace(b"\0", b" ").decode("utf-8", errors="replace").strip()
            )
    except Exception:
        return ""


def _looks_like_editor(pid: int) -> bool:
    """PID 文件可能指向被系统复用的 PID；/proc 校验避免误杀无关进程。"""
    cmd = _pid_cmdline(pid)
    if not cmd:
        # /proc 不可读（权限或非 Linux）：保守视为编辑器
        return True
    low = cmd.lower()
    return any(tag in low for tag in ("pvz.py", "pvz_android.py", "endless_setup"))


def _kill_and_wait(
    pid: int, try_bind, sigterm_wait: float = 5.0, sigkill_wait: float = 3.0
) -> bool:
    """SIGTERM 等 sigterm_wait；不走就 SIGKILL 再等 sigkill_wait。

    成功让端口释放返回 True；否则 False。
    """
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return try_bind()
    except PermissionError:
        print(f"[pvz] 无权限 SIGTERM {pid}（不同 uid），跳过", flush=True)
        return try_bind()
    except Exception as e:
        print(f"[pvz] SIGTERM {pid} 失败: {e}", flush=True)

    deadline = time.time() + sigterm_wait
    while time.time() < deadline:
        if try_bind():
            return True
        time.sleep(0.2)

    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        return try_bind()
    except PermissionError:
        print(f"[pvz] 无权限 SIGKILL {pid}（不同 uid）", flush=True)
        return try_bind()
    except Exception as e:
        print(f"[pvz] SIGKILL {pid} 失败: {e}", flush=True)

    deadline = time.time() + sigkill_wait
    while time.time() < deadline:
        if try_bind():
            return True
        time.sleep(0.2)
    return False


def _ensure_port_free(host: str, port: int, reuse: bool = False) -> None:
    """启动前确认端口可用；被占时按「自己人」规则接管或复用。

    Android 版：
      - 端口空闲 -> 直接返回
      - 端口被占：
        · PID 文件记录在案、进程活着、/proc 校验通过、--reuse 且同目录同版本
          -> 退出 0（复用）
        · PID 文件记录在案、进程活着、/proc 校验通过、其他情况
          -> SIGTERM → SIGKILL 接管
        · 无 PID 记录 / 进程已死 / 校验不过
          -> 不猜测，报错退出（需手动处理）
    """

    def _try_bind() -> bool:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False
        finally:
            s.close()

    if _try_bind():
        return

    recorded, recorded_root = _read_pid_file()

    if recorded is not None and _pid_alive(recorded):
        if not _looks_like_editor(recorded):
            print(
                f"[pvz] PID {recorded} 已不是编辑器进程（可能 PID 复用），不杀。",
                flush=True,
            )
            print(f"       请手动处理：找到监听 {port} 的进程并 kill", flush=True)
            sys.exit(2)

        # 资源更新后不能复用仍加载旧接口的后台进程。
        if (
            reuse and can_reuse_editor(host, port, MY_ROOT)
            and recorded_root
            and os.path.normcase(recorded_root) == os.path.normcase(MY_ROOT)
        ):
            print(f"[pvz] 服务已在运行（PID {recorded}），复用", flush=True)
            sys.exit(0)

        print(
            f"[pvz] 端口 {port} 被上一个编辑器实例占用（PID {recorded}），关闭它以接管",
            flush=True,
        )
        if _kill_and_wait(recorded, _try_bind):
            return
        print(f"[致命] 已关闭旧实例但端口 {port} 仍未释放，启动失败", flush=True)
        sys.exit(2)

    print(
        f"[致命] 端口 {port} 被未知进程占用（PID 文件未记录或进程已退出），不自动杀。",
        flush=True,
    )
    print(f"       请手动处理：找到监听 {port} 的进程并 kill", flush=True)
    sys.exit(2)


if __name__ == "__main__":
    # 历史布局：<根>/resource/jobs（2026-09-30 起误放进资源目录）与
    # <根>/assets/resource/jobs。启动时迁到包外的新位置（安卓是 <pi>/../jobs，
    # 升级不会整棵替换），避免用户作业集被清空后无处可搬。
    try:
        _moved = migrate_legacy_jobs()
        if _moved:
            print(f"[jobset] 已从旧目录迁移 {_moved} 个作业集 -> {JOBS_DIR}")
    except Exception as _e:
        print(f"[jobset] 旧作业集迁移失败（不影响启动）: {_e}")

    _ensure_port_free("127.0.0.1", 5000, reuse=("--reuse" in sys.argv))
    _write_pid_file()
    # threaded=True：保存作业集要编译，单线程会阻塞 /save_job 之后的请求
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False, threaded=True)

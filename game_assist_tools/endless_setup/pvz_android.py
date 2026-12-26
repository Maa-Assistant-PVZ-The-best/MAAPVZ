#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pvz_android.py
适配安卓端的python环境
"""

import json
import os
import re
import shutil
import signal
import socket
import sys
import tempfile
import threading
import time

from flask import Flask, abort, jsonify, request, send_from_directory, url_for

# 以脚本所在目录为基准
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

# 项目根 = endless_setup/../..;可用环境变量 MAAPVZ_DIR 覆盖
PROJECT_DIR = os.environ.get("MAAPVZ_DIR", os.path.dirname(os.path.dirname(BASE_DIR)))


def _pick_resource_dir():
    """定位资源根目录，与 agent/jobset/engine.py 的 _pick_resource_dir 保持同一口径。

    - 发行包：<根>/resource/ 存在（MaaFramework 正式资源目录）-> 用它
    - 开发仓库：没有 <根>/resource/ -> 用 <根>/assets/resource/
    """
    packaged = os.path.join(PROJECT_DIR, "resource")
    if os.path.isdir(packaged):
        return packaged
    return os.path.join(PROJECT_DIR, "assets", "resource")


def _is_android():
    """是否跑在安卓端（与 agent/jobset/engine.py 的 _is_android 同一口径）。"""
    return (
        os.environ.get("MAA_JOB_EDITOR_ANDROID") == "1"
        or "ANDROID_ROOT" in os.environ
        or "ANDROID_DATA" in os.environ
        or (sys.platform.startswith("linux")
            and os.path.isfile("/system/build.prop"))
    )


def _jobs_dir_for(root, android=False):
    """作业集目录（用户数据）—— 与 agent/jobset/engine.py 的 jobs_dir_for 同一口径。

    ★ 必须落在「更新不会整棵替换」的位置，否则用户更新一次作业集就被清空：
      - 安卓（root = pi 解包树）：root/../jobs
        App 升级只整体替换包里带的根级条目（resource/、agent/ …），
        「设置里重新解压资源」更会整棵 pi 删了重解 —— 同级目录才活得下来。
      - 桌面发行包：root/jobs（包里没有 jobs/，差分更新不会动它）
      - 开发仓库：root/assets/resource/jobs（.gitignore 已排除）
    """
    if android:
        return os.path.join(os.path.dirname(os.path.abspath(root)), "jobs")
    if os.path.isdir(os.path.join(root, "resource")):
        return os.path.join(root, "jobs")
    return os.path.join(root, "assets", "resource", "jobs")


RESOURCE_DIR = _pick_resource_dir()
# 作业集目录；agent 端算法与此一致
JOBS_DIR = _jobs_dir_for(PROJECT_DIR, _is_android())
# 历史布局的作业集位置（老用户数据可能还躺在这儿，启动时迁到 JOBS_DIR）。
# 顺序 = 新 -> 旧。
LEGACY_JOBS_DIRS = [
    os.path.join(PROJECT_DIR, "resource", "jobs"),             # 2026-09-30 ~ 2026-10-30
    os.path.join(PROJECT_DIR, "assets", "resource", "jobs"),   # 更早
]

app = Flask(__name__, static_folder=STATIC_DIR)
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")


# 下面和pvz.py一样


@app.after_request
def _no_cache(resp):
    """静态资源一律禁缓存。"""
    resp.headers["Cache-Control"] = "no-store, must-revalidate"
    resp.headers["Pragma"] = "no-cache"
    return resp


def ensure_jobs_dir():
    os.makedirs(JOBS_DIR, exist_ok=True)


# 两个服务独立打包，桌面和安卓端的作业集读写规则须保持一致。
_JOB_WRITE_LOCK = threading.RLock()


def _valid_job_code(code):
    return code.lower() != "current" and re.fullmatch(r"[A-Za-z0-9_-]+", code) is not None


def _job_code(data, *, allow_clear=False):
    """只接受字符串，清空当前选择必须显式传空串。"""
    code = data.get("code") if isinstance(data, dict) else None
    if not isinstance(code, str):
        return None
    if allow_clear and code == "":
        return ""
    code = code.strip()
    return code if _valid_job_code(code) else None


def _job_exists(code):
    return jsonify(status="exists", msg="作业集已存在：" + code), 412


def _write_job_json(path, data, *, create_only=False, indent=None):
    """先在同目录完整写入并关闭，再替换旧文件。条件创建遇到同名文件返回 False。"""
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=os.path.dirname(path),
                                      suffix=".tmp", delete=False)
    try:
        with tmp:
            json.dump(data, tmp, ensure_ascii=False, indent=indent)
        # 编译期间其他请求也可能完成保存。复查与替换必须在同一把锁内。
        with _JOB_WRITE_LOCK:
            if create_only and os.path.exists(path):
                return False
            os.replace(tmp.name, path)
        return True
    finally:
        try:
            os.unlink(tmp.name)
        except FileNotFoundError:
            pass


def _read_current_job():
    try:
        with open(os.path.join(JOBS_DIR, "current.json"), encoding="utf-8-sig") as f:
            return _job_code(json.load(f)) or ""
    except (OSError, ValueError):
        return ""


def migrate_legacy_jobs():
    """把历史布局里的作业集搬到 JOBS_DIR（目标已有同名文件时不覆盖）。"""
    moved = 0
    for legacy in LEGACY_JOBS_DIRS:
        if os.path.normpath(legacy) == os.path.normpath(JOBS_DIR):
            continue
        if not os.path.isdir(legacy):
            continue
        for name in sorted(os.listdir(legacy)):
            if not name.endswith(".json"):
                continue
            src = os.path.join(legacy, name)
            dst = os.path.join(JOBS_DIR, name)
            if not os.path.isfile(src) or os.path.exists(dst):
                continue
            try:
                os.makedirs(JOBS_DIR, exist_ok=True)
                shutil.move(src, dst)
                moved += 1
            except OSError:
                continue
    return moved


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

# ---- 选卡模板目录（/plants 据此标注「无图植物 / 缺超装」）----
PLANT_CARD_DIR = os.path.join(
    RESOURCE_DIR, "image", "general", "plant", "plant_ref_card"
)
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


# 模型：GPT-6，思考强度：未知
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


# 模型：GPT-6，思考强度：未知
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
        scan = _scan_plant_dir(PLANT_CARD_DIR)
        scan_e = _scan_plant_dir(PLANT_ENDLESS_DIR)
        for pl in plants:
            rarity = str(pl.get("rarity", "")).strip()
            en = str(pl.get("en") or "").strip().lower()
            info = scan.get(rarity) or {}
            pl["has_img"] = _dir_has_img(info, en)
            sub_cnt = info.get("subs", {}).get(en)
            if sub_cnt is None:
                pl["super"] = "none"
                pl["super_count"] = 0
            elif sub_cnt >= 2:
                pl["super"] = "collected"
                pl["super_count"] = sub_cnt - 1
            else:
                pl["super"] = "missing"
                pl["super_count"] = 0
            # 模型：GPT-6，思考强度：未知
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


@app.route("/list_jobs", methods=["GET"])
def list_jobs():
    ensure_jobs_dir()
    current = _read_current_job()
    jobs = []
    for name in sorted(os.listdir(JOBS_DIR)):
        if not name.endswith(".json") or name.lower() == "current.json":
            continue
        code = name[:-5]
        entry = {"code": code, "current": (code == current)}
        try:
            with open(os.path.join(JOBS_DIR, name), encoding="utf-8-sig") as f:
                d = json.load(f)
            entry["name"] = d.get("name", "")
            entry["version"] = d.get("version", "")
            entry["tables"] = len(d.get("tables", []) or [])
            tags = d.get("tags")
            entry["tags"] = [t for t in tags if isinstance(t, str) and t.strip()] \
                if isinstance(tags, (list, tuple)) else []
        except Exception:
            pass
        jobs.append(entry)
    return jsonify({"status": "success", "jobs": jobs, "current": current, "chain_blocks_version": 1})


def _compile_jobset(data):
    """调 agent.jobset.compile.compile_jobset，打印编译摘要到服务器日志。"""
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from agent.jobset.compile import compile_jobset

    print("[compile] 开始编译作业集...", flush=True)
    out = compile_jobset(data, log=lambda m: print(f"[compile] {m}", flush=True))
    print("[compile] 完成", flush=True)
    return out


@app.route("/save_job", methods=["POST"])
def save_job():
    try:
        data = request.get_json(silent=True)
        code = _job_code(data)
        if code is None:
            return jsonify(status="error", msg="作业集代码仅限字母、数字、_ 和 -，不能使用保留名 current"), 400
        path = os.path.join(JOBS_DIR, code + ".json")
        create_only = request.headers.get("If-None-Match", "").strip() == "*"
        if create_only and os.path.exists(path):
            return _job_exists(code)
        try:
            data = _compile_jobset(data)
        except Exception as ce:
            import traceback

            traceback.print_exc()
            return (
                jsonify({"status": "error", "msg": f"作业集编译失败（未保存）: {ce}"}),
                500,
            )
        ensure_jobs_dir()
        if not _write_job_json(path, data, create_only=create_only, indent=2):
            return _job_exists(code)
        return jsonify(
            {"status": "success", "msg": "已保存作业集 " + code + "（含预编译）"}
        )
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 500


@app.route("/load_job", methods=["GET"])
def load_job():
    code = str(request.args.get("code", "")).strip()
    if not _valid_job_code(code):
        return jsonify({"status": "error", "msg": "作业集代码不合法"}), 400
    ensure_jobs_dir()
    path = os.path.join(JOBS_DIR, code + ".json")
    if not os.path.exists(path):
        return jsonify({"status": "error", "msg": "作业集不存在: " + code}), 404
    try:
        with open(path, encoding="utf-8-sig") as f:
            job = json.load(f)
        return jsonify({"status": "success", "job": job})
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 500


@app.route("/delete_job", methods=["POST"])
def delete_job():
    try:
        code = _job_code(request.get_json(silent=True))
        if code is None:
            return jsonify({"status": "error", "msg": "作业集代码不合法"}), 400
        ensure_jobs_dir()
        path = os.path.join(JOBS_DIR, code + ".json")
        with _JOB_WRITE_LOCK:
            if not os.path.exists(path):
                return jsonify({"status": "error", "msg": "作业集不存在: " + code}), 404
            # 清空指针失败时保留原作业；删除失败则恢复原来的选择。
            cleared = _read_current_job() == code
            pointer = os.path.join(JOBS_DIR, "current.json")
            if cleared:
                _write_job_json(pointer, {"code": ""})
            try:
                os.remove(path)
            except OSError:
                if cleared:
                    _write_job_json(pointer, {"code": code})
                raise
        msg = "已删除作业集 " + code + ("（同时清空当前作业集）" if cleared else "")
        return jsonify({"status": "success", "msg": msg})
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 500


@app.route("/set_current_job", methods=["POST"])
def set_current_job():
    try:
        code = _job_code(request.get_json(silent=True), allow_clear=True)
        if code is None:
            return jsonify(status="error", msg="作业集代码不合法"), 400
        ensure_jobs_dir()
        # 与删除共用同一把锁，迟到的切换请求不能重新指向已删除的作业。
        with _JOB_WRITE_LOCK:
            if code and not os.path.isfile(os.path.join(JOBS_DIR, code + ".json")):
                return jsonify(status="error", msg="作业集不存在: " + code), 404
            _write_job_json(os.path.join(JOBS_DIR, "current.json"), {"code": code})
        return jsonify({"status": "success", "msg": "已设为当前作业集 " + code})
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 500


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
        · PID 文件记录在案、进程活着、/proc 校验通过、--reuse 且同根目录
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

        if (
            reuse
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

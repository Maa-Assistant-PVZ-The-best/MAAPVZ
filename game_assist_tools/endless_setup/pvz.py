from flask import Flask, abort, jsonify, request, send_from_directory, url_for
import os, json, re, sys
import threading

# 以脚本所在目录为基准（保持成熟版 static/ 结构；用绝对路径，便于 agent 直接拉起而无需 cd）
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, 'static')

# 项目根 = endless_setup/../..（即仓库根）；可用环境变量 MAAPVZ_DIR 覆盖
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
CONFIG_FILE = os.path.join(BASE_DIR, 'config.json')


@app.after_request
def _no_cache(resp):
    """静态资源一律禁缓存。

    这是开发/配置工具：JS 改动后用户只需要刷新页面就能拿到新代码。
    之前没这个头，浏览器启发式缓存导致「改了 JS 但页面还在跑旧代码」，
    保存出来的作业集 JSON 用的还是旧导出逻辑（表2 boss 链沿用表1 的 bug
    就是这样被旧代码又写回去的）。
    """
    resp.headers['Cache-Control'] = 'no-store, must-revalidate'
    resp.headers['Pragma'] = 'no-cache'
    return resp


register_auto_play(app, lambda: JOBS_DIR)
register_endless_jobs(app, lambda: JOBS_DIR)


def migrate_legacy_jobs():
    return job_store.migrate_legacy_jobs(JOBS_DIR, sources=LEGACY_JOBS_DIRS)


@app.route('/')
def index():
    return send_from_directory(STATIC_DIR, 'index.html')


@app.route('/save_config', methods=['POST'])
def save_config():
    try:
        data = request.get_json()
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        return jsonify({'status': 'success', 'msg': '已保存'})
    except Exception as e:
        return jsonify({'status': 'error', 'msg': str(e)}), 500


# ================= 作业集（JobSet）API =================

# 仅无尽局外 80 选卡按品质目录扫描。
PLANT_ENDLESS_DIR = os.path.join(RESOURCE_DIR, "image", "general", "plant", "plant_ref_endless")
PLANT_QUALITY_FOLDER = {"橙": "orange_card", "紫": "purple_card", "蓝": "blue_card",
                        "绿": "green_card", "白": "white_card"}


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
    两种结构都认：[...] 或 {"plants": [...]}（当前用的是前者）。
    加新植物 = 往这个 JSON 加一条 + 放一张 static/plant/<en>.webp，不用改代码。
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


@app.route('/plants', methods=['GET'])
def list_plants():
    """返回植物列表（槽位选植物面板用）：中文名 / 品质 / 头像 URL

    ★ 附带模板目录实况（网页端据此打叉禁选 + 悬停提示）：
      - has_img / super：局内绿幕整卡实况，超装按清单中的 super_variants 序号核对
      - has_img_endless：plant_ref_endless（无尽局外 80 选卡）有没有图
      - img_endless：局外识别图的同源地址，缺图时为空字符串

    ★ 2026-12-11：清单从 static/plants.json 迁到 **static/data/plants.json**
      （用户要求数据统一放 data/，与 worlds/tags/artifact/mech 同一处）。
      加新植物 = 往 data/plants.json 加一条（name/en/rarity/rare/img）+ 放一张
      static/plant/<en>.webp，不需要改任何代码。
    """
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
        return jsonify({'status': 'success', 'plants': plants})
    except Exception as e:
        return jsonify({'status': 'error', 'msg': str(e)}), 500


# ---- 神器识别图目录（/artifacts 据此标注「可选神器」+ 体型子图标）----
# 目录规范：god_vessel/<artifact代号>/*.png = 该神器的识别模板（有即解禁）；
#           god_vessel/<artifact代号>/bodytype/*.png = 特殊类体型子图标（小/中/大）。
GOD_VESSEL_DIR = os.path.join(RESOURCE_DIR, "image", "general", "god_vessel")


@app.route('/artifacts', methods=['GET'])
def list_artifacts():
    """返回神器列表（神器选择弹窗用），并扫描 god_vessel 实况注入：
      - has_img：god_vessel/<en>/ 下有 png -> 可选；没有 -> 网页端打叉禁选
      - bodytypes：god_vessel/<en>/bodytype/ 下的体型图标名列表（如 ['small','mid','big']）

    ★ 2026-12-10：清单从 static/artifacts.json 迁到 **static/data/artifact.json**
      （用户要求数据统一放 data/）。新结构是 {"artifacts": [...]}；
      里面多了 bodies（体型子模式，带 coord/label/steps）和 defaultBody。
      旧路径仍作兜底（万一新文件没同步过来），两者都按「取 artifacts 数组」处理。
    每次请求现扫（用户会手动增删截图，不能缓存）。
    """
    try:
        arts = []
        for rel in ('data/artifact.json', 'artifacts.json'):
            path = os.path.join(STATIC_DIR, *rel.split('/'))
            if not os.path.isfile(path):
                continue
            with open(path, encoding='utf-8') as f:
                raw = json.load(f)
            # 新格式 {"artifacts": [...]}；旧格式直接是数组
            arts = raw.get('artifacts') if isinstance(raw, dict) else raw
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
                has = any(fn.lower().endswith(".png")
                          and os.path.isfile(os.path.join(adir, fn))
                          for fn in os.listdir(adir))
            a["has_img"] = has
            bdir = os.path.join(adir, "bodytype")
            bts = []
            if os.path.isdir(bdir):
                bts = sorted(fn[:-4] for fn in os.listdir(bdir)
                             if fn.lower().endswith(".png")
                             and os.path.isfile(os.path.join(bdir, fn)))
            a["bodytypes"] = bts
        return jsonify({'status': 'success', 'artifacts': arts})
    except Exception as e:
        return jsonify({'status': 'error', 'msg': str(e)}), 500


# coords.json 在 agent 自己的资源目录里（dev 和打包布局都是 <根>/agent/assets/resource/）
COORDS_FILE = os.path.join(PROJECT_DIR, "agent", "assets", "resource", "coords.json")


@app.route('/coords', methods=['GET'])
def list_coords():
    """返回坐标表（自定义动作弹窗用）：{ "coords": { "键名": [x, y], ... } }

    每次请求都重读文件——用户可能刚改过坐标表，不能用启动时的缓存。
    """
    try:
        with open(COORDS_FILE, encoding='utf-8') as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
        return jsonify({'status': 'success', 'coords': data})
    except Exception as e:
        return jsonify({'status': 'error', 'msg': str(e), 'coords': {}}), 500


@app.route('/shutdown', methods=['POST'])
def shutdown():
    """右上角「✕ 关闭后台」：杀掉编辑器后端进程。

    先回响应再自杀（延迟 0.4s 让响应发到浏览器）。
    关掉之后页面还在但所有接口都会断；下次用要点 pvz.bat 重新开启。
    （更新 MAAPVZ 后也该这样重启一次，否则跑的还是旧代码。）
    """
    threading.Timer(0.4, os._exit, args=(0,)).start()
    return jsonify({'status': 'success', 'msg': '后端进程已关闭'})


def _listener_pids(port: int):
    """netstat 找占用某端口的 LISTENING PID。
    （别用 Get-NetTCPConnection——某些环境会漏报监听 socket，netstat 才可靠）"""
    import subprocess
    try:
        out = subprocess.run(["netstat", "-ano"], capture_output=True,
                             text=True, timeout=10).stdout
    except Exception:
        return set()
    pids = set()
    for line in out.splitlines():
        parts = line.split()
        if (len(parts) >= 5 and parts[0].upper() == "TCP"
                and parts[3].upper() == "LISTENING"
                and parts[1].rsplit(":", 1)[-1] == str(port)):
            try:
                pids.add(int(parts[4]))
            except ValueError:
                pass
    return pids


def _exe_names() -> dict:
    """{pid: exe_name} 快照（toolhelp32，同用户无权限要求；
    别用 CIM/WMI——Get-CimInstance 在部分环境「拒绝访问」）。"""
    import ctypes
    from ctypes import wintypes

    class PE32(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_void_p),
            ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * wintypes.MAX_PATH),
        ]

    k32 = ctypes.windll.kernel32
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == ctypes.c_void_p(-1).value:
        return {}
    m = {}
    try:
        e = PE32()
        e.dwSize = ctypes.sizeof(PE32)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            m[e.th32ProcessID] = e.szExeFile
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return m


# ★ 跨仓库共享的 PID 标记文件：所有 pvz.py 实例（不管哪个仓库检出）启动时都写这里，
#   格式 "pid|实例根目录"。端口被占时用它认亲：
#   记录在案的 PID 正在监听 = 上一个编辑器实例；根目录相同 -> 可复用，不同 -> 接管。
#   不碰 CIM/WMI（Get-CimInstance 在部分环境「拒绝访问」，不可靠）；
#   也不用 %TEMP%（部分运行环境会重定向 TEMP，实例间会读到不同目录）——用用户主目录。
PID_FILE = os.path.join(os.path.expanduser("~"), ".maapvz_pvz_editor.pid")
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
        # 写失败 = 下次启动无法认亲接管（端口冲突时只能手动杀），大声一点。
        # ⚠️ 警告里不能带 emoji：GBK 控制台 encode 不了 ⚠ 会让 except 块自己
        #    再抛 UnicodeEncodeError，把"非致命"变成"服务器起不来"（踩过）。
        print(f"[pvz] !! PID 标记文件写入失败（{PID_FILE}）：{e}", flush=True)


def _kill_and_wait(pid: int, try_bind) -> bool:
    """taskkill 指定 PID 并等端口释放（最多 6 秒）。成功释放返回 True。"""
    import subprocess
    import time as _time
    subprocess.run(["taskkill", "/PID", str(pid), "/F"],
                   capture_output=True, timeout=10)
    for _ in range(30):
        if try_bind():
            return True
        _time.sleep(0.2)
    return False


def _ensure_port_free(host: str, port: int, reuse: bool = False) -> None:
    """启动前确认端口可用；被占时按「自己人」规则接管或复用。

    ★ 为什么需要：Werkzeug 开发服务器默认带 SO_REUSEADDR，而在 Windows 上
      这个标志允许**多个进程同时绑同一个端口**——后启动的实例显示
      "Running on http://127.0.0.1:5000"，其实收不到任何请求，
      请求全被最先绑定的旧进程吃掉（端口僵尸事故）。

    ★ 2026-10-04 进程挤占接管（取代关页签自杀方案）：
      - 记录在 PID 文件里的旧实例正在监听：
        · --reuse 且根目录和已加载的服务版本均相同 -> 直接退出复用；
        · 其余情况（pvz.bat 手动重启 / 别的仓库检出呼出）-> 杀掉接管，
          保证「我打开的编辑器就是我这个仓库的」。
      - 没登记但监听者是 python 解释器 -> PID 文件制度前的残留旧实例，同样可杀。
      - 监听者是非 python 程序 -> 别人的端口，报错退出（不抢）。
    """
    import socket
    import sys as _sys

    def _try_bind() -> bool:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind((host, port))   # 不带 SO_REUSEADDR 的裸 bind：被占必然失败
            return True
        except OSError:
            return False
        finally:
            s.close()

    if _try_bind():
        return

    listeners = _listener_pids(port)
    recorded, recorded_root = _read_pid_file()

    # 记录在案的旧实例
    if recorded is not None and recorded in listeners:
        # 同一目录更新后旧服务仍在内存中，版本匹配才可复用。
        if (reuse and can_reuse_editor(host, port, MY_ROOT) and recorded_root
                and os.path.normcase(recorded_root) == os.path.normcase(MY_ROOT)):
            print(f"[pvz] 服务已在运行（PID {recorded}），复用", flush=True)
            _sys.exit(0)
        print(f"[pvz] 端口 {port} 被上一个编辑器实例占用（PID {recorded}），"
              f"关闭它以接管", flush=True)
        if _kill_and_wait(recorded, _try_bind):
            return
        print(f"[致命] 已关闭旧实例但端口 {port} 仍未释放，启动失败", flush=True)
        _sys.exit(2)

    # 自动启动不能仅凭解释器名称接管未登记的进程。
    if reuse:
        print(f"[pvz] 端口 {port} 被未登记的进程占用，停止接管", file=sys.stderr, flush=True)
        _sys.exit(2)
    # 手动启动保留历史版本的接管策略。
    names = _exe_names()
    legacy = [p for p in listeners
              if names.get(p, "").lower().startswith("python")]
    if legacy:
        print(f"[pvz] 端口 {port} 被未登记的 python 进程占用（PID {legacy}），"
              f"按旧版编辑器实例关闭并接管", flush=True)
        ok = True
        for pid in legacy:
            ok = _kill_and_wait(pid, _try_bind) and ok
        if ok:
            return
        print(f"[致命] 已关闭残留实例但端口 {port} 仍未释放，启动失败", flush=True)
        _sys.exit(2)

    print(f"[致命] 端口 {port} 被未知进程占用（PID {sorted(listeners) or '?'}），"
          f"不是编辑器实例，不自动杀。", flush=True)
    print(f"       请手动处理：netstat -ano | findstr :{port} 查 PID 后 "
          f"taskkill /PID <pid> /F", flush=True)
    _sys.exit(2)


if __name__ == '__main__':
    # 历史布局：<根>/resource/jobs（2026-09-30 起误放进资源目录）与
    # <根>/assets/resource/jobs（更早）。启动时迁到包外的新位置，
    # 避免老用户升级后作业集「消失」。
    try:
        _moved = migrate_legacy_jobs()
        if _moved:
            print(f"[jobset] 已从旧目录迁移 {_moved} 个作业集 -> {JOBS_DIR}")
    except Exception as _e:
        print(f"[jobset] 旧作业集迁移失败（不影响启动）: {_e}")

    # 保持成熟版端口 5000；关闭 reloader，便于被 bat / agent 以后台进程拉起后稳定存活
    # --reuse：OpenJobEditor 呼出用，仅复用同目录同版本的编辑器。
    # （pvz.bat 手动双击 = 要新代码 -> 默认接管杀旧实例）
    _ensure_port_free("127.0.0.1", 5000, reuse=("--reuse" in sys.argv))
    _write_pid_file()   # 登记自己 -> 下一个实例启动时凭它认亲并接管端口
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)

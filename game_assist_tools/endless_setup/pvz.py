from flask import Flask, abort, jsonify, request, send_from_directory, url_for
import os, json, re, shutil, sys
import tempfile
import threading

# 以脚本所在目录为基准（保持成熟版 static/ 结构；用绝对路径，便于 agent 直接拉起而无需 cd）
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, 'static')

# 项目根 = endless_setup/../..（即仓库根）；可用环境变量 MAAPVZ_DIR 覆盖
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
      - 安卓（root = pi 解包树）：root/../jobs（App 升级只替换包内根级条目）
      - 桌面发行包：root/jobs（包里没有 jobs/，差分更新不会动它）
      - 开发仓库：root/assets/resource/jobs（.gitignore 已排除）
    """
    if android:
        return os.path.join(os.path.dirname(os.path.abspath(root)), "jobs")
    if os.path.isdir(os.path.join(root, "resource")):
        return os.path.join(root, "jobs")
    return os.path.join(root, "assets", "resource", "jobs")


RESOURCE_DIR = _pick_resource_dir()
# 作业集目录（网页保存 + agent 运行时读取）；agent 端算法与此一致
JOBS_DIR = _jobs_dir_for(PROJECT_DIR, _is_android())
# 历史布局的作业集位置（老用户数据可能还躺在这儿，启动时迁到 JOBS_DIR）。
# 顺序 = 新 -> 旧。
LEGACY_JOBS_DIRS = [
    os.path.join(PROJECT_DIR, "resource", "jobs"),             # 2026-09-30 ~ 2026-10-30
    os.path.join(PROJECT_DIR, "assets", "resource", "jobs"),   # 更早
]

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
    """把历史布局里的作业集搬到 JOBS_DIR。

    只在两个目录确实不同时才做（开发仓库里相同 -> 直接跳过）。
    目标已有同名文件时不覆盖（新位置优先）。
    """
    moved = 0
    for legacy in LEGACY_JOBS_DIRS:
        if os.path.normpath(legacy) == os.path.normpath(JOBS_DIR):
            continue
        if not os.path.isdir(legacy):
            continue
        for name in sorted(os.listdir(legacy)):
            if not name.endswith('.json'):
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

# ---- 选卡模板目录（/plants 据此标注「无图植物 / 缺超装」）----
# 与 agent/select_plant/plant_lib.py 的 QUALITY_FOLDER 同一口径（英文目录名）。
PLANT_CARD_DIR = os.path.join(RESOURCE_DIR, "image", "general", "plant", "plant_ref_card")
# 无尽局外 80 选卡的模板目录
PLANT_ENDLESS_DIR = os.path.join(RESOURCE_DIR, "image", "general", "plant", "plant_ref_endless")
PLANT_QUALITY_FOLDER = {"橙": "orange_card", "紫": "purple_card", "蓝": "blue_card",
                        "绿": "green_card", "白": "white_card"}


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


@app.route('/plants', methods=['GET'])
def list_plants():
    """返回植物列表（槽位选植物面板用）：中文名 / 品质 / 头像 URL

    ★ 附带模板目录实况（网页端据此打叉禁选 + 悬停提示）：
      - has_img / super：plant_ref_card（局内 8 槽选卡）实况，
        super = 'none'（无皮肤夹）/ 'missing'（缺超装图）/ 'collected'（超装已收集）
      - has_img_endless：plant_ref_endless（无尽局外 80 选卡）有没有图
      - img_endless：局外识别图的同源地址，缺图时为空字符串

    ★ 2026-12-11：清单从 static/plants.json 迁到 **static/data/plants.json**
      （用户要求数据统一放 data/，与 worlds/tags/artifact/mech 同一处）。
      加新植物 = 往 data/plants.json 加一条（name/en/rarity/rare/img）+ 放一张
      static/plant/<en>.webp，不需要改任何代码。
    """
    try:
        plants = _load_plants_json()
        scan = _scan_plant_dir(PLANT_CARD_DIR)
        scan_e = _scan_plant_dir(PLANT_ENDLESS_DIR)
        for pl in plants:
            rarity = str(pl.get("rarity", "")).strip()
            en = str(pl.get("en") or "").strip().lower()
            info = scan.get(rarity) or {}
            pl["has_img"] = _dir_has_img(info, en)
            sub_cnt = info.get("subs", {}).get(en)   # None = 无皮肤夹
            # ★ 超装按个数算：皮肤夹里的 png 数 - 1（第 1 张是基础卡，其余才是超装）。
            #   有的植物需要 3 张识别图（本体 + 2 个超装），光知道「有没有」不够。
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


@app.route('/list_jobs', methods=['GET'])
def list_jobs():
    """列出本地作业集（含 current 标记）"""
    ensure_jobs_dir()
    current = _read_current_job()
    jobs = []
    for name in sorted(os.listdir(JOBS_DIR)):
        if not name.endswith('.json') or name.lower() == 'current.json':
            continue
        code = name[:-5]
        entry = {'code': code, 'current': (code == current)}
        try:
            with open(os.path.join(JOBS_DIR, name), encoding='utf-8-sig') as f:
                d = json.load(f)
            entry['name'] = d.get('name', '')
            entry['version'] = d.get('version', '')
            entry['tables'] = len(d.get('tables', []) or [])
            # 作业集标签（41-jobset-tags.js 导出；选择弹窗里显示成小 chip）
            tags = d.get('tags')
            entry['tags'] = [t for t in tags if isinstance(t, str) and t.strip()] \
                if isinstance(tags, (list, tuple)) else []
        except Exception:
            pass
        jobs.append(entry)
    return jsonify({'status': 'success', 'jobs': jobs, 'current': current, 'chain_blocks_version': 1})


@app.route('/save_job', methods=['POST'])
def save_job():
    """保存作业集 JSON 到 jobs/<code>.json

    ★ 保存时预编译（「HTML 一次编译好」）：写入文件前给每张表生成
      compiled.normal / compiled.boss —— 完整 override 字典，运行时
      直接 override_pipeline() 零翻译。编译器是 agent/jobset/compile.py
      的纯函数（无 maa 依赖，本服务器可直接 import）。
      编译失败 -> 报错且不保存：静默保存未编译 JSON 会让 runtime 走
      回退编译，格式漂移就藏住了。
    """
    try:
        data = request.get_json(silent=True)
        code = _job_code(data)
        if code is None:
            return jsonify(status='error', msg='作业集代码仅限字母、数字、_ 和 -，不能使用保留名 current'), 400
        path = os.path.join(JOBS_DIR, code + '.json')
        create_only = request.headers.get('If-None-Match', '').strip() == '*'
        if create_only and os.path.exists(path):
            return _job_exists(code)
        try:
            data = _compile_jobset(data)
        except Exception as ce:
            import traceback
            traceback.print_exc()
            return jsonify({'status': 'error',
                            'msg': f'作业集编译失败（未保存）: {ce}'}), 500
        ensure_jobs_dir()
        if not _write_job_json(path, data, create_only=create_only, indent=2):
            return _job_exists(code)
        return jsonify({'status': 'success', 'msg': '已保存作业集 ' + code + '（含预编译）'})
    except Exception as e:
        return jsonify({'status': 'error', 'msg': str(e)}), 500


def _compile_jobset(data):
    """调 agent.jobset.compile.compile_jobset，打印编译摘要到服务器日志。"""
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from agent.jobset.compile import compile_jobset
    print('[compile] 开始编译作业集...', flush=True)
    out = compile_jobset(data, log=lambda m: print(f'[compile] {m}', flush=True))
    print('[compile] 完成', flush=True)
    return out


@app.route('/load_job', methods=['GET'])
def load_job():
    """读取单个作业集的完整 JSON（供网页「选择作业集」把内容载回棋盘）"""
    code = str(request.args.get('code', '')).strip()
    if not _valid_job_code(code):
        return jsonify({'status': 'error', 'msg': '作业集代码不合法'}), 400
    ensure_jobs_dir()
    path = os.path.join(JOBS_DIR, code + '.json')
    if not os.path.exists(path):
        return jsonify({'status': 'error', 'msg': '作业集不存在: ' + code}), 404
    try:
        with open(path, encoding='utf-8-sig') as f:
            job = json.load(f)
        return jsonify({'status': 'success', 'job': job})
    except Exception as e:
        return jsonify({'status': 'error', 'msg': str(e)}), 500


@app.route('/delete_job', methods=['POST'])
def delete_job():
    """删除 jobs/<code>.json；若它正是 current，则一并把 current 清掉"""
    try:
        code = _job_code(request.get_json(silent=True))
        if code is None:
            return jsonify({'status': 'error', 'msg': '作业集代码不合法'}), 400
        ensure_jobs_dir()
        path = os.path.join(JOBS_DIR, code + '.json')
        with _JOB_WRITE_LOCK:
            if not os.path.exists(path):
                return jsonify({'status': 'error', 'msg': '作业集不存在: ' + code}), 404
            # 清空指针失败时保留原作业；删除失败则恢复原来的选择。
            cleared = _read_current_job() == code
            pointer = os.path.join(JOBS_DIR, 'current.json')
            if cleared:
                _write_job_json(pointer, {'code': ''})
            try:
                os.remove(path)
            except OSError:
                if cleared:
                    _write_job_json(pointer, {'code': code})
                raise
        msg = '已删除作业集 ' + code + ('（同时清空当前作业集）' if cleared else '')
        return jsonify({'status': 'success', 'msg': msg})
    except Exception as e:
        return jsonify({'status': 'error', 'msg': str(e)}), 500


@app.route('/set_current_job', methods=['POST'])
def set_current_job():
    """写 jobs/current.json = {"code": ...}（供 agent「使用本地作业集」读取）"""
    try:
        code = _job_code(request.get_json(silent=True), allow_clear=True)
        if code is None:
            return jsonify(status='error', msg='作业集代码不合法'), 400
        ensure_jobs_dir()
        # 与删除共用同一把锁，迟到的切换请求不能重新指向已删除的作业。
        with _JOB_WRITE_LOCK:
            if code and not os.path.isfile(os.path.join(JOBS_DIR, code + '.json')):
                return jsonify(status='error', msg='作业集不存在: ' + code), 404
            _write_job_json(os.path.join(JOBS_DIR, 'current.json'), {'code': code})
        return jsonify({'status': 'success', 'msg': '已设为当前作业集 ' + code})
    except Exception as e:
        return jsonify({'status': 'error', 'msg': str(e)}), 500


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
        · --reuse 且根目录相同（同仓库的 OpenJobEditor 呼出）-> 直接退出复用；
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
        if reuse and recorded_root and os.path.normcase(recorded_root) == os.path.normcase(MY_ROOT):
            print(f"[pvz] 服务已在运行（PID {recorded}），复用", flush=True)
            _sys.exit(0)
        print(f"[pvz] 端口 {port} 被上一个编辑器实例占用（PID {recorded}），"
              f"关闭它以接管", flush=True)
        if _kill_and_wait(recorded, _try_bind):
            return
        print(f"[致命] 已关闭旧实例但端口 {port} 仍未释放，启动失败", flush=True)
        _sys.exit(2)

    # 未登记但监听者是 python —— PID 文件制度前的残留 pvz.py，视为自己人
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
    # --reuse：OpenJobEditor 呼出用——已有实例在跑就复用退出，不接管
    # （pvz.bat 手动双击 = 要新代码 -> 默认接管杀旧实例）
    _ensure_port_free("127.0.0.1", 5000, reuse=("--reuse" in sys.argv))
    _write_pid_file()   # 登记自己 -> 下一个实例启动时凭它认亲并接管端口
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)

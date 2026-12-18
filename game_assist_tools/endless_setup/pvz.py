from flask import Flask, request, jsonify, send_from_directory
import os, json, re, shutil, sys
from hashlib import sha256
import tempfile
import threading

# 以脚本所在目录为基准（保持成熟版 static/ 结构；用绝对路径，便于 agent 直接拉起而无需 cd）
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, 'static')

# 发行包始终按脚本实际位置找同包 jobs；仅开发环境可用 MAAPVZ_DIR 覆盖。
SCRIPT_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(BASE_DIR)))
PROJECT_DIR = (
    SCRIPT_ROOT if os.path.isdir(os.path.join(SCRIPT_ROOT, "resource"))
    else os.environ.get("MAAPVZ_DIR") or SCRIPT_ROOT
)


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
EDITOR_URL = "http://127.0.0.1:5000"
EDITOR_OWNER = int(os.environ.get("MAAPVZ_EDITOR_OWNER") or 0) if sys.platform == "win32" else 0
EDITOR_IDENTITY = {
    "service": "maapvz-job-editor-v1",
    "compiler": "static-coords-v1",  # 不复用同目录升级前仍在运行的旧编译器
    "owner": EDITOR_OWNER,
    "install": sha256(os.path.normcase(os.path.realpath(PROJECT_DIR)).encode("utf-8")).hexdigest(),
}


@app.get("/editor_instance")
def editor_instance():
    # The launcher needs identity, not the absolute path or any JobSet data.
    return jsonify(EDITOR_IDENTITY)


@app.before_request
def _check_editor_install():
    # 旧标签页可能仍在向同一个端口发请求，但此时已由另一个安装接管。
    if request.method == "POST" and request.path in ("/save_job", "/delete_job", "/set_current_job", "/shutdown"):
        source = request.headers.get("X-MaaPVZ-Install")
        if (EDITOR_OWNER or source) and source != EDITOR_IDENTITY["install"]:
            return jsonify(status="error", msg="编辑器安装已切换，请从当前 MaaPVZ 重新打开。未写入文件。"), 409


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
    # Isolate browser drafts too: all desktop installs normally use one origin.
    with open(os.path.join(STATIC_DIR, "index.html"), encoding="utf-8") as stream:
        html = stream.read()
    meta = f'<meta name="maapvz-editor-install" content="{EDITOR_IDENTITY["install"]}">'
    if EDITOR_OWNER:
        from html import escape
        html = html.replace("<title>", f"<title>{escape(os.path.basename(PROJECT_DIR))} | ", 1)
    return app.response_class(html.replace("<head>", "<head>" + meta, 1), mimetype="text/html")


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
# 无尽局外 80 选卡的模板目录（手截图，只有平铺，无皮肤夹）
PLANT_ENDLESS_DIR = os.path.join(RESOURCE_DIR, "image", "general", "plant", "plant_ref_endless")
PLANT_QUALITY_FOLDER = {"橙": "orange_card", "紫": "purple_card", "蓝": "blue_card",
                        "绿": "green_card", "白": "white_card"}


def _scan_plant_dir(root):
    """扫一个植物模板目录：{品质: {"flat": {英文名,...}, "subs": {英文名: png数}}}

    - flat：平铺单模板 <品质目录>/<英文名>.png
    - subs：皮肤子文件夹 <品质目录>/<英文名>/ 里的 png 数量
      （1 张 = 只有基础卡、缺超装图；>=2 张 = 超装已收集；不存在 = 该植物无超装）
    每次请求现扫（目录很小，且用户会手动增删截图，不能缓存）。
    """
    out = {}
    if not os.path.isdir(root):
        return out
    for q, folder in PLANT_QUALITY_FOLDER.items():
        qdir = os.path.join(root, folder)
        info = {"flat": set(), "subs": {}}
        if os.path.isdir(qdir):
            for name in os.listdir(qdir):
                p = os.path.join(qdir, name)
                if os.path.isfile(p) and name.lower().endswith(".png"):
                    info["flat"].add(name[:-4].lower())
                elif os.path.isdir(p):
                    cnt = sum(1 for f in os.listdir(p)
                              if f.lower().endswith(".png")
                              and os.path.isfile(os.path.join(p, f)))
                    info["subs"][name.lower()] = cnt
        out[q] = info
    return out


def _dir_has_img(info, en):
    """单个目录的判定：平铺或皮肤夹里有图即算有。"""
    if not en:
        return False
    if en in info.get("flat", set()):
        return True
    sub_cnt = info.get("subs", {}).get(en)
    return sub_cnt is not None and sub_cnt >= 1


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


@app.route('/plants', methods=['GET'])
def list_plants():
    """返回植物列表（槽位选植物面板用）：中文名 / 品质 / 头像 URL

    ★ 附带模板目录实况（网页端据此打叉禁选 + 悬停提示）：
      - has_img / super：plant_ref_card（局内 8 槽选卡）实况，
        super = 'none'（无皮肤夹）/ 'missing'（缺超装图）/ 'collected'（超装已收集）
      - has_img_endless：plant_ref_endless（无尽局外 80 选卡）有没有图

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
            pl["has_img_endless"] = _dir_has_img(scan_e.get(rarity) or {}, en)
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
        print(f"[jobset] 已保存 {path}", file=sys.stderr, flush=True)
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
            print(f"[jobset] 当前作业集 {JOBS_DIR} code={code}", file=sys.stderr, flush=True)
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


def _exclusive_bind(sock):
    import socket
    if sys.platform == "win32":
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)


def _editor_status(url=None):
    """Only reuse the matching Flask instance; an arbitrary HTTP 200 is not proof."""
    import socket
    from http.client import HTTPException
    from urllib.error import HTTPError, URLError
    from urllib.parse import urlsplit
    from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

    # A short localhost HTTP timeout is not proof of an occupied port on Windows.
    # The temporary exclusive bind tells us whether a listener actually blocks us.
    url = url or EDITOR_URL
    endpoint = urlsplit(url)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            _exclusive_bind(probe)
            probe.bind((endpoint.hostname, endpoint.port))
        except OSError:
            pass
        else:
            return "absent"

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(url + "/editor_instance", timeout=0.5) as reply:
            if reply.headers.get_content_type() != "application/json":
                return "occupied"
            identity = json.loads(reply.read(1024))
    except HTTPError:
        return "occupied"
    except URLError as exc:
        return "absent" if isinstance(exc.reason, ConnectionRefusedError) else "unreachable"
    except (TimeoutError, HTTPException, OSError):
        return "unreachable"
    except (ValueError, UnicodeError):
        return "occupied"
    if identity == EDITOR_IDENTITY:
        return "same"
    if not EDITOR_OWNER and isinstance(identity, dict) and dict(identity, owner=0) == EDITOR_IDENTITY and "owner" in identity:
        return "same"  # 独立 bat 可打开同一安装已运行的 MXU 编辑器
    if isinstance(identity, dict) and identity.get("service") == EDITOR_IDENTITY["service"]:
        if identity.get("install") == EDITOR_IDENTITY["install"]:
            return "old_editor"
        return "other_install"
    return "occupied"


def _report_port_conflict(status):
    if status == "old_editor":
        print("[pvz] 本安装的旧编辑器仍在运行。请先关闭旧后端，再重新打开编辑器。")
    elif status == "other_install":
        print("[pvz] 5000 端口由另一安装的作业集编辑器使用。未打开它、未停止它。")
    else:
        print("[pvz] 无法确认 5000 端口是本安装的作业集编辑器。未打开或停止占用者。")


def _watch_editor_owner(server):
    # 等待进程句柄，避免 PID 重用，也不依赖短命的 Agent 或浏览器。
    import _winapi
    handle = _winapi.OpenProcess(0x00100000, False, EDITOR_OWNER)  # SYNCHRONIZE

    def wait():
        try:
            _winapi.WaitForSingleObject(handle, _winapi.INFINITE)
            print(f"[pvz] 宿主 {EDITOR_OWNER} 已退出，关闭编辑器。", flush=True)
            server.shutdown()
        finally:
            _winapi.CloseHandle(handle)

    threading.Thread(target=wait, name="editor-owner", daemon=True).start()


def _serve_editor():
    """Bind once with exclusive Windows semantics before migrating or serving jobs."""
    from werkzeug.serving import ThreadedWSGIServer

    class EditorServer(ThreadedWSGIServer):
        daemon_threads = False  # 退出时允许已开始的原子写入完成
        allow_reuse_address = sys.platform != "win32"
        allow_reuse_port = False

        def server_bind(self):
            _exclusive_bind(self.socket)
            super().server_bind()

    status = _editor_status()
    if status == "same":
        print("[pvz] 本安装的编辑器已运行，复用。", flush=True)
        return 0
    if status != "absent":
        _report_port_conflict(status)
        return 2
    try:
        # Werkzeug may raise SystemExit if a concurrent server claims the port.
        server = EditorServer("127.0.0.1", int(EDITOR_URL.rsplit(":", 1)[1]), app)
    except (OSError, SystemExit):
        if _editor_status() == "same":
            return 0
        _report_port_conflict(_editor_status())
        return 2
    with server:
        if EDITOR_OWNER:
            _watch_editor_owner(server)
        try:
            moved = migrate_legacy_jobs()
            if moved:
                print(f"[jobset] 已从旧目录迁移 {moved} 个作业集 -> {JOBS_DIR}", flush=True)
        except Exception as exc:
            print(f"[jobset] 旧作业集迁移失败（不影响启动）: {exc}", flush=True)
        print(f"[pvz] {EDITOR_URL}；宿主 {EDITOR_OWNER}；作业集：{JOBS_DIR}", flush=True)
        server.serve_forever()
    return 0


def _open_editor():
    """Entry shared by the existing Windows batch file and desktop OpenJobEditor."""
    import subprocess
    import time
    import webbrowser

    status = _editor_status()
    url = EDITOR_URL
    if EDITOR_OWNER and status != "same":
        # 优先复用曾经分配的备用端口，即使 5000 后来空闲，也不会启动第二份。
        base = 20000 + int(EDITOR_IDENTITY["install"][:8], 16) % 20000
        for port in range(base, base + 3):
            candidate = f"http://127.0.0.1:{port}"
            state = _editor_status(candidate)
            if state == "same":
                url, status = candidate, state
                break
            if state == "absent" and status != "absent":
                url, status = candidate, state
        if url != EDITOR_URL:
            print(f"[pvz] 本安装使用独立地址 {url}，请勿使用旧标签页。", flush=True)
    child = None
    log_path = os.path.join(BASE_DIR, "flask.log")
    if status == "absent":
        try:
            with open(log_path, "ab") as log:
                child = subprocess.Popen(
                    [sys.executable, "-X", "utf8", "-B", os.path.abspath(__file__), "--reuse"],
                    env={**os.environ, "MAAPVZ_EDITOR_PORT": url.rsplit(":", 1)[1]},
                    cwd=BASE_DIR, stdin=subprocess.DEVNULL, stdout=log,
                    stderr=subprocess.STDOUT, close_fds=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    start_new_session=(os.name != "nt"),
                )
        except OSError as exc:
            print(f"[pvz] 无法启动本安装的编辑器：{exc}", flush=True)
            return 1
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            status = _editor_status(url)
            if status not in ("absent", "unreachable") or child.poll() is not None:
                break
            time.sleep(0.15)
    if status != "same":
        if status in ("occupied", "other_install", "old_editor") or (status == "unreachable" and child is None):
            _report_port_conflict(status)
            return 2
        code = child.poll() if child else None
        cause = f"退出码 {code}" if code is not None else "等待服务就绪超时"
        print(f"[pvz] 未启动本安装的编辑器：{cause}。请查看 {log_path}", flush=True)
        return 1
    if child is None:
        print("[pvz] 复用本安装已运行的编辑器。", flush=True)
    try:
        opened = webbrowser.open(url)
    except (OSError, webbrowser.Error):
        opened = False
    if not opened:
        print(f"[pvz] 已启动，但无法打开默认浏览器：{url}", flush=True)
        return 3
    print(f"[pvz] 已打开 {url}，作业集目录 {JOBS_DIR}", flush=True)
    return 0


if __name__ == "__main__":
    os.environ.pop("MAAPVZ_IOS_RUNTIME_CONFIG", None)
    if "--reuse" in sys.argv:
        EDITOR_URL = "http://127.0.0.1:" + str(int(os.environ.get("MAAPVZ_EDITOR_PORT", "5000")))
    sys.exit(_open_editor() if "--open-browser" in sys.argv else _serve_editor())

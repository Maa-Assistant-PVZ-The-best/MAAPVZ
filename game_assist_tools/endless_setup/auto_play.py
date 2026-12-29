"""普通关卡编辑器。桌面和安卓共用，保存作业只切换选择，不连接设备。"""

# 模型：GPT-6，思考强度：未知
import json
import uuid
from pathlib import Path

from flask import Blueprint, abort, current_app, jsonify, request, send_from_directory

from agent.actions.AutoPlay import job as model
from agent.actions.AutoPlay.artifact_data import OUTER_ARTIFACTS
from agent.actions.AutoPlay.operations import action_specs
from agent.actions.AutoPlay.job_text import dump_text, parse_text
from agent.jobset import engine as store
from agent.jobset.editor_service import editor_revision


# 模型：GPT-6，思考强度：未知。局内选卡与作业预检共用整卡索引，普通备用图不计入超装。
def annotate_plant_templates(plants):
    index = model._plant_template_index()
    for plant in plants:
        name = model._plant_key(plant["name"])
        paths = index.get(name, ())
        expected = {str(number) for number in plant.get("super_variants", ())}
        available = {path.stem.rpartition("_")[2] for path in paths}
        count = len(expected & available)
        plant["has_img"] = bool(paths)
        plant["super_count"] = count
        plant["super"] = "collected" if count else ("missing" if expected else "none")


def _examples():
    root = Path(model.__file__).resolve().parent / "examples"
    examples = {}
    for kind in ("simple", "script"):
        path = root / f"egypt_1_{kind}.json"
        examples[kind] = json.loads(path.read_text(encoding="utf-8-sig"))
    script = examples["script"]
    for obj, key in ((script, "card_script"), (script["battle"], "script")):
        obj.pop(key + "_path", None)
        obj[key] = (root / f"egypt_1_{key}.txt").read_text(encoding="utf-8-sig")
    # 模型：GPT-6，思考强度：未知。示例和用户作业走相同的校验和执行路径。
    for key, world, day, gameplay, plants in (
        ("egypt8", "神秘埃及", 8, "坚不可摧", ["豌豆射手", "坚果", "卷心菜投手",
                                             "双重射手", "高坚果", "菜问", "樱桃炸弹", "土豆地雷"]),
        ("egypt10", "神秘埃及", 10, "传送带", ["菜问", "噬碑藤", "仙人掌", "土豆地雷"]),
        ("pirate18", "海盗港湾", 18, "固定卡组",
         ["豌豆射手", "双重射手", "冰冻生菜", "地刺", "弹簧豆", "坚果"]),
    ):
        if gameplay == "坚不可摧":
            # 模型：GPT-6，思考强度：未知。埃及 8 简单实测 2800 阳光，20 株共消耗 2750。
            steps = [{"op": "deploy", "plant": name, "cell": [r, c]}
                     for c, name in ((1, "双重射手"), (2, "双重射手"), (3, "卷心菜投手"), (6, "坚果"))
                     for r in (3, 2, 4, 1, 5)]
            steps.extend([{"op": "start"}, {"op": "generic", "action": "speed", "params": {}}])
        elif gameplay == "传送带":
            # 模型：GPT-6，思考强度：未知。每种来卡一条分支，噬碑藤只尝试开局的六个墓碑位置。
            targets = {
                "菜问": [(r, c) for c in (5, 4) for r in (3, 2, 4, 1, 5)],
                "噬碑藤": [(2, 8), (5, 8), (1, 9), (4, 9), (3, 8), (3, 9)],
                "仙人掌": [(r, c) for c in (1, 2) for r in (3, 2, 4, 1, 5)],
                "土豆地雷": [(r, 3) for r in (1, 5, 3, 2, 4)],
            }
            steps = [{"op": "deploy", "plant": name, "cell": cell}
                     for name, cells in targets.items() for cell in cells]
        else:
            # 模型：GPT-6，思考强度：未知。海盗 18 按截图给定的六张卡演示多冷却，落点只在左半场。
            steps = [{"op": "deploy", "plant": name, "cell": [r, c]}
                     for r in (3, 2, 4, 1, 5) for name, c in (("豌豆射手", 1), ("坚果", 4))]
        examples[key] = {
            "name": f"{world} · 第 {day} 关 · {gameplay}",
            "level": {"world": world, "level": day, "mode": "简单", "gameplay": gameplay},
            "cards": [{"plant": name} for name in plants],
            "battle": {"steps": steps},
        }
        if gameplay == "固定卡组":
            examples[key]["battle"]["multi_cooldown"] = True
    # 模型：GPT-6，思考强度：未知。编辑器与直接运行使用同一份三目标示例。
    memory = root / "memory_1.json"
    if memory.is_file():
        examples["memory1"] = json.loads(memory.read_text(encoding="utf-8-sig"))
    return examples


def _body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise model.AutoPlayError("请提交有效的 JSON 对象")
    return data


# 模型：GPT-6，思考强度：未知。导入时采用执行器的关卡、阶数和动作写法，
# 保留脚本文本和自定义参数，不展开整套默认识别坐标。
def _editable_job(raw):
    job = model.normalize_editor_job(raw)
    result = dict(raw, level=job["level"])
    if "cards" in result:
        result["cards"] = [card if card["tier"]["value"] else {"plant": card["plant"]}
                           for card in job["cards"]]
    # 模型：GPT-6，思考强度：未知。编辑器展示与执行器相同的有效战斗设置。
    battle = model.editor_battle(result["battle"])
    if not job["card_script"]:
        result.pop("card_script", None)
    if job["battle"]["script"]:
        battle.pop("steps", None)
    else:
        battle.pop("script", None)
        # 只展示执行器实际会读取的字段，防止无关的 cell 等字段误导棋盘预览。
        battle["steps"] = job["battle"]["steps"]
    result["battle"] = battle
    return result


# 模型：GPT-6，思考强度：未知。作业链损坏时仍可打开单关和重建编排，不静默改写文件。
def _jobs(directory):
    jobs = []
    for file in sorted(directory.glob("*.json")):
        if not store.valid_job_code(file.stem):
            continue
        try:
            path = model.auto_play_file(directory, file.stem)
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, RecursionError, model.AutoPlayError):
            data = None
        if not isinstance(data, dict):
            data = {}
        level = data.get("level")
        # 模型：GPT-6，思考强度：未知。旧文件保留在作业库，未补齐战斗步骤不能加入作业链。
        jobs.append({"code": file.stem, "name": str(data.get("name") or file.stem),
                     "needsSetup": not data.get("battle"),
                     "level": level if isinstance(level, dict) else {}})
    error = ""
    try:
        chain = model.read_auto_play_chain(directory)
        playable = {item["code"] for item in jobs if not item["needsSetup"] and item["level"]}
        for index, row in enumerate(chain, 1):
            if row["code"] not in playable:
                error = f"作业链第 {index} 项已失效，请移除或更换后保存"
                break
    except model.AutoPlayError as exc:
        chain, error = [], str(exc)
    return {"jobs": jobs, "current": store.read_current_code(directory),
            "chain": chain, "chainError": error}


def register_auto_play(app, jobs_dir):
    routes = Blueprint("auto_play", __name__, url_prefix="/auto-play")
    # 模型：GPT-6，思考强度：未知。只在服务启动时取一次版本，避免旧进程冒充磁盘上的新版。
    revision = editor_revision(Path(__file__).parent)

    @routes.errorhandler(model.AutoPlayError)
    def invalid(exc):
        return jsonify(msg=str(exc)), 400

    @routes.errorhandler(FileNotFoundError)
    def missing(exc):
        return jsonify(msg="没有找到该作业，请刷新作业列表"), 404

    @routes.errorhandler(OSError)
    @routes.errorhandler(store.JobSetError)
    @routes.errorhandler(ValueError)
    def failed(exc):
        return jsonify(msg="普通关卡作业读写失败，请检查文件格式和目录权限"), 500

    @routes.get("")
    def editor():
        return current_app.send_static_file("auto-play.html")

    # 模型：GPT-6，思考强度：未知。无尽图库没有的世界用已有的普通关识别图。
    @routes.get("/world/<name>")
    def world_image(name):
        template = model._world_templates().get(name)
        if not template:
            abort(404)
        return send_from_directory(model.IMAGE_DIR, template, mimetype="image/png")

    @routes.get("/api")
    def options():
        # 模型：GPT-6，思考强度：未知。种植上限与执行器共用。
        # 模型：GPT-6，思考强度：未知。Flask 会对字典键排序，单独传入与游戏侧栏一致的顺序。
        return jsonify(editorRevision=revision, worlds=list(model._world_templates()), events=model.EVENT_MAPS,
                       eventWorlds={scene: list(maps) for scene, maps in model.EVENT_MAPS.items()},
                       memoryPlantLimit=model.MEMORY_PLANT_LIMIT,
                       gameplays=model.GAMEPLAYS, playRules=model.PLAY_RULES, artifacts=list(OUTER_ARTIFACTS),
                       actions=list(action_specs().values()),
                       plants=sorted(model._plant_template_index()),
                       examples=_examples(), **_jobs(model.auto_play_dir(jobs_dir())))

    @routes.post("/check")
    def check():
        # 模型：GPT-6，思考强度：未知。导入、导出均只校验，不切换当前作业。
        data = _body()
        raw = parse_text(data["text"]) if "text" in data else data.get("job")
        if data.get("format") == "txt":
            return jsonify(ok=True, text=dump_text(raw))
        return jsonify(ok=True, job=_editable_job(raw))

    # 模型：GPT-6，思考强度：未知。整链校验后原子替换，只存代码和次数，空列表表示清空链。
    @routes.post("/chain")
    def chain():
        directory = model.auto_play_dir(jobs_dir())
        rows = _body().get("chain")
        with store._JOB_WRITE_LOCK:
            model.resolve_auto_play_chain(directory, rows)
            directory.mkdir(parents=True, exist_ok=True)
            store._write_job_json(model.auto_play_chain_path(directory), rows, indent=2)
            return jsonify(**_jobs(directory))

    @routes.route("/job", methods=["GET", "POST"])
    def job():
        directory = model.auto_play_dir(jobs_dir())
        if request.method in ("GET", "HEAD"):
            path = model.auto_play_file(directory, request.args.get("code"))
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            # 模型：GPT-6，思考强度：未知。旧作业只有关卡信息，打开时给作者一份空棋盘，不写回文件。
            if (isinstance(data, dict) and data.get("action") == "locate"
                    and isinstance(data.get("level"), dict) and set(data) <= {"name", "level", "action"}):
                level = model._event_level(data["level"])
                return jsonify(needsSetup=True, job={
                    "name": data.get("name") or level["world"],
                    "action": "memory_battle" if level["scene"] == "回忆之旅" else "realm_battle",
                    "level": dict(level, gameplay="常规"), "cards": [],
                    "battle": {"steps": [], "multi_cooldown": True},
                })
            return jsonify(job=_editable_job(data))

        data = _body()
        raw = _editable_job(data.get("job"))
        code = data.get("code", "")
        create = code == ""
        if create:
            code = uuid.uuid4().hex
        path = model.auto_play_file(directory, code)
        # 引擎的写锁可重入。连续完成保存、切换当前作业，防止删除请求插入两步之间。
        with store._JOB_WRITE_LOCK:
            if not create and not path.is_file():
                raise FileNotFoundError
            directory.mkdir(parents=True, exist_ok=True)
            if store.save_local_job(directory, code, raw, create_only=create) is None:
                return jsonify(msg="作业代码重复，请重试"), 409
            store.update_job_selection(directory, {"code": code})
            return jsonify(code=code, **_jobs(directory))

    @routes.post("/delete")
    def delete():
        directory = model.auto_play_dir(jobs_dir())
        code = _body().get("code")
        model.auto_play_file(directory, code)
        # 模型：GPT-6，思考强度：未知。同一份作业可能出现多次。删除失败时还原整条链。
        with store._JOB_WRITE_LOCK:
            old = model.read_auto_play_chain(directory)
            kept = [row for row in old if row["code"] != code]
            if old != kept:
                store._write_job_json(model.auto_play_chain_path(directory), kept, indent=2)
            try:
                store.delete_local_job(directory, code)
            except (OSError, ValueError, store.JobSetError):
                if old != kept:
                    store._write_job_json(model.auto_play_chain_path(directory), old, indent=2)
                raise
            return jsonify(**_jobs(directory))

    app.register_blueprint(routes)

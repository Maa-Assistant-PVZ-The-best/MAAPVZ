"""桌面与安卓共用的无尽作业集接口。入口提供目录，存储层负责文件与世界绑定。"""

from pathlib import Path

from flask import Blueprint, current_app, jsonify, request

from agent.jobset import storage
from agent.jobset.compile import compile_jobset


def _job_code(data):
    code = data.get("code") if isinstance(data, dict) else None
    if isinstance(code, str) and storage.valid_job_code(code.strip()):
        return code.strip()
    return None


def _job_exists(code):
    return jsonify(status="exists", msg="作业集已存在：" + code), 412


def register_endless_jobs(app, jobs_dir, *, compiler=compile_jobset):
    """注册原有的五个 URL。每次请求读取当前实例的目录，导入和普通保存共用编译器。"""
    routes = Blueprint("endless_jobs", __name__)

    def directory():
        path = Path(jobs_dir())
        path.mkdir(parents=True, exist_ok=True)
        return path

    @routes.errorhandler(storage.JobSetError)
    @routes.errorhandler(OSError)
    @routes.errorhandler(ValueError)
    def failed(exc):
        return jsonify(status="error", msg=str(exc)), 500

    @routes.get("/list_jobs")
    def list_jobs():
        root = directory()
        selection = storage.read_job_selection(root)
        jobs = storage.list_local_jobs(root, selection["code"])
        return jsonify(status="success", jobs=jobs, current=selection["code"],
                       chain_blocks_version=2, chain=selection["chain"], fallback=selection["fallback"])

    @routes.post("/save_job")
    def save_job():
        data = request.get_json(silent=True)
        code = _job_code(data)
        if code is None:
            return jsonify(status="error", msg="作业集代码仅限字母、数字、_ 和 -，不能使用保留名 current"), 400
        root = Path(jobs_dir())
        create_only = request.headers.get("If-None-Match", "").strip() == "*"
        if create_only and (root / f"{code}.json").exists():
            return _job_exists(code)
        try:
            data = compiler(data, log=lambda message: print(f"[compile] {message}", flush=True))
        except Exception as exc:
            current_app.logger.exception("作业集编译失败")
            return jsonify(status="error", msg=f"作业集编译失败（未保存）: {exc}"), 500
        # 编译期间另一请求可能已占用同一代码，存储层在写锁内再次检查。
        root.mkdir(parents=True, exist_ok=True)
        world = storage.save_local_job(root, code, data, create_only=create_only,
                                       importing=request.headers.get("X-Job-Import", ""))
        if world is None:
            return _job_exists(code)
        return jsonify(status="success", code=code, chain_world=world, msg="已保存作业集 " + code + "（含预编译）")

    @routes.get("/load_job")
    def load_job():
        code = _job_code(request.args.to_dict())
        if code is None:
            return jsonify(status="error", msg="作业集代码不合法"), 400
        try:
            job = storage.load_local_job(directory(), code)
        except FileNotFoundError:
            return jsonify(status="error", msg="作业集不存在: " + code), 404
        return jsonify(status="success", job=job)

    @routes.post("/delete_job")
    def delete_job():
        code = _job_code(request.get_json(silent=True))
        if code is None:
            return jsonify(status="error", msg="作业集代码不合法"), 400
        try:
            cleared = storage.delete_local_job(directory(), code)
        except FileNotFoundError as exc:
            return jsonify(status="error", msg=str(exc)), 404
        msg = "已删除作业集 " + code + ("（同时清空当前作业集）" if cleared else "")
        return jsonify(status="success", msg=msg)

    @routes.post("/set_current_job")
    def set_current_job():
        try:
            storage.update_job_selection(directory(), request.get_json(silent=True))
        except ValueError as exc:
            return jsonify(status="error", msg=str(exc)), 400
        except FileNotFoundError as exc:
            return jsonify(status="error", msg=str(exc)), 404
        return jsonify(status="success", msg="已保存选择")

    app.register_blueprint(routes)

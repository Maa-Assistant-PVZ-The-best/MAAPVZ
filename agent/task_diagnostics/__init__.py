"""Agent 自有诊断。导入时不启动线程，不创建目录，不改动框架的日志配置。"""

# 模型：gpt-6.3-astra，思考强度：ultra
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from pathlib import Path
import sys

from .recorder import Recorder
from .session import format_event


_recorder = None
_current = ContextVar("diagnostic_action", default=None)


def start(root=None, **options):
    global _recorder
    if _recorder is None:
        _recorder = Recorder(root or Path(__file__).resolve().parents[2] / "debug", **options)
    return _recorder


def shutdown():
    global _recorder
    recorder, _recorder = _recorder, None
    if recorder:
        recorder.close()


def begin(task_id, entry):
    if recorder := _recorder:
        recorder.begin(task_id, entry)


def observe(task_id, node, **options):
    if recorder := _recorder:
        recorder.observe(task_id, node, **options)


def finish(task_id, status, **options):
    if recorder := _recorder:
        recorder.finish(task_id, status, **options)


def notice(module, msg):
    """仅供固定、已脱敏的操作提示。永不将控制台文本复制到诊断文件。"""
    try:
        print(f"[{module}] {msg}", file=sys.stderr, flush=True)
    except Exception:
        pass


def _emit(module, label, fields, *, progress=False):
    scope = _current.get()
    if not scope:
        return
    recorder, run, _ = scope
    if run:
        try:
            with recorder.lock:
                if run.active:
                    run.add(recorder.clock(), format_event(module, label, fields),
                            progress=progress, level=fields.get("level"))
        except Exception:
            recorder.error = True  # 记录失败不能改变动作返回值或掩盖业务异常。


def record(module, event, **fields):
    _emit(module, event, fields)


def progress(module, stage, **fields):
    _emit(module, stage, fields, progress=True)


def retry(module, stage, *, count, threshold=2, **fields):
    record(module, stage, count=count, **fields)
    if count < threshold:
        return False
    scope = _current.get()
    if not scope:
        return count == threshold
    warned = scope[2]
    key = (module, stage)
    if key in warned:
        return False
    warned.add(key)
    return True


def recovered(module, stage):
    if scope := _current.get():
        scope[2].discard((module, stage))


def stopping():
    """动作已观察到框架请求停止，无法从 stopping 推断发起人。"""
    scope = _current.get()
    if scope and scope[1]:
        recorder, run, _ = scope
        with recorder.lock:
            if run.active and not run.stopping:
                run.stopping = True
                record("流程", "框架正在停止发起方未确认")


@contextmanager
def child():
    """同步 run_task 只算子步骤。不同编号的子任务不会借用父任务的状态。"""
    scope = _current.get()
    if not scope or not scope[1]:
        yield
        return
    recorder, run, _ = scope
    with recorder.lock:
        run.children += 1
    try:
        record("流程", "子流程开始")
        yield
    finally:
        record("流程", "子流程结束")
        with recorder.lock:
            run.children -= 1


def track(func):
    """只记录动作结果，任务的成败由独立的终态事件判断。"""
    @wraps(func)
    def wrapped(self, context, argv, *args, **kwargs):
        recorder = _recorder
        run = None
        if recorder:
            try:
                detail = argv.task_detail
                run = recorder.begin(detail.task_id, getattr(detail, "entry", None), action=True)
            except Exception:
                pass  # 缺少编号时不按名称拼接，提醒仅在当前动作内去重。
        token = _current.set((recorder, run, run.warned if run else set()))
        try:
            record("动作", "开始执行")
            try:
                value = func(self, context, argv, *args, **kwargs)
            except Exception:
                record("动作", "执行异常")
                raise
            if func.__name__ == "analyze":
                record("动作", "识别返回")
            else:
                result = value if type(value) is bool else getattr(value, "success", None)
                record("动作", "执行返回", confirmed=result)
            return value
        finally:
            _current.reset(token)
    return wrapped

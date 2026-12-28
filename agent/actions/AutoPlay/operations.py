"""与无尽共用的通用动作及批量操作。作业只保存动作名和数值参数。"""
# 模型：GPT-6，思考强度：未知
import json
from functools import lru_cache
from types import SimpleNamespace

from agent.jobset import dsl
from .common import AutoPlayError, REPO_ROOT, check_stop, custom_context

_DATA = REPO_ROOT / "game_assist_tools" / "endless_setup" / "static" / "data"
_LIMITS = {"slot": 8, "cps": 100, "waveMs": 600000, "ms": 60000, "times": 9999}


@lru_cache(maxsize=1)
def action_specs():
    items = json.loads((_DATA / "action" / "generic.json").read_text(encoding="utf-8"))["actions"]
    specs = {a["id"]: a for a in items if a["id"] in
             ("wave", "bean", "speed", "timed_wave", "form", "missile", "artifact")}
    # 模型：GPT-6，思考强度：未知。编辑器与运行时共用同一组参数范围。
    for spec in specs.values():
        for field in spec.get("params", []):
            limit = _LIMITS[field["key"]]
            field["max"] = min(field.get("max", limit), limit)
    return specs


def generic_step(step):
    aid = step.get("action")
    if not isinstance(aid, str) or aid not in action_specs():
        raise AutoPlayError("请选择已支持的通用动作")
    spec = action_specs()[aid]
    raw = step.get("params", {})
    params = {}
    if not isinstance(raw, dict):
        raise AutoPlayError("通用动作参数必须是对象")
    for field in spec.get("params", []):
        key = field["key"]
        value = raw.get(key, field["def"])
        low, high = field["min"], field["max"]
        if type(value) is not int or not low <= value <= high:
            raise AutoPlayError(f"{spec['name']}的{field['label']}应为 {low} 至 {high} 的整数")
        params[key] = value
    if set(raw) - params.keys():
        raise AutoPlayError(f"{spec['name']}含有不支持的通用动作参数")
    return {"op": "generic", "action": aid, "params": params}


def generic_command(step):
    # 仅从随包发布的动作表读 DSL，禁止导入的作业传入命令、节点名或坐标键。
    spec = action_specs()[step["action"]]
    fields = {k: spec[k] for k in ("dsl", "dslTemplate", "repeatParam", "comboWatchOff") if k in spec}
    result = dsl.generic_dsl(spec["id"], dsl.load_coords(), params={**fields, **step["params"]})
    if not result["dsl"] or result["missing"]:
        raise AutoPlayError(f"无法生成{spec['name']}动作：{result['missing']}")
    return result["dsl"]


def batch(context, command, points=None, deadline=None):
    from ..batch_swipe import BatchSwipe

    check_stop(context, deadline)
    runner = BatchSwipe()
    if points:
        # 卡片位置会随传送带变化。仅给这次调用增加两个点，保留全局坐标表。
        runner.COORDS = {**runner.COORDS, **points}
    argv = SimpleNamespace(node_name="AutoPlayBattle", task_detail=getattr(context, "task_detail", None),
                           custom_action_param=command)
    if not runner.run(custom_context(context), argv):
        raise AutoPlayError("BatchSwipe 执行动作失败，已停止本局作业")
    check_stop(context, deadline)

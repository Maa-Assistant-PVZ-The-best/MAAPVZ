"""中文作业的局内步骤。只读写数据，完整作业仍交给 job.py 校验。"""

# 模型：GPT-6，思考强度：未知
import re
from itertools import groupby

from ..core.common import AutoPlayError
from .job import DEFAULT_COLS, DEFAULT_ROWS
from ..battle.operations import action_specs, generic_step


# 模型：GPT-6，思考强度：未知。砸罐子沿用棋盘的行列、时长和连续落点写法。
_BOARD = {"deploy": "种植", "bean": "喂豆", "shovel": "铲除", "tapcell": "砸罐子"}
_SIMPLE = {"start": "开始战斗", "restart": "重开"}
_WAIT = {"deploy_ready": "等植物", "sun": "等阳光", "bean": "等能量豆"}
_OPS = {label: op for table in (_BOARD, _SIMPLE, _WAIT) for op, label in table.items()}
_OPS["等来卡"] = "deploy_ready"
_USE_JSON = "该步骤含有文本格式未支持的操作或参数，请使用 JSON"


def _number(text):
    if not re.fullmatch(r"[0-9]{1,10}", text):
        raise AutoPlayError(f"「{text}」应为非负整数")
    return int(text)


def _options(words, fields):
    values = {}
    for word in words:
        name, sep, value = word.partition("=")
        if not sep or name not in fields:
            raise AutoPlayError(f"不支持参数「{word}」")
        key = fields[name]
        if key in values:
            raise AutoPlayError(f"参数「{name}」重复")
        values[key] = _number(value)
    return values


def _board_steps(op, args):
    step = {"op": op}
    if op == "tapcell":
        step["ms"] = 100
    fields = {"时长": "ms"}
    if op == "deploy":
        if not args:
            raise AutoPlayError("种植需要植物名和落点")
        step["plant"] = args.pop(0)
        fields["超时"] = "ready_timeout_ms"
    cells, options = [], []
    for arg in args:
        if arg == "试种" and op == "deploy" and not step.get("try_next"):
            step["try_next"] = True
        elif "=" in arg:
            options.append(arg)
        else:
            m = re.fullmatch(r"([0-9]+),([0-9]+)", arg)
            if not m:
                raise AutoPlayError(f"「{arg}」请写成行,列，例如 2,5")
            row, col = _number(m[1]), _number(m[2])
            if not (1 <= row <= DEFAULT_ROWS and 1 <= col <= DEFAULT_COLS):
                raise AutoPlayError(f"落点「{arg}」超出棋盘")
            cells.append([row, col])
    if not cells:
        raise AutoPlayError(f"{_BOARD[op]}至少需要一个落点，例如 2,5")
    step.update(_options(options, fields))
    if step.get("ready_timeout_ms") == 0:
        raise AutoPlayError("种植超时必须大于零")
    return [dict(step, cell=cell) for cell in cells]


def parse_step(line: str) -> list[dict]:
    """解析单行。连续落点按输入顺序展开，任何多余参数都报错。"""
    # 模型：GPT-6，思考强度：未知。兼容中文输入和手写坐标中逗号两边的空格。
    words = re.sub(r"(?<=\d)[ \t]*[,，][ \t]*(?=\d)", ",", line).split()
    if not words:
        raise AutoPlayError("操作不能为空")
    name, *args = words
    op = _OPS.get(name)
    if name in _BOARD.values():
        return _board_steps(op, args)
    if op in _SIMPLE:
        if args:
            raise AutoPlayError(f"{name}不接受参数")
        return [{"op": op}]
    if name == "等待":
        if len(args) != 1:
            raise AutoPlayError("等待需要一个毫秒数，例如 等待 1000")
        return [{"op": "wait", "ms": _number(args[0])}]
    if name in _WAIT.values() or name == "等来卡":
        if not args:
            raise AutoPlayError(f"{name}缺少等待条件")
        condition = args.pop(0)
        until = {"type": op}
        if op == "deploy_ready":
            if "=" in condition:
                raise AutoPlayError(f"{name}需要植物名")
            until["plant"] = condition
        else:
            if condition in (">=", "<=", "==", ">", "<") and args:
                condition += args.pop(0)
            m = re.fullmatch(r"(>=|<=|==|>|<)?([0-9]+)", condition)
            if not m:
                raise AutoPlayError(f"{name}需要数量，例如 {name} >=1")
            until.update(op=m[1] or ">=", value=_number(m[2]))
        options = _options(args, {"超时": "timeout_ms", "间隔": "interval_ms"})
        return [{"op": "wait", "until": until, **options}]
    # 模型：GPT-6，思考强度：未知。动作名、参数名和边界取自编辑器同一份清单。
    for key, spec in action_specs().items():
        if spec["name"] == name:
            fields = {p["label"]: p["key"] for p in spec.get("params", [])}
            return [generic_step({"action": key, "params": _options(args, fields)})]
    raise AutoPlayError(f"未知操作「{name}」")


def _line(step):
    op = step["op"]
    if op in _SIMPLE:
        return _SIMPLE[op]
    if op == "generic":
        step = generic_step(step)
        spec = action_specs()[step["action"]]
        parts = [spec["name"]]
        for field in spec.get("params", []):
            parts.append(f"{field['label']}={step['params'][field['key']]}")
        return " ".join(parts)
    if op != "wait":
        raise AutoPlayError(_USE_JSON)
    if "until" not in step:
        return f"等待 {step['ms']}"
    until = step["until"]
    kind = until["type"]
    if kind == "deploy_ready":
        if set(until) - {"type", "plant", "op", "value"} or until["op"] != ">=" or until["value"] != 0:
            raise AutoPlayError(_USE_JSON)
        condition = until["plant"]
    elif kind in _WAIT and not set(until) - {"type", "op", "value"}:
        condition = f"{until['op']}{until['value']}"
    else:
        raise AutoPlayError(_USE_JSON)
    parts = [_WAIT[kind], condition]
    if step["timeout_ms"] != 300000:
        parts.append(f"超时={step['timeout_ms']}")
    if step["interval_ms"] != 250:
        parts.append(f"间隔={step['interval_ms']}")
    return " ".join(parts)


# 模型：GPT-6，思考强度：未知。只合并相邻且除落点外完全相同的步骤，等待和其他操作不跨组。
def dump_steps(steps) -> list[str]:
    def group_key(step):
        if step["op"] in _BOARD:
            return {k: v for k, v in step.items() if k != "cell"}
        return None

    lines = []
    for action, group in groupby(steps, group_key):
        if action is None:
            lines.extend(_line(step) for step in group)
            continue
        parts = [_BOARD[action["op"]]]
        if action["op"] == "deploy":
            parts.append(action["plant"])
        parts.extend(f"{step['cell'][0]},{step['cell'][1]}" for step in group)
        if action.get("try_next"):
            parts.append("试种")
        if action["ms"] != 100:
            parts.append(f"时长={action['ms']}")
        if "ready_timeout_ms" in action:
            parts.append(f"超时={action['ready_timeout_ms']}")
        lines.append(" ".join(parts))
    return lines

"""任务次数与方案参数分开读取，避免界面切换方案时覆盖次数。"""
import re


def read_rounds(context, node_name: str) -> int:
    """旧预设未指定次数时执行一次。零次跳过，不接受负数或小数。"""
    data = context.get_node_data(node_name) or {}
    value = data.get("attach", {}).get("rounds", 1)
    if not re.fullmatch(r"[0-9]+", str(value)):
        raise ValueError("次数必须是非负整数")
    return int(value)

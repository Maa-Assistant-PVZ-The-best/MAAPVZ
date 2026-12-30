"""任务次数与方案参数分开读取，避免界面切换方案时覆盖次数。"""
import re


def read_rounds(context, node_name: str) -> int:
    """次数必须为正整数，旧预设未指定时执行一次。"""
    data = context.get_node_data(node_name) or {}
    value = data.get("attach", {}).get("rounds", 1)
    if not re.fullmatch(r"0*[1-9][0-9]*", str(value)):
        raise ValueError("次数必须是正整数")
    return int(value)

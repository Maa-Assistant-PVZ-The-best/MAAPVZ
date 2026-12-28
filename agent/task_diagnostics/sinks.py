"""从宿主转发的 Maa 事件提取任务边界与进度，不反查远端对象。"""

# 模型：gpt-6.3-astra，思考强度：ultra
import sys

from agent import task_diagnostics as diag
from .session import ABORTS


# 模型：GPT-6，思考强度：未知
_STOP_ENTRY = "MaaTaskerPostStop"
_CANCELLED = 6000  # MaaStatusEnum.cancelled，旧版 SDK 没有此枚举成员。
_TERMINALS = {
    "Tasker.Task.Succeeded": "success",
    "Tasker.Task.Failed": "failed",
    "Tasker.Task.Stopped": "stopped",
    "Tasker.Task.Cancelled": "stopped",
}
_NODE_EVENTS = {
    "Node.PipelineNode.Starting": "node",
    "Node.PipelineNode.Failed": "node_failed",
    "Node.NextList.Failed": "miss",
    "Node.Action.Failed": "action_failed",
}


def _task_id(details):
    """MaaId 是有符号 64 位整数，0 表示无效。入口同名不代表同一次运行。"""
    if not isinstance(details, dict):
        return None
    value = details.get("task_id")
    if isinstance(value, str) and len(value) <= 19 and value.isascii() and value.isdecimal():
        value = int(value)
    if type(value) is int and 0 < value < 2**63:
        return value
    return None


def _task_event(msg, details):
    task_id = _task_id(details)
    if task_id is None:
        return
    entry = details.get("entry")
    if entry == _STOP_ENTRY:
        return
    if msg == "Tasker.Task.Starting":
        if isinstance(entry, str) and entry:
            diag.begin(task_id, entry)
    elif msg in _TERMINALS:
        # 模型：GPT-6，思考强度：未知
        # 原始回调保留消息名，6.0 的取消要看 status。旧版主动 StopTask 也可能
        # 返回 Succeeded + cancelled，故仅在 Failed 缺少状态码时按 reason 兜底。
        result = _TERMINALS[msg]
        if details.get("status") == _CANCELLED or (
            "status" not in details and result == "failed" and details.get("reason") == "cancelled"
        ):
            result = "stopped"
        diag.finish(task_id, result)


def _node_event(msg, details):
    # 只记整轮候选未命中，逐个候选的 Recognition.Failed 不代表没有进展。
    event = _NODE_EVENTS.get(msg)
    if event is None and msg != "Node.Action.Succeeded":
        return
    task_id = _task_id(details)
    if task_id is None:
        return
    name = details.get("name")
    # 模型：gpt-6.3-astra，思考强度：ultra
    # 5.16.1 实测：StopTask 后任务会返回 Succeeded。选项也可能把同名动作覆盖为 Click。
    if msg == "Node.Action.Succeeded":
        action = details.get("action_details")
        if (not isinstance(name, str) or name not in ABORTS or not isinstance(action, dict)
                or action.get("action") != "StopTask" or action.get("success") is not True):
            return
        event = "abort"
    if isinstance(name, str) and name and name != _STOP_ENTRY:
        diag.observe(task_id, name, event=event)


# 模型：gpt-6.3-astra，思考强度：ultra
def install(server, *, on_terminal):
    """每个 Agent 启动时安装一次。部分版本缺少某个监听器，分别尝试注册。

    5.16.1 的 add_*_sink 成功也返回 None。只依据实际收到的消息做记录。
    """
    try:
        from maa.tasker import TaskerEventSink

        class TaskEvents(TaskerEventSink):
            def on_raw_notification(self, tasker, msg, details):
                if not isinstance(msg, str):
                    return
                try:
                    _task_event(msg, details)
                except Exception:
                    pass  # 不让诊断异常越过 SDK 回调边界或中断开发宿主的退出路径
                if msg in _TERMINALS:
                    try:
                        on_terminal()
                    except Exception:
                        pass

        server.add_tasker_sink(sink=TaskEvents())
    except Exception:
        print("[诊断] 无法监听任务结果", file=sys.stderr, flush=True)

    try:
        from maa.context import ContextEventSink

        class NodeEvents(ContextEventSink):
            def on_raw_notification(self, context, msg, details):
                try:
                    _node_event(msg, details)
                except Exception:
                    pass

        server.add_context_sink(sink=NodeEvents())
    except Exception:
        print("[诊断] 无法监听节点进度", file=sys.stderr, flush=True)

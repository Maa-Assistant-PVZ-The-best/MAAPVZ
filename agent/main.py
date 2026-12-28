# 模型：gpt-6.3-astra，思考强度：ultra
import os
import sys
from pathlib import Path

_AGENT_DIR = Path(__file__).resolve().parent
# 兼容直接运行 agent/main.py 和原有插件的相对布局。诊断模块只从 agent 包导入。
sys.path.insert(0, str(_AGENT_DIR.parent))
sys.path.insert(0, str(_AGENT_DIR))
sys.path.insert(0, str(_AGENT_DIR / "select_plant"))

from maa.agent.agent_server import AgentServer
from maa.tasker import Tasker

import exit_watchdog  # 与选卡动作共用同一份开发宿主标记
from agent import task_diagnostics as diag
from agent.task_diagnostics import sinks


def _register_actions():
    """通过原有模块的装饰器注册动作与识别器，同时初始化 SDK 的回调参数。"""
    from actions.batch_swipe import BatchSwipe
    import my_action  # noqa: F401
    import my_reco  # noqa: F401
    import ExpressionRecognition  # noqa: F401
    import ocr_return_action  # noqa: F401
    import fragment_rank  # noqa: F401
    # 模型：GPT-6，思考强度：未知
    import plant_card_tool  # noqa: F401
    import select_plant  # noqa: F401
    import create_yard_id  # noqa: F401
    import share_publish  # noqa: F401
    import create_yard_hits  # noqa: F401
    import jobset.runtime  # noqa: F401
    import get_ui  # noqa: F401

    BatchSwipe.load_coords("./assets/resource/coords.json")


# 模型：gpt-6.3-astra，思考强度：ultra
def _configure_framework_logs():
    # AgentServer 的 init_option 在 5.16 只设置此目录，且每次启动都会打印弃用提示。
    try:
        if callable(getattr(Tasker, "set_log_dir", None)):
            Tasker.set_log_dir(Path("debug"))
        else:
            from maa.toolkit import Toolkit
            Toolkit.init_option("./")
    except Exception:
        print("[诊断] 无法设置框架日志目录", file=sys.stderr, flush=True)


def main():
    if len(sys.argv) < 2:
        print("[启动] 缺少宿主连接参数", file=sys.stderr, flush=True)
        sys.exit(1)

    if Path.cwd() != _AGENT_DIR:
        os.chdir(_AGENT_DIR)
    exit_watchdog.arm()
    _register_actions()
    _configure_framework_logs()
    try:
        try:
            diag.start()
        except Exception:
            print("[诊断] 无法初始化记录，任务继续", file=sys.stderr, flush=True)
        sinks.install(AgentServer, on_terminal=exit_watchdog.on_task_terminal)
        if AgentServer.start_up(sys.argv[-1]) is False:
            print("[启动] 无法连接宿主", file=sys.stderr, flush=True)
            sys.exit(1)
        try:
            AgentServer.join()
        finally:
            AgentServer.shut_down()
    finally:
        try:
            diag.shutdown()
        except Exception:
            print("[诊断] 未能完成记录收尾", file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()

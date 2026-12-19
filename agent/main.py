import os
import json
import sys
from pathlib import Path

current_file_path = Path(__file__).resolve()
current_script_dir = current_file_path.parent
project_root_dir = current_script_dir
# MXU owns the device. Never inherit experiment switches from a launcher shell.
if os.environ.get("PI_CONTROLLER"):
    for key in tuple(os.environ):
        if key.startswith("MAAPVZ_IOS_"):
            os.environ.pop(key)
_raw_ios_cfg = os.environ.get("MAAPVZ_IOS_RUNTIME_CONFIG", "").strip()
_ios_runtime_cfg = str(Path(_raw_ios_cfg).resolve()) if _raw_ios_cfg else ""
if _ios_runtime_cfg:
    os.environ["MAAPVZ_IOS_RUNTIME_CONFIG"] = _ios_runtime_cfg
if Path.cwd() != project_root_dir:
    os.chdir(project_root_dir)
    print(f"[启动] 工作目录已切换至: {Path.cwd()}")

sys.path.insert(0, str(project_root_dir))
sys.path.insert(0, str(project_root_dir / "agent"))
# select_plant 与 main.py 同级，都在 agent/ 下 -> project_root_dir/select_plant
sys.path.insert(0, str(project_root_dir / "select_plant"))

from maa.agent.agent_server import AgentServer
from maa.toolkit import Toolkit
from maa.custom_action import CustomAction

# ★ 退出看门狗：宿主（MFA/VSCode）死了 agent 随之退出。
#   VSCode 扩展宿主下额外武装「停任务即退出」——扩展每次 startTask 会重拉
#   死掉的 agent，等于改代码->停->重跑即生效；桌面端 MFAAvalonia 复用进程，
#   绝不能停任务即退（否则第二次任务 custom 全废，2026-10-04 打包版实测）。
import exit_watchdog
exit_watchdog.arm(AgentServer)

from actions.batch_swipe import BatchSwipe

import my_action
import my_reco
import ExpressionRecognition
import ocr_return_action
import fragment_rank  # noqa: F401
import actions
import select_plant
# 创意庭院：关卡 ID 的 OCR 提取（CreateYardOCRLevelID）与 Shell 输入（CreateYardInputLevelID）
import create_yard_id  # noqa: F401
# 创意庭院「分享到抖音」：点开关卡卡片并发布（ShareClickLevelPublish）
import share_publish  # noqa: F401
# 创意庭院：每轮入口清零自重试节点的命中次数（CreateYardResetHits）
import create_yard_hits  # noqa: F401
# 无尽挑战重构：作业集运行时（JobSetLoad / JobSetLevel / JobSetSlot ...）
import jobset.runtime  # noqa: F401
# 自动获取广告的ui位置，采用获取控件树的方式
import get_ui # noqa: F401


if _ios_runtime_cfg:
    sys.path.insert(0, str(current_script_dir.parent))  # shared iOS-only menu verifier
    BatchSwipe.configure_runtime_coords(_ios_runtime_cfg)
else:
    BatchSwipe.load_coords('./assets/resource/coords.json')



@AgentServer.custom_action("IOSConfirmationFailed")
class IOSConfirmationFailed(CustomAction):
    def run(self, context, argv):
        raw = getattr(argv, "custom_action_param", None)
        param = json.loads(raw) if isinstance(raw, str) and raw else raw
        reason = (param.get("原因") if isinstance(param, dict) else None) or "未取得手机确认结果"
        print(f"[iOS] {reason}，停止任务", file=sys.stderr)
        context.tasker.post_stop()
        return False


def _log_ios_start(folder, **record):
    line = json.dumps(record, ensure_ascii=False)
    print("[iOS:启动] " + line, file=sys.stderr)
    with (Path(folder) / "startup.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(line + "\n")


@AgentServer.custom_action("IOSPrepare")
class IOSPrepare(CustomAction):
    """Controller-attached entry action. Do not open a second XDB connection."""
    session = None

    def run(self, context, argv):
        try:
            import time
            from ios.runner import Size, CONFIG
            from ios import device
            from ios.tasks import is_editor_route
            from ios.controller import classify_frame
            spec = json.loads(os.getenv("PI_CONTROLLER") or "{}")
            if str(spec.get("type", "")).lower() != "ios":
                raise RuntimeError("MXU 未选用 iOS 控制器")
            # The stock editor is a host action, not a game/device operation.
            if is_editor_route(context, argv.node_name):
                return True
            session = self.session
            session.on_transition("task")
            create_yard_id.LEVEL_ID_STORE.clear()
            os.environ["MAAPVZ_PLATFORM"] = "ios"
            os.environ["MAAPVZ_IOS_RUNTIME_CONFIG"] = str(session.runtime_coords_path)
            BatchSwipe.configure_runtime_coords(str(session.runtime_coords_path))
            BatchSwipe._IOS_FRAME_SYNC = session.sync_runtime_coords
            tasker = context.tasker
            controller = tasker.controller
            session.udid = device.verify_usb_target(controller, spec)
            if tasker.stopping:
                return False
            if argv.node_name == "关闭游戏_选择渠道服":
                _log_ios_start(session.folder, entry=argv.node_name, device=controller.resolution,
                               mode="关闭游戏")
                return bool(controller.post_stop_app(CONFIG["game_bundle_id"]).wait().succeeded)
            cold_start = argv.node_name == "启动游戏_选择渠道服"
            if cold_start and not controller.post_start_app(CONFIG["game_bundle_id"]).wait().succeeded:
                raise RuntimeError("iOS 启动游戏失败")
            deadline = time.monotonic() + 25
            frame_state = "empty"
            while controller.connected and not tasker.stopping and time.monotonic() < deadline:
                capture = controller.post_screencap().wait()
                frame = capture.get() if capture.succeeded else None
                frame_state = classify_frame(frame)
                if frame_state == "normal":
                    break
                # For startup only, valid landscape geometry is enough to
                # prepare the overlay. The login pipeline will wait for its
                # visual controls; a loading frame cannot authorize input.
                if (cold_start and frame_state in ("black", "white_loading")
                        and frame.shape[0] == 720 and frame.shape[1] > 720):
                    break
                time.sleep(0.35)
            else:
                if not controller.connected:
                    raise RuntimeError("连接已断开")
                if tasker.stopping:
                    return False
                raise RuntimeError(f"等待横屏游戏画面超时（最后画面：{frame_state}）")
            h, w = frame.shape[:2]
            if h != 720:
                raise RuntimeError(f"需要 720 短边，当前 {w}×{h}")
            session.frame_shape = (h, w)
            overrides = session.prepare_overrides(Size(w, h))
            _log_ios_start(session.folder, entry=argv.node_name, device=controller.resolution,
                           frame=[w, h], orientation="landscape")
            for entry in ("启动游戏_选择渠道服", "关闭游戏_选择渠道服"):
                overrides.pop(entry, None)
            if not session.has_action_sink:
                raise RuntimeError("MXU 未转发动作事件，无法检查触控")
            if not context.override_pipeline(overrides):
                raise RuntimeError("iOS 资源适配失败")
            if frame_state == "normal":
                session.sync_runtime_coords(frame)
            print(f"[iOS] MXU 已接管 {argv.node_name}，画面 {w}×{h}（{frame_state}）", file=sys.stderr)
            return True
        except Exception as exc:
            print(f"[iOS] 初始化失败，停止任务 {exc}", file=sys.stderr)
            context.tasker.post_stop()
            return False


def main():
    Toolkit.init_option("./")

    if len(sys.argv) < 2:
        print("错误：缺少 socket_id 参数")
        print("使用方法: python main.py <socket_id>")
        sys.exit(1)

    socket_id = sys.argv[-1]
    print(f"[启动] socket_id = {socket_id}")

    desktop_ios = bool(os.environ.get("PI_CONTROLLER") and
                       json.loads(os.environ["PI_CONTROLLER"]).get("type", "").lower() == "ios")
    if desktop_ios or _ios_runtime_cfg:
        sys.path.insert(0, str(current_script_dir.parent))
        from ios.daily_wood import IOSDailyWoodIcon, NAME
        if not AgentServer.register_custom_recognition(NAME, IOSDailyWoodIcon()):
            raise RuntimeError("iOS 旅行原木图标识别器注册失败")
        from ios.yard_share import (
            PICK_ACTION, INCOMPLETE_ACTION, IOSPickYardShareChannel, IOSYardShareUncompleted,
        )
        for name, action in ((PICK_ACTION, IOSPickYardShareChannel()),
                             (INCOMPLETE_ACTION, IOSYardShareUncompleted())):
            if not AgentServer.register_custom_action(name, action):
                raise RuntimeError(f"iOS 庭院分享动作注册失败：{name}")
    if desktop_ios:
        root = current_script_dir.parent
        sys.path.insert(0, str(root))
        from ios.runner import Session, ASSETS, Catalog, CONFIG
        from ios.tasks import DesktopLog, DesktopResults
        IOSPrepare.session = Session(root / "debug" / f"ios-{os.getpid()}")
        IOSPrepare.session.scene_resolver.diagnostic_dir = None
        catalog = Catalog(ASSETS / "interface.json", CONFIG)
        sink = DesktopLog(IOSPrepare.session)
        AgentServer.add_context_sink(sink)
        AgentServer.add_tasker_sink(DesktopResults(sink, {t["entry"]: k for k, t in catalog.tasks.items()}))

    AgentServer.start_up(socket_id)
    print("[启动] AgentServer 已启动")
    AgentServer.join()
    AgentServer.shut_down()
    print("[启动] AgentServer 已关闭")


if __name__ == "__main__":
    main()

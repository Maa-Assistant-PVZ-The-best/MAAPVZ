"""MaaPVZ 真机 Runner（通用 iOS FrameSpace 适配架构）。"""
from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import subprocess
import sys
import time
from dataclasses import astuple
from datetime import datetime
from pathlib import Path

from PIL import Image
from maa.agent_client import AgentClient
from maa.define import LoggingLevelEnum
from maa.resource import Resource
from maa.tasker import Tasker

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import device
from controller import IOSPlatformController
from interface import Catalog, merge_nodes
from ios.geometry import CoordinateProvider, LayoutProvider, Size, detect_content_rect, validate_landscape
from ios.scenes import SceneResolver
from resource_adapter import ResourceAdapter
from task_outcomes import TaskOutcome, evaluate_task_outcome
from tasks import run_task

ASSETS = ROOT / "assets" if (ROOT / "assets/interface.json").is_file() else ROOT
BASE = ASSETS / "resource"
CONFIG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
HOME_NODES = ["定位_主界面_ui_" + label for label in ("商店", "日常", "竞技", "植物")]
PLATFORM = json.loads((HERE / "profiles/platform.json").read_text(encoding="utf-8"))


class Session:
    def __init__(self, folder: Path, *, world: str | None = None, profile_override: str | None = None):
        self.folder = Path(folder).resolve()
        self.controller = self.resource = self.tasker = self.last = None
        self.deadline = time.monotonic() + CONFIG["task_timeout_seconds"]
        self.agent_client = None
        self.agent_proc = None
        self.world = world
        self.profile_override = profile_override
        self.layout_provider = LayoutProvider()
        self.scene_resolver = SceneResolver(
            self.layout_provider,
            diagnostic_dir=folder / "diagnostics",
            world=world,
        )
        self.resource_adapter = ResourceAdapter()
        self.runtime_coords_path = folder / "ios_runtime_coords.json"
        self._last_written_revision = -1
        self.unadapted_nodes: dict[str, list[str]] = {}
        self.allow_unadapted: bool = False
        self.last_sink = None
        self.has_action_sink = False
        self._original_nodes = None
        entry = getattr(sys.modules.get("__main__"), "__file__", "")
        self.ranked_trial = bool(entry and Path(entry).resolve() == HERE / "tools/phase5_3_ranked149.py")

    def prepare_overrides(self, size):
        from ios.tools.audit_ios_nodes import load_android_nodes
        if self._original_nodes is None:
            nodes, errors = load_android_nodes()
            if errors or not nodes:
                raise RuntimeError(f"原版节点读取失败: {errors[:2]}")
            self._original_nodes = nodes
        nodes = self._original_nodes
        overrides = self.resource_adapter.task_overrides(nodes, size, ranked_trial=self.ranked_trial)
        missing = self.resource_adapter.audit_task_overrides(list(nodes), nodes, overrides)
        self.unadapted_nodes = {item["node"]: item["missing_fields"] for item in missing}
        self.unadapted_nodes.update(self.resource_adapter.blocked_fields)
        for name, fields in self.unadapted_nodes.items():
            for field in fields:
                if field != "roi":
                    overrides.get(name, {}).pop(field, None)
        return overrides

    def on_transition(self, reason: str, frame_size: Size | None = None) -> None:
        self.layout_provider.invalidate()
        self.scene_resolver.reset_hold()
        self._last_written_revision = -1
        CoordinateProvider.write_unsafe_runtime_config(
            self.runtime_coords_path,
            f"transition:{reason}",
            frame_size or Size(1558, 720),
        )

    def wait(self, job, seconds=12):
        limit = min(self.deadline, time.monotonic() + seconds)
        while not job.done:
            if time.monotonic() >= limit:
                raise TimeoutError("Maa 操作超时")
            time.sleep(0.04)
        if not job.succeeded:
            raise RuntimeError("Maa 操作失败，请检查日志和 USB 连接")
        return job

    def sync_runtime_coords(self, frame, *, forced_scene: str | None = None):
        fh, fw = frame.shape[:2]
        frame_size = Size(fw, fh)
        validate_landscape(frame_size)
        if forced_scene:
            state, snap = self.scene_resolver.resolve(frame, forced_scene=forced_scene)
        else:
            state, snap = self.scene_resolver.resolve(frame)
        if snap is None:
            CoordinateProvider.write_unsafe_runtime_config(
                self.runtime_coords_path,
                f"unsafe_scene:{state.base_scene}",
                frame_size, content_rect=detect_content_rect(frame), world=self.world,
            )
            self._last_written_revision = -1
        elif snap.revision != self._last_written_revision:
            CoordinateProvider.write_runtime_config(
                self.runtime_coords_path,
                snap,
                layout_safe=(snap.status.value != "unverified"),
            )
            self._last_written_revision = snap.revision
        return snap

    def load(self, frame_size: Size | None = None, logical=True, roots=(BASE,)):
        if not all(
            (BASE / "model" / "ocr" / name).is_file()
            for name in ("det.onnx", "rec.onnx", "keys.txt")
        ):
            raise RuntimeError("缺少中文 OCR 模型，请运行 tools/configure.py")
        self.resource = Resource()
        self.resource.use_cpu()
        for root in roots:
            self.wait(self.resource.post_bundle(root), 25)
        ios_bundle = self.resource_adapter.resource_bundle_dir()
        if logical and ios_bundle is not None:
            if any((ios_bundle / "pipeline").glob("projected_*.json")):
                # Maa also imports raw pipeline files. Exclude drafts before parsing.
                import shutil
                from tempfile import mkdtemp
                self.folder.mkdir(parents=True, exist_ok=True)
                filtered = Path(mkdtemp(prefix="bundle-", dir=self.folder))
                shutil.copytree(ios_bundle, filtered, dirs_exist_ok=True,
                                ignore=shutil.ignore_patterns("projected_*.json"))
                ios_bundle = filtered
            self.wait(self.resource.post_bundle(ios_bundle))
        if logical:
            target_size = frame_size or Size(1558, 720)
            overrides = self.prepare_overrides(target_size)
            if not self.resource.override_pipeline(overrides):
                raise RuntimeError("iOS 平台覆盖加载失败")
        self.tasker = self.tasker or Tasker()
        if not self.tasker.bind(self.resource, self.controller):
            raise RuntimeError("Tasker 绑定失败")

    def capture(self, name=None):
        frame = self.wait(self.controller.post_screencap()).get()
        if frame is None or not frame.size:
            raise RuntimeError("截图为空")
        self.last = frame
        if name:
            self.save(name)
        if frame[::4, ::4].max() < 16:
            raise RuntimeError("黑屏")
        return frame

    def save(self, name):
        Image.fromarray(self.last[:, :, 2::-1]).save(self.folder / (name + ".png"))

    def recognize(self, name, frame):
        definition = self.resource.get_node_object(name)
        if not definition:
            raise ValueError("找不到节点 " + name)
        rec = definition.recognition
        if rec.type not in ("TemplateMatch", "OCR", "And", "Or"):
            raise RuntimeError("不支持的识别类型 " + str(rec.type))
        job = self.tasker.post_recognition(rec.type, rec.param, frame)
        try:
            self.wait(job)
        except RuntimeError:
            if not job.failed:
                raise
        detail = job.get()
        node = detail.nodes[-1].recognition if detail and detail.nodes else None
        box = astuple(node.box) if node and node.hit and node.box else None
        candidates = (
            node.raw_detail.get("all", [])
            if node and isinstance(node.raw_detail, dict)
            else []
        )
        score = max(
            (item["score"] for item in candidates if isinstance(item, dict) and "score" in item),
            default=None,
        )
        record = {
            "node": name,
            "roi": getattr(rec.param, "roi", None),
            "hit": bool(box),
            "box": box,
            "score": getattr(node.best_result, "score", None) if box else score,
        }
        logging.info(json.dumps(record, ensure_ascii=False))
        return box

    def close(self):
        if self.tasker and self.tasker.running:
            stop = self.tasker.post_stop()
            until = time.monotonic() + 4
            while not stop.done and time.monotonic() < until:
                time.sleep(0.05)
        self.stop_agent()
        if isinstance(self.controller, IOSPlatformController):
            self.controller.release()
        self.tasker = self.resource = self.controller = None

    def start_agent(self):
        self.agent_client = AgentClient()
        if not self.agent_client.bind(self.resource):
            raise RuntimeError("Agent 绑定失败")
        self.agent_client.set_timeout(20000)

        child_env = os.environ.copy()
        # Only the actual trial entry point may opt in, never a task, preset or inherited shell flag.
        if self.ranked_trial:
            child_env["MAAPVZ_IOS_RANKED_TRIAL"] = "1"
        else:
            for key in ("RANKED_TRIAL", "ENDLESS_NO_COINS", "BOSS_BEAN_RECHECK", "BOSS_GAP_16", "STOCK_EXPERIMENT"):
                child_env.pop("MAAPVZ_IOS_" + key, None)
        child_env.pop("PI_CONTROLLER", None)
        child_env["MAAPVZ_PLATFORM"] = "ios"
        child_env["MAAPVZ_IOS_RUNNER_PID"] = str(os.getpid())
        if self.runtime_coords_path.is_file():
            child_env["MAAPVZ_IOS_RUNTIME_CONFIG"] = str(self.runtime_coords_path)

        with (self.folder / "agent.log").open("ab") as log:
            self.agent_proc = subprocess.Popen(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    "-u",
                    str(ROOT / "agent/main.py"),
                    self.agent_client.identifier,
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
                env=child_env,
            )

        if not self.agent_client.connect():
            raise RuntimeError("AgentServer 连接失败")

        logging.info("AgentServer 连接成功")
        logging.info("自定义动作: %s", self.resource.custom_action_list)
        logging.info("自定义识别: %s", self.resource.custom_recognition_list)

    def stop_agent(self):
        try:
            if self.agent_client is not None and self.agent_client.connected:
                self.agent_client.disconnect()
        finally:
            if self.agent_proc is not None:
                if self.agent_proc.poll() is None:
                    self.agent_proc.terminate()
                    try:
                        self.agent_proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        self.agent_proc.kill()
                        self.agent_proc.wait()
            self.agent_proc = None
            self.agent_client = None


def _is_cold_start_plan(plan) -> bool:
    return any(
        item.entry in ("启动游戏_选择渠道服", "点击登录_开始游戏", "打开pvz_中转")
        or item.name == "开始登录"
        for item in plan
    )


def _wait_for_landscape(native, wait_fn, timeout_seconds: float = 25.0):
    deadline = time.monotonic() + timeout_seconds
    last_frame = None
    while time.monotonic() < deadline:
        frame = wait_fn(native.post_screencap()).get()
        if frame is not None and getattr(frame, "size", 0):
            last_frame = frame
            h, w = frame.shape[:2]
            if w >= h and frame[::4, ::4].max() >= 16:
                return frame
        time.sleep(0.5)
    raise RuntimeError(
        f"等待横屏游戏画面超时（最后帧: {None if last_frame is None else f'{last_frame.shape[1]}x{last_frame.shape[0]}'}）"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--udid", help="选择已发现的 USB 设备")
    parser.add_argument(
        "--log-level",
        choices=("info", "debug", "trace"),
        default="info",
        help="日志详细级别 (info / debug / trace)",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("devices", "tasks", "bundle", "start", "stop"):
        sub.add_parser(cmd)
    sub.add_parser("list")
    sub.add_parser("options").add_argument("task")
    sub.add_parser("shot").add_argument("--raw", action="store_true", help="使用设备原始尺寸")
    probe = sub.add_parser("probe")
    probe.add_argument("--original", action="store_true")
    probe.add_argument("nodes", nargs="*")
    run = sub.add_parser("run")
    run.add_argument("task", nargs="+", help="原版任务名、预设名或别名")
    run.add_argument("--config", type=Path, help="任务选项 JSON 文件")
    run.add_argument("--plan", action="store_true", help="仅解析任务及覆盖")
    run.add_argument("--jobset", help="无尽挑战使用的本地作业集代码")
    run.add_argument("--timeout", type=int, help="每个原版任务的秒数上限")
    run.add_argument("--agent", action="store_true")
    run.add_argument("--dry-run", action="store_true", help="Dry Run（不向真机发送点击/滑动）")
    run.add_argument("--profile", help="强制指定布局 Profile（如 phone-wide）")
    run.add_argument("--world", help="世界名称（用于世界专属网格覆盖）")
    sub.add_parser("tap").add_argument("coords", nargs=2, type=int)
    sub.add_parser("swipe").add_argument("coords", nargs=4, type=int)
    args = parser.parse_args()

    catalog = Catalog(ASSETS / "interface.json", CONFIG)
    if args.cmd == "list":
        print(
            json.dumps(
                {
                    "tasks": list(catalog.tasks),
                    "presets": list(catalog.presets),
                    "aliases": CONFIG["aliases"],
                    "shortcuts": list(CONFIG["shortcuts"]),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.cmd == "options":
        try:
            print(json.dumps(catalog.describe(args.task), ensure_ascii=False, indent=2))
        except ValueError as exc:
            parser.error(str(exc))
        return 0
    if args.cmd == "run":
        try:
            settings = json.loads(args.config.read_text(encoding="utf-8")) if args.config else {}
            plan = catalog.plan(args.task, settings, args.jobset)
            if args.timeout is not None and args.timeout <= 0:
                raise ValueError("超时秒数必须大于零")
            if args.plan:
                for item in plan:
                    merge_nodes(item.override, PLATFORM)
                print(json.dumps([vars(t) for t in plan], ensure_ascii=False, indent=2))
                return 0
            # Preserve PI preview, but an iOS queue must not run desktop cleanup or debug entries.
            plan = [item for item in plan if item.entry not in ("cleanup_maafw_bak_logs", "测试1")]
            if not plan:
                print("此预设没有可在 iOS 执行的任务")
                return 0
        except (OSError, KeyError, TypeError, ValueError) as exc:
            parser.error(str(exc))
    if args.cmd == "tasks":
        print(
            json.dumps(
                {**CONFIG["aliases"], **{k: v["entry"] for k, v in CONFIG["shortcuts"].items()}},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    folder = HERE / "runs" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True, mode=0o700)
    log_level = logging.DEBUG if args.log_level in ("debug", "trace") else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="[ios] %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(folder / "runner.log", encoding="utf-8"),
        ],
    )
    logging.info("记录目录 %s", folder)
    Tasker.set_log_dir(folder)
    Tasker.set_stdout_level(LoggingLevelEnum.Off)
    session = Session(
        folder,
        world=getattr(args, "world", None),
        profile_override=getattr(args, "profile", None),
    )
    try:
        found = device.devices()
        if args.cmd == "devices":
            print(json.dumps(found))
            return 0
        udid = args.udid or (found[0] if len(found) == 1 else None)
        if udid not in found:
            raise RuntimeError("没有唯一匹配的 USB 设备，请检查连接或指定 --udid")
        if args.cmd in ("bundle", "start", "stop"):
            app = device.game(udid, CONFIG["app_names"])
            logging.info("%s", app)
            if args.cmd == "bundle":
                print(app["bundle_id"])
                return 0
        session.controller = device.connect(
            udid, CONFIG["controller"], args.cmd == "shot" and args.raw, session.wait
        )
        if args.cmd in ("start", "stop"):
            method = (
                session.controller.post_start_app
                if args.cmd == "start"
                else session.controller.post_stop_app
            )
            session.wait(method(app["bundle_id"]))
            return 0

        frame = session.capture("before")
        h, w = frame.shape[:2]
        logging.info("原始尺寸 %s，当前帧 %dx%d", session.controller.resolution, w, h)
        if args.cmd == "shot":
            return 0

        frame_size = Size(w, h)
        cold_start_mode = args.cmd == "run" and _is_cold_start_plan(plan)
        if w < h and cold_start_mode and not args.dry_run:
            logging.info("检测到竖屏桌面/启动状态，先拉起游戏并等待横屏帧...")
            session.wait(session.controller.post_start_app(CONFIG["game_bundle_id"]))
            frame = _wait_for_landscape(session.controller, session.wait, timeout_seconds=25.0)
            session.last = frame
            session.save("after-launch-landscape")
            h, w = frame.shape[:2]
            frame_size = Size(w, h)
            logging.info("已进入横屏帧 %dx%d", w, h)

        validate_landscape(frame_size)
        if args.cmd in ("tap", "swipe"):
            points = args.coords
            if not all(0 <= x < w and 0 <= y < h for x, y in zip(points[::2], points[1::2])):
                raise ValueError("坐标越界")
            job = (
                session.controller.post_click(*points)
                if len(points) == 2
                else session.controller.post_swipe(*points, 400)
            )
            session.wait(job)
            time.sleep(0.8)
            session.capture("after")
            return 0

        if args.cmd == "probe":
            session.load(frame_size, logical=not args.original)
            matches = [session.recognize(n, frame) for n in args.nodes or HOME_NODES]
            return 0 if all(matches) else 2

        native = session.controller
        cr = detect_content_rect(frame)
        profile = session.layout_provider.select_profile(frame_size, cr)
        logging.info("自动匹配布局族 %s (帧 %dx%d)", profile.name, w, h)

        for i, item in enumerate(plan, 1):
            if len(plan) > 1:
                session.folder = folder / f"{i:02d}"
                session.folder.mkdir()
                session.runtime_coords_path = session.folder / "ios_runtime_coords.json"
                session._last_written_revision = -1
            translated_platform = session.resource_adapter.translate_override_map(PLATFORM, frame_size)
            merge_nodes(item.override, translated_platform)
            session.deadline = time.monotonic() + (args.timeout or 300)
            session.controller = IOSPlatformController(
                native,
                CONFIG["game_bundle_id"],
                dry_run=args.dry_run,
                allow_portrait_screencap=cold_start_mode,
                allow_black_frames=cold_start_mode,
                on_frame=lambda f: session.sync_runtime_coords(f),
                on_transition=session.on_transition,
            )
            if not session.controller.set_screenshot_use_raw_size(True):
                raise RuntimeError("FrameSpace 帧配置失败")
            session.wait(session.controller.post_connection())
            # No battle coordinates until a fresh frame confirms the current scene.
            session.on_transition("before-task", frame_size)

            session.load(frame_size, logical=True, roots=catalog.resources)
            session.start_agent()
            logging.info("执行 %s，入口 %s", item.name, item.entry)
            session.capture("task-before")
            executed = run_task(session, item.entry, item.override)
            sink = session.last_sink
            agent_txt = (
                (session.folder / "agent.log").read_text(encoding="utf-8", errors="ignore")
                if (session.folder / "agent.log").is_file()
                else ""
            )
            outcome = evaluate_task_outcome(
                item.name,
                item.entry,
                framework_ok=True,
                executed_nodes=executed,
                reco_hits=sink.reco_hits if sink else (),
                agent_log=agent_txt,
                unadapted_blocked_count=sink.unadapted_blocked_count if sink else 0,
            )
            (session.folder / "task_result.json").write_text(
                json.dumps(outcome, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            logging.info("框架状态: %s", outcome["framework_status"])
            logging.info("业务结果: %s", outcome["business_status"])
            logging.info("完成条件与证据: %s -> %s", outcome["completion_rule"], outcome["evidence"])
            if outcome["reason"]:
                logging.info("失败/跳过原因: %s", outcome["reason"])
            logging.info("主界面恢复状态: %s", outcome["returned_home"])
            session.stop_agent()
            session.controller.release()
            if outcome["business_status"] not in (TaskOutcome.PASS, TaskOutcome.ALREADY_DONE, TaskOutcome.SKIPPED):
                return 1
        return 0
    except (Exception, KeyboardInterrupt) as error:
        logging.error("%s: %s", type(error).__name__, error)
        if args.cmd == "run":
            sink = getattr(session, "last_sink", None)
            outcome = evaluate_task_outcome(
                item.name if "item" in locals() else str(args.task),
                item.entry if "item" in locals() else "",
                framework_ok=False,
                executed_nodes=sink.names if sink else (),
                reco_hits=sink.reco_hits if sink else (),
                error_reason=f"{type(error).__name__}: {error}",
                unadapted_blocked_count=sink.unadapted_blocked_count if sink else 0,
            )
            try:
                (session.folder / "task_result.json").write_text(
                    json.dumps(outcome, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            except Exception:
                pass
            logging.info("框架状态: %s", outcome["framework_status"])
            logging.info("业务结果: %s", outcome["business_status"])
            logging.info("失败/跳过原因: %s", outcome["reason"])
            logging.info("主界面恢复状态: %s", outcome["returned_home"])
        if session.tasker and session.tasker.running:
            session.tasker.post_stop()
        if session.last is not None:
            session.save("last-frame")
        controller = session.controller
        connected = (
            controller.connected()
            if isinstance(controller, IOSPlatformController)
            else (controller is not None and controller.connected)
        )
        if connected:
            try:
                session.deadline = time.monotonic() + 3
                session.capture("error")
            except Exception as capture_error:
                logging.error("异常截图失败 %s", capture_error)
        return 1
    finally:
        session.close()


if __name__ == "__main__":
    def interrupt(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    sys.exit(main())

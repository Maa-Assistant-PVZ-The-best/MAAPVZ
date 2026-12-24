"""Execute a unified pipeline graph against a bound Maa session with structured tracing."""
from __future__ import annotations

import json
import logging
import sys
import re
import time
from collections import deque
from dataclasses import asdict
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

from PIL import Image, ImageDraw, ImageFont
from maa.context import ContextEventSink
from maa.event_sink import NotificationType
from controller import IOSPlatformController, classify_frame
from maa.tasker import TaskerEventSink


class PipelineIncomplete(RuntimeError):
    """The native job ended without reaching a successful terminal node."""


class NodeLog(ContextEventSink):
    def __init__(self, session, entry: str = ""):
        self.session = session
        self._entry = entry
        self.names: List[str] = []
        self.reco_hits: List[str] = []
        self.trace: Deque[Dict[str, Any]] = deque(maxlen=50)
        self._active_node: str = ""
        self._last_failed_reco: Optional[str] = None
        self._last_next_list: List[str] = []
        self.unadapted_blocked_count: int = 0

    def _observe_calendar(self, name, frame):
        if name == "返回主界面_关闭按钮" and "执行签到" in self.names:
            from ios.task_outcomes import sign_calendar_checked
            if sign_calendar_checked(frame):
                self.reco_hits.append("iOS_签到_当日已勾选")

    def _record_trace(self, event: str, name: str, **extra: Any) -> None:
        item = {"ts": round(time.time(), 3), "event": event, "name": name}
        item.update(extra)
        self.trace.append(item)

    def on_node_pipeline_node(self, context, noti_type, detail):
        name = getattr(detail, "name", "") or ""
        if name:
            self._active_node = name
        if noti_type == NotificationType.Starting and name:
            self._record_trace("pipeline.start", name)
            logging.debug("PipelineNode Starting: %s", name)
        elif noti_type == NotificationType.Failed and name:
            self._record_trace("pipeline.fail", name)

    def on_node_action_node(self, context, noti_type, detail):
        name = getattr(detail, "name", "") or ""
        if name:
            self._active_node = name
        if noti_type == NotificationType.Starting and name:
            self._record_trace("action_node.start", name)
            logging.debug("ActionNode Starting: %s", name)

    def on_node_recognition(self, context, noti_type, detail):
        name = getattr(detail, "name", "") or ""
        if not name:
            return
        if noti_type == NotificationType.Succeeded:
            self.reco_hits.append(name)
            self._record_trace("reco.ok", name)
            logging.debug("识别命中: %s", name)
        elif noti_type == NotificationType.Failed:
            self._last_failed_reco = name
            self._record_trace("reco.fail", name)
            logging.debug("识别未命中: %s", name)

    def on_node_next_list(self, context, noti_type, detail):
        name = getattr(detail, "name", "") or self._active_node
        raw_list = getattr(detail, "next_list", None) or getattr(detail, "list", None) or []
        names = [getattr(item, "name", str(item)) for item in raw_list]
        self._last_next_list = names
        if noti_type == NotificationType.Failed:
            self._record_trace("next_list.fail", name, next=names)
            logging.debug("后继列表超时/失败: %s -> %s", name, names)

    def on_node_action(self, context, noti_type, detail):
        raw_name = getattr(detail, "name", "") or ""
        controller = self.session.controller
        if isinstance(controller, IOSPlatformController):
            node = (
                context.get_node_object(raw_name)
                if (noti_type == NotificationType.Starting and raw_name)
                else None
            )
            controller.prepare_action(node.action if node else None)
        if noti_type != NotificationType.Starting:
            if noti_type == NotificationType.Failed:
                eff = raw_name or self._active_node or "sub_action"
                self._record_trace("action.fail", eff)
            return
        eff_name = raw_name or self._active_node or "sub_action"
        if not raw_name:
            # Sub-action inside BatchSwipe_MultiSwipe etc.: keep trace without blank screenshot spam
            self._record_trace("action.sub_start", eff_name)
            logging.debug("子动作 %s", eff_name)
            return
        unadapted = getattr(self.session, "unadapted_nodes", None) or {}
        if raw_name in unadapted and not getattr(self.session, "allow_unadapted", False):
            self.unadapted_blocked_count += 1
            err = f"[SafetyGate] 阻断未适配 Android 固定坐标节点 {raw_name} (缺失字段: {unadapted[raw_name]})"
            self._record_trace("action.blocked_unadapted", raw_name, missing=unadapted[raw_name])
            logging.error(err)
            if controller is not None:
                controller.error = err
            write_failure_diagnostics(self.session, self._entry or eff_name, self, err)
            if getattr(self.session, "tasker", None) is not None and self.session.tasker.running:
                self.session.tasker.post_stop()
            return
        self.names.append(eff_name)
        self._record_trace("action.start", eff_name)
        logging.info("节点 %s", eff_name)
        try:
            frame = self.session.controller.cached_image
        except RuntimeError:
            frame = None
        if frame is not None and frame.size:
            self._observe_calendar(eff_name, frame)
            self.session.last = frame
            filename = re.sub(r'[<>:"/\\|?*]', "_", eff_name)
            prefix = getattr(self.session, "ranked_attempt_prefix", "")
            self.session.save(f"{prefix}{len(self.names):02d}-{filename}")


ENDLESS_ENTRY = "无尽挑战_前置检查_ref"
ENDLESS_EDITOR = "无尽挑战_编辑作业集"
HOST_ACTIONS = {
    ENDLESS_EDITOR: "OpenJobEditor",
    "cleanup_maafw_bak_logs": "CleanupMaafwBakLogs",
}


def is_editor_route(context, entry):
    """The original PI option selects this single, host-only next node."""
    if entry != ENDLESS_ENTRY:
        return False
    node = context.get_node_data(entry) or {}
    names = [edge.get("name") if isinstance(edge, dict) else edge
             for edge in node.get("next", [])]
    return names == [ENDLESS_EDITOR]


class DesktopLog(NodeLog):
    """Observe the existing MXU task, never keep a borrowed Maa Context or controller."""

    def on_node_action(self, context, noti_type, detail):
        name = detail.name
        if not name:
            return
        if noti_type == NotificationType.Succeeded:
            self.names.append(name)
            return
        if noti_type != NotificationType.Starting:
            return
        tasker = context.tasker
        self.session.has_action_sink = True
        try:
            node = context.get_node_data(name)
            if not node:
                raise RuntimeError("无法读取当前动作")
            action = node.get("action", {})
            kind = action.get("type")
            custom = action.get("param", {}).get("custom_action")
            if custom in ("IOSPrepare", "IOSConfirmationFailed"):
                return
            if kind == "Custom" and name in HOST_ACTIONS and HOST_ACTIONS[name] == custom:
                return
            if kind in ("Shell", "ClickKey", "KeyDown", "KeyUp", "StartApp", "StopApp"):
                raise RuntimeError("不允许的设备操作")
            if kind in ("DoNothing", "StopTask") or not kind:
                return
            ctrl = tasker.controller
            if not ctrl.connected or ctrl.uuid != self.session.udid:
                raise RuntimeError("连接断开或设备已变化")
            if name in self.session.unadapted_nodes:
                self.unadapted_blocked_count += 1
                missing = self.session.unadapted_nodes[name]
                raise RuntimeError(f"[SafetyGate] 缺少坐标适配 {missing}")
            if kind in ("Click", "LongPress", "Swipe", "MultiSwipe", "InputText", "TouchDown"):
                frame = ctrl.post_screencap().wait().get()
                if classify_frame(frame) != "normal" or frame.shape[:2] != self.session.frame_shape:
                    raise RuntimeError("过渡画面、锁屏或分辨率发生变化")
                self._observe_calendar(name, frame)
        except Exception as exc:
            print(f"[iOS] 停止 {name}，{exc}", file=sys.stderr)
            tasker.post_stop()
            self.session.on_transition("input rejected")


class DesktopResults(TaskerEventSink):
    def __init__(self, sink, entries):
        self.sink = sink
        self.entries = entries

    def on_tasker_task(self, tasker, noti_type, detail):
        from ios.task_outcomes import evaluate_task_outcome
        title = self.entries.get(detail.entry)
        if not title:
            return
        sink = self.sink
        if noti_type == NotificationType.Starting:
            sink.session.has_action_sink = False
            sink.names.clear()
            sink.reco_hits.clear()
            sink.unadapted_blocked_count = 0
            sink._entry = detail.entry
            return
        result = evaluate_task_outcome(
            title, detail.entry, framework_ok=noti_type == NotificationType.Succeeded,
            executed_nodes=sink.names, reco_hits=sink.reco_hits,
            unadapted_blocked_count=sink.unadapted_blocked_count,
        )
        print(f"[iOS] {title} {result['business_status']} {result['reason']}", file=sys.stderr)
        result.update(executed_nodes=sink.names, reco_hits=sink.reco_hits,
                      blocked_count=sink.unadapted_blocked_count)
        path = self.sink.session.folder / f"task-{detail.task_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
        tmp.replace(path)


def write_failure_diagnostics(session, entry: str, sink: NodeLog, reason: str) -> None:
    """Persist structured failure report and ROI visualization overlay on task failure."""
    folder = getattr(session, "folder", None)
    if folder is None:
        return
    folder = Path(folder)
    failed_node = sink._last_failed_reco or sink._active_node or (sink.names[-1] if sink.names else entry)
    node_rois: Dict[str, List[int]] = {}
    res = getattr(session, "resource", None)
    candidates = [failed_node] + [n for n in sink._last_next_list if n != failed_node]
    if res is not None:
        for cname in candidates[:8]:
            clean = cname.replace("[JumpBack]", "").replace("[Anchor]", "")
            if not clean:
                continue
            try:
                obj = res.get_node_object(clean)
                roi = getattr(getattr(obj, "recognition", None), "param", None)
                roi_box = getattr(roi, "roi", None) if roi is not None else None
                if roi_box is not None and len(roi_box) == 4:
                    node_rois[clean] = [int(v) for v in roi_box]
            except Exception:
                pass

    report = {
        "entry": entry,
        "reason": reason,
        "active_node": sink._active_node,
        "last_failed_reco": sink._last_failed_reco,
        "last_next_list": sink._last_next_list,
        "candidate_rois_frame": node_rois,
        "recent_nodes": sink.names[-20:],
        "trace": list(sink.trace)[-30:],
    }
    try:
        (folder / "failure_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as exc:
        logging.debug("写入 failure_report.json 失败: %s", exc)

    frame = getattr(session, "last", None)
    if frame is not None and getattr(frame, "size", 0) and node_rois:
        try:
            img = Image.fromarray(frame[:, :, 2::-1]).convert("RGBA")
            draw = ImageDraw.Draw(img)
            font = ImageFont.load_default()
            for label, (x, y, w, h) in node_rois.items():
                color = (255, 60, 60, 230) if label == failed_node else (0, 220, 255, 220)
                draw.rectangle([x, y, x + w, y + h], outline=color, width=3)
                draw.text((x + 2, max(0, y - 12)), label, fill=color, font=font)
            img.convert("RGB").save(folder / "failure_roi_overlay.png")
        except Exception as exc:
            logging.debug("写入 failure_roi_overlay.png 失败: %s", exc)


def run_task(session, entry, override=None):
    sink = NodeLog(session, entry=entry)
    session.last_sink = sink
    sink_id = session.tasker.add_context_sink(sink)
    if sink_id is None:
        raise RuntimeError("无法记录任务节点")
    controller = getattr(session, "controller", None)
    if isinstance(controller, IOSPlatformController):
        controller.cancel_check = lambda: (
            time.monotonic() >= session.deadline
            or (session.tasker is not None and not session.tasker.running)
        )
    try:
        job = session.tasker.post_task(entry, override or {})
        while not job.done:
            if time.monotonic() >= session.deadline:
                write_failure_diagnostics(session, entry, sink, "任务超时")
                raise TimeoutError("任务超时")
            if getattr(session.controller, "error", None):
                err = str(session.controller.error)
                write_failure_diagnostics(session, entry, sink, err)
                raise RuntimeError(err)
            if not session.tasker.controller.connected:
                write_failure_diagnostics(session, entry, sink, "设备断连")
                raise ConnectionError("设备断连")
            time.sleep(0.15)
        if getattr(session.controller, "error", None):
            err = str(session.controller.error)
            write_failure_diagnostics(session, entry, sink, err)
            raise RuntimeError(err)
        if not job.succeeded:
            write_failure_diagnostics(session, entry, sink, "任务未到达预期结束节点")
            raise PipelineIncomplete("任务未到达预期结束节点")
        if isinstance(controller, IOSPlatformController):
            controller.cancel_check = None
        session.capture("after")
        logging.info("结果 %s 已结束", entry)
        return sink.names
    finally:
        if isinstance(controller, IOSPlatformController):
            controller.cancel_check = None
        if session.tasker.running:
            session.tasker.post_stop()
        session.tasker.remove_context_sink(sink_id)

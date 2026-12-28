# 模型：GPT-6，思考强度：未知
"""MaaFwApp 登录悬浮球。只在手机端、找球开关开启时调用，桌面仍走 ADB。"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from maa.custom_recognition import CustomRecognition

from .helper import _parse_window_frames, _to_node, frame_to_maa, maa_size, valid_box

_EDGE = 16  # 720p 空间中，贴边球与屏幕左右边缘允许的最大间隙。


def _run(*args: str) -> bytes:
    # ExecAgentHost 的子进程继承了 Python 私有库搜索路径，系统工具需要用系统库。
    env = os.environ.copy()
    for key in ("LD_LIBRARY_PATH", "LD_PRELOAD", "PYTHONHOME", "PYTHONPATH", "MAAFW_BINARY_PATH"):
        env.pop(key, None)
    return subprocess.run(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          check=True, timeout=6).stdout


def _xiaomi_frames(display_id: int, package: str):
    # 不复用桌面端的公共 XML 文件。--windows 可区分虚拟屏，旧版单窗口只认主屏。
    with tempfile.TemporaryDirectory() as tmp:
        dump = Path(tmp) / "windows.xml"
        try:
            _run("uiautomator", "dump", "--windows", str(dump))
            root = ET.parse(dump).getroot()
        except (subprocess.CalledProcessError, FileNotFoundError):
            if display_id != 0:
                raise
            # 老系统可能拒绝 --windows，也可能正常退出但没有创建文件。
            dump = Path(tmp) / "active.xml"
            _run("uiautomator", "dump", str(dump))
            root = ET.parse(dump).getroot()
    if root.tag == "displays":
        root = root.find(f"./display[@id='{display_id}']")
    elif root.tag != "hierarchy" or display_id != 0:
        return []
    if root is None:
        return []

    frames = []
    for element in root.iter("node"):
        if element.get("package") != package or element.get("enabled") == "false":
            continue
        node = _to_node(element)
        if not node.clickable or node.resource_id.strip():
            continue
        # 可点击的外层容器可能没有文字，但里面的“积分商城”等标签仍能排除菜单项。
        if any(n.get(key, "").strip() for n in element.iter("node") for key in ("text", "content-desc")):
            continue
        frames.append(node.bounds)
    return frames


def _select_box(ctrl, image, config, frames):
    """返回唯一可信的可见框。窗口用未裁剪尺寸，控件树可能只给出露在外面的半球。"""
    lo, hi = config["height"]
    from_tree = config["channel"] == "小米"
    boxes = set()
    for frame in frames:
        w, h = maa_size(ctrl, frame, image)
        if not 0 < lo <= h <= hi:
            continue
        box = frame_to_maa(ctrl, frame, image)
        if not valid_box(box):
            continue
        x, _, visible, height = box
        edge = x <= _EDGE or x + visible >= image.shape[1] - _EDGE
        if from_tree and not edge:
            continue
        # 独立窗口的 frame 保留完整宽度。控件树可能裁掉半球，且只应在屏边发生。
        min_ratio = 0.35 if from_tree else 0.8
        if not min_ratio <= w / h <= 1.2 or visible < 0.32 * h or height < 0.8 * h:
            continue
        boxes.add(box)
    return boxes.pop() if len(boxes) == 1 else None


def _plan(context, finder, channel, box, width, display):
    """只覆盖本次登录任务，复用原渠道的 Swipe 和隐藏确认节点。"""
    name = f"悬浮球关闭方式_{channel}"
    hide = name + "_隐藏"
    swipe = context.get_node_data(name)
    if not swipe or not swipe["enabled"] or swipe["action"]["type"] != "Swipe":
        return False

    # Android 内核 5.13 的 Swipe 在整个矩形里随机取点。收紧到可见球体内的单点。
    x, y, w, h = box
    sx, sy = x + w // 2, y + h // 2
    if x <= _EDGE:
        sx = min(x + w - 4, max(sx, 36))
    elif x + w >= width - _EDGE:
        sx = max(x + 3, min(sx, width - 36))
    if display == 0 and min(sx, width - sx) <= 30:
        return False  # 主屏残片太窄，无法同时抓住球并避开系统返回手势。

    # 宽屏上关闭区和确认弹窗相对屏幕中心平移。沿用 pipeline 的关闭区中心。
    shift = (width - 1280) // 2
    ex, ey, ew, eh = swipe["action"]["param"]["end"][-1]
    end = [ex + ew // 2 + shift, ey + eh // 2, 1, 1]
    roi = list(context.get_node_data(hide)["recognition"]["param"]["roi"])
    roi[0] += shift
    # 原始 next 在未出现“隐藏”弹窗时只会重找或超时。手机上直接接回登录候选。
    resume = [n for n in context.get_node_data("点击登录_开始游戏")["next"] if n["name"] != finder]
    override = {
        "begin": [sx, sy, 1, 1], "end": [end], "post_delay": 450,
        "next": [hide, *resume], "on_error": resume,
    }
    if channel == "小米":
        pull = sx + (140 if sx < width // 2 else -140)
        override.update(end=[[pull, sy, 1, 1], end], duration=[320, 780], end_hold=[80, 450])
    return context.override_pipeline({
        finder: {"max_hit": 1}, name: override, hide: {"roi": roi, "next": resume},
    })


def recognize_ball(context, argv, params):
    config = params.get("android_ball")
    channel = config.get("channel") if isinstance(config, dict) else None

    def skip(reason, *, retry=False):
        # 刚点开始游戏时球可能还没出现。用当前任务的锚点限一次复查，不阻塞其他登录候选。
        anchor = "安卓悬浮球_已查找"
        if not (retry and not context.get_anchor(anchor) and context.set_anchor(anchor, argv.node_name)):
            context.override_pipeline({argv.node_name: {"enabled": False}})
        return CustomRecognition.AnalyzeResult(box=None, detail={"status": reason, "channel": channel})

    if channel not in ("4399", "华为", "小米"):
        return skip("unsupported channel")
    try:
        ctrl = context.tasker.controller
        image = argv.image
        info = ctrl.info
        display = info.get("display_id")
        if info.get("type") != "native_android" or type(display) is not int or display < 0:
            return skip("unknown display")
        if image is None or image.shape[0] != 720 or image.shape[1] <= 720:
            return skip("unexpected screen size")

        # 以实际的 StartApp 配置为准，兼容共存包。
        launch = context.get_node_data("打开pvz_自定义包")
        if not launch or not launch["enabled"]:
            launch = context.get_node_data("打开pvz_" + channel)
        if not launch or not launch["enabled"]:
            return skip("inactive channel")
        package = launch["action"]["param"]["package"]
        if not package:
            return skip("unknown package")

        if channel == "小米":
            frames = _xiaomi_frames(display, package)
        else:
            keyword = params["keyword"].removeprefix("win:")
            if not keyword:
                return skip("missing window name")
            windows = _run("dumpsys", "window", "windows").decode("utf-8", errors="replace")
            frames = _parse_window_frames(windows, keyword, display_id=display, package=package)
        box = _select_box(ctrl, image, config, frames)
        if box is None:
            return skip("no unique ball", retry=not frames)
        if not _plan(context, argv.node_name, channel, box, image.shape[1], display):
            return skip("swipe unavailable")
        return CustomRecognition.AnalyzeResult(
            box=box, detail={"status": "hit", "channel": channel, "display": display, "maa_box": list(box)}
        )
    except (OSError, subprocess.SubprocessError, ET.ParseError, RuntimeError, KeyError, TypeError, ValueError) as exc:
        print(f"[get_ui] 安卓{channel}悬浮球读取失败，跳过：{type(exc).__name__}", file=sys.stderr)
        return skip(type(exc).__name__)

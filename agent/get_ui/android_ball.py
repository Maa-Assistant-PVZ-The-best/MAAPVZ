# 模型：GPT-6，思考强度：未知
"""登录悬浮球与小米登录广告。手机和 ADB 共用小米控件判定。"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from maa.custom_recognition import CustomRecognition
from maa.define import MaaAdbInputMethodEnum

from .helper import _parse_window_frames, _to_node, dump_ui_root, frame_to_maa, maa_size, valid_box

_EDGE = 16  # 720p 空间中，贴边球与屏幕左右边缘允许的最大间隙。
_XIAOMI_SDK = "com.xiaomi.gamecenter.sdk.service"


def _run(*args: str) -> bytes:
    # ExecAgentHost 的子进程继承了 Python 私有库搜索路径，系统工具需要用系统库。
    env = os.environ.copy()
    for key in ("LD_LIBRARY_PATH", "LD_PRELOAD", "PYTHONHOME", "PYTHONPATH", "MAAFW_BINARY_PATH"):
        env.pop(key, None)
    return subprocess.run(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          check=True, timeout=6).stdout


# 模型：GPT-6，思考强度：未知
def _xiaomi_tree(ctrl, display_id):
    if display_id is None:
        return dump_ui_root(ctrl, retries=0)
    # 手机端 --windows 可区分虚拟屏，旧版单窗口只认主屏。
    with tempfile.TemporaryDirectory() as tmp:
        for args in (("--windows",), ()):
            if not args and display_id != 0:
                break
            dump = Path(tmp) / ("windows.xml" if args else "active.xml")
            try:
                _run("uiautomator", "dump", *args, str(dump))
            except subprocess.CalledProcessError:
                pass  # 某些系统写出完整 XML 后仍返回非零，按本次临时文件判定。
            if not dump.is_file():
                continue
            root = ET.parse(dump).getroot()
            if root.tag == "displays":
                return root.find(f"./display[@id='{display_id}']/window[@active='true']")
            if root.tag == "hierarchy" and display_id == 0:
                return root
    return None


# 模型：GPT-6，思考强度：未知
def _xiaomi_frames(root, package):
    """可点的是宝箱外框，is_float_icon 在其内部。菜单的 mifloat_menu_icon 不能拖。"""
    for element in root.iter("node"):
        if element.get("package") != package or element.get("enabled") == "false":
            continue
        node = _to_node(element)
        if not node.clickable or node.cls != "android.widget.RelativeLayout":
            continue
        if any(n.get(key, "").strip() for n in element.iter("node") for key in ("text", "content-desc")):
            continue
        for child in element.findall("./node[@class='android.widget.ImageSwitcher']"):
            icon = _to_node(child)
            if icon.package != package or child.get("enabled") == "false" or icon.bounds != node.bounds:
                continue
            if icon.short_id == "is_float_icon":
                yield node.bounds
            elif not icon.resource_id and not node.resource_id:
                # 无 ID 版本也要求同尺寸的图标层级，不能仅按贴边尺寸挑任意按钮。
                image = child.find("./node[@class='android.widget.ImageView']")
                if image is not None and _to_node(image).bounds == node.bounds:
                    yield node.bounds


# 模型：GPT-6，思考强度：未知
def _xiaomi_button(root, role, package, ctrl, image):
    """广告属于小米游戏服务，隐藏确认属于游戏。只点对应弹窗内唯一的按钮。"""
    if role == "ad":
        package = _XIAOMI_SDK
    dialog_id = "dialog_webview" if role == "ad" else "float_window_close"
    dialogs = [el for el in root.iter("node")
               if el.get("package") == package and _to_node(el).short_id == dialog_id]
    if len(dialogs) != 1:
        return None
    dialog = dialogs[0]
    if role == "ad" and not any(n.get("text", "").startswith("SDK登录后弹窗") for n in dialog.iter("node")):
        return None

    boxes = []
    for parent in dialog.iter("node"):
        for child in parent.findall("./node[@clickable='true'][@enabled='true']"):
            node = _to_node(child)
            if node.package != package:
                continue
            box = frame_to_maa(ctrl, node.bounds, image)
            if not valid_box(box):
                continue
            if role == "hide":
                if node.short_id == "btn_hide" and node.text in ("隐藏", "本次隐藏"):
                    boxes.append(box)
                continue
            # 实测 × 是优惠卡片右上角外侧的方形图片。复选框在卡片下方。
            if node.cls != "android.widget.Image" or parent.get("clickable") != "true":
                continue
            x, y, w, h = box
            px, py, pw, ph = frame_to_maa(ctrl, _to_node(parent).bounds, image)
            if (24 <= h <= 100 and 0.85 <= w / h <= 1.15 and pw >= 4 * w and ph >= 3 * h
                    and abs(x + w - px - pw) <= w / 2 and abs(y + h - py) <= h / 2):
                boxes.append(box)
    if len(boxes) != 1:
        return None
    # 模型：GPT-6，思考强度：未知
    # Click 在框内随机取点，圆形关闭按钮的边角可能点空。只返回本次识别出的中心。
    x, y, w, h = boxes[0]
    return x + w // 2, y + h // 2, 1, 1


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
    if display in (0, None) and min(sx, width - sx) <= 30:
        return False  # 主屏残片太窄，无法同时抓住球并避开系统返回手势。

    # 宽屏上关闭区和确认弹窗相对屏幕中心平移。沿用 pipeline 的关闭区中心。
    shift = (width - 1280) // 2
    ex, ey, ew, eh = swipe["action"]["param"]["end"][-1]
    end = [ex + ew // 2 + shift, ey + eh // 2, 1, 1]
    # 模型：GPT-6，思考强度：未知
    if channel == "小米":
        end[0] = width // 2  # 补拖时 end 已经是上次覆盖后的值，不能再平移一次。
        override = {"begin": [sx, sy, 1, 1], "end": [end]}
        # input_methods 是允许的方法掩码。只要可能回退到 AdbShell，就用一次连续直拖。
        methods = context.tasker.controller.info.get("input_methods", MaaAdbInputMethodEnum.AdbShell)
        if display is not None or not (methods & MaaAdbInputMethodEnum.AdbShell):
            pull = sx + (140 if sx < width // 2 else -140)
            override.update(end=[[pull, sy, 1, 1], end], duration=[320, 780], end_hold=[80, 450])
        return context.override_pipeline({name: override})

    roi = list(context.get_node_data(hide)["recognition"]["param"]["roi"])
    roi[0] += shift
    # 原始 next 在未出现“隐藏”弹窗时只会重找或超时。手机上直接接回登录候选。
    resume = [n for n in context.get_node_data("点击登录_开始游戏")["next"] if n["name"] != finder]
    override = {
        "begin": [sx, sy, 1, 1], "end": [end], "post_delay": 450,
        "next": [hide, *resume], "on_error": resume,
    }
    return context.override_pipeline({
        finder: {"max_hit": 1}, name: override, hide: {"roi": roi, "next": resume},
    })


# 模型：GPT-6，思考强度：未知
def recognize_login_ui(context, argv, params):
    config = params.get("android_ball")
    role = params.get("xiaomi_button")
    channel = config.get("channel") if isinstance(config, dict) else None
    if role:
        channel = "小米"

    def skip(reason, *, retry=False):
        if role or (channel == "小米" and not context.get_hit_count(argv.node_name)
                    and not context.get_hit_count("点击登录_开始游戏")):
            # 登录前可能还在加载，小米渠道服务弹窗关闭后才能看见游戏的宝箱。
            return CustomRecognition.AnalyzeResult(box=None, detail={"status": reason, "channel": channel})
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
        if channel == "小米" and info.get("type") == "adb":
            display = None
        elif info.get("type") != "native_android" or type(display) is not int or display < 0:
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
            root = _xiaomi_tree(ctrl, display)
            if root is None:
                return skip("no active window")
            if role:
                box = _xiaomi_button(root, role, package, ctrl, image)
                return CustomRecognition.AnalyzeResult(
                    box=box, detail={"status": "hit" if box else "no unique button", "button": role}
                )
            frames = list(_xiaomi_frames(root, package))
        else:
            keyword = params["keyword"].removeprefix("win:")
            if not keyword:
                return skip("missing window name")
            windows = _run("dumpsys", "window", "windows").decode("utf-8", errors="replace")
            frames = _parse_window_frames(windows, keyword, display_id=display, package=package)
        box = _select_box(ctrl, image, config, frames)
        if box is None:
            return skip("no unique ball", retry=not frames and not context.get_hit_count(argv.node_name))
        if channel == "小米" and context.get_hit_count(argv.node_name) >= 2:
            print("[get_ui] 小米宝箱补拖后仍可见，停止重试。", file=sys.stderr)
            return skip("ball still visible")
        if not _plan(context, argv.node_name, channel, box, image.shape[1], display):
            return skip("swipe unavailable")
        return CustomRecognition.AnalyzeResult(
            box=box, detail={"status": "hit", "channel": channel, "display": display, "maa_box": list(box)}
        )
    except (OSError, subprocess.SubprocessError, ET.ParseError, RuntimeError, KeyError, TypeError, ValueError) as exc:
        print(f"[get_ui] {channel}登录控件读取失败，跳过：{type(exc).__name__}", file=sys.stderr)
        return skip(type(exc).__name__)

"""XDeviceBridge USB discovery and native device connection."""
import json
import shutil
import subprocess
import time

from maa.controller import IOSController
from maa.define import MaaIOSConnectionMethodEnum


def xdb(*args, stdin=None):
    binary = shutil.which("xdb")
    if not binary:
        raise RuntimeError("PATH 中未找到 xdb")
    result = subprocess.run([binary, *args], input=stdin, capture_output=True,
                            text=True, timeout=15, check=False)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "xdb 调用失败")
    return result.stdout


def devices():
    reply = json.loads(xdb("-d", "--json", "devices", "-l"))
    return [item["udid"] for item in reply["result"]["devices"]
            if any(c["transport"] == "usb" for c in item["candidates"])]


def verify_usb_target(controller, declaration):
    """Check the existing MXU connection without opening another device session."""
    info = controller.info
    actual = info.get("udid")
    if (not controller.connected or info.get("type") != "ios"
            or not actual or controller.uuid != actual):
        raise RuntimeError("当前连接无法确认是所选 iPhone")
    selected = (declaration.get("ios") or {}).get("udid")
    available = devices()
    if actual not in available or (selected and selected != actual):
        raise RuntimeError("已选 iPhone 不在当前 USB 设备中，请重新连接")
    if len(available) != 1 and not selected:
        raise RuntimeError("无法确认多台 USB 设备中的指定目标，请仅连接目标 iPhone")
    return actual


def game(udid, names):
    commands = [{"method": "connection.open", "params": {"udid": udid, "access": "read"}},
                {"method": "app.list", "params": {}}]
    output = xdb("-d", "rpc-shell", stdin="".join(json.dumps(c) + "\n" for c in commands))
    for line in output.splitlines():
        if not line.startswith("{"):
            continue
        response = json.loads(line)
        if not response.get("ok"):
            raise RuntimeError(str(response.get("error")))
        apps = response.get("result")
        if isinstance(apps, list):
            matches = [a for a in apps if a.get("name") in names]
            if len(matches) == 1:
                return matches[0]
    raise RuntimeError("设备上未唯一匹配到配置中的游戏名称")


def connect(udid, settings, raw, wait):
    if (settings["type"], settings["transport"]) != ("iOS", "usb"):
        raise ValueError("当前设备后端支持 iOS USB")
    kwargs = {"connection_method": MaaIOSConnectionMethodEnum.USB}
    if settings.get("normalize_scaled_video") and not raw:
        # Implemented only by the optional isolated Maa 5.16.1 geometry patch.
        # The normal packaged controller remains Default with its PNG fallback.
        kwargs["config"] = {"normalize_scaled_video": True}
    controller = IOSController(udid, **kwargs)
    configured = (controller.set_screenshot_use_raw_size(True) if raw else
                  controller.set_screenshot_target_short_side(settings["short_side"]))
    if not configured:
        raise RuntimeError("截图尺寸设置失败")
    wait(controller.post_connection())
    return controller


def device_info(udid):
    """Diagnostic-only device metadata query; never used as primary layout rule."""
    reply = json.loads(xdb("-d", "--json", "devices", "-l"))
    for item in reply.get("result", {}).get("devices", []):
        if item.get("udid") == udid:
            return {
                "udid": udid,
                "name": item.get("name", ""),
                "connection": item.get("connection", ""),
                "state": item.get("state", ""),
                "candidates": item.get("candidates", []),
            }
    return {"udid": udid, "name": "", "connection": "unknown", "state": "not_found", "candidates": []}


def capture_once(controller, wait):
    """Capture a single frame and return (frame_bgr_ndarray, elapsed_ms)."""
    t0 = time.perf_counter()
    job = wait(controller.post_screencap())
    frame = job.get()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if frame is None or not getattr(frame, "size", 0):
        raise RuntimeError("截图为空")
    return frame, elapsed_ms

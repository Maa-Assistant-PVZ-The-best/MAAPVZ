"""iOS courtyard share-sheet handoff. Never send anything in an external app."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import sys
import time

import numpy as np
from PIL import Image
from maa.custom_action import CustomAction


PICK_ACTION = "IOSPickYardShareChannel"
INCOMPLETE_ACTION = "IOSYardShareUncompleted"
CHANNELS = {"QQ": "QQ", "抖音": "抖音"}
TEMPLATES = Path(__file__).resolve().parent / "resources/image/ios/yard_share"


@lru_cache(maxsize=3)
def _load_template(name: str):
    with Image.open(TEMPLATES / (name + ".png")) as im:
        small = im.convert("L").resize((im.width // 2, im.height // 2), Image.Resampling.BILINEAR)
    pixels = np.asarray(small, dtype=np.float64)
    return pixels - pixels.mean()


def _window_sum(view, th, tw):
    integral = np.pad(view.cumsum(axis=0).cumsum(axis=1), ((1, 0), (1, 0)))
    return integral[th:, tw:] - integral[:-th, tw:] - integral[th:, :-tw] + integral[:-th, :-tw]


def _match(gray, name: str, left: int, top: int, right: int, bottom: int, threshold: float):
    sample = _load_template(name)
    view = np.asarray(gray[top // 2:bottom // 2, left // 2:right // 2], dtype=np.float64)
    th, tw = sample.shape
    h, w = view.shape
    if h < th or w < tw:
        return None
    # Zero-mean normalized cross correlation on bounded half-size ROIs.
    # The shipped desktop Python already has NumPy/Pillow; no OpenCV wheel
    # or extra runtime dependency is needed for this one system chooser.
    shape = (h + th - 1, w + tw - 1)
    corr = np.fft.irfft2(np.fft.rfft2(view, s=shape, axes=(0, 1))
                        * np.fft.rfft2(sample[::-1, ::-1], s=shape, axes=(0, 1)),
                        s=shape, axes=(0, 1))[th - 1:h, tw - 1:w]
    total = _window_sum(view, th, tw)
    energy = np.maximum(0, _window_sum(view * view, th, tw) - total * total / (th * tw))
    norm = np.sqrt(energy * np.sum(sample ** 2))
    score = np.divide(corr, norm, out=np.full_like(corr, -1.0), where=norm > 1)
    y, x = np.unravel_index(int(np.argmax(score)), score.shape)
    return ((left // 2 + int(x)) * 2 + tw, (top // 2 + int(y)) * 2 + th) if score[y, x] >= threshold else None


def locate_channel(image, channel: str) -> tuple[int, int] | None:
    """Return one app-icon centre in the current *portrait frame*, never a recipient."""
    if channel not in CHANNELS or image is None or getattr(image, "ndim", 0) != 3:
        return None
    h, w = image.shape[:2]
    if not (w >= 440 and 1.55 <= h / w <= 2.70 and image.shape[2] in (3, 4)):
        return None
    ratio = 720 / w
    height = round(h * ratio)
    pixels = Image.fromarray(np.ascontiguousarray(image[:, :, 2::-1])).convert("L")
    gray = np.asarray(pixels.resize((360, height // 2), Image.Resampling.BILINEAR))
    # Only the game's portrait system chooser: both independently matched app
    # icons on the same row and the correctly positioned bottom Cancel button.
    # Contacts, which can also contain QQ text, do not authorize any touch.
    cancel = _match(gray, "sheet-cancel", 207, int(height * .84), 520, height, .86)
    if cancel is None:
        return None
    top, bottom = max(int(height * .59), cancel[1] - 350), cancel[1] - 100
    qq = _match(gray, "channel-qq", 35, top, 620, bottom, .86)
    douyin = _match(gray, "channel-douyin", 75, top, 675, bottom, .86)
    if not (qq and douyin and 64 <= douyin[0] - qq[0] <= 190
            and abs(qq[1] - douyin[1]) <= 23 and 140 <= cancel[1] - qq[1] <= 312):
        return None
    x, y = qq if channel == "QQ" else douyin
    point = (round(x / ratio), round(y / ratio))
    return point if 0 < point[0] < w - 1 and 0 < point[1] < h - 1 else None


def open_configured_channel(tasker, channel: str, *, seconds: float = 5.0) -> bool:
    """Try to open the configured app once; the person must send and return."""
    ctl = tasker.controller
    deadline = time.monotonic() + seconds
    previous = None
    while ctl and ctl.connected and not tasker.stopping and time.monotonic() < deadline:
        shot = ctl.post_screencap().wait()
        frame = shot.get() if shot.succeeded else None
        point = locate_channel(frame, channel)
        if point is not None:
            now = (*frame.shape[:2], *point)
            if (previous is not None and previous[:2] == now[:2]
                    and max(abs(previous[i] - now[i]) for i in (2, 3)) <= 8
                    and ctl.connected and not tasker.stopping):
                # Maa uses its most recent screenshot dimensions/orientation;
                # do not take another frame, retry a dispatched click or touch
                # any external screen.
                return bool(ctl.post_click(*point).wait().succeeded)
            previous = now
        else:
            previous = None
        time.sleep(.16)
    return False


def _params(argv):
    raw = argv.custom_action_param
    return (json.loads(raw) if isinstance(raw, str) and raw else raw) or {}


class IOSPickYardShareChannel(CustomAction):
    def run(self, context, argv):
        channel = _params(argv).get("channel")
        if channel not in CHANNELS:
            return False
        try:
            opened = open_configured_channel(context.tasker, channel)
        except (RuntimeError, ValueError, OSError):
            opened = False
        if opened:
            print(f"[iOS 庭院] 已打开{channel}；请手动完成分享后返回游戏。", file=sys.stderr, flush=True)
        else:
            print(f"[iOS 庭院] 未能确认{channel}系统入口，未尝试盲点；请手动选择并完成分享。",
                  file=sys.stderr, flush=True)
        return not context.tasker.stopping


class IOSYardShareUncompleted(CustomAction):
    def run(self, context, argv):
        reason = _params(argv).get("reason", "未确认游戏内分享奖励")
        print(f"[iOS 庭院] 任务未完成：{reason}。未继续自动收尾或删除关卡。",
              file=sys.stderr, flush=True)
        # An unhandled False is a native FAILED terminal. Unlike generic
        # post_stop(), it cannot be displayed by MXU as successful completion.
        return False

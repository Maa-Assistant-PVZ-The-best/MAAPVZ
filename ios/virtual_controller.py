"""Maa's logical controller backed by the selected native USB controller."""
import json
import logging
from functools import wraps
from threading import RLock

from maa.controller import ControllerEventSink, CustomController
from maa.define import MaaControllerFeatureEnum
from maa.event_sink import NotificationType

from scene_resolver import SceneResolver


class Geometry:
    def __init__(self, frame, logical, regions):
        self.frame = tuple(frame)
        self.width, self.height = logical
        self.center = (frame[0] - self.width) // 2
        self.regions = regions
        if frame[1] != self.height or self.center < 0:
            raise ValueError("Unsupported projection dimensions")
        for left, top, right, bottom, dx in regions:
            if not (0 <= left < right <= self.width and 0 <= top < bottom <= self.height
                    and 0 <= left + dx < right + dx <= frame[0]):
                raise ValueError("Invalid projection region")

    def normalize(self, frame):
        if frame.shape[1::-1] != self.frame:
            raise ValueError("截图尺寸和设备配置不一致")
        result = frame[:, self.center:self.center+self.width].copy()
        for left, top, right, bottom, dx in self.regions:
            result[top:bottom, left:right] = frame[top:bottom, left+dx:right+dx]
        return result

    def to_native(self, x, y):
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise ValueError("逻辑坐标越界")
        for left, top, right, bottom, dx in reversed(self.regions):
            if left <= x < right and top <= y < bottom:
                return x + dx, y
        return x + self.center, y


def input_callback(method):
    """Keep Python exceptions out of ctypes and propagate failed inputs to the runner."""
    @wraps(method)
    def checked(self, *args):
        try:
            if method(self, *args):
                return True
            reason = "设备拒绝操作或参数不受支持"
        except Exception as exc:
            reason = str(exc)
        self.error = self.error or f"{method.__name__}: {reason}"
        logging.error("%s", self.error)
        return False
    return checked


class VirtualController(CustomController, ControllerEventSink):
    def __init__(self, native, profile, path, bundle_id, dry_run=False):
        self.native = native
        self.bundle_id = bundle_id
        self.dry_run = dry_run
        settings = json.loads(path.read_text(encoding="utf-8"))
        self.resolver = SceneResolver(settings, path.parent)
        self.layouts = {mode: Geometry(profile["frame"], settings["logical"], regions)
                        for mode, regions in settings["regions"].items()}
        self.geometry = None
        self.contacts = {}
        self.lock = RLock()
        self.error = None
        self.native_gesture = None
        self.simple_node_gesture = False
        super().__init__()
        self.input_sink = self.add_sink(self)
        if self.input_sink is None:
            raise RuntimeError("无法监听控制器输入")

    def connect(self):
        return self.native.connected

    connected = connect

    def request_uuid(self):
        return str(self.native.uuid)

    def get_features(self):
        native = self.simple_node_gesture if self.native_gesture is None else self.native_gesture
        return (MaaControllerFeatureEnum.Null if native else
                MaaControllerFeatureEnum.UseMouseDownAndUpInsteadOfClick)

    def prepare_action(self, action):
        self.simple_node_gesture = False
        if action and action.type in ("Click", "Swipe"):
            p = action.param
            simple = action.type == "Click" or (len(p.end) == 1 and not p.only_hover and not any(p.end_hold))
            self.simple_node_gesture = simple and p.contact == 0 and p.pressure == 1
        if not action or action.type != "MultiSwipe":
            return
        contacts = set()
        for index, stroke in enumerate(action.param.swipes):
            contact = stroke["contact"] or index
            if not 0 <= contact < 5 or contact in contacts:
                self.error = "iOS MultiSwipe 需要独立的触点 0 至 4"
                return
            contacts.add(contact)
            # 5.16.1 ends each stroke at step_index == duration / 10.
            if len(stroke["end"]) != 1 or any(ms <= 0 or ms % 10 for ms in stroke["duration"]):
                self.error = "Maa 5.16.1 MultiSwipe 仅支持单段且时长为 10 毫秒正整倍数"
                return

    def on_controller_action(self, controller, noti_type, detail):
        # Public post_click/post_swipe calls from Agent run serially on this Maa
        # controller. Forward ordinary single-finger jobs as one native request.
        # Pipeline LongPress and MultiSwipe need Maa's individual contact events.
        if noti_type == NotificationType.Starting and detail.action in ("click", "swipe"):
            self.native_gesture = detail.param.get("contact", 0) == 0 and detail.param.get("pressure", 1) == 1
        else:
            self.native_gesture = None

    def screencap(self):
        with self.lock:
            try:
                job = self.native.post_screencap().wait()
                frame = job.get() if job.succeeded else None
                if frame is None or not frame.size or frame.max() < 16:
                    raise RuntimeError("iOS 截图失败或黑屏")
                mode = self.resolver.resolve(frame)
                geometry = self.layouts[mode]
                result = geometry.normalize(frame)
                if geometry is not self.geometry:
                    logging.info("画面映射 %s", mode)
                self.geometry = geometry
                return result
            except Exception as exc:
                self.geometry = None
                self.error = str(exc)
                raise

    def _send(self, method, *args):
        if self.error:
            return False
        logging.info("%s%s %s", "[Dry Run] " if self.dry_run else "", method.__name__, args)
        return self.dry_run or method(*args).wait().succeeded

    @input_callback
    def click(self, x, y):
        from time import monotonic, sleep

        with self.lock:
            point = (x, y)
            now = monotonic()
            pending = getattr(self, "_gourd_pending", None)
            self._gourd_pending = None

            gourd_targets = {
                (664, 573): (942, 573),
                (748, 577): (1026, 577),
                (830, 577): (1108, 577),
            }

            if (
                pending is not None
                and now - pending < 3
                and point in gourd_targets
            ):
                sleep(max(0, 0.25 - (now - pending)))
                target = gourd_targets[point]
                logging.info("Gourd mapping: %s -> %s", point, target)
                return self._send(self.native.post_click, *target)

            ok = bool(self.geometry and self._send(
                self.native.post_click,
                *self.geometry.to_native(x, y)
            ))

            if (
                ok
                and point == (749, 703)
                and self.geometry is self.layouts.get("battle")
                and self.geometry.frame == (1558, 720)
            ):
                self._gourd_pending = monotonic()

            return ok

    @input_callback
    def swipe(self, x1, y1, x2, y2, duration):
        with self.lock:
            g = self.geometry
            return bool(g and self._send(self.native.post_swipe, *g.to_native(x1, y1),
                                         *g.to_native(x2, y2), duration))

    @input_callback
    def touch_down(self, contact, x, y, pressure):
        with self.lock:
            g = self.geometry
            if not g or contact in self.contacts or not 0 <= contact < 5:
                return False
            if self._send(self.native.post_touch_down, *g.to_native(x, y), contact, pressure):
                self.contacts[contact] = g
                return True
            return False

    @input_callback
    def touch_move(self, contact, x, y, pressure):
        with self.lock:
            g = self.contacts.get(contact)
            return bool(g and self._send(self.native.post_touch_move, *g.to_native(x, y), contact, pressure))

    @input_callback
    def touch_up(self, contact):
        with self.lock:
            if contact not in self.contacts:
                return False
            ok = self.dry_run or self.native.post_touch_up(contact).wait().succeeded
            if ok:
                del self.contacts[contact]
            return ok

    def release(self):
        for contact in list(self.contacts):
            if not self.touch_up(contact):
                logging.error("释放触点 %d 失败", contact)
        if self.input_sink is not None:
            self.remove_sink(self.input_sink)
            self.input_sink = None

    @input_callback
    def start_app(self, intent):
        return intent == self.bundle_id and self._send(self.native.post_start_app, intent)

    @input_callback
    def stop_app(self, intent):
        return intent == self.bundle_id and self._send(self.native.post_stop_app, intent)

    @input_callback
    def unsupported(self, *args):
        logging.error("iOS 不支持此 Android 输入 %s", args)
        return False

    click_key = key_down = key_up = scroll = relative_move = unsupported

    def shell(self, cmd, timeout):
        self.unsupported("Android Shell")
        return None

    @input_callback
    def input_text(self, text):
        return text.isascii() and self._send(self.native.post_input_text, text)

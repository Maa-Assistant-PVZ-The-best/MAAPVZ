"""无尽选卡到进局之间的有限重试。识别复用 Pipeline，点击只用本帧识别框。"""

import time


COMM = "定位_全局_服务器通讯中"
PANEL = "无尽挑战_神器界面"
CLOSE = "无尽挑战_关闭神器界面"
START = "无尽挑战_选取植物_开始战斗"
IN_GAME = ("无尽挑战_局内识别boss关", "无尽挑战_进入到局内")

COMM_INTERVAL = 0.7
COMM_TIMEOUT = 30
ENTRY_TIMEOUT = 60
MAX_CLOSE = 4  # 首次 + 三次重试
MAX_START = 4
CLOSE_INTERVAL = 0.5
START_INTERVAL = 2


def _match(context, node, image):
    detail = context.run_recognition(node, image)
    if detail is None:
        raise RuntimeError(f"无法执行识别：{node}")
    return detail.box if detail.hit else None


def _click(tasker, box):
    if tasker.stopping:
        return
    x, y, w, h = box
    if not tasker.controller.post_click(x + w // 2, y + h // 2).wait().succeeded:
        raise RuntimeError("发送点击失败")


class BattleEntry:
    """一次选卡共享关闭次数。战前动作由原链执行，重试不回跳到战前动作。"""

    def __init__(self):
        self.closes = 0

    def run(self, context, *, start):
        tasker = context.tasker
        deadline = time.monotonic() + ENTRY_TIMEOUT
        comm_since = None
        starts = 0
        retry_at = 0
        ready = False
        reason = "等待选卡界面超时"
        while not tasker.stopping:
            image = tasker.controller.post_screencap().wait().get()
            now = time.monotonic()
            if tasker.stopping:
                return False
            if comm_since is not None and now - comm_since >= COMM_TIMEOUT:
                raise RuntimeError("服务器通讯超过 30 秒，请检查网络")
            if now >= deadline:
                raise RuntimeError(reason)
            if image is None:
                raise RuntimeError("选卡界面截图失败")
            if _match(context, COMM, image) is not None:
                if comm_since is None:
                    comm_since = now
                ready = False
                reason = "等待服务器通讯结束超时"
                time.sleep(min(COMM_INTERVAL, COMM_TIMEOUT - (now - comm_since)))
                continue
            comm_since = None

            # 局内标志优先，尤其是按钮已消失但转场很慢时，绝不盲点。
            if start and any(_match(context, node, image) is not None for node in IN_GAME):
                return True
            title = _match(context, PANEL, image)
            close = _match(context, CLOSE, image)
            if title is not None or close is not None:
                ready = False
                reason = "神器界面未关闭，请检查网络或手动关闭后重试"
                if title is not None and close is not None:
                    if self.closes >= MAX_CLOSE:
                        raise RuntimeError(reason)
                    _click(tasker, close)
                    self.closes += 1
                time.sleep(CLOSE_INTERVAL)
                continue

            button = _match(context, START, image)
            if button is None:
                ready = False
                reason = "等待进入战斗超时" if starts else "等待开始战斗按钮超时"
            elif not ready:
                # 连续两帧无遮挡，避免把弹窗动画期间的一次漏识别当作关闭成功。
                ready = True
            elif not start:
                return True
            elif now >= retry_at:
                if starts >= MAX_START:
                    raise RuntimeError("点击开始战斗后仍停留在选卡界面，请检查游戏")
                _click(tasker, button)
                starts += 1
                retry_at = time.monotonic() + START_INTERVAL
                ready = False
            time.sleep(0.2)
        return False

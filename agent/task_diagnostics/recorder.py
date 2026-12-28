"""按真实任务编号关联事件。回调只更新内存，工作线程负责所有归档。"""

# 模型：gpt-6.3-astra，思考强度：ultra
from collections import deque
import sys
import threading
import time

from .session import ABORTS, Run, RESULTS, NODES, TASKS, format_event
from .storage import Storage


def _clock():
    return time.monotonic(), time.time()


class Recorder:
    def __init__(self, root, *, clock=_clock):
        self.clock = clock
        self.store = Storage(root)
        self.lock = threading.RLock()
        self.live = {}
        self.ended = deque(maxlen=256)
        self.unknown = None
        self.pending = deque()
        self.discard = set()
        self.wake = threading.Event()
        self.closed = False
        self.error = False
        self.worker = threading.Thread(target=self._write, name="maapvz-diagnostics", daemon=True)
        self.worker.start()

    def begin(self, task_id, entry, *, action=False):
        if type(task_id) is not int or task_id <= 0:
            return None
        with self.lock:
            if self.closed:
                return None
            if task_id in self.live:
                return self.live[task_id]
            if action and task_id in self.ended:
                return None
            if self.unknown and self.unknown[0] == task_id:
                self.unknown = None
            if len(self.live) >= 64:
                # 不转发任务终态的宿主也要限制内存。被淘汰的片段待实例退出后恢复。
                oldest = self.live.pop(next(iter(self.live)))
                oldest.active = False
                self.discard.add(oldest.uid)
                self.error = True
                self.wake.set()
            run = self.live[task_id] = Run(entry)
            return run

    def observe(self, task_id, node, *, event="node", elapsed_ms=None):
        with self.lock:
            run = self.live.get(task_id)
            if not run or not isinstance(node, str):
                return
            if event == "abort" and node in ABORTS:
                if not run.children:
                    run.aborted = ABORTS[node]
                run.add(self.clock(), "[流程] 主动终止 " + ABORTS[node])
                return
            labels = {"node": "进入节点", "node_failed": "节点失败",
                      "action_failed": "动作失败", "miss": "候选暂未命中"}
            if event not in labels:
                return
            # 不输出动态注入的节点名称。与公开入口/节点表完全匹配时才提供语义。
            stage = NODES.get(node) or TASKS.get(node)
            clock = self.clock()
            progress = False
            if event == "node":
                progress = bool(stage and stage != run.last_node)
                run.last_node = stage
                run.node_start = clock[0]
            elif (event == "node_failed" and stage and stage == run.last_node
                  and elapsed_ms is None and run.node_start is not None):
                # 起止回调仅能证实经过的时间，不能据此判定超时。
                elapsed_ms = round((clock[0] - run.node_start) * 1000)
            text = format_event("流程", labels[event], {"elapsed_ms": elapsed_ms})
            run.add(clock, text + (" " + stage if stage else ""), progress=progress)

    def finish(self, task_id, status, *, reason=None, elapsed_ms=None):
        if status != "success" and status not in RESULTS:
            return
        with self.lock:
            run = self.live.get(task_id)
            if self.closed:
                return
            if run and run.children:
                run.add(self.clock(), "子流程返回")
                return
            if not run:
                if not (self.unknown and self.unknown[0] == task_id and status != "unknown"):
                    return
                _, run = self.unknown
                self.unknown = None
            else:
                self.live.pop(task_id)
                self.ended.append(task_id)
            run.active = False
            # 模型：GPT-6，思考强度：未知。已确认的异常 StopTask 优先于框架取消通知。
            if run.aborted and status in ("success", "failed", "stopped"):
                status = "failed"
            elif run.stopping and status != "stopped":
                status = "unknown"
            if status == "unknown":
                if not run.seen:
                    return
                self.unknown = task_id, run
            self._enqueue(run.snapshot(self.clock(), status, reason, elapsed_ms))

    def _enqueue(self, snapshot):
        if len(self.pending) >= 64:
            old = self.pending.popleft()
            self.discard.add(old.uid)
            self.error = True
        self.pending.append(snapshot)
        self.wake.set()

    def _take(self, checkpoint):
        with self.lock:
            jobs = self.pending
            self.pending = deque()
            discard, self.discard = self.discard, set()
            now = self.clock()
            parts = []
            if checkpoint:
                for run in self.live.values():
                    run.trim(now[0])
                    if run.dirty and run.seen:
                        parts.append(run.snapshot(run.last_event))
            return jobs, parts, discard, self.closed, now[1]

    def _write(self):
        warned = False

        def warn():
            nonlocal warned
            if not warned:
                warned = True
                try:
                    print("[诊断] 部分明细未能保存，请检查目录权限和剩余空间。", file=sys.stderr)
                except Exception:
                    pass

        try:
            self.store.open(self.clock()[1])
            next_save = time.monotonic() + 1
            last_cleanup = self.clock()[1]
            while True:
                self.wake.wait(max(0, next_save - time.monotonic()))
                self.wake.clear()
                save = time.monotonic() >= next_save
                jobs, parts, discard, closed, now = self._take(save)
                if self.error:
                    warn()
                for uid in discard:
                    try:
                        self.store.discard(uid)
                    except OSError:
                        warn()
                for item in jobs:
                    try:
                        self.store.finish(item, now)
                    except Exception:
                        warn()
                for item in parts:
                    try:
                        self.store.checkpoint(item)
                    except Exception:
                        warn()
                if closed:
                    break
                if save:
                    next_save = time.monotonic() + 1
                    if now - last_cleanup >= 3600:
                        last_cleanup = now
                        try:
                            self.store.maintain(now)
                        except OSError:
                            warn()
        except Exception:
            warn()
        finally:
            try:
                self.store.close()
            except Exception:
                warn()

    def close(self):
        with self.lock:
            if not self.closed:
                self.closed = True
                newest = max((run for run in self.live.values() if run.seen),
                             key=lambda run: run.last_event, default=None)
                for run in self.live.values():
                    run.active = False
                    if run is newest:
                        self._enqueue(run.snapshot(run.last_event))
                    else:
                        self.discard.add(run.uid)
                self.live.clear()
                self.wake.set()
        self.worker.join(timeout=2)

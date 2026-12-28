"""本项目的独立文本归档。只在诊断工作线程进行文件操作。"""

# 模型：gpt-6.3-astra，思考强度：ultra
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import secrets
import tempfile
import time

from .session import RESULTS, TASKS, stamp


PREFIX = "custom.log.maapvz."
INDEX = PREFIX + "index.log"
INDEX_HEADER = "MAAPVZ 诊断索引 v1\n"
OWNED = re.compile(r"custom\.log\.maapvz\.(failed\.\d+\.[0-9a-f]{24}|unknown|stopped)\.log")
UID = re.compile("[0-9a-f]{24}")
WEEK = 7 * 86400


def _link(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _replace(path, data):
    if _link(path):
        raise OSError("不写入链接")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp") as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
        except OSError:
            stream.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def _lease(path, *, wait=False):
    """文件句柄随进程退出释放。永远不靠文件年龄判定其他实例已退出。"""
    if _link(path):
        raise OSError("不锁定链接")
    with path.open("a+b") as stream:
        deadline = time.monotonic() + (2 if wait else 0)
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.025)
        yield


@dataclass(frozen=True)
class Record:
    uid: str
    wall: float
    status: str
    title: str
    level: int

    @property
    def name(self):
        suffix = self.status
        if suffix == "failed":
            suffix += f".{int(self.wall * 1000)}.{self.uid}"
        return PREFIX + suffix + ".log"

    def index_line(self):
        level = f"  第{self.level}关" if self.level else ""
        return f"{stamp(self.wall)}  {self.title}{level}  {RESULTS[self.status]}  {self.name}\n"


def _encode(snapshot):
    meta = Record(snapshot.uid, snapshot.wall, snapshot.status, snapshot.title, snapshot.level)
    # 校验尾行防止把残缺文件或同名用户文件当作自己的归档。
    body = (snapshot.render() + f"MAAPVZ/1 {meta.uid} {meta.wall} {meta.status} "
            f"{meta.title} {meta.level} ").encode("utf-8")
    return meta, body + hashlib.sha256(body).hexdigest().encode("ascii") + b"\n"


def _read(path):
    if _link(path) or not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
        return None
    data = path.read_bytes()
    body, _, digest = data.rstrip(b"\n").rpartition(b" ")
    if hashlib.sha256(body + b" ").hexdigest().encode("ascii") != digest:
        return None
    try:
        tag, uid, wall, status, title, level = body.rsplit(b"\n", 1)[-1].decode().split()
        if (tag != "MAAPVZ/1" or not UID.fullmatch(uid) or status not in RESULTS
                or title not in (*TASKS.values(), "其他任务") or not 0 <= int(level) <= 9999
                or not 0 <= float(wall) < 10**11):
            return None
        meta = Record(uid, float(wall), status, title, int(level))
        if path.name in (meta.name, uid + ".part"):
            return meta
    except (ValueError, OverflowError):
        pass
    return None


class Storage:
    def __init__(self, root):
        self.root = Path(root)
        self.pending = self.root / "maapvz_pending"
        self.own = self.pending / secrets.token_hex(12)
        self.lock = self.pending / "archive.lock"
        self.lease = None

    def open(self, now):
        if _link(self.root) or _link(self.pending):
            raise OSError("不写入链接目录")
        self.pending.mkdir(parents=True, exist_ok=True)
        with _lease(self.lock, wait=True):
            self.own.mkdir()
            lease = _lease(self.own / "live.lock")
            lease.__enter__()
            self.lease = lease
            for folder in self.pending.iterdir():
                if (folder == self.own or not UID.fullmatch(folder.name)
                        or _link(folder) or not folder.is_dir()):
                    continue
                lock = folder / "live.lock"
                if not lock.is_file() or _link(lock):
                    continue
                try:
                    with _lease(lock):
                        for part in folder.glob("*.part"):
                            if UID.fullmatch(part.stem) and (meta := _read(part)):
                                self._publish(meta, part.read_bytes())
                                part.unlink()
                except OSError:
                    continue  # 仍在运行，或暂时无法恢复
                self._remove_empty(folder)
            self._index(now)

    @staticmethod
    def _remove_empty(folder):
        lock = folder / "live.lock"
        if not _link(lock) and all(p == lock for p in folder.iterdir()):
            lock.unlink(missing_ok=True)
            folder.rmdir()

    def close(self):
        if self.lease:
            try:
                with _lease(self.lock, wait=True):
                    self.lease.__exit__(None, None, None)
                    self.lease = None
                    self._remove_empty(self.own)
            finally:
                if self.lease:
                    self.lease.__exit__(None, None, None)
                    self.lease = None

    def _publish(self, meta, data):
        target = self.root / meta.name
        if target.exists():
            old = _read(target)
            if not old:
                raise OSError("保留同名的其他文件")
            if old.wall > meta.wall:
                return
        _replace(target, data)

    def _index(self, now):
        records = []
        for path in self.root.glob(PREFIX + "*.log"):
            if OWNED.fullmatch(path.name) and (item := _read(path)):
                records.append(item)
        records.sort(key=lambda item: (item.wall, item.uid), reverse=True)
        kept = []
        failures = 0
        for item in records:
            if item.status == "failed":
                failures += 1
                if failures > 30 or item.wall < now - WEEK:
                    (self.root / item.name).unlink()
                    continue
            kept.append(item.index_line())
        target = self.root / INDEX
        if _link(target):
            return
        if target.exists():
            with target.open("rb") as stream:
                if stream.readline(128) != INDEX_HEADER.encode():
                    return
        if kept or target.exists():
            _replace(target, (INDEX_HEADER + "".join(kept)).encode("utf-8"))

    def checkpoint(self, snapshot):
        _, data = _encode(snapshot)
        _replace(self.own / (snapshot.uid + ".part"), data)

    def maintain(self, now):
        with _lease(self.lock, wait=True):
            self._index(now)

    def discard(self, uid):
        part = self.own / (uid + ".part")
        if _read(part):
            part.unlink()

    def finish(self, snapshot, now):
        part = self.own / (snapshot.uid + ".part")
        unknown = self.root / (PREFIX + "unknown.log")
        if snapshot.status == "success":
            self.discard(snapshot.uid)
            if not unknown.exists():
                return
        else:
            meta, data = _encode(snapshot)
            # 终态也写入片段，归档替换失败时可在下一次启动继续。
            _replace(part, data)
        with _lease(self.lock, wait=True):
            if snapshot.status != "success":
                self._publish(meta, data)
                part.unlink(missing_ok=True)
            if snapshot.status != "unknown" and (old := _read(unknown)) and old.uid == snapshot.uid:
                unknown.unlink()
            elif snapshot.status == "success":
                return
            self._index(now)

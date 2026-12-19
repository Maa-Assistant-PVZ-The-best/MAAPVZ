# -*- coding: utf-8 -*-
"""exit_watchdog —— MFA 关闭时让 agent python 进程随之退出。

背景：MFA 的 agent 是独立子进程。关闭 MFA 时 `AgentServer.join()` 不会返回
（IPC 连接静默断开，nanomsg 服务端感知不到），python.exe 残留在系统里。

方案：启动时从祖先链中找到真正拥有 Agent 的 MXU / MFA（或明确属于 CLI
runner / VSCode 扩展的宿主），只记该宿主的 PID 和 exe 名。后台每 1.5 秒复查：
真实宿主消失或 PID 被其他程序复用 → 宽限 2 秒 → `os._exit(0)`。
浏览器、终端和 Explorer 只是启动链上的进程，不能决定 Agent 的生命周期。
toolhelp32 对同用户进程无权限要求（不碰 CIM/WMI——部分环境拒绝访问）。

⚠️ 已废弃的路线（别再走）：
- 轮询 `tasker.running/stopping`：context/tasker 句柄在 action 结束即被
  服务端回收，轮询会发空 id 反向请求（客户端报 `tasker not found`），
  且局内无 custom 的长窗口会拿到假 False 误自杀。

⚠️ 「任务终态事件自杀」只在 VSCode 扩展宿主下武装：
- 桌面端 MFAAvalonia 停任务后**不会重拉 agent，只复用原进程**——
  自杀后第二次任务 custom 全废只能重启软件（2026-10-04 打包版实测踩坑）。
- VSCode 扩展（maa-support）每次 startTask 都会 agent start race 尝试重拉，
  进程死了自动起新的——停任务即自杀反而顺手实现了
  「改代码 -> 停 -> 重跑 = 新代码」的 dev 循环。
  注意：扩展复用进程 => 任何 agent 代码改动都要旧进程先死才生效，
  所以这条路径对 dev 是刚需。

注意：
- `os._exit` 是强退：即使某个 action 卡在死循环里也能退掉；
- 所有线程均为 daemon，不阻碍正常退出。

用法（main.py）：`exit_watchdog.arm(AgentServer)`（import 后即可调用）。
"""

import ctypes
import os
import sys
import threading
import time

# ===========================================================================
# 平台检测
# ===========================================================================
_IS_WINDOWS = sys.platform == "win32"

if _IS_WINDOWS:
    from ctypes import wintypes

    _TH32CS_SNAPPROCESS = 0x2
    _INVALID_HANDLE = ctypes.c_void_p(-1).value

    class _PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_void_p),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * wintypes.MAX_PATH),
        ]

else:
    # 非 Windows 下这些符号用不到，但为了代码可读性保留占位
    _TH32CS_SNAPPROCESS = None
    _INVALID_HANDLE = None
    _PROCESSENTRY32W = None


_exit_armed = False
_arm_lock = threading.Lock()
_dev_mode = False  # VSCode 扩展宿主（arm 时按祖先链判定）


def _schedule_exit(reason: str, grace: float = 2.0) -> None:
    """宽限 grace 秒后强退（只武装一次）。"""
    global _exit_armed
    with _arm_lock:
        if _exit_armed:
            return
        _exit_armed = True

    def _boom():
        try:
            print(
                f"[exit_watchdog] {reason}，{grace:.0f}s 后退出进程",
                file=sys.stderr,
                flush=True,
            )
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:
            pass
        time.sleep(grace)
        os._exit(0)

    threading.Thread(target=_boom, daemon=True, name="exit-watchdog").start()


# ===========================================================================
# 进程表：Windows / POSIX 实现
# ===========================================================================


def _process_map_windows() -> dict:
    """{pid: (ppid, exe_name)} 快照（toolhelp32）。"""
    k32 = ctypes.windll.kernel32
    snap = k32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if not snap or snap == _INVALID_HANDLE:
        return {}
    m = {}
    try:
        e = _PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            m[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile)
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return m


def _process_map_posix() -> dict:
    """Linux/Android：扫 /proc 拿 {pid: (ppid, comm)}。

    ⚠️ Android 上 SELinux 可能限制跨 uid 进程可见性：
      - 自己 uid 的进程通常能读 /proc/<pid>/comm 和 /proc/<pid>/status
      - 系统进程 / 其他 app 可能读不到，这些 pid 会被跳过
    拿不全时 _ancestor_chain 会返回空链，_start_ancestor_watch 自动跳过监控。
    """
    m = {}
    try:
        entries = os.listdir("/proc")
    except OSError:
        return m
    for entry in entries:
        if not entry.isdigit():
            continue
        pid = int(entry)
        try:
            with open(
                f"/proc/{pid}/comm", "r", encoding="utf-8", errors="replace"
            ) as f:
                comm = f.read().strip()
            ppid = 0
            with open(
                f"/proc/{pid}/status", "r", encoding="utf-8", errors="replace"
            ) as f:
                for line in f:
                    if line.startswith("PPid:"):
                        try:
                            ppid = int(line.split()[1])
                        except (IndexError, ValueError):
                            ppid = 0
                        break
            m[pid] = (ppid, comm)
        except (OSError, ValueError):
            continue
    return m


def _process_map() -> dict:
    if _IS_WINDOWS:
        return _process_map_windows()
    return _process_map_posix()


def _ancestor_chain(levels: int = 6):
    """启动时记录祖先链 [(pid, exe_name), ...]：直接父进程起最多 levels 层。

    典型链路：MFA -> pwsh(终端宿主) -> python，即 [(pwsh), (MFA)]；
    MFA 直拉时 [(MFA), (它的父进程)]；VSCode 扩展可能是
    Code.exe -> node(扩展宿主) -> python，甚至中间再垫壳进程 ——
    所以层数放宽到 6（2026-10-07：2 层在新链路下够不到 Code.exe，
    导致 dev 模式判定失效，"停任务即退"不再武装）。祖先链仅用于寻找实际宿主。
    """
    m = _process_map()
    chain = []
    pid = os.getppid()
    for _ in range(levels):
        info = m.get(pid)
        if not info:
            break
        ppid, name = info
        chain.append((pid, name))
        pid = ppid
    return chain


def _register_tasker_sink(AgentServer) -> None:
    """注册 agent 侧 tasker 事件 sink：任务终态（停止/成功/失败）-> 退出进程。

    客户端->agent 单向推送，零反向查询。只在 VSCode 扩展宿主下由 arm() 调用。
    """
    from maa.tasker import TaskerEventSink

    class _ExitSink(TaskerEventSink):
        def on_raw_notification(self, tasker, msg, details):
            try:
                if (
                    isinstance(msg, str)
                    and msg.startswith("Tasker.Task.")
                    and not msg.endswith(".Starting")
                ):
                    _schedule_exit(f"收到任务终态事件 {msg}", grace=3.0)
            except Exception:
                pass

    try:
        AgentServer.add_tasker_sink(sink=_ExitSink())
        print(
            "[exit_watchdog] 已注册 tasker sink（任务结束即退出进程）",
            file=sys.stderr,
            flush=True,
        )
    except Exception as e:
        print(
            f"[exit_watchdog] tasker sink 注册失败：{type(e).__name__}: {e}",
            file=sys.stderr,
            flush=True,
        )


_DESKTOP_HOSTS = frozenset(("maapvz.exe", "mxu.exe", "mfaavalonia.exe"))
_DEV_HOSTS = frozenset(("code.exe", "code - insiders.exe"))


def _watch_owner(chain, runner_pid=None):
    """Return (single verified owner, is_vscode); don't monitor unrelated launchers."""
    if runner_pid is not None:
        return next((item for item in chain if item[0] == runner_pid), None), False
    host = next((item for item in chain if item[1].lower() in _DESKTOP_HOSTS), None)
    if host is not None:
        return host, False
    if not os.getenv("PI_CONTROLLER"):
        dev = next((item for item in chain if item[1].lower() in _DEV_HOSTS), None)
        if dev is not None:
            return dev, True
    return None, False


def _owner_exited(owner, process_map):
    # An empty process snapshot is a failed query, not proof of an exit.
    if not process_map:
        return False
    pid, name = owner
    cur = process_map.get(pid)
    return cur is None or cur[1].lower() != name.lower()


def _start_ancestor_watch(owner) -> None:
    """监测真实宿主退出，不把关闭浏览器或终端当成退出应用。"""
    if owner is None:
        print(
            "[exit_watchdog] 未找到可确认的 Agent 宿主，跳过宿主监控",
            file=sys.stderr,
            flush=True,
        )
        return
    pid, name = owner
    print(f"[exit_watchdog] Agent 宿主：{name}({pid})", file=sys.stderr, flush=True)

    def _watch():
        while True:
            time.sleep(1.5)
            try:
                if _owner_exited(owner, _process_map()):
                    _schedule_exit(f"Agent 宿主 {name}({pid}) 已退出")
                    return
            except Exception:
                pass  # 快照失败不致命，下轮再查

    threading.Thread(target=_watch, daemon=True, name="ancestor-watch").start()


def on_task_stopped(reason: str = "任务停止（VSCode 宿主）") -> None:
    """custom action 在运行期间观测到任务停止（tasker.stopping/running=False）时调用。

    action 运行期间 context/tasker 句柄是有效的，这是**唯一可靠的停止观测点**
    （action 外句柄即被回收；终态事件 sink 是否被客户端转发没有保证）。
    VSCode 宿主下安排进程退出；桌面端复用进程，无视。
    """
    if _dev_mode:
        _schedule_exit(reason, grace=1.0)


def arm(AgentServer=None) -> None:
    """武装退出路径。

    - 已确认的宿主进程退出时，结束 Agent。
    - Tasker.Task 终态事件自杀：仅当祖先链显示运行在 VSCode 扩展宿主
      （Code.exe）下才武装——扩展每次 startTask 都会重拉死掉的 agent，
      停任务即退出 = dev 改代码即刻生效；桌面端 MFAAvalonia 复用进程，
      绝不能武装（否则停一次任务后续全废）。
      Android 上没有 VSCode 扩展宿主,不装
    """
    global _dev_mode
    # 2026-10-28：安卓端（chaquopy）没有 ctypes.windll，_ancestor_chain 必炸
    # （AttributeError -> agent 启动即退出码 1）。安卓上 agent 生命周期由
    # MaaFwApp 外壳自己管理，看门狗整体不适用——非 Windows 直接不武装。
    if sys.platform != "win32":
        print(f"[exit_watchdog] 非 Windows 平台（{sys.platform}），不武装"
              "（宿主生命周期由外壳管理）", file=sys.stderr, flush=True)
        return
    chain = _ancestor_chain()
    runner = os.environ.get("MAAPVZ_IOS_RUNNER_PID", "")
    runner_pid = int(runner) if os.environ.get("MAAPVZ_PLATFORM") == "ios" and runner.isdecimal() else None
    owner, _dev_mode = _watch_owner(chain, runner_pid)
    _start_ancestor_watch(owner)

    if _dev_mode:
        _register_tasker_sink(AgentServer)
        print(
            "[exit_watchdog] 检测到 VSCode 扩展宿主：停任务即退出进程"
            "（重跑自动加载新代码）",
            file=sys.stderr,
            flush=True,
        )

"""无尽作业集的目录、原子写入、世界绑定与读取顺序。此模块不依赖编译器、Maa 或网页服务。"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, Optional, Tuple


class JobSetError(Exception):
    """作业集载入/校验失败。"""


class JobRestoreError(JobSetError):
    """保存失败后未能还原原文件，向用户说明备份位置。"""


_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def resource_dir_for(root: Path = _REPO_ROOT) -> Path:
    """定位资源根目录（pipeline / 图片 / 模型等；作业集**不**在这里面）。

    两种布局并存，运行时自动判断：
      - 发行包：<根>/resource/ 存在（MaaFramework 的正式资源目录，
                install.py 把 assets/resource 的内容摊平拷到这里）
      - 开发仓库：没有 <根>/resource/，资源在 <根>/assets/resource/
    """
    root = Path(root)
    packaged = root / "resource"
    if packaged.is_dir():
        return packaged
    return root / "assets" / "resource"


RESOURCE_DIR = resource_dir_for()


def is_android() -> bool:
    """是否跑在安卓端（与 agent/my_action.py 的 _IS_ANDROID 同一口径）。

    安卓上 <根> 是 MaaFwApp 的 pi 解包树，作业集必须放到它外面 —— 见 jobs_dir_for。
    """
    return (
        os.environ.get("MAA_JOB_EDITOR_ANDROID") == "1"
        or "ANDROID_ROOT" in os.environ
        or "ANDROID_DATA" in os.environ
        or (sys.platform.startswith("linux") and Path("/system/build.prop").is_file())
    )


def jobs_dir_for(root: Path, android: bool = False) -> Path:
    """作业集目录（用户数据）—— ★ 必须落在「更新不会整棵替换」的位置。

    三种布局，判据与 resource_dir_for 同源：

      - 安卓（root = pi 解包树）：root/../jobs
        MaaFwApp 升级只整体替换包里带的根级条目（resource/、agent/、
        game_assist_tools/ …），设置里的「重新解压资源」更会把整棵 pi 删了重解。
        只有与 pi 同级才活得下来（见 Android/MaaFwApp/INTEGRATION.md 的
        「更新只整体替换新包根目录下有的条目，其余不动」）。
      - 桌面发行包（root/resource/ 存在）：root/jobs
        包里没有 jobs/ 这一项 -> 差分更新只覆盖/删除包内文件，不会动它。
      - 开发仓库：root/assets/resource/jobs（.gitignore 已排除，夹具也放这儿）

    ★ 2026-10-30 之前作业集在 <根>/resource/jobs，那是包根级条目 ——
      安卓端每次升级都会被清空（用户作业集全丢），才挪到现在的位置。
    """
    root = Path(root)
    if android:
        return root.parent / "jobs"
    if (root / "resource").is_dir():
        return root / "jobs"
    return root / "assets" / "resource" / "jobs"


DEFAULT_JOBS_DIR = jobs_dir_for(_REPO_ROOT, is_android())


def legacy_jobs_dirs(root: Path = _REPO_ROOT):
    """由新到旧列出历史目录，目标位置有同名文件时保留现有版本。"""
    root = Path(root)
    return [root / "resource" / "jobs", root / "assets" / "resource" / "jobs"]


LEGACY_JOBS_DIRS = legacy_jobs_dirs()
CURRENT_FILE = "current.json"


def migrate_legacy_jobs(dst: Optional[Path] = None, *, sources=None) -> int:
    """把历史布局里的作业集搬到 DEFAULT_JOBS_DIR。返回搬动的文件数。

    只搬 .json（含 current.json）；目标已存在同名文件时**不覆盖**（新位置优先）。
    任一来源读不了就跳过，不抛异常 —— 用户数据问题不该把任务打死。
    """
    dst = Path(dst) if dst is not None else DEFAULT_JOBS_DIR

    moved = 0
    if sources is None:
        sources = LEGACY_JOBS_DIRS
    for source in sources:
        src = Path(source)
        if src == dst or not src.is_dir():
            continue
        try:
            entries = sorted(src.iterdir())
        except OSError:
            continue
        for f in entries:
            if not f.is_file() or f.suffix != ".json":
                continue
            target = dst / f.name
            if target.exists():
                continue
            try:
                dst.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), str(target))
                moved += 1
            except OSError:
                # 单个文件失败不影响其它文件；也不阻断启动
                continue
    return moved


def _load_json(path: Path):
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def _read_json(path: Path) -> Dict[str, Any]:
    """运行端需要向任务窗口报告文件位置和错误类别。"""
    try:
        return _load_json(path)
    except FileNotFoundError:
        raise JobSetError(f"文件不存在：{path}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise JobSetError(f"JSON 解析失败 {path}: {e}")
    except OSError as e:
        raise JobSetError(f"读取失败 {path}: {e}")


# 作业链是本机的选择，不写入可分享的作业集或表内的 world_chains。
def job_world(name: str) -> str:
    """对齐游戏和编辑器中同一世界的不同写法。"""
    name = name.strip() if isinstance(name, str) else ""
    return {"埃及世界": "神秘埃及", "地宫遗迹": "地宫无尽"}.get(name, name)


def read_job_selection(jobs_dir=None) -> dict:
    """旧 current.json 只有 code，保留它作为编辑器当前选择。"""
    path = Path(jobs_dir or DEFAULT_JOBS_DIR) / CURRENT_FILE
    data = _read_json(path) if path.is_file() else {}
    if not isinstance(data, dict) or not isinstance(data.get("chain", {}), dict):
        raise JobSetError("作业链配置格式错误，请检查 jobs/current.json")
    return {"code": data.get("code") if valid_job_code(data.get("code")) else "",
            "chain": {k: v for k, v in data.get("chain", {}).items() if valid_job_code(v)},
            "fallback": data.get("fallback") if valid_job_code(data.get("fallback")) else ""}


# 桌面和安卓共用原编辑器的写锁和原子替换，避免切换时覆盖世界绑定。
JOB_WRITE_LOCK = threading.RLock()


def valid_job_code(code):
    return (isinstance(code, str) and code.lower() != "current"
            and re.fullmatch(r"[A-Za-z0-9_-]+", code) is not None)


def write_job_json(path, data, *, indent=None):
    """在同目录完整写入并关闭后替换旧文件。返回本次写入的文件标识，供回滚核对。"""
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=os.path.dirname(path),
                                      suffix=".tmp", delete=False)
    try:
        with tmp:
            json.dump(data, tmp, ensure_ascii=False, indent=indent)
        written = os.stat(tmp.name)
        os.replace(tmp.name, path)
        return written
    finally:
        try:
            os.unlink(tmp.name)
        except FileNotFoundError:
            pass


def _world_names():
    data = _read_json(_REPO_ROOT / "game_assist_tools/endless_setup/static/data/worlds.json")
    return {w["name"] for w in data["worlds"]}


def _save_and_select(path, code, data, create_only):
    """写锁内保存单关并切换指针。先验证指针并留存原始字节，磁盘满时也能直接换回。"""
    read_job_selection(path.parent)
    backup = None
    try:
        if not create_only:
            with path.open("rb") as src, tempfile.NamedTemporaryFile(
                    dir=path.parent, prefix=code + ".", suffix=".bak", delete=False) as tmp:
                backup = Path(tmp.name)
                shutil.copyfileobj(src, tmp)
        written = write_job_json(path, data, indent=2)
        try:
            update_job_selection(path.parent, {"code": code})
        except (OSError, ValueError, JobSetError):
            # 云同步或其他进程可能已换掉这个文件。只回滚本次写入的版本。
            current = path.lstat() if path.exists() else None
            if (current and os.path.samestat(written, current)
                    and written.st_size == current.st_size and written.st_mtime_ns == current.st_mtime_ns):
                if backup is None:
                    path.unlink()
                else:
                    # 文件仍被占用时保留备份，不能在 finally 里删除最后一份原稿。
                    original, backup = backup, None
                    try:
                        os.replace(original, path)
                    except OSError as exc:
                        raise JobRestoreError(
                            f"未能切换当前作业并恢复 {path.name}，原文件已保留在同目录的 {original.name}"
                        ) from exc
            raise
    finally:
        if backup is not None:
            backup.unlink(missing_ok=True)


def save_local_job(jobs_dir, code, data, *, create_only=False, importing="", select_current=False):
    """编译后复查同名文件。普通关卡可同时设为当前，无尽导入仅自动填补空的世界绑定。"""
    if not valid_job_code(code):
        raise ValueError("作业集代码不合法")
    directory = Path(jobs_dir)
    path = directory / f"{code}.json"
    with JOB_WRITE_LOCK:
        if create_only and path.exists():
            return None
        if select_current:
            _save_and_select(path, code, data, create_only)
            return ""
        world = job_world(data.get("world")) if importing == "1" else ""
        if world and world in _world_names():
            selection = read_job_selection(directory)
            bound = selection["chain"].get(world)
            if bound and bound != code and (directory / f"{bound}.json").is_file():
                world = ""
        else:
            world = ""
        write_job_json(path, data, indent=2)
        if world:
            selection["chain"][world] = code
            write_job_json(directory / CURRENT_FILE, selection)
        return world


def delete_local_job(jobs_dir, code):
    """同步解除所有关联。作业文件删除失败时恢复整个指针。"""
    if not valid_job_code(code):
        raise ValueError("作业集代码不合法")
    directory = Path(jobs_dir)
    path = directory / f"{code}.json"
    with JOB_WRITE_LOCK:
        if not path.is_file():
            raise FileNotFoundError("作业集不存在：" + code)
        old = read_job_selection(directory)
        new = {k: "" if v == code else v for k, v in old.items()}
        new["chain"] = {k: v for k, v in old["chain"].items() if v != code}
        if new != old:
            write_job_json(directory / CURRENT_FILE, new)
        try:
            path.unlink()
        except OSError:
            if new != old:
                write_job_json(directory / CURRENT_FILE, old)
            raise
        return old["code"] == code


def update_job_selection(jobs_dir, changes):
    """切换当前文件不能清空作业链，反之亦然。"""
    if not isinstance(changes, dict):
        raise ValueError("作业链参数错误")
    if set(changes) == {"code"}:
        codes = [changes["code"]]
    elif set(changes) == {"chain", "fallback"} and isinstance(changes["chain"], dict):
        chain = changes["chain"]
        if chain.keys() - _world_names():
            raise ValueError("作业链包含未知世界")
        codes = [*chain.values(), changes["fallback"]]
    else:
        # 保持 fallback 存储字段，提示与界面统一。
        raise ValueError("请提交当前作业集或完整的作业链和默认作业集选择")
    directory = Path(jobs_dir)
    with JOB_WRITE_LOCK:
        for code in codes:
            if code == "":
                continue
            if not valid_job_code(code):
                raise ValueError("作业集代码不合法")
            if not (directory / f"{code}.json").is_file():
                raise FileNotFoundError("作业集不存在：" + code)
        selection = read_job_selection(directory)
        selection.update(changes)
        write_job_json(directory / CURRENT_FILE, selection)


def read_current_code(jobs_dir: Optional[Path] = None) -> str:
    try:
        return read_job_selection(jobs_dir)["code"]
    except JobSetError:
        return ""


def read_selected_job(
    code: Optional[str] = None,
    jobs_dir: Optional[Path] = None,
    *,
    world: str = "",
) -> Tuple[Dict[str, Any], str, Path, str]:
    """返回原始作业集、作业代码、文件路径和选择来源。

    优先使用显式代码，否则按世界、默认、当前编辑的本地作业集依次选择。
    """
    # 未显式指定目录时，先确保历史布局的数据已迁移到新位置。
    # 放在这里而不是模块导入期：agent 进程可能先于网页端启动。
    if jobs_dir is None:
        try:
            migrate_legacy_jobs()
        except Exception:
            pass

    d = Path(jobs_dir) if jobs_dir else DEFAULT_JOBS_DIR
    if not d.is_dir():
        # ★ 作业集目录是用户数据目录（不在任何发行包里），第一次跑时可能整个
        #   不存在 —— 这里自动补上，让后续报「没有作业集」的可操作错误，
        #   而不是一句「目录不存在」把任务直接打死。
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            raise JobSetError(f"作业集目录不存在且无法创建：{d}")
        # 首次启动时提示任务和编辑器中的作业链入口。
        raise JobSetError(
            f"已创建空的作业集目录 {d}\n"
            "请先选「编辑作业集」启动任务，在编辑器顶部点击「配置作业链」导入或分配作业集。"
        )

    # 文件被外部移走时允许回退，已存在但内容损坏时仍报告原错误。
    code = (code or "").strip()
    source = "指定"
    if not code:
        selection = read_job_selection(d)
        for label, candidate in (("世界", selection["chain"].get(job_world(world))),
                                 ("默认", selection["fallback"]), ("当前", selection["code"])):
            if candidate and (d / f"{candidate}.json").is_file():
                code, source = candidate, label
                break
    if not code:
        raise JobSetError("没有可用作业集，请在编辑器顶部点击「配置作业链」指定默认作业集，或保存当前作业集")

    # 防目录穿越：code 只允许文件名安全字符
    if any(c in code for c in ("/", "\\", "..")):
        raise JobSetError(f"非法作业集代码：{code!r}")

    path = d / f"{code}.json"
    if not path.exists():
        raise JobSetError(f"作业集文件不存在：{path}")

    return _read_json(path), code, path, source


def load_local_job(jobs_dir, code):
    """编辑器直接读取单个作业集，保留未被执行端识别的字段。"""
    if not valid_job_code(code):
        raise ValueError("作业集代码不合法")
    return _load_json(Path(jobs_dir) / f"{code}.json")


def list_local_jobs(jobs_dir, current):
    """按文件名列出摘要。损坏的文件仍保留列表条目，方便用户处理。"""
    jobs = []
    for path in sorted(Path(jobs_dir).iterdir(), key=lambda p: p.name):
        if not path.name.endswith(".json") or path.name.lower() == CURRENT_FILE:
            continue
        code = path.name[:-5]
        entry = {"code": code, "current": code == current}
        try:
            data = _load_json(path)
            entry["name"] = data.get("name", "")
            entry["world"] = job_world(data.get("world"))
            entry["version"] = data.get("version", "")
            entry["tables"] = len(data.get("tables", []) or [])
            tags = data.get("tags")
            entry["tags"] = ([t for t in tags if isinstance(t, str) and t.strip()]
                             if isinstance(tags, (list, tuple)) else [])
        except (OSError, ValueError, AttributeError, TypeError, RecursionError):
            pass
        jobs.append(entry)
    return jobs

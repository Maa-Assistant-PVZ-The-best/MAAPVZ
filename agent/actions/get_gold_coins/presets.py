"""加载随包发布的 AutoPlay 作业。用户作业和连续打关列表不参与内置方案选择。"""

import json
import re
from pathlib import Path

from ..AutoPlay.core.common import AutoPlayError
from ..AutoPlay.parsing.job import load_current_auto_play, normalize_editor_job, normalize_job

BUILTIN_DIR = Path(__file__).resolve().parent / "builtin"
# 街机关没有选卡页，仅由刷取任务的专用开场进入。
_ARCADE_RULES = {"街机神器": {"cards": "none", "board": "none"}}


def _load_builtin(strategy: str) -> dict:
    """按任务中的方案名加载一次。只允许读取内置目录中的同名 JSON。"""
    if not isinstance(strategy, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", strategy):
        raise AutoPlayError("刷取方案名无效")
    path = BUILTIN_DIR / f"{strategy}.json"
    if path.is_symlink() or not path.is_file():
        raise AutoPlayError(f"找不到内置刷取作业：{path.name}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict) or not isinstance(raw.get("farm", {}), dict):
            raise AutoPlayError("作业和 farm 均应为对象")
        farm = raw.get("farm", {})
        entry = farm.get("entry")
        if entry is None:
            return normalize_editor_job(raw)
        if entry == "arcade":
            if type(farm.get("next_wave", False)) is not bool:
                raise AutoPlayError("farm.next_wave 必须是布尔值")
            job = normalize_job(raw, play_rules=_ARCADE_RULES)
        elif entry == "selection_restart":
            job = normalize_job(raw)
        else:
            raise AutoPlayError(f"未知的刷取入口：{entry}")
        job["farm"] = farm
        return job
    except (OSError, ValueError, TypeError, AttributeError, OverflowError, AutoPlayError) as exc:
        raise AutoPlayError(f"读取内置作业 {path.name} 失败：{exc}") from exc


def build_job(strategy: str) -> dict:
    """刷取开关只在独立任务内生效，不修改用户保存的作业或连续打关。"""
    job = load_current_auto_play() if strategy == "current" else _load_builtin(strategy)
    options = job.get("farm", {})
    if options.get("auto_collect"):
        job["battle"]["recognize"]["auto_collect"].update(
            enabled=True, collect_after=options.get("collect_after", []))
    return job

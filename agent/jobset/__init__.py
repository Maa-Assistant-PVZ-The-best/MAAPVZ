# -*- coding: utf-8 -*-
"""无尽挑战重构 —— 作业集运行时。

模块划分：
    storage.py       作业集存储、目录迁移和世界绑定
    engine.py        作业集模型、选表和规则归一化
    decisions.py     换表、阵容核对和补位判断
    level_tracker.py 关卡计数器 + 得分期望状态机（纯逻辑，可离线单测）
    runtime.py       与 MaaFramework 的胶水层（CustomAction 注册）

设计约定见 game_assist_tools/endless_setup/HANDOFF.md。
"""

from .engine import JobSet, JobSetError, load_jobset, pick_table
from .level_tracker import LevelTracker

__all__ = [
    "JobSet",
    "JobSetError",
    "load_jobset",
    "pick_table",
    "LevelTracker",
]

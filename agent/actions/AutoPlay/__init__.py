# -*- coding: utf-8 -*-
"""AutoPlay —— 自动战斗（作业 JSON 驱动）。

四个 custom action：
  AutoPlayManager      —— 管理器/流程控制器（入口）
  AutoPlaySelectLevel  —— 关卡选择器
  AutoPlaySelectCards  —— 卡片选择器（含选卡改阶）
  AutoPlayBattle       —— 局内操作控制器（常规玩法）

agent/main.py 里 import actions 时，本包随之导入并完成注册。
"""

from . import battle, card_select, level_select, manager  # noqa: F401
from .battle import AutoPlayBattle
from .card_select import AutoPlaySelectCards
from .level_select import AutoPlaySelectLevel
from .manager import AutoPlayManager

__all__ = [
    "AutoPlayManager",
    "AutoPlaySelectLevel",
    "AutoPlaySelectCards",
    "AutoPlayBattle",
]

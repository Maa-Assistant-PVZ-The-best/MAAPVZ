# -*- coding: utf-8 -*-
"""AutoPlay —— 自动战斗（作业 JSON 驱动）。

四个 custom action：
  AutoPlayManager      —— 管理器/流程控制器（入口）
  AutoPlaySelectLevel  —— 关卡选择器
  AutoPlaySelectCards  —— 卡片选择器（含选卡改阶）
  AutoPlayBattle       —— 局内操作控制器（含布阵与随机传送带）

agent/main.py 里 import actions 时，本包随之导入并完成注册。
"""

# 模型：GPT-6，思考强度：未知。只读取作业和模板清单时无需 Maa，不触发动作注册。
__all__ = [
    "AutoPlayManager",
    "AutoPlaySelectLevel",
    "AutoPlaySelectCards",
    "AutoPlayBattle",
]


def __getattr__(name):
    if name not in __all__:
        raise AttributeError(name)
    global AutoPlayBattle, AutoPlaySelectCards, AutoPlaySelectLevel, AutoPlayManager
    from .battle import AutoPlayBattle
    from .card_select import AutoPlaySelectCards
    from .level_select import AutoPlaySelectLevel
    from .manager import AutoPlayManager
    return globals()[name]

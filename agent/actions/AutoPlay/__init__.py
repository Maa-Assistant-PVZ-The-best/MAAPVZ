# -*- coding: utf-8 -*-
"""AutoPlay —— 通用自动战斗 custom 集合。

实际实现按职责放在 core / parsing / selection / battle / tools 子包；
导入本包本身不加载 Maa，离线校验可以只导入作业解析模块。
正式注册由 ``registration`` 模块或导入 ``actions`` 时触发。
"""

# 保持旧公开导入，同时避免仅读取作业模型时初始化 Maa。
__all__ = [
    "AutoPlayManager",
    "AutoPlaySelectLevel",
    "AutoPlaySelectCards",
    "AutoPlayBattle",
]


def __getattr__(name):
    if name not in __all__:
        raise AttributeError(name)
    if name == "AutoPlayBattle":
        from .battle.battle import AutoPlayBattle
        value = AutoPlayBattle
    elif name == "AutoPlaySelectCards":
        from .selection.card_select import AutoPlaySelectCards
        value = AutoPlaySelectCards
    elif name == "AutoPlaySelectLevel":
        from .selection.level_select import AutoPlaySelectLevel
        value = AutoPlaySelectLevel
    else:
        from .manager import AutoPlayManager
        value = AutoPlayManager
    globals()[name] = value
    return value

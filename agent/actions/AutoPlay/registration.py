# -*- coding: utf-8 -*-
"""导入时向 MAA AgentServer 注册 AutoPlay 与植物截图 custom action。"""

from . import manager as _manager  # noqa: F401
from .battle import battle as _battle  # noqa: F401
from .selection import card_select as _card_select  # noqa: F401
from .selection import level_select as _level_select  # noqa: F401
from .tools import plant_card_tool as _plant_card_tool  # noqa: F401


__all__ = []

"""兼容入口：植物卡片提取核心已迁入 actions.AutoPlay.tools.plant_card_core。"""
try:
    from agent.actions.AutoPlay.tools import plant_card_core as _impl
except ImportError:
    from actions.AutoPlay.tools import plant_card_core as _impl

globals().update({k: v for k, v in vars(_impl).items() if not k.startswith("__") and k != "_impl"})


def __getattr__(name):
    return getattr(_impl, name)

"""兼容入口：作业模型位于 parsing.job；保留包根位置供未改编辑器定位示例目录。"""
from .parsing import job as _impl
from .recall_series import RECALL_DAYS, RECALL_WORLD

globals().update({k: v for k, v in vars(_impl).items() if not k.startswith("__") and k != "_impl"})

EVENT_MAPS = {RECALL_WORLD: {RECALL_WORLD: RECALL_DAYS}}
EVENT_BATTLES = {}
MEMORY_PLANT_LIMIT = 25


def _event_level(level):
    raise AutoPlayError("旧版仅定位作业缺少战斗步骤，请在编辑器中选择入口后新建作业")


def __getattr__(name):
    return getattr(_impl, name)

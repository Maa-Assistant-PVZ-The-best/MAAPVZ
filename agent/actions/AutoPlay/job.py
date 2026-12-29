"""兼容入口：作业模型位于 parsing.job；保留包根位置供未改编辑器定位示例目录。"""
from .parsing import job as _impl

globals().update({k: v for k, v in vars(_impl).items() if not k.startswith("__") and k != "_impl"})

EVENT_MAPS = {}
EVENT_BATTLES = {}
MEMORY_PLANT_LIMIT = 25


def _event_level(level):
    raise AutoPlayError("当前仅支持世界地图通用打关，活动专用关卡尚未接入")


def __getattr__(name):
    return getattr(_impl, name)

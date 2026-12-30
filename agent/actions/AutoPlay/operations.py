"""兼容入口：通用动作桥接位于 battle.operations。"""
from .battle import operations as _impl

globals().update({k: v for k, v in vars(_impl).items() if not k.startswith("__") and k != "_impl"})


def __getattr__(name):
    return getattr(_impl, name)

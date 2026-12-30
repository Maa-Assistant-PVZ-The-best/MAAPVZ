"""兼容入口：文本步骤读写位于 parsing.text_steps。"""
from .parsing import text_steps as _impl

globals().update({k: v for k, v in vars(_impl).items() if not k.startswith("__") and k != "_impl"})


def __getattr__(name):
    return getattr(_impl, name)

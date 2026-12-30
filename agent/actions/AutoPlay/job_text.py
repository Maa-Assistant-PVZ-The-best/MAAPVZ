"""兼容入口：文本作业读写位于 parsing.job_text。"""
from .parsing import job_text as _impl

globals().update({k: v for k, v in vars(_impl).items() if not k.startswith("__") and k != "_impl"})


def __getattr__(name):
    return getattr(_impl, name)

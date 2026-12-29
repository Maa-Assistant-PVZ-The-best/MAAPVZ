# 模型：GPT-6，思考强度：未知
"""宿主以 actions 启动并注册动作。编辑器只导入 agent.actions 下的作业数据。"""

__all__ = [
    'BatchSwipe',
    'RunAndBack',
    'AutoPlayManager',
    'AutoPlaySelectLevel',
    'AutoPlaySelectCards',
    'AutoPlayBattle',
]


def _load_actions():
    global BatchSwipe, RunAndBack, AutoPlayBattle, AutoPlayManager, AutoPlaySelectCards, AutoPlaySelectLevel
    from .batch_swipe import BatchSwipe
    from .run_and_back import RunAndBack
    from .AutoPlay import registration as _auto_play_registration
    from .AutoPlay import AutoPlayBattle, AutoPlayManager, AutoPlaySelectCards, AutoPlaySelectLevel


def __getattr__(name):
    if name not in __all__:
        raise AttributeError(name)
    _load_actions()
    return globals()[name]


if __name__ == "actions":
    _load_actions()

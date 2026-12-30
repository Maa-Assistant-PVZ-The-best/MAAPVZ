"""宿主以 actions 启动并注册动作。编辑器只导入 agent.actions 下的作业数据。"""

__all__ = [
    'BatchSwipe',
    'RunAndBack',
    'AutoPlayManager',
    'AutoPlaySelectLevel',
    'AutoPlayBattle',
    'FarmWinsAndCoins',
]


def _load_actions():
    global BatchSwipe, RunAndBack, AutoPlayBattle, AutoPlayManager, AutoPlaySelectLevel
    global FarmWinsAndCoins
    from .batch_swipe import BatchSwipe
    from .run_and_back import RunAndBack
    from .AutoPlay import registration as _auto_play_registration
    from .AutoPlay import AutoPlayBattle, AutoPlayManager, AutoPlaySelectLevel
    from .get_gold_coins.manager import FarmWinsAndCoins


def __getattr__(name):
    if name not in __all__:
        raise AttributeError(name)
    _load_actions()
    return globals()[name]


if __name__ == "actions":
    _load_actions()

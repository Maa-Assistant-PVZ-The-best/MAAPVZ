"""功夫 13 的开场动作。街机只用于本关，不改变普通作业的神器设置。"""

from ..AutoPlay.battle import modes
from ..AutoPlay.core.common import (AutoPlayError, box_center, check_stop, click,
                                   controller_of, match, mean_brightness, wait_until)
from ..AutoPlay.selection.level_select import ensure_world_map, open_level


def validate(job):
    """进地图前核对街机专属参数，避免在错误位置连点。"""
    point = job["farm"].get("activation_point")
    taps = job["farm"].get("taps")
    if (not isinstance(point, list) or len(point) != 2
            or not all(type(v) is int and 0 <= v < limit for v, limit in zip(point, (1280, 720)))):
        raise AutoPlayError("街机的 activation_point 必须是画面内的 [x, y]")
    if type(taps) is not int or not 1 <= taps <= 999:
        raise AutoPlayError("街机连点次数 taps 必须为 1 至 999 的整数")
    if any(step["op"] in ("deploy", "bean", "shovel", "restart")
           for step in job["battle"]["steps"]):
        raise AutoPlayError("街机开场不支持卡槽、铲除或中途重开")


def equip_arcade(context, job):
    """显式勾选时只在首局进关前装备一次，沿用原任务的地图子流程。"""
    check_stop(context)
    ensure_world_map(context, controller_of(context), job["level"]["world"], job["battle"]["recognize"])
    check_stop(context)
    detail = context.run_task("导航_功夫13_切换神器")
    if not detail or not detail.status.succeeded:
        raise AutoPlayError("未完成街机神器装备，请检查是否拥有并已解锁")


def enter(context, job):
    """该关直接进场，核对局内街机图标后才允许连点。"""
    open_level(context, job, allow_single_mode=True)
    ctl = controller_of(context)

    def activate(img):
        modes.reject_purchase(context, img)
        if modes.dismiss_objective(context, img):
            return False
        if not match(context, img, "general/加速.png", roi=(1144, 8, 62, 64), threshold=.8):
            return False
        hit = match(context, img, "get_gold_coins/局内_街机神器.png",
                    roi=(666, 602, 168, 114), threshold=.8)
        # 加速和街机图标在暂停菜单下仍能命中。只在街机亮起后复核一次重开按钮。
        if not hit or mean_brightness(img, hit["box"]) < 115:
            return False
        if modes.recognized_button(context, img, "通用_重开"):
            return False
        check_stop(context)
        click(ctl, *box_center(hit["box"]), wait_ms=0)
        return True

    if not wait_until(context, activate, 20000, desc="功夫 13 街机神器"):
        raise AutoPlayError("未确认功夫 13 的街机神器，请先装备九级或以上街机神器")
    for _ in range(job["farm"]["taps"]):
        check_stop(context)
        click(ctl, *job["farm"]["activation_point"], wait_ms=0)

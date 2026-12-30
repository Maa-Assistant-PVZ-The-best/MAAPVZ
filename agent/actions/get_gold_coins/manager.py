"""独立的刷胜场与金币任务。普通作业结算后计胜场，功夫 18 重开后计轮数。"""

from dataclasses import dataclass
from functools import partial
from typing import Any, Callable, Optional

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

from ..AutoPlay import manager as autoplay
from ..AutoPlay.battle import battle
from ..AutoPlay.core.common import (AutoPlayError, box_center, check_stop, click,
                                   controller_of, log, log_exc, match, mean_brightness, notify)
from ..AutoPlay.parsing.job import parse_action_param
from ..rounds import read_rounds
from . import kungfu13, kungfu18
from .presets import build_job


def _next_wave(context, img):
    """沿用两关的下一波模板，只在等待结算期间点击可见按钮。"""
    hit = match(context, img, "get_gold_coins/下一波.png", roi=(1168, 167, 112, 93), threshold=.8)
    # 暂停遮罩下匹配分仍接近 1，按钮均亮度由约 129 降至 63。轮询只测命中区域。
    if hit and mean_brightness(img, hit["box"]) >= 95:
        check_stop(context)
        click(controller_of(context), *box_center(hit["box"]), wait_ms=0)


@dataclass(frozen=True)
class FarmPlan:
    name: str
    run_round: Callable[[Any, str], None]
    unit: str = "局"
    finish: Optional[Callable[[Any], None]] = None


def _prepare_plan(context, strategy, equip_arcade):
    """只在启动时读取一次作业。单轮处理负责核验结束条件，异常时不计数。"""
    job = build_job(strategy)
    options = job.get("farm", {})
    entry = options.get("entry", "standard")
    if entry == "selection_restart":
        formation = kungfu18.prepare_formation(job)
        kungfu18.prepare_entry(context, job)
        run = partial(kungfu18.run_round, job=job, formation=formation)
        return FarmPlan(job["name"], run, "轮")
    wave = _next_wave if options.get("next_wave") else None
    if entry != "arcade":
        run = partial(autoplay.run_round, job=job, on_wait_frame=wave)
        return FarmPlan(job["name"], run, finish=partial(autoplay.finish_job, job=job))

    kungfu13.validate(job)
    if equip_arcade:
        kungfu13.equip_arcade(context, job)

    def play(ctx, progress):
        kungfu13.enter(ctx, job)
        result = battle.run_battle(ctx, job, [], on_wait_frame=wave)
        check_stop(ctx)
        autoplay.require_win(result)

    return FarmPlan(job["name"], play)


def run_farm(context, strategy, *, rounds=1, equip_arcade=False) -> int:
    """只累计已通过结算或重开校验的轮次。"""
    check_stop(context)
    if type(rounds) is not int or rounds < 1:
        raise AutoPlayError("刷取次数必须是正整数")
    plan = _prepare_plan(context, strategy, equip_arcade)
    completed = 0
    try:
        while completed < rounds:
            check_stop(context)
            progress = f"{plan.name} · 第 {completed + 1}/{rounds} {plan.unit}"
            notify(context, progress)
            check_stop(context)
            plan.run_round(context, progress)
            completed += 1
            log(f"{plan.name}已完成 {completed} {plan.unit}")
        if plan.finish is not None:
            plan.finish(context)
        notify(context, f"{plan.name} · 已完成 {completed} {plan.unit}")
        return completed
    except AutoPlayError as exc:
        raise AutoPlayError(f"已完成 {completed} {plan.unit}，{exc}") from exc
    except Exception as exc:
        log_exc("FarmWinsAndCoins", exc)
        raise AutoPlayError(f"已完成 {completed} {plan.unit}，运行异常，请查看日志。") from exc


@AgentServer.custom_action("FarmWinsAndCoins")
class FarmWinsAndCoins(CustomAction):
    def run(self, context, argv):
        try:
            check_stop(context)
            param = parse_action_param(argv.custom_action_param)
            rounds = read_rounds(context, argv.node_name)
            run_farm(context, param.get("strategy"), rounds=rounds,
                     equip_arcade=param.get("equip_arcade") is True)
            return True
        except (AutoPlayError, ValueError) as exc:
            log(f"刷胜场/金币已停止：{exc}")
            notify(context, f"刷胜场/金币已停止 · {exc}")
        except Exception as exc:
            log_exc("FarmWinsAndCoins", exc)
            notify(context, "刷胜场/金币异常停止，请查看日志。")
        return False

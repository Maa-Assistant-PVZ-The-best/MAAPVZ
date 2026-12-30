# -*- coding: utf-8 -*-
"""自动战斗管理器 = 流程控制器。

正式入口读取作业目录中的当前作业或连续打关列表，调试入口也支持路径或内联对象。
每局按作业选关、选卡并执行局内步骤。回忆之旅连续运行时保留活动地图。

调试选卡时从当前选卡页执行正式流程中的选卡阶段。选关和局内战斗仍可单独调试。
"""

from __future__ import annotations

import re
from typing import Any, Dict

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

from .battle.battle import run_battle
from .selection.card_select import select_cards
from .core.common import AutoPlayError, check_stop, log, log_exc, notify
from .parsing.job import job_from_param, load_auto_play_chain, parse_action_param, preflight_card_selection
from .recall_series import RECALL_WORLD, load_recall_series
from .selection.level_select import select_level


def run_auto_play(context: Any, job: Dict[str, Any], *, on_wait_frame=None) -> str:
    log("=" * 60)
    log(f"自动战斗开始：{job['name']}")
    lv = job["level"]
    # 没有战斗配置的旧作业不能进入选关。
    if not lv.get("gameplay") or not job.get("battle"):
        raise AutoPlayError("请先在编辑器中选择玩法、编排战斗步骤并保存")
    log(f"关卡：{lv['world']} 第{lv['level']}关 {lv['mode']} / {lv['gameplay']}")
    if job.get("card_script"):
        log(f"选卡脚本：{len(job['card_script'])} 字（{job.get('card_script_path') or '内联'}）")
    else:
        log(f"选卡：{[(c['plant'], c['tier']) for c in job['cards']]}")
    if job["battle"].get("script"):
        src = job["battle"].get("script_path") or "内联"
        log(f"脚本：{len(job['battle']['script'])} 字（{src}）")
    else:
        log(f"步骤：{len(job['battle']['steps'])} 步")
    log("=" * 60)

    # 每局重新选关、选卡，阶段切换时也响应停止。
    preflight_card_selection(job)
    check_stop(context)
    select_level(context, job)
    check_stop(context)
    selected = select_cards(context, job)
    check_stop(context)
    result = run_battle(context, job, selected, on_wait_frame=on_wait_frame)
    log(f"自动战斗结束：{result}")
    return result


def require_win(result: str) -> None:
    """只有胜利并完成对应场景的结算校验才能计数。"""
    if result != "win":
        reason = {"lose": "挑战失败，已返回主界面", "timeout": "等待结算超时"}
        raise AutoPlayError(reason.get(result, "未确认结算结果"))


def _load_plan(param, argv):
    if "recall_series" in param:
        if param.get("auto_play_chain") is True:
            raise AutoPlayError("回忆之旅全关与自选连续打关不能同时启用")
        return load_recall_series(param["recall_series"])
    if param.get("auto_play_chain") is True:
        return load_auto_play_chain()
    value = str(param.get("repeat_count", 1)).strip()
    if not re.fullmatch(r"[1-9][0-9]?", value):
        raise AutoPlayError("打关次数必须是 1 至 99 之间的整数")
    return [(job_from_param(argv), int(value))]


def run_round(context, progress, *, job, on_wait_frame=None):
    """确认战败后重打同一天。程序等待超时、锁关或识别异常直接停止。"""
    retries = 0
    while True:
        check_stop(context)
        result = run_auto_play(context, job, on_wait_frame=on_wait_frame)
        check_stop(context)
        if job["level"]["world"] != RECALL_WORLD or result != "lose":
            require_win(result)
            return
        retries += 1
        message = f"挑战失败，第 {retries} 次重开 · {progress}"
        log(message)
        notify(context, message)


def finish_job(context, *, job, next_job=None):
    """最后一局或切回世界地图时退出活动，连续挑战回忆关卡时保留活动地图。"""
    if job["level"]["world"] != RECALL_WORLD or (next_job and next_job["level"]["world"] == RECALL_WORLD):
        return
    from .selection.memory import leave_memory

    check_stop(context)
    leave_memory(context)


@AgentServer.custom_action("AutoPlayManager")
class AutoPlayManager(CustomAction):
    """正式参数 {"current_auto_play": true, "repeat_count": 1}，调试时可通过 job 传路径或对象。"""

    def run(self, context, argv):
        progress = ""
        try:
            check_stop(context)
            param = parse_action_param(getattr(argv, "custom_action_param", None))
            chain = param.get("auto_play_chain") is True or "recall_series" in param
            if "debug_stage" in param:
                if param["debug_stage"] != "select_cards" or chain:
                    raise AutoPlayError("阶段调试仅支持单份作业的选卡")
                select_cards(context, job_from_param(argv))
                return True
            # 启动时整链预检，运行中修改只影响下次。
            plan = _load_plan(param, argv)
            total = sum(count for _, count in plan)
            completed = 0
            for pos, (job, count) in enumerate(plan, 1):
                level = job["level"]
                unit = "天" if level["world"] == RECALL_WORLD else "关"
                stage = f"{level['world']} · {level['mode']}第{level['level']}{unit}"
                name = job["name"]
                if stage.replace(" ", "") not in name.replace(" ", ""):
                    name = f"{stage} · {name}"
                prefix = f"连续打关 {pos}/{len(plan)} · " if chain else ""
                for _index in range(count):
                    progress = prefix + f"第 {completed + 1}/{total} 局"
                    label = f"{progress} · {name}"
                    check_stop(context)
                    notify(context, label)
                    run_round(context, label, job=job)
                    completed += 1
                finish_job(context, job=job, next_job=plan[pos][0] if pos < len(plan) else None)
            notify(context, f"已完成 {completed} 局，已返回主界面。")
            return True
        except AutoPlayError as e:
            reason = f"{progress} · {e}" if progress else str(e)
            log(f"❌ 自动战斗失败：{reason}")
            notify(context, f"自动打关已停止 · {reason}")
            return False
        except Exception as e:
            log_exc("AutoPlayManager", e)
            return False

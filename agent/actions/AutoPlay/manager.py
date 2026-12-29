# -*- coding: utf-8 -*-
# 模型：GPT-6，思考强度：未知
"""自动战斗管理器 = 流程控制器。

正式入口读取编辑器保存的当前作业或作业链，调试入口也支持路径或内联对象。
每局按作业选关、开战、选卡并执行局内步骤。确认胜利并返回主界面后继续下一局。

另外三个 custom action（AutoPlaySelectLevel / AutoPlaySelectCards / AutoPlayBattle）
也各自注册，方便从任意界面单独调试某一段。
"""

from __future__ import annotations

import re
from typing import Any, Dict

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

from .battle import run_battle
from .card_select import select_cards
# 模型：GPT-6，思考强度：未知。局内和整局共用作业提示。
from .common import AutoPlayError, _notify, check_stop, log, log_exc
from .job import _parse_param, job_from_param, preflight_card_selection
from .level_select import select_level


# 模型：GPT-6，思考强度：未知。整批作业只在首局选关前更换神器。
def run_auto_play(context: Any, job: Dict[str, Any], *, first: bool = True) -> str:
    log("=" * 60)
    log(f"自动战斗开始：{job['name']}")
    lv = job["level"]
    # 模型：GPT-6，思考强度：未知。没有战斗配置的旧作业不能进入选关或更换神器。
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

    # 模型：GPT-6，思考强度：未知。每局重新选关、选卡，阶段切换时也响应停止。
    preflight_card_selection(job)
    check_stop(context)
    if first and job.get("artifact"):
        from .artifact import equip_artifact
        # 模型：GPT-6，思考强度：未知。两种活动均从主界面的竞技菜单进入，切换神器无需跳转星系。
        if lv.get("scene") in ("回忆之旅", "时空秘境"):
            equip_artifact(context, job["artifact"], from_home=True)
        else:
            from .common import controller_of
            from .level_select import ensure_world_map
            ensure_world_map(context, controller_of(context), lv["world"], job["battle"]["recognize"])
            check_stop(context)
            equip_artifact(context, job["artifact"])
        check_stop(context)
    select_level(context, job)
    check_stop(context)
    selected = select_cards(context, job)
    check_stop(context)
    result = run_battle(context, job, selected)
    log(f"自动战斗结束：{result}")
    return result


@AgentServer.custom_action("AutoPlayManager")
class AutoPlayManager(CustomAction):
    """正式参数 {"current_auto_play": true, "repeat_count": 1}，调试时可通过 job 传路径或对象。"""

    def run(self, context, argv):
        try:
            # 模型：GPT-6，思考强度：未知。刷金和作业链只由任务参数触发，均不依赖「当前作业」。
            check_stop(context)
            param = _parse_param(getattr(argv, "custom_action_param", None))
            if param.get("kungfu18_gold") is True:
                from .gold import run_gold
                return run_gold(context, param.get("rounds", 1))
            chain = param.get("auto_play_chain") is True
            if chain:
                from .job import load_auto_play_chain
                plan = load_auto_play_chain()
            else:
                job = job_from_param(argv)
                value = str(param.get("repeat_count", 1)).strip()
                if not re.fullmatch(r"[1-9][0-9]?", value):
                    raise AutoPlayError("打关次数必须是 1 至 99 之间的整数")
                plan = [(job, int(value))]

            # 模型：GPT-6，思考强度：未知。启动时整链预检，运行中修改只影响下次。每项首局按需换神器。
            total = sum(count for _, count in plan)
            completed = 0
            for pos, (job, count) in enumerate(plan, 1):
                level = job["level"]
                unit = "天" if level.get("scene") else "关"
                prefix = f"作业 {pos}/{len(plan)} · " if chain else ""
                for index in range(count):
                    check_stop(context)
                    progress = prefix + f"第 {completed + 1}/{total} 局"
                    _notify(context, f"{progress} · {level['world']} · {level['mode']}第{level['level']}{unit}"
                                     f" · {job['name']}")
                    result = run_auto_play(context, job, first=index == 0)
                    check_stop(context)
                    if result != "win":
                        reason = {"lose": "挑战失败，已返回主界面", "timeout": "等待结算超时"}.get(result, "未确认结算结果")
                        _notify(context, f"{progress} · {reason}，已停止。")
                        return False
                    completed += 1
            _notify(context, f"已完成 {completed} 局，已返回主界面。")
            return True
        except AutoPlayError as e:
            log(f"❌ 自动战斗失败：{e}")
            _notify(context, f"自动打关已停止 · {e}")
            return False
        except Exception as e:
            log_exc("AutoPlayManager", e)
            return False

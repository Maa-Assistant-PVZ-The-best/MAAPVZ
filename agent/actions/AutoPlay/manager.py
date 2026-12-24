# -*- coding: utf-8 -*-
"""自动战斗管理器 = 流程控制器。

一个 pipeline 节点（AutoPlay_调试）调用本 custom action，它：
  1. 解析作业 JSON（路径参数传入，也可以直接给内联对象）；
  2. 关卡选择器：跳到作业记录的 星系/关卡/模式/玩法；
  3. 卡片选择器：按作业选卡并设置阶数；
  4. 局内控制器：按作业执行部署/铲除/能量豆/点击/滑动/等待；
  5. 等一局结果后结束（用户 2026-12-17 定的最小闭环，暂不循环/不切下一关）。

另外三个 custom action（AutoPlaySelectLevel / AutoPlaySelectCards / AutoPlayBattle）
也各自注册，方便从任意界面单独调试某一段。
"""

from __future__ import annotations

import json
from typing import Any, Dict

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

from .battle import run_battle
from .card_select import preflight_card_selection, select_cards
from .common import AutoPlayError, log, log_exc
from .job import job_from_param
from .level_select import select_level


def run_auto_play(context: Any, job: Dict[str, Any]) -> str:
    log("=" * 60)
    log(f"自动战斗开始：{job['name']}")
    lv = job["level"]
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

    preflight_card_selection(job)
    select_level(context, job)
    selected = select_cards(context, job)
    result = run_battle(context, job, selected)
    log(f"自动战斗结束：{result}")
    return result


@AgentServer.custom_action("AutoPlayManager")
class AutoPlayManager(CustomAction):
    """入口：参数 {"job": "<作业.json>"}（或 {"job": {内联作业}}）。"""

    def run(self, context, argv):
        try:
            job = job_from_param(argv)
            result = run_auto_play(context, job)
            return result == "win"
        except AutoPlayError as e:
            log(f"❌ 自动战斗失败：{e}")
            return False
        except Exception as e:
            log_exc("AutoPlayManager", e)
            return False

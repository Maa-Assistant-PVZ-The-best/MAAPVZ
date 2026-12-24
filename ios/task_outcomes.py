"""Unified business task outcome evaluation (prevents false-positive exit-0)."""
from __future__ import annotations

import json
import re

import numpy as np
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

RULES_PATH = Path(__file__).resolve().parent / "profiles" / "task_outcomes.json"


class TaskOutcome:
    PASS = "PASS"
    ALREADY_DONE = "ALREADY-DONE"
    SKIPPED = "SKIPPED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    UNSUPPORTED = "UNSUPPORTED"
    UNCONFIRMED = "UNCONFIRMED"


def load_outcome_rules(path: Optional[Path] = None) -> Dict[str, Any]:
    target = path or RULES_PATH
    if not target.is_file():
        return {}
    return json.loads(target.read_text(encoding="utf-8")).get("tasks", {})


def sign_calendar_checked(frame):
    """Read the highlighted reward only. Calibrated on the saved 720p iPhone calendar."""
    if frame is None or frame.ndim != 3 or frame.shape[2] != 3:
        return False
    b, g, r = frame.transpose(2, 0, 1)
    green = (g > 215) & (b < 100) & (r < 95)
    edges = np.flatnonzero(np.diff(np.r_[False, green.sum(axis=0) > 85, False]))
    rails = [int((a + b) // 2) for a, b in edges.reshape(-1, 2) if 6 <= b - a <= 16]
    for left in rails:
        for right in rails:
            if not 175 <= right - left <= 185:
                continue
            ys = np.flatnonzero(green[:, left] & green[:, right])
            if len(ys) < 95:
                continue
            x, y = (left + right) // 2, int(np.median(ys))
            if y < 70 or y + 70 >= green.shape[0]:
                continue
            # Both arms and the lower vertex of the check, with clear space above it.
            if (all(green[y + dy - 3:y + dy + 4, x + dx - 3:x + dx + 4].mean() > .65
                    for dx, dy in ((-19, 21), (-5, 32), (19, 9)))
                    and green[y - 10:y + 8, x - 10:x + 5].mean() < .15):
                return True
    return False


def evaluate_task_outcome(
    task_name: str,
    entry: str,
    *,
    framework_ok: bool,
    executed_nodes: Iterable[str],
    reco_hits: Iterable[str] = (),
    agent_log: str = "",
    error_reason: Optional[str] = None,
    unadapted_blocked_count: int = 0,
    rules: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    rules_map = rules if rules is not None else load_outcome_rules()
    rule = rules_map.get(task_name, {})
    nodes = list(executed_nodes)
    hits = list(reco_hits)
    combined = set(nodes) | set(hits)
    returned_home = bool(nodes and nodes[-1] == "定位_在主界面")

    if unadapted_blocked_count > 0 or (error_reason and "[SafetyGate]" in error_reason):
        return {
            "task": task_name,
            "entry": entry,
            "framework_status": "ERROR",
            "business_status": TaskOutcome.FAILED,
            "completion_rule": "safety_gate_block",
            "evidence": [],
            "reason": error_reason or "SafetyGate 阻断未适配节点",
            "returned_home": returned_home,
        }

    if task_name == "刷胜场/金币(beta)":
        # Only an executed terminal counts. A sub-recognition can be positive
        # while the rest of the composite (or a different branch) is rejected.
        for terminal, status, rule_id, reason in (
            ("iOS_功夫13_失败", TaskOutcome.FAILED, "kungfu_defeat",
             "功夫13出现返回地图与再试一次，本局不计胜场"),
            ("iOS_功夫13_拦截消耗提示", TaskOutcome.BLOCKED, "kungfu_spend_guard",
             "功夫13检测到消耗或解锁提示，未确认、未计胜场"),
        ):
            if terminal in nodes:
                return dict(task=task_name, entry=entry, framework_status="OK" if framework_ok else "ERROR",
                            business_status=status, completion_rule=rule_id, evidence=[terminal],
                            reason=reason, returned_home=returned_home)

    if task_name == "创意庭院":
        share_reward = "创意庭院_分享_奖励_确定"
        share_close_failure = "iOS_分享收尾未确认"
        if share_close_failure in combined:
            confirmed = share_reward in nodes
            return dict(task=task_name, entry=entry, framework_status="OK" if framework_ok else "ERROR",
                        business_status=TaskOutcome.PARTIAL if confirmed else TaskOutcome.BLOCKED,
                        completion_rule="yard_share_preview_unverified",
                        evidence=[n for n in (share_reward, share_close_failure) if n in combined],
                        reason=("已点击奖励确认，未核实返回庭院；未继续删除关卡" if confirmed else
                                "奖励确认没有执行成功；未继续删除关卡"), returned_home=returned_home)
        for failure, reason in (
            ("iOS_分享明确取消", "手机提示分享取消或失败，未继续领取或删除关卡"),
            ("iOS_分享未确认", "未在游戏内确认分享奖励；未获确认前不领取、不删除关卡"),
        ):
            if failure in combined:
                return dict(task=task_name, entry=entry, framework_status="OK" if framework_ok else "ERROR",
                            business_status=TaskOutcome.BLOCKED, completion_rule="yard_share_incomplete",
                            evidence=[failure], reason=reason, returned_home=returned_home)

    if "iOS_人工确认未完成" in combined:
        title = "创意庭院_选择砸罐子_输入名字"
        waiting = nodes[-1] if nodes else entry
        reason = ("关卡命名超时，请在 iPhone 输入配置的名称并收起键盘"
                  if waiting == title else f"iPhone 人工确认未完成，最后节点 {waiting}")
        if task_name == "创意庭院" and any(n in nodes for n in (
                "创意庭院_分享_渠道_抖音", "创意庭院_分享_渠道_QQ")):
            reason = "已打开系统分享，未在游戏内确认分享奖励；未继续领取或删除关卡"
        return dict(task=task_name, entry=entry, framework_status="OK" if framework_ok else "ERROR",
                    business_status=TaskOutcome.BLOCKED, completion_rule="manual_confirmation_timeout",
                    evidence=[waiting, "iOS_人工确认未完成"], reason=reason, returned_home=returned_home)

    if task_name == "创意庭院" and framework_ok and ({"创意庭院_分享_渠道_QQ", "创意庭院_分享_渠道_抖音"} & combined) and share_reward not in nodes:
        return dict(task=task_name, entry=entry, framework_status="OK",
                    business_status=TaskOutcome.BLOCKED, completion_rule="yard_share_stopped_before_reward",
                    evidence=nodes[-3:], reason="分享已结束或被停止，未确认游戏内奖励；不判为分享成功",
                    returned_home=returned_home)

    if task_name == "签到" and framework_ok and "执行签到" in nodes and "iOS_签到_当日已勾选" not in hits:
        return dict(task=task_name, entry=entry, framework_status="OK",
                    business_status=TaskOutcome.UNCONFIRMED if returned_home else TaskOutcome.PARTIAL,
                    completion_rule="calendar_unverified", evidence=nodes[-5:],
                    reason="已打开签到，未确认当前奖励格打勾", returned_home=returned_home)

    if rule.get("unsupported"):
        return {
            "task": task_name,
            "entry": entry,
            "framework_status": "OK" if framework_ok else "ERROR",
            "business_status": TaskOutcome.UNSUPPORTED,
            "completion_rule": "unsupported",
            "evidence": [],
            "reason": "当前版本尚未支持此任务",
            "returned_home": returned_home,
        }

    if error_reason and "存档" in error_reason:
        return {
            "task": task_name,
            "entry": entry,
            "framework_status": "ERROR",
            "business_status": TaskOutcome.BLOCKED,
            "completion_rule": "save_conflict_guard",
            "evidence": [],
            "reason": error_reason,
            "returned_home": returned_home,
        }

    # Editor mode does not play a level. A successful stock desktop action
    # establishes that the editor service is ready, not that a browser rendered.
    editor = "无尽挑战_编辑作业集"
    if entry == "无尽挑战_前置检查_ref" and framework_ok and editor in nodes:
        return dict(task=task_name, entry=entry, framework_status="OK",
                    business_status=TaskOutcome.PASS, completion_rule="endless_editor",
                    evidence=[editor], reason="原版作业集编辑器入口已执行", returned_home=False)
    if entry == "cleanup_maafw_bak_logs" and framework_ok and entry in nodes:
        return dict(task=task_name, entry=entry, framework_status="OK",
                    business_status=TaskOutcome.PASS, completion_rule="desktop_log_cleanup",
                    evidence=[entry], reason="原版日志清理命令已执行", returned_home=False)

    # Endless special evaluation (levels cleared vs completed round)
    if task_name == "无尽挑战(beta)":
        clears = sum(1 for n in nodes if n.startswith("无尽局内_过关_"))
        if any(n in nodes for n in rule.get("pass_any", [])) and framework_ok:
            return {
                "task": task_name,
                "entry": entry,
                "framework_status": "OK",
                "business_status": TaskOutcome.PASS,
                "completion_rule": "endless_round_complete",
                "evidence": [n for n in rule.get("pass_any", []) if n in combined],
                "reason": "",
                "returned_home": returned_home,
            }
        # A single-level run may deliberately stop on the victory page,
        # before the normal post-dismissal counter runs. Never credit a
        # stale victory from a previous battle or a stand-alone OCR probe.
        battle = {"无尽挑战_进入到局内", "无尽挑战_进入到局内_boss"}
        title, advance = "无尽局内_恭喜过关", "无尽局内_继续挑战"
        last_entry = max((i for i, name in enumerate(hits) if name in battle), default=-1)
        if (not clears and framework_ok and not error_reason and last_entry >= 0
                and hits[last_entry] in nodes and nodes[-1] == advance
                and title in hits[last_entry+1:-1] and hits[-1] == advance):
            return dict(task=task_name, entry=entry, framework_status="OK",
                        business_status=TaskOutcome.PARTIAL,
                        completion_rule="endless_victory_before_advance",
                        evidence=[hits[last_entry], title, advance],
                        reason="已识别单关胜利，未确认下一关或整轮完成", returned_home=False)
        if clears > 0:
            return {
                "task": task_name,
                "entry": entry,
                "framework_status": "OK" if framework_ok else "ERROR",
                "business_status": TaskOutcome.PARTIAL,
                "completion_rule": "endless_partial_clears",
                "evidence": [f"levels_cleared={clears}"],
                "reason": error_reason or "未完成整轮即结束",
                "returned_home": returned_home,
            }
        return {
            "task": task_name,
            "entry": entry,
            "framework_status": "OK" if framework_ok else "ERROR",
            "business_status": TaskOutcome.FAILED,
            "completion_rule": "endless_no_clears",
            "evidence": [],
            "reason": error_reason or "未完成任何无尽关卡",
            "returned_home": returned_home,
        }

    # Anti-false-positive check: 免广告卡 fall-through to Home without entering any sub-flow
    if rule.get("require_non_home_entry"):
        non_home_nodes = [
            n
            for n in nodes
            if n not in ("有免广告卡_前置检查", "定位_在主界面", "定位_不在主界面", "定位_主界面_非主界面元素")
        ]
        if not non_home_nodes:
            return {
                "task": task_name,
                "entry": entry,
                "framework_status": "OK" if framework_ok else "ERROR",
                "business_status": TaskOutcome.FAILED,
                "completion_rule": "anti_false_positive_home_fallthrough",
                "evidence": nodes,
                "reason": "假阳性退出：未进入任何免广告卡子流程即跌落回主界面",
                "returned_home": returned_home,
            }

    # Anti-false-positive check: 碎片挑战 hitting 碎片挑战_已完成 without battle or exhausted/closed confirmation
    false_done = rule.get("false_done_node")
    if false_done and false_done in combined:
        pass_ev = [n for n in rule.get("pass_any", []) if n in combined]
        exh_ev = [n for n in rule.get("exhausted_any", []) if n in combined]
        if not pass_ev and not exh_ev:
            return {
                "task": task_name,
                "entry": entry,
                "framework_status": "OK" if framework_ok else "ERROR",
                "business_status": TaskOutcome.FAILED,
                "completion_rule": "anti_false_positive_fragment_done",
                "evidence": [false_done],
                "reason": "假阳性退出：未完成对战且未确认次数用完/尚未开放即命中碎片挑战_已完成",
                "returned_home": returned_home,
            }

    if not framework_ok:
        return {
            "task": task_name,
            "entry": entry,
            "framework_status": "ERROR",
            "business_status": TaskOutcome.FAILED,
            "completion_rule": "framework_error",
            "evidence": nodes[-5:],
            "reason": error_reason or "框架执行失败",
            "returned_home": returned_home,
        }

    # A recognition candidate is not proof that its reward action ran.
    pass_ev = [n for n in rule.get("pass_any", []) if n in nodes]
    if task_name == "刷胜场/金币(beta)":
        # Settlement and replay nodes can run multiple times for one battle.
        # Count only an ordered attempt -> settlement -> return to that stage's map.
        routes = {"埃及1": "胜利", "功夫13": "结算", "埃及8": "胜利"}
        current = None
        settled = False
        round_count = 0
        finished = False
        for name in nodes:
            if name == "刷取次数完成":
                finished = round_count > 0 and current is None
                break
            for route, settle in routes.items():
                if name == f"{route}_次数入口":
                    current, settled = route, False
                    break
                if current != route:
                    continue
                if name == f"{route}_{settle}":
                    settled = True
                if name == f"{route}_寻找关卡特征" and settled:
                    round_count += 1
                    current, settled = None, False
        if finished:
            return dict(task=task_name, entry=entry, framework_status="OK",
                        business_status=TaskOutcome.PASS if returned_home else TaskOutcome.PARTIAL,
                        completion_rule="farm_count_complete" if returned_home else "farm_home_unverified",
                        evidence=[f"rounds_completed={round_count}", "刷取次数完成"],
                        reason="" if returned_home else "已达到指定次数，未确认返回主页",
                        returned_home=returned_home)
        if round_count:
            return dict(task=task_name, entry=entry, framework_status="OK",
                        business_status=TaskOutcome.PARTIAL, completion_rule="farm_rounds_observed",
                        evidence=[f"rounds_completed={round_count}"],
                        reason="已打完部分对局，未达到指定次数或为持续刷取模式",
                        returned_home=returned_home)
        # Fall through without crediting an isolated recognition or counter marker.
        pass_ev = []
    if task_name == "时空秘境(beta)" and not pass_ev:
        # The game goes directly to the next deck after a clear. Never count
        # opening the picker, or a recognition probe alone, as a completed run.
        for palace in ("地宫1", "地宫2"):
            battle = {palace + suffix for suffix in (
                "_第一关_识别蓓蕾并种植", "_第2关_识别蓓蕾并种植", "_后期_组合动作",
                "_后期_组合动作_后期", "无尽_boss_组合动作", "无尽_给婆罗铲出一个位置")}
            selection = {palace + "无尽_" + suffix for suffix in (
                "识别_开始战斗", "检查天数_开始战斗", "切换配置")}
            last = max((i for i, name in enumerate(nodes) if name in battle), default=-1)
            # A single-level stop can arrive between recognition and action.
            target = nodes[-1] if nodes and nodes[-1] in selection else None
            if last >= 0 and hits and hits[-1] in selection and nodes[last] in hits[:-1]:
                target = hits[-1]
            if last >= 0 and target:
                return dict(task=task_name, entry=entry, framework_status="OK",
                            business_status=TaskOutcome.PARTIAL, completion_rule="palace_next_deck",
                            evidence=[nodes[last], target], reason="局内操作后已回到选卡，整轮尚未结算",
                            returned_home=False)
    if task_name == "创意庭院" and not pass_ev:
        reward = "创意庭院_分享_奖励_确定"
        gates = {"iOS_分享奖励确认", "iOS_分享奖励直接出现"}
        if reward in nodes and any(n in gates for n in nodes[:nodes.index(reward)]):
            return dict(task=task_name, entry=entry, framework_status="OK",
                        business_status=TaskOutcome.PARTIAL, completion_rule="yard_share_reward_confirmed",
                        evidence=[n for n in nodes if n in gates or n == reward],
                        reason="已确认每日分享奖励，其他庭院任务尚未核实",
                        returned_home=returned_home)
        victory = ["创意庭院_砸罐子_局内_等待结算", "创意庭院_砸罐子_局内_结算"]
        if all(name in nodes for name in victory):
            return dict(task=task_name, entry=entry, framework_status="OK",
                        business_status=TaskOutcome.PARTIAL, completion_rule="yard_self_test",
                        evidence=victory, reason="自测过关，尚未确认游玩奖励或刷赞完成",
                        returned_home=returned_home)
    if (task_name == "双人对决" and not pass_ev and "突发情况处理" in nodes
            and "识别局内" not in nodes):
        return dict(task=task_name, entry=entry, framework_status="OK",
                    business_status=TaskOutcome.FAILED, completion_rule="duel_match_interrupted",
                    evidence=["突发情况处理"], reason="匹配阶段出现异常弹窗，未进入对局，请返回双人大厅确认",
                    returned_home=returned_home)
    if task_name == "双人对决" and not pass_ev and "游戏失败" in nodes:
        return dict(task=task_name, entry=entry, framework_status="OK",
                    business_status=TaskOutcome.FAILED, completion_rule="duel_lost",
                    evidence=["游戏失败"], reason="双人对决已完成失败结算", returned_home=returned_home)
    if pass_ev and rule.get("home_check") and not returned_home:
        return {
            "task": task_name, "entry": entry, "framework_status": "OK",
            "business_status": TaskOutcome.PARTIAL, "completion_rule": "missing_home_return",
            "evidence": pass_ev, "reason": "已执行任务动作，但未在结束时确认主页",
            "returned_home": False,
        }
    if pass_ev:
        if task_name == "签到":
            pass_ev.append("iOS_签到_当日已勾选")
        return {
            "task": task_name,
            "entry": entry,
            "framework_status": "OK",
            "business_status": TaskOutcome.PASS,
            "completion_rule": "pass_any",
            "evidence": pass_ev,
            "reason": "",
            "returned_home": returned_home,
        }

    # Explicit ALREADY-DONE evidence
    done_ev = [n for n in rule.get("already_done_any", []) if n in combined]
    if done_ev:
        return {
            "task": task_name,
            "entry": entry,
            "framework_status": "OK",
            "business_status": TaskOutcome.ALREADY_DONE,
            "completion_rule": "already_done_any",
            "evidence": done_ev,
            "reason": "游戏内确认今日已完成或无可用次数",
            "returned_home": returned_home,
        }

    done_all = rule.get("already_done_all", [])
    if done_all and all(n in combined for n in done_all):
        return {
            "task": task_name,
            "entry": entry,
            "framework_status": "OK",
            "business_status": TaskOutcome.ALREADY_DONE,
            "completion_rule": "already_done_all",
            "evidence": done_all,
            "reason": rule.get("already_done_reason", "已检查全部条目，无可执行项"),
            "returned_home": returned_home,
        }

    exh_ev = [n for n in rule.get("exhausted_any", []) if n in combined]
    if exh_ev:
        return {
            "task": task_name,
            "entry": entry,
            "framework_status": "OK",
            "business_status": TaskOutcome.ALREADY_DONE,
            "completion_rule": "exhausted_any",
            "evidence": exh_ev,
            "reason": "挑战次数已用完或今日未开放",
            "returned_home": returned_home,
        }

    return {
        "task": task_name,
        "entry": entry,
        "framework_status": "OK",
        "business_status": TaskOutcome.UNCONFIRMED,
        "completion_rule": "no_business_evidence",
        "evidence": nodes[-5:],
        "reason": "Tasker 退出 0 但缺少明确业务完成证据（不默认判定 PASS）",
        "returned_home": returned_home,
    }

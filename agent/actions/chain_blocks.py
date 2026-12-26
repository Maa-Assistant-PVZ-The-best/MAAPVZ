"""作业集自由链调度。时间、循环进度只属于这次进局，设备动作仍交给 BatchSwipe。"""
import math
from dataclasses import dataclass

# 模型：gpt-6.3-astra，思考强度：ultra
from agent import task_diagnostics as diag


@dataclass
class ChainRound:
    actions: list
    deadline: float = math.inf
    match: object = None
    started: bool = False


def _prepare(batch, plan):
    """先校验整份已编译计划并解析 DSL。损坏的后续板块也不能让前几块先点出去。"""
    blocks = plan["blocks"]
    end = plan["end"]
    if plan["version"] != 1 or not blocks or end["type"] not in ("jump", "restart", "settle"):
        raise ValueError("无法识别的板块版本或收尾方式")
    parsed = []
    ids = set()
    for b in blocks:
        if not b["id"] or b["id"] in ids:
            raise ValueError("板块编号缺失或重复")
        ids.add(b["id"])
        if (b["rule"] not in ("count", "time", "any", "all", "wave", "forever")
                or b["clock"] not in ("local", "global") or b["cut"] not in ("action", "round")
                or type(b["count"]) is not int or b["count"] < 0
                or type(b["enabled"]) is not bool or type(b["loop"]) is not bool
                or not isinstance(b["name"], str) or not isinstance(b["prefix"], str)):
            raise ValueError("板块规则无效")
        for v in (b["seconds"], b["gap"], end["before"]):
            if not math.isfinite(v) or v < 0:
                raise ValueError("时长无效")
        prefix = b["prefix"]
        if prefix.startswith("@"):
            _, _, prefix = prefix.partition(";")
        header = batch._parse_actions(prefix)
        if not header or not batch._collect_watch(header):
            raise ValueError("板块缺少结算检查，请重新保存作业集")
        parts = []
        for entry in b["actions"]:
            actions = batch._parse_actions(entry["dsl"])
            if (not actions or any(act["type"] not in batch.EXEC_TYPES for act in actions)
                    or entry["freq"] not in ("all", "first", "every")
                    or type(entry["every"]) is not int or entry["every"] < 1):
                raise ValueError(f"板块「{b['name']}」的动作或频率无效")
            missing = batch._missing_coords(actions)
            if missing:
                raise ValueError("坐标缺失 " + "、".join(missing))
            parts.append((entry, actions))
        parsed.append((header, parts))
    if end["type"] == "jump" and end["to"] not in ids:
        raise ValueError("收尾跳转目标不存在")
    return parsed


def _round_actions(parts, loop, number):
    """同一个界面动作可能对应多次点击、滑动和等待，只在动作之间判断超时。"""
    result = []
    for cfg, group in parts:
        if loop and ((cfg["freq"] == "first" and number != 1)
                     or (cfg["freq"] == "every" and number % cfg["every"])):
            continue
        steps = [a.copy() for a in group]
        steps[0]["_chain_head"] = True
        if result and "_noint" in result[-1] and "_noint" in steps[0]:
            # 独立编译的相邻无间隔段，仍按一组连发。
            for step in steps:
                step["_noint"] = result[-1]["_noint"]
        result.extend(steps)
    return result


def run_blocks(batch, context, argv, plan, clock):
    try:
        prepared = _prepare(batch, plan)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        diag.record("BatchSwipe", "自由链无效")
        diag.notice("BatchSwipe", "自由链配置无效，已停止本次执行。")
        return False

    tasker = context.tasker
    blocks, end = plan["blocks"], plan["end"]
    jump = next((i for i, b in enumerate(blocks) if b["id"] == end.get("to")), 0)

    def now():
        return clock.monotonic_ns() / 1e9

    def interrupted():
        # 结算或失败已出现，禁止继续点下一块或按「超时重开」处理。
        following = plan.get("interrupted_next")
        return not following or bool(context.override_next(argv.node_name, following))

    origin = now()
    index = 0
    while True:
        progressed = False
        for i in range(index, len(blocks)):
            if tasker.stopping:
                diag.stopping()
                return False
            b = blocks[i]
            header, parts = prepared[i]
            if i == len(blocks) - 1 and end["before"] and not batch._wait_interval(end["before"], tasker):
                return False
            # 旧作业只配末波收尾时，中间的空循环正是等待末波的闸门。
            wait_wave = b["loop"] and b["rule"] == "wave"
            if not b["enabled"] or (not parts and not wait_wave):
                continue
            rule = b["rule"] if b["loop"] else "count"
            count = b["count"] if b["loop"] else 1
            timed = rule in ("time", "any", "all")
            deadline = (origin if b["clock"] == "global" else now()) + b["seconds"] if timed else math.inf
            rounds = 0
            diag.record("BatchSwipe", "开始板块", count=i + 1, total=len(blocks))
            while not tasker.stopping:
                if rule in ("count", "any") and rounds >= count:
                    break
                # “同时满足”必须先完整跑够 N 轮，之前不受超时截断。
                limit = deadline if rule != "all" or rounds >= count else math.inf
                if now() >= limit:
                    break
                if rounds and b["gap"]:
                    if not batch._wait_interval(min(b["gap"], max(0, limit - now())), tasker):
                        return False
                    if now() >= limit:
                        break
                steps = _round_actions(parts, b["loop"], rounds + 1)
                # 某轮只有首轮/每 N 轮动作时，仍需检查结算。无时限的空轮避免忙等。
                idle = not steps and rule in ("time", "all", "wave", "forever") and not b["gap"]
                if idle and not batch._wait_interval(min(0.3, max(0, limit - now())), tasker):
                    return False
                state = ChainRound([a.copy() for a in header] + steps,
                                   limit if b["cut"] == "action" else math.inf)
                if not batch._run_batch(context, argv, b["prefix"], state):
                    return False
                progressed |= state.started
                if state.match:
                    if rule == "wave" and state.match == "无尽挑战_收尾":
                        break
                    return interrupted()
                rounds += 1
            if tasker.stopping:
                diag.stopping()
                return False
        if end["type"] != "jump" or not progressed:
            return True
        index = jump

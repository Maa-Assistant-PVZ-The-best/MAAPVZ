"""离线联调自由链导出、编译、进局与重开。可直接运行此文件，无需设备或当前作业集。"""
import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from maa.agent.agent_server import AgentServer
from agent.jobset import JobSet, JobSetError, compile as c, dsl

# 不启动本地 AgentServer。调度、动作解析、进局计数和覆盖逻辑仍走真实代码。
with patch.object(AgentServer, "register_custom_action", return_value=True):
    from agent.actions import BatchSwipe
    from agent.jobset import runtime as rt


WAVE = {"type": "action", "action": "wave"}
SPEED = {"type": "action", "action": "speed"}
CHECKS = [c.REF_SETTLE, c.REF_FAILED]


def block(key, *actions, **params):
    return dict({"id": key, "name": key, "enabled": True, "loop": False,
                 "rule": "count", "count": 3, "seconds": 7, "gap": 0,
                 "clock": "local", "cut": "round", "actions": list(actions)}, **params)


def plan(*blocks, end="settle"):
    return {"version": 1, "blocks": list(blocks),
            "end": {"type": end, "wait": 1.125, "before": 0, "to": blocks[0]["id"]}}


def compile_tables(*tables):
    raw = {"tables": list(tables), "everyN": 4, "actionInterval": 0}
    return JobSet(json.loads(json.dumps(c.compile_jobset(raw))))


class Context:
    def __init__(self):
        self.nodes = {}
        self.clicks = []
        self.hit = None
        self.reject = None
        controller = NS(post_click=self.post_click, post_swipe=None,
                        post_screencap=lambda: NS(wait=lambda: NS(get=lambda: object())))
        self.tasker = NS(controller=controller, stopping=False)

    def post_click(self, x, y):
        self.clicks.append([x, y])
        return NS(wait=lambda: NS(succeeded=True))

    def run_recognition(self, name, image):
        return NS(hit=name == self.hit)

    def override_next(self, name, following):
        return self.override_pipeline({name: {"next": following}})

    def override_pipeline(self, patch):
        if self.reject in patch:
            return False
        for name, changes in patch.items():
            self.nodes.setdefault(name, {}).update(deepcopy(changes))
        return True

    def get_node_data(self, name):
        return {"timeout": 32100, **self.nodes.get(name, {})}

    def args(self, name):
        return NS(node_name=name, custom_action_param=json.dumps(self.nodes[name]["custom_action_param"]))


class ChainBlocksTest(unittest.TestCase):
    def setUp(self):
        for scope in (patch.dict(rt._STATE, clear=True), patch.object(rt, "_special_dbg"),
                      patch.object(rt, "_log")):
            scope.start()
            self.addCleanup(scope.stop)
        self.ctx = Context()
        self.nodes = self.ctx.nodes

    def start(self, js, boss=False):
        rt._STATE.update(jobset=js, tracker=rt.LevelTracker(5))
        self.assertTrue(rt.JobSetStage._apply_table(self.ctx, js, js.tables[0], boss, lv=5))
        self.tick(boss)

    def tick(self, boss=False):
        entry = c.NODE_ENTER_GAME_BOSS if boss else c.NODE_ENTER_GAME
        self.assertTrue(rt.JobSetRestartTick().run(self.ctx, self.ctx.args(entry)).success)

    def test_free_and_legacy_are_independent(self):
        plant = {"key": "card1", "slot": 1, "type": "plant", "cells": ["格子1_1"],
                 "mode": "loop", "ms": 0, "freq": "every", "every": 2}
        custom = plan(block("a", plant, {**plant, "waitAfter": 0},
                            {**plant, "waitAfter": 0.25, "noint": True}, loop=True),
                      block("b", {"type": "action", "action": "bean"}), end="jump")
        raw = {"waitAfter": {"loop|card1|0,0|1": 0.5},
               "non_boss": {"once_chain": [SPEED], "chain_blocks": custom},
               "boss": {"once_chain": [WAVE]}}
        before = deepcopy(raw)
        js = compile_tables(raw)
        self.assertEqual(raw, before)
        saved = js.tables[0].raw["compiled"]
        self.assertEqual(saved["v"], 3)
        self.assertTrue(saved["boss"][c.NODE_ENTER_GAME_BOSS]["custom_action_param"].endswith("click:下一波"))
        loop = saved["normal"][c.NODE_LOOP_CHAIN]
        self.assertEqual(loop["next"], CHECKS)
        self.assertNotIn("timeout", loop)
        a, b = loop["custom_action_param"]["chain_blocks"]["blocks"]
        self.assertTrue(a["prefix"].startswith("@0.0;every:4;" + c.GUARD_TOKEN))
        self.assertNotIn(c.REF_LAST_WAVE, a["prefix"])
        first, second, third = a["actions"]
        self.assertEqual((first["freq"], first["every"]), ("every", 2))
        self.assertTrue(first["dsl"].endswith(",0;sleep:0.5"))
        self.assertTrue(second["dsl"].endswith(",0"))
        self.assertEqual(third["dsl"], "「" + second["dsl"] + ";sleep:0.25」")
        self.assertTrue(b["actions"][0]["dsl"].startswith("multi:("))

    def test_guard_overrides_restart_until_next_entry(self):
        custom = plan(block("a", SPEED, loop=True, rule="wave"), block("b", WAVE), end="restart")
        js = compile_tables({"non_boss": {"chain_blocks": custom, "auto_wave": False}})
        self.start(js)
        node = c.NODE_LOOP_CHAIN
        self.assertEqual(self.nodes[c.NODE_ENTER_GAME]["next"], [c.NODE_ONCE_ENTRY])
        self.assertEqual(self.nodes[c.NODE_ONCE_ENTRY]["next"], [node])
        self.assertTrue(self.nodes[c.NODE_END_DETECT]["enabled"])
        self.assertTrue(self.nodes[c.NODE_END_RESTART]["enabled"])
        self.assertEqual(self.nodes[rt.NODE_PRE_PAUSE]["next"], [rt.NODE_PRE_WAVE_OFF, rt.NODE_PRE_RESUME])
        batch = BatchSwipe()
        batch.COORDS = dsl.load_coords()
        self.ctx.hit = c.REF_LAST_WAVE
        self.assertTrue(batch.run(self.ctx, self.ctx.args(node)))
        self.assertEqual(self.ctx.clicks, [batch.COORDS["下一波"][:2]])
        self.assertEqual(self.nodes[node]["next"], CHECKS + [c.NODE_END_RESTART])
        for hit in (c.REF_SETTLE_GUARD, c.REF_FAILED, c.REF_TRAIN):
            self.ctx.hit = hit
            self.assertTrue(batch.run(self.ctx, self.ctx.args(node)))
            self.assertEqual(len(self.ctx.clicks), 1)
            self.assertEqual(self.nodes[node]["next"], CHECKS)
            rt._STATE["just_passed"] = True
            self.tick()
            self.assertEqual(self.nodes[node]["next"], CHECKS + [c.NODE_END_RESTART])
        self.ctx.reject = node
        self.assertFalse(batch.run(self.ctx, self.ctx.args(node)))
        self.assertFalse(rt.JobSetRestartTick().run(self.ctx, self.ctx.args(c.NODE_ENTER_GAME)).success)
        self.assertIsNone(rt._STATE["special"])

    def test_timeout_restored_after_change(self):
        custom = plan(block("a", WAVE))
        restart = plan(block("b", SPEED), end="restart")
        job = compile_tables({"non_boss": {"chain_blocks": custom}, "boss": {"chain_blocks": restart}},
                             {"non_boss": {"loop_chain": [SPEED]}, "boss": {"chain_blocks": custom}},
                             {"boss": {"chain_blocks": restart}})
        self.assertTrue(rt._inject_fight(self.ctx, job.tables[0]))
        self.assertEqual(self.nodes[c.NODE_LOOP_CHAIN]["timeout"], 1125)
        self.assertEqual(self.nodes[c.NODE_LOOP_CHAIN]["next"], CHECKS)
        self.assertTrue(self.nodes[c.NODE_END_RESTART]["enabled"])
        self.assertTrue(rt._inject_fight(self.ctx, job.tables[1]))
        self.assertEqual(self.nodes[c.NODE_LOOP_CHAIN]["timeout"], 32100)
        self.assertIsInstance(self.nodes[c.NODE_LOOP_CHAIN]["custom_action_param"], str)
        self.assertEqual(self.nodes[c.NODE_LOOP_CHAIN_BOSS]["timeout"], 1125)
        self.assertFalse(self.nodes[c.NODE_END_RESTART]["enabled"])
        self.assertTrue(rt._inject_fight(self.ctx, job.tables[2]))
        self.assertEqual(self.nodes[c.NODE_LOOP_CHAIN_BOSS]["timeout"], 32100)
        self.assertNotIn("timeout", job.tables[2].raw["compiled"]["boss"][c.NODE_LOOP_CHAIN_BOSS])

    def test_restart_switch_both_directions_and_reselect(self):
        custom = plan(block("a", WAVE, loop=True, rule="forever"))
        js = compile_tables(
            {"lineup": {"plants": ["A"]}, "boss": {"once_chain": [SPEED]}, "onRestart": {"to": 2, "count": 1}},
            {"from_level": 6, "lineup": {"plants": ["B"]}, "boss": {"chain_blocks": custom},
             "onRestart": {"to": 1, "count": 1}})
        self.start(js, True)
        once = c.NODE_ONCE_ENTRY_BOSS
        for index, target in ((1, c.NODE_LOOP_CHAIN_BOSS), (0, c.REF_SETTLE)):
            self.tick(True)
            self.assertEqual(rt._STATE["table_index"], index)
            self.assertEqual(self.nodes[once]["next"], [c.NODE_END_RESTART])
            self.tick(True)
            self.assertEqual(rt._STATE["special"]["restart"], 0)
            self.assertEqual(self.nodes[once]["next"][0], target)
        self.assertTrue(self.nodes[once]["custom_action_param"].endswith("click:加速"))

    def test_restart_same_lineup_reuses_entry_without_second_tick(self):
        js = compile_tables(
            {"non_boss": {"once_chain": [SPEED]}, "onRestart": {"to": 2, "count": 1}},
            {"non_boss": {"chain_blocks": plan(block("a", WAVE))}, "fail_after": "reset"})
        self.start(js)
        self.tick()
        self.assertEqual(rt._STATE["table_index"], 1)
        self.assertFalse(rt._STATE.get("awaiting_reselect"))
        self.assertEqual(self.nodes[c.NODE_ONCE_ENTRY]["next"], [c.NODE_LOOP_CHAIN])
        self.assertEqual(self.nodes[rt.NODE_FAIL_BACK]["next"], rt.FAIL_BACK_PLANS["reset"][0])
        batch = BatchSwipe()
        batch.COORDS = dsl.load_coords()
        self.assertTrue(batch.run(self.ctx, self.ctx.args(c.NODE_LOOP_CHAIN)))
        self.assertEqual(self.ctx.clicks, [batch.COORDS["下一波"][:2]])
        self.assertEqual(rt._STATE["special"]["restart"], 0)

    def play(self, custom, *, interval=0, after=None, boss=False):
        """真实编译、进局、动作解析，虚拟时钟以纳秒累进，不需要连接游戏。"""
        from agent.actions import batch_swipe
        side = "boss" if boss else "non_boss"
        js = JobSet(c.compile_jobset({"tables": [{side: {"chain_blocks": custom}}],
                                     "actionInterval": interval}))
        self.ctx = Context()
        self.nodes = self.ctx.nodes
        self.start(js, boss=boss)
        node = c.NODE_LOOP_CHAIN_BOSS if boss else c.NODE_LOOP_CHAIN
        batch = BatchSwipe()
        batch.COORDS = dsl.load_coords()
        keys = {tuple(batch.COORDS[k][:2]): k for k in ("下一波", "加速")}
        result = []
        ns = 0

        def advance(sec):
            nonlocal ns
            ns += max(1, round(sec * 1e9))
            if ns > 30_000_000_000:
                self.ctx.tasker.stopping = True

        def tap(x, y):
            result.append((keys[(x, y)], round(ns / 1e6)))
            if after:
                after(self.ctx, len(result))
            if len(result) > 100:
                self.ctx.tasker.stopping = True
            return NS(wait=lambda: NS(succeeded=True))

        self.ctx.tasker.controller.post_click = tap
        clock = NS(monotonic_ns=lambda: ns, sleep=advance)
        with patch.object(batch_swipe, "time", clock):
            success = batch.run(self.ctx, self.ctx.args(node))
        return success, result

    def test_select_actions_and_time_between_rounds(self):
        p = plan(block("off", WAVE, enabled=False), block("empty"),
                 block("zero", WAVE, loop=True, count=0),
                 block("freq", {**SPEED, "freq": "first"}, {**WAVE, "freq": "every", "every": 2},
                       loop=True, count=4, gap=0.25), block("tail", SPEED))
        p["end"]["before"] = 0.5
        self.assertEqual(self.play(p, boss=True), (True, [
            ("加速", 0), ("下一波", 250), ("下一波", 750), ("加速", 1250)]))

    def test_time_cut_does_not_split_a_step(self):
        # 一项动作展开为两次点波，中途到时不能少点第二下。
        for cut in ("action", "round"):
            p = plan(block("a", {**WAVE, "times": 2, "comboMs": 200}, SPEED, loop=True,
                           rule="time", seconds=0.1, cut=cut), block("b", WAVE))
            expected = [("下一波", 0), ("下一波", 200)]
            if cut == "round":
                expected.append(("加速", 200))
            self.assertEqual(self.play(p), (True, expected + [("下一波", 200)]))

    def test_global_clock_and_combinations(self):
        wait = {"type": "action", "action": "wait", "ms": 500}
        p = plan(block("a", wait), block("b", WAVE, loop=True, rule="time", seconds=0.2, clock="global"),
                 block("c", SPEED, loop=True, rule="any", count=2, seconds=3, gap=0.5),
                 block("d", WAVE, loop=True, rule="all", count=2, seconds=0.2, gap=0.5, cut="action"),
                 block("e", SPEED, loop=True, rule="any", count=10, seconds=0.2, gap=5),
                 block("f", WAVE, loop=True, rule="all", count=1, seconds=0.4, gap=0.25))
        self.assertEqual(self.play(p), (True, [
            ("加速", 500), ("加速", 1000), ("下一波", 1000), ("下一波", 1500),
            ("加速", 1500), ("下一波", 1700), ("下一波", 1950)]))

    def test_jump_resets_local_rounds_and_respects_settlement(self):
        p = plan(block("a", SPEED), block("b", WAVE, loop=True, count=2), block("c", SPEED), end="jump")
        p["end"]["to"] = "b"
        def settle(ctx, n):
            if n == 6:
                ctx.hit = c.REF_SETTLE_GUARD
        self.assertEqual(self.play(p, after=settle), (True, [
            ("加速", 0), ("下一波", 0), ("下一波", 0), ("加速", 0), ("下一波", 0), ("下一波", 0)]))
        p = plan(block("a", SPEED), block("b", loop=True), end="jump")
        p["end"]["to"] = "b"
        self.assertEqual(self.play(p), (True, [("加速", 0)]))

    def test_empty_wave_waits_and_forever_stops(self):
        p = plan(block("a", SPEED), block("b", loop=True, rule="wave"), block("c", WAVE))
        def wave(ctx, n):
            ctx.hit = c.REF_LAST_WAVE
        self.assertEqual(self.play(p, after=wave), (True, [("加速", 0), ("下一波", 300)]))
        def stop(ctx, n):
            ctx.tasker.stopping = n >= 3
        p = plan(block("a", WAVE, loop=True, rule="forever"), block("b", SPEED))
        self.assertEqual(self.play(p, after=stop), (False, [("下一波", 0)] * 3))

    def test_no_interval_and_deadline_during_interval(self):
        p = plan(block("a", {**SPEED, "noint": True}, {**WAVE, "noint": True}, SPEED,
                       loop=True, rule="time", seconds=0.2, cut="action"), block("b", WAVE))
        self.assertEqual(self.play(p, interval=0.5), (True, [("加速", 0), ("下一波", 0), ("下一波", 200)]))

    def test_invalid_plan_fails_before_injection(self):
        base = plan(block("a", WAVE))
        for bad in (None, {**base, "version": 2}, {**base, "blocks": []},
                    plan(block("a"), block("a")), plan(block("a", WAVE, count=True)),
                    plan(block("a", WAVE, gap=float("inf"))),
                    plan(block("a", {**WAVE, "every": 0})),
                    plan(block("a", {"type": "tap", "cells": ["格子0_0"]})),
                    {**base, "end": {**base["end"], "type": "jump", "to": "absent"}}):
            with self.subTest(bad=bad), self.assertRaises((ValueError, JobSetError)):
                compile_tables({"non_boss": {"chain_blocks": bad, "once_chain": [SPEED]}})
        with self.assertRaises(JobSetError):
            compile_tables({"boss": {"chain_blocks": plan(block("a", WAVE, rule="wave"))}})
        table = compile_tables({"non_boss": {"chain_blocks": base}}).tables[0]
        node = table.raw["compiled"]["normal"][c.NODE_LOOP_CHAIN]
        node["custom_action_param"]["chain_blocks"]["blocks"][0]["actions"].clear()
        self.assertFalse(rt._inject_fight(self.ctx, table))
        self.assertEqual(self.nodes, {})


if __name__ == "__main__":
    unittest.main()

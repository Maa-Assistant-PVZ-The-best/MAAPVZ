"""用原生 Maa 调度器和空白帧回放探险流程，不连接设备。"""

# 模型：GPT-6，思考强度：未知
import re
import sys
import unittest
from unittest.mock import patch

import jsonc
from maa.library import Library
from maa.resource import Resource
from maa.tasker import Tasker

from ad_card_replay import ROOT, BlankController, VisibleWhen, CLICK, END, FAST, OFF

# 模型：GPT-6，思考强度：未知。导入装饰器时保留宿主库，由测试资源在进程内注册真实动作。
with patch.object(Library, "open"):
    from maa.agent.agent_server import AgentServer

with (patch.object(sys, "path", [str(ROOT), *sys.path]),
      patch.object(AgentServer, "register_custom_action", return_value=True)):
    from agent.actions.run_and_back import RunAndBack


P = "植物探险_"
FIND = P + "寻找海盗/埃及"
TARGET = P + "点击海盗/埃及"
UP = P + "世界翻页_上翻"
DOWN = P + "世界翻页_下翻"
SCAN = P + "遍历_探险界面"
TOP = P + "探索界面_回顶"
PAGE = P + "探索界面_下翻"
CLAIM = P + "点击探险完成"
CLEAN = P + "清理探险完成"
BONUS = P + "双倍碎片"
CONFIRM = P + "完成探险"
CD = P + "检查植物探索cd"
START = P + "开始探险"
FINISH = P + "遍历_收尾"
READY = {**FAST, "recognition": "DirectHit"}


# 模型：GPT-6，思考强度：未知。以控制器收到的横坐标标记每次操作，保留真实 next、锚点和子任务。
class TraceController(BlankController):
    def click(self, x, y):
        self.trace.append(x)
        return True


def tap(tag):
    return {**CLICK, "target": [tag, 10], "target_offset": [0, 0, 0, 0], "action": "Click", "enabled": True}


class ExploreReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.controller = TraceController()
        cls.resource = Resource()
        cls.resource.use_cpu()
        cls.tasker = Tasker()
        source = ROOT / "assets/resource/task/explore_ref/plant.json"
        cases = jsonc.loads(source.read_text(encoding="utf-8"))["option"]["选择探险植物"]["cases"]
        cls.main = {c["name"]: c["pipeline_override"][P + "主位植物"] for c in cases[1:]}
        if not cls.resource.register_custom_action("run_and_back", RunAndBack()):
            raise RuntimeError("注册探险子流程失败")
        if not cls.resource.post_bundle(ROOT / "assets/resource").wait().succeeded:
            raise RuntimeError("资源加载失败")
        if not cls.controller.post_connection().wait().succeeded or not cls.tasker.bind(cls.resource, cls.controller):
            raise RuntimeError("离线控制器初始化失败")

    def visible(self, tag, predicate):
        key = "Explore" + str(tag)
        self.assertTrue(self.resource.register_custom_recognition(key, VisibleWhen(predicate)))
        self.addCleanup(self.resource.unregister_custom_recognition, key)
        return {**tap(tag), "recognition": "Custom", "custom_recognition": key}

    def play(self, entry, changes, success=True):
        self.controller.trace = []
        base = {
            "定位_全局_服务器通讯中": OFF, P + "查找世界_入口": FAST,
            P + "识别_上部分": OFF, P + "识别_下部分": OFF,
            FIND: FAST, UP: tap(20), DOWN: tap(21), FINISH: END,
        }
        result = self.tasker.post_task(entry, {**base, **changes}).wait().get()
        self.assertIsNotNone(result)
        self.assertEqual(result.status.succeeded, success, self.controller.trace)
        return self.controller.trace

    def test_no_target_stops_before_claim(self):
        # 模型：GPT-6，思考强度：未知。锚点始终可见，目标始终缺失。外层不得继续领取。
        scan_world = P + "遍历_海盗/埃及"
        actions = self.play(scan_world, {
            scan_world: FAST, TARGET: OFF, P + "识别_上部分": READY,
            SCAN: {**tap(99), "next": []},
        }, success=False)
        self.assertEqual(actions, [20] * 4)

    def test_search_quota_restarts_with_shared_counts(self):
        # 两轮都在最后一翻才看到目标，复用同一任务的计数。
        next_find = P + "寻找西部/功夫"
        actions = self.play(FIND, {
            FIND: {**FAST, "next": [next_find]}, next_find: FAST,
            P + "识别_上部分": READY, TARGET: self.visible(30, lambda n: n == 5),
            P + "点击西部/功夫": self.visible(31, lambda n: n == 5),
        })
        self.assertEqual(actions, [20] * 4 + [30] + [20] * 4 + [31])

    def test_claim_two_on_same_page_then_one_below(self):
        # 普通巡查时即使开启双倍也不能消耗免广告卡。
        actions = self.play(SCAN, {
            SCAN: {**FAST, "next": []}, PAGE: tap(40),
            CLEAN: self.visible(41, lambda n: n in (1, 2, 4)),
            CONFIRM: tap(42), BONUS: {**tap(99), "next": []},
        })
        self.assertEqual(actions, [41, 42, 41, 42, 40, 41, 42])

    def test_start_only_finishes_selected_row(self):
        for row in (1, 2, 3):
            with self.subTest(row=row):
                entry = P + f"行{row}_点开始"
                actions = self.play(entry, {
                    entry: tap(50), P + "自动选择": tap(51), START: tap(52), CD: OFF,
                    **{P + f"立即完成{i}": {**tap(60 + i), "next": []} for i in (1, 2, 3)},
                })
                self.assertEqual(actions, [50, 51, 52, 60 + row])

    def test_cooldown_does_not_continue_to_payment(self):
        entry = P + "行2_点开始"
        actions = self.play(entry, {
            entry: tap(50), P + "自动选择": tap(51), START: tap(52), CD: tap(53),
            P + "立即完成2": {**tap(99), "next": []},
        })
        self.assertEqual(actions, [50, 51, 52, 53])

    # 模型：GPT-6，思考强度：未知。实际执行嵌套的 run_and_back，覆盖选项注入、跨世界和跨页。
    def test_previous_reward_matches_world_page_and_source(self):
        world = P + "遍历_海盗/埃及"
        # 回顶操作只记录一次，不真的拖动空白帧。
        for plant, card, expected in [
            ("豌豆射手", True, [30, 35, 41, 43, 42, 40]),
            ("玉米投手", True, [30, 35, 40, 41, 43, 42]),
            ("豌豆射手", False, [30, 40]),
            ("白萝卜", True, [30, 40]),
        ]:
            with self.subTest(plant=plant, card=card):
                actions = self.play(world, {
                    world: FAST, TARGET: tap(30), SCAN: {**FAST, "next": []},
                    P + "主位植物": self.main[plant],
                    P + "用卡_立即完成": {"enabled": card},
                    TOP: {**tap(35), "repeat": 1}, PAGE: tap(40), CLEAN: OFF,
                    CLAIM: tap(41), BONUS: {**tap(43), "next": [CONFIRM]}, CONFIRM: tap(42),
                })
                self.assertEqual(actions, expected)

    def test_full_queue_skips_rest_after_filler_cooldown(self):
        entry = P + "补位_豌豆射手"
        full = P + "遍历探险二次检查_无空闲队列"
        actions = self.play(entry, {
            entry: {**FAST, "enabled": True}, TARGET: tap(30), TOP: {**tap(35), "repeat": 1},
            CLEAN: OFF, P + "行1_入口": FAST, P + "行1_点开始": tap(50),
            P + "自动选择": tap(51), START: tap(52), CD: tap(53), full: {**tap(54), "next": []},
            P + "立即完成1": {**tap(99), "next": []}, P + "补位_卷心菜投手": {**tap(98), "next": []},
        })
        self.assertEqual(actions, [30, 35, 50, 51, 52, 53, 54])

    # 模型：GPT-6，思考强度：未知。沿用旧配置的双倍开关也不得绕过消耗来源。
    def test_diamonds_only_waits_for_base_reward(self):
        entry = P + "主位植物"
        actions = self.play(entry, {
            entry: {**self.main["豌豆射手"], **FAST, "next": []},
            TARGET: tap(30), TOP: {**tap(35), "repeat": 1}, P + "行1_入口": FAST,
            P + "行1_点开始": OFF, P + "立即完成1": tap(50),
            P + "用卡_立即完成": OFF, P + "用钻_立即完成": tap(51),
            CLAIM: tap(41), BONUS: {**tap(99), "next": []},
            CONFIRM: self.visible(42, lambda n: n >= 2),
        })
        self.assertEqual(actions, [30, 35, 50, 51, 41, 42])

    def test_position_marker_cannot_replace_world_click(self):
        for world, half in (("海滩/冰河", "上"), ("平安/复兴", "下")):
            entry = P + "寻找" + world
            with self.subTest(world=world):
                actions = self.play(entry, {
                    entry: FAST, P + "点击" + world: OFF, P + f"识别_{half}部分": READY,
                }, success=False)
                self.assertEqual(actions, [])

    def test_direction_changes_are_bounded(self):
        entry = P + "寻找天空/失落"
        actions = self.play(entry, {
            entry: FAST, P + "点击天空/失落": OFF,
            P + "识别_上部分": {**self.visible(71, lambda n: len(self.controller.trace) % 2 == 0),
                              "action": "DoNothing"},
            P + "识别_下部分": {**self.visible(72, lambda n: len(self.controller.trace) % 2 == 1),
                              "action": "DoNothing"},
        }, success=False)
        self.assertEqual(actions, [21, 20] * 4)


# 模型：GPT-6，思考强度：未知。逐项核对界面实际注入的路线，防止批量配置漏改一行。
class ExploreOptions(unittest.TestCase):
    def test_world_and_row_mapping(self):
        base = ROOT / "assets/resource"
        options = jsonc.loads((base / "task/explore_ref/plant.json").read_text(encoding="utf-8"))["option"]
        nodes = {}
        for path in (base / "pipeline/explore_ref").rglob("*.json"):
            nodes.update(jsonc.loads(path.read_text(encoding="utf-8")))
        main = {c["name"]: c["pipeline_override"][P + "主位植物"]["custom_action_param"]
                for c in options["选择探险植物"]["cases"] if "pipeline_override" in c}
        fills = options[P + "补位植物"]["cases"]
        self.assertEqual(len(main), 40)
        self.assertEqual(set(main), {c.get("label", c["name"]) for c in fills})
        worlds = set()
        for case in fills:
            name = case.get("label", case["name"])
            with self.subTest(plant=name):
                primary = main[name]
                worlds.add(primary["run"])
                traversal = primary["run"].replace("寻找", "遍历_")
                self.assertEqual(nodes[traversal]["anchor"][P + "当前世界"], primary["run"])
                filler = nodes[next(iter(case["pipeline_override"]))]
                self.assertEqual(filler["next"][0], P + "遍历探险二次检查_无空闲队列")
                self.assertEqual(primary["run"], filler["custom_action_param"]["run"])
                fill = filler["custom_action_param"]["pipe_over"]
                route = primary["pipe_over"]
                page = PAGE if PAGE in route else TOP
                self.assertEqual(PAGE in route, PAGE in fill)
                row = route[CONFIRM]["next"][0]
                self.assertEqual(route[page]["next"][-1], row)
                self.assertEqual(fill[page]["next"][-1], row)
                self.assertEqual(route[CLAIM]["roi"], nodes[row.replace("入口", "点开始")]["roi"])
                self.assertEqual(fill[START]["next"], [CD, "[JumpBack]定位_全局_服务器通讯中", FINISH])
                self.assertEqual(fill[row]["next"], [row.replace("入口", "点开始"), FINISH])
        self.assertEqual(len(worlds), 9)

    def test_only_positive_integer_immediate_count(self):
        path = ROOT / "assets/resource/task/explore_ref/action.json"
        options = jsonc.loads(path.read_text(encoding="utf-8"))["option"]
        pattern = options["立即完成次数"]["inputs"][0]["verify"]
        for value in ("1", "10", "125"):
            self.assertIsNotNone(re.search(pattern, value))
        for value in ("", "0", "-1", "01", "x2", "1.2"):
            self.assertIsNone(re.search(pattern, value))

    def test_double_reward_requires_ad_card_source(self):
        base = ROOT / "assets/resource/task/explore_ref"
        options = jsonc.loads((base / "action.json").read_text(encoding="utf-8"))["option"]
        switch = jsonc.loads((base / "source.json").read_text(encoding="utf-8"))["option"]["使用免广告/钻石"]
        self.assertFalse(any("双倍碎片" in c.get("option", []) for c in switch["cases"]))
        cases = options["探险消耗来源"]["cases"]
        self.assertEqual([c["name"] for c in cases if "双倍碎片" in c.get("option", [])], ["免广告卡"])


if __name__ == "__main__":
    unittest.main()

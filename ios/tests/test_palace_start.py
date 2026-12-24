"""Offline regression: first playable palace frame, not elapsed time since Start."""
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from ios.geometry import Size
from ios.resource_adapter import ResourceAdapter
from ios.tools.audit_ios_nodes import load_android_nodes


ROOT = Path(__file__).resolve().parents[2]


class PalaceOpeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nodes, errors = load_android_nodes()
        if errors:
            raise ValueError(errors)
        cls.ios = ResourceAdapter().task_overrides(cls.nodes, Size(1558, 720))

    def test_first_playable_frame_dispatch(self):
        for palace in ("地宫1", "地宫2"):
            prefix = palace + "无尽_"
            stages = [palace + "_开局_" + n for n in ("第一天", "第二天", "收阳光")]
            for suffix in ("检查天数_开始战斗", "点击开始战斗"):
                start = self.ios[prefix + suffix]
                boss = ["地宫1_开局_Boss"] if palace == "地宫1" else []
                recovery = ["地宫1_开局_重建"] if palace == "地宫1" else []
                self.assertEqual(start["next"], [*boss, *stages[:2], *recovery,
                                                 stages[2], "iOS_地宫_返回地图"])
                self.assertEqual(start["post_delay"], 0)
                self.assertEqual(self.nodes[prefix + suffix]["body"]["next"], ["通用_过滤文字颜色"])
            for name, day, deck in zip(stages, ("第一天", "第二天", "第三天及其以上"),
                                       ("第一关_检查卡组是否选完", "第二关_检查卡组是否选完", "后期_检查卡组是否为后期")):
                node = self.ios[name]
                self.assertEqual(node["recognition"], "And")
                for check in ("iOS_地宫_战斗中", "通用_过滤文字颜色", palace + "_" + deck, palace + "_" + day):
                    self.assertIn(check, node["all_of"])
                self.assertEqual(node["anchor"], self.nodes[palace + "_" + day]["body"]["anchor"])
                self.assertNotIn(stages[-1], node["next"])
                self.assertTrue(set(self.nodes[palace + "_" + deck]["body"]["next"]) <= set(node["next"]))
            self.assertNotIn("action", self.ios[stages[0]])
            self.assertNotIn("action", self.ios[stages[1]])
            sweep = self.ios[stages[2]]
            self.assertIn("通用_识别天数", sweep["all_of"])
            self.assertEqual(sweep["custom_action"], "BatchSwipe")
            self.assertEqual(sweep["custom_action_param"], self.nodes[
                "地宫1_后期_组合动作"]["body"]["custom_action_param"].split("fixed:block:")[-1])
            # Palace I rechecks the boss badge before the speed and late actions.
            boost_index = 1 if palace == "地宫1" else 0
            self.assertEqual(sweep["next"][boost_index], palace + "_开局_加速")
            boost = self.ios[sweep["next"][boost_index]]
            self.assertEqual(boost["next"], [n for n in sweep["next"] if n != sweep["next"][boost_index]])
            self.assertEqual(boost["all_of"][boost["box_index"]], prefix + "加速")
            self.assertIn("iOS_地宫_战斗中", boost["all_of"])
            latch = palace + "_后期_判断是否可以加速"
            self.assertIn(latch, boost["all_of"])
            params = self.nodes[latch]["body"]["recognition"]["param"]["custom_recognition_param"]
            self.assertEqual(params["compare"], ">=3" if palace == "地宫1" else ">=10")
            self.assertNotIn("next", self.ios["地宫2_后期_组合动作_后期"])  # PI chooses slot 8

    def test_only_clear_palace_map_can_start_endless(self):
        name = "地宫1无尽_无尽模式"
        mode = self.ios[name]
        self.assertEqual(mode["recognition"], "And")
        self.assertEqual(mode["all_of"][mode["box_index"]]["roi"], mode["roi"])
        self.assertIn("iOS_地宫_返回地图", mode["all_of"])
        self.assertEqual([entry["recognition"] for entry in mode["all_of"][2:]],
                         ["ColorMatch", "ColorMatch"])
        self.assertEqual(self.nodes[name]["body"]["recognition"], "OCR")
        self.assertNotIn("all_of", self.ios["地宫2无尽_无尽模式"])
        self.assertNotIn("all_of", ResourceAdapter().task_overrides(self.nodes, Size(1280, 720))[name])

    def test_only_iphone_palace_one_nonboss_preparation_uses_regular_speed(self):
        latch = "地宫1_后期_判断是否可以加速"
        get = lambda body: body["recognition"]["param"]["custom_recognition_param"]
        self.assertEqual(get(self.ios[latch]), {**get(self.nodes[latch]["body"]), "compare": ">=10",
                                               "recognition_name": "地宫1_开局_关数"})
        self.assertEqual(get(self.nodes[latch]["body"])["compare"], ">=3")
        other = ResourceAdapter().task_overrides(self.nodes, Size(1280, 720))
        self.assertNotIn("recognition", other[latch])
        self.assertNotIn("recognition", self.ios["地宫2_后期_判断是否可以加速"])
        self.assertNotIn("custom_action_param", self.ios["地宫1_后期_组合动作"])

    def test_narrow_title_both_latches_and_rebuild_are_device_scoped(self):
        import re
        number = "地宫1_开局_关数"
        title = self.ios[number]
        self.assertEqual(title["roi"], [1039, 73, 117, 44])
        self.assertEqual(title["color_filter"], "通用_过滤文字颜色")
        self.assertIn([" ", ""], title["replace"])
        for k in ("地宫1_第三天及其以上", "地宫1_后期_判断是否可以加速"):
            new = self.ios[k]["recognition"]["param"]["custom_recognition_param"]
            old = self.nodes[k]["body"]["recognition"]["param"]["custom_recognition_param"]
            self.assertEqual(new["recognition_name"], number)
            self.assertEqual(old["recognition_name"], "通用_识别天数")
        self.assertNotIn(number, ResourceAdapter().task_overrides(self.nodes, Size(1280, 720)))
        for t in ("第3关", "第73关", "第74关", "第100关", "第150关"):
            self.assertRegex(t, title["expected"][0])
        for t in ("第弘关", "第关", "第0关", "开始战斗"):
            self.assertIsNone(re.fullmatch(title["expected"][0], t))
        for k in ("地宫1_开局_重建", "地宫1_开局_收阳光_开花"):
            self.assertEqual(self.ios[k]["all_of"][-1]["roi"], title["roi"])

    def test_postboss_restores_entrances_before_the_saved_cursor(self):
        import re
        name = "地宫1_开局_重建"
        stage = self.ios[name]
        self.assertIn("iOS_地宫_战斗中", stage["all_of"])
        pattern = stage["all_of"][-1]["expected"][0]
        self.assertEqual([n for n in range(1, 151) if re.search(pattern, f"地宫-第{n}关")],
                         list(range(11, 150, 10)))
        self.assertEqual(stage["on_error"], self.ios["地宫1_开局_收阳光"]["on_error"])
        header = self.ios[name + "_后排"]
        program = header["custom_action_param"]
        self.assertNotIn("resume", program)
        self.assertNotIn("地宫1_开局_加速", stage["next"] + header["next"])
        self.assertIn("地宫1_后期_组合动作", header["next"])
        self.assertIn("第二个槽位,种植物_初始化_格子1_4", program)
        self.assertIn("第二个槽位,种植物_初始化_格子1_2", program)
        self.assertEqual(program.count("swipe:"), 20)
        self.assertNotIn("第四个槽位", program)

    def test_ios_palace_one_boss_has_priority_and_guards_lane_at_normal_speed(self):
        boss = "地宫1_开局_Boss"
        badge = self.ios[boss + "血条"]
        self.assertEqual(badge["template"], "endless/frame/boss/地宫之主.png")
        self.assertEqual(badge["roi"], [262, 4, 57, 65])
        self.assertEqual(self.ios[boss]["all_of"], ["iOS_地宫_战斗中", boss + "血条"])
        repair = boss + "守线"
        normal = "地宫1无尽_boss_组合动作"
        exits = ["iOS_地宫_返回地图", "地宫1无尽_识别_开始战斗", "地宫1无尽_结算"]
        self.assertEqual(self.ios[boss]["next"], [*exits, repair])
        self.assertEqual(self.ios[boss]["custom_action_param"].count("multi:("), 1)
        self.assertEqual(self.ios[repair]["all_of"], ["iOS_地宫_战斗中"])
        self.assertEqual(self.ios[repair]["next"], [*exits, repair])
        self.assertNotIn(boss + "_高阶", self.ios)
        self.assertNotIn(boss + "_加速", self.ios)
        self.assertEqual(self.ios[repair]["custom_action"], "BatchSwipe")
        self.assertNotIn("custom_action_param", self.ios["地宫1无尽_boss_组合动作"])
        fallback = ResourceAdapter().task_overrides(self.nodes, Size(1280, 720))
        self.assertNotIn(boss, fallback)

    def test_boss_repair_prioritises_rear_gap_and_ready_grass(self):
        # Importing actions registers an AgentServer. Keep its Maa DLL mode
        # out of the process that creates normal replay controllers.
        subprocess.run([sys.executable, "-B", "-X", "utf8", "-c",
                        "from ios.tests.test_palace_start import PalaceOpeningTests; "
                        "PalaceOpeningTests().check_boss_repair_prioritises_rear_gap_and_ready_grass()"],
                       cwd=ROOT, check=True, timeout=30)

    def check_boss_repair_prioritises_rear_gap_and_ready_grass(self):
        sys.path.insert(0, str(ROOT / "agent"))
        from actions.ios_palace import repair, stone_repeater
        from ios.geometry import LayoutProvider
        import numpy as np

        coords = {k: v.as_int_tuple() for k, v in LayoutProvider().resolve(
            Size(1558, 720), "battle").coords_frame.items()}
        # BGR: intact orange shell, bare purple track, white price when ready.
        frame = np.full((720, 1558, 3), (40, 129, 196), dtype=np.uint8)
        self.assertEqual(repair(frame, coords), "")
        self.assertEqual(repair(frame[:, :1280], coords), "")
        # The centre grey slabs are plantable without another haystack.
        stone = frame.copy()
        stone[335:408, 789:859] = (109, 91, 92)
        stone[444:508, 789:859] = (109, 91, 92)
        self.assertIsNone(stone_repeater(stone, coords))
        stone[199:221, 146:195] = 255
        self.assertEqual(stone_repeater(stone, coords), (3, 3))
        self.assertIsNone(stone_repeater(stone[:, :1280], coords))
        act = repair(stone, coords)
        self.assertEqual(act.count("swipe:"), 1)
        self.assertIn("第二个槽位,种植物_初始化_格子3_3", act)
        self.assertEqual(repair(stone, coords, critical_only=True), "")
        stone[335:408, 789:859] = (41, 177, 89)
        self.assertEqual(stone_repeater(stone, coords), (3, 4))
        stone[444:508, 789:859] = (80, 63, 92)
        self.assertIsNone(stone_repeater(stone, coords))
        stone[335:408, 789:859] = (109, 91, 92)
        stone[160:204, 118:169] = 6
        self.assertIsNone(stone_repeater(stone, coords))
        frame[335:408, 600:930] = (80, 63, 92)
        frame[483:506, 149:192] = 255
        frame[199:221, 146:195] = 255
        frame[412:434, 146:195] = 255
        result = repair(frame, coords)
        self.assertIn("swipe:种植物_初始化_第六个槽位,种植物_初始化_格子1_3", result.split(";")[1])
        self.assertNotIn("第七个槽位", result)
        self.assertIn("第二个槽位", result.split(";")[2])
        self.assertIn("第五个槽位", result.split(";")[3])
        frame[554:577, 149:192] = 255
        result = repair(frame, coords)
        self.assertIn("第七个槽位,种植物_初始化_格子3_3", result)
        self.assertLessEqual(result.count("swipe:"), 8)
        self.assertIn("ref:地宫1无尽_结算", result)
        self.assertEqual(repair(frame, coords, critical_only=True), "")
        frame[128:151, 146:195] = (32, 26, 199)
        frame[199:221, 146:195] = 255
        frame[412:434, 146:195] = 255
        low = repair(frame, coords, critical_only=True)
        self.assertIn("第六个槽位,种植物_初始化_格子1_3", low)
        self.assertIn("第二个槽位,种植物_初始化_格子1_3", low)
        self.assertNotIn("格子3_3", low)
        self.assertNotIn("第七个槽位", low)
        # A white price alone should not count a dark slot as available.
        frame[444:489, 118:169] = 6
        low = repair(frame, coords, critical_only=True)
        self.assertIn("第七个槽位,种植物_初始化_格子1_3", low)
        self.assertNotIn("第六个槽位", low)
        frame[335:408, 600:680] = (40, 129, 196)
        self.assertEqual(repair(frame, coords, critical_only=True), "")

        # A lost torch on row 3 must be relit before spending on upgrades.
        frame[335:408, 600:930] = (40, 129, 196)
        frame[335:408, 874:954] = (80, 63, 92)
        frame[300:365, 117:198] = 222
        frame[440:506, 117:198] = 222
        fire = repair(frame, coords)
        self.assertIn("第六个槽位,种植物_初始化_格子4_3", fire)
        self.assertIn("第四个槽位,种植物_初始化_格子4_3", fire)
        self.assertNotIn("第一个槽位", fire)
        # A lit price with a dark face must not plant the cooling torch.
        frame[302:346, 118:169] = 0
        self.assertNotIn("第四个槽位", repair(frame, coords))
        # Low sun: no affordable plants and an unobstructed HUD. Just collect
        # one visible wave, never farm an identical swipe in the same pass.
        self.assertEqual(result.count("第二个槽位"), 1)
        self.assertEqual(result.count("第五个槽位"), 1)
        frame[:, :230] = 0
        frame[267:311, 1060:1125] = (101, 250, 253)
        frame[278:301, 1068:1116] = (198, 250, 253)
        result = repair(frame, coords)
        self.assertEqual(result.count("multi:("), 1)
        self.assertNotIn("swipe:", result)
        frame[267:311, 1060:1125] = 0
        self.assertEqual(repair(frame, coords), "")


    def test_boss_repair_mxu_and_cli_never_reuse_a_stale_layout(self):
        # Importing actions registers an AgentServer. Keep its Maa DLL mode
        # out of the process that creates normal replay controllers.
        subprocess.run([sys.executable, "-B", "-X", "utf8", "-c",
                        "from ios.tests.test_palace_start import PalaceOpeningTests; "
                        "PalaceOpeningTests().check_boss_repair_mxu_and_cli_never_reuse_a_stale_layout()"],
                       cwd=ROOT, check=True, timeout=30)

    def check_boss_repair_mxu_and_cli_never_reuse_a_stale_layout(self):
        from ios.geometry import LayoutProvider
        import numpy as np
        sys.path.insert(0, str(ROOT / "agent"))
        from actions.batch_swipe import BatchSwipe

        frame = np.full((720, 1558, 3), (40, 129, 196), dtype=np.uint8)
        frame[335:408, 600:930] = (80, 63, 92)
        frame[483:506, 149:192] = 255
        argv = SimpleNamespace(node_name="地宫1_开局_Boss守线", custom_action_param="ios_palace_guard_v1")
        for mxu, valid in ((True, True), (False, True), (True, False), (False, False)):
            with self.subTest(mxu=mxu, valid=valid):
                bs, ctx = BatchSwipe(), Mock()
                bs._RUNTIME_COORDS_PATH = "test.json"
                bs._RUNTIME_LAYOUT_SAFE, bs._RUNTIME_SCENE = valid or mxu, "battle"
                bs._reload_runtime_coords_if_changed = Mock()
                bs._run_batch = Mock(return_value=True)
                bs.COORDS = {k: v.as_int_tuple() for k, v in LayoutProvider().resolve(
                    Size(1558, 720), "battle").coords_frame.items()}
                snap = SimpleNamespace(base_scene="battle") if valid else None
                bs._IOS_FRAME_SYNC = Mock(return_value=snap) if mxu else None
                bs._ios_guard_frame = Mock(return_value=frame)
                ctx.tasker.controller.post_screencap.return_value.wait.return_value.get.return_value = frame
                ctx.run_recognition.return_value = SimpleNamespace(hit=True)
                self.assertTrue(bs.run(ctx, argv))
                self.assertEqual(bs._ios_guard_frame.call_count, int(not mxu))
                self.assertEqual(bs._run_batch.call_count, int(valid))
                if valid:
                    self.assertIs(bs._run_batch.call_args.kwargs["palace_frame"], frame)
                    self.assertIn("第六个槽位", bs._run_batch.call_args.args[2])

    def test_palace_one_opening_rechecks_late_boss_and_limits_sweep_retries(self):
        sweep = "地宫1_开局_收阳光"
        retry = sweep + "_重识别"
        boss = "地宫1_开局_Boss"
        start = self.ios[sweep]
        second = self.ios[retry]
        self.assertEqual(start["on_error"], ["iOS_地宫_返回地图", "地宫1无尽_识别_开始战斗",
                                             "地宫1无尽_结算", boss, retry])
        self.assertEqual(start["next"][0], boss)
        self.assertEqual(self.ios["地宫1_开局_加速"]["next"][0], boss)
        self.assertEqual(second["all_of"], start["all_of"])
        self.assertEqual(second["custom_action_param"], start["custom_action_param"])
        self.assertEqual(second["on_error"], [])
        self.assertNotIn(retry, second["next"])
        self.assertNotIn("on_error", self.ios["地宫2_开局_收阳光"])

    def test_ios_day_one_plants_one_ready_repeater_in_an_empty_row(self):
        gold = "地宫1_第一关_识别蓓蕾并种植"
        original = "地宫1无尽_第一关_识别双发并种植"
        ready = "地宫1_第一关_双发冷却结束"
        sun = "地宫1_第一关_补位_收阳光"
        rows = (3, 2, 5, 4, 1)
        targets = [f"地宫1_第一关_双发补行{r}" for r in rows]
        self.assertIn(original, self.nodes[gold]["body"]["next"])
        self.assertNotIn(original, self.ios[gold]["next"])
        self.assertEqual(self.ios[gold]["next"][-3:], [ready, gold, sun])
        self.assertEqual(self.ios[gold]["recognition"]["param"]["all_of"][-1]["roi"],
                         [110, 167, 63, 37])
        self.assertEqual(self.ios[gold]["custom_action_param"].count(";swipe:"), 2)
        self.assertEqual(self.ios[gold]["custom_action_param"].count("multi:("), 1)
        self.assertEqual(self.ios[targets[0]]["lower"], [45, 80, 0])
        self.assertEqual(self.ios[ready]["next"][3:-2], targets)
        self.assertEqual(self.ios[ready]["all_of"][:3],
                         ["iOS_地宫_战斗中", "通用_过滤文字颜色", "Template_双发"])
        self.assertEqual(self.ios[ready]["all_of"][-2]["roi"], [118, 99, 60, 29])
        self.assertEqual(self.ios[ready]["all_of"][-1]["roi"], [151, 128, 47, 22])
        self.assertEqual(self.ios[ready]["action"], "DoNothing")
        for r, key in zip(rows, targets):
            node = self.ios[key]
            self.assertEqual(node["recognition"], "ColorMatch")
            self.assertTrue(node["inverse"])
            self.assertEqual(node["roi"], [603, (158 + 109 * (r - 1)) - 48, 77, 45])
            param = node["custom_action_param"]
            self.assertEqual(param.count("种植物_初始化_第一个槽位"), 1)
            self.assertEqual("种植物_初始化_第五个槽位" in param, r in (2, 4))
            self.assertIn(f"种植物_初始化_格子1_{r},100;multi:(", param)
            self.assertEqual(node["next"], self.ios[sun]["next"])
        # The unverified frame size stays on the original route; no Android mutation.
        fallback = ResourceAdapter().task_overrides(self.nodes, Size(1280, 720))
        self.assertIn(original, fallback[gold]["next"])
        self.assertNotIn(ready, fallback)
        self.assertIn(original, self.nodes[gold]["body"]["next"])

    def test_bloom_handles_quoted_mxu_dsl_once_and_skips_retry(self):
        import subprocess
        subprocess.run([sys.executable, "-B", "-c",
                        "from ios.tests.test_palace_start import PalaceOpeningTests; "
                        "PalaceOpeningTests().check_bloom_quoted_mxu_dsl()"], cwd=ROOT, check=True)

    def check_bloom_quoted_mxu_dsl(self):
        import json
        import numpy as np
        from ios.geometry import LayoutProvider
        sys.path.insert(0, str(ROOT / "agent"))
        from actions.batch_swipe import BatchSwipe
        name = "地宫1_开局_收阳光"
        script = "multi:(" + ";".join(
            f"{r}阳光起始点,{r}阳光终点,100" for r in range(1, 6)) + ")"
        frame = np.zeros((720, 1558, 3), np.uint8)
        for suff, bright, quoted, title, yes in (
                ("", True, True, "", True), ("", True, False, "", True),
                ("_重识别", True, True, "", False), ("", False, True, "", False),
                ("", True, True, "决战地宮-第5关", True),
                ("", False, True, "决战地宮-第5关", False),
                ("", True, True, "决战地宮-第", False),
                ("", True, True, "决战地宮-第19关", False)):
            with self.subTest(suffix=suff, bright=bright, quoted=quoted, title=title):
                bs, ctx = BatchSwipe(), Mock()
                bs._RUNTIME_COORDS_PATH = "test.json"
                bs._RUNTIME_LAYOUT_SAFE, bs._RUNTIME_SCENE = True, "battle"
                bs._IOS_FRAME_SYNC = lambda f: SimpleNamespace(base_scene="battle")
                bs._reload_runtime_coords_if_changed = Mock()
                bs.COORDS = {k: v.as_int_tuple() for k, v in LayoutProvider().resolve(
                    Size(1558, 720), "battle").coords_frame.items()}
                bs._run_multiswipe = Mock(return_value=(True, True))
                ctrl = ctx.tasker.controller
                ctx.tasker.stopping = False
                ctrl.post_screencap.return_value.wait.return_value.get.return_value = frame
                ctrl.post_swipe.return_value.wait.return_value.succeeded = True
                ctx.run_recognition.side_effect = lambda k, _: SimpleNamespace(
                    hit=(k == "iOS_地宫_战斗中" or (bright and k == name +
                         ("_蓓蕾可用" if title else "_开花"))))
                detail = SimpleNamespace(name="通用_识别天数", hit=True, best_result=SimpleNamespace(text=title))
                reco = SimpleNamespace(best_result=SimpleNamespace(sub_results=[detail]))
                argv = SimpleNamespace(node_name=name + suff, reco_detail=reco, custom_action_param=(
                    json.dumps(script, ensure_ascii=False) if quoted else script))
                self.assertTrue(bs.run(ctx, argv))
                bs._run_multiswipe.assert_called_once()
                self.assertEqual(len(bs._run_multiswipe.call_args.args[1]), 5)
                self.assertEqual(ctrl.post_swipe.call_count, int(yes))
                if yes:
                    self.assertEqual(ctrl.post_swipe.call_args.args, (148, 615, 1279, 158, 95))

    def test_native_refusal_dispatch(self):
        # Keep the Maa DLL in tasker mode, isolated from the AgentServer test.
        subprocess.run([sys.executable, "-B", "-X", "utf8", "-c",
                        "from ios.tests.test_palace_start import PalaceOpeningTests; "
                        "PalaceOpeningTests().check_refusal_dispatch()"], cwd=ROOT, check=True, timeout=45)

    def check_refusal_dispatch(self):
        import tempfile

        import maa
        import numpy as np
        from maa.controller import CustomController
        from maa.custom_action import CustomAction
        from maa.define import LoggingLevelEnum
        from maa.library import Library
        from maa.tasker import Tasker
        from PIL import Image

        from ios.runner import Session

        opening = "地宫1_开局_收阳光"
        retry = opening + "_重识别"
        boss = "地宫1_开局_Boss"

        # Build only the authored HUD and portrait, not a copy of a player frame.
        plain = np.zeros((720, 1558, 3), dtype=np.uint8)
        red = plain.copy()
        for image, name, x, y in ((plain, "General/暂停.png", 1495, 15),
                                  (red, "General/暂停.png", 1495, 15),
                                  (red, "endless/frame/boss/地宫之主.png", 280, 25)):
            with Image.open(ROOT / "assets/resource/image" / name) as ref:
                image[y:y+ref.height, x:x+ref.width] = np.asarray(ref.convert("RGB"))[:, :, ::-1]

        class Offline(CustomController):
            def connect(self): return True
            def request_uuid(self): return "offline"
            def screencap(self): return self.image.copy()

        class Refuse(CustomAction):
            def run(self, ctx, arg):
                calls.append(arg.node_name)
                ctrl.image = fresh
                return arg.node_name == retry and recovered

        Library.open(Path(maa.__file__).parent / "bin", agent_server=False)
        Tasker.set_stdout_level(LoggingLevelEnum.Off)
        with tempfile.TemporaryDirectory() as tmp:
            session = Session(Path(tmp))
            ctrl = session.controller = Offline()
            ctrl.set_screenshot_use_raw_size(True)
            self.assertTrue(ctrl.post_connection().wait().succeeded)
            session.load(Size(1558, 720))
            self.assertTrue(session.resource.register_custom_action("MockRefusal", Refuse()))
            # Only the action result and day latch are simulated. Maa follows
            # the production on_error graph and recognises the real badge.
            custom = {"action": "Custom", "custom_action": "MockRefusal", "pre_delay": 0}
            mask = {opening: {**custom, "recognition": "DirectHit"},
                    retry: {**custom, "recognition": "And", "all_of": ["iOS_地宫_战斗中"], "next": []},
                    boss: {"action": "DoNothing", "next": []}}
            for fresh, recovered, expected in ((red, True, boss), (plain, True, retry), (plain, False, retry)):
                calls = []
                ctrl.image = plain
                job = session.tasker.post_task(opening, mask).wait()
                self.assertEqual(job.succeeded, recovered)
                self.assertEqual([n.name for n in job.get().nodes], [opening, expected])
                self.assertEqual(calls, [opening] if expected == boss else [opening, retry])

    def test_batch_watch_frame_budget(self):
        # AgentServer and Tasker use different Maa DLL modes.
        subprocess.run([sys.executable, "-B", "-X", "utf8", "-c",
                        "from ios.tests.test_palace_start import PalaceOpeningTests; "
                        "PalaceOpeningTests().check_watch_frames()"], cwd=ROOT, check=True, timeout=30)

    def check_watch_frames(self):
        sys.path.insert(0, str(ROOT / "agent"))
        from actions.batch_swipe import BatchSwipe
        for suffix in ("", "_重识别"):
            bs, ctx = BatchSwipe(), Mock()
            bs._IOS_FRAME_SYNC = Mock(return_value=None)
            bs._RUNTIME_LAYOUT_SAFE, bs._RUNTIME_SCENE = True, "battle"
            bs._run_batch = Mock()
            ctx.tasker.controller.post_screencap.return_value.wait.return_value.get.return_value = SimpleNamespace(size=1)
            ctx.run_recognition.return_value = SimpleNamespace(hit=True)
            argv = SimpleNamespace(node_name="地宫1_开局_收阳光" + suffix, custom_action_param="swipe:a,b")
            self.assertFalse(bs.run(ctx, argv))
            bs._run_batch.assert_not_called()
            ctx.tasker.controller.post_swipe.assert_not_called()
            ctx.tasker.controller.post_click.assert_not_called()
            ctx.tasker.controller.post_screencap.assert_called_once()
        for name, scene, ios in (("地宫1_后期_组合动作", "battle", True),
                                 ("地宫2_后期_组合动作_后期", "battle", True),
                                 ("地宫1_后期_组合动作", "battle", False),
                                 ("其他任务", "battle", True),
                                 ("地宫1_后期_组合动作", "selection", True),
                                 ("地宫2_开局_收阳光", "settlement", True)):
            with self.subTest(name=name, scene=scene, ios=ios):
                bs, ctx = BatchSwipe(), Mock()
                bs._IOS_FRAME_SYNC = Mock(return_value=SimpleNamespace(base_scene=scene)) if ios else None
                bs._get_coord = Mock(return_value=(30, 40))
                ctx.tasker.stopping = False
                ctrl = ctx.tasker.controller
                frames = [SimpleNamespace(size=1, index=n) for n in range(6)]
                ctrl.post_screencap.return_value.wait.return_value.get.side_effect = frames
                ctx.run_recognition.side_effect = lambda k, f: SimpleNamespace(hit=k == "iOS_地宫_战斗中")
                argv = SimpleNamespace(node_name=name, custom_action_param="@0;swipe:a,b;swipe:a,b;ref:stop;every:1")
                self.assertTrue(bs.run(ctx, argv))
                reads = [c.args[1].index for c in ctx.run_recognition.call_args_list if c.args[0] == "stop"]
                if scene != "battle":
                    ctrl.post_swipe.assert_not_called()
                    self.assertEqual(reads, [])
                else:
                    self.assertEqual(ctrl.post_swipe.call_count, 2)
                    # Only a palace may reuse the just-checked HUD; the watch
                    # after the first gesture must always use another frame.
                    first = 1 if name == "其他任务" else 0
                    self.assertEqual(reads[:2], [first, first + 1])
                    self.assertEqual(len(set(reads)), len(reads))

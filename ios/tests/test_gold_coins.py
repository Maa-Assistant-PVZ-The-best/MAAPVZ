"""iOS-only farming tests: original PI options, battle HUD and counted map returns."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

from ios.calibration import SECOND_PASS
from ios.geometry import LayoutProvider, Size
from ios.interface import Catalog, merge_nodes
from ios.resource_adapter import ResourceAdapter
from ios.tools.audit_ios_nodes import load_android_nodes

ROOT = Path(__file__).resolve().parents[2]
TASK = "刷胜场/金币(beta)"
END = "刷取次数完成"


def plan(catalog, level, count=None, equip=None):
    settings = {"需要刷的关卡": level, "刷金币模式选择": "一直刷胜场/金币"}
    if count is not None:
        settings.update(刷金币模式选择="指定次数", 刷取次数={"刷取次数": str(count)})
    if equip is not None:
        settings["装备街机神器"] = equip
    return catalog.plan(TASK, {"tasks": {TASK: settings}})[0]


class TestGoldCoins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog(ROOT / "assets/interface.json",
                              json.loads((ROOT / "ios/config.json").read_text("utf8")))
        cls.nodes, errors = load_android_nodes()
        assert not errors, errors
        cls.adapter = ResourceAdapter()
        cls.ios = cls.adapter.task_overrides(cls.nodes, Size(1558, 720))

    def test_same_choices_in_normal_runner_and_mxu_overlay(self):
        for level, equip, route in (("埃及一", None, "埃及1_寻找关卡特征"),
                                    ("埃及8", None, "埃及8_定位"),
                                    ("功夫13", "No", "功夫13_定位"),
                                    ("功夫13", "Yes", "功夫13_点击植物")):
            for limit in (None, 1, 3, 999):
                with self.subTest(level=level, equip=equip, limit=limit):
                    job = plan(self.catalog, level, limit, equip)
                    self.assertEqual(job.entry, "刷金币_前置检查")
                    merge_nodes(job.override, self.ios)
                    self.assertEqual(job.override["星系_进入世界"]["next"], [route])
                    counter = route.split("_")[0] + "_次数入口"
                    self.assertEqual(job.override.get(counter, {}).get("max_hit"), limit)
        for n in (0, -1, 1000):
            with self.assertRaises(ValueError):
                plan(self.catalog, "埃及一", n)
        self.assertEqual(self.nodes[END]["body"]["action"], "StopTask")
        self.assertEqual(self.ios[END]["action"], "DoNothing")
        self.assertEqual(self.ios[END]["next"][-1], "定位_在主界面")

    def test_all_paths_keep_original_actions_and_anchors(self):
        for w in (1280, 1558, 1565):
            o = self.adapter.task_overrides(self.nodes, Size(w, 720))
            for k, node in self.nodes.items():
                if "/get_gold_coins/" not in node["source_file"]:
                    continue
                self.assertNotIn(k, self.adapter.blocked_fields)
                body = {**node["body"], **o.get(k, {})}
                for edge in body.get("next", []):
                    dest = edge.removeprefix("[JumpBack]")
                    self.assertTrue(dest in self.nodes or dest in o, (k, dest))
            occupied = set()
            for kind, count in (("仙人掌", 5), ("向日葵", 20), ("原始向日葵", 20)):
                placement = o[f"埃及1_检查{kind}冷却并点击_种植"]
                self.assertEqual(placement["next"][0], "埃及1_胜利")
                action = placement["action"]
                cells = set(map(tuple, action["param"]["custom_action_param"]["ios_points"]))
                self.assertEqual(len(cells), count)
                self.assertTrue(occupied.isdisjoint(cells))
                occupied.update(cells)
            cards = o["埃及1_选择多余植物进行占位"]
            points = cards["action"]["param"]["custom_action_param"]["ios_points"]
            self.assertEqual(cards["max_hit"], len(set(map(tuple, points))))
            self.assertEqual(o["埃及1_滑一下全屏领取金币"]["next"], [SECOND_PASS])
            self.assertEqual(o[SECOND_PASS]["next"][0], "埃及1_胜利")
            self.assertEqual(self.nodes["埃及8_局内_种植仙人掌"]["body"]["custom_action_param"].count("swipe:"), 11)
            self.assertEqual(o["埃及8_下一波"]["recognition"], "TemplateMatch")
            self.assertEqual(o["埃及1_进入到局内"]["all_of"][1], "iOS_埃及1_首三槽可用")
            self.assertEqual(o["埃及1_进入到局内"]["next"][0], "埃及1_胜利")
            self.assertEqual(o["功夫13_下一波"]["roi"], o["埃及8_下一波"]["roi"])
            layout = LayoutProvider().resolve(Size(w, 720), "battle")
            x, y = layout.coords_frame["神器_初始化_神器位置"].as_int_tuple()
            left, top, width, height = o["功夫13_使用街机"]["roi"]
            self.assertTrue(left <= x < left+width and top <= y < top+height)
            self.assertIn("功夫13_结算", o["功夫13_点击加速"]["next"])
            self.assertIn("功夫13_寻找关卡特征", o["功夫13_结算"]["next"])

    def test_kungfu_reacquires_map_marker_after_inertial_scroll(self):
        # A real final swipe moved the giant marker from x=393 to x=340
        # while the old DirectHit retained the stale marker. Reacquire it.
        for w in (1280, 1558):
            o = self.adapter.task_overrides(self.nodes, Size(w, 720))
            node = o["功夫13_进入关卡"]
            self.assertGreaterEqual(o["功夫13_寻找关卡特征"]["post_delay"], 1000)
            self.assertEqual(node["recognition"], "TemplateMatch")
            self.assertIs(node["target"], True)
            self.assertEqual(node["template"], self.nodes["功夫13_寻找关卡特征"]["body"]["template"])
            self.assertNotIn("功夫13_进入关卡", node["next"])
            dx, dy, dw, dh = node["target_offset"]
            for left, centre in ((340, 415), (700, 775)):
                self.assertEqual(left + dx + (176 + dw) // 2, centre)
                self.assertEqual(201 + dy + (112 + dh) // 2, 515)
        self.assertEqual(self.nodes["功夫13_进入关卡"]["body"]["target"], "功夫13_寻找关卡特征")

    def test_map_targets_cover_native_and_center_cropped_frames(self):
        # The phone's plant drawer follows the right edge, not the modal center.
        # A legacy 1280 replay is a center crop, so also keep its shifted button.
        for width, button_x, skull_x in ((1558, 1197, 759), (1280, 1058, 620)):
            overrides = self.adapter.task_overrides(self.nodes, Size(width, 720))
            for node, x, y, w, h in (("功夫13_点击植物", button_x, 668, 66, 31),
                                    ("埃及8_进入关卡", skull_x, 460, 41, 35)):
                left, top, rw, rh = overrides[node]["roi"]
                self.assertTrue(left <= x < x+w <= left+rw <= width, node)
                self.assertTrue(top <= y < y+h <= top+rh <= 720, node)

    def test_arcade_taps_require_battle_and_exclude_spend_prompts(self):
        blocked = "iOS_功夫13_拦截消耗提示"
        tap = "功夫13_点击n次屏幕"
        self.assertEqual(self.ios["功夫13_使用街机"]["next"], [blocked, tap])
        self.assertEqual(self.ios[blocked]["action"], "DoNothing")
        self.assertEqual(self.ios[blocked]["next"], [])
        self.assertNotIn("确认", "|".join(self.ios[blocked]["expected"]))
        active = {**self.nodes[tap]["body"], **self.ios[tap]}
        self.assertEqual(active["recognition"], "And")
        self.assertEqual(active["all_of"], ["功夫13_识别加速", "通用_重开_暂停"])
        self.assertEqual(active["repeat"], 100)

    def test_kungfu_requires_map_title_and_recognizes_loss_before_next_wave(self):
        start = self.ios["功夫13_开始战斗"]
        self.assertEqual(start["all_of"][start["box_index"]]["expected"], ["^开始战斗$"])
        self.assertEqual(start["all_of"][1]["expected"], ["^功夫世界-第13天$"])
        self.assertNotIn("功夫13_进入关卡", self.ios["功夫13_进入关卡"]["next"])
        close = self.ios["功夫13_神器强化_返回"]["all_of"]
        self.assertIn("iOS_功夫13_街机详情", close)
        self.assertIn("get_gold_coins/街机神器_打勾.png", close[-1]["template"])
        fail = "iOS_功夫13_失败"
        result = self.ios["功夫13_点击加速"]["anchor"]["下一个动作"]
        for key in ("功夫13_点击加速", "功夫13_下一波", result):
            self.assertEqual(self.ios[key]["next"][:2], [fail, "功夫13_结算"])
        self.assertEqual(self.ios[fail]["next"], [])
        self.assertEqual(self.ios[fail]["action"], "DoNothing")
        self.assertEqual([c["expected"] for c in self.ios[fail]["all_of"]], [["^返回地图$"], ["^再试一次$"]])

    def test_native_replay(self):
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m",
                               "ios.tests.test_gold_coins", "--native"],
                              cwd=ROOT, text=True, encoding="utf8", capture_output=True, timeout=90)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2500:] + proc.stdout[-1500:])
        self.assertIn("COIN_REPLAY_OK", proc.stdout)


def replay():
    """Run recognition from the real resource. No USB, AgentServer or game input."""
    import maa
    from maa.controller import CustomController
    from maa.define import LoggingLevelEnum
    from maa.library import Library
    from maa.resource import Resource
    from maa.tasker import Tasker
    import numpy as np
    from PIL import Image

    class Offline(CustomController):
        def connect(self): return True
        def request_uuid(self): return "offline"
        frame = np.zeros((720, 1558, 3), dtype=np.uint8)
        def screencap(self): return self.frame.copy()

    Library.open(Path(maa.__file__).parent / "bin", agent_server=False)
    Tasker.set_stdout_level(LoggingLevelEnum.Off)
    resource = Resource()
    resource.use_cpu()
    assert resource.post_bundle(ROOT / "assets/resource").wait().succeeded
    ctrl = Offline()
    ctrl.set_screenshot_use_raw_size(True)
    assert ctrl.post_connection().wait().succeeded
    tasker = Tasker()
    assert tasker.bind(resource, ctrl)
    nodes, errors = load_android_nodes()
    assert not errors, errors
    folder = ROOT / "ios/tests/fixtures/replay"
    for sample, expected in (("board", True), ("victory", False), ("map", False)):
        with Image.open(folder / ("egypt8-" + sample + ".png")) as picture:
            frame = np.ascontiguousarray(np.asarray(picture.convert("RGB"))[:, :, ::-1])
        assert resource.override_pipeline(ResourceAdapter().task_overrides(nodes, Size(frame.shape[1], 720)))
        for name in ("埃及8_进入关卡", "功夫13_点击植物"):
            rec = resource.get_node_object(name).recognition
            data = tasker.post_recognition(rec.type, rec.param, frame).wait().get()
            hit = bool(data and data.nodes and data.nodes[-1].recognition.hit)
            assert hit == (sample == "map"), (sample, name, hit)
        for name in ("埃及8_进入到局内", "埃及8_开始战斗(局内)", "埃及1_检查仙人掌冷却并点击",
                     "iOS_埃及1_首三槽可用", "埃及1_进入到局内"):
            rec = resource.get_node_object(name).recognition
            data = tasker.post_recognition(rec.type, rec.param, frame).wait().get()
            hit = bool(data and data.nodes and data.nodes[-1].recognition.hit)
            assert hit == (expected and name != "埃及1_进入到局内"), (sample, name, hit)

    # On iOS each pickup takes long enough that the normal sunflower is
    # ready again on every pass. Replay the three observed slot positions,
    # retaining the real card matchers and next lists (not the game actions).
    cactus, normal, primal = [f"埃及1_检查{kind}冷却并点击"
                              for kind in ("仙人掌", "向日葵", "原始向日葵")]
    pickup = "埃及1_滑一下全屏领取金币"
    start = SECOND_PASS
    plant = "_种植"
    overlay = ResourceAdapter().task_overrides(nodes, Size(1558, 720))
    assert overlay[primal]["order_by"] == "Score"
    assert resource.override_pipeline(overlay)
    harness = {name: dict(action="DoNothing", pre_delay=0, post_delay=0, timeout=1200)
               for name in (start, cactus, normal, primal, cactus + plant, normal + plant, primal + plant, pickup)}
    harness[pickup]["next"] = []
    for ready in ((cactus, normal, primal), (normal, primal), (cactus, primal),
                  (normal,), (cactus, normal)):
        frame = np.zeros((720, 1558, 3), dtype=np.uint8)
        for name, x, y in ((primal, 104, 91), (cactus, 101, 164), (normal, 104, 233)):
            if name not in ready and not (name == primal and ready == (cactus, normal)):
                continue
            with Image.open(ROOT / "assets/resource/image" / nodes[name]["body"]["template"][0]) as card:
                frame[y:y+card.height, x:x+card.width] = np.asarray(card.convert("RGB"))[:, :, ::-1]
        if ready == (cactus, normal):
            # An unavailable/dimmed primal; the ordinary flower is a distractor.
            frame[91:149, 104:169] //= 2
        ctrl.frame = frame
        job = tasker.post_task(start, harness).wait()
        trace = [item.name for item in job.get().nodes]
        expected = [start] + [node for name in ready for node in (name, name + plant)] + [pickup]
        assert job.succeeded and trace == expected, (ready, trace)
    ctrl.frame.fill(0)

    # Use the actual Maa max_hit machinery. Only replace the game itself and
    # the final home recognition; keep the PI counter and completion edges.
    cat = Catalog(ROOT / "assets/interface.json", json.loads((ROOT / "ios/config.json").read_text("utf8")))
    for level, prefix in (("埃及一", "埃及1"), ("功夫13", "功夫13"), ("埃及8", "埃及8")):
        config = plan(cat, level, 2).override
        head = prefix + ("_重置所有偏移" if prefix == "埃及1" else "_寻找关卡特征")
        counter = prefix + "_次数入口"
        home = "定位_在主界面"
        config[head] = dict(recognition="DirectHit", action="DoNothing", pre_delay=0, post_delay=0)
        config[counter].update(next=[head], pre_delay=0, post_delay=0)
        config[home] = dict(recognition="DirectHit")
        job = tasker.post_task(head, config).wait()
        trace = [item.name for item in job.get().nodes]
        assert job.succeeded and trace == [head, counter, head, counter, head, END, home], trace
    print("COIN_REPLAY_OK")


if __name__ == "__main__":
    if "--native" in sys.argv:
        replay()
    else:
        unittest.main()

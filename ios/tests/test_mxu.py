"""Regression cases for the Windows iOS package. No live device or personal jobset."""
import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ios import device
from ios.geometry import CoordinateProvider, LayoutProvider, Size
from ios.interface import Catalog, merge_nodes
from ios.resource_adapter import ResourceAdapter
from ios.task_outcomes import evaluate_task_outcome, TaskOutcome, sign_calendar_checked
from ios.tools.audit_ios_nodes import load_android_nodes

ROOT = Path(__file__).resolve().parents[2]


class MxuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog(ROOT / "assets/interface.json",
                              json.loads((ROOT / "ios/config.json").read_text(encoding="utf-8")))
        cls.nodes, errors = load_android_nodes()
        if errors:
            raise ValueError(errors)
        cls.adapter = ResourceAdapter()
        cls.overrides = cls.adapter.task_overrides(cls.nodes, Size(1558, 720))

    def test_usb_identity(self):
        ctrl = SimpleNamespace(connected=True, uuid="a", info={"udid": "a", "type": "ios"})
        with patch.object(device, "devices", return_value=["a", "b"]):
            with self.assertRaises(RuntimeError):
                device.verify_usb_target(ctrl, {})
            self.assertEqual(device.verify_usb_target(ctrl, {"ios": {"udid": "a"}}), "a")
        for available in ([], ["b"]):
            with self.subTest(available=available), patch.object(device, "devices", return_value=available):
                with self.assertRaises(RuntimeError):
                    device.verify_usb_target(ctrl, {})
        ctrl.connected = False
        with self.assertRaises(RuntimeError):
            device.verify_usb_target(ctrl, {})

    def test_task_and_preset_coverage(self):
        self.assertEqual(len(self.catalog.tasks), 19)
        self.assertEqual(len(self.catalog.presets), 3)
        for name in (*self.catalog.tasks, *self.catalog.presets):
            for t in self.catalog.plan(name, {}):
                self.assertIn(t.entry, self.nodes)
        for w in (1280, 1558, 1565):
            translated = self.adapter.task_overrides(self.nodes, Size(w, 720))
            missing = self.adapter.audit_task_overrides(list(self.nodes), self.nodes, translated)
            gaps = {item["node"] for item in missing}
            self.assertNotIn("导航_进入星系", gaps)
            self.assertEqual(translated["导航_进入星系"]["target"], [round(w/2 - min(1, w/1558)), 374])
            for item in missing:
                self.assertNotIn("roi", item["missing_fields"])
                self.assertEqual(self.nodes[item["node"]]["body"].get("recognition", "DirectHit"), "DirectHit")
            self.assertFalse(translated["iOS_无尽_开始战斗变灰补位"]["enabled"])
            self.assertNotIn("enabled", translated["无尽补给_使用金币查看"])
            self.assertNotIn("duration", translated.get("滑回最顶上", {}))

    def test_palace_duel_routes_preserve_pi_options(self):
        relevant = {k for k, node in self.nodes.items()
                    if any(tag in node["source_file"].casefold() for tag in ("/secret_realm/", "/pair_duel/"))}
        self.assertGreaterEqual(len(relevant), 187)
        available = self.nodes.keys() | self.overrides.keys()
        for name in relevant:
            body = {**self.nodes[name]["body"], **self.overrides.get(name, {})}
            for edge in body.get("next", []):
                if not edge.startswith("[Anchor]"):
                    self.assertIn(edge.removeprefix("[JumpBack]"), available, name)
                if name.startswith("地宫"):
                    self.assertNotIn("通用_重开", edge, name)
        for option in self.catalog.options.values():
            for case in option.get("cases", []):
                for name, patch in case.get("pipeline_override", {}).items():
                    if name in relevant:
                        self.assertFalse(self.overrides.get(name, {}).keys() & patch.keys(), name)

    def test_palace_checkpoint_selects_original_deck_without_restart(self):
        o = self.overrides
        for i in (1, 2):
            prefix = f"地宫{i}无尽_"
            key = f"iOS_地宫{i}_选阵"
            self.assertEqual(o[prefix + "检查天数_清空卡牌"]["action"], "DoNothing")
            self.assertEqual(o[prefix + "无尽模式"]["anchor"][key], prefix + "识别_开始战斗")
            for progress in (0, 1, 2, 9, 10, 100, 164, 999):
                hits = []
                for phase in ("前期", "后期"):
                    node = o[key + "_" + phase]
                    prompt, check = node["all_of"]
                    self.assertEqual(prompt, "iOS_地宫_进入提示")
                    if re.fullmatch(check["expected"][0], f"当前进度：{progress}关"):
                        hits.append(node["anchor"][key])
                self.assertEqual(hits, [prefix + ("切换配置" if progress >= 2 else "第一关_清空卡牌")])

    def test_palace_reuses_endless_grid_and_five_column_picker(self):
        layout = LayoutProvider()
        size = Size(1558, 720)
        coords = CoordinateProvider.resolve_coords(layout.resolve(size, "battle"))
        # Ground tile edges measured on s1415, before the first plant appears.
        xs = [597, 694, 782, 878, 967, 1062, 1152, 1246, 1334, 1429]
        ys = [102, 216, 320, 435, 541, 648]
        for col in range(1, 10):
            for row in range(1, 6):
                x, y = coords[f"种植物_初始化_格子{col}_{row}"]
                self.assertGreaterEqual(min(x-xs[col-1], xs[col]-x, y-ys[row-1], ys[row]-y), 33)
        picker = layout.resolve(size, "selection")
        x, y, w, h = picker.rois_frame["select_search_roi"].as_int_tuple()
        self.assertLessEqual(x, 230)
        self.assertGreaterEqual(x+w, 816)
        self.assertLessEqual(y, 409)
        self.assertGreaterEqual(y+h, 645)

    def test_palace_next_deck_requires_battle_in_same_palace(self):
        def result(*nodes):
            return evaluate_task_outcome("时空秘境(beta)", "时空秘境_前置检查",
                                         framework_ok=True, executed_nodes=nodes)["business_status"]

        deck = "地宫1无尽_识别_开始战斗"
        self.assertEqual(result(deck), TaskOutcome.UNCONFIRMED)
        self.assertEqual(result("地宫2_后期_组合动作_后期", deck), TaskOutcome.UNCONFIRMED)
        self.assertEqual(result("地宫1_后期_组合动作", deck), TaskOutcome.PARTIAL)

    def test_interrupted_palace_and_duel(self):
        action = "地宫2_后期_组合动作_后期"
        deck = "地宫2无尽_识别_开始战斗"
        out = evaluate_task_outcome("时空秘境(beta)", "时空秘境_前置检查", framework_ok=True,
                                    executed_nodes=[action], reco_hits=[action, deck])
        self.assertEqual(out["business_status"], TaskOutcome.PARTIAL)
        out = evaluate_task_outcome("双人对决", "双人对决_前置检查", framework_ok=True,
                                    executed_nodes=["识别成功，启动！", "突发情况处理", "关闭任务"])
        self.assertEqual(out["completion_rule"], "duel_match_interrupted")

    def test_explore_west_click_and_selected_label_follow_ocr_box(self):
        name = "植物探险_点击西部/功夫"
        for width in (1280, 1558):
            overrides = self.adapter.task_overrides(self.nodes, Size(width, 720))
            node = overrides[name]
            # The OCR label moves with the list. The icon sits above its centre.
            dx, dy, dw, dh = node["target_offset"]
            for w, h in ((136, 42), (137, 39)):
                self.assertTrue(38 <= dx < dx + w + dw <= 100)
                self.assertTrue(-45 <= dy < dy + h + dh <= -8)
            selected, retry = node["next"]
            self.assertEqual((retry, node["max_hit"]), (name, 2))
            self.assertEqual(overrides[selected]["roi"], name)
            self.assertEqual(overrides[selected]["recognition"], "ColorMatch")
            self.assertEqual(overrides[selected]["next"], [])
            self.assertGreaterEqual(node["post_delay"], 500)

    def test_penny_targets_are_inside_icons_and_menu_can_reopen(self):
        shop, chest = "潘妮秘宝_点击商店", "潘妮秘宝_点击秘宝"
        for name, (x, y, w, h), (left, top, right, bottom) in (
            (shop, (840, 663, 61, 33), (850, 620, 892, 658)),
            (chest, (628, 231, 61, 47), (640, 220, 681, 255)),
        ):
            node = self.overrides[name]
            dx, dy, dw, dh = node["target_offset"]
            self.assertTrue(left <= x + dx < x + dx + w + dw <= right)
            self.assertTrue(top <= y + dy < y + dy + h + dh <= bottom)
            self.assertNotIn("target", node)  # retain TemplateMatch as the anchor
            self.assertGreaterEqual(node["post_delay"], 700)
        self.assertEqual(self.overrides[chest]["next"], ["潘妮秘宝_普通宝物", chest, shop])

    def test_spend_source_and_switches(self):
        task = "植物探险(beta)"
        for source, yes, no in [("免广告卡", "用卡", "用钻"), ("使用钻石", "用钻", "用卡")]:
            for enabled in (False, True):
                values = {"选择探险植物": "玉米投手", "使用免广告/钻石": "Yes", "探险消耗来源": [source],
                          "立即完成": "Yes" if enabled else "No", "增加次数": "Yes" if enabled else "No"}
                plan = self.catalog.plan(task, {"tasks": {task: values}})[0]
                merge_nodes(plan.override, self.overrides)
                def active(k):
                    key = "植物探险_" + k
                    return plan.override.get(key, {}).get("enabled", self.nodes[key]["body"].get("enabled", True))
                self.assertEqual(active("加号1"), enabled)
                self.assertEqual(active("立即完成1"), enabled)
                self.assertTrue(active(yes + "_立即完成"))
                self.assertFalse(active(no + "_立即完成"))
                self.assertFalse(active(no + "_加次数1"))

    def test_manual_sharing_and_save_with_automatic_publication(self):
        for key in ("开始游戏_使用云端进度", "开始游戏_使用本地进度", "开始游戏_存档覆盖",
                    "创意庭院_分享_关闭QQ", "创意庭院_分享_关闭抖音"):
            self.assertFalse(self.overrides[key]["enabled"])
        for key in ("开始游戏_识别进度",
                    "创意庭院_分享_渠道_QQ", "创意庭院_分享_渠道_抖音"):
            gate = self.overrides[key]
            if key.startswith("开始游戏_"):
                self.assertEqual(gate["action"], "DoNothing")
                self.assertEqual(gate["on_error"], ["iOS_人工确认未完成"])
                self.assertEqual(len(gate["next"]), 1)
                self.assertNotIn("确定", gate["next"][0])
            else:
                self.assertEqual(gate["recognition"], "DirectHit")
                self.assertEqual(gate["action"]["param"]["custom_action"], "IOSPickYardShareChannel")
                self.assertEqual(gate["on_error"], ["iOS_分享未确认"])
                self.assertEqual(gate["next"], ["iOS_分享奖励直接出现", "iOS_分享成功", "iOS_分享明确取消"])
                for outcome, confirmation in (
                    ("iOS_分享奖励直接出现", "创意庭院_分享_奖励_确定"),
                    ("iOS_分享成功", "创意庭院_分享_成功_确定"),
                ):
                    node = self.overrides[outcome]
                    self.assertEqual(node["recognition"], "And")
                    self.assertIn(confirmation, node["all_of"])
                    self.assertEqual(node["next"], [confirmation])
            self.assertIn("iPhone", str(gate["focus"]))
        publish = "创意庭院_砸罐子_发布"
        o = self.overrides
        self.assertEqual(o[publish]["expected"], ["^发布$"])
        self.assertEqual(o[publish]["next"], ["iOS_关卡发布成功"])
        self.assertEqual(o["iOS_关卡发布成功"]["next"], ["创意庭院_OCRID"])
        self.assertEqual(o["创意庭院_OCRID"]["next"], [publish + "_确定"])
        for suffix in ("_确定", "_确定2"):
            self.assertTrue(o[publish + suffix]["enabled"])
            self.assertEqual(o[publish + suffix]["recognition"], "And")
        self.assertEqual(o["创意庭院_分享_点关卡并发布"]["action"]["param"]["custom_action"],
                         "ShareClickLevelPublish")
        self.assertNotIn("Shell", str(self.overrides["创意庭院_分享_建关"]))
        self.assertNotIn("enabled", self.overrides["创意庭院_分享_前置检查"])

    def test_yard_name_handoff_and_partial_victory(self):
        title = "创意庭院_选择砸罐子_输入名字"
        self.assertTrue(self.overrides[title]["action"]["param"]["custom_action_param"]["ios_title"])
        self.assertEqual(self.adapter.task_overrides(self.nodes, Size(1280, 720))[title]["action"], "DoNothing")
        def outcome(nodes, hits=()):
            return evaluate_task_outcome("创意庭院", "创意庭院_前置检查",
                                         framework_ok=True, executed_nodes=nodes, reco_hits=hits)
        timeout = outcome([title], ["iOS_人工确认未完成"])
        self.assertEqual(timeout["business_status"], TaskOutcome.BLOCKED)
        self.assertIn("命名", timeout["reason"])
        victory = ["创意庭院_砸罐子_局内_等待结算", "创意庭院_砸罐子_局内_结算"]
        self.assertEqual(outcome(victory)["completion_rule"], "yard_self_test")
        self.assertEqual(outcome([], victory)["business_status"], TaskOutcome.UNCONFIRMED)
        self.assertEqual(outcome(victory + ["创意庭院_游玩_结算", "定位_在主界面"])["business_status"],
                         TaskOutcome.PASS)

    def test_calendar_requires_check_inside_highlight(self):
        from PIL import Image
        import numpy as np
        with Image.open(ROOT / "ios/tests/fixtures/replay/sign-calendar.png") as sample:
            frame = np.asarray(sample.convert("RGB"))[:, :, ::-1].copy()
        self.assertTrue(sign_calendar_checked(frame))
        frame[187:255, 480:550] = 0
        self.assertFalse(sign_calendar_checked(frame))  # other checked days are still visible
        for hits, expected in (([], TaskOutcome.UNCONFIRMED), (["iOS_签到_当日已勾选"], TaskOutcome.PASS)):
            result = evaluate_task_outcome("签到", "签到_前置检查", framework_ok=True,
                executed_nodes=["执行签到", "返回主界面_关闭按钮", "定位_在主界面"], reco_hits=hits)
            self.assertEqual(result["business_status"], expected)

    def test_home_before_action_is_not_completion(self):
        result = evaluate_task_outcome("签到", "签到_前置检查", framework_ok=True,
                                       executed_nodes=["定位_在主界面", "执行签到"])
        self.assertEqual(result["business_status"], TaskOutcome.PARTIAL)
        result = evaluate_task_outcome("签到", "签到_前置检查", framework_ok=True,
                                       executed_nodes=["定位_在主界面"], reco_hits=["执行签到"])
        self.assertEqual(result["business_status"], TaskOutcome.UNCONFIRMED)

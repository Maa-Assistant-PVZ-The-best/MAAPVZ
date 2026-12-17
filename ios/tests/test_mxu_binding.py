"""Regression tests for MXU local binding, calibration evidence and native input gates."""
import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ios import calibration
from ios.geometry import LayoutProvider, Size
from ios.resource_adapter import ResourceAdapter
from ios.task_outcomes import evaluate_task_outcome
from ios.tools.audit_ios_nodes import (load_android_nodes, run_audit, _strip_node_prefix,
                                       EVIDENCE_DIR, write_matrix)

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agent"))
JOBS = ROOT / "ios/tests/fixtures/jobsets"
ENDLESS_ENTRY = "无尽挑战_前置检查_ref"
ENDLESS_EDITOR = "无尽挑战_编辑作业集"


class BindingTests(unittest.TestCase):
    def test_stock_current_selection_is_read_only(self):
        from agent.jobset.engine import load_jobset
        before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in JOBS.glob("*.json")}
        job = load_jobset(jobs_dir=JOBS)
        self.assertEqual(job.code, json.loads((JOBS / "current.json").read_text("utf8"))["code"])
        self.assertEqual(job.source.parent, JOBS)
        self.assertEqual({p: hashlib.sha256(p.read_bytes()).hexdigest() for p in JOBS.glob("*.json")}, before)

    def test_missing_current_and_path_escape_rejected_by_stock_loader(self):
        from agent.jobset.engine import JobSetError, load_jobset
        with tempfile.TemporaryDirectory() as tmp:
            for code in (None, "../current"):
                with self.assertRaises(JobSetError):
                    load_jobset(code, jobs_dir=Path(tmp))

    def test_only_stock_editor_branch_bypasses_device_adaptation(self):
        from ios import runner  # initialize the same controller module path as MXU
        from ios.tasks import is_editor_route
        ctx = Mock()
        for next in ([ENDLESS_EDITOR], [{"name": ENDLESS_EDITOR}]):
            ctx.get_node_data.return_value = {"next": next}
            self.assertTrue(is_editor_route(ctx, ENDLESS_ENTRY))
            self.assertFalse(is_editor_route(ctx, "签到_前置检查"))
        ctx.get_node_data.return_value = {"next": [ENDLESS_EDITOR, "无尽挑战_加载作业集代码"]}
        self.assertFalse(is_editor_route(ctx, ENDLESS_ENTRY))

    def test_agent_guard_and_palace_on_separate_binding(self):
        # Maa AgentServer and native Tasker require different DLL modes.
        subprocess.run([sys.executable, "-X", "utf8", "-c",
                        "from ios.tests.test_mxu_binding import BindingTests; "
                        "t = BindingTests(); t.check_guard(); t.check_palace_transition()"],
                       cwd=ROOT, check=True, timeout=30)

    def check_guard(self):
        from actions.batch_swipe import BatchSwipe
        bs, ctx = BatchSwipe(), Mock()
        ctx.tasker.stopping = False
        with patch.object(bs, "_ios_guard_frame", return_value=object()):
            for result, expected in ((None, "unsafe"), (SimpleNamespace(hit=True), "exit")):
                ctx.run_recognition.return_value = result
                self.assertEqual(bs._ios_protected_group_guard(ctx, None, [], [], ["guard"]), expected)

    def check_palace_transition(self):
        from actions.batch_swipe import BatchSwipe
        bs, ctx = BatchSwipe(), Mock()
        frame = ctx.tasker.controller.post_screencap.return_value.wait.return_value.get.return_value
        argv = SimpleNamespace(node_name="地宫1无尽_第一关_识别双发并种植")
        with patch.object(bs, "_IOS_FRAME_SYNC") as sync:
            for scene, hud, result in (("unknown", False, True), ("selection", True, True),
                                       ("unknown", None, False)):
                sync.return_value = SimpleNamespace(base_scene=scene)
                ctx.run_recognition.return_value = None if hud is None else SimpleNamespace(hit=hud)
                self.assertEqual(bs.run(ctx, argv), result)
                ctx.run_recognition.assert_called_with("iOS_地宫_战斗中", frame)
            ctx.tasker.controller.post_click.assert_not_called()
            ctx.tasker.controller.post_swipe.assert_not_called()

    def test_grid_and_guard_map(self):
        snap = LayoutProvider().resolve(Size(1558, 720), "battle")
        self.assertEqual(snap.guard_roi_map["57,6,73,50"], [142, 12, 85, 48])
        self.assertEqual(snap.guard_roi_map["60,118,57,36"], [145, 118, 60, 36])
        points = {snap.coords_frame[f"种植物_初始化_格子{x}_{y}"].as_int_tuple()
                  for x in range(1, 10) for y in range(1, 6)}
        self.assertEqual(len(points), 45)
        self.assertTrue(all(0 <= x < 1558 and 0 <= y < 720 for x, y in points))


class SceneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nodes, errors = load_android_nodes()
        assert not errors

    def test_yard_routes_and_search_boxes(self):
        for width in (1280, 1558, 1565):
            adapter = ResourceAdapter()
            ov = adapter.task_overrides(self.nodes, Size(width, 720))
            for name, item in self.nodes.items():
                if "/create_yard/" not in item["source_file"]:
                    continue
                body = {**item["body"], **ov.get(name, {})}
                for key in ("next", "on_error", "any_of", "all_of"):
                    refs = body.get(key, [])
                    for ref in [refs] if isinstance(refs, str) else refs:
                        if isinstance(ref, str) and not ref.startswith("[Anchor]"):
                            self.assertIn(_strip_node_prefix(ref), self.nodes.keys() | ov.keys())
                if isinstance(body.get("roi"), list):
                    x, y, w, h = body["roi"]
                    self.assertTrue(0 <= x < x+w <= width and 0 <= y < y+h <= 720, name)
            if "创意庭院_创建关卡_滑动" not in calibration.measured(self.nodes, Size(width, 720)):
                drag = ov["创意庭院_创建关卡_滑动"]
                self.assertNotIn("创意庭院_创建关卡_滑动", adapter.blocked_fields)
                self.assertEqual(drag["begin"][0], drag["end"][0])
                self.assertEqual(drag["begin"][1] - drag["end"][1], 309)
            self.assertEqual(ov["创意庭院_砸罐子_发布"]["action"], "Click")

    def test_nested_rois_match_battle_runtime(self):
        for width in (960, 1040, 1100, 1280, 1558, 1565, 1600):
            size = Size(width, 720)
            snap = LayoutProvider().resolve(size, "battle")
            ov = ResourceAdapter().task_overrides(self.nodes, size)
            for name, point in snap.coords_frame.items():
                if name in self.nodes and name.startswith(("种植物_初始化_", "神器_初始化_")):
                    self.assertEqual(ov[name]["recognition"]["param"]["roi"],
                                     [*point.as_int_tuple(), 1, 1], name)
            for name in ("功夫13_下一波", "Template_机枪", "创意庭院_砸罐子_关卡类型"):
                rec = ov[name]
                x, y, w, h = (rec if "roi" in rec else rec["recognition"]["param"])["roi"]
                self.assertTrue(0 <= x < x+w <= width and 0 <= y < y+h <= 720, name)
            cam = snap.coords_frame
            self.assertLess(cam["神器_初始化_相机复制"].x, cam["神器_初始化_神器位置"].x)
            self.assertGreater(cam["神器_初始化_相机粘贴"].x, cam["神器_初始化_神器位置"].x)

    def test_evidence_tied_to_source_and_device(self):
        size = Size(1558, 720)
        body = {"target": [90, 50], "action": "Click"}
        fields = {"target": [127, 92]}
        for bad in ({"target": [1558, 10]}, {"action": "Click"}, {"target": [12, 12, 0, 14]}):
            with self.assertRaises(ValueError):
                calibration.validate(body, bad, size)
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            doc = dict(frame=[1558, 720], node="test", fields=fields,
                       source=calibration.digest(body), image="ab"*32)
            path = store / f"1558x720-{calibration.digest(doc)}.json"
            path.write_text(json.dumps(doc), encoding="utf8")
            nodes = {"test": {"body": body}}
            self.assertEqual(calibration.measured(nodes, size, store), {"test": fields})
            self.assertFalse(calibration.measured(nodes, Size(1565, 720), store))
            body.update(action="Swipe")
            with self.assertRaises(ValueError):
                calibration.measured(nodes, size, store)

    def test_baseline_does_not_disappear(self):
        records, summary, errors, issues = run_audit(write_files=False, check_upstream=True)
        self.assertFalse(errors or issues)
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "matrix.csv"
            write_matrix(records, report)
            with report.open(encoding="utf-8-sig") as stream:
                rows = list(csv.DictReader(stream))
        self.assertEqual(sum(int(r["pending"]) for r in rows), 394)
        self.assertEqual(sum(bool(r["blocked_fields"]) for r in rows), 114)
        self.assertEqual(sum(bool(r["gate"]) for r in rows), summary["blocked"])
        live = json.loads((EVIDENCE_DIR / "yard_live.json").read_text("utf8"))["node_sha256"]
        for r in rows:
            if r["blocked_fields"] and r["group"] == "A":
                self.assertIn(r["implementation"], ("ios/profiles/measurements", "ios/profiles/scene_mapping.json"))
                self.assertTrue(r["basis"])
                self.assertEqual(r["verification"], "已真机验证" if r["node"] in live else "未真机测试")
        self.assertEqual(summary["blocked"], 0)
        self.assertEqual(summary["by_status"].get("pending-calibration", 0), 0)
        self.assertEqual(len(rows), 402)

    def test_offset_actions_need_an_ios_origin(self):
        adapter = ResourceAdapter()
        ov = adapter.task_overrides(self.nodes, Size(1558, 720))
        for name in ("埃及1_检查仙人掌冷却并点击_种植", "埃及1_选择多余植物进行占位",
                     "序列检查_查找植物_寻找多余植物进行占位"):
            self.assertNotIn(name, adapter.blocked_fields)
            param = ov[name]["action"]["param"]["custom_action_param"]
            self.assertEqual(param["ios_points"][0], [param["initial_x"], param["initial_y"]])
            if name.endswith("种植"):
                self.assertEqual(param["ios_points"], [[641, y] for y in (158, 267, 376, 485, 594)])
            else:
                self.assertEqual(len(set(map(tuple, param["ios_points"]))), 15)
                self.assertEqual(param["ios_points"][-1], [763, 593])
        self.assertNotIn("埃及8_选择多余植物进行占位", adapter.blocked_fields)

    def test_selection_swipes_require_header_and_evidence(self):
        adapter = ResourceAdapter()
        ov = adapter.task_overrides(self.nodes, Size(1558, 720))
        for name in ("埃及1_滑动", "埃及1_滑回最顶上"):
            self.assertEqual(ov[name]["recognition"], "OCR")
            self.assertEqual(ov[name]["expected"], ["选择你的植物"])
            self.assertEqual((ov[name]["duration"], ov[name]["repeat"]), (350, 1))
            self.assertNotIn(name, adapter.blocked_fields)
        other = adapter.task_overrides(self.nodes, Size(1565, 720))
        self.assertNotIn("埃及1_滑动", adapter.blocked_fields)
        self.assertEqual(other["埃及1_滑动"]["recognition"], "OCR")

    def test_mapped_geometry_and_coin_paths(self):
        import copy
        before = copy.deepcopy(self.nodes)
        for width in (960, 1040, 1100, 1280, 1558, 1565, 1600):
            a = ResourceAdapter()
            o = a.task_overrides(self.nodes, Size(width, 720))
            self.assertFalse(a.blocked_fields)
            self.assertFalse(a.audit_task_overrides(list(self.nodes), self.nodes, o))
            self.assertEqual(len(a.mapping_basis), 127)
            for name in a.mapping_basis:
                for field in ("target", "roi", "begin", "end"):
                    v = o[name].get(field)
                    if isinstance(v, list):
                        x, y, w, h = v if len(v) == 4 else v + [1, 1]
                        self.assertTrue(0 <= x < x+w <= width and 0 <= y < y+h <= 720,
                                        (name, field, v, width))
                for x, y in (o[name].get("action", {}).get("param", {})
                             .get("custom_action_param", {}).get("ios_points", [])):
                    self.assertTrue(0 < x < width and 0 < y < 720)
            coin = "埃及1_滑一下全屏领取金币"
            first, second = o[coin], o[calibration.SECOND_PASS]
            self.assertEqual(first["next"], [calibration.SECOND_PASS])
            self.assertEqual(second["next"], self.nodes[coin]["body"]["next"])
            for group in (first, second):
                self.assertEqual([s["contact"] for s in group["swipes"]], list(range(5)))
                for swipe in group["swipes"]:
                    self.assertTrue(0 < swipe["begin"][0] < swipe["end"][0] < width)
            self.assertEqual(len({s["begin"][1] for s in first["swipes"] + second["swipes"]}), 10)
        self.assertEqual(before, self.nodes)

    def test_unregistered_fixed_click_is_not_silently_projected(self):
        a = ResourceAdapter()
        n = {**self.nodes, "Unreviewed": {"body": {"action": "Click", "target": [1, 1]}}}
        o = a.task_overrides(n, Size(1558, 720))
        self.assertIn("Unreviewed", a.blocked_fields)
        self.assertNotIn("target", o.get("Unreviewed", {}))

    def test_yard_and_arena_device_anchors(self):
        o = ResourceAdapter().task_overrides(self.nodes, Size(1558, 720))
        challenge = o["创意庭院_点击输入_搜索_选择关卡_挑战"]["next"]
        self.assertIn("iOS_庭院_通关条件", challenge)
        self.assertIn("创意庭院_游玩_等待结算", o["iOS_庭院_通关条件"]["next"])
        self.assertEqual(o["创意庭院_游玩_结算"]["any_of"][0]["expected"], ["^返回地图$"])
        for name in ("砸罐子_局内_点罐子", "游玩_点罐子", "分享_挑战_点罐子"):
            x, y, w, h = o["创意庭院_" + name]["roi"]
            self.assertTrue(x <= 1456 and x+w >= 1509 and y <= 123 and y+h >= 597)
        for i in (1, 2):
            prefix = f"地宫{i}无尽_"
            for key, px, py in [("无尽模式", 1254, 661), ("检查天数_清空卡牌", 142, 674),
                                ("点击开始战斗", 1438, 674)]:
                x, y, w, h = o[prefix + key]["roi"]
                self.assertTrue(x <= px < x+w and y <= py < y+h)
        deck = ["取消一号位植物", "取消二号位植物", "取消三四号位植物(三阶植物任务)1",
                "取消三四号位植物(三阶植物任务)2", "取消五六号位植物(五阶植物任务)1",
                "取消五六号位植物(五阶植物任务)2"]
        self.assertEqual([o[k]["target"] for k in deck], [[205, 120 + i*76] for i in range(6)])
        self.assertNotEqual(o["双人对决_识别一号位是否满足"]["roi"][0],
                            o["埃及1_检索阵容完整性"]["roi"][0])

    def test_duel_board_and_result(self):
        ov = ResourceAdapter().task_overrides(self.nodes, Size(1558, 720))
        for key, pt in [("放置远程一号位植物1", [143, 174]), ("放置二号位植物1", [241, 174]),
                        ("升级", [225, 108]), ("放一号位僵尸", [143, 375]),
                        ("放置巨人位僵尸", [241, 558])]:
            self.assertEqual(ov[key]["target"], pt)
        for key in ("放置远程一号位植物2", "放置近战一号位植物2", "放置二号位植物2",
                    "三阶任务植物2", "五阶任务植物4"):
            x, y, w, h = ov[key]["target"]
            self.assertTrue(594 <= x < x+w <= 1426 and 177 <= y < y+h <= 254)
        for result in ("胜利", "失败"):
            self.assertIn("判断游戏是否" + result, ov["游戏" + result]["all_of"])
        out = evaluate_task_outcome("双人对决", "双人对决_前置检查", framework_ok=True,
                                    executed_nodes=["判断游戏是否失败", "游戏失败"], reco_hits=["游戏胜利"])
        self.assertEqual(out["completion_rule"], "duel_lost")
        self.assertEqual(out["business_status"], "FAILED")

    def test_previous_season_reward_precedes_lobby(self):
        ov = ResourceAdapter().task_overrides(self.nodes, Size(1558, 720))
        reward, lobby = "iOS_无尽_上期挑战奖励", "无尽挑战_点击开始挑战"
        for source in ("无尽挑战_点击竞技", "无尽挑战_点击无尽挑战"):
            edges = ov[source]["next"]
            self.assertEqual(edges[edges.index(lobby) - 1], reward)
            self.assertEqual([n for n in edges if n != reward], self.nodes[source]["body"]["next"])
        self.assertEqual(ov[reward]["max_hit"], 1)
        self.assertEqual(ov[reward]["next"], [lobby])
        for node in (reward, lobby):
            self.assertEqual(ov[node]["recognition"], "And")
            self.assertEqual(ov[node]["all_of"][-1]["recognition"], "ColorMatch")

    def test_measured_yard_state(self):
        adapter = ResourceAdapter()
        ov = adapter.task_overrides(self.nodes, Size(1558, 720))
        swipe = "创意庭院_创建关卡_滑动"
        self.assertNotIn(swipe, adapter.blocked_fields)
        self.assertEqual([ov[swipe][k] for k in ("begin", "end", "duration", "repeat")],
                         [[869, 535], [869, 226], 350, 1])
        self.assertEqual(ov["创意庭院_点击搜索"]["roi"], [1067, 148, 119, 46])
        button = ov["创意庭院_选择砸罐子_确定"]
        self.assertEqual(button["recognition"], "And")
        ocr, color, tick = button["all_of"]
        self.assertEqual(tick["roi"], [748, 405, 61, 53])
        self.assertEqual(tick["recognition"], "ColorMatch")
        self.assertEqual(ocr["roi"], color["roi"])
        self.assertEqual((ocr["recognition"], color["recognition"]), ("OCR", "ColorMatch"))
        self.assertGreater(color["count"], 0)

    def test_victory_before_advance_requires_current_battle(self):
        enter, title, advance = "无尽挑战_进入到局内", "无尽局内_恭喜过关", "无尽局内_继续挑战"
        def outcome(hits, ok=True, blocked=0):
            return evaluate_task_outcome("无尽挑战(beta)", ENDLESS_ENTRY, framework_ok=ok,
                executed_nodes=[enter, advance], reco_hits=hits,
                unadapted_blocked_count=blocked)["business_status"]
        good = [enter, title, advance, advance]
        self.assertEqual(outcome(good), "PARTIAL")
        for hits in ([title, advance], [enter, advance], [*good, enter, advance], [enter, advance, title]):
            self.assertEqual(outcome(hits), "FAILED")
        self.assertEqual(outcome(good, False), "FAILED")
        self.assertEqual(outcome(good, blocked=1), "FAILED")

    def test_endless_cannot_hide_a_blocked_touch(self):
        result = evaluate_task_outcome("无尽挑战(beta)", ENDLESS_ENTRY, framework_ok=True,
            executed_nodes=["无尽挑战_完成"], unadapted_blocked_count=1)
        self.assertEqual(result["completion_rule"], "safety_gate_block")

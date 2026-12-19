import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


if __name__ != "__main__":
    class RankedSquadStockTests(unittest.TestCase):
        def test_ranked_adapter_in_agent_process(self):
            proc = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", __file__, "-v"], cwd=ROOT,
                capture_output=True, timeout=30, encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    from types import SimpleNamespace
    from unittest.mock import Mock, patch
    import numpy as np

    sys.path[:0] = [str(ROOT), str(ROOT / "agent"), str(ROOT / "agent" / "select_plant")]
    import custom_select_plant as pick
    from jobset import runtime

    class SelectionGeometryTests(unittest.TestCase):
        def test_cancel_slot_uses_selection_geometry_without_android_fallback(self):
            from ios.geometry import CoordinateProvider, LayoutProvider, Size
            cfg = CoordinateProvider.build_runtime_payload(LayoutProvider().resolve(Size(1558, 720), "selection"))
            with patch.object(pick, "_load_ios_runtime_cfg", return_value=cfg):
                xy = pick.SelectPlants._load_coords_slot_xy()
                self.assertEqual(xy[2], [151, 259])
                cfg["coords"]["选卡_取消_槽3"] = [145, 263]
                self.assertEqual(pick.SelectPlants._load_coords_slot_xy()[2], [145, 263])
                cfg["rois"].pop("selection_deck_slot_4")
                self.assertIsNone(pick.SelectPlants._load_coords_slot_xy())

    class RankedSquadStockTests(unittest.TestCase):
        def setUp(self):
            self.action = pick.SelectPlants()
            self.image = np.zeros((720,1558,3), dtype=np.uint8)
            self.rois = {"selection_deck_slot_1": [90,77,122,80],
                         "start_battle_roi": [1338,647,201,59]}
            self.expected = {"1": "超级机枪射手"}
            self.click = Mock()
            self.click.return_value.wait.return_value.succeeded = True
            self.ctx = SimpleNamespace(tasker=SimpleNamespace(controller=SimpleNamespace(post_click=self.click)))
            self.action._screen = Mock(return_value=self.image)
            self.action._stopped = Mock(return_value=False)
            self.action._start_btn_is_dimmed = Mock(return_value=False)
            self.action._ocr_roi_text = Mock(return_value="开始战斗")

        @patch.object(pick, "_load_ios_runtime_cfg")
        def test_partial_ranked_squad_does_not_click_even_if_button_enabled(self, cfg):
            cfg.return_value = {"rois": self.rois}
            self.action._slot_score = Mock(return_value=0.4)
            with patch.object(pick.time, "sleep"):
                self.assertFalse(self.action._verify_squad_and_start(self.ctx, None, {"预期槽位": self.expected}))
            self.assertEqual(self.action._screen.call_count, 2)
            self.click.assert_not_called()

        @patch.object(pick, "_load_ios_runtime_cfg")
        def test_correct_slots_and_fresh_button_click_once(self, cfg):
            cfg.return_value = {"rois": self.rois}
            self.action._slot_score = Mock(return_value=0.96)
            self.assertTrue(self.action._verify_squad_and_start(self.ctx, None, {"预期槽位": self.expected}))
            self.click.assert_called_once_with(1438,676)

        def test_red_stock_zero_rejected_not_white_training_counter(self):
            self.action._slot_score = Mock(return_value=0.97)
            self.action._ocr_roi_text = Mock(return_value="0")
            self.assertEqual(self.action._squad_slot_errors(self.ctx, self.image, self.rois, self.expected), [])
            self.action._ocr_roi_text.assert_not_called()
            self.image[125:151,95:128] = [0,0,230]
            errors = self.action._squad_slot_errors(self.ctx, self.image, self.rois, self.expected)
            self.assertIn("次数已归零", errors[0])

        def test_ranked_deck_keeps_index_keys_and_generic_filler_disabled(self):
            table = SimpleNamespace(eff_squad=lambda boss: 2,
                                    eff_slots=lambda boss: {"8": "粉丝心叶兰"} if boss else {"1": "三叶草"})
            with patch.dict("os.environ", {"MAAPVZ_IOS_RUNTIME_CONFIG": "runtime.json", "MAAPVZ_IOS_STOCK_EXPERIMENT": "1"}):
                r = runtime._ios_squad_slots_override(table, True, False)
                self.assertEqual(r[runtime.NODE_BATTLE_START]["custom_action_param"]["预期槽位"], {"8": "粉丝心叶兰"})
                self.assertFalse(r["iOS_无尽_开始战斗变灰补位"]["enabled"])
                training = runtime._ios_squad_slots_override(table, True, True)
                self.assertNotIn("自动重建编队", training[runtime.NODE_BATTLE_START]["custom_action_param"])
            with patch.dict("os.environ", {"MAAPVZ_IOS_RUNTIME_CONFIG": "runtime.json"}, clear=True):
                regular = runtime._ios_squad_slots_override(table, False, False)
                self.assertNotIn(runtime.NODE_BATTLE_START, regular)
                self.assertFalse(regular["iOS_无尽_开始战斗变灰补位"]["enabled"])
            with patch.dict("os.environ", {}, clear=True):
                self.assertEqual(runtime._ios_squad_slots_override(table, True, False), {})

    class RecoveryTests(RankedSquadStockTests):
        def test_exact_rebuild_uses_verified_tab_and_no_filler(self):
            from dataclasses import dataclass
            from unittest.mock import call

            @dataclass
            class RunArgs:
                custom_action_param: dict

            first, plants, cleared = object(), object(), object()
            self.action._screen.side_effect = [first, plants, cleared]
            rois = dict(self.rois, selection_picker_title=[1,1,1,1],
                        selection_squad_title=[2,2,2,2], selection_plant_tab_text=[830,480,56,49],
                        selection_plant_filter=[4,4,4,4], clear_cards_roi=[108,658,82,32])
            def texts(_ctx,img,roi):
                if roi == rois["selection_picker_title"]: return "选择你的植物"
                if roi == rois["selection_squad_title"] and img is first: return "植物编队"
                if roi == rois["selection_plant_filter"] and img in (plants, cleared): return "筛选"
                if roi == rois["clear_cards_roi"] and img is plants: return "清空卡牌"
                return ""
            self.action._ocr_roi_text = texts
            self.action.run = Mock(return_value=SimpleNamespace(success=True))
            with patch.object(pick.time, "sleep"):
                self.assertTrue(self.action._rebuild_ranked_squad(self.ctx, RunArgs({}), self.expected, rois))
            self.assertEqual(self.click.call_args_list, [call(858,504), call(149,674)])
            pm = self.action.run.call_args.args[1].custom_action_param
            self.assertEqual(pm["植物列表"], ["超级机枪射手"])
            self.assertFalse(pm["占位填充"])
            self.assertTrue(pm["必须精确选卡"])

        def test_misplaced_card_rebuilds_then_uses_fresh_verified_slots(self):
            self.action._squad_slot_errors = Mock(side_effect=[
                ["槽1 缺卡、错位"], ["槽1 缺卡、错位"], [],
            ])
            self.action._rebuild_ranked_squad = Mock(return_value=True)
            with patch.object(pick, "_load_ios_runtime_cfg", return_value={"rois": self.rois}), patch.object(pick.time, "sleep"):
                self.assertTrue(self.action._verify_squad_and_start(self.ctx, None, {
                    "预期槽位": self.expected, "自动重建编队": True,
                }))
            self.action._rebuild_ranked_squad.assert_called_once()
            self.click.assert_called_once_with(1438,676)

        def test_used_card_missing_after_bounded_rebuild_does_not_start(self):
            self.action._squad_slot_errors = Mock(return_value=["槽1 缺卡、错位"])
            self.action._rebuild_ranked_squad = Mock(return_value=False)
            with patch.object(pick, "_load_ios_runtime_cfg", return_value={"rois": self.rois}), patch.object(pick.time, "sleep"):
                self.assertFalse(self.action._verify_squad_and_start(self.ctx, None, {
                    "预期槽位": self.expected, "自动重建编队": True,
                }))
            self.action._rebuild_ranked_squad.assert_called_once()
            self.click.assert_not_called()

        def test_shifted_same_named_used_plant_can_start_without_unused_card(self):
            from endless_slot_bindings import apply, commit
            key = "无尽挑战_进入到局内_boss"
            source = "sleep:14;swipe:种植物_初始化_第八个槽位,格子7_4,80;sleep:0.5"
            self.action._squad_slot_errors = Mock(side_effect=lambda c,im,r,deck:
                [] if deck == {"6": "粉丝心叶兰"} else ["缺卡、错位"])
            self.action._rebuild_ranked_squad = Mock()
            argv = SimpleNamespace(task_detail=SimpleNamespace(task_id=209))
            try:
                with patch.object(pick, "_load_ios_runtime_cfg", return_value={"rois": self.rois}), patch.object(pick.time, "sleep"):
                    self.assertTrue(self.action._verify_squad_and_start(self.ctx, argv, {
                        "预期槽位":{"1":"没用到的植物","8":"粉丝心叶兰"},
                        "自动重建编队":True,"卡位映射动作":{key:source},
                    }))
                self.assertEqual(apply(209,key,source), source.replace("第八个槽位","第六个槽位"))
                self.assertIsNone(apply(209,key,source.replace("sleep:14","sleep:20")))
                self.assertEqual(apply(210,key,source),source)
                self.action._rebuild_ranked_squad.assert_not_called()
                self.click.assert_called_once()
            finally:
                commit(None, {}, {})


    unittest.main()

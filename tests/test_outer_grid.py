"""回放无尽局外选卡的卡片行列与勾选识别。"""

# 模型：GPT-6，思考强度：未知
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np
from maa.agent.agent_server import AgentServer


ROOT = Path(__file__).resolve().parents[1]
with (
    patch.object(sys, "path", [str(ROOT), str(ROOT / "agent/select_plant"), *sys.path]),
    patch.object(AgentServer, "register_custom_action", return_value=True),
    patch.object(AgentServer, "register_custom_recognition", return_value=True),
):
    import outer_grid as grid
    from agent.select_plant import custom_select_plant as plants


class OuterGridTest(unittest.TestCase):
    def test_bottom_fragment_and_checked_card(self):
        # 8/80 失败帧的行区间。用灰纹理代替卡面，首行第五列叠加真实绿勾。
        image = np.zeros((332, 816, 3), dtype=np.uint8)
        columns = range(82, 816, 132)
        for top, bottom in [(25, 138), (157, 266), (289, 315)]:
            pattern = np.indices((bottom - top, 108)).sum(axis=0) % 2
            for cx in columns:
                image[top:bottom, cx - 54:cx + 54] = (60 + 64 * pattern)[..., None]
        mark = grid.PL.imread_any(grid.PL._RESOURCE_DIR / "image" / "endless" / "yes.png")
        height, width = mark.shape[:2]
        y, x = 81 - height // 2, columns[4] - width // 2
        image[y:y + height, x:x + width] = mark

        self.assertEqual(grid.rows(image, [0, 0, 816, 332]), [
            [(cx, 81) for cx in columns if cx != columns[4]],
            [(cx, 211) for cx in columns],
        ])

    def test_scrolled_top_fragment(self):
        bands = [(17, 43), (66, 175), (194, 307)]
        self.assertEqual(grid._centers(bands, 332, True), [120, 250])

    def test_interior_fragment_and_partial_columns_still_fail(self):
        self.assertEqual(grid._centers([(25, 138), (157, 183), (205, 315)], 332, True), [])
        self.assertEqual(grid._centers([(17, 43), (66, 175), (194, 307)], 332, False), [])


# 模型：GPT-6，思考强度：未知
class OuterSwipeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / "assets/resource/pipeline/endless_ref/06_endless_80plant_choose/0601_80plant_choose_1.json"
        cls.pipeline = json.loads(path.read_text("utf-8-sig"))
        cls.params = cls.pipeline["无尽80植物编辑方案1_准备选择80个植物"]["custom_action_param"]

    @staticmethod
    def highlight(frame, x):
        frame[107:122] = 0
        frame[107:122, x-45:x+45] = (8, 219, 156)

    # 模型：GPT-6，思考强度：未知
    def test_tab_transition_requires_a_single_highlight(self):
        tabs = self.params["品质页签"]
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        self.assertIsNone(grid.active_tab(frame, tabs))
        self.highlight(frame, 408)
        frame[107:122, 512:602] = (8, 219, 156)
        self.assertIsNone(grid.active_tab(frame, tabs))
        self.highlight(frame, 557)
        self.assertEqual(grid.active_tab(frame, tabs), "紫")

    # 模型：GPT-6，思考强度：未知
    def test_priority_tabs_follow_order_and_restore_all_before_fill(self):
        plants_in_order = ["暗物质火龙果", "瓷砖萝卜", "芦荟医师", "能量花", "泡泡姬珊瑚",
                           "重力树", "寒冰地刺", "南瓜头", "豌豆射手"]
        params = {**self.params, "植物列表": plants_in_order, "顺序补齐": True}
        tabs = params["品质页签"]
        picker = plants.SelectPlants()
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        self.highlight(frame, 270)
        ctx = SimpleNamespace(tasker=SimpleNamespace(controller=Mock()), wait_freezes=Mock(return_value=True))
        selected, switches = [], []

        def click(ctl, x, y):
            if y == 132:
                switches.append(x)
                self.highlight(frame, x)
            else:
                selected.append(grid.active_tab(frame, tabs))
            return True

        def probe(image, templates, *args, **kwargs):
            self.assertEqual(templates[0], grid.PL.resolve(plants_in_order[len(selected)])[0])
            self.assertEqual(grid.active_tab(image, tabs), "橙橙紫蓝橙绿橙蓝白"[len(selected)])
            return [dict(x=310, y=220, w=2, h=2, score=0.99)]

        with (
            patch.object(grid.PL, "resolve_templates", side_effect=lambda en, *a, **kw: [en]),
            patch.object(picker, "_screen", return_value=frame),
            patch.object(picker, "_click", side_effect=click),
            patch.object(picker, "_ocr_roi_text", side_effect=lambda *a: f"{len(selected)}/80"),
            patch.object(plants, "_probe_cands", side_effect=probe),
            patch.object(plants.PM, "find_best", return_value=None) as watch,
            patch.object(picker, "_do_swipe_backtop", return_value=True) as top,
            patch.object(picker, "_fill_endless_rows", return_value=True) as fill,
            patch("time.sleep"),
        ):
            self.assertTrue(picker.run(ctx, SimpleNamespace(custom_action_param=params)).success)
        self.assertEqual(selected, list("橙橙紫蓝橙绿橙蓝白"))
        self.assertEqual(switches, [408, 557, 706, 408, 855, 408, 706, 1004, 270])
        watch.assert_called_once()  # 只有第一、二株在同一段橙色列表里
        top.assert_called_once()
        self.assertEqual(grid.active_tab(frame, tabs), "全部")
        self.assertEqual(fill.call_args.args[2], len(selected))

    def test_wrong_tab_does_not_select_any_card(self):
        picker = plants.SelectPlants()
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        self.highlight(frame, 270)
        params = {**self.params, "植物列表": ["能量花"], "顺序补齐": True}
        ctx = SimpleNamespace(tasker=SimpleNamespace(controller=Mock()), wait_freezes=Mock(return_value=True))
        with (
            patch.object(grid.PL, "resolve_templates", return_value=["fake"]),
            patch.object(picker, "_screen", return_value=frame),
            patch.object(picker, "_click", return_value=True) as click,
            patch.object(picker, "_ocr_roi_text", return_value="0/80"),
            patch.object(plants, "_probe_cands") as probe,
            patch.object(picker, "_fill_endless_rows") as fill,
            patch.object(plants.diag, "notice") as notice,
        ):
            self.assertFalse(picker.run(ctx, SimpleNamespace(custom_action_param=params)).success)
        self.assertEqual([c.args[1:] for c in click.call_args_list], [(706, 132), (706, 132)])
        probe.assert_not_called()
        fill.assert_not_called()
        notice.assert_called_once()

    # 模型：GPT-6，思考强度：未知
    def test_confirm_repeated_55_alias_only_after_54(self):
        picker = plants.SelectPlants()
        ctx = SimpleNamespace(tasker=SimpleNamespace(stopping=False, running=True))
        ctl = Mock()
        with (
            patch.object(picker, "_screen", return_value=object()),
            patch.object(picker, "_ocr_roi_text") as ocr,
            patch.object(plants.diag, "notice"),
            patch("time.sleep"),
        ):
            ocr.side_effect = ["54/80", "$5/80", "$5/80", "$5/80", "56/80"]
            for n in (54, 55, 56):
                self.assertEqual(picker._outer_feedback(ctx, ctl, n), n)
            for expected, readings in [
                (55, ["$5/80", "$5/80", "54/80", "$5/80"]),
                (55, ["$5/800"] * 4), (55, ["$6/80"] * 4), (56, ["$5/80"] * 4),
            ]:
                ocr.side_effect = readings
                self.assertIsNone(picker._outer_feedback(ctx, ctl, expected))
            ctl.post_click.assert_not_called()

    # 模型：GPT-6，思考强度：未知
    def test_short_return_swipes_can_cover_a_deep_list(self):
        picker = plants.SelectPlants()
        # 模型：GPT-6，思考强度：未知。单独模拟旧配置中回顶行程短于翻页的情况。
        params = {**self.params, "顺序补齐": True, "最多滑动步数": 10, "回顶额外次数": 0,
                  "滑动": {**self.params["滑动"], "end": [640, 235]},
                  "回顶": {**self.params["回顶"], "end": [640, 330]}}
        ctx = SimpleNamespace(tasker=SimpleNamespace(controller=Mock()))
        with patch.object(picker, "_do_swipe_backtop", return_value=False) as top:
            self.assertFalse(picker.run(ctx, SimpleNamespace(custom_action_param=params)).success)
        # 10 次上滑合计 1870 像素，对应最多 19 次 99 像素的回顶动作。
        self.assertEqual(top.call_args.args[2], 19)

    # 模型：GPT-6，思考强度：未知
    def test_hold_while_searching_and_swipe_fast_only_when_returning_to_top(self):
        picker = plants.SelectPlants()
        # 模型：GPT-6，思考强度：未知。清空和查找同步缩短，保留原来单轮可覆盖的总行程。
        clear = self.pipeline["清空植物_滑动"]
        self.assertEqual((clear["begin"], clear["end"]), ([640, 422], [640, 328]))
        self.assertEqual(clear["end_hold"], 250)
        self.assertGreaterEqual(self.params["最多滑动步数"] * 94, 40 * 187)
        params = {**self.params, "顺序补齐": True, "植物列表": ["甲"]}
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        hit = dict(x=599, y=219, w=2, h=2, score=0.99)
        events = []
        counts = iter(["0/80", "1/80", "1/80", "2/80", "3/80"])

        def swipe(kind, action):
            events.append((kind, action.begin, action.end, action.duration, action.end_hold))
            # 模型：GPT-6，思考强度：未知。找卡时每次翻到下一屏都要等待停稳。
            if action.begin[1] > action.end[0][1]:
                frame[155:487] += 40
            # 黄框搜索翻页成功，补选翻页失败，应立即停止。
            return SimpleNamespace(success="3/80" not in events)

        # 模型：GPT-6，思考强度：未知。回顶直接走控制器，不经过动作节点的前后延迟。
        def fast_swipe(x1, y1, x2, y2, duration):
            events.append(("快滑", x1, y1, x2, y2, duration))
            return SimpleNamespace(wait=lambda: SimpleNamespace(succeeded=True))

        # 模型：GPT-6，思考强度：未知
        def click(ctl, x, y):
            events.append((x, y))
            if y == 132:
                self.highlight(frame, x)
            return True

        def read_count(*args):
            text = next(counts)
            events.append(text)
            return text

        # 模型：GPT-6，思考强度：未知
        def settle(*, wait_freezes_param):
            events.append(("停稳", wait_freezes_param.time, wait_freezes_param.target))
            return True

        def rows(*args):
            events.append("补选")
            return [[(300, 220), (400, 220)]]

        ctl = Mock()
        ctl.post_swipe.side_effect = fast_swipe
        ctx = SimpleNamespace(tasker=SimpleNamespace(controller=ctl), run_action_direct=swipe,
                              wait_freezes=settle)
        with (
            patch.object(grid.PL, "resolve", return_value=("a", "蓝")),
            patch.object(grid.PL, "resolve_templates", return_value=["fake"]),
            patch.object(picker, "_screen", return_value=frame),
            # 模型：GPT-6，思考强度：未知。每页停稳后只识别一次。
            patch.object(plants, "_probe_cands", side_effect=[[], [], [hit]]),
            patch.object(picker, "_ocr_roi_text", side_effect=read_count),
            patch.object(grid, "rows", side_effect=rows),
            patch.object(picker, "_click", side_effect=click),
            patch("time.sleep", side_effect=events.append),
        ):
            self.assertFalse(picker.run(ctx, SimpleNamespace(custom_action_param=params)).success)
        # 模型：GPT-6，思考强度：未知。只缩短翻页按住和停稳时间，切页、点击、回顶保持原节奏。
        top = ("快滑", 640, 231, 640, 429, 120)
        page = (plants.JActionType.Swipe, (640, 422, 1, 1), [(640, 328, 1, 1)], [500], [250])
        roi = tuple(params["搜索roi"])
        self.assertEqual(events, [
            "0/80", (706, 132), ("停稳", 300, roi), page, ("停稳", 200, roi),
            page, ("停稳", 200, roi), (600, 220), 0.3, "1/80",
            (270, 132), ("停稳", 300, roi),
            top, top, top, ("停稳", 800, roi), "补选", (300, 220), 0.3, "1/80", 0.15, "2/80",
            (400, 220), 0.3, "3/80", page,
        ])
        self.assertEqual(ctl.post_swipe.call_count, 3)

    # 模型：GPT-6，思考强度：未知
    def test_fast_return_compares_settled_positions_during_rebound(self):
        picker = plants.SelectPlants()
        ctl = Mock()
        ctl.post_swipe.return_value.wait.return_value.succeeded = True
        ctx = SimpleNamespace(tasker=SimpleNamespace(controller=ctl), wait_freezes=Mock(return_value=True))
        backtop = {**self.params["回顶"], "settle_ms": 800}
        # 刚松手时画面一直变化。前两轮停稳位置有移动，第三轮停稳后才与上轮一致。
        levels = [10, 30, 50, 70, 90]
        frames = [np.full((20, 20, 3), n, dtype=np.uint8)
                  for resting in [130, 170, 170] for n in [*levels, resting]]
        with patch.object(picker, "_screen", side_effect=frames):
            self.assertEqual(picker._do_swipe_backtop(
                ctl, backtop, 40, context=ctx, search_roi=[0, 0, 20, 20]), 18)
        self.assertEqual(ctl.post_swipe.call_count, 18)
        self.assertEqual([c.kwargs["wait_freezes_param"].time for c in ctx.wait_freezes.call_args_list],
                         [150, 150, 150, 800])

    # 模型：GPT-6，思考强度：未知
    def test_failed_fast_swipe_stops_immediately(self):
        picker = plants.SelectPlants()
        ctl = Mock()
        ctl.post_swipe.return_value.wait.return_value.succeeded = False
        ctx = SimpleNamespace(tasker=SimpleNamespace(controller=ctl), run_action_direct=Mock())
        self.assertFalse(picker._do_swipe_backtop(
            ctl, self.params["回顶"], 40, context=ctx, search_roi=self.params["搜索roi"]))
        ctl.post_swipe.assert_called_once()
        ctl.post_screencap.assert_not_called()
        ctx.run_action_direct.assert_not_called()

    # 模型：GPT-6，思考强度：未知
    def test_unconfirmed_top_or_moving_cards_stop_before_click(self):
        picker = plants.SelectPlants()
        ctl = Mock()
        ctx = SimpleNamespace(tasker=SimpleNamespace(controller=ctl),
                              run_action_direct=Mock(return_value=SimpleNamespace(success=True)),
                              wait_freezes=Mock(return_value=False))
        params = {"无尽局外选卡": True, "顺序补齐": True, "搜索roi": [0, 0, 20, 20],
                  "最多滑动步数": 3, "回顶额外次数": 0}
        # 模型：GPT-6，思考强度：未知。默认上滑 387 像素，回顶 210 像素，三页最多回滑六次。
        for levels in [[10, 45, 80, 115, 150, 185], [40, 40, 40]]:
            ctx.wait_freezes.reset_mock()
            with (
                patch.object(picker, "_screen", side_effect=[
                    np.full((20, 20, 3), n, dtype=np.uint8) for n in levels]),
                patch.object(picker, "_outer_feedback") as feedback,
                patch.object(plants.diag, "notice") as notice,
            ):
                self.assertFalse(picker.run(ctx, SimpleNamespace(custom_action_param=params)).success)
                self.assertEqual(ctx.wait_freezes.called, len(set(levels)) == 1)
                notice.assert_called_once()
                feedback.assert_not_called()
                ctl.post_click.assert_not_called()


if __name__ == "__main__":
    unittest.main()

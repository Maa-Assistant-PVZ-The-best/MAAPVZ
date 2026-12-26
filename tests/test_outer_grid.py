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
    def test_hold_settle_and_confirm_each_pick_until_swipe_failure(self):
        picker = plants.SelectPlants()
        path = ROOT / "assets/resource/pipeline/endless_ref/06_endless_80plant_choose/0601_80plant_choose_1.json"
        node = json.loads(path.read_text("utf-8-sig"))["无尽80植物编辑方案1_准备选择80个植物"]
        params = {**node["custom_action_param"], "顺序补齐": True, "植物列表": ["甲"]}
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        hit = dict(x=599, y=219, w=2, h=2, score=0.99)
        events = []
        counts = iter(["0/80", "1/80", "1/80", "2/80", "3/80"])

        def swipe(kind, action):
            events.append((kind, action.begin, action.end, action.duration, action.end_hold))
            # 黄框搜索翻页成功，补选翻页失败，应立即停止。
            return SimpleNamespace(success="3/80" not in events)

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
        ctx = SimpleNamespace(tasker=SimpleNamespace(controller=ctl), run_action_direct=swipe,
                              wait_freezes=settle)
        with (
            patch.object(grid.PL, "resolve", return_value=("a", "蓝")),
            patch.object(grid.PL, "resolve_templates", return_value=["fake"]),
            patch.object(picker, "_screen", return_value=frame),
            patch.object(plants, "_probe_cands", side_effect=[[], [hit]]),
            patch.object(picker, "_ocr_roi_text", side_effect=read_count),
            patch.object(grid, "rows", side_effect=rows),
            patch.object(picker, "_click", side_effect=lambda ctl, x, y: events.append((x, y)) or True),
            patch("time.sleep", side_effect=events.append),
        ):
            self.assertFalse(picker.run(ctx, SimpleNamespace(custom_action_param=params)).success)
        top = (plants.JActionType.Swipe, (638, 231, 1, 1), [(642, 429, 1, 1)], [300], [350])
        page = (plants.JActionType.Swipe, (640, 422, 1, 1), [(507, 235, 1, 1)], [500], [350])
        roi = tuple(params["搜索roi"])
        self.assertEqual(events, [
            top, top, top, ("停稳", 800, roi), "0/80", page, ("停稳", 300, roi), (600, 220), 0.3, "1/80",
            top, top, top, ("停稳", 800, roi), "补选", (300, 220), 0.3, "1/80", 0.15, "2/80",
            (400, 220), 0.3, "3/80", page,
        ])
        ctl.post_swipe.assert_not_called()

    # 模型：GPT-6，思考强度：未知
    def test_unconfirmed_top_or_moving_cards_stop_before_click(self):
        picker = plants.SelectPlants()
        ctl = Mock()
        ctx = SimpleNamespace(tasker=SimpleNamespace(controller=ctl),
                              run_action_direct=Mock(return_value=SimpleNamespace(success=True)),
                              wait_freezes=Mock(return_value=False))
        params = {"无尽局外选卡": True, "顺序补齐": True, "搜索roi": [0, 0, 20, 20],
                  "最多滑动步数": 3, "回顶额外次数": 0}
        for levels in [[10, 60, 110], [40, 40, 40]]:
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

"""Phase 5.1 negative & lifecycle tests: transition frames, black screen, and task outcomes."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "ios") not in sys.path:
    sys.path.insert(0, str(ROOT / "ios"))

from ios.controller import IOSPlatformController, classify_frame
from ios.geometry import Size
from ios.scenes.resolver import SceneResolver
from ios.task_outcomes import TaskOutcome, evaluate_task_outcome


def _make_frame(h: int, w: int, val: int) -> np.ndarray:
    return np.full((h, w, 3), val, dtype=np.uint8)


def _make_normal_frame(h: int = 720, w: int = 1558) -> np.ndarray:
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    arr[:, :, 0] = 40
    arr[:, :, 1] = 120
    arr[:, :, 2] = 60
    arr[100:200, 100:200, :] = 200
    return arr


def _make_native_with_frames(frames, connected_seq=None):
    native = MagicMock()
    native.uuid = "test-udid"
    idx = {"i": 0}

    def _connected():
        if connected_seq is None:
            return True
        k = min(idx["i"], len(connected_seq) - 1)
        return connected_seq[k]

    type(native).connected = property(lambda self: _connected())

    def _post_screencap():
        i = idx["i"]
        idx["i"] += 1
        f = frames[min(i, len(frames) - 1)]
        job = MagicMock()
        job.succeeded = f is not None
        job.get.return_value = f
        job.wait.return_value = job
        return job

    native.post_screencap.side_effect = _post_screencap
    click_job = MagicMock()
    click_job.succeeded = True
    click_job.wait.return_value = click_job
    native.post_click.return_value = click_job
    return native


class TestTransitionLifecycle(unittest.TestCase):
    def test_single_black_frame_recovers_cleanly(self):
        frames = [_make_frame(720, 1558, 0), _make_normal_frame()]
        native = _make_native_with_frames(frames)
        transitions = []
        ctrl = IOSPlatformController(
            native,
            "com.popcap.ios.chs.PVZ2",
            transition_retry_interval=0.01,
            on_transition=lambda r, s: transitions.append(r),
        )
        out = ctrl.screencap()
        self.assertIsNotNone(out)
        self.assertEqual(classify_frame(out), "normal")
        self.assertIsNone(ctrl.error)
        self.assertIn("black_frame", transitions)
        self.assertFalse(ctrl._in_transition)
        ctrl.release()

    def test_multi_black_then_white_loading_then_normal_and_touch_blocked(self):
        black = _make_frame(720, 1558, 0)
        white = _make_frame(720, 1558, 250)
        normal = _make_normal_frame()
        native = _make_native_with_frames([black, black, black, white, normal])
        transitions = []
        ctrl = IOSPlatformController(
            native,
            "com.popcap.ios.chs.PVZ2",
            transition_retry_interval=0.01,
            on_transition=lambda r, s: transitions.append(r),
        )
        # First call skips 3 black frames and returns white_loading
        out1 = ctrl.screencap()
        self.assertEqual(classify_frame(out1), "white_loading")
        self.assertTrue(ctrl._in_transition)
        # Touch must be blocked during white_loading transition
        ok = ctrl.click(500, 300)
        self.assertFalse(ok)
        self.assertEqual(native.post_click.call_count, 0)

        # Clear error and get normal frame
        ctrl.error = None
        out2 = ctrl.screencap()
        self.assertEqual(classify_frame(out2), "normal")
        self.assertFalse(ctrl._in_transition)
        self.assertIn("white_loading", transitions)
        ctrl.release()

    def test_sustained_black_screen_times_out(self):
        black = _make_frame(720, 1558, 0)
        native = _make_native_with_frames([black] * 30)
        ctrl = IOSPlatformController(
            native,
            "com.popcap.ios.chs.PVZ2",
            black_frame_timeout=0.05,
            black_frame_min_consecutive=3,
            transition_retry_interval=0.02,
        )
        with self.assertRaises(RuntimeError) as ctx:
            ctrl.screencap()
        self.assertIn("持续黑屏超时", str(ctx.exception))
        ctrl.release()

    def test_cancel_during_transition_breaks_immediately(self):
        black = _make_frame(720, 1558, 0)
        native = _make_native_with_frames([black] * 30)
        calls = {"n": 0}

        def _cancel():
            calls["n"] += 1
            return calls["n"] >= 3

        ctrl = IOSPlatformController(
            native,
            "com.popcap.ios.chs.PVZ2",
            black_frame_timeout=10.0,
            transition_retry_interval=0.01,
            cancel_check=_cancel,
        )
        with self.assertRaises(RuntimeError) as ctx:
            ctrl.screencap()
        self.assertIn("取消", str(ctx.exception))
        ctrl.release()

    def test_usb_disconnect_fails_immediately_without_retry(self):
        native = _make_native_with_frames([_make_frame(720, 1558, 0)], connected_seq=[False])
        ctrl = IOSPlatformController(
            native,
            "com.popcap.ios.chs.PVZ2",
            black_frame_timeout=10.0,
            transition_retry_interval=0.01,
        )
        with self.assertRaises(ConnectionError):
            ctrl.screencap()
        self.assertEqual(native.post_screencap.call_count, 0)
        ctrl.release()

    def test_resolver_hold_invalidated_on_reset(self):
        from ios.geometry import LayoutProvider

        resolver = SceneResolver(LayoutProvider())
        resolver._last_known_base = "battle"
        resolver._last_known_ts = 999999999.0
        resolver.reset_hold()
        self.assertIsNone(resolver._last_known_base)
        self.assertEqual(resolver._last_known_ts, 0.0)


class TestTaskOutcomeEvaluation(unittest.TestCase):
    def test_video_card_fallthrough_is_failed_not_pass(self):
        res = evaluate_task_outcome(
            "免广告卡",
            "有免广告卡_前置检查",
            framework_ok=True,
            executed_nodes=["有免广告卡_前置检查", "定位_在主界面"],
        )
        self.assertEqual(res["business_status"], TaskOutcome.FAILED)
        self.assertIn("假阳性", res["reason"])

    def test_fragment_false_done_is_failed_not_pass(self):
        res = evaluate_task_outcome(
            "碎片挑战(beta)",
            "碎片挑战_前置检查",
            framework_ok=True,
            executed_nodes=["碎片挑战_前置检查", "点击日常_碎片挑战", "点击碎片挑战_巨人危机", "碎片挑战_已完成"],
        )
        self.assertEqual(res["business_status"], TaskOutcome.FAILED)
        self.assertIn("假阳性", res["reason"])

    def test_fragment_explicit_exhausted_is_already_done(self):
        res = evaluate_task_outcome(
            "碎片挑战(beta)",
            "碎片挑战_前置检查",
            framework_ok=True,
            executed_nodes=["碎片挑战_前置检查", "巨人危机_次数已用完", "碎片挑战_已完成"],
        )
        self.assertEqual(res["business_status"], TaskOutcome.ALREADY_DONE)

    def test_unknown_task_without_evidence_is_unconfirmed(self):
        res = evaluate_task_outcome(
            "未知任务",
            "未知入口",
            framework_ok=True,
            executed_nodes=["未知入口", "定位_在主界面"],
        )
        self.assertEqual(res["business_status"], TaskOutcome.UNCONFIRMED)

    def test_wood_reward_claim_is_pass_and_clean_exit_is_already_done(self):
        res_pass = evaluate_task_outcome(
            "旅行原木(beta)",
            "旅行原木_前置检查",
            framework_ok=True,
            executed_nodes=["导航_旅行原木_点击", "旅行原木_朕收下了", "旅行原木_领取宝箱", "定位_在主界面"],
        )
        self.assertEqual(res_pass["business_status"], TaskOutcome.PASS)

        res_done = evaluate_task_outcome(
            "旅行原木(beta)",
            "旅行原木_前置检查",
            framework_ok=True,
            executed_nodes=["导航_旅行原木_点击", "iOS_旅行原木_确认面板",
                            "iOS_旅行原木_关闭", "iOS_旅行原木_确认已关", "定位_在主界面"],
        )
        self.assertEqual(res_done["business_status"], TaskOutcome.ALREADY_DONE)
        legacy = evaluate_task_outcome(
            "旅行原木(beta)", "旅行原木_前置检查", framework_ok=True,
            executed_nodes=["导航_旅行原木_点击", "返回主界面_关闭按钮", "定位_在主界面"],
        )
        self.assertEqual(legacy["business_status"], TaskOutcome.UNCONFIRMED)

    def test_video_card_crystal_and_superz_counts_are_already_done(self):
        for marker in ("红水晶_计数", "免广告卡_超z钥匙_返回1"):
            res = evaluate_task_outcome(
                "免广告卡",
                "有免广告卡_前置检查",
                framework_ok=True,
                executed_nodes=["有免广告卡_前置检查", marker, "定位_在主界面"],
            )
            self.assertEqual(res["business_status"], TaskOutcome.ALREADY_DONE)


if __name__ == "__main__":
    unittest.main()

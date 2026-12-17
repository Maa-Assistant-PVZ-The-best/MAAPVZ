"""No-device regression for interrupted Egyptian training loop recovery."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


class TestEgyptTrainingRecovery(unittest.TestCase):
    def test_guard_refuses_other_scene_and_only_hands_off_same_battle(self):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", __file__, "--guard-replay"],
                                cwd=ROOT, text=True, encoding="utf-8", capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


def replay():
    from types import SimpleNamespace
    from unittest.mock import patch
    import numpy as np
    from maa.agent.agent_server import AgentServer
    sys.path[:0] = [str(ROOT), str(ROOT / "agent")]
    with patch.object(AgentServer, "custom_action", lambda *_: lambda cls: cls), \
         patch.object(AgentServer, "custom_recognition", lambda *_: lambda cls: cls):
        from actions.batch_swipe import BatchSwipe
        from jobset.runtime import _STATE

    class Context:
        tasker = SimpleNamespace(stopping=False)
        calls = 0

        def run_recognition(self, name, frame):
            return SimpleNamespace(hit=False)

        def run_recognition_direct(self, _kind, params, frame):
            self.calls += 1
            assert list(params.roi) == [854, 52, 575, 55]
            return SimpleNamespace(hit=True, best_result=SimpleNamespace(text=
                f"木乃伊的噩梦-第{int(frame[0, 0, 1])}层"))

    def verify(steps, *, expected, consumed=None, world="神秘埃及", node="无尽挑战_组合动作_循环"):
        _STATE.clear()
        _STATE.update(tracker=SimpleNamespace(count=11), training=True, ios_training_world=world)
        impl = BatchSwipe()
        ctx = Context()
        got = 0

        def capture(*_):
            nonlocal got
            if got == len(steps):
                return None
            phase, level, variation = steps[got]
            got += 1
            impl._RUNTIME_LAYOUT_SAFE = phase in ("battle", "pause", "held")
            impl._RUNTIME_SCENE = "battle" if phase in ("pause", "held") else phase
            impl._RUNTIME_OVERLAYS = ("pause_popup",) if phase == "pause" else ()
            frame = np.zeros((720, 1558, 3), dtype=np.uint8)
            frame[0, 0] = (variation, level, 0)
            return frame

        impl._ios_guard_frame = capture
        def raw_anchors(frame, *args, **kwargs):
            visible = ["battle_pause", "battle_shovel"] if frame[0, 0, 0] != 7 else ["battle_pause"]
            return SimpleNamespace(matches={"battle": [SimpleNamespace(hit=True, name=n)
                                                        for n in visible]},
                                   hits={}, required={})
        with patch("ios.training_menu.matches", return_value=False), \
             patch("ios.scenes.SceneDetector", return_value=SimpleNamespace(detect_all=raw_anchors)):
            assert impl._ios_recover_transition(ctx, object(), node) is expected
        assert got == (len(steps) if consumed is None else consumed)
        return ctx.calls

    a, b = ("battle", 11, 1), ("battle", 11, 2)
    mask, pause = ("unknown", 11, 3), ("pause", 11, 4)
    assert verify([mask, a, ("held",11,7), a, b], expected=True) == 3
    assert verify([a, a, a], expected=False) == 3
    assert verify([mask, mask, pause], expected=False) == 0
    assert verify([("selection", 11, 1), ("settlement", 11, 1), ("dialog", 11, 1)], expected=False) == 0
    assert verify([("battle", 12, 1), a, b], expected=False, consumed=1) == 1
    assert verify([a, b], expected=False, world="童话世界") == 0
    assert verify([a, b], expected=False, node="无尽挑战_进入到局内") == 0


if __name__ == "__main__":
    if "--guard-replay" in sys.argv:
        replay()
    else:
        unittest.main()

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from ios.geometry import CoordinateProvider, LayoutProvider, Size  # noqa: E402


class Phase52GuardTimingTests(unittest.TestCase):
    def test_ios_and_android_guard_path_sampling_in_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snap = LayoutProvider().resolve(Size(1558, 720), "battle")
            payload = CoordinateProvider.build_runtime_payload(snap)
            cfg = Path(tmp) / "ios_runtime_coords.json"
            cfg.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

            script = f"""
import sys
from pathlib import Path
sys.path.insert(0, {str(ROOT / 'agent')!r})
from actions.batch_swipe import BatchSwipe

BatchSwipe.configure_runtime_coords({str(cfg)!r})
bs = BatchSwipe()
guards = [{{
    "nodes": [{{"name": "无尽局内_继续挑战_守卫"}}],
    "boxes": [(642, 580, 312, 135), (312, 583, 312, 135)],
}}]

# iOS mode: Cabbage #1 (slot 8 -> 8_2) and Cabbage #2 (slot 8 -> 8_4) must NOT trigger mid-swipe guard
act1 = {{"type": "swipe", "from": "种植物_初始化_第八个槽位", "to": "种植物_初始化_格子8_2"}}
act2 = {{"type": "swipe", "from": "种植物_初始化_第八个槽位", "to": "种植物_初始化_格子8_4"}}
assert bs._guard_match(act1, guards) is None, "act1 should not trigger guard"
assert bs._guard_match(act2, guards) is None, "act2 should not trigger guard"

# iOS mode: endpoints inside/near settlement buttons MUST still trigger guard
act_artifact = {{"type": "click", "target": "神器_初始化_神器位置"}}
act_bean = {{"type": "swipe", "from": "种植物_初始化_能量豆位置", "to": "种植物_初始化_格子1_1"}}
act_cell35 = {{"type": "swipe", "from": "种植物_初始化_第八个槽位", "to": "种植物_初始化_格子3_5"}}
assert bs._guard_match(act_artifact, guards) is not None
assert bs._guard_match(act_bean, guards) is not None
assert bs._guard_match(act_cell35, guards) is not None

# Android mode: mid-path sampling preserved
BatchSwipe._RUNTIME_COORDS_PATH = None
BatchSwipe._GUARD_ROI_OVERRIDE = {{}}
BatchSwipe.COORDS = {{
    "种植物_初始化_第八个槽位": (80, 615),
    "种植物_初始化_格子8_4": (1140, 485),
}}
assert bs._guard_match(act2, [{{"nodes": [{{"name": "n"}}], "boxes": [(312, 583, 312, 135)]}}]) is not None
print("P52_GUARD_OK")
"""
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", "-c", script],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            self.assertIn("P52_GUARD_OK", proc.stdout)

    def test_ios_artifact_pair_atomic_execution_in_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snap = LayoutProvider().resolve(Size(1558, 720), "battle")
            payload = CoordinateProvider.build_runtime_payload(snap)
            cfg = Path(tmp) / "ios_runtime_coords.json"
            cfg.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

            script = f"""
import sys
sys.path.insert(0, {str(ROOT / 'agent')!r})
from actions.batch_swipe import BatchSwipe

BatchSwipe.configure_runtime_coords({str(cfg)!r})
bs = BatchSwipe()
events = []

class _Job:
    def wait(self): return self
    def get(self): return None
    succeeded = True

class _Ctl:
    def post_click(self, x, y):
        events.append(("click", x, y))
        return _Job()
    def post_swipe(self, *a):
        events.append(("swipe", a))
        return _Job()
    def post_screencap(self):
        events.append(("screencap",))
        return _Job()
    @property
    def cached_image(self):
        return object()

class _Ctx:
    tasker = type("T", (), {{"controller": _Ctl()}})()
    def run_recognition(self, name, img):
        events.append(("reco", name))
        return None

class _Arg:
    node_name = "n"
    custom_action_param = (
        "开头不识别;every:1;guard:无尽局内_继续挑战_守卫@@roi:642,580,312,135;"
        "ref:无尽挑战_收尾;click:神器_初始化_神器位置;click:神器_初始化_葫芦大体型"
    )

ok = bs.run(_Ctx(), _Arg())
assert ok is True, f"expected True, got {{ok}}"
c1 = events.index(("click", 1027, 676))
c2 = events.index(("click", 1103, 579))
assert c2 == c1 + 1, f"expected atomic back-to-back artifact clicks, got {{events}}"
assert ("reco", "无尽局内_继续挑战_守卫") in events[:c1]
assert ("reco", "无尽挑战_收尾") in events[c2 + 1:]
print("P52_ARTIFACT_PAIR_OK")
"""
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", "-c", script],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            self.assertIn("P52_ARTIFACT_PAIR_OK", proc.stdout)

    def test_ios_guard_cooldown_throttles_boss_feed_beans_in_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snap = LayoutProvider().resolve(Size(1558, 720), "battle")
            payload = CoordinateProvider.build_runtime_payload(snap)
            cfg = Path(tmp) / "ios_runtime_coords.json"
            cfg.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

            script = f"""
import sys
sys.path.insert(0, {str(ROOT / 'agent')!r})
from actions.batch_swipe import BatchSwipe

BatchSwipe.configure_runtime_coords({str(cfg)!r})
BatchSwipe.INTERVAL = 0.0
bs = BatchSwipe()
recos = []

class _Job:
    def wait(self): return self
    def get(self): return None
    succeeded = True

class _Ctl:
    def post_click(self, *a): return _Job()
    def post_swipe(self, *a): return _Job()
    def post_screencap(self): return _Job()
    @property
    def cached_image(self): return object()

class _Ctx:
    tasker = type("T", (), {{"controller": _Ctl()}})()
    def run_recognition(self, name, img):
        recos.append(name)
        return None

class _Arg:
    node_name = "boss_loop"
    custom_action_param = (
        "开头不识别;every:10;guard:无尽局内_继续挑战_守卫@@roi:642,580,312,135;"
        "ref:无尽挑战_失败;"
        "swipe:种植物_初始化_能量豆位置,种植物_初始化_格子7_4,80;"
        "swipe:种植物_初始化_能量豆位置,种植物_初始化_格子7_4,80;"
        "swipe:种植物_初始化_能量豆位置,种植物_初始化_格子7_4,80;"
        "swipe:种植物_初始化_能量豆位置,种植物_初始化_格子7_4,80;"
        "swipe:种植物_初始化_能量豆位置,种植物_初始化_格子7_4,80;"
        "swipe:种植物_初始化_能量豆位置,种植物_初始化_格子7_4,80"
    )

# 1. iOS mode: 6 beans within cooldown -> guard runs only 1 time (before Bean #1)
assert bs.run(_Ctx(), _Arg()) is True
guard_count_ios = recos.count("无尽局内_继续挑战_守卫")
assert guard_count_ios == 1, f"expected 1 guard check in cooldown, got {{guard_count_ios}} ({{recos}})"

# 2. After cooldown expires -> guard runs again
recos.clear()
BatchSwipe.IOS_GUARD_COOLDOWN_SEC = 0.05
arg_sleep = type("A", (), {{
    "node_name": "boss_loop_exp",
    "custom_action_param": (
        "开头不识别;every:10;guard:无尽局内_继续挑战_守卫@@roi:642,580,312,135;"
        "ref:无尽挑战_失败;"
        "swipe:种植物_初始化_能量豆位置,种植物_初始化_格子7_4,80;sleep:0.12;"
        "swipe:种植物_初始化_能量豆位置,种植物_初始化_格子7_4,80"
    ),
}})()
assert bs.run(_Ctx(), arg_sleep) is True
assert recos.count("无尽局内_继续挑战_守卫") == 2, f"expected 2 guard checks after expiry, got {{recos}}"

# 3. Android mode (_RUNTIME_COORDS_PATH=None): guard still runs before every bean
recos.clear()
BatchSwipe._RUNTIME_COORDS_PATH = None
BatchSwipe._GUARD_ROI_OVERRIDE = {{}}
BatchSwipe.COORDS = {{
    "种植物_初始化_能量豆位置": (470, 682),
    "种植物_初始化_格子7_4": (1050, 485),
}}
assert bs.run(_Ctx(), _Arg()) is True
assert recos.count("无尽局内_继续挑战_守卫") == 6, f"expected 6 guard checks on Android, got {{recos}}"
print("P52_COOLDOWN_OK")
"""
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", "-c", script],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            self.assertIn("P52_COOLDOWN_OK", proc.stdout)

    def test_ios_outer_pick_keeps_essentials_and_uses_rarity_fill(self) -> None:
        script = f"""
import json, os, sys
sys.path.insert(0, {str(ROOT)!r})
from agent.jobset import engine, runtime
from pathlib import Path

js = engine.load_jobset("ios-regression-fixture", jobs_dir=Path({str(ROOT / "ios/tests/fixtures/jobsets")!r}))
essential = runtime._essential_outer_plants(js, js.outer_pick_plants)
expected_14 = [
    "超级机枪射手", "火鸡投手", "原始豌豆射手", "地锯草", "凤凰木花车",
    "能量花", "电能豌豆", "三叶草", "火焰豌豆射手", "魔音甜菜",
    "守卫菇", "飓风甘蓝", "粉丝心叶兰", "芦荟医师",
]
assert essential == expected_14, f"unexpected essential plants: {{essential}}"

calls = []
class _FakeCtx:
    def override_pipeline(self, payload):
        calls.append(payload)

# 1. Android mode (no MAAPVZ_IOS_RUNTIME_CONFIG): keeps all 80 plants, no next override
os.environ.pop("MAAPVZ_IOS_RUNTIME_CONFIG", None)
calls.clear()
runtime._apply_outer_pick(_FakeCtx(), js)
assert len(calls) == 1
pick_android = calls[0][runtime.NODE_OUTER_PICK]
param_android = json.loads(pick_android["custom_action_param"])
assert len(param_android["植物列表"]) == 80, len(param_android["植物列表"])
assert "next" not in pick_android, pick_android

# The regular iOS entry must honor the complete original list, even for this job.
os.environ["MAAPVZ_IOS_RUNTIME_CONFIG"] = "1"
os.environ.pop("MAAPVZ_IOS_RANKED_TRIAL", None)
calls.clear()
runtime._apply_outer_pick(_FakeCtx(), js)
assert calls[0][runtime.NODE_OUTER_PICK] == pick_android
os.environ["MAAPVZ_IOS_RANKED_TRIAL"] = "1"
calls.clear()
runtime._apply_outer_pick(_FakeCtx(), js)
assert len(calls) == 1
pick_ios = calls[0][runtime.NODE_OUTER_PICK]
param_ios = json.loads(pick_ios["custom_action_param"])
assert param_ios["植物列表"] == expected_14, param_ios["植物列表"]
assert param_ios.get("品质补卡") is True
assert pick_ios.get("next") == [runtime.NODE_OUTER_CONFIRM], pick_ios
# Legacy auto with no explicit outer list can still infer required squads.
js.outer_pick_plants = []
calls.clear()
runtime._apply_outer_pick(_FakeCtx(), js)
derived = json.loads(calls[0][runtime.NODE_OUTER_PICK]["custom_action_param"])
assert set(derived["植物列表"]) == set(expected_14) and derived["品质补卡"] is True
print("P52_OUTER_PICK_OK")
"""
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", "-c", script],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("P52_OUTER_PICK_OK", proc.stdout)

    def test_zero_stock_cleanup_dimmed_detection_and_eject_fill(self) -> None:
        script = f"""
import json, os, sys, tempfile
import numpy as np
from PIL import Image
sys.path.insert(0, {str(ROOT / 'agent')!r})
sys.path.insert(0, {str(ROOT / 'agent' / 'select_plant')!r})
from custom_select_plant import SelectPlants

dim_img = np.array(Image.open({str(ROOT / 'ios/tests/fixtures/replay/start-disabled.png')!r}).convert("RGB"))[..., ::-1].copy()
bright_img = np.array(Image.open({str(ROOT / 'ios/tests/fixtures/replay/start-enabled.png')!r}).convert("RGB"))[..., ::-1].copy()

assert SelectPlants._start_btn_is_dimmed(dim_img) is True, "expected dimmed Lv2 button"
assert SelectPlants._start_btn_is_dimmed(bright_img) is False, "expected bright Lv101 button"

with tempfile.TemporaryDirectory() as tmp:
    cfg = os.path.join(tmp, "ios_cfg.json")
    with open(cfg, "w", encoding="utf-8") as f:
        json.dump({{"frame_size": [1558, 720], "rois": {{"slot_1_plant": [95, 84, 110, 68]}}}}, f)
    os.environ["MAAPVZ_IOS_RUNTIME_CONFIG"] = cfg

    sp = SelectPlants()
    clicks = []
    # Return dim_img until 1 filler click happens, then bright_img
    class _Job:
        def __init__(self, val=None):
            self._val = val
        def wait(self): return self
        def get(self): return self._val
    class _Ctl:
        def __init__(self):
            self.fill_clicks = 0
        @property
        def cached_image(self):
            return bright_img if self.fill_clicks >= 1 else dim_img
        def post_screencap(self): return _Job(self.cached_image)
        def post_click(self, x, y):
            clicks.append((x, y))
            if x >= 250:
                self.fill_clicks += 1
            return _Job()
        def post_swipe(self, *a): return _Job()
    class _Ctx:
        tasker = type("T", (), {{"controller": _Ctl()}})()
        def run_recognition_direct(self, rtype, param, img):
            # Slot 1 badge has y=118 -> returns "0"; others return "2"
            txt = "0" if param.roi[1] < 150 else "2"
            return type("D", (), {{"hit": True, "best_result": type("R", (), {{"text": txt}})()}})()

    sp._ocr_roi_text = lambda ctx, img, roi: ("0" if roi[1] < 150 else "2")
    ok = sp.run(_Ctx(), type("A", (), {{"custom_action_param": json.dumps({{"无尽清理零库存补位": True}})}})()).success
    assert ok is True
    assert clicks[0] == (150, 118), f"expected slot 1 eject click first, got {{clicks}}"
    assert clicks[1][0] >= 334, f"expected shifted iOS fill click, got {{clicks}}"
print("P52_ZERO_STOCK_OK")
"""
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", "-c", script],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("P52_ZERO_STOCK_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()

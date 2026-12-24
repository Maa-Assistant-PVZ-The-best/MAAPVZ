"""Tests for CoordinateProvider, BatchSwipe/dsl.py runtime hooks, Inspector API, and Android regression."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT), str(ROOT / "ios"), str(ROOT / "agent")):
    if p not in sys.path:
        sys.path.insert(0, p)

from ios.geometry import CoordinateProvider, LayoutProvider, Size
from ios.tools.layout_inspector import create_inspector_app
from jobset import compile as jobset_compile
from jobset import dsl as jobset_dsl


class ProviderAndJobsetTests(unittest.TestCase):
    def test_compile_is_independent_of_runtime_scene(self):
        plant = dict(type="plant", key="card1", slot=1, cells=["格子2_3"], ms=123)
        feed = dict(type="feed", key="feed", cells=["格子3_3"])
        bean = dict(type="action", action="bean", ms=300)
        normal = dict(once_chain=[dict(type="action", action="speed"), plant],
                      loop_chain=[dict(type="action", action="wave"), bean])
        boss = dict(once_chain=[plant], loop_chain=[bean, feed])
        raw = {"tables": [{"non_boss": normal, "boss": boss}]}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
            os.environ.pop("MAAPVZ_IOS_RUNTIME_CONFIG", None)
            expected = jobset_compile.compile_jobset(raw)
            compiled = expected["tables"][0]["compiled"]
            for side, suffix in (("normal", ""), ("boss", "_boss")):
                once = compiled[side]["无尽挑战_进入到局内" + suffix]["custom_action_param"]
                loop = compiled[side]["无尽挑战_组合动作_循环" + suffix]["custom_action_param"]
                self.assertIn("swipe:种植物_初始化_第一个槽位,种植物_初始化_格子2_3,123", once)
                self.assertIn("multi:(", loop)
                self.assertEqual("能量豆位置" in loop, side == "boss")
                if side == "normal":
                    self.assertIn("click:加速", once)
                    self.assertIn("click:下一波", loop)
            cfg = Path(tmp) / "runtime.json"
            os.environ["MAAPVZ_IOS_RUNTIME_CONFIG"] = str(cfg)
            for payload in (None, "{", '{"layout_safe":false,"coords":{}}',
                            '{"scene":"selection","layout_safe":true,"coords":{"tab":[1,2]}}',
                            '{"scene":"battle","layout_safe":true,"coords":{"加速":[11,22]}}'):
                with self.subTest(payload=payload):
                    if payload is not None:
                        cfg.write_text(payload, encoding="utf8")
                    self.assertEqual(jobset_compile.compile_jobset(raw), expected)

    def test_empty_and_wait_chains_remain_legal(self):
        wait = dict(type="action", action="wait", ms=5000)
        custom = dict(type="action", action="custom", dsl="sleep:5")
        raw = {"tables": [{"non_boss": {"once_chain": [wait], "loop_chain": [custom]}}]}
        result = jobset_compile.compile_jobset(raw)["tables"][0]["compiled"]
        self.assertIn("sleep:5", result["normal"]["无尽挑战_进入到局内"]["custom_action_param"])
        self.assertIn(";sleep:5", result["normal"]["无尽挑战_组合动作_循环"]["custom_action_param"])
        self.assertEqual(result["boss"]["无尽挑战_组合动作_循环_boss"]["custom_action_param"], "sleep:5")

    def test_wait_cannot_mask_lost_actions(self):
        wait = dict(type="action", action="wait", ms=5000)
        with patch.object(jobset_dsl, "load_coords", return_value={}):
            for action in (dict(type="action", action="bean"),
                           dict(type="feed", key="feed", cells=["格子1_1"])):
                with self.subTest(action=action), self.assertRaisesRegex(ValueError, "boss.*loop"):
                    jobset_compile.compile_jobset({"tables": [{"boss": {"loop_chain": [wait, action]}}]})

    def test_android_default_coords_unchanged(self):
        os.environ.pop("MAAPVZ_IOS_RUNTIME_CONFIG", None)
        android_coords = jobset_dsl.load_coords()
        self.assertEqual(android_coords["种植物_初始化_第一个槽位"], [57, 120])
        self.assertEqual(android_coords["加速"], [1171, 35])

    def test_android_compile_jobset_regression(self):
        os.environ.pop("MAAPVZ_IOS_RUNTIME_CONFIG", None)
        raw = json.loads((ROOT / "ios/tests/fixtures/jobsets/ios-regression-fixture.json").read_text(encoding="utf-8"))
        out = jobset_compile.compile_jobset(raw)
        self.assertEqual(out["format"], 2)
        self.assertEqual(out["tables"][0]["compiled"]["v"], 3)
        self.assertIn("无尽挑战_组合动作_收尾", out["tables"][0]["compiled"]["normal"])

    def test_ios_runtime_config_reload_and_noint_end_chain_in_agent_subprocess(self):
        snap = LayoutProvider().resolve(Size(1558, 720), "battle")
        coords = CoordinateProvider.resolve_coords(snap)
        for key in (
            "种植物_初始化_第一个槽位",
            "种植物_初始化_格子1_1",
            "种植物_初始化_格子9_5",
            "种植物_初始化_能量豆位置",
            "种植物_初始化_铲子位置",
            "神器_初始化_神器位置",
            "加速",
            "下一波",
        ):
            self.assertIn(key, coords)

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            cfg_path = Path(tmp) / "ios_runtime_coords.json"
            CoordinateProvider.write_runtime_config(cfg_path, snap)

            jobset_path = ROOT / "ios/tests/fixtures/jobsets/ios-regression-fixture.json"
            script = f"""
import json, os, sys, time
from types import SimpleNamespace
from unittest.mock import Mock
sys.path.insert(0, {str(ROOT / 'agent')!r})
from actions.batch_swipe import BatchSwipe
from jobset import dsl

c = dsl.load_coords()
assert c['种植物_初始化_第一个槽位'] == [148, 118]
BatchSwipe.configure_runtime_coords({str(cfg_path)!r})
assert BatchSwipe.COORDS['种植物_初始化_第一个槽位'] == (148, 118)
assert BatchSwipe._GUARD_ROI_OVERRIDE[(642, 580, 312, 135)] == (781, 580, 312, 135)

# Verify dynamic hot-reload on file mtime/content change
payload = json.loads(open({str(cfg_path)!r}, 'r', encoding='utf-8').read())
payload['coords']['种植物_初始化_第一个槽位'] = [150, 120]
time.sleep(0.05)
with open({str(cfg_path)!r}, 'w', encoding='utf-8') as f:
    json.dump(payload, f)
BatchSwipe._reload_runtime_coords_if_changed()
assert BatchSwipe.COORDS['种植物_初始化_第一个槽位'] == (150, 120)

# Restore original and execute real end-chain with mock controller to verify noint 0ms gap
payload['coords']['种植物_初始化_第一个槽位'] = [148, 118]
time.sleep(0.05)
with open({str(cfg_path)!r}, 'w', encoding='utf-8') as f:
    json.dump(payload, f)
BatchSwipe._reload_runtime_coords_if_changed()

raw_js = json.loads(open({str(jobset_path)!r}, 'r', encoding='utf-8').read())
dsl_str = raw_js['tables'][0]['compiled']['normal']['无尽挑战_组合动作_收尾']['custom_action_param']
# Replace sleeps with tiny values for fast test while preserving/testing noint block deterministically
dsl_str = dsl_str.replace('sleep:0.5', 'sleep:0.01').replace('sleep:2', 'sleep:0.01').replace('sleep:6', 'sleep:0.01').replace('sleep:5', 'sleep:0.01')
if '「' not in dsl_str:
    dsl_str = dsl_str.replace(
        'swipe:种植物_初始化_第八个槽位,种植物_初始化_格子8_2,80;swipe:种植物_初始化_第八个槽位,种植物_初始化_格子8_4,80',
        '「swipe:种植物_初始化_第八个槽位,种植物_初始化_格子8_2,80;swipe:种植物_初始化_第八个槽位,种植物_初始化_格子8_4,80」',
    )

events = []
ctrl = Mock()
def _mk_swipe(x1, y1, x2, y2, dur):
    events.append(('swipe', (x1, y1), (x2, y2), dur, time.perf_counter()))
    j = Mock(); j.wait.return_value = j; j.succeeded = True; return j
def _mk_click(x, y):
    events.append(('click', (x, y), time.perf_counter()))
    j = Mock(); j.wait.return_value = j; j.succeeded = True; return j
ctrl.post_swipe.side_effect = _mk_swipe
ctrl.post_click.side_effect = _mk_click
ctrl.post_screencap.return_value.wait.return_value.get.return_value = None

ctx = SimpleNamespace(tasker=SimpleNamespace(controller=ctrl, stopping=False))
argv = SimpleNamespace(custom_action_param=dsl_str, node_name='test_end', task_detail=SimpleNamespace(task_id=1, entry='test'))
bs = BatchSwipe()
ok = bs.run(ctx, argv)
assert ok, 'BatchSwipe end chain failed'
# Steps 2,3,4 in events (0-indexed: swipe shovel, click speed, swipe slot7, swipe slot8, swipe slot8)
assert events[2][1] == (148, 544) and events[2][2] == tuple(payload['coords']['种植物_初始化_格子9_3'])
assert events[3][1] == (148, 615) and events[3][2] == tuple(payload['coords']['种植物_初始化_格子8_2'])
assert events[4][1] == (148, 615) and events[4][2] == tuple(payload['coords']['种植物_初始化_格子8_4'])
# Gap between the two cabbage swipes inside noint must be < 0.05s (no 0.1s INTERVAL sleep)
gap_s = events[4][4] - events[3][4]
assert gap_s < 0.05, f'Expected 0ms app gap inside noint, got {{gap_s}}'

# Verify layout_safe=False blocks BatchSwipe.run()
payload['layout_safe'] = False
time.sleep(0.05)
with open({str(cfg_path)!r}, 'w', encoding='utf-8') as f:
    json.dump(payload, f)
blocked = bs.run(ctx, argv)
assert blocked is False, 'Expected BatchSwipe to refuse when layout_safe=False'

# Verify mid-chain _watch_check() hot-reloads updated coordinates
payload['layout_safe'] = True
payload['coords']['神器_初始化_葫芦大体型'] = [1112, 580]
time.sleep(0.05)
with open({str(cfg_path)!r}, 'w', encoding='utf-8') as f:
    json.dump(payload, f)
ctx.run_recognition = Mock(return_value=None)
bs._watch_check(ctx, ctrl, [{{'kind': 'ref', 'nodes': [{{'name': 'dummy', 'invert': False}}]}}])
assert BatchSwipe.COORDS['神器_初始化_葫芦大体型'] == (1112, 580)
print('AGENT_OK', len(events), round(gap_s * 1000, 2))
"""
            env = os.environ.copy()
            env["MAAPVZ_IOS_RUNTIME_CONFIG"] = str(cfg_path)
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", "-c", script],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            self.assertIn("AGENT_OK", proc.stdout)

    def test_inspector_flask_api_smoke(self):
        app = create_inspector_app(
            image_path=str(ROOT / "ios/tests/fixtures/replay/inspector-battle.png")
        )
        client = app.test_client()
        r_state = client.get("/api/state?scene=battle")
        self.assertEqual(r_state.status_code, 200)
        d_state = r_state.get_json()
        self.assertEqual(d_state["profile"], "phone-wide")
        self.assertEqual(d_state["detected"]["base"], "battle")

        r_trace = client.post("/api/trace", json={"x": 148, "y": 118, "strategy": "left", "scene": "battle"})
        self.assertEqual(r_trace.status_code, 200)
        self.assertEqual(r_trace.get_json()["reference"]["x"], 148.0)

        r_exp = client.get("/api/export?scene=battle")
        self.assertEqual(r_exp.status_code, 200)
        self.assertIn("种植物_初始化_格子1_1", r_exp.get_json()["coords"])

        # Run /api/dry_run in a subprocess so BatchSwipe's @AgentServer decorator
        # doesn't switch the test-runner process into AgentServer mode.
        dry_script = (
            "import sys; "
            f"sys.path.insert(0, {str(ROOT)!r}); "
            "from ios.tools.layout_inspector import create_inspector_app; "
            f"app = create_inspector_app(image_path={str(ROOT / 'ios/tests/fixtures/replay/inspector-battle.png')!r}); "
            "r = app.test_client().post('/api/dry_run', json={'jobset': "
            f"{str(ROOT / 'ios/tests/fixtures/jobsets/ios-regression-fixture.json')!r}, 'chain': 'end'}}); "
            "assert r.status_code == 200 and r.get_json()['missing_coords'] == []; "
            "print('DRY_API_OK')"
        )
        proc = subprocess.run([sys.executable, "-X", "utf8", "-c", dry_script], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("DRY_API_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()

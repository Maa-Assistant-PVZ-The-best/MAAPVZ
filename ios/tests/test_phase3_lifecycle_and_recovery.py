"""Phase 3 lifecycle, exception recovery, SelectPlants iOS hook, and BatchSwipe scene-exit tests."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ios.controller import IOSPlatformController
from ios.geometry import LayoutProvider, OrientationError, Size
from ios.resource_adapter import ResourceAdapter, audit_pipeline_geometry
from ios.scenes import SceneResolver


class _FakeJob:
    def __init__(self, succeeded: bool = True, value=None):
        self.succeeded = succeeded
        self.done = True
        self._value = value

    def wait(self):
        return self

    def get(self):
        return self._value


class _FakeNative:
    def __init__(self, frames=None, connected: bool = True, click_ok: bool = True):
        self.connected = connected
        self.uuid = "00008101-FAKE-UDID"
        self.frames = list(frames or [])
        self.click_ok = click_ok
        self.clicks = []

    def post_screencap(self):
        frame = self.frames.pop(0) if len(self.frames) > 1 else (self.frames[0] if self.frames else None)
        return _FakeJob(succeeded=frame is not None, value=frame)

    def post_click(self, x: int, y: int):
        self.clicks.append((x, y))
        return _FakeJob(succeeded=self.click_ok, value=self.click_ok)


class Phase3LifecycleAndRecoveryTests(unittest.TestCase):
    def test_cold_start_portrait_screencap_allowed_but_touch_blocked(self):
        portrait = np.full((1558, 720, 3), 120, dtype=np.uint8)
        landscape = np.full((720, 1558, 3), 120, dtype=np.uint8)
        native = _FakeNative([portrait, landscape])
        ctrl = IOSPlatformController(
            native,
            "com.popcap.ios.chs.PVZ2",
            allow_portrait_screencap=True,
        )
        try:
            f1 = ctrl.screencap()
            self.assertEqual(f1.shape[:2], (1558, 720))
            self.assertEqual(ctrl.frame_size, Size(720, 1558))
            # Touch must still be blocked on portrait frames
            self.assertFalse(ctrl.click(100, 100))
            self.assertIn("landscape", str(ctrl.error))
            self.assertEqual(native.clicks, [])

            ctrl.error = None
            f2 = ctrl.screencap()
            self.assertEqual(f2.shape[:2], (720, 1558))
            self.assertTrue(ctrl.click(200, 200))
            self.assertEqual(native.clicks, [(200, 200)])
        finally:
            ctrl.release()

    def test_black_frame_tolerance_and_screencap_failure(self):
        black = np.zeros((720, 1558, 3), dtype=np.uint8)
        ctrl_strict = IOSPlatformController(_FakeNative([black]), "com.popcap.ios.chs.PVZ2")
        try:
            with self.assertRaises(RuntimeError):
                ctrl_strict.screencap()
        finally:
            ctrl_strict.release()

        ctrl_boot = IOSPlatformController(
            _FakeNative([black]),
            "com.popcap.ios.chs.PVZ2",
            allow_black_frames=True,
        )
        try:
            frame = ctrl_boot.screencap()
            self.assertEqual(frame.shape[:2], (720, 1558))
        finally:
            ctrl_boot.release()

        ctrl_fail = IOSPlatformController(_FakeNative([None]), "com.popcap.ios.chs.PVZ2")
        try:
            with self.assertRaises(RuntimeError):
                ctrl_fail.screencap()
            self.assertIsNotNone(ctrl_fail.error)
        finally:
            ctrl_fail.release()

    def test_unknown_scene_diagnostic_throttling_preserves_safety(self):
        blank = np.full((720, 1558, 3), 30, dtype=np.uint8)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            diag_dir = Path(tmp) / "diag"
            sr = SceneResolver(LayoutProvider(), diagnostic_dir=diag_dir)
            for _ in range(6):
                state, snap = sr.resolve(blank)
                self.assertEqual(state.base_scene, "unknown")
                self.assertFalse(state.is_safe)
                self.assertIsNone(snap)
            saved = list(diag_dir.glob("diag_unknown_*.png"))
            self.assertEqual(len(saved), 3)

    def test_resource_adapter_all_widths_and_no_leftover_strategy(self):
        adapter = ResourceAdapter()
        audit = audit_pipeline_geometry(ROOT / "ios" / "resources" / "pipeline")
        self.assertGreater(audit["counts"]["roi"], 20)

        for width in (960, 1040, 1100, 1280, 1558, 1565, 1800):
            overrides = adapter.build_overrides(Size(width, 720))
            for node, body in overrides.items():
                self.assertNotIn("_ios_strategy", body, f"{node} leaked _ios_strategy")
                if isinstance(body.get("roi"), list) and len(body["roi"]) == 4:
                    x, y, w, h = body["roi"]
                    self.assertGreaterEqual(x, 0, f"{node} @ {width}: x={x}")
                    self.assertGreaterEqual(y, 0, f"{node} @ {width}: y={y}")
                    self.assertLessEqual(x + w, width, f"{node} @ {width}: x+w={x+w}")
                    self.assertLessEqual(y + h, 720, f"{node} @ {width}: y+h={y+h}")

    def test_batch_swipe_settlement_exit_and_unsafe_block_in_subprocess(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            cfg = Path(tmp) / "runtime.json"
            cfg.write_text(
                json.dumps(
                    {
                        "platform": "ios",
                        "layout_safe": True,
                        "scene": "settlement",
                        "coords": {"settlement_continue": [964, 623]},
                        "guard_roi_map": {},
                    }
                ),
                encoding="utf-8",
            )
            script = (
                "import json, sys, time\n"
                "from pathlib import Path\n"
                "sys.path.insert(0, str(Path('agent').resolve()))\n"
                "from actions.batch_swipe import BatchSwipe\n"
                "BatchSwipe.configure_runtime_coords(sys.argv[1])\n"
                "bs = BatchSwipe()\n"
                "class Arg:\n"
                "    custom_action_param = 'swipe:种植物_初始化_第二个槽位,种植物_初始化_格子1_1,80'\n"
                "    node_name = 'n'\n"
                "class Ctl:\n"
                "    def post_click(self, *a): return None\n"
                "    def post_swipe(self, *a): return None\n"
                "class Ctx:\n"
                "    tasker = type('T', (), {'controller': Ctl()})()\n"
                "ok_settle = bs.run(Ctx(), Arg())\n"
                "assert ok_settle is True, f'expected True on settlement, got {ok_settle}'\n"
                "time.sleep(0.02)\n"
                "Path(sys.argv[1]).write_text(json.dumps({'platform':'ios','layout_safe':False,'scene':'unknown','coords':{}}), encoding='utf-8')\n"
                "ok_unsafe = bs.run(Ctx(), Arg())\n"
                "assert ok_unsafe is False, f'expected False on unsafe, got {ok_unsafe}'\n"
                "print('SUBPROCESS_OK')\n"
            )
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", "-c", script, str(cfg)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            self.assertIn("SUBPROCESS_OK", proc.stdout)

    def test_select_plants_env_gate_android_vs_ios_in_subprocess(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            cfg = Path(tmp) / "runtime.json"
            cfg.write_text(
                json.dumps(
                    {
                        "platform": "ios",
                        "layout_safe": True,
                        "scene": "selection",
                        "coords": {
                            f"种植物_初始化_第{cn}个槽位": [39, 75 + i * 70]
                            for i, cn in enumerate("一二三四五六七八")
                        },
                        "rois": {"squad_col_roi": [220, 125, 85, 566]},
                    }
                ),
                encoding="utf-8",
            )
            script = (
                "import os, sys; from pathlib import Path; "
                "sys.path.insert(0, str(Path('agent').resolve())); "
                "sys.path.insert(0, str(Path('agent/select_plant').resolve())); "
                "from select_plant.custom_select_plant import SelectPlants, _load_ios_runtime_cfg; "
                "assert _load_ios_runtime_cfg() == {}; "
                "os.environ['MAAPVZ_IOS_RUNTIME_CONFIG'] = sys.argv[1]; "
                "cfg = _load_ios_runtime_cfg(); "
                "assert cfg['rois']['squad_col_roi'] == [220, 125, 85, 566]; "
                "slots = SelectPlants._load_coords_slot_xy(); "
                "assert slots[0] == [39, 75] and len(slots) == 8; "
                "print('SELECT_PLANTS_OK')"
            )
            env = os.environ.copy()
            env.pop("MAAPVZ_IOS_RUNTIME_CONFIG", None)
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", "-c", script, str(cfg)],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            self.assertIn("SELECT_PLANTS_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()

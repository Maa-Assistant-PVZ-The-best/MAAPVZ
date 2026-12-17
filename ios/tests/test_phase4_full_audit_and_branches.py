"""Phase 4 tests: full node audit, restart chain, multi-width overrides, NodeLog, Inspector, and real MaaFW offline branch replays."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT), str(ROOT / "ios"), str(ROOT / "agent")):
    if p not in sys.path:
        sys.path.insert(0, p)

from ios.geometry import Size
from ios.resource_adapter import ResourceAdapter
from ios.scenes import SceneResolver
from ios.geometry import LayoutProvider
from ios.tasks import NodeLog, write_failure_diagnostics
from ios.tools.audit_ios_nodes import load_android_nodes, run_audit
from ios.tools.layout_inspector import create_inspector_app


def _load_bgr(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        rgb = np.asarray(im.convert("RGB"))
    return np.ascontiguousarray(rgb[:, :, ::-1])


class Phase4FullAuditAndBranchTests(unittest.TestCase):
    def test_full_node_audit_zero_parse_errors_and_zero_unaudited(self):
        records, summary, parse_errors, issues = run_audit(write_files=False, check_upstream=True)
        self.assertEqual(parse_errors, [])
        self.assertEqual(issues, [])
        self.assertEqual(summary["unaudited_count"], 0)
        self.assertGreater(summary["total_nodes"], 1400)
        by_name = {r["name"]: r for r in records}
        for n in ("通用_重开_暂停", "通用_重开", "iOS_通用_重开_二次确认", "无尽挑战_收尾重开"):
            self.assertIn(n, by_name)
            self.assertEqual(by_name[n]["status"], "verified-offline")

    def test_save_conflict_nodes_stay_disabled(self):
        ov = ResourceAdapter().build_overrides(Size(1558, 720))
        for n in ("开始游戏_使用云端进度", "开始游戏_使用本地进度", "开始游戏_存档覆盖", "开始游戏_最新进度"):
            self.assertIs(ov[n]["enabled"], False, f"{n} must stay disabled for safety")

    def test_all_ios_overrides_multi_width_bounds(self):
        adapter = ResourceAdapter()
        for w in (960, 1040, 1100, 1280, 1400, 1558, 1565):
            ov = adapter.build_overrides(Size(w, 720))
            for node, body in ov.items():
                self.assertNotIn("_ios_strategy", body, f"{node} @ {w}")
                for k in ("roi", "target", "begin", "end"):
                    val = body.get(k)
                    if isinstance(val, list) and len(val) >= 2 and isinstance(val[0], (int, float)):
                        if not (k == "roi" and body.get("roi", [0])[0] < 0):
                            self.assertGreaterEqual(val[0], 0, f"{node}.{k} @ {w}: {val}")
                            self.assertGreaterEqual(val[1], 0, f"{node}.{k} @ {w}: {val}")
                            self.assertLessEqual(val[0], w, f"{node}.{k} @ {w}: {val}")
                            self.assertLessEqual(val[1], 720, f"{node}.{k} @ {w}: {val}")

    def test_audit_task_overrides_detects_unadapted_android_geometry(self):
        android_nodes, _ = load_android_nodes()
        ov = ResourceAdapter().build_overrides(Size(1558, 720))
        unadapted = ResourceAdapter().audit_task_overrides(["无尽补给_使用金币查看", "通用_重开"], android_nodes, ov)
        names = [u["node"] for u in unadapted]
        self.assertIn("无尽补给_使用金币查看", names)
        self.assertNotIn("通用_重开", names)

    def test_node_log_suppresses_empty_name_and_writes_failure_bundle(self):
        from maa.event_sink import NotificationType

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            mock_res = Mock()
            mock_res.get_node_object.return_value = SimpleNamespace(
                recognition=SimpleNamespace(param=SimpleNamespace(roi=[680, 522, 198, 56]))
            )
            session = SimpleNamespace(
                folder=tmp_dir,
                controller=SimpleNamespace(cached_image=np.zeros((720, 1558, 3), dtype=np.uint8)),
                resource=mock_res,
                last=np.zeros((720, 1558, 3), dtype=np.uint8),
                save=lambda name: None,
            )
            sink = NodeLog(session)
            ctx = Mock()
            sink.on_node_pipeline_node(ctx, NotificationType.Starting, SimpleNamespace(name="BatchSwipe_MultiSwipe"))
            sink.on_node_action(ctx, NotificationType.Starting, SimpleNamespace(name=""))
            self.assertEqual(sink.names, [])
            sink.on_node_recognition(ctx, NotificationType.Failed, SimpleNamespace(name="通用_重开"))
            sink.on_node_next_list(ctx, NotificationType.Failed, SimpleNamespace(name="通用_重开", list=[SimpleNamespace(name="iOS_通用_重开_二次确认")]))
            write_failure_diagnostics(session, "无尽挑战_前置检查_ref", sink, "test failure")
            self.assertTrue((tmp_dir / "failure_report.json").is_file())
            self.assertTrue((tmp_dir / "failure_roi_overlay.png").is_file())
            rep = json.loads((tmp_dir / "failure_report.json").read_text(encoding="utf-8"))
            self.assertEqual(rep["last_failed_reco"], "通用_重开")
            self.assertIn("通用_重开", rep["candidate_rois_frame"])

    def test_inspector_node_calibration_api_smoke(self):
        img_path = ROOT / "ios/tests/fixtures/replay/pause-menu.png"
        app = create_inspector_app(image_path=str(img_path))
        client = app.test_client()
        r_tasks = client.get("/api/nodes/tasks").get_json()
        self.assertIn("无尽挑战(beta)", r_tasks["tasks"])
        r_list = client.get("/api/nodes?search=通用_重开").get_json()
        self.assertGreaterEqual(r_list["total"], 2)
        r_detail = client.get("/api/nodes/通用_重开").get_json()
        self.assertTrue(r_detail["ok"])
        self.assertEqual(r_detail["effective_frame_override"]["roi"], [680, 522, 198, 56])

    def test_real_maafw_offline_branch_replays(self):
        import subprocess
        script = f"""
import sys
from pathlib import Path
import numpy as np
from PIL import Image
from maa.controller import CustomController
from maa.resource import Resource
from maa.tasker import Tasker

ROOT = Path({str(ROOT)!r})
sys.path.insert(0, str(ROOT))
from ios.geometry import Size, LayoutProvider
from ios.resource_adapter import ResourceAdapter
from ios.scenes import SceneResolver

def _load_bgr(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        rgb = np.asarray(im.convert("RGB"))
    return np.ascontiguousarray(rgb[:, :, ::-1])

res = Resource()
res.use_cpu()
res.post_bundle(ROOT / "assets" / "resource").wait()
res.post_bundle(ROOT / "ios" / "resources").wait()
ov = ResourceAdapter().build_overrides(Size(1558, 720))
assert res.override_pipeline(ov)

class _BufCtrl(CustomController):
    def connect(self): return True
    def request_uuid(self): return "offline_replay"
    def screencap(self): return np.zeros((720, 1558, 3), dtype=np.uint8)

ctrl = _BufCtrl()
ctrl.post_connection().wait()
tasker = Tasker()
assert tasker.bind(res, ctrl)

def _hit(node_name: str, rel_img: str) -> bool:
    defn = res.get_node_object(node_name)
    assert defn is not None, f"missing node {{node_name}}"
    bgr = _load_bgr(ROOT / rel_img)
    job = tasker.post_recognition(defn.recognition.type, defn.recognition.param, bgr).wait()
    d = job.get()
    r = d.nodes[-1].recognition if d and d.nodes else None
    return bool(r and r.hit)

assert _hit("无尽挑战_收尾重开", "ios/tests/fixtures/replay/pause-click-anchor.png")
assert _hit("通用_重开_暂停", "ios/tests/fixtures/replay/pause-click-anchor.png")
assert _hit("通用_重开", "ios/tests/fixtures/replay/pause-menu.png")
assert not _hit("iOS_通用_重开_二次确认", "ios/tests/fixtures/replay/pause-menu.png")
assert _hit("iOS_通用_重开_二次确认", "ios/tests/fixtures/replay/restart-confirmation.png")
assert _hit("无尽挑战_战前动作_继续", "ios/tests/fixtures/replay/pause-menu.png")
assert _hit("无尽挑战_局内识别boss关", "ios/tests/fixtures/replay/endless-boss-frame.png")
assert _hit("无尽挑战_收尾", "ios/tests/fixtures/replay/endless-last-wave.png")
assert _hit("无尽局内_继续挑战", "ios/tests/fixtures/replay/endless-win.png")
assert _hit("无尽挑战_失败", "ios/tests/fixtures/replay/endless-defeat.png")
assert _hit("无尽挑战_核对神器", "ios/tests/fixtures/replay/artifact-menu.png")

resolver = SceneResolver(LayoutProvider())
st, snap = resolver.resolve(_load_bgr(ROOT / "ios/tests/fixtures/replay/green-effects-frame.png"))
assert st.base_scene == "battle" and snap is not None
print("REPLAY_OK")
"""
        proc = subprocess.run([sys.executable, "-X", "utf8", "-c", script], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("REPLAY_OK", proc.stdout)

    def test_jobset_restart_tick_and_batch_swipe_breakpoint_reset(self):
        import subprocess
        script = f"""
import sys
from types import SimpleNamespace
sys.path.insert(0, {str(ROOT / 'agent')!r})
from jobset import runtime as js_rt

js_rt._reset_run_state()
tables = [
    SimpleNamespace(index=0, on_restart={{"count": 2, "to": 2}}),
    SimpleNamespace(index=1, on_restart={{}}),
]
js = SimpleNamespace(tables=tables, pick_table=lambda lv: tables[0])
js_rt._special_restart_tick(js, 86)
st = js_rt._special_state(86)
assert st["restart"] == 1 and not st.get("active")
js_rt._special_restart_tick(js, 86)
st = js_rt._special_state(86)
assert st["active"] == 2 and st["restart"] == 0
print("TICK_OK")
"""
        proc = subprocess.run([sys.executable, "-X", "utf8", "-c", script], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("TICK_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()

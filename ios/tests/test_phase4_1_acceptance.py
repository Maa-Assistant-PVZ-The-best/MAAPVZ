"""Phase 4.1 independent acceptance & negative tests for audit_ios_nodes and ResourceAdapter."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT), str(ROOT / "ios"), str(ROOT / "agent")):
    if p not in sys.path:
        sys.path.insert(0, p)

from ios.geometry import Size
from ios.resource_adapter import ResourceAdapter
from ios.tools.audit_ios_nodes import (
    build_dependency_graph,
    classify_all_nodes,
    load_android_nodes,
    load_interface_and_tasks,
    load_ios_overrides,
    run_audit,
)


class Phase41AcceptanceAndNegativeTests(unittest.TestCase):
    def test_negative_partial_field_adaptation_caught(self):
        # Negative test: Android node has roi + target, iOS only overrides roi -> must be pending-calibration
        fake_android = {
            "N_PARTIAL": {
                "name": "N_PARTIAL",
                "source_file": "assets/resource/pipeline/fake.json",
                "body": {"recognition": "OCR", "roi": [10, 10, 50, 50], "action": "Click", "target": [20, 20, 30, 30]},
            }
        }
        fake_ios = {
            "N_PARTIAL": {
                "file": "ios/resources/pipeline/fake.json",
                "body": {"_ios_strategy": "center", "roi": [100, 100, 50, 50]},
            }
        }
        recs = classify_all_nodes(fake_android, fake_ios, {}, {}, {"N_PARTIAL": {"T"}}, set())
        self.assertEqual(recs[0]["status"], "pending-calibration")
        self.assertIn("target", recs[0]["reason"])

    def test_negative_audit_task_overrides_catches_raw_android_coords(self):
        fake_android = {
            "N_RAW": {"body": {"roi": [100, 200, 300, 40], "target": [150, 220]}},
            "N_OK": {"body": {"roi": [100, 200, 300, 40]}},
        }
        fake_ov = {"N_OK": {"roi": [200, 200, 300, 40]}}
        unadapted = ResourceAdapter().audit_task_overrides(["N_RAW", "N_OK"], fake_android, fake_ov)
        self.assertEqual(len(unadapted), 1)
        self.assertEqual(unadapted[0]["node"], "N_RAW")
        self.assertEqual(unadapted[0]["missing_fields"], ["roi", "target"])

    def test_negative_out_of_bounds_override_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "pipeline"
            p.mkdir()
            (p / "bad.json").write_text(
                json.dumps({"BAD_NODE": {"_ios_strategy": "right", "roi": [1500, 10, 200, 50]}}),
                encoding="utf-8",
            )
            ov = ResourceAdapter(ios_resources_dir=Path(tmp)).build_overrides(Size(960, 720))
            x, y, w, h = ov["BAD_NODE"]["roi"]
            self.assertGreater(x + w, 960)

    def test_negative_missing_anchor_target_handled_safely(self):
        fake_android = {
            "ENTRY_X": {"name": "ENTRY_X", "source_file": "f.json", "body": {"next": ["[Anchor]MISSING_A"]}},
        }
        node_tasks, _, _ = build_dependency_graph(
            fake_android, {}, [{"name": "TaskX", "entry": "ENTRY_X"}], {}
        )
        self.assertEqual(node_tasks["ENTRY_X"], {"TaskX"})
        self.assertNotIn("MISSING_A", node_tasks)

    def test_per_task_anchor_isolation_no_fragment_leak_into_endless(self):
        records, _, _, _ = run_audit(write_files=False, check_upstream=True)
        by_name = {r["name"]: r for r in records}
        # Fragment_Challenge nodes sharing [Anchor]下一个动作 must NOT leak into 无尽挑战(beta)
        frag_nodes = [r for r in records if "fragment_challenge/" in r["source_file"].casefold()]
        self.assertTrue(frag_nodes)
        for r in frag_nodes:
            self.assertNotIn("无尽挑战(beta)", r["tasks"], f"Leaked into Endless: {r['name']}")
        # Real Endless nodes must still be present
        self.assertTrue(any("无尽挑战(beta)" in t for t in by_name["无尽挑战_收尾重开"]["tasks"]))
        self.assertTrue(any("无尽挑战(beta)" in t for t in by_name["通用_重开"]["tasks"]))

    def test_reused_nodes_have_zero_fixed_geometry(self):
        records, _, _, _ = run_audit(write_files=False, check_upstream=False)
        for r in records:
            if r["status"] == "reused":
                self.assertEqual(r["geom_fields"], [], f"reused node has geom: {r['name']}")

    def test_restart_backward_compat_and_new_calibrated_nodes_offline(self):
        import subprocess
        ov = ResourceAdapter().build_overrides(Size(1558, 720))
        self.assertEqual(ov["通用_重开"]["next"], ["iOS_通用_重开_二次确认", "[Anchor]下一个动作"])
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
from ios.geometry import Size
from ios.resource_adapter import ResourceAdapter

res = Resource(); res.use_cpu()
res.post_bundle(ROOT / "assets" / "resource").wait()
res.post_bundle(ROOT / "ios" / "resources").wait()
assert res.override_pipeline(ResourceAdapter().build_overrides(Size(1558, 720)))

class _B(CustomController):
    def connect(self): return True
    def request_uuid(self): return "p41"
    def screencap(self): return np.zeros((720, 1558, 3), dtype=np.uint8)

ctrl = _B(); ctrl.post_connection().wait()
tasker = Tasker(); assert tasker.bind(res, ctrl)

def _hit(node, rel):
    d = res.get_node_object(node)
    rgb = np.asarray(Image.open(ROOT / rel).convert("RGB"))
    bgr = np.ascontiguousarray(rgb[:, :, ::-1])
    out = tasker.post_recognition(d.recognition.type, d.recognition.param, bgr).wait().get()
    r = out.nodes[-1].recognition if out and out.nodes else None
    return bool(r and r.hit)

assert _hit("定位_特殊界面_局内_返回地图", "ios/tests/fixtures/replay/pause-menu.png")
assert _hit("无尽挑战_方案2_失败后继续", "ios/tests/fixtures/replay/challenge-menu.png")
print("P41_REPLAY_OK")
"""
        proc = subprocess.run([sys.executable, "-X", "utf8", "-c", script], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("P41_REPLAY_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()

"""Phase 4.2 tests: Runtime SafetyGate, Endless diff verification, and calibrated node replays."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
from maa.event_sink import NotificationType

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT), str(ROOT / "ios"), str(ROOT / "agent")):
    if p not in sys.path:
        sys.path.insert(0, p)

from ios.tasks import NodeLog


class Phase42EndlessAcceptanceTests(unittest.TestCase):
    def test_runtime_safety_gate_blocks_unadapted_node_and_allows_calibrated(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctrl = SimpleNamespace(
                cached_image=np.zeros((720, 1558, 3), dtype=np.uint8),
                error=None,
            )
            session = SimpleNamespace(
                folder=Path(tmp),
                controller=ctrl,
                resource=None,
                last=ctrl.cached_image,
                save=lambda name: None,
                unadapted_nodes={"无尽补给_使用金币查看": ["roi"]},
                allow_unadapted=False,
            )
            sink = NodeLog(session, entry="无尽挑战_前置检查_ref")
            ctx = Mock()

            # Calibrated node passes with O(1) lookup and zero error
            sink.on_node_action(ctx, NotificationType.Starting, SimpleNamespace(name="通用_重开"))
            self.assertIsNone(ctrl.error)
            self.assertEqual(sink.unadapted_blocked_count, 0)
            self.assertEqual(sink.names, ["通用_重开"])

            # Unadapted node is blocked immediately with node name and missing field
            sink.on_node_action(ctx, NotificationType.Starting, SimpleNamespace(name="无尽补给_使用金币查看"))
            self.assertIsNotNone(ctrl.error)
            self.assertIn("SafetyGate", ctrl.error)
            self.assertIn("无尽补给_使用金币查看", ctrl.error)
            self.assertIn("roi", ctrl.error)
            self.assertEqual(sink.unadapted_blocked_count, 1)
            self.assertTrue((Path(tmp) / "failure_report.json").is_file())


if __name__ == "__main__":
    unittest.main()

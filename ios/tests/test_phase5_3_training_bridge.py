"""Native offline replay: the real stage-14 menu must resume exactly once, without battle input."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
# Unmodified recognition regions, cropped from 20261212-103738-480660/error.png.
FIXTURE = ROOT / "ios/tests/fixtures/phase53_training14_menu_rois.png"


class TestSettlementBridge(unittest.TestCase):
    def test_visible_hud_cannot_hide_victory_on_existing_frame(self):
        import numpy as np
        from PIL import Image
        from ios.geometry import LayoutProvider, Size, detect_content_rect
        from ios.scenes import SceneResolver
        res = SceneResolver(LayoutProvider())
        frame = np.ascontiguousarray(np.asarray(Image.open(
            FIXTURE.with_name("phase53_won_with_battle_hud.png")).convert("RGB"))[:,:,::-1])
        cr = detect_content_rect(frame)
        profile = res.provider.select_profile(Size(frame.shape[1],frame.shape[0]), cr)
        hits = res.detector.detect_all(frame, profile.name, cr, scenes=["battle","settlement"])
        for name in ("battle","settlement"):
            self.assertGreaterEqual(hits.hits[name], hits.required[name])
        for prior in (None, "battle"):
            res._last_known_base = prior
            state, snapshot = res.resolve(frame)
            self.assertEqual(state.base_scene,"settlement")
            self.assertIsNotNone(snapshot)

    def test_real_menu_and_native_dynamic_edge(self):
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", __file__, "--native"],
                              cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=90)
        self.assertEqual(proc.returncode, 0, proc.stderr[-4000:] + proc.stdout[-4000:])
        self.assertIn("NATIVE_BRIDGE_OK", proc.stdout)


def replay():
    import json
    import os
    # Exercise the archival transition bridge, not default original iOS behavior.
    os.environ["MAAPVZ_IOS_RANKED_TRIAL"] = "1"
    from types import SimpleNamespace
    import tempfile
    import numpy as np
    from PIL import Image
    from maa.controller import CustomController
    from maa.custom_action import CustomAction
    from maa.resource import Resource
    from maa.tasker import Tasker
    sys.path[:0] = [str(ROOT), str(ROOT/"agent")]
    from unittest.mock import patch
    from maa.agent.agent_server import AgentServer
    noop = lambda *args, **kwargs: lambda cls: cls
    with patch.object(AgentServer, "custom_action", noop), patch.object(AgentServer, "custom_recognition", noop):
        from actions.batch_swipe import BatchSwipe, IOSRestoreTrainingNext
        from jobset.runtime import _STATE
    from ios.geometry import Size
    from ios.resource_adapter import ResourceAdapter
    from ios.training_menu import _selected_center
    # Never connect to a real phone. Test actual Maa resource, OCR, runtime override and successors.
    menu = np.ascontiguousarray(np.asarray(Image.open(FIXTURE).convert("RGB"))[:,:,::-1])
    boss_menu = np.ascontiguousarray(np.asarray(Image.open(FIXTURE.with_name("phase53_training15_menu_rois.png")).convert("RGB"))[:,:,::-1])
    assert _selected_center(boss_menu,15) and not _selected_center(boss_menu,14)
    assert _selected_center(menu,14) and not _selected_center(menu,15)
    from ios.training_menu import matches
    assert matches(menu,14,lambda _frame,_roi,pattern: pattern != "童话森林",world="神秘埃及")
    assert not matches(menu,14,lambda _frame,_roi,pattern: pattern != "童话森林",world="童话世界")
    assert not matches(menu,14,lambda *_: True,world="未知")
    for x in (510,880):
        ambiguous=boss_menu.copy()
        ambiguous[7:20,x:x+92]=boss_menu[7:20,690:782]
        assert not _selected_center(ambiguous,15)
    records = []
    class OfflineController(CustomController):
        def connect(self): return True
        def request_uuid(self): return "offline-only"
        def screencap(self): return menu.copy()
        def click(self,x,y): records.append(("click",x,y)); return True
        def touch_down(self,contact,x,y,pressure): records.append(("click",x,y)); return True
        def touch_up(self,contact): return True
    source="无尽挑战_组合动作_循环"
    menu_node="无尽训练_继续训练"
    settle="无尽局内_继续挑战"
    defeat="无尽挑战_失败"
    bridge="iOS_无尽_训练菜单交还"
    advance="无尽局内_过关_训练"
    original=[settle,defeat,source]
    _STATE.update(training=True,tracker=SimpleNamespace(count=13))
    class RecordCount(CustomAction):
        def run(self,context,argv):
            old = context.get_node_data(source)["next"]
            assert [v if isinstance(v,str) else v["name"] for v in old] == original, old
            records.append(("advance",_STATE["tracker"].count))
            _STATE["tracker"].count+=1
            return True
    import maa
    from maa.library import Library
    Library.open(Path(maa.__file__).parent/"bin", agent_server=False)
    res=Resource()
    res.use_cpu()
    assert res.post_bundle(ROOT/"assets/resource").wait().succeeded
    assert res.post_bundle(ROOT/"ios/resources").wait().succeeded
    assert res.override_pipeline(ResourceAdapter().build_overrides(Size(1558,720)))
    assert res.register_custom_action("BatchSwipe",BatchSwipe())
    assert res.register_custom_action("IOSRestoreTrainingNext",IOSRestoreTrainingNext())
    assert res.register_custom_action("ReplayCount",RecordCount())
    ctrl=OfflineController()
    assert ctrl.set_screenshot_use_raw_size(True) and ctrl.post_connection().wait().succeeded
    tasker=Tasker()
    assert tasker.bind(res,ctrl)
    with tempfile.TemporaryDirectory() as tmp:
        cfg=Path(tmp)/"coords.json"
        cfg.write_text(json.dumps({"layout_safe": False,"coords":{}}))
        BatchSwipe.configure_runtime_coords(str(cfg))
        override={source:dict(recognition="DirectHit",action="Custom",custom_action="BatchSwipe",
                             custom_action_param="click:种植物_初始化_能量豆位置",next=original),
                  advance:dict(action="Custom",custom_action="ReplayCount",next=[]),
                  menu_node:dict(pre_delay=0,post_delay=0,next=[advance])}
        def run(override, expected=True):
            job=tasker.post_task(source,override).wait()
            result=job.get()
            names=[n.name for n in result.nodes]
            assert job.succeeded == expected, (names, records)
            return names
        assert run(override)==[source,bridge,menu_node,advance],records
        assert [r[0] for r in records]==["click","advance"],records
        assert _STATE["tracker"].count==14
        records.clear()
        assert run(override,False)==[source] and not records  # menu 14, counter already 14
        _STATE["tracker"].count=13
        stop={**override,menu_node:dict(action="DoNothing",pre_delay=0,post_delay=0,next=[])}
        assert run(stop)==[source,bridge,menu_node] and not records
        assert _STATE["tracker"].count==13
        menu = boss_menu
        _STATE["tracker"].count=14
        assert run(override)==[source,bridge,menu_node,advance],records
        assert [r[0] for r in records]==["click","advance"] and _STATE["tracker"].count==15
        records.clear()
        _STATE.update(ios_training_world="神秘埃及")
        assert run(override,False)==[source] and not records  # never advance a different world
        _STATE.pop("ios_training_world")
        _STATE["training"]=False
        assert run(override,False)==[source] and not records
    print("NATIVE_BRIDGE_OK")

if __name__=="__main__":
    if "--native" in sys.argv: replay()
    else: unittest.main()


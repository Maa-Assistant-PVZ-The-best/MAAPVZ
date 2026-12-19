"""The original Endless pipeline owns play; iOS supplies only geometry."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from ios.geometry import CoordinateProvider, LayoutProvider, Size

ROOT = Path(__file__).resolve().parents[2]

class OriginalEndlessPlatformTests(unittest.TestCase):
    def test_original_platform_only_in_agent_subprocess(self):
        child=subprocess.run([sys.executable,"-B","-X","utf8","-m","ios.tests.test_ios_endless_platform_only","--agent-probe"],
            cwd=ROOT,capture_output=True,text=True,encoding="utf8",timeout=20)
        self.assertEqual(child.returncode,0,child.stdout+child.stderr)

class PlatformProbe(unittest.TestCase):
    def verify_geometry_and_author_actions(self):
        from maa.agent.agent_server import AgentServer
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"agent"))
        with patch.object(AgentServer,"custom_action",lambda *_:lambda c:c):
            from actions.batch_swipe import BatchSwipe
            from jobset.runtime import _STATE, _ios_squad_slots_override, NODE_BATTLE_START
        flags={"MAAPVZ_IOS_RUNTIME_CONFIG":"fixture","MAAPVZ_IOS_RANKED_TRIAL":"0","MAAPVZ_IOS_STOCK_EXPERIMENT":"0"}
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ",flags), patch.dict(_STATE,{"ios_endless_world":"神秘埃及"}):
            path=Path(tmp)/"geometry.json"
            for width in (960,1280,1558):
                with self.subTest(width=width):
                    provider=LayoutProvider()
                    base=provider.resolve(Size(width,720),"battle",world="神秘埃及")
                    CoordinateProvider.write_unsafe_runtime_config(
                        path,"special_effect_prevents_optional_UI_recognition",Size(width,720),
                        content_rect=base.content_rect,world="神秘埃及")
                    with patch.object(BatchSwipe,"_RUNTIME_COORDS_PATH",str(path)), patch.object(BatchSwipe,"_RUNTIME_COORDS_MTIME",None):
                        engine=BatchSwipe()
                        old_coords=engine.COORDS
                        arg=SimpleNamespace(node_name="无尽挑战_进入到局内",custom_action_param="click:加速;ref:作者的胜负判断")
                        ctx=object()
                        def original(c,a):
                            self.assertIs(c,ctx);self.assertIs(a,arg)
                            self.assertEqual(a.custom_action_param,"click:加速;ref:作者的胜负判断")
                            self.assertFalse(engine._ios_endless_battle(a))
                            self.assertIsNone(engine._IOS_FRAME_SYNC)
                            self.assertGreater(len(engine.COORDS),10)
                            self.assertTrue(all(0<=xy[0]<width and 0<=xy[1]<720 for xy in engine.COORDS.values()))
                            self.assertTrue(engine._GUARD_ROI_OVERRIDE)
                            return True
                        with (patch.object(engine,"_run_projected",side_effect=original),
                              patch.object(engine,"_ios_recover_transition",side_effect=AssertionError("added guard ran"))):
                            self.assertTrue(engine.run(ctx,arg))
                        self.assertNotIn("COORDS",engine.__dict__)
        with patch.dict("os.environ",flags):
            self.assertNotIn(NODE_BATTLE_START,_ios_squad_slots_override(None,False,False))

if __name__=="__main__":
    if "--agent-probe" in sys.argv:
        PlatformProbe().verify_geometry_and_author_actions()
    else:
        unittest.main()

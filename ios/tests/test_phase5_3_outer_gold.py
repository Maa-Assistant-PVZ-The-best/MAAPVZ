"""Offline acceptance: recorded iPhone colors/geometry, native Maa OCR, guarded fill."""
from pathlib import Path
from types import SimpleNamespace
import os
import sys
import unittest
import subprocess
from unittest.mock import patch

import numpy as np
from PIL import Image

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"agent/select_plant"))
import outer_gold as g


def frame(kind):
    p=ROOT/"ios/tests/fixtures"/f"phase53_outer_{kind}_regions.png"
    return np.ascontiguousarray(np.asarray(Image.open(p).convert("RGB"))[:,:,::-1])


class UI:
    def __init__(self, available, n, bad=False):
        self.available=available.copy()
        self.tab=None
        self.n=n
        self.bad=bad
        self.card_clicks=[]
        self.base=frame("gold")
        self.mid=self.base.shape[1]//2
    def _stopped(self,c): return False
    def _screen(self,ctl):
        im=self.base.copy()
        im[103:115,330:1220]=0
        if self.tab is not None:
            tx=self.mid+g.TAB_X[self.tab]
            im[107:115,tx-32:tx+32]=[15,216,152]
        count=0 if self.tab is None else self.available[self.tab]
        # Real bright gold rails simulate a selectably colored card in the active tab.
        for i,x in enumerate([451,583,715,847,979,1111]):
            for k in [x-59,x+55]:
                im[162:470,k:k+3]=[152,184,204]
                if i<count: im[178:291,k:k+3]=[6,170,245]
        return im
    def _ocr_roi_text(self,c,img,roi):
        if roi[1]==0:return "选择挑战植物"
        if roi[1]==520:return f"{self.n}/80"
        return g.TABS[g.TAB_X.index(roi[0]+66-self.mid)]
    def _click(self,ctl,x,y):
        if y==137:
            self.tab=g.TAB_X.index(x-self.mid)
        else:
            assert self.available[self.tab]>0
            self.card_clicks.append(self.tab)
            if not self.bad:
                self.available[self.tab]-=1; self.n+=1
    def post_swipe(self,*args,**kwargs):
        return SimpleNamespace(wait=lambda:SimpleNamespace(succeeded=True))


class OuterTests(unittest.TestCase):
    def test_saved_cards_and_selected_tabs(self):
        gold=frame("gold"); mixed=frame("mixed"); white=frame("white")
        self.assertEqual(len(g.tile_centers(gold)),12)
        pts=g.tile_centers(mixed)
        self.assertEqual(len(pts),10)
        self.assertFalse(any(x==451 and y<300 for x,y in pts))
        self.assertFalse(any(x==1111 and y>300 for x,y in pts))
        full=g.tile_centers(frame("mixed_full"))
        self.assertEqual(len(full),10)
        self.assertFalse(any(x==451 and y<300 for x,y in full))
        self.assertFalse(any(x==979 and y>300 for x,y in full))
        self.assertTrue(g.tab_active(white,1143))
        self.assertFalse(g.tab_active(white,548))
        self.assertFalse(g.tab_active(gold,548))
    def test_gold_first_then_purple_never_blue(self):
        ui=UI([2,1,3,3,3],77)
        self.assertTrue(g.fill(ui,None,ui,77,log=lambda x:None,wait=lambda _:None))
        self.assertEqual(ui.card_clicks,[0,0,1])
        self.assertEqual(ui.n,80)
    def test_uncertain_count_does_not_repeat_or_fall_back(self):
        ui=UI([1,2,0,0,0],79,bad=True)
        self.assertFalse(g.fill(ui,None,ui,79,log=lambda x:None,wait=lambda _:None))
        self.assertEqual(ui.card_clicks,[0])
    def test_count_decrement_requires_manual_review_not_reclick(self):
        ui=UI([1,0,0,0,0],79,bad=True)
        click=ui._click
        def decreased(ctl,x,y):
            click(ctl,x,y)
            if y!=137: ui.n-=1
        ui._click=decreased
        logs=[]
        self.assertFalse(g.fill(ui,None,ui,79,log=logs.append,wait=lambda _:None))
        self.assertEqual(ui.card_clicks,[0])
        self.assertIn("不盲点还原",logs[-1])
    def test_missing_required_no_tap_or_confirm(self):
        ui=UI([1,2,3,4,5],13)
        self.assertFalse(g.fill(ui,None,ui,14,log=lambda x:None,wait=lambda _:None))
        self.assertIsNone(ui.tab)
    def test_exhausted_is_not_80(self):
        ui=UI([0]*5,76)
        self.assertFalse(g.fill(ui,None,ui,76,log=lambda x:None,wait=lambda _:None))
        self.assertEqual(ui.n,76)
    def test_saved_ocr_and_selectplants_entry(self):
        env={**os.environ,"PYTHONDONTWRITEBYTECODE":"1","MAAPVZ_IOS_RUNTIME_CONFIG":"1"}
        proc=subprocess.run([sys.executable,"-B","-X","utf8",__file__,"--replay"],
                            env=env,cwd=ROOT,capture_output=True,encoding="utf8",timeout=90)
        self.assertEqual(proc.returncode,0,proc.stderr[-3000:]+proc.stdout[-1000:])
        self.assertIn("OUTER_NATIVE_OK",proc.stdout)


def replay():
    import maa
    from maa.library import Library
    from maa.controller import CustomController
    from maa.custom_action import CustomAction
    from maa.resource import Resource
    from maa.tasker import Tasker
    from maa.agent.agent_server import AgentServer
    sys.path.insert(0,str(ROOT/"agent"))
    noop=lambda *a:lambda cls:cls
    with patch.object(AgentServer,"custom_action",noop),patch.object(AgentServer,"custom_recognition",noop):
        from custom_select_plant import SelectPlants
    imgs=[frame(v) for v in ["mixed","gold","white"]]
    class Ctrl(CustomController):
        def request_uuid(self): return "offline-outer-gold"
        def connect(self): return True
        def screencap(self): return imgs[0].copy()
    verified=[]
    class Entry(CustomAction):
        def run(self,c,a):
            ui=SelectPlants()
            for im,val in zip(imgs,[14,80,0]):
                assert ui._ocr_roi_text(c,im,[605,0,348,61])=="选择挑战植物"
                assert ui._ocr_roi_text(c,im,[482,111,132,42])=="橙色植物"
                assert g.read_count(ui._ocr_roi_text(c,im,[531,520,98,46]))==val
            # Drive public SelectPlants.run: mock the stock exact picker/plant API
            # only; the guard, priority filler, routing and count changes are real.
            fake=UI([1,1,0,0,0],78)
            plants=[f"测试{i}" for i in range(78)]
            ps={"无尽局外选卡":True,"品质补卡":True,"植物列表":plants,"详细日志":False}
            import custom_select_plant as mod
            with (patch.object(ui,"_run_endless_select",return_value=True) as exact,
                  patch.object(mod.PL,"resolve",return_value=("fake","橙")),
                  patch.object(mod.PL,"resolve_templates",return_value=["fake"]),
                  patch.object(ui,"_stopped",return_value=False),
                  patch.object(ui,"_screen",side_effect=fake._screen),
                  patch.object(ui,"_ocr_roi_text",side_effect=fake._ocr_roi_text),
                  patch.object(ui,"_click",side_effect=fake._click)):
                ctx=SimpleNamespace(tasker=SimpleNamespace(controller=fake))
                result=ui.run(ctx,SimpleNamespace(custom_action_param=ps))
                assert result.success and exact.call_args.kwargs["strict_frames"]
                assert fake.card_clicks==[0,1] and fake.n==80
                ps["植物列表"]=["模板缺失"]
                with patch.object(mod.PL,"resolve_templates",return_value=[]):
                    assert not ui.run(ctx,SimpleNamespace(custom_action_param=ps)).success
            verified.append(True);return True
    Library.open(Path(maa.__file__).parent/"bin",agent_server=False)
    r=Resource();r.use_cpu();assert r.post_bundle(ROOT/"assets/resource").wait().succeeded
    assert r.register_custom_action("OfflineOuterTest",Entry())
    ctrl=Ctrl();ctrl.set_screenshot_use_raw_size(True);assert ctrl.post_connection().wait().succeeded
    t=Tasker();assert t.bind(r,ctrl)
    node={"recognition":"DirectHit","action":"Custom","custom_action":"OfflineOuterTest","next":[]}
    assert t.post_task("offline",{"offline":node}).wait().succeeded
    assert verified
    print("OUTER_NATIVE_OK")


if __name__=="__main__":
    if "--replay" in sys.argv: replay()
    else: unittest.main()

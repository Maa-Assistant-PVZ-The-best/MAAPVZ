"""Portable policy tests for original white-reset, batched gold and pool confirmation."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import sys,unittest
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/"agent/select_plant"),str(ROOT/"agent")]
import outer_gold as g

REAL80="enabled"
REAL54="incomplete"
WHITE0="white-zero"
WHITE26="white-page"
def frame(label):
    img=np.full((720,1558,3),(61,63,66),np.uint8)
    if label==REAL80:
        img[522:572,994:1142,:]=(26,207,64)
    if label=="pool":
        img[607:627,440:489,:]=(26,207,64)
        img[607:627,910:954,:]=(26,207,64)
    return img

def result(ok=True):
    return SimpleNamespace(wait=lambda:SimpleNamespace(succeeded=ok))

class Fake:
    def __init__(self,n=0, available=0, stall=False):
        self.n=n;self.active=0;self.available=available
        self.stall=stall;self.screens=0;self.events=[];self.ocr_counts=[]
        self.choices=tuple((435+42*i,240) for i in range(12))
        self.used=[]
        self.base=frame(REAL54)
        self.ctx=SimpleNamespace(tasker=SimpleNamespace(controller=self),override_pipeline=self.override)
    def override(self,ops):self.events.append(("route",ops));return True
    def _stopped(self,ctx):return False
    def _screen(self,ctl):
        self.screens+=1
        a=self.base.copy()
        a[1,1,0]=self.n
        return a
    def _ocr_roi_text(self,ctx,image,roi):
        if roi[1]==0:return "选择挑战植物"
        if roi[1] in (104,111,117,123):
            centers=g._tabs(image,"current")
            x=roi[0]+63
            k=min(range(6),key=lambda i:abs(x-centers[i]))
            return (g.ALL,*g.TABS)[k]
        if roi[1] in (512,514):return "确定" if roi[0]>900 else "一键选择"
        return ""
    def post_swipe(self,*a,**kw):self.events.append(("scroll",self.active));return result()
    def post_click(self,x,y):
        self.events.append(("touch",x,y,self.screens))
        if y in (137,144):
            self.active=min(range(6),key=lambda i:abs(x-g._tabs(self.base,"current")[i]))
        elif (x,y)==(800,550):
            self.n=26
        elif (x,y)==(1085,551):
            self.events.append(("commit",self.n))
        elif y==241:
            if not self.stall:self.n-=1
        elif (x,y) in self.choices and not self.stall and self.n<80 and (x,y) not in self.used:
            self.n+=1;self.used.append((x,y))
        return result()
    def count(self,ui,ctx,img):
        n=int(img[1,1,0])
        self.ocr_counts.append(n)
        return n
    def active_tab(self,img,x,**_):
        return abs(x-g._tabs(img,"current")[self.active])<2
    def tiles(self,img,**_):
        return [x for x in self.choices[:self.available] if x not in self.used]

class BatchAndWhite(unittest.TestCase):
    def test_button_colour_fixtures(self):
        self.assertTrue(g.confirm_lit(frame(REAL80),"current"))
        self.assertFalse(g.confirm_lit(frame(REAL54),"current"))
        self.assertFalse(g.confirm_lit(frame(WHITE0),"legacy"))
    def test_expected_80_colour_is_not_enough_when_digits_contradict(self):
        u=Fake(79)
        with patch.object(g,"verified_count",side_effect=u.count),patch.object(g,"confirm_lit",return_value=True):
            self.assertIsNone(g.ready_to_confirm(u,u.ctx,u,"current",wait=lambda *_:None,frames=3))
    def test_incomplete_draft_wont_attempt_any_submit(self):
        u=Fake(54)
        with patch.object(g,"verified_count",return_value=80):
            self.assertIsNone(g.ready_to_confirm(u,u.ctx,u,"current",wait=lambda *_:None,frames=2))
        self.assertEqual(u.events,[])
    def test_accept_two_enabled_game_frames_when_counter_unreadable(self):
        u=Fake(80)
        u.base=frame(REAL80)
        with patch.object(g,"verified_count",return_value=None):
            self.assertIsNotNone(g.ready_to_confirm(u,u.ctx,u,"current",wait=lambda *_:None,frames=3))
        self.assertEqual(u.screens,2)
        self.assertEqual(u.events,[])
    def run_batch(self,*,n=72,available=10,stall=False):
        u=Fake(n,available,stall)
        with (patch.object(g,"verified_count",side_effect=u.count),
              patch.object(g,"confirm_lit",side_effect=lambda im,mode:int(im[1,1,0])==80),
              patch.object(g,"tile_centers",side_effect=u.tiles),patch.object(g,"tab_active",side_effect=u.active_tab),
              patch.object(g,"_card_signature",side_effect=lambda im,x,y:np.array([x,y],dtype=np.int16)),
              patch.object(g,"stationary",return_value=True)):
            ok=g.fill(u,u.ctx,u,n,log=lambda *_:None,wait=lambda *_:None,verified=True,current=True)
        return u,ok
    def test_no_per_filler_ocr_or_frames_before_batch_end(self):
        u,ok=self.run_batch()
        self.assertTrue(ok)
        self.assertEqual(u.ocr_counts,[72,80])
        clicks=[(*a[1:3],a[-1]) for a in u.events if a[0]=="touch" and a[2]==240]
        self.assertGreaterEqual(len(clicks),8)
        self.assertEqual(len({c[:2] for c in clicks}),len(clicks))
        self.assertEqual(len(set(c[-1] for c in clicks[:6])),1)
        self.assertTrue(all(c[-1]!=clicks[0][-1] for c in clicks[6:]))
        self.assertFalse(any(t[0]=="commit" for t in u.events))
        self.assertEqual(u.active,1) # gold only; no user favorite sort or lower rarity
    def test_stalled_cand_is_neither_retapped_nor_treated_as_gold_exhaustion(self):
        u,ok=self.run_batch(n=79,available=1,stall=True)
        self.assertFalse(ok)
        self.assertEqual([t[1:3] for t in u.events if t[0]=="touch" and t[2]==240],[(435,240)])
        self.assertEqual(u.ocr_counts,[79])
        self.assertEqual(u.active,1)
    def test_verified_gold_insufficient_then_next_grade(self):
        u=Fake(79)
        def only_purple(img,**kw):
            return [(435,240)] if u.active==2 and not u.used else []
        with (patch.object(g,"verified_count",side_effect=u.count),
              patch.object(g,"confirm_lit",side_effect=lambda im,mode:int(im[1,1,0])==80),
              patch.object(g,"tile_centers",side_effect=only_purple),patch.object(g,"tab_active",side_effect=u.active_tab),
              patch.object(g,"stationary",return_value=True)):
            self.assertTrue(g.fill(u,u.ctx,u,79,wait=lambda *_:None,log=lambda *_:None,verified=True,current=True))
        self.assertEqual(u.n,80);self.assertEqual(u.active,2)
    def test_original_white_route_and_zero_shortcut(self):
        u=Fake(80)
        with (patch.object(g,"verified_count",side_effect=u.count),patch.object(g,"outer_style",return_value="current"),
              patch.object(g,"tab_active",side_effect=u.active_tab)):
            self.assertTrue(g.run_original_white_step(u,u.ctx,"入口",wait=lambda *_:None))
            self.assertEqual(u.events[-1][1][g.FIRST]["next"],["清空植物_点击白色植物"])
            self.assertTrue(g.run_original_white_step(u,u.ctx,"打开白页",wait=lambda *_:None))
            self.assertTrue(g.run_original_white_step(u,u.ctx,"白页一键",wait=lambda *_:None))
            self.assertEqual(u.n,26)
            u.n=0
            self.assertTrue(g.run_original_white_step(u,u.ctx,"确认清空",wait=lambda *_:None))
            self.assertTrue(g.run_original_white_step(u,u.ctx,"打开全部",wait=lambda *_:None))
            self.assertTrue(g.run_original_white_step(u,u.ctx,"入口",wait=lambda *_:None))
            self.assertEqual(u.events[-1][1][g.FIRST]["next"],[g.ALL_NODE])
            self.assertEqual([x[1:3] for x in u.events if x[0]=="touch" and x[2]==550],[(800,550)])
    def test_ordinary_necessary_picker_waits_when_first_two_frames_are_ambiguous(self):
        u=Fake(8); read=iter([None,None,9])
        with patch.object(g,"verified_count",side_effect=lambda *_:next(read)),patch.object(g,"tile_change",return_value=True):
            self.assertIsNotNone(g.verify_change(u,u.ctx,u,u.base,8,435,240,1,wait=lambda *_:None,log=lambda *_:None))
        self.assertEqual(u.screens,3)
        self.assertEqual(u.events,[])

class PoolConfirmation(unittest.TestCase):
    POS="pool"
    SELECT="selection"
    HOME="home"

    @staticmethod
    def ocr(img,roi):
        return {76:"确认挑战植物",164:"只能在第一关更改挑战植物，开始挑战无尽后无法修改挑战植物",
                604:"确定" if roi[0]<img.shape[1]//2 else "取消"}.get(roi[1],"")

    def test_two_confirm_buttons_only_on_pool_modal(self):
        self.assertEqual(g.pool_confirm_button(frame(self.POS),self.ocr),(525,635))
        for p in (REAL80,self.SELECT,self.HOME,REAL54):
            self.assertIsNone(g.pool_confirm_button(frame(p),self.ocr), p)

    def test_no_touch_when_context_is_purchased_paid_reset_even_if_similar(self):
        for unsafe in ("确认购买","重置挑战","确认支付"):
            self.assertIsNone(g.pool_confirm_button(frame(self.POS),lambda im,roi:unsafe if roi[1]==76 else self.ocr(im,roi)))

    def test_two_positive_frames_then_only_left_once(self):
        im=frame(self.POS)
        class UI:
            def __init__(inner,frames):
                inner.frames=iter(frames);inner.events=[]
                inner._ocr_roi_text=lambda c,f,r:self.ocr(f,r)
                inner.ctl=SimpleNamespace(post_click=inner.click)
                inner.ctx=SimpleNamespace(tasker=SimpleNamespace(controller=inner.ctl))
            def _screen(inner,ctl):return next(inner.frames,None)
            def _stopped(inner,ctx):return False
            def click(inner,x,y):inner.events.append((x,y));return result()
        one=UI([im])
        self.assertFalse(g.run_original_white_step(one,one.ctx,"锁定80",log=lambda l:None,wait=lambda s:None))
        self.assertEqual(one.events,[])
        two=UI([im,im.copy()])
        self.assertTrue(g.run_original_white_step(two,two.ctx,"锁定80",log=lambda l:None,wait=lambda s:None))
        self.assertEqual(two.events,[(525,635)])


if __name__=="__main__":
    unittest.main()

"""iOS endless outer deck: verified rarity tabs, no favorite-biased auto-select.

Geometry is the centered 720p outer dialog measured in the saved iPhone captures.
Unknown layouts or count changes fail closed; no battle-frame guard or USB worker.
"""
import re
import time
from pathlib import Path

import numpy as np


TABS = ("橙色植物", "紫色植物", "蓝色植物", "绿色植物", "白色植物")
TAB_X = (-231, -83, 66, 215, 364)  # relative to horizontal center
BOARD_Y = (162, 470)
# iPhone 12, game 4.3.2. The other coordinates above remain the Phase 5.3 legacy path.
STRICT_TAB_X=(-244,-96,49,192,338)
STRICT_GRID=(327,171,878,301)


def read_count(text):
    m = re.fullmatch(r"\s*(\d{1,2})\s*[/／]\s*80\s*", str(text or ""))
    return int(m[1]) if m and int(m[1]) <= 80 else None


def tab_active(img, x, *, current=False):
    # Raised lime tab sits above the other five tabs. Three independent patches
    # avoid the text and a single bright pixel in unrelated UI.
    y1,y2=(121,129) if current else (108,114)
    a = img[y1:y2, x-26:x+27:13, :3].astype(int)
    b,g,r = a[...,0],a[...,1],a[...,2]
    return bool(np.mean((g > 170) & (b < 75) & (r > 85) & (r < 205)) > .8)


def tile_centers(image, *, current=False, full=False):
    """Return visible non-dimmed card interiors. Both vertical borders must agree.

    Endlessly scrolled rows can start anywhere; don't assume fixed y slots.
    Drop very thin partial cards. Darkened selected or unavailable cards must
    never be toggled. An unrecognized state stops at the counter check.
    """
    a = image[..., :3].astype(np.int16, copy=False)
    mid = a.shape[1]//2
    y0,y1 = (170,472) if current else BOARD_Y
    # RGB beige panel converted to BGR. Panel is also sampled in the saved captures.
    bg = np.array([152,184,204])
    result = []
    for col in range(6):
        x = (mid-339+129*col) if current else (mid-328+132*col)
        k0,k1=(x-56,x+54) if current else (x-59,x+55)
        edges = [np.median(a[y0:y1, k:k+3], axis=1) for k in (k0,k1)]
        active = np.logical_and.reduce([np.max(np.abs(v-bg),axis=1)>23 for v in edges])
        ends = np.flatnonzero(np.diff(np.r_[False,active,False].astype(np.int8))).reshape(-1,2)
        for lo,hi in ends:
            if not 42 <= hi-lo <= 125:
                continue
            cy = (lo+hi-1)//2
            if full and (hi-lo<85 or not y0+46<=y0+cy<=y1-46):
                continue
            strips = [v[cy-8:cy+9] for v in edges]
            # Undimmed borders of all tiers have at least one bright channel.
            # Selected cards have a dark overlay; reject disagreement or dark rims.
            if all(np.median(np.max(v,axis=1)) >= 142 for v in strips):
                result.append((x,int(y0+cy)))
    return sorted(result, key=lambda p:(p[1]//8,p[0]))


def fingerprint(img):
    # Ignore animated card art: scroll/no-scroll evidence is the aligned grid's
    # left and right side rails across six columns, not the whole screen.
    m=img.shape[1]//2
    # sample art as well to distinguish a whole-row scroll with identical border layout
    return img[164:468:4,m-385:m+386:4,:3].astype(np.int16)


def stationary(a,b):
    return float(np.mean(np.abs(a-b)>22)) < .045


def counter_views(img):
    """Two differently cropped but upscaled OCR inputs from the same real counter."""
    from PIL import Image, ImageOps
    mid=img.shape[1]//2
    for x,y,w,h in ([mid-248,520,98,46],[mid-243,534,65,31]):
        crop=Image.fromarray(img[y:y+h,x:x+w,2::-1])
        scale=4
        resized=np.asarray(ImageOps.grayscale(crop).resize((w*scale,h*scale),Image.Resampling.LANCZOS).convert("RGB"))
        board=np.full(img.shape,218,dtype=np.uint8)
        board[100:100+h*scale,100:100+w*scale]=resized[:,:,::-1]
        yield board,[98,98,w*scale+4,h*scale+4]


def verified_count(ui, context, img):
    """Two exact numeric reads only, no correction from s/o/z guesswork."""
    if img is None or img.ndim!=3 or img.shape[0]!=720 or not 1280<=img.shape[1]<=1570:
        return None
    if ui._ocr_roi_text(context,img,[img.shape[1]//2-174,0,348,61]).replace(" ","")!="选择挑战植物":
        return None
    counts=[read_count(ui._ocr_roi_text(context,view,roi).replace(" ","")) for view,roi in counter_views(img)]
    if counts[0] is not None and counts[0]==counts[1]:
        return counts[0]
    mid=img.shape[1]//2
    # The 4.3.1 marks are farther right. Fall back only if no exact conflicting value.
    raw=[read_count(ui._ocr_roi_text(context,img,roi).replace(" ",""))
         for roi in ([mid-252,521,106,44],[mid-237,532,78,36])]
    hits=[n for n in counts+raw if n is not None]
    return hits[0] if len(hits)>=2 and len(set(hits))==1 else None


def wait_verified(ui, context, ctl, expected, wait=time.sleep):
    for i in range(3):
        if ui._stopped(context): return None
        img=ui._screen(ctl)
        if verified_count(ui,context,img)==expected:return img
        if i<2:wait(.3)
    return None


def tile_marks(img,x,y):
    """Look only inside this tile, including the visible portion of an edge tile."""
    if img is None or img.ndim!=3:return None
    left,right=x-42,x+43
    top,bottom=max(171,y-34),min(471,y+40)
    if not (0<=left<right<=img.shape[1] and bottom-top>=27):return None
    a=img[top:bottom,left:right,:3].astype(np.int16)
    b,g,r=np.moveaxis(a,-1,0)
    lime=(g>174)&(g-r>39)&(g-b>103)&(r>63)&(r<219)
    # 3 independent vertical strips resist one bright highlight or half-clipped card.
    spread=sum(float(np.mean(v))>.065 for v in np.array_split(lime,3,axis=1))
    return lime,spread,a


def tile_change(before,after,x,y,delta):
    """Independent corroboration of one slot darkening/brightening with its green check."""
    a=tile_marks(before,x,y); b=tile_marks(after,x,y)
    if a is None or b is None or a[0].shape!=b[0].shape:return False
    unselected,selected=(a,b) if delta>0 else (b,a)
    new=selected[0]&~unselected[0]
    if selected[1]<2 or float(np.mean(new))<.055:return False
    om=(~(selected[0]|unselected[0]))
    if not om.any():return False
    delta_brightness=(unselected[2].mean(axis=-1)-selected[2].mean(axis=-1))[om]
    if float(np.mean(delta_brightness>20))<.32:return False
    # Neighbouring columns may animate, but the inter-tile matte must not scroll.
    wide=before.shape[1]
    for dx in (-62,62):
        xp=x+dx
        if not 0<=xp-2<xp+3<=wide:continue
        rows=slice(max(174,y-28),min(470,y+30),3)
        ra=before[rows,xp-2:xp+3,:3].astype(np.int16)
        rb=after[rows,xp-2:xp+3,:3].astype(np.int16)
        if not len(ra) or float(np.mean(np.abs(ra-rb)))>29:return False
    return True


def verify_change(ui, context, ctl, before, previous, x, y, delta,
                  *, valid_scene=None, log=print, wait=time.sleep, samples=12):
    """Verify the already-sent click; no touching or guessing on ambiguous reads."""
    expected=previous+delta
    visual_frames=expected_frames=conflicts=0
    last_wrong=None
    for i in range(samples):
        if ui._stopped(context):
            raise RuntimeError("任务已停止，未重发触控")
        img=ui._screen(ctl)
        if img is None or img.shape!=before.shape or (valid_scene and not valid_scene(img)):
            if i+1<samples:wait(.27)
            continue
        got=verified_count(ui,context,img)
        visual=tile_change(before,img,x,y,delta)
        if got==expected:
            expected_frames+=1
            if visual or expected_frames>=2:
                if i:log(f"局外：等到有效帧，已确认同一张卡 {previous}→{expected}，未重发触控")
                return img
        elif got is not None:
            expected_frames=0
            if got!=previous:
                conflicts=conflicts+1 if got==last_wrong else 1
                last_wrong=got
                if conflicts>=3:
                    raise RuntimeError(f"连续有效帧与预期计数冲突：{previous}→{got}，应为{expected}，不再点击")
        else:
            conflicts=0
        if visual:
            visual_frames+=1
        if i+1<samples:wait(.24 if i<4 else .42)
    if visual_frames>=2:
        # Direct visual state of the exact clicked card changed; keep waiting for
        # count consensus before touching anything else across this boundary.
        # One known transition may supply its own +1/-1 without trusting OCR.
        # Any concrete competing numeric outcome above still fails closed.
        if last_wrong is None:
            log(f"局外：两帧证实目标卡勾选已经改变；继续等准确计数，不重发")
            confirmed=wait_verified(ui,context,ctl,expected,wait=wait)
            if confirmed is not None and (valid_scene is None or valid_scene(confirmed)):
                return confirmed
    raise RuntimeError(f"等待后仍不能确认同一张卡 {previous}→{expected}；不重复点击、不确认")


def fill(ui, context, ctl, required_count, log=print, wait=time.sleep, *, verified=False, current=False):
    """Only the opted-in iOS path batches filler. Leave the legacy trial untouched."""
    if verified:
        return fill_batched(ui,context,ctl,required_count,style="current" if current else "legacy",
                           log=log,wait=wait)
    def valid(img):
        return img is not None and img.ndim==3 and img.shape[0]==720 and img.shape[1]>=1000
    def snap():
        if ui._stopped(context):
            raise RuntimeError("任务已停止")
        img=ui._screen(ctl)
        if not valid(img):
            raise RuntimeError("没有新鲜的 720p 局外画面")
        return img
    def text(img,roi):
        return ui._ocr_roi_text(context,img,roi).replace(" ","")
    def count(img):
        return read_count(text(img,[img.shape[1]//2-248,520,98,46]))
    def click(x,y):
        ui._click(ctl,x,y)
    def recorded(expected, tx=None, previous=None):
        for i in range(3):
            img=snap()
            got=count(img)
            if got == expected and (tx is None or tab_active(img,tx,current=current)):
                return img
            if i<2: wait(.2)
        if previous is not None and got == previous-1 and tx is not None and tab_active(img,tx,current=current):
            raise RuntimeError(f"点击后 {previous}/80 降至 {got}/80，可能取消了一张已选卡；未确认卡片仍在原位，不盲点还原。请核对必选卡")
        raise RuntimeError(f"选中数或品质页未通过复核：预期 {expected}/80，最后读到 {got}；不点确定")
    def scroll(img, down):
        mid=img.shape[1]//2
        sy,ey=(392,267) if down else (267,392)
        job=ctl.post_swipe(mid,sy,mid,ey,duration=520).wait()
        if not job.succeeded: raise RuntimeError("品质页滑动未成功，不降级")
        wait(.25)
    try:
        img=recorded(required_count)
        if text(img,[img.shape[1]//2-174,0,348,61]) != "选择挑战植物":
            raise RuntimeError("不是选择挑战植物界面")
        n=required_count
        if n==80: return True
        for label, offset in zip(TABS,STRICT_TAB_X if current else TAB_X):
            tx=img.shape[1]//2+offset
            if text(img,([tx-63,123,126,38] if current else [tx-66,111,132,42])) != label:
                raise RuntimeError(f"没有识别到品质页 {label}")
            if not tab_active(img,tx,current=current):
                click(tx,144 if current else 137)
                wait(.22)
            img=recorded(n,tx)
            # Some game versions preserve tab scroll; find the real beginning.
            same=0
            for _ in range(45):
                prev=fingerprint(img)
                scroll(img,False)
                img=recorded(n,tx)
                same=same+1 if stationary(prev,fingerprint(img)) else 0
                if same>=2: break
            else: raise RuntimeError(f"{label} 回顶超限")
            start=n
            same=slides=0
            while n<80:
                points=tile_centers(img,current=current)
                if points:
                    x,y=points[0]
                    click(x,y)
                    wait(.15)
                    img=recorded(n+1,tx,previous=n)
                    n+=1
                    same=0
                    continue
                if same>=2: break
                slides+=1
                if slides>55: raise RuntimeError(f"{label} 扫描超限；不降级")
                prev=fingerprint(img)
                scroll(img,True)
                img=recorded(n,tx)
                same=same+1 if stationary(prev,fingerprint(img)) else 0
            log(f"局外品质补卡：{label} +{n-start}，当前 {n}/80")
            if n==80: return True
        raise RuntimeError(f"品质页均已扫完，仅选到 {n}/80")
    except Exception as exc:
        log(f"局外品质补卡停止：{exc}")
        return False

# Original white-cancel path, selected only by the persistent iOS per-job policy.
WHITE="白色植物"
ALL="全部植物"
FIRST="无尽挑战_80植物界面_选项1_清空植物"
ALL_NODE="清空植物_点击全部植物"


def _tabs(img, style):
    mid=img.shape[1]//2
    return (mid+(-379 if style=="current" else -370),
            *[mid+dx for dx in (STRICT_TAB_X if style=="current" else TAB_X)])


def outer_style(ui, context, img):
    if img is None or img.ndim!=3 or img.shape[0]!=720 or not 1280<=img.shape[1]<=1570:
        return None
    for style in ("current","legacy"):
        y=style=="current"
        positions=_tabs(img,style)
        if sum(tab_active(img,x,current=y) for x in positions)!=1:
            continue
        checks=((positions[0],ALL),(positions[-1],WHITE),(positions[1],TABS[0]))
        if all(ui._ocr_roi_text(context,img,[x-63,117 if y else 104,126,47]).replace(" ","")==name
               for x,name in checks):
            return style
    return None



def _outer_screen(ui,context,img):
    return (img is not None and img.ndim==3 and img.shape[0]==720 and 1280<=img.shape[1]<=1570
            and ui._ocr_roi_text(context,img,[img.shape[1]//2-174,0,348,61]).replace(" ","")=="选择挑战植物")


def confirm_lit(img,style):
    if img is None or img.ndim!=3 or img.shape[0]!=720:return False
    mid=img.shape[1]//2
    off=215 if style=="current" else 241
    points=(img[523:536:3,mid+off:mid+off+148:14,:3].astype(np.int16),
            img[558:572:3,mid+off:mid+off+148:14,:3].astype(np.int16))
    def is_green(p,level):
        b,g,r=np.moveaxis(p,-1,0)
        return float(np.mean((g>level)&(g-r>43)&(g-b>55)))>.74
    return is_green(points[0],170) and is_green(points[1],105)


def ready_to_confirm(ui,context,ctl,style,*,first=None,wait=time.sleep,frames=6):
    """One final gate, not a per-card counter. The enabled button is independent evidence."""
    strong=0
    numeric_conflict=False
    for j in range(frames):
        if ui._stopped(context):return None
        im=first if j==0 and first is not None else ui._screen(ctl)
        if _outer_screen(ui,context,im) and confirm_lit(im,style):
            m=im.shape[1]//2
            label=ui._ocr_roi_text(context,im,[m+214,512,205,69]).replace(" ","")
            if label=="确定":
                n=verified_count(ui,context,im)
                if n==80:return im
                if n is None:
                    strong+=1
                    if strong>=2 and not numeric_conflict:return im
                else:
                    numeric_conflict=True
                    strong=0  # clear numeric conflict must not be overridden by a green colour
        else:
            strong=0
        if j+1<frames:wait(.26)
    return None


def _card_signature(img,x,y):
    return img[y-28:y+29:5,x-28:x+29:5,:3].astype(np.int16)


def _previous_unselected(img,x,y,previous):
    a=_card_signature(img,x,y)
    return any(a.shape==b.shape and float(np.mean(np.abs(a-b)))<17 for b in previous)


def fill_batched(ui,context,ctl,required_count,*,style,log=print,wait=time.sleep):
    """Gold fillers have no individual identity/count/OCR. Read once per batch."""
    current=style=="current"
    def snap(tx=None):
        for j in range(4):
            if ui._stopped(context):raise RuntimeError("任务已停止")
            f=ui._screen(ctl)
            if _outer_screen(ui,context,f) and (tx is None or tab_active(f,tx,current=current)):return f
            if j<3:wait(.28)
        raise RuntimeError("连续帧未能确认同一局外品质页；没有新的触控")
    def tap(x,y):
        if ui._stopped(context) or not ctl.post_click(x,y).wait().succeeded:
            raise RuntimeError("批次触控未完成，不重发")
    def scroll(im,down):
        m=im.shape[1]//2
        a,b=(389,267) if down else (267,389)
        if not ctl.post_swipe(m,a,m,b,duration=500).wait().succeeded:
            raise RuntimeError("品质页滑动失败，不能判为没有金卡")
        wait(.24)
    def terminal(im):
        if not confirm_lit(im,style):return False
        if ready_to_confirm(ui,context,ctl,style,first=im,wait=wait) is None:
            raise RuntimeError("确定按钮与最终满额证据冲突，不提交")
        return True
    try:
        img=wait_verified(ui,context,ctl,required_count,wait=wait)
        if img is None:raise RuntimeError("缺少已按序选完必需卡的初始计数")
        if terminal(img):return True
        for grade,tx in zip(TABS,_tabs(img,style)[1:]):
            y=123 if current else 111
            if ui._ocr_roi_text(context,img,[tx-63,y,126,40]).replace(" ","")!=grade:
                raise RuntimeError(f"没有识别到品质页 {grade}")
            if not tab_active(img,tx,current=current):
                tap(tx,144 if current else 137);wait(.17)
            img=snap(tx)
            same=0
            for _ in range(48):
                prev=fingerprint(img)
                scroll(img,False)
                img=snap(tx)
                same=same+1 if stationary(prev,fingerprint(img)) else 0
                if same>=2:break
            else:raise RuntimeError(f"{grade} 回顶超限，未证明金卡不足")
            considered=0
            batches=0
            slides=0
            same=0
            attempted=[]
            previous=[]
            unresolved=False
            while True:
                if terminal(img):
                    log(f"局外品质补卡：{grade} 已行 {batches} 批／{considered} 次候选触控；确定按钮已达到满额")
                    return True
                points=tile_centers(img,current=current,full=True)
                def delivered_same(x,y):return any(abs(x-p)<18 and abs(y-q)<30 for p,q,_ in attempted)
                remaining=[(x,y) for x,y in points if not delivered_same(x,y) and not _previous_unselected(img,x,y,previous)]
                if remaining:
                    batch=remaining[:6]
                    for x,y in batch:
                        # Record before the touch. No screenshot, OCR, or recheck
                        # between any two taps in this already confirmed batch.
                        attempted.append((x,y,_card_signature(img,x,y)))
                        tap(x,y)
                    considered+=len(batch);batches+=1
                    wait(.19)
                    img=snap(tx)
                    # Do not clear attempted positions when clicks darken the board.
                    same=0
                    continue
                if same>=2:
                    if unresolved or any(delivered_same(x,y) or _previous_unselected(img,x,y,previous) for x,y in points):
                        raise RuntimeError(f"{grade} 有待确认的可选轮廓，却未满额；不重复选、不降级")
                    break
                if slides>=52:
                    raise RuntimeError(f"{grade} 扫描超限，不能判为金卡不足")
                failed_sig=[sig for x,y,sig in attempted
                            if any(abs(x-u)<18 and abs(y-v)<30 for u,v in points)]
                if failed_sig:unresolved=True
                prev=fingerprint(img)
                scroll(img,True);slides+=1
                after=snap(tx)
                if stationary(prev,fingerprint(after)):
                    same+=1
                else:
                    same=0
                    attempted=[]
                    previous=(previous+failed_sig)[-18:]
                img=after
            log(f"局外品质补卡：确认已扫完{grade}仍不足80；{batches}批／{considered}次候选触控")
        raise RuntimeError("已扫完所有确认为可用的品质页，仍没有出现80卡确认")
    except Exception as err:
        log(f"局外品质补卡停止：{err}")
        return False


def white_marker(img, template, style):
    import plant_match as pm
    mid=img.shape[1]//2
    roi=([mid-452,171,878,301] if style=="current"
         else [mid-457,157,913,315])
    from PIL import Image
    h=pm.find_best(img,[template],roi=roi,threshold=.87,scales=(.95,.98,1.,1.03))
    if h is None:return None
    x,y,w,h=(int(h[k]) for k in ("x","y","w","h"))
    cx,cy=x+w//2,y+h//2
    first,spacing=(mid-339,129) if style=="current" else (mid-328,132)
    col=round((cx-first)/spacing)
    if not (0<=col<6 and abs(cx-(first+spacing*col))<=16 and 195<=cy<=433):
        return None
    t=np.asarray(Image.open(template).convert("RGB").resize((w,h),Image.Resampling.BILINEAR)).astype(np.int16)
    r0,g0,b0=np.moveaxis(t,-1,0)
    silhouette=(g0>176)&(g0-r0>42)&(g0-b0>105)&(r0>68)
    b,g,r=np.moveaxis(img[y:y+h,x:x+w,:3].astype(np.int16),-1,0)
    lime=(g>176)&(g-r>42)&(g-b>105)&(r>68)
    if not silhouette.any() or float(np.sum(lime&silhouette)/np.sum(lime|silhouette))<.59:
        return None
    return cx,cy


def pool_confirm_button(im, ocr):
    """Identify the second, commitment-only card-pool dialog; never a reset/fee."""
    if im is None or im.ndim!=3 or im.shape[0]!=720 or im.shape[1]<1150:
        return None
    mid=im.shape[1]//2
    left,right=mid-254,mid+216
    for x in (left,right):
        p=im[608:625,x-80:x-43,:3].astype(np.int16)
        b,g,r=np.moveaxis(p,-1,0)
        if float(np.mean((g>160)&(g-r>55)&(g-b>55)))<.7:
            return None
    fields=(
        ([mid-205,76,405,72],"确认挑战植物"),
        ([mid-330,164,660,58],"只能在第一关更改挑战植物"),
        ([mid-330,164,660,58],"无法修改挑战植物"),
        ([left-52,604,104,62],"确定"),
        ([right-52,604,104,62],"取消"),
    )
    for i,(roi,expected) in enumerate(fields):
        actual=ocr(im,roi).replace(" ","").replace("一关","1关")
        expected=expected.replace("一关","1关")
        if (expected not in actual) if i in (1,2) else (actual!=expected):
            return None
    return left,635


def run_original_white_step(ui, context, step, *, log=print, wait=time.sleep):
    """Original node order with iOS checks. The final click never uses one-click fill."""
    ctl=context.tasker.controller
    def touch(x,y):
        if ui._stopped(context) or not ctl.post_click(x,y).wait().succeeded:
            raise RuntimeError("触控未成功，不派发第二次")
    def frame(expected=None):
        for i in range(3):
            if ui._stopped(context):raise RuntimeError("任务已停止")
            img=ui._screen(ctl)
            n=verified_count(ui,context,img)
            if n is not None and (expected is None or expected==n):
                if style is None or img.shape[1]==width:return img,n
            if i<2:wait(.27)
        raise RuntimeError(f"始终没有可核实的草稿计数（预期 {expected}）")
    def require_active(img, idx):
        if not tab_active(img,_tabs(img,style)[idx],current=current):
            raise RuntimeError("不是已确认的页签，不触控")
    def endpoint(img, expected, roi):
        if ui._ocr_roi_text(context,img,roi).replace(" ","")!=expected:
            raise RuntimeError(f"未核实按钮「{expected}」")
    try:
        if step=="锁定80":
            for i in range(8):
                if ui._stopped(context):return False
                im=ui._screen(ctl)
                here=pool_confirm_button(im,lambda f,roi:ui._ocr_roi_text(context,f,roi))
                if here is not None:
                    fresh=ui._screen(ctl)
                    again=pool_confirm_button(fresh,lambda f,roi:ui._ocr_roi_text(context,f,roi))
                    if here==again:
                        touch(*again)
                        log("局外80卡：已在『确认挑战植物』二次确认锁定本次卡池")
                        return True
                if i<7:wait(.25)
            raise RuntimeError("未确认第二层卡池锁定弹窗，不派发触控")
        if step=="确认80":
            initial=ui._screen(ctl)
            final_style=outer_style(ui,context,initial)
            if final_style is None:raise RuntimeError("最终页面不是已验证的局外选卡")
            proved=ready_to_confirm(ui,context,ctl,final_style,first=initial,wait=wait)
            if proved is None:raise RuntimeError("最终没有确认满80或按钮未亮")
            touch(proved.shape[1]//2+(306 if final_style=="current" else 328),551)
            return True
        style=None;width=0
        img,n=frame()
        width=img.shape[1]
        style=outer_style(ui,context,img)
        if style is None:raise RuntimeError("局外页签布局未确认")
        current=style=="current"
        mid=width//2
        if step=="入口":
            if n==0:
                frame(0)
                if not context.override_pipeline({FIRST:{"next":[ALL_NODE]}}):
                    raise RuntimeError("无法安全跳过已空草稿")
                log("局外原流程：确认0/80，使用原「全部植物」节点，不触白页一键按钮")
            else:
                if not context.override_pipeline({FIRST:{"next":["清空植物_点击白色植物"]}}):
                    raise RuntimeError("无法恢复原白卡节点")
                log(f"局外原流程：已有未提交的 {n}/80 → 白色植物")
            return True
        if step in ("打开白页","打开全部"):
            idx=5 if step=="打开白页" else 0
            if idx==0 and n!=0:raise RuntimeError("未清到0/80，不开始必需卡")
            x=_tabs(img,style)[idx]
            if not tab_active(img,x,current=current):touch(x,144 if current else 137)
            after,_=frame(n)
            require_active(after,idx)
            return True
        if step=="白页一键":
            require_active(img,5)
            another,_=frame(n);require_active(another,5)
            roi=[mid-58 if current else mid-41,514,158,61]
            endpoint(another,"一键选择",roi)
            touch(mid+(21 if current else 40),550)
            wait(.25)
            after,white_n=frame()
            require_active(after,5)
            if white_n and white_n>=80:
                raise RuntimeError("白页一键后仍为80/80；不能证明它替换成白卡草稿")
            log(f"局外原流程：已在独立白色页一键替换草稿 → {white_n}/80；绝非最终填卡")
            return True
        if step=="逐张撤白":
            require_active(img,5)
            template=Path(__file__).resolve().parents[2]/"resource/image/endless/yes.png"
            if not template.is_file():
                template=Path(__file__).resolve().parents[2]/"assets/resource/image/endless/yes.png"
            if not template.is_file():raise RuntimeError("缺少原版勾选模板")
            stationary_count=swipes=0
            start=n
            # White is a short tab; normalize to its top so even persisted
            # in-tab scroll does not strand a previously selected top row.
            for _ in range(18 if n else 0):
                require_active(img,5)
                prev=fingerprint(img)
                if not ctl.post_swipe(mid,269,mid,396,duration=500).wait().succeeded:
                    raise RuntimeError("白页不能回顶")
                wait(.23)
                img,_=frame(n)
                stationary_count=stationary_count+1 if stationary(prev,fingerprint(img)) else 0
                if stationary_count>=2:break
            else:
                if n:raise RuntimeError("白页回顶超过安全上限")
            stationary_count=0
            reverse=False
            while n:
                require_active(img,5)
                pos=white_marker(img,template,style)
                if pos:
                    touch(*pos);wait(.15)
                    img=verify_change(ui,context,ctl,img,n,*pos,-1,
                       valid_scene=lambda f:tab_active(f,_tabs(f,style)[5],current=current),log=log,wait=wait)
                    n-=1
                    stationary_count=0
                    continue
                if stationary_count>=2:
                    if reverse:
                        raise RuntimeError(f"白页正反两次到边界但仍有 {n}/80；不跨品质盲取消")
                    reverse=True; stationary_count=0
                    log(f"局外原流程：白页底部仍有 {n} 个勾，减小步距反向复扫")
                if swipes>=36:raise RuntimeError("白页扫描达到安全上限")
                prev=fingerprint(img)
                y0,y1=(289,365) if reverse else (402,283)
                if not ctl.post_swipe(mid,y0,mid,y1,duration=500).wait().succeeded:
                    raise RuntimeError("白页滑动未成功")
                swipes+=1;wait(.23)
                img,_=frame(n)
                stationary_count=stationary_count+1 if stationary(prev,fingerprint(img)) else 0
            log(f"局外原流程：逐张撤白 {start} 张，已证实0/80")
            return True
        if step=="确认清空":
            if n!=0:raise RuntimeError("草稿没有清到0/80")
            frame(0)
            return True
        raise RuntimeError(f"未知局外步骤 {step!r}")
    except Exception as err:
        log(f"iOS 局外原流程[{step}]安全停止：{err}")
        return False

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from ios.geometry import CoordinateProvider, LayoutProvider, Size

ROOT = Path(__file__).resolve().parents[2]


class Phase53GuardTests(unittest.TestCase):
    def test_guard_boundary_and_defeat(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "coords.json"
            snap = LayoutProvider().resolve(Size(1558, 720), "battle")
            cfg.write_text(json.dumps(CoordinateProvider.build_runtime_payload(snap)), encoding="utf-8")
            source = r"""
import os
import sys
from types import SimpleNamespace
from unittest.mock import patch
from actions.batch_swipe import BatchSwipe

# Historical visual guard behavior is reachable only in the explicit trial.
os.environ["MAAPVZ_IOS_RANKED_TRIAL"] = "1"
bs = BatchSwipe()
BatchSwipe.configure_runtime_coords(sys.argv[1])
bs._guard_match = lambda a, g: {"nodes": [{"name": "exit_guard"}]}
arg = SimpleNamespace(node_name="无尽挑战_组合动作_收尾",
                       custom_action_param="开头不识别;guard:exit_guard@@roi:0,0,1558,720;「click:种植物_初始化_能量豆位置;click:种植物_初始化_格子1_1」")
now = [10.0]
events = []
mode = ["clear"]
delay = [0.7]
class Job:
    succeeded = True
    @property
    def done(self): return now[0] >= self.ready
    def __init__(self, seconds=0.0): self.ready=now[0]+seconds
    def wait(self): return self
    def get(self): return SimpleNamespace(size=10)
class Controller:
    def post_screencap(self):
        events.append(("capture", now[0]))
        return Job(delay[0])
    def post_click(self, x, y):
        events.append(("click",now[0]))
        return Job()
    @property
    def cached_image(self): raise AssertionError("stale cached frame used")
class Context:
    tasker = SimpleNamespace(controller=Controller(), stopping=False)
    def run_recognition(self, name, image):
        events.append((name,now[0]))
        if name=="exit_guard" and mode[0]=="defeat":
            bs._RUNTIME_LAYOUT_SAFE=False
            bs._RUNTIME_SCENE=None
        hit = (mode[0]=="defeat" and name != "exit_guard"
               and sum(e[0]=="capture" for e in events)>2)
        return SimpleNamespace(hit=hit)
ctx=Context()
bs._get_controller = lambda context: context.tasker.controller
with patch("actions.batch_swipe.time.monotonic", side_effect=lambda: now[0]), patch(
        "actions.batch_swipe.time.sleep", side_effect=lambda dt: now.__setitem__(0,now[0]+dt)):
    for delay[0] in (.02,.03,.7,.8,1.0):
        events.clear()
        assert bs.run(ctx,arg) is True, events
        assert [e[0] for e in events] == ["capture","exit_guard","click","click"], events
        assert events[2][1] == events[3][1], events
    events.clear()
    delay[0]=5
    assert bs.run(ctx,arg) is False and len(events)==1, events
    events.clear()
    delay[0]=.7
    mode[0]="defeat"
    assert bs.run(ctx,arg) is True, events
    assert not any(e[0]=="click" for e in events), events
    assert events[-1][0]=="无尽挑战_提示_返回地图", events
    events.clear()
    ctx.tasker.stopping = True
    assert bs.run(ctx,arg) is False and not events, events
print("PHASE53_GUARD_OK")
"""
            proc = subprocess.run([sys.executable, "-X", "utf8", "-c", source, str(cfg)],
                                  cwd=ROOT / "agent", capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("PHASE53_GUARD_OK", proc.stdout)

    def test_ranked_boss_burst_defers_watch_without_shortening_sleep(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg=Path(tmp)/"coords.json"
            snap=LayoutProvider().resolve(Size(1558,720),"battle")
            cfg.write_text(json.dumps(CoordinateProvider.build_runtime_payload(snap)),encoding="utf8")
            source=r"""
import json,sys
from pathlib import Path
from types import SimpleNamespace as S
from unittest.mock import patch
from actions.batch_swipe import BatchSwipe

import os
os.environ["MAAPVZ_IOS_RANKED_TRIAL"]="1"
node="无尽挑战_组合动作_循环_boss"
js=json.loads(Path("../ios/tests/fixtures/jobsets/ios-regression-fixture.json").read_text(encoding="utf8"))
dsl=js["tables"][0]["compiled"]["boss"][node]["custom_action_param"]
BatchSwipe.configure_runtime_coords(sys.argv[1])
b=BatchSwipe()
b._get_controller=lambda ctx: ctx.tasker.controller
now=[0.0]
marks=[]
mode=["clear"]
class Job:
    done=True
    succeeded=True
    def wait(self):return self
    def get(self):return S(size=1)
class Controller:
    def post_screencap(self):
        marks.append(("frame",now[0])); now[0]+=.7; return Job()
    def post_swipe(self,*args):
        marks.append(("feed",now[0])); now[0]+=.144; return Job()
class Context:
    tasker=S(controller=Controller(),stopping=False)
    def run_recognition(self,name,img):
        return S(hit=mode[0]=="victory" and len(marks)>=1 and name=="无尽局内_恭喜过关")
arg=S(node_name=node,custom_action_param=dsl)
# No tag for Android and no tag for an unrelated node or spell.
feed="swipe:种植物_初始化_能量豆位置,种植物_初始化_格子7_4,80"
plain="sleep:14;"+";sleep:0.5;".join([feed]*6)
assert not b._tag_ios_boss_feed_window(b._parse_actions(plain),is_ios=False,node_name=node)
assert not b._tag_ios_boss_feed_window(b._parse_actions(plain.replace("格子7_4","格子7_5")),is_ios=True,node_name=node)
with patch("actions.batch_swipe.time.monotonic_ns",side_effect=lambda:round(now[0]*1e9)),patch("actions.batch_swipe.time.monotonic",side_effect=lambda:now[0]),patch("actions.batch_swipe.time.sleep",side_effect=lambda d:now.__setitem__(0,now[0]+d)):
    assert b.run(Context(),arg) is True
    expected=["frame"]+["feed"]*6+["frame"]
    assert [n for n,_ in marks]==expected,marks
    times=[t for n,t in marks if n=="feed"]
    assert times[0]>=14.0 and all(abs((b1-a)-.844)<1e-5 for a,b1 in zip(times,times[1:])),marks
    assert b.run(Context(),arg) is True
    times=[t for n,t in marks if n=="feed"]
    assert len(times)==12 and abs(times[6]-times[5]-14.144)<1e-5,marks
    assert marks[8][0]=="frame" and marks[8][1] < times[6],marks
    assert all(abs(times[i+1]-times[i]-.844)<1e-5 for i in (0,1,2,3,4,6,7,8,9,10)),marks
    # Opening feed is also the clock anchor for the first six-feed group.
    now[0]=0;marks.clear()
    opening=S(node_name="无尽挑战_进入到局内_boss",custom_action_param="开头不识别;"+feed+";sleep:5")
    assert b.run(Context(),opening) and b.run(Context(),arg)
    times=[t for n,t in marks if n=="feed"]
    assert len(times)==7 and abs(times[1]-times[0]-14.144)<1e-5,marks
    now[0]=0;marks.clear();mode[0]="victory"
    assert b.run(Context(),arg) is True and [n for n,_ in marks]==["frame"],marks
print("BOSS_BURST_OK")
"""
            proc=subprocess.run([sys.executable,"-B","-X","utf8","-c",source,str(cfg)],
                                cwd=ROOT/"agent",capture_output=True,encoding="utf8",timeout=30)
            self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)
            self.assertIn("BOSS_BURST_OK",proc.stdout)

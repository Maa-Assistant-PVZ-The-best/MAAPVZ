"""Replay the ranked victory animation with USB-like frame latency."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


class RankedSettlementTests(unittest.TestCase):
    def test_victory_timeout_waits_for_real_ranked_button(self):
        script = r"""
import sys
from types import SimpleNamespace as S
from unittest.mock import patch
sys.path.insert(0, "agent")
import actions.batch_swipe as mod
from actions.batch_swipe import BatchSwipe
from jobset.runtime import _STATE
b=BatchSwipe()
_STATE.update(training=False,tracker=S(count=6))
clock=[0.0]
checks=[]
class Context:
    tasker=S(stopping=False)
    def run_recognition(self, name, frame):
        checks.append((frame,name))
        return S(hit=name=="无尽局内_恭喜过关" or (frame==2 and name=="无尽局内_继续挑战"))
def frame(*args):
    clock[0]+=1.7
    return 1 if clock[0]<2 else 2
with patch.object(mod.time,"monotonic",side_effect=lambda:clock[0]), patch.object(b,"_ios_guard_frame",side_effect=frame):
    assert b._ios_recover_transition(Context(),object(),"无尽挑战_组合动作_循环")
assert clock[0]>3.0 and _STATE["tracker"].count==6
assert checks.count((1,"无尽局内_继续挑战"))==1
assert checks.count((2,"无尽局内_继续挑战"))==1
assert (2,"无尽挑战_失败") not in checks
clock[0]=0.0
class NoButton(Context):
    def run_recognition(self,name,frame):
        return S(hit=name=="无尽局内_恭喜过关")
with patch.object(mod.time,"monotonic",side_effect=lambda:clock[0]), patch.object(b,"_ios_guard_frame",side_effect=frame):
    assert not b._ios_recover_transition(NoButton(),object(),"无尽挑战_组合动作_循环")
assert clock[0]<10.5 and _STATE["tracker"].count==6
clock[0]=0.0
_STATE.update(training=False,tracker=S(count=17))
checked=[]
class Communicating(Context):
    def run_recognition(self,name,frame):
        checked.append((frame,name))
        return S(hit=(name=="定位_全局_服务器通讯中" and frame<10)
                     or (name=="无尽局内_恭喜过关" and frame>=10)
                     or (name=="无尽局内_继续挑战" and frame>=12))
def slow_frame(*args):
    clock[0]+=2
    return clock[0]
b._RUNTIME_SCENE = "unknown"
with patch.object(mod.time,"monotonic",side_effect=lambda:clock[0]), patch.object(b,"_ios_guard_frame",side_effect=slow_frame):
    assert b._ios_recover_transition(Communicating(),object(),"无尽挑战_进入到局内")
assert clock[0]==12 and _STATE["tracker"].count==17
assert (10,"无尽局内_继续挑战") in checked and (12,"无尽局内_继续挑战") in checked
clock[0]=0.0
class NoHits(Context):
    def run_recognition(self,name,frame):
        return S(hit=False)
with patch.object(mod.time,"monotonic",side_effect=lambda:clock[0]), patch.object(b,"_ios_guard_frame",side_effect=slow_frame):
    assert not b._ios_recover_transition(NoHits(),object(),"无尽挑战_进入到局内")
assert clock[0]<=8 and _STATE["tracker"].count==17

"""
        p=subprocess.run([sys.executable,"-B","-X","utf8","-c",script],
                         cwd=ROOT,capture_output=True,encoding="utf-8",timeout=30)
        self.assertEqual(p.returncode,0,p.stderr+p.stdout)

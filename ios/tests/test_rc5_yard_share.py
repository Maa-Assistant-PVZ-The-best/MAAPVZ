"""RC.5 scoped iOS share handoff; no real device/account/contents."""
from pathlib import Path
import json
import re
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))

from ios.geometry import Size
from ios.resource_adapter import ResourceAdapter, _loads_jsonc
from ios.task_outcomes import evaluate_task_outcome, TaskOutcome
from ios.tools.audit_ios_nodes import load_android_nodes
from ios.yard_share import locate_channel, PICK_ACTION, INCOMPLETE_ACTION

TAP="创意庭院_分享_面板_点分享"
TIKTOK="创意庭院_分享_渠道_抖音"
QQ="创意庭院_分享_渠道_QQ"
SHELLS=("创意庭院_分享_关闭抖音","创意庭院_分享_关闭QQ")
SUCCESS="iOS_分享成功"
ACK="创意庭院_分享_成功_确定"
REWARD="iOS_分享奖励确认"
DIRECT="iOS_分享奖励直接出现"
CLAIM="创意庭院_分享_奖励_确定"
BACK="创意庭院_分享_返回"
RESTORE="iOS_分享预览已恢复"
CLOSE_FAIL="iOS_分享收尾未确认"
PUBLISH="创意庭院_分享_点关卡并发布"
TIMEOUT="iOS_分享未确认"
CANCEL="iOS_分享明确取消"
FIXTURES=ROOT/"ios/tests/fixtures/replay"
REAL_SUCCESS=json.loads((FIXTURES/"yard-share-success-trace.json").read_text(encoding="utf8"))



class YardShare(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        nodes, errors=load_android_nodes()
        assert not errors, errors
        cls.nodes={k:x["body"] for k,x in nodes.items()}
        cls.ios=ResourceAdapter().task_overrides(nodes,Size(1558,720))
        v=_loads_jsonc((ROOT/"assets/resource/task/create_yard/create_yard.json").read_text(encoding="utf8"))
        cls.options={x["name"]:x["pipeline_override"] for x in v["option"]["分享渠道"]["cases"]}

    def test_android_stock_channel_option_and_pipeline_unchanged(self):
        self.assertEqual(self.nodes[TAP]["next"],[TIKTOK,QQ,TAP])
        for channel, template in ((TIKTOK,"create_yard/tiktokshare.png"),(QQ,"create_yard/qqshare.png")):
            self.assertEqual(self.nodes[channel]["recognition"],"TemplateMatch")
            self.assertEqual(self.nodes[channel]["template"],[template])
            self.assertEqual(self.nodes[channel]["action"],"Click")
        for n in SHELLS:
            self.assertEqual(self.nodes[n]["action"]["type"],"Shell")
        self.assertFalse(self.options["抖音"][QQ]["enabled"])
        self.assertFalse(self.options["QQ"][TIKTOK]["enabled"])

    def test_only_selected_channel_can_open_without_external_sending(self):
        self.assertEqual(self.ios[TAP]["roi"],[726,639,117,48])
        self.assertEqual(self.ios[TAP]["next"],[TIKTOK,QQ])
        self.assertEqual(self.ios[TAP]["max_hit"],1)
        for channel, selected in ((TIKTOK,"抖音"),(QQ,"QQ")):
            effective={**self.nodes[channel],**self.ios[channel]}
            self.assertEqual(effective["recognition"],"DirectHit")
            self.assertEqual(effective["action"]["param"]["custom_action"],PICK_ACTION)
            self.assertEqual(effective["action"]["param"]["custom_action_param"]["channel"],selected)
            self.assertEqual(effective["timeout"],180000)
            self.assertEqual(effective["max_hit"],1)
            self.assertNotIn("enabled",self.ios[channel])
            self.assertIn(selected,effective["focus"]["Node.Action.Succeeded"])
            self.assertEqual(effective["next"],[DIRECT,SUCCESS,CANCEL])
            self.assertEqual(effective["on_error"],[TIMEOUT])
        for close in SHELLS:
            self.assertFalse(self.ios[close]["enabled"])
            self.assertEqual(self.ios[close]["action"],"DoNothing")

    def test_reward_requires_its_game_dialog_not_share_preview_or_generic_button(self):
        expected={k:self.ios[k]["all_of"][0]["expected"][0] for k in (SUCCESS,REWARD,DIRECT)}
        self.assertRegex("分享成功！",expected[SUCCESS])
        self.assertRegex("分享奖励",expected[DIRECT])
        self.assertNotRegex("获得奖励",expected[DIRECT])
        self.assertNotRegex("获得奖励",expected[REWARD])
        self.assertRegex("奖励统计",expected[REWARD])
        self.assertRegex("奖励统计",expected[DIRECT])
        for gate in (REWARD,DIRECT):
            self.assertEqual([x["template"][0] for x in self.ios[gate]["all_of"][1:3]],
                             ["ios/yard_share/reward-diamonds.png", "ios/yard_share/reward-crystals.png"])
        for bogus in ("分享","分享失败","取消分享","分享成功后可领取奖励","返回","确定"):
            for pattern in expected.values():
                self.assertIsNone(re.search(pattern,bogus))
        self.assertEqual(self.ios[SUCCESS]["all_of"][-1],ACK)
        self.assertEqual(self.ios[DIRECT]["all_of"][-1],CLAIM)
        self.assertEqual(self.ios[REWARD]["all_of"][-1],CLAIM)
        self.assertEqual(self.ios[ACK]["next"],[REWARD,CANCEL])
        self.assertEqual(self.ios[CLAIM]["next"],[RESTORE])
        self.assertEqual(self.ios[RESTORE]["next"],[BACK])
        self.assertNotIn(BACK,self.ios[ACK]["next"])

    def test_publisher_input_rois_and_challenge_left_intact(self):
        act=self.ios[PUBLISH]["action"]["param"]
        self.assertEqual(act["custom_action"],"ShareClickLevelPublish")
        self.assertEqual(act["custom_action_param"]["card_roi"],[529,158,115,100])
        self.assertEqual(act["custom_action_param"]["publish_roi"],[479,554,140,84])
        self.assertEqual(act["custom_action_param"]["confirm_roi"],[630,484,230,65])
        self.assertEqual(self.ios[PUBLISH]["next"],["创意庭院_分享_发布_关闭"])
        self.assertEqual(self.ios["创意庭院_分享_挑战_识别二倍速"]["roi"],[1330,6,160,96])

    def test_partial_records_confirmed_reward_only_after_execution(self):
        initial=[PUBLISH,TAP,QQ]
        def outcome(nodes,hits=()):
            return evaluate_task_outcome("创意庭院","创意庭院_前置检查",
                framework_ok=True,executed_nodes=nodes,reco_hits=hits)
        x=outcome(initial+[BACK],[DIRECT,CLAIM])
        self.assertNotEqual(x["completion_rule"],"yard_share_reward_confirmed")
        x=outcome(initial+[CLAIM,DIRECT])
        self.assertNotEqual(x["completion_rule"],"yard_share_reward_confirmed")
        x=outcome(initial+[SUCCESS,ACK,REWARD,CLAIM,RESTORE,BACK])
        self.assertEqual(x["completion_rule"],"yard_share_reward_confirmed")
        self.assertEqual(x["business_status"],TaskOutcome.PARTIAL)
        x=outcome(initial)
        self.assertEqual(x["business_status"],TaskOutcome.BLOCKED)
        self.assertEqual(x["completion_rule"],"yard_share_stopped_before_reward")
        x=evaluate_task_outcome("创意庭院","创意庭院_前置检查",framework_ok=False,
                                executed_nodes=initial+[REWARD,CLAIM],reco_hits=[CLOSE_FAIL])
        self.assertEqual(x["business_status"],TaskOutcome.PARTIAL)
        self.assertIn("未核实返回庭院",x["reason"])
        for failure in (TIMEOUT,CANCEL):
            x=evaluate_task_outcome("创意庭院","创意庭院_前置检查",framework_ok=False,
                                    executed_nodes=initial,reco_hits=[failure])
            self.assertEqual(x["business_status"],TaskOutcome.BLOCKED)
            self.assertEqual(x["framework_status"],"ERROR")
            self.assertIn("不" if failure==TIMEOUT else "取消",x["reason"])

    def test_real_portrait_app_icons_never_match_qq_zone_or_external_surface(self):
        import numpy as np
        from PIL import Image
        with Image.open(FIXTURES/"yard-share-portrait.png") as im:
            p=np.asarray(im.convert("RGB"))[:,:,::-1].copy()
            enlarged=np.asarray(im.convert("RGB").resize((960,2078),Image.Resampling.LANCZOS))[:,:,::-1].copy()
        qq,tt=locate_channel(p,"QQ"),locate_channel(p,"抖音")
        self.assertIsNotNone(qq)
        self.assertIsNotNone(tt)
        self.assertTrue(250 < qq[0] < 349 and 1196 < qq[1] < 1298)
        self.assertTrue(370 < tt[0] < 468 and 1196 < tt[1] < 1298)
        eq=locate_channel(enlarged,"QQ")
        self.assertIsNotNone(eq)
        self.assertTrue(abs(eq[0]*.75-qq[0])<4)
        self.assertIsNone(locate_channel(p,"QQ空间"))
        self.assertIsNone(locate_channel(np.rot90(p).copy(),"QQ"))
        p[1145:1430,365:479,:]=0  # no second independent app icon
        self.assertIsNone(locate_channel(p,"QQ"))
        self.assertIsNone(locate_channel(np.zeros_like(p),"抖音"))

    def test_real_success_log_boxes_still_match_the_unmodified_confirm_stage(self):
        def contained(box,roi):
            x,y,w,h=box;left,top,rw,rh=roi
            return left<=x and top<=y and x+w<=left+rw and y+h<=top+rh
        self.assertEqual(REAL_SUCCESS["frame"],[1558,720])
        title=self.ios[SUCCESS]["all_of"][0]
        self.assertRegex(REAL_SUCCESS["title"]["text"],title["expected"][0])
        self.assertTrue(contained(REAL_SUCCESS["title"]["box"], title["roi"]))
        self.assertTrue(contained(REAL_SUCCESS["confirmation"]["box"], self.ios[ACK]["roi"]))
        times=REAL_SUCCESS["seconds_after_prompt"]
        self.assertAlmostEqual(times["reward_loop_timeout"]-times["reward_loop_first_frame"],12.246,places=2)
        self.assertEqual(self.ios[ACK]["timeout"],12000)

    def test_native_pipeline_awaits_manual_return_and_cannot_claim_after_cancel(self):
        r=subprocess.run([sys.executable,"-B","-X","utf8",__file__,"--native"],cwd=ROOT,
                         capture_output=True,encoding="utf8",timeout=45)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertIn("RC5_SHARE_GRAPH_OK",r.stdout)


def replay():
    import time
    import maa
    from maa.controller import CustomController
    from maa.custom_recognition import CustomRecognition
    from maa.define import LoggingLevelEnum
    from maa.library import Library
    from maa.resource import Resource
    from maa.tasker import Tasker
    import numpy as np
    from PIL import Image
    from ios.yard_share import IOSPickYardShareChannel, IOSYardShareUncompleted

    def load_fixture(name):
        with Image.open(FIXTURES / name) as pic:
            return np.asarray(pic.convert("RGB"))[:, :, ::-1].copy()

    class Stub(CustomRecognition):
        def analyze(self, context, argv):
            raw=argv.custom_recognition_param
            p=json.loads(raw) if isinstance(raw,str) else raw
            if int(argv.image[0,0,0]) not in p["states"]:
                return None
            return self.AnalyzeResult(box=p.get("box",[705,480,44,36]),detail="redacted trace or synthetic negative")

    class Offline(CustomController):
        def __init__(self):
            super().__init__()
            self.state=1
            self.events=[]
            self.points=[]
            self.observed=set()
            self.missing_preview=False
        def connect(self): return True
        def request_uuid(self): return "rc5-synthetic"
        def screencap(self):
            state=self.state
            self.observed.add(state)
            real={2:"yard-share-portrait.png",4:"yard-share-reward.png",5:"yard-share-return.png",
                  6:"yard-share-reward.png",10:"yard-share-reward.png"}
            if state in real:
                frame=load_fixture(real[state])
                frame[0,0,0]=state
                if state==10:
                    # Even a genuine reward panel does not prove a share if
                    # one of the two specifically expected reward tiles is missing.
                    frame[210:350,575:721]=frame[360,730]
                return frame
            # State 8 represents a genuine return to a non-reward preview.
            if state==8:
                frame=load_fixture("yard-share-return.png")
                frame[0,0,0]=state
                return frame
            return np.full((720,1558,3),state,np.uint8)
        def touch_down(self,contact,x,y,pressure): return self.click(x,y)
        def touch_up(self,contact): return True
        def click(self,x,y):
            self.events.append(self.state)
            self.points.append((self.state,x,y))
            if self.state in (4,6) and self.missing_preview:
                self.state=0
            else:
                self.state={1:2,2:0,3:4,4:5,6:5,5:7}.get(self.state,self.state)
            return True

    Library.open(Path(maa.__file__).parent/"bin",agent_server=False)
    Tasker.set_stdout_level(LoggingLevelEnum.Off)
    res=Resource();res.use_cpu()
    assert res.post_bundle(ROOT/"assets/resource").wait().succeeded
    assert res.post_bundle(ROOT/"ios/resources").wait().succeeded
    assert res.register_custom_recognition("Rc5ReplayState",Stub())
    assert res.register_custom_action(PICK_ACTION, IOSPickYardShareChannel())
    assert res.register_custom_action(INCOMPLETE_ACTION, IOSYardShareUncompleted())
    nodes,errors=load_android_nodes();assert not errors
    effective=ResourceAdapter().task_overrides(nodes,Size(1558,720))
    assert res.override_pipeline(effective)
    ctl=Offline();ctl.set_screenshot_use_raw_size(True)
    assert ctl.post_connection().wait().succeeded
    tasker=Tasker();assert tasker.bind(res,ctl)
    cfg=_loads_jsonc((ROOT/"assets/resource/task/create_yard/create_yard.json").read_text(encoding="utf8"))
    choices={c["name"]:c["pipeline_override"] for c in cfg["option"]["分享渠道"]["cases"]}

    def simulate(channel, returnable, trace, clicks, successful, missing_preview=False):
        ctl.state=1;ctl.events.clear();ctl.points.clear();ctl.observed.clear()
        ctl.missing_preview=missing_preview
        override={**choices[channel]}
        for key in (TAP,SUCCESS,ACK,REWARD,DIRECT,CLAIM,BACK,RESTORE,CANCEL,TIMEOUT,CLOSE_FAIL):
            override[key]={**override.get(key,{}),"timeout":1300,
                           "pre_wait_freezes":0,"post_wait_freezes":0,
                           "pre_delay":0,"post_delay":0}
        for key,states,box in (
            (TAP,[1],[753,645,55,30]),
            (SUCCESS,[3],REAL_SUCCESS["title"]["box"]),
            (ACK,[3],REAL_SUCCESS["confirmation"]["box"]),
            (CANCEL,[9],[704,341,149,37]),
        ):
            override[key].update(recognition="Custom",custom_recognition="Rc5ReplayState",
                                 custom_recognition_param={"states":states,"box":box})
        override[BACK]["next"]=[]
        for key in (QQ,TIKTOK):
            override[key]={**override.get(key,{}),"timeout":1300,"rate_limit":70}
        job=tasker.post_task(TAP,override)
        limit=time.monotonic()+7
        while len(ctl.events)<2 and not job.done and time.monotonic()<limit:
            time.sleep(.02)
        assert ctl.events==[1,2],(ctl.events,ctl.observed,ctl.points)
        assert (245 < ctl.points[1][1] < 350 if channel=="QQ" else 370 < ctl.points[1][1] < 475),ctl.points
        # A mock user, not the script, returns after handling the external app.
        time.sleep(.07)
        assert not job.done and ctl.events==[1,2],(ctl.events,ctl.observed)
        ctl.state=returnable
        limit=time.monotonic()+9
        while not job.done and time.monotonic()<limit:
            time.sleep(.02)
        if not job.done:
            tasker.post_stop()
            raise AssertionError((channel,returnable,ctl.events,ctl.observed))
        got=[n.name for n in job.get().nodes if n.name]
        assert got==trace,(got,trace,ctl.points,ctl.observed)
        assert ctl.events==clicks,(ctl.events,clicks)
        assert job.succeeded==successful,(got,job.succeeded)
    simulate("QQ",3,[TAP,QQ,SUCCESS,ACK,REWARD,CLAIM,RESTORE,BACK],[1,2,3,4,5],True)
    simulate("抖音",6,[TAP,TIKTOK,DIRECT,CLAIM,RESTORE,BACK],[1,2,6,5],True)
    simulate("QQ",9,[TAP,QQ,CANCEL],[1,2],False)
    simulate("QQ",8,[TAP,QQ,TIMEOUT],[1,2],False)
    simulate("抖音",10,[TAP,TIKTOK,TIMEOUT],[1,2],False)
    simulate("抖音",6,[TAP,TIKTOK,DIRECT,CLAIM,CLOSE_FAIL],[1,2,6],False,missing_preview=True)
    print("RC5_SHARE_GRAPH_OK")


if __name__=="__main__":
    if "--native" in sys.argv:
        import os, traceback
        code=0
        try:
            replay()
        except Exception:
            traceback.print_exc()
            code=1
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    else:
        unittest.main()

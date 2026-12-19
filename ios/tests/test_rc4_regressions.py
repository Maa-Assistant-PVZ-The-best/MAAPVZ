"""RC.4 regressions: read-only 720p replay and mocked state; no phone or real desktop."""
import os
from functools import wraps
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace as S
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
REPLAY = ROOT / "ios/tests/fixtures/replay"
START = "启动游戏_选择渠道服"
CLICK_START = "点击登录_开始游戏"
HOME = "定位_在主界面"
NETWORK = "iOS_启动游戏_明确网络异常"
TIMEOUT = "iOS_启动游戏_未到主界面"
RESET_HOME = "无尽挑战_重置首页"
RESET_DONE = "无尽挑战_重置完毕"
RESET_CLICK = "无尽挑战_重置"
RESET_BEGIN = "无尽挑战_重置后开始挑战"
COMPLETE = "无尽挑战_完成"
FRIEND = "好友点赞_点击好友"
YARD = "创意庭院_分享_挑战_识别二倍速"
POT = "创意庭院_分享_挑战_点罐子"

sys.path.insert(0, str(ROOT))
import numpy as np

# Maa's AgentServer and its regular Resource/Controller library are separate
# native modes. Do not initialize AgentServer in the discovery process.
_AGENT_CHILD = os.getenv("RC4_REGRESSION_AGENT_CHILD") == "1"
if _AGENT_CHILD:
    sys.path[:0] = [str(ROOT / "agent"), str(ROOT / "agent/select_plant")]
    import select_plant.custom_select_plant as select
    from jobset import runtime
from ios.geometry import Size
from ios.resource_adapter import ResourceAdapter
from ios.tools.audit_ios_nodes import load_android_nodes


def agent_case(method):
    @wraps(method)
    def isolated(self):
        if _AGENT_CHILD:
            return method(self)
        name = f"ios.tests.test_rc4_regressions.{type(self).__name__}.{method.__name__}"
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "unittest", name],
                              cwd=ROOT, env={**os.environ, "RC4_REGRESSION_AGENT_CHILD": "1"},
                              encoding="utf8", capture_output=True, timeout=25)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
    return isolated


def recognize_labels(*texts):
    return S(best_result=None, filtered_results=[S(text=t) for t in texts], all_results=[])


class RC4Endless(unittest.TestCase):
    def report(self, *texts, after=False):
        return S(node_name=RESET_DONE if after else "无尽挑战_自动计数",
                 reco_detail=recognize_labels(*texts),
                 custom_action_param={"重置后": True} if after else {})

    @agent_case
    def test_149_then_150_without_retry_or_overwriting_last_stage(self):
        t = runtime.LevelTracker()
        t.reset(148)
        ctx = S(tasker=Mock())
        with patch.object(runtime, "_STATE", dict(tracker=t)), \
             patch.object(runtime, "_set_focus"), patch.object(runtime, "_reset_round_state") as reset:
            self.assertTrue(runtime.JobSetAutoCount().run(ctx, self.report("第149关")).success)
            self.assertEqual(t.count, 149)
            self.assertTrue(runtime.JobSetAutoCount().run(ctx, self.report("第150关")).success)
            self.assertEqual(t.count, 149)
            self.assertIsNone(runtime._parse_level_text("第150关"))
            ctx.tasker.controller.post_screencap.assert_not_called()
            reset.assert_not_called()

    @agent_case
    def test_exact_first_stage_clears_stale_state_even_at_zero(self):
        for old in (0, 1, 149):
            with self.subTest(old=old):
                t = runtime.LevelTracker(); t.reset(old)
                js = object()
                state = dict(tracker=t, jobset=js, locked_level=149, table_index=9,
                             planned_lineup_sig=("old",), lineup_sig=("old",), artifact_sig=("item",),
                             special="old", fight_seen=False, just_passed=True)
                ctx = S(tasker=Mock())
                with patch.object(runtime, "_STATE", state), patch.object(runtime, "_set_focus"), \
                     patch.object(runtime, "_prewarm_for_level", return_value=True) as prewarm:
                    self.assertTrue(runtime.JobSetAutoCount().run(ctx, self.report("第 1 关", after=True)).success)
                    self.assertEqual(t.count, 1)
                    self.assertIsNone(state["table_index"]); self.assertIsNone(state["locked_level"])
                    self.assertIsNone(state["planned_lineup_sig"]); self.assertIsNone(state["lineup_sig"])
                    self.assertIsNone(state["artifact_sig"])
                    self.assertFalse(state["just_passed"])
                    prewarm.assert_called_once_with(ctx, js, 1)

    @agent_case
    def test_reset_does_not_calibrate_on_day_label_or_stale_pre_reset_frame(self):
        for label in ("第1天", "第150关", "第10关", "第11关", "1", "第1关之前"):
            with self.subTest(label=label):
                t = runtime.LevelTracker(); t.reset(149)
                ctx = S(tasker=Mock())
                state = dict(tracker=t, locked_level=149, lineup_sig=("old",))
                with patch.object(runtime, "_STATE", state), patch.object(runtime, "_set_focus"), \
                     patch.object(runtime, "_prewarm_for_level") as prewarm:
                    self.assertFalse(runtime.JobSetAutoCount().run(ctx, self.report(label, after=True)).success)
                    self.assertEqual(t.count, 149); self.assertEqual(state["lineup_sig"], ("old",))
                    prewarm.assert_not_called()
                    ctx.tasker.controller.post_screencap.assert_not_called()

    def test_original_last_stage_then_reset_and_first_stage_graph(self):
        nodes, errors = load_android_nodes()
        self.assertFalse(errors)
        effective = {n:x["body"] for n,x in nodes.items()}
        self.assertIn("最后一关", effective[COMPLETE]["expected"])
        self.assertEqual(effective[RESET_CLICK]["next"], [RESET_DONE, RESET_HOME, RESET_CLICK])
        self.assertEqual(effective[RESET_HOME]["next"], [RESET_DONE, RESET_BEGIN])
        self.assertNotIn(RESET_CLICK, effective[RESET_HOME]["next"])
        self.assertEqual(effective[RESET_DONE]["custom_action"], "JobSetAutoCount")
        pattern = effective[RESET_HOME]["all_of"][0]["expected"][0]
        self.assertTrue(re.fullmatch(pattern, "第1天")); self.assertFalse(re.fullmatch(pattern, "第150天"))
        calibrated = effective[RESET_DONE]["expected"][0]
        self.assertTrue(re.fullmatch(calibrated, "第1关")); self.assertFalse(re.fullmatch(calibrated, "第1天"))
        phase1 = effective["无尽挑战_自动计数"]["next"]
        self.assertEqual(effective[RESET_DONE]["next"], [*phase1, "[JumpBack]定位_全局_确定"])
        overlay = ResourceAdapter().task_overrides(nodes, Size(1558, 720))
        x,y,w,h = overlay[RESET_DONE]["roi"]
        self.assertTrue(x <= 956 and y <= 377 and x+w >= 1035 and y+h >= 419)

    @agent_case
    def test_official_boss_signature_gate_latest_upstream(self):
        table = S(lineup_sig=lambda boss: "shared")
        self.assertEqual(runtime.lineup_gate_adjust(False, True, table, True, "shared", False)[0], False)
        self.assertEqual(runtime.lineup_gate_adjust(False, False, table, True, "different", False)[0], True)
        self.assertEqual(runtime.lineup_gate_adjust(False, False, table, False, None, True)[0], True)
        self.assertEqual(runtime.lineup_gate_adjust(True, True, table, True, "shared", False), (True, None))


class RC4Formation(unittest.TestCase):
    def setUp(self):
        if not _AGENT_CHILD:
            return
        self.a = select.SelectPlants()
        self.a._stopped = Mock(return_value=False)
        self.a._click = Mock()
        self.a._squad_swipe = Mock()
        self.ctl = object()
        self.context = S(tasker=S(controller=self.ctl))
        self.digits = {i: (30*i, 10, 20, 20) for i in (1,2,3)}
        self.a._ocr_digits = Mock(return_value=self.digits)

    def frame(self, whites):
        image = np.zeros((720, 1558, 3), np.uint8)
        for i, ratio in whites.items():
            x,y,w,h = self.digits[i]
            count = round(w * h * ratio)
            full, rem = divmod(count, w)
            image[y:y+full,x:x+w] = 242
            image[y+full,x:x+rem] = 242
        return image

    def run_selection(self, target, frames, ios=True, retries=1):
        self.a._screen = Mock(side_effect=frames)
        cfg = {"rois":{"squad_col_roi":[220,125,85,566]}} if ios else {}
        with patch.object(select, "_load_ios_runtime_cfg", return_value=cfg), \
             patch.object(select.time, "sleep"):
            return self.a._run_squad_select(self.context, target, {"最多重试":retries})

    @agent_case
    def test_measured_weak_white_selects_both_formation_1_and_2(self):
        for target in (1,2):
            with self.subTest(target=target):
                self.a._click.reset_mock()
                self.assertTrue(self.run_selection(target, [self.frame({1:.09}), self.frame({target:.08})]))
                self.a._click.assert_called_once()
                self.a._squad_swipe.assert_not_called()

    @agent_case
    def test_one_ambiguous_frame_does_not_trigger_backscroll_or_repeat_tap(self):
        self.assertTrue(self.run_selection(2, [self.frame({1:.09}), self.frame({}), self.frame({2:.09})]))
        self.assertEqual(self.a._screen.call_count, 3)
        self.a._click.assert_called_once()
        self.a._squad_swipe.assert_not_called()

    @agent_case
    def test_wrong_selected_target_not_accepted_or_tapped_twice(self):
        self.assertFalse(self.run_selection(1,[self.frame({2:.09})] * 4))
        self.a._click.assert_called_once()
        self.a._squad_swipe.assert_not_called()
        self.assertEqual(self.a._screen.call_count,4)

    @agent_case
    def test_normal_to_boss_to_normal_with_level_21_boundary(self):
        table = S(lineup_sig=lambda boss: "boss" if boss else "normal")
        self.assertTrue(runtime.lineup_gate_adjust(False, False, table, True, "normal", False)[0])
        self.assertTrue(self.run_selection(2, [
            self.frame({1:.0985}), self.frame({2:.08}),
        ]))
        self.assertTrue(runtime.lineup_gate_adjust(False, False, table, False, "boss", True)[0])
        self.assertTrue(self.run_selection(1, [
            self.frame({2:.095}),
            self.frame({1:.0985, 2:.095}),  # Selected Boss is not cleared yet.
            self.frame({1:.0985}),
        ]))
        self.assertEqual(self.a._click.call_count, 2)
        self.a._squad_swipe.assert_not_called()
        self.assertEqual(self.a._fmt_ratios({1:.0985, 2:.1003}), "1:0.0985 2:0.1003")

    @agent_case
    def test_only_searches_if_target_is_not_visible_before_click(self):
        self.a._ocr_digits.side_effect = [{1:self.digits[1],2:self.digits[2]}, self.digits, self.digits]
        a = self.frame({1:.0985})
        self.assertTrue(self.run_selection(3, [a,a,self.frame({3:.08})], retries=2))
        self.a._squad_swipe.assert_called_once()
        self.a._click.assert_called_once()

    @agent_case
    def test_android_retains_original_threshold_and_backscroll(self):
        self.assertFalse(self.run_selection(1,[self.frame({1:.09})] * 2,ios=False))
        self.assertEqual(self.a._squad_swipe.call_count, 2)


class RC4Startup(unittest.TestCase):
    def test_existing_loaded_home_precedes_start_and_network_never_clicks(self):
        nodes, errors = load_android_nodes()
        self.assertFalse(errors)
        o = ResourceAdapter().task_overrides(nodes, Size(1558, 720))
        for key in (START, CLICK_START):
            chain = o[key]["next"]
            self.assertEqual(chain[0], HOME)
            self.assertLess(chain.index(NETWORK), chain.index(CLICK_START))
            self.assertLess(chain.index("[JumpBack]定位_全局_菊花"), chain.index(CLICK_START))
            self.assertLess(chain.index("[JumpBack]定位_全局_服务器通讯中"), chain.index(CLICK_START))
            self.assertEqual(o[key]["on_error"], [TIMEOUT])
            self.assertNotIn("[JumpBack]定位_主界面_非主界面元素", chain)
            self.assertNotIn("示范_前置检查", chain)
        self.assertEqual(o[CLICK_START]["max_hit"],3)
        self.assertEqual(o[CLICK_START]["expected"],["^开始游戏$"])
        self.assertLess(o[CLICK_START]["pre_wait_freezes"], 1000)
        for terminal in (NETWORK,TIMEOUT):
            self.assertEqual(o[terminal]["custom_action"], "IOSConfirmationFailed")
            self.assertNotIn("next", o[terminal])

    def test_cold_start_frame_only_authorizes_geometry(self):
        if not os.getenv("RC4_STARTUP_CHILD"):
            name = "ios.tests.test_rc4_regressions.RC4Startup.test_cold_start_frame_only_authorizes_geometry"
            proc = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "unittest", name],
                                  cwd=ROOT, env={**os.environ, "RC4_STARTUP_CHILD": "1"},
                                  encoding="utf8", capture_output=True, timeout=20)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            return
        from agent.main import IOSPrepare
        b = np.zeros((720,1558,3),np.uint8)
        for node, shape, accepted in ((START,b,True),(START,b[:,:1],False),
                                       ("成就", b, False),(START,None,False)):
            with self.subTest(node=node,shape=getattr(shape,"shape",None)):
                c = Mock()
                c.resolution = [1558,720]
                c.post_screencap.return_value.wait.return_value.get.return_value=shape
                c.post_screencap.return_value.wait.return_value.succeeded=True
                c.post_start_app.return_value.wait.return_value.succeeded=True
                tasker = S(controller=c,stopping=False,post_stop=Mock())
                ctx=S(tasker=tasker, override_pipeline=Mock(return_value=True))
                session=Mock(runtime_coords_path="fake",has_action_sink=True)
                clock=[0,1,26]
                with patch.object(IOSPrepare,"session",session), \
                     patch.dict(os.environ, {"PI_CONTROLLER":'{"type":"iOS"}'}), \
                     patch("ios.device.verify_usb_target",return_value="no-device"), \
                     patch("agent.main._log_ios_start"), \
                     patch("agent.main.create_yard_id.LEVEL_ID_STORE"), \
                     patch("agent.main.BatchSwipe") as batch, \
                     patch("time.monotonic",side_effect=lambda: clock.pop(0) if clock else 26), \
                     patch("time.sleep"):
                    self.assertEqual(IOSPrepare().run(ctx,S(node_name=node)),accepted)
                session.sync_runtime_coords.assert_not_called()
                self.assertEqual(ctx.override_pipeline.call_count,int(accepted))
                c.post_click.assert_not_called()


class RC4RealFrames(unittest.TestCase):
    def test_friend_and_yard_with_native_cpu_recognition(self):
        proc=subprocess.run([sys.executable,"-B","-X","utf8",__file__,"--replay"],cwd=ROOT,
                            encoding="utf8",capture_output=True,timeout=30)
        self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)
        self.assertIn("RC4_REAL_FRAMES_OK",proc.stdout)


def replay():
    import maa
    from maa.controller import CustomController
    from maa.define import LoggingLevelEnum
    from maa.library import Library
    from maa.resource import Resource
    from maa.tasker import Tasker
    from PIL import Image

    class Offline(CustomController):
        def connect(self): return True
        def request_uuid(self): return "rc4-offline-replay"
        def screencap(self): return np.zeros((720,1558,3),np.uint8)

    Library.open(Path(maa.__file__).parent / "bin",agent_server=False)
    Tasker.set_stdout_level(LoggingLevelEnum.Off)
    res=Resource();res.use_cpu()
    assert res.post_bundle(ROOT / "assets/resource").wait().succeeded
    ctl=Offline();ctl.set_screenshot_use_raw_size(True)
    assert ctl.post_connection().wait().succeeded
    tasker=Tasker();assert tasker.bind(res,ctl)
    nodes,errors=load_android_nodes();assert not errors, errors
    overlay=ResourceAdapter().task_overrides(nodes, Size(1558,720))
    assert res.override_pipeline(overlay)

    def frame(name):
        return np.ascontiguousarray(np.asarray(Image.open(REPLAY / (name+".png")).convert("RGB"))[:,:,::-1])

    def probe(name, image, settings=None):
        if settings is not None:
            assert res.override_pipeline({"RC4ReplayProbe":settings})
            name="RC4ReplayProbe"
        rec=res.get_node_object(name).recognition
        result=tasker.post_recognition(rec.type,rec.param,image).wait().get()
        return result.nodes[-1].recognition

    # RC.4 private raw-frame replays are optional local evidence, not Git or
    # release inputs. Default worktree/CI still tests both recognition paths.
    private = os.getenv("MAAPVZ_RC4_PRIVATE_REPLAY")
    if private:
        folder = Path(private).resolve()

        def snapshot(name):
            return np.ascontiguousarray(np.asarray(Image.open(folder / (name+".png")).convert("RGB"))[:,:,::-1])

        drawer = snapshot("rc4-daily-drawer")
        assert not probe(FRIEND,drawer,{"recognition":"OCR","expected":["好友"],"roi":[680,440,320,180]}).hit
        new=probe(FRIEND,drawer)
        assert new.hit and new.best_result.text=="好友" and 1010<=new.best_result.box[0]<=1030
        yard = snapshot("rc4-yard-pots")
        squad = snapshot("rc4-squad-l21")
        digits=probe("",squad,{"recognition":"OCR","roi":[220,125,85,566], "threshold":.3})
        boxes={int(r.text):r.box for r in digits.all_results if r.text in ("1","2","3")}
        assert boxes=={1:[227,215,23,34],2:[224,414,30,39],3:[225,615,27,35]}, boxes
        ratios={}
        for i,(x,y,w,h) in boxes.items():
            ratios[i]=float((squad[y:y+h,x:x+w].min(axis=2)>=235).mean())
        assert ratios[1]==77/782 and ratios[2]==ratios[3]==0, ratios
        assert not {i for i,r in ratios.items() if r>=.10}
        assert {i for i,r in ratios.items() if r>=.07}=={1}, ratios
    else:
        # Existing anonymized drawer is a non-personal checked-in resource.
        # Synthesize the known moved label using a crop of that fixture only,
        # never using or packaging the user's new captured snapshots.
        old=frame("daily-drawer")
        found=probe("",old,{"recognition":"OCR","expected":["^好友$"],"roi":[600,340,755,285]})
        assert found.hit, "stock anonymous drawer has no friend label"
        x,y,w,h=found.best_result.box
        patch_image=old[y-3:y+h+3,x-3:x+w+3].copy()
        drawer=np.zeros((720,1558,3),np.uint8)
        h,w=patch_image.shape[:2]
        drawer[549:549+h,1017:1017+w]=patch_image
        assert probe(FRIEND,drawer).hit
        yard=np.zeros((720,1558,3),np.uint8)
        for image_name, points in (("general/加速.png",((1393,28),)),
                                   ("create_yard/罐子.png",tuple((1422,y) for y in (135,242,349,456,563)))):
            tile=np.asarray(Image.open(ROOT/"assets/resource/image"/image_name).convert("RGB"))[:,:,::-1]
            h,w=tile.shape[:2]
            for x,y in points:
                yard[y:y+h,x:x+w]=tile
    assert not probe(FRIEND,frame("home")).hit
    assert not probe(YARD,yard,{"recognition":"TemplateMatch","template":["general/加速.png"],"roi":[1144,8,340,64]}).hit
    got=probe(YARD,yard)
    assert got.hit and got.best_result.score>.92
    assert len(probe(POT,yard).filtered_results)==5
    assert not probe(YARD,frame("home")).hit
    assert not probe(YARD,drawer).hit
    print("RC4_REAL_FRAMES_OK")


if __name__ == "__main__":
    if "--replay" in sys.argv:
        replay()
    else:
        unittest.main()

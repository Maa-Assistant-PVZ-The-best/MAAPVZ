"""PI → Maa → Agent smoke check. Offline by default, --live-home only reads the home screen."""
import json
import os
import subprocess
import sys
from pathlib import Path
import time

import maa
import numpy as np
from PIL import Image
from maa.agent_client import AgentClient
from maa.controller import CustomController
from maa.library import Library
from maa.resource import Resource
from maa.tasker import Tasker
from maa.define import LoggingLevelEnum

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / os.getenv("MAAPVZ_MXU_DIR", "install-mxu")


def main():
    pi = json.loads((PKG / "interface.json").read_text(encoding="utf8"))
    ios = next(c for c in pi["controller"] if c["type"] == "IOS")
    image = np.ascontiguousarray(np.asarray(Image.open(ROOT / "ios/tests/fixtures/replay/home.png").convert("RGB"))[:, :, ::-1])
    clicks, replay = [], []
    class Offline(CustomController):
        def start_app(self, intent): return True
        def connect(self): return True
        def request_uuid(self): return "offline"
        def screencap(self):
            return image.copy()
        def touch_down(self, contact, x, y, pressure): return self.click(x, y)
        def touch_move(self, contact, x, y, pressure): return True
        def touch_up(self, contact): return True
        def click(self, *args):
            nonlocal image
            if replay:
                image = replay.pop(0)
            clicks.append(args)
            return True

    Library.open(Path(maa.__file__).parent / "bin", agent_server=False)
    Tasker.set_stdout_level(LoggingLevelEnum.Off)
    resource = Resource()
    resource.use_cpu()
    for rel in pi["resource"][0]["path"] + ios["attach_resource_path"]:
        assert resource.post_bundle(PKG / rel).wait().succeeded, rel
    live = sys.argv[1:] == ["--live-home"]
    if live:
        sys.path.insert(0, str(ROOT))
        from ios import device
        targets = device.devices()
        if len(targets) != 1:
            raise RuntimeError("只读验证要求恰好一台 USB 设备")
        ctrl = device.connect(targets[0], {"type":"iOS", "transport":"usb", "short_side":720},
                              False, lambda job: job.wait())
        frame = ctrl.post_screencap().wait().get()
        if frame is None or frame.shape[0] != 720:
            raise RuntimeError("未取得横屏，跳过主页检查")
    else:
        ctrl = Offline()
        ctrl.set_screenshot_use_raw_size(True)
        assert ctrl.post_connection().wait().succeeded
    tasker = Tasker()
    assert tasker.bind(resource, ctrl)
    client = AgentClient()
    assert client.bind(resource)
    assert client.register_sink(resource, ctrl, tasker)
    client.set_timeout(15000)
    agent = pi["agent"]
    # Mock only the USB identity probe in the child. The Maa RPC calls, resource
    # bundles, entry actions, scene resolver and recognition run in the package.
    script = ("import runpy,sys;from unittest.mock import patch;"
              "sys.path.insert(0,'.');from ios import device;"
              "patch.object(device,'verify_usb_target',return_value='offline').start();"
              "runpy.run_path('./agent/main.py',run_name='__main__')")
    cmd = [str(PKG / agent["child_exec"]), *agent["child_args"][:-1], "-c", script, client.identifier]
    if live:
        cmd = [str(PKG / agent["child_exec"]), *agent["child_args"], client.identifier]
    proc = subprocess.Popen(cmd, cwd=PKG, env={**os.environ, "PI_CONTROLLER": json.dumps(ios),
                                             "MAAPVZ_IOS_RANKED_TRIAL": "0", "PYTHONPATH": ""})
    try:
        assert client.connect()
        assert "IOSPrepare" in resource.custom_action_list
        for task in pi["task"]:
            entry = task["entry"]
            node = resource.get_node_data(entry)
            if entry == "测试1":
                assert not node["enabled"]
            elif entry == "cleanup_maafw_bak_logs":
                assert node["action"]["param"]["custom_action"] == "CleanupMaafwBakLogs"
            else:
                assert node["action"]["param"]["custom_action"] == "IOSPrepare", entry
        entries = ["签到_前置检查", "无尽挑战_前置检查_ref"]
        if not live:
            entries.extend(("启动游戏_选择渠道服", "时空秘境_前置检查",
                            "刷金币_前置检查"))
        for entry in entries:
            job = tasker.post_task(entry, {entry: {"next": ["定位_在主界面"], "timeout": 4000}})
            deadline = time.monotonic() + 20
            while not job.done and time.monotonic() < deadline:
                time.sleep(.1)
            assert job.done and job.succeeded, entry
            assert [n.name for n in job.get().nodes] == [entry, "定位_在主界面"]
            print("[iOS] OK", entry, file=sys.stderr)
        # A change to portrait immediately before a click must stop the task.
        path = PKG / "debug" / f"ios-{proc.pid}"
        assert list(path.glob("task-*.json")), "Missing MXU task callbacks"
        if live:
            return
        if (PKG / "jobs/current.json").exists():
            entry, load = "无尽挑战_前置检查_ref", "无尽挑战_加载作业集代码"
            job = tasker.post_task(entry, {load: {"next": [], "custom_action_param": {
                "重置": True, "起始关卡": 1}}}).wait()
            assert job.succeeded and [n.name for n in job.get().nodes] == [entry, load], entry
            assert not clicks
            print("[iOS] OK stock JobSetLoad via jobs/current.json", file=sys.stderr)
        # Verify the success path too, so a permanently disabled controller cannot pass.
        assert not clicks
        entry = "iOS_模拟点击"
        job = tasker.post_task(entry, {entry: {"action": "Click", "target": [45, 50]}}).wait()
        assert job.succeeded and clicks == [(45, 50)], clicks
        clicks.clear()
        # Redacted, checked-in replay; the distribution includes no test fixtures.
        calendar = ROOT / "ios/tests/fixtures/replay/sign-calendar-full.png"
        if calendar.exists():
            with Image.open(calendar) as sample:
                replay.extend([np.ascontiguousarray(np.asarray(sample.convert("RGB"))[:, :, ::-1]), image])
            job = tasker.post_task("签到_前置检查").wait()
            assert job.succeeded and len(clicks) == 2, (clicks, job.succeeded)
            report = path / f"task-{job.job_id}.json"
            deadline = time.monotonic() + 3
            while not report.exists() and time.monotonic() < deadline:
                time.sleep(.05)
            result = json.loads(report.read_text(encoding="utf8"))
            assert result["business_status"] == "PASS" and result["returned_home"], result
            clicks.clear()
        # False positive prevention: the home screen must not acknowledge sharing.
        entry = "创意庭院_分享_渠道_QQ"
        job = tasker.post_task(entry, {entry: {"recognition": "DirectHit", "timeout": 450}}).wait()
        assert not job.succeeded and not clicks, (job.succeeded, clicks)
        image = np.ascontiguousarray(image.transpose(1, 0, 2))
        entry = "iOS_离线屏幕旋转"
        job = tasker.post_task(entry, {entry: {"action": "Click", "target": [45, 50], "pre_delay": 0}}).wait()
        assert not clicks and not job.succeeded, (clicks, job.succeeded)

        if os.getenv("MAAPVZ_REPLAY_CALIBRATION"):
            # Opt-in local XDB originals. Never distribute personal screenshots.
            sys.path.insert(0, str(PKG))
            from ios.geometry import Size
            from ios.resource_adapter import ResourceAdapter
            from ios.tools.audit_ios_nodes import load_android_nodes
            from ios.task_outcomes import sign_calendar_checked
            nodes, errors = load_android_nodes()
            assert nodes and not errors, errors
            effective = ResourceAdapter().task_overrides(nodes, Size(1558, 720))
            assert resource.override_pipeline(effective)
            cases = json.loads((ROOT / "ios/tests/device_replays.json").read_text("utf-8"))
            folder = ROOT / os.environ["MAAPVZ_REPLAY_CALIBRATION"]
            for key, labels in cases.items():
                with Image.open(folder / (key + ".png")) as sample:
                    frame = np.ascontiguousarray(np.asarray(sample.convert("RGB"))[:, :, ::-1])
                assert frame.shape == (720, 1558, 3), key
                for label in labels:
                    node = resource.get_node_object(label.lstrip("!"))
                    reco = node.recognition
                    detail = tasker.post_recognition(reco.type, reco.param, frame).wait().get()
                    hit = bool(detail and detail.nodes and detail.nodes[-1].recognition.hit)
                    assert hit == (not label.startswith("!")), (key, label, hit)
                    print("[iOS:回放]", key, label, hit, file=sys.stderr)
            with Image.open(folder / "calendar14.png") as calendar:
                assert sign_calendar_checked(np.asarray(calendar.convert("RGB"))[:, :, ::-1])
            assert not clicks
            print("[iOS] OK 真机采样回归", sum(map(len, cases.values())), file=sys.stderr)

            # The live branch has already returned. Check the native controller
            # receives every stroke and the original agent consumes iOS points.
            from ios.calibration import SECOND_PASS
            image = np.ascontiguousarray(image.transpose(1, 0, 2))
            # Advance a real iPhone frame only on an actual controller click.
            # Stop before farming, publishing, modifying slots or matchmaking.
            from ios.resource_adapter import _loads_jsonc
            duel_options = _loads_jsonc((PKG / "resource/task/pair_duel/pair_duel.json").read_text("utf8"))
            ranged = next(case["pipeline_override"] for case in duel_options["option"]["植物摆位"]["cases"]
                          if case["name"] == "远程植物摆位")
            for first, last, frames, expected in [
                ("创意庭院_使用收藏的关卡_第一个收藏关", "创意庭院_游玩_结算",
                 ["y1420", "y1421", "y1423", "y1429", "y1430", "y1432"],
                 [(596, 299, 6, 2), (724, 568, 124, 60), (718, 470, 121, 53),
                  (672, 552, 210, 69), (568, 646, 132, 54)]),
                # The keyboard must remain visible between keys. Only candidate
                # selection and return depend on the next composition screenshot.
                ("创意庭院_选择砸罐子_输入名字", "创意庭院_选择砸罐子_输入名字",
                 ["y1449", "y1451", "y1452"] + ["y1461"] * 7 + ["y1462", "y1463"],
                 [(x-8, y-8, 17, 17) for x, y in (
                     (1206, 573), (1064, 426), (505, 646), (922, 499), (1064, 573), (1064, 426),
                     (1206, 499), (1206, 573), (922, 499), (450, 432), (1348, 611))]),
                ("创意庭院_砸罐子_发布_点击关卡", "创意庭院_砸罐子_发布_关闭",
                 ["yc03", "yc04", "yc05", "yc06", "yc07", "yc08"],
                 [(500, 150, 170, 178), (482, 567, 128, 62), (636, 492, 137, 52),
                  (710, 492, 138, 52), (1096, 56, 64, 65)]),
                ("创意庭院_游玩_等待结算", "创意庭院_游玩_结算",
                 ["live-210356/step107", "live-210356/step110", "live-210356/after"],
                 [(670, 548, 215, 73), (705, 610, 146, 71)]),
                ("创意庭院_砸罐子_进入", "创意庭院_砸罐子_局内_结算",
                 ["y1467", "y1471", "y1472", "y1473", "y1474", "y1475", "y1477", "y1480"],
                 [(724, 568, 124, 60), (1440, 90, 86, 100), (1440, 199, 86, 100),
                  (1440, 308, 86, 100), (1440, 417, 86, 100), (1440, 526, 86, 100),
                  (710, 614, 134, 62)]),
                ("地宫1无尽_地宫秘境1", "地宫1无尽_无尽模式_继续",
                 ["s1404", "s1405", "s1408", "s1409", "s1412"],
                 [(401, 422, 68, 65), (986, 552, 164, 64), (1203, 615, 101, 65), (712, 491, 135, 52)]),
                ("地宫2无尽_地宫秘境2", "地宫2无尽_无尽模式_确定",
                 ["s1404", "s1427", "s1431", "s1432", "s1436"],
                 [(401, 494, 68, 65), (986, 552, 164, 64), (1203, 615, 101, 65), (712, 491, 135, 52)]),
                # On the map 0 selects the early deck, 164 the late deck.
                # Stop before calling SelectPlants on an unchanging screenshot.
                ("地宫1无尽_无尽模式", "地宫1无尽_第一关_清空卡牌",
                 ["s1408", "s1409", "s1412", "s1412"],
                 [(1203, 615, 101, 65), (712, 491, 135, 52), (89, 645, 127, 63)]),
                ("地宫2无尽_无尽模式", "地宫2无尽_切换配置",
                 ["s1431", "s1432", "s1436", "s1436"],
                 [(1203, 615, 101, 65), (712, 491, 135, 52), (89, 645, 127, 63)]),
                ("点击竞技", "双人对决_竞技",
                 ["d1403", "d1404", "d1406", "d1408"],
                 [(1060, 618, 98, 100), (1120, 501, 117, 94), (1060, 218, 227, 275)]),
                # Reuse the same pre-placement board for the four plant inputs.
                # This checks command positions only, not that the server accepted them.
                ("识别成功，启动！", "游戏失败",
                 ["du14a06", "du14b0040", "du14b0040", "du14b0040", "du14b0040",
                  "du14b0049", "du14b0076", "du14a08"],
                 [(1369, 640, 187, 74), (107, 151, 77, 47), (786, 179, 64, 74),
                  (202, 151, 77, 47), (594, 179, 64, 74), (107, 351, 77, 51), (700, 616, 160, 53)]),
            ]:
                for key in frames:
                    with Image.open(folder / (key + ".png")) as sample:
                        replay.append(np.ascontiguousarray(np.asarray(sample.convert("RGB"))[:, :, ::-1]))
                image = replay.pop(0)
                options = {last: {"next": []}}
                if first.endswith("无尽_无尽模式"):
                    for phase in ("切换配置", "第一关_清空卡牌", "识别_开始战斗"):
                        options[first.split("_")[0] + "_" + phase] = {"next": []}
                if first == "识别成功，启动！":
                    options.update(ranged)
                    options[first] = {"timeout": 6000}
                job = tasker.post_task(first, options).wait()
                if first.endswith("无尽_无尽模式"):
                    names = [n.name for n in job.get().nodes]
                    assert names[-1] == last and not any("重开" in n for n in names), names
                assert job.succeeded and not replay and len(clicks) == len(expected), (first, clicks)
                for (x, y), (left, top, width, height) in zip(clicks, expected):
                    assert left <= x < left+width and top <= y < top+height, (first, clicks)
                print("[iOS] OK 连续回放", first, clicks, file=sys.stderr)
                clicks.clear()
            coin = "埃及1_滑一下全屏领取金币"
            job = tasker.post_task(coin, {SECOND_PASS: {"next": []}}).wait()
            assert job.succeeded and [n.name for n in job.get().nodes] == [coin, SECOND_PASS]
            expected = [tuple(s["begin"]) for name in (coin, SECOND_PASS) for s in effective[name]["swipes"]]
            assert sorted(clicks) == sorted(expected), clicks
            clicks.clear()
            for name in ("埃及1_选择多余植物进行占位", "埃及1_检查仙人掌冷却并点击_种植"):
                job = tasker.post_task(name, {name: {"next": [], "repeat": 3}}).wait()
                points = effective[name]["action"]["param"]["custom_action_param"]["ios_points"]
                assert job.succeeded and clicks == list(map(tuple, points[:3])), (name, clicks)
                clicks.clear()
            print("[iOS] OK 轨迹 5+5，补位、落子各 3 次", file=sys.stderr)
    finally:
        if tasker.running:
            tasker.post_stop()
        if client.connected:
            client.disconnect()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)


if __name__ == "__main__":
    main()

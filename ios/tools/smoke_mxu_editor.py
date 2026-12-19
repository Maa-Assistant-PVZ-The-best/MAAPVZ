"""Offline MXU editor acceptance. Never opens an iOS controller or a real browser.

Follow the packaged PI default option to the stock OpenJobEditor action. The
launch shim binds the same Flask application on an ephemeral loopback port
instead of taking over the real editor's port 5000.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request

import jsonc
import maa
import numpy as np
from maa.agent_client import AgentClient
from maa.controller import CustomController
from maa.define import LoggingLevelEnum
from maa.library import Library
from maa.resource import Resource
from maa.tasker import Tasker
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
ENDLESS = "无尽挑战_前置检查_ref"
EDITOR = "无尽挑战_编辑作业集"
LOAD = "无尽挑战_加载作业集代码"

SERVER = r"""
import json, os, time
from pathlib import Path
from werkzeug.serving import make_server
import pvz
work=Path(os.environ['MXU_EDITOR_SMOKE_STATE'])
root=Path(os.environ['MXU_EDITOR_SMOKE_PACKAGE']).resolve()
meta=Path(pvz.JOBS_DIR).resolve()
assert Path(pvz.PROJECT_DIR).resolve()==root and meta==root/'jobs', (pvz.PROJECT_DIR, meta)
with make_server('127.0.0.1', 0, pvz.app) as server:
    server.timeout=0.2
    (work/'server.json').write_text(json.dumps({'port':server.server_port,
        'jobs':str(meta),'pid':os.getpid()}),encoding='utf8')
    end=time.monotonic()+45
    while time.monotonic()<end and not (work/'stop').exists():
        server.handle_request()
(work/'stopped').write_text('closed', encoding='utf8')
"""

CHILD = r"""
from pathlib import Path
import json, os, runpy, subprocess, sys
from unittest.mock import patch
root=Path.cwd().resolve()
work=Path(os.environ['MXU_EDITOR_SMOKE_STATE'])
assert root==Path(os.environ['MXU_EDITOR_SMOKE_PACKAGE']).resolve()
sys.path[:0]=[str(root),str(root/'agent')]
import my_action
from ios import device

def verify(controller, spec):
    with (work/'device-probes').open('a', encoding='utf8') as f:
        f.write('simulated\n')
    assert (work/'enable-simulated-game').exists(), 'Editor path attempted device setup'
    return "offline"

class EditorLaunch:
    def __getattr__(self, k):
        return getattr(subprocess, k)

    def run(self, argv, **kw):
        if len(argv) != 6 or argv[-1] != '--open-browser':
            return subprocess.run(argv, **kw)
        exe, opts, utf8, dontwrite, source, cli = argv
        assert (opts, utf8, dontwrite, cli) == ('-X','utf8','-B','--open-browser')
        assert Path(exe).resolve()==Path(sys.executable).resolve()
        assert Path(source).resolve()==root/'game_assist_tools/endless_setup/pvz.py'
        assert Path(kw['cwd']).resolve()==Path(source).parent
        assert Path(kw['env']['MAAPVZ_DIR']).resolve()==root, kw['env']['MAAPVZ_DIR']
        assert "MAAPVZ_IOS_RUNTIME_CONFIG" not in kw['env']
        (work/'launch.json').write_text(json.dumps({'script': str(source),
             'entry':cli,'project':kw['env']['MAAPVZ_DIR']}),encoding='utf8')
        subprocess.Popen([exe,'-B','-X','utf8','-c',SERVER], cwd=kw['cwd'], env=kw['env'],
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        import time
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            if (work/'server.json').is_file():
                (work/'browser-url').write_text(my_action.JOB_EDITOR_URL,encoding='utf8')
                return subprocess.CompletedProcess(argv,0,stdout='',stderr='')
            time.sleep(.05)
        return subprocess.CompletedProcess(argv,1,stdout='',stderr='isolated test server timeout')


pick_python = my_action._pick_flask_python
def after_game():
    # Simulate an earlier IOSPrepare in this Agent, after startup env cleanup.
    stale = work / "selection.json"
    stale.write_text('{"layout_safe":false,"coords":{}}', encoding="utf8")
    os.environ["MAAPVZ_IOS_RUNTIME_CONFIG"] = str(stale)
    return pick_python()

with patch.object(my_action,'_pick_flask_python',after_game), \
     patch.object(my_action,'subprocess',EditorLaunch()), \
     patch.object(device,'verify_usb_target',verify):
    runpy.run_path(str(root/'agent/main.py'),run_name='__main__')

"""


def wait_text(path, limit=10):
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        if path.is_file():
            data = path.read_text(encoding="utf8")
            if data:
                return data
        time.sleep(0.05)
    raise TimeoutError(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    pkg = args.package.resolve()
    candidates = ("ios-rc.3.", "ios-rc.4.", "ios-rc.5.", "ios-jobfix.")
    if not any(tag in pkg.name for tag in candidates) or not (pkg / "BUILD-MANIFEST.json").is_file():
        raise ValueError("Use a new, verified RC candidate, never an existing installation.")
    assert not (pkg / "jobs").exists(), "Requires a clean candidate; never modify any real JobSets"
    pi = json.loads((pkg / "interface.json").read_text(encoding="utf8"))
    ctrl_cfg = next(c for c in pi["controller"] if c["type"] == "IOS")
    fragment = jsonc.loads((pkg / "resource/task/endless_ref/endless_ref.json").read_text(encoding="utf8"))
    modes = fragment["option"]["作业集模式"]
    selected = next(x for x in modes["cases"] if x["name"] == modes["default_case"])
    assert selected["name"] == "编辑作业集"
    assert "iOS 本地作业集与 Guard" not in fragment["option"]
    fixture = json.loads((ROOT / "ios/tests/fixtures/jobsets/ios-regression-fixture.json").read_text(encoding="utf8"))
    code = "rc3-offline-editor-fixture"
    fixture.update(code=code, name="RC.3 simulated import")
    home = np.ascontiguousarray(np.asarray(Image.open(
        ROOT / "ios/tests/fixtures/replay/home.png").convert("RGB"))[:, :, ::-1])
    clicks = []

    class Offline(CustomController):
        def connect(self): return True
        def request_uuid(self): return "offline"
        def screencap(self): return home.copy()
        def click(self, *p):
            clicks.append(p)
            return False
        def touch_down(self, *p):
            clicks.append(p)
            return False

    Library.open(Path(maa.__file__).parent / "bin", agent_server=False)
    Tasker.set_stdout_level(LoggingLevelEnum.Off)
    resource = Resource()
    resource.use_cpu()
    for rel in pi["resource"][0]["path"] + ctrl_cfg["attach_resource_path"]:
        assert resource.post_bundle(pkg / rel).wait().succeeded, rel
    ctrl = Offline()
    ctrl.set_screenshot_use_raw_size(True)
    assert ctrl.post_connection().wait().succeeded
    tasker = Tasker()
    assert tasker.bind(resource, ctrl)
    client = AgentClient()
    assert client.bind(resource) and client.register_sink(resource, ctrl, tasker)
    client.set_timeout(15000)
    with tempfile.TemporaryDirectory(prefix="maapvz-rc3-editor-") as tmp:
        work = Path(tmp)
        env = {k: v for k, v in os.environ.items() if k not in
               ("MAA_JOB_EDITOR_ANDROID", "ANDROID_ROOT", "ANDROID_DATA")}
        env.update(PI_CONTROLLER=json.dumps(ctrl_cfg), PYTHONPATH="", PYTHONDONTWRITEBYTECODE="1",
                   MXU_EDITOR_SMOKE_STATE=str(work), MXU_EDITOR_SMOKE_PACKAGE=str(pkg),
                   MAAPVZ_DIR=str(work / "intentionally-stale"))
        with (work / "agent.log").open("wb") as out:
            agent = subprocess.Popen([str(pkg / pi["agent"]["child_exec"]), "-B", "-X", "utf8",
                "-c", "SERVER="+repr(SERVER)+"\n"+CHILD, client.identifier], cwd=pkg, env=env,
                stdout=out, stderr=subprocess.STDOUT, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            try:
                assert client.connect()
                assert {"OpenJobEditor", "JobSetLoad", "CleanupMaafwBakLogs"}.issubset(resource.custom_action_list)
                assert resource.get_node_data(EDITOR)["action"]["param"]["custom_action"] == "OpenJobEditor"
                job = tasker.post_task(ENDLESS, selected["pipeline_override"]).wait()
                assert job.succeeded and [n.name for n in job.get().nodes] == [ENDLESS, EDITOR]
                assert not (work / "device-probes").exists() and not clicks
                launch = json.loads(wait_text(work / "launch.json"))
                server = json.loads(wait_text(work / "server.json"))
                assert wait_text(work / "browser-url") == "http://127.0.0.1:5000"
                url = "http://127.0.0.1:" + str(server["port"])

                def http(path, payload=None, headers=None):
                    req = urllib.request.Request(url + path,
                        data=None if payload is None else json.dumps(payload).encode("utf8"),
                        headers={"Content-Type": "application/json", **(headers or {})})
                    with urllib.request.urlopen(req, timeout=10) as result:
                        return result.read()

                html = http("/").decode("utf8")
                assert "选择作业集" in html and "导入作业集" in html
                assert http("/static/js/11-import.js") and http("/static/js/27f-jobset-export.js")
                initial = json.loads(http("/list_jobs"))
                assert initial["status"] == "success" and not initial["jobs"]
                assert json.loads(http("/save_job", fixture, {"If-None-Match":"*"}))["status"] == "success"
                fixture["name"] = "RC.3 simulated edit and save"
                assert json.loads(http("/save_job", fixture))["status"] == "success"
                saved = json.loads(http("/load_job?code=" + code))["job"]
                assert saved["name"] == fixture["name"]
                end = saved["tables"][0]["compiled"]["normal"]["无尽挑战_组合动作_收尾"]
                assert "swipe:" in end["custom_action_param"]
                assert json.loads(http("/set_current_job", {"code": code}))["status"] == "success"
                listing = json.loads(http("/list_jobs"))
                assert listing["current"] == code and listing["jobs"][0]["current"]
                assert Path(server["jobs"]) == (pkg / "jobs").resolve()
                assert json.loads((pkg / "jobs/current.json").read_text(encoding="utf8")) == {"code": code}

                # Original runtime reads current.json as usual. Stop at the loader on the fake controller.
                (work / "enable-simulated-game").touch()
                args_for_test = {LOAD: {"next": [], "custom_action_param": {"重置": True, "起始关卡": 23}}}
                job = tasker.post_task(ENDLESS, args_for_test).wait()
                assert job.succeeded and [n.name for n in job.get().nodes] == [ENDLESS, LOAD]
                assert not clicks
                assert set(json.loads((pkg/"jobs/current.json").read_text(encoding="utf8"))) == {"code"}
                # Flush independent RPC output and ensure the inherited starting level is not overwritten.
                log = wait_text(work / "agent.log")
                assert f"code={code}" in log and "起始关卡=23" in log
                result = dict(
                    mode=selected["name"], actual_editor_node=EDITOR, registered="OpenJobEditor",
                    launch=launch, real_flask=True, browser_open_stub="http://127.0.0.1:5000",
                    user_editor_port_untouched=True, current_file=str(pkg / "jobs/current.json"),
                    static_assets=True, imports=True, edits_and_saves=True, current_selection=True,
                    original_loader=True, effective_starting_level=23,
                    mock_clicks=len(clicks), real_device=False,
                )
                args.report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
                print(json.dumps(result,ensure_ascii=False,indent=2))
            except Exception:
                print((work / "agent.log").read_text(encoding="utf8",errors="replace"), file=sys.stderr)
                raise
            finally:
                (work / "stop").touch()
                if (work / "server.json").is_file():
                    wait_text(work / "stopped", 5)
                if tasker.running:
                    tasker.post_stop()
                if client.connected:
                    client.disconnect()
                try:
                    agent.wait(5)
                except subprocess.TimeoutExpired:
                    agent.terminate()
                    agent.wait(5)


if __name__ == "__main__":
    main()

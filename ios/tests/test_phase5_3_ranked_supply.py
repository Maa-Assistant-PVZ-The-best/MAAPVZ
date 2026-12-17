"""No-device regression for evidence-gated ranked free supply selection."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"agent"))
from jobset.engine import JobSet, JobSetError
from jobset.ranked_free_supply import low_priority

def job():
    p=ROOT/"ios/tests/fixtures/jobsets/ios-regression-fixture.json"
    return JobSet(json.loads(p.read_text(encoding="utf8")))


class RankedSupplyTests(unittest.TestCase):
    def test_only_immediately_preceding_stage_and_explicit_low_badges(self):
        js=job()
        observed={"能量花":("橙",2),"火鸡投手":("橙",1),"三叶草":("蓝",5),"非作业植物":("紫",0),
                  "守卫菇":("白",None),"粉丝心叶兰":("橙",True)}
        self.assertEqual(low_priority(js,64,observed)[0],("all","orange"))
        for level in (63,65,150):
            self.assertFalse(low_priority(js,level,observed)[0])
        with self.assertRaises(JobSetError): js.pick_table(150)

    def test_native_original_and_free_visible_only(self):
        env={**os.environ,"MAAPVZ_IOS_RUNTIME_CONFIG":"1","PYTHONDONTWRITEBYTECODE":"1"}
        p=subprocess.run([sys.executable,"-B","-X","utf8",__file__,"--native"],
                    cwd=ROOT,env=env,capture_output=True,encoding="utf8",timeout=100)
        self.assertEqual(p.returncode,0,p.stderr[-3000:]+p.stdout[-1200:])
        self.assertIn("FREE_SUPPLY_OK",p.stdout)


def native():
    import numpy as np
    from PIL import Image
    import maa
    from maa.library import Library
    from maa.resource import Resource
    from maa.tasker import Tasker
    from maa.controller import CustomController
    from maa.agent.agent_server import AgentServer
    from jobset.ranked_free_supply import low_priority
    sys.path.insert(0,str(ROOT))
    from ios.geometry import Size
    from ios.resource_adapter import ResourceAdapter
    noop=lambda *a:lambda cls:cls
    with patch.object(AgentServer,"custom_action",noop),patch.object(AgentServer,"custom_recognition",noop):
        from jobset import runtime as rt
    js=job(); table=js.pick_table(14)
    tr=NS(count=14)
    values=[]
    class Ctx:
        def get_task_job(self): return NS(job_id=42)
        def override_pipeline(self,value): values.append(value);return True
    ctx=Ctx()
    rt._STATE.update(jobset=js,tracker=tr,training=False)
    S,V,C,F=rt.SUPPLY_NODE_ENTRY,rt.SUPPLY_NODE_VIEW,rt.NODE_SUPPLY_CONFIRM,rt.SUPPLY_NODE_FALLBACK
    A,O=rt.SUPPLY_NODE_BY_ID["all"],rt.SUPPLY_NODE_BY_ID["orange"]
    rt.JobSetFight._apply_supply(ctx,table); original=values[-1]
    assert original[S]["next"][0]==V and original[V]["enabled"] and "enabled" not in original[S]
    rt.record_ranked_supply_stock(ctx,42,{"火鸡投手":("橙",1)})
    assert original==values[-1]  # regular iOS keeps the authored order
    assert "ios_ranked_free_supply" not in rt._STATE
    os.environ["MAAPVZ_IOS_STOCK_EXPERIMENT"]="1"
    rt.record_ranked_supply_stock(ctx,42,{"火鸡投手":("橙",1)})
    rescue=values[-1]
    assert rescue[S]["next"][:3]==[C,A,O] and V not in rescue[S]["next"]
    assert rescue[V]["enabled"]==original[V]["enabled"] and "enabled" not in rescue[S]
    rt.JobSetFight._apply_supply(ctx,table); assert rescue==values[-1]  # no duplicate nodes
    tr.count=15;rt.JobSetFight._apply_supply(ctx,table);assert rescue==values[-1]
    tr.count=16;rt.JobSetFight._apply_supply(ctx,table);assert original==values[-1]
    tr.count=14;rt._STATE["ios_ranked_free_supply"]["time"]-=605
    rt.JobSetFight._apply_supply(ctx,table);assert original==values[-1]
    rt.record_ranked_supply_stock(ctx,42,{"火鸡投手":("橙",1)})
    ctx.get_task_job=lambda:NS(job_id=43)
    rt.JobSetFight._apply_supply(ctx,table);assert original==values[-1]
    ctx.get_task_job=lambda:NS(job_id=42)
    rt._STATE["training"]=True
    rt.JobSetFight._apply_supply(ctx,table);assert original==values[-1]
    rt._STATE["training"]=False
    os.environ.pop("MAAPVZ_IOS_RUNTIME_CONFIG")
    rt.JobSetFight._apply_supply(ctx,table);assert original==values[-1]
    imgs=[np.ascontiguousarray(np.asarray(Image.open(ROOT/"ios/tests/fixtures"/
          f"phase53_ranked_supply_{k}_regions.png").convert("RGB"))[:,:,::-1]) for k in ("visible","selected")]
    clicks=[]
    display=[0]
    class Ctrl(CustomController):
        def request_uuid(self):return "offline-free-supply-only"
        def connect(self):return True
        def screencap(self):return imgs[display[0]].copy()
        def click(self,x,y):
            clicks.append((x,y)); display[0]=1;return True
        def touch_down(self,contact,x,y,pressure):return self.click(x,y)
        def touch_up(self,contact):return True
    Library.open(Path(maa.__file__).parent/"bin",agent_server=False)
    r=Resource();r.use_cpu()
    assert r.post_bundle(ROOT/"assets/resource").wait().succeeded
    assert r.post_bundle(ROOT/"ios/resources").wait().succeeded
    assert r.override_pipeline(ResourceAdapter().build_overrides(Size(1558,720)))
    ctrl=Ctrl();ctrl.set_screenshot_use_raw_size(True);assert ctrl.post_connection().wait().succeeded
    t=Tasker();assert t.bind(r,ctrl)
    override={**rescue,C:{"next":[],"post_delay":0},S:{**rescue[S],"enabled":True}}
    def run():
        task=t.post_task(S,override).wait()
        assert task.succeeded
        return [n.name for n in task.get().nodes]
    assert run()==[S,O,C],clicks
    assert len(clicks)==2 and 780<clicks[0][0]<1010 and 570<clicks[1][1]<660,clicks
    clicks.clear()
    assert run()==[S,C] and len(clicks)==1,clicks
    print("FREE_SUPPLY_OK")


if __name__=="__main__":
    if "--native" in sys.argv:native()
    else:unittest.main()

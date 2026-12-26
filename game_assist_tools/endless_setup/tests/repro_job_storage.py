"""用临时目录测试两个独立 Flask 服务的作业集接口，不启动服务器、不读写用户作业。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pvz
import pvz_android


class StorageCases:
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.jobs = Path(tmp.name)
        self.compile_job = self.server._compile_jobset
        for attr, value in (("JOBS_DIR", tmp.name), ("_compile_jobset", lambda data: data)):
            replacement = patch.object(self.server, attr, value)
            replacement.start()
            self.addCleanup(replacement.stop)
        self.client = self.server.app.test_client()

    # 模型：GPT-6，思考强度：未知
    def test_endless_plant_images(self):
        root = self.jobs / "plant_ref_endless"
        folder = root / "orange_card"
        sub = folder / "cactus"
        sub.mkdir(parents=True)
        (sub / "b.png").write_bytes(b"second")
        (sub / "a.PNG").write_bytes(b"first")
        (folder / "cactus.png").write_bytes(b"flat")
        (folder / "unlisted.png").write_bytes(b"unlisted")
        (folder / "missing.txt").write_bytes(b"wrong type")
        (root / "blue_card").mkdir()
        (root / "blue_card" / "missing.png").write_bytes(b"wrong rarity")
        plants = [{"en": name, "rarity": "橙"} for name in ("cactus", "missing")]
        with patch.object(self.server, "PLANT_ENDLESS_DIR", str(root)), \
                patch.object(self.server, "_load_plants_json", return_value=plants):
            found, missing = self.client.get("/plants").get_json()["plants"]
            self.assertTrue(found["has_img_endless"])
            self.assertFalse(missing["has_img_endless"])
            self.assertFalse(missing["img_endless"])
            url = found["img_endless"]
            self.assertEqual(url, "/plants/endless/cactus.png")
            with self.client.get(url) as response:
                self.assertEqual((response.mimetype, response.data), ("image/png", b"flat"))
            (folder / "cactus.png").unlink()
            with self.client.get(url) as response:
                self.assertEqual(response.data, b"first")
            for path in ("unlisted.png", "missing.png", "cactus/a.PNG", "../cactus.png",
                         r"..%5Cunlisted.png", "orange_card/unlisted.png", "cactus.txt"):
                self.assertEqual(self.client.get("/plants/endless/" + path).status_code, 404, path)

    def test_save_block_plan_with_real_compiler(self):
        self.assertEqual(self.client.get("/list_jobs").get_json()["chain_blocks_version"], 1)
        plan = {"version": 1, "end": {"type": "settle", "wait": 2.25, "before": 0}, "blocks": [
            {"id": str(i), "name": "板块" + str(i), "loop": True, "enabled": True, "clock": "local",
             "cut": "round", "rule": "count", "seconds": 1, "gap": 0, "count": 2,
             "actions": [{"type": "action", "action": "wait", "ms": i * 100}]}
            for i in range(1, 5)]}
        raw = {"code": "blocks", "tables": [{"boss": {"chain_blocks": plan}}]}
        with patch.object(self.server, "_compile_jobset", self.compile_job):
            self.assertEqual(self.client.post("/save_job", json=raw).status_code, 200)
        self.assertEqual(self.client.post("/set_current_job", json={"code": "blocks"}).status_code, 200)
        listing = self.client.get("/list_jobs").get_json()
        loaded = self.client.get("/load_job", query_string={"code": listing["current"]}).get_json()
        table = loaded["job"]["tables"][0]
        self.assertEqual(table["boss"]["chain_blocks"], plan)
        nodes = table["compiled"]["boss"].values()
        active = [n for n in nodes if n.get("custom_action") == "BatchSwipe"]
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["timeout"], 2250)
        self.assertEqual(len(active[0]["custom_action_param"]["chain_blocks"]["blocks"]), 4)

    def save(self, name, create_only=False):
        return self.client.post("/save_job", json={"code": "a", "name": name},
                                headers={"If-None-Match": "*"} if create_only else {})

    def test_reserved_name(self):
        pointer = self.jobs / "current.json"
        pointer.write_text('{"code":"a"}', encoding="utf-8")
        for code in ("current", "CURRENT", "CuRrEnT"):
            with self.subTest(code=code):
                self.assertEqual(self.client.get("/load_job", query_string={"code": code}).status_code, 400)
                for url in ("/save_job", "/set_current_job", "/delete_job"):
                    self.assertEqual(self.client.post(url, json={"code": code}).status_code, 400, url)
                self.assertEqual(pointer.read_text(encoding="utf-8"), '{"code":"a"}')
        self.assertEqual(self.client.post("/set_current_job", json={"code": ""}).status_code, 200)
        self.assertEqual(json.loads(pointer.read_text(encoding="utf-8")), {"code": ""})

    def test_bom_job_and_current_pointer(self):
        job = {"code": "a", "name": "中文作业", "tables": [{}], "tags": ["难民", None, "", "  ", "月卡"]}
        (self.jobs / "a.json").write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8-sig")
        (self.jobs / "current.json").write_text('{"code":"a"}', encoding="utf-8-sig")
        listing = self.client.get("/list_jobs").get_json()
        self.assertEqual(listing["current"], "a")
        self.assertEqual(listing["jobs"], [{"code": "a", "current": True, "name": "中文作业",
                                            "tables": 1, "version": "", "tags": ["难民", "月卡"]}])
        self.assertEqual(self.client.get("/load_job?code=a").get_json()["job"], job)
        self.assertEqual(self.client.post("/delete_job", json={"code": "a"}).status_code, 200)
        self.assertEqual(self.client.get("/list_jobs").get_json()["current"], "")

    def test_invalid_codes_cannot_change_jobs(self):
        for code in ("a", "None", "True", "123"):
            (self.jobs / (code + ".json")).write_text(json.dumps({"code": code}), encoding="utf-8")
        pointer = self.jobs / "current.json"
        pointer.write_text('{"code":"a"}', encoding="utf-8")
        before = {p.name: p.read_bytes() for p in self.jobs.iterdir()}
        for body in ({}, [], {"code": None}, {"code": True}, {"code": 123}, {"code": "  "}):
            for url in ("/save_job", "/set_current_job", "/delete_job"):
                with self.subTest(body=body, url=url):
                    self.assertEqual(self.client.post(url, json=body).status_code, 400)
                    self.assertEqual({p.name: p.read_bytes() for p in self.jobs.iterdir()}, before)
        pointer.write_text('{"code":null}', encoding="utf-8")
        self.assertEqual(self.client.get("/list_jobs").get_json()["current"], "")
        self.assertEqual(self.client.post("/set_current_job", json={"code": "None"}).status_code, 200)
        self.assertEqual(self.client.get("/list_jobs").get_json()["current"], "None")

    def test_conditional_create_and_overwrite(self):
        self.assertEqual(self.save("首次", True).status_code, 200)
        reply = self.save("冲突", True)
        self.assertEqual((reply.status_code, reply.get_json()["status"]), (412, "exists"))
        path = self.jobs / "a.json"
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["name"], "首次")
        self.assertEqual(self.save("覆盖").status_code, 200)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["name"], "覆盖")

    def test_created_during_compile(self):
        path = self.jobs / "a.json"

        def compile_job(data):
            path.write_text('{"name":"先写入"}', encoding="utf-8")
            return data

        with patch.object(self.server, "_compile_jobset", compile_job):
            self.assertEqual(self.save("稍后写入", True).status_code, 412)
        self.assertEqual(path.read_text(encoding="utf-8"), '{"name":"先写入"}')
        self.assertEqual(list(self.jobs.iterdir()), [path])

    def test_delayed_set_current_after_delete(self):
        self.assertEqual(self.save("即将删除").status_code, 200)
        self.assertEqual(self.client.post("/delete_job", json={"code": "a"}).status_code, 200)
        self.assertEqual(self.client.post("/set_current_job", json={"code": "a"}).status_code, 404)
        self.assertEqual(self.client.get("/list_jobs").get_json()["current"], "")

    def test_failed_write_preserves_both_files(self):
        self.assertEqual(self.save("原作业").status_code, 200)
        self.assertEqual(self.client.post("/set_current_job", json={"code": "a"}).status_code, 200)
        before = {p.name: p.read_bytes() for p in self.jobs.iterdir()}
        with patch.object(self.server, "_compile_jobset", lambda data: {"bad": object()}):
            self.assertEqual(self.save("序列化失败").status_code, 500)
        with patch.object(self.server.os, "replace", side_effect=OSError("模拟替换失败")):
            self.assertEqual(self.save("写入失败").status_code, 500)
            self.assertEqual(self.client.post("/set_current_job", json={"code": ""}).status_code, 500)
            self.assertEqual(self.client.post("/delete_job", json={"code": "a"}).status_code, 500)
        self.assertEqual({p.name: p.read_bytes() for p in self.jobs.iterdir()}, before)
        with patch.object(self.server.os, "remove", side_effect=PermissionError("模拟删除失败")):
            self.assertEqual(self.client.post("/delete_job", json={"code": "a"}).status_code, 500)
        self.assertEqual({p.name: p.read_bytes() for p in self.jobs.iterdir()}, before)
        self.assertEqual(self.client.post("/delete_job", json={"code": "a"}).status_code, 200)
        self.assertEqual(self.client.get("/list_jobs").get_json()["current"], "")


class Desktop(StorageCases, unittest.TestCase):
    server = pvz


class Android(StorageCases, unittest.TestCase):
    server = pvz_android


if __name__ == "__main__":
    unittest.main()

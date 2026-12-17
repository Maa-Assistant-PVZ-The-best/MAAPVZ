"""Prove that every stock PI option survives iOS packaging."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from ios.tools.interface_parity import audit, disk_project, feature_links
from ios.tools.package_mxu import package

ROOT = Path(__file__).resolve().parents[2]
FRAGMENT = "resource/task/endless_ref/endless_ref.json"


def stock_mxu_bootstrap(output):
    # tools/install.py sets this before the iOS attachment step.
    p = output / "interface.json"
    root = disk_project(output)["interface.json"]
    root["agent"]["child_exec"] = "./python/python.exe"
    root["agent"].pop("debug_session", None)
    p.write_text(json.dumps(root, ensure_ascii=False), encoding="utf8")


class ProjectInterfaceParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.official = disk_project(ROOT / "assets")
        cls.scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.scratch.cleanup)
        cls.output = Path(cls.scratch.name) / "mxu"
        for rel in cls.official:
            dst = cls.output / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / "assets" / rel, dst)
        stock_mxu_bootstrap(cls.output)
        package(cls.output)
        cls.ios = disk_project(cls.output)

    def test_original_task_options_and_editor_are_preserved_in_actual_build(self):
        self.assertEqual(audit(self.official, self.ios), [])
        fragment = self.ios[FRAGMENT]
        self.assertEqual(fragment, self.official[FRAGMENT])
        mode = fragment["option"]["作业集模式"]
        self.assertEqual(mode["default_case"], "编辑作业集")
        self.assertEqual([c["name"] for c in mode["cases"]],
                         ["编辑作业集", "使用远程作业集(别用)", "使用本地作业集"])
        expected = {"无尽挑战_前置检查_ref": {"next": ["无尽挑战_编辑作业集"]}}
        self.assertEqual(mode["cases"][0]["pipeline_override"], expected)
        self.assertGreater(len(feature_links(self.ios)), 125)

    def test_detect_same_task_count_but_missing_editor_case_and_wrong_default(self):
        bad = deepcopy(self.ios)
        modes = bad[FRAGMENT]["option"]["作业集模式"]
        modes["cases"].pop(0)
        modes["default_case"] = "使用本地作业集"
        keys = [path for path, *_ in audit(self.official, bad)]
        self.assertTrue(any(path.endswith("/cases/编辑作业集") for path in keys))
        self.assertTrue(any(path.endswith("/default_case") for path in keys))

    def test_detect_changed_nested_inputs_and_added_guard_dropdown(self):
        bad = deepcopy(self.ios)
        options = bad[FRAGMENT]["option"]
        options["无尽_起始关卡"]["inputs"][0]["default"] = 1
        options["iOS 本地作业集与 Guard"] = {"type": "select", "cases": []}
        paths = [path for path, *_ in audit(self.official, bad)]
        self.assertTrue(any("/无尽_起始关卡/inputs/起始关卡/default" in p for p in paths))
        self.assertTrue(any(p.endswith("/iOS 本地作业集与 Guard") for p in paths))

    def test_future_nested_option_is_inherited_without_iOS_mapping(self):
        base = deepcopy(self.official)
        fragment = base[FRAGMENT]
        future = "未来上游新增测试选项"
        fragment["option"]["作业集模式"]["cases"][-1]["option"].append(future)
        fragment["option"][future] = {"type":"switch","default_case":"No",
                                      "cases":[{"name":"No"},{"name":"Yes"}]}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            for rel, document in base.items():
                dst = out / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(json.dumps(document, ensure_ascii=False), encoding="utf8")
            stock_mxu_bootstrap(out)
            package(out)
            candidate = disk_project(out)
            self.assertEqual(audit(base, candidate), [])
            self.assertTrue(any(future in path for path in feature_links(candidate)))

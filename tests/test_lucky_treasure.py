"""用真实任务参数回放幸运宝藏长按期间的截图和 OCR。"""

# 模型：GPT-6，思考强度：未知
from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from maa.agent.agent_server import AgentServer
from maa.define import OCRResult, Rect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agent.jobset.check_graph import strip_comments

with patch.object(AgentServer, "custom_action", return_value=lambda cls: cls), \
        patch.object(AgentServer, "custom_recognition", return_value=lambda cls: cls):
    from agent import ocr_return_action as ocr


def frame(*words):
    boxes = [OCRResult(box=Rect(320 + 55 * i, 130, 50, 30), text=word, score=0.99)
             for i, word in enumerate(words)]
    return SimpleNamespace(hit=bool(boxes), best_result=boxes[0] if boxes else None,
                           filtered_results=boxes)


# 模型：GPT-6，思考强度：未知
class TreasureOCRTest(unittest.TestCase):
    def setUp(self):
        path = ROOT / "assets/resource/pipeline/lucky_treasure/custom_lucky_treasure.json"
        node = json.loads(strip_comments(path.read_text(encoding="utf-8")))["幸运宝藏_获取并显示文字"]
        self.params = node["custom_action_param"]
        self.argv = SimpleNamespace(custom_action_param=self.params)
        self.events = []
        self.controller = Mock()
        self.context = Mock(tasker=SimpleNamespace(controller=self.controller, stopping=False))
        self.action = ocr.ReturnOCR()
        self.enterContext(patch.object(ocr.time, "sleep"))
        self.enterContext(patch.dict(ocr._OCR_CACHE, clear=True))
        self.enterContext(patch.object(sys, "path", [str(ROOT / "agent/select_plant"), *sys.path]))
        ocr._reward_plants.cache_clear()
        self.addCleanup(ocr._reward_plants.cache_clear)
        for method, event in (("post_touch_down", "down"), ("post_touch_up", "up"),
                              ("post_screencap", "capture")):
            job = getattr(self.controller, method).return_value
            job.succeeded = True
            job.wait.side_effect = lambda event=event, job=job: self.events.append(event) or job

    def read(self, *frames):
        self.controller.post_screencap.return_value.get.side_effect = frames

        def recognize(name, image, pipeline_override):
            self.assertEqual(name, self.params["recognition_name"])
            self.assertEqual(tuple(pipeline_override[name]["roi"]), tuple(self.params["roi"]))
            self.events.append("ocr")
            return image

        self.context.run_recognition.side_effect = recognize
        with redirect_stderr(StringIO()) as output:
            result = self.action.run(self.context, self.argv)
        return result.success, output.getvalue()

    def test_delayed_tooltip_and_split_quantity(self):
        ok, log = self.read(frame("确定"), frame(), frame("钻石", "×50"))
        self.assertTrue(ok)
        self.assertIn("幸运宝藏-钻石×50", log)
        self.assertEqual(log.count("info:"), 1)
        self.assertEqual(self.events, ["down", "capture", "ocr", "capture", "ocr", "capture", "ocr", "up"])

    def test_consecutive_claims_read_new_frame(self):
        self.assertIn("金币", self.read(frame("金币"))[1])
        self.assertIn("红水晶", self.read(frame("红水晶"))[1])
        self.assertEqual(self.events, ["down", "capture", "ocr", "up"] * 2)
        self.assertFalse(ocr._OCR_CACHE)

    # 模型：GPT-6，思考强度：未知
    def test_known_plant_and_reversed_boxes(self):
        reward = frame("豌豆射手碎片", "×2")
        reward.filtered_results.reverse()
        self.assertIn("幸运宝藏-豌豆射手碎片×2", self.read(reward)[1])
        for text in ("私人文字碎片×2", "3金币×2", "<b>钻石</b>", "金币\n账号"):
            self.assertIsNone(ocr._reward_label(text))

    def test_never_join_overlapping_or_unrelated_text(self):
        for x, y in [(320, 130), (375, 174), (600, 130)]:
            detail = frame("金币", "50")
            detail.filtered_results[1].box = Rect(x, y, 50, 30)
            self.assertFalse(ocr._treasure_text(detail))

    def test_failed_frame_and_ocr_retry_during_same_press(self):
        ok, log = self.read(None, frame(), frame("获得了3个金币"))
        self.assertTrue(ok)
        self.assertIn("幸运宝藏-金币×3", log)
        self.assertEqual(self.events, ["down", "capture", "capture", "ocr", "capture", "ocr", "up"])

    def test_unknown_reward_never_echoes_screen_text(self):
        ok, log = self.read(*[frame("私人文字")] * 3)
        self.assertTrue(ok)
        self.assertNotIn("私人文字", log)
        self.assertIn("未能确认奖励内容", log)
        self.assertEqual(self.events.count("capture"), 3)
        self.assertEqual(self.events[-1], "up")

    def test_failed_capture_releases_touch(self):
        ok, _ = self.read(*[RuntimeError("capture failed")] * 3)
        self.assertFalse(ok)
        self.assertEqual(self.events[-1], "up")
        self.assertEqual(self.events.count("up"), 1)

    def test_failed_touch_does_not_announce_a_reward(self):
        self.controller.post_touch_down.return_value.succeeded = False
        self.assertEqual(self.read(frame("金币")), (False, ""))
        self.assertEqual(self.events, ["down", "up"])
        self.controller.post_touch_down.return_value.succeeded = True
        self.controller.post_touch_up.return_value.succeeded = False
        self.assertEqual(self.read(frame("金币")), (False, ""))

    def test_unexpected_recognition_error_still_releases(self):
        with patch.object(self.action, "_recognize", side_effect=RuntimeError("ocr")), \
                self.assertRaisesRegex(RuntimeError, "ocr"):
            self.read(frame("金币"))
        self.assertEqual(self.events, ["down", "capture", "up"])

    def test_stop_during_hold_releases_without_capture(self):
        ocr.time.sleep.side_effect = lambda _: setattr(self.context.tasker, "stopping", True)
        self.assertFalse(self.read(frame("金币"))[0])
        self.assertEqual(self.events, ["down", "up"])


if __name__ == "__main__":
    unittest.main()

"""用原生 Maa 调度和离线控制器检查无尽训练入口、正赛重复次数。"""

# 模型：GPT-6，思考强度：未知
import unittest

import jsonc
from ad_card_replay import ROOT, OfflinePipelineTest, VisibleWhen, CLICK, END, FAST


AUTO = "无尽挑战_自动计数"
TRAINING = "无尽挑战_无尽训练"
WORLD = "无尽挑战_选择世界_埃及"
PRACTICE = "无尽挑战_点击内部的开始训练"
CHALLENGE = "无尽挑战_点击内部的开始挑战"
FAILED = "无尽挑战_提示_返回地图"
RETRY = "无尽挑战_方案2_失败后继续"
COMPLETE = "无尽挑战_完成"
BACK = "无尽挑战_结束或循环_返回"
TITLE = "无尽挑战_确认已返回"
REPEAT = "无尽挑战_计数重复次数"
RESET = "无尽挑战_重置_开始挑战"
FINISH = "无尽挑战_结束"


class EndlessEntryReplay(OfflinePipelineTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        path = ROOT / "assets/resource/task/endless_ref/endless_ref.json"
        cls.options = jsonc.loads(path.read_text(encoding="utf-8"))["option"]

    def play(self, entry, changes, success=True):
        self.controller.clicks = 0
        return [n.name for n in self.trace(entry, changes, success=success)]

    def option(self, name, case):
        return next(c["pipeline_override"] for c in self.options[name]["cases"] if c["name"] == case)

    # 模型：GPT-6，思考强度：未知。正赛按钮一直可见，训练入口延迟出现或始终缺失。
    def training(self, visible, success, retry=False, resume=False):
        probe = VisibleWhen(visible)
        self.assertTrue(self.resource.register_custom_recognition("TrainingEntry", probe))
        self.addCleanup(self.resource.unregister_custom_recognition, "TrainingEntry")
        clicks_after_world = 3 if retry else 2
        play_button = VisibleWhen(lambda _: resume or self.controller.clicks >= clicks_after_world)
        self.assertTrue(self.resource.register_custom_recognition("StartTraining", play_button))
        self.addCleanup(self.resource.unregister_custom_recognition, "StartTraining")
        settings = self.option("无尽模式_重构", "训练模式")
        world = self.option("无尽挑战_选择世界", "埃及世界")
        path = self.play(FAILED if retry else AUTO, {
            **settings, **world,
            # 模型：GPT-6，思考强度：未知。模拟作业集 fail_after=continue 注入返回地图后的分支。
            FAILED: {**CLICK, "next": [RETRY]},
            RETRY: {**settings.get(RETRY, {}), **FAST},
            AUTO: {**settings[AUTO], **FAST, "recognition": "DirectHit"},
            TRAINING: {**settings[TRAINING], **CLICK, "recognition": "Custom", "custom_recognition": "TrainingEntry"},
            WORLD: {**world[WORLD], **CLICK},
            PRACTICE: {**CLICK, "recognition": "Custom", "custom_recognition": "StartTraining", "next": []},
            CHALLENGE: {**CLICK, "next": []},
        }, success)
        self.assertNotIn(CHALLENGE, path)
        if not resume:
            self.assertGreaterEqual(probe.calls, 2)
        return path

    def test_training_waits_then_selects_world(self):
        self.assertEqual(self.training(lambda n: n >= 2, True), [AUTO, TRAINING, WORLD, PRACTICE])
        self.assertEqual(self.controller.clicks, 3)

    def test_missing_training_never_clicks_challenge(self):
        self.training(lambda _: False, False)
        self.assertEqual(self.controller.clicks, 0)

    def test_training_retry_reopens_world_selection(self):
        path = self.training(lambda n: n >= 2, True, retry=True)
        self.assertEqual(path, [FAILED, RETRY, TRAINING, WORLD, PRACTICE])

    def test_training_retry_can_resume_directly(self):
        path = self.training(lambda _: False, True, retry=True, resume=True)
        self.assertEqual(path, [FAILED, RETRY, PRACTICE])

    def test_missing_training_on_retry_only_clicks_return(self):
        self.training(lambda _: False, False, retry=True)
        self.assertEqual(self.controller.clicks, 1)

    def test_regular_challenge_keeps_its_entry(self):
        path = self.play(AUTO, {
            AUTO: {**FAST, "action": "DoNothing", "recognition": "DirectHit"},
            TRAINING: {**CLICK, "next": []},
            CHALLENGE: {**CLICK, "next": []},
        })
        self.assertEqual(path, [AUTO, CHALLENGE])

    # 模型：GPT-6，思考强度：未知。仍须先识别标题确认已返回，才能判断是否重开。
    def test_repeat_requires_return_confirmation(self):
        path = self.play(BACK, {
            BACK: {**CLICK, "max_hit": 1}, TITLE: FAST, REPEAT: {**FAST, "max_hit": 1},
            RESET: END, FINISH: FAST,
        }, success=False)
        self.assertNotIn(REPEAT, path)
        self.assertNotIn(FINISH, path)

    # 模型：GPT-6，思考强度：未知。只在返回后模拟标题命中。此后画面全空，计数不能再依赖 OCR。
    def test_repeat_count_after_single_title_match(self):
        option = self.options["无尽挑战_打几轮"]["pipeline_override"]
        self.assertEqual(option[REPEAT]["max_hit"], "{重复次数}")
        for count in (0, 1, 2):
            with self.subTest(count=count):
                path = self.play(COMPLETE, {
                    COMPLETE: {**option[COMPLETE], **FAST, "recognition": "DirectHit"},
                    BACK: CLICK, TITLE: {**FAST, "recognition": "DirectHit"},
                    REPEAT: {**FAST, "max_hit": count},
                    # 只缩短重置和打完整轮的过程，保留计数、结束和返回路径。
                    RESET: {**CLICK, "next": [COMPLETE], "max_hit": 3},
                    FINISH: FAST,
                })
                self.assertEqual(path, [COMPLETE, BACK, TITLE, REPEAT, RESET] * count + [COMPLETE, BACK, TITLE, FINISH])


if __name__ == "__main__":
    unittest.main()

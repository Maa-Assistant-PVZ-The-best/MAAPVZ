"""Business outcomes for the existing multi-mode farming entry."""
import unittest

from ios.task_outcomes import TaskOutcome, evaluate_task_outcome


class TestFarmOutcome(unittest.TestCase):
    def run_outcome(self, nodes, *, hits=(), ok=True):
        return evaluate_task_outcome(
            "刷胜场/金币(beta)", "刷胜场_前置检查", framework_ok=ok,
            executed_nodes=nodes, reco_hits=hits)

    def test_completed_once_per_round_all_variants(self):
        for route, settle in (("埃及1", "胜利"), ("功夫13", "结算"), ("埃及8", "胜利")):
            with self.subTest(route=route):
                wins = [f"{route}_次数入口", f"{route}_{settle}", f"{route}_{settle}",
                        f"{route}_寻找关卡特征"] * 2
                outcome = self.run_outcome(wins + ["刷取次数完成", "定位_在主界面"])
                self.assertEqual(outcome["business_status"], TaskOutcome.PASS)
                self.assertEqual(outcome["evidence"][0], "rounds_completed=2")

    def test_reco_only_and_wrong_stage_do_not_count(self):
        for nodes in (["刷取次数完成", "定位_在主界面"],
                      ["埃及1_次数入口", "功夫13_结算", "埃及1_寻找关卡特征",
                       "刷取次数完成", "定位_在主界面"],
                      ["埃及1_次数入口", "埃及1_胜利", "刷取次数完成", "定位_在主界面"]):
            with self.subTest(nodes=nodes):
                outcome = self.run_outcome(nodes, hits=["埃及1_胜利"])
                self.assertNotEqual(outcome["business_status"], TaskOutcome.PASS)
                self.assertNotIn("rounds_completed=1", outcome["evidence"])

    def test_kungfu_failure_or_spend_never_earns_another_win(self):
        wins = ["功夫13_次数入口", "功夫13_结算", "功夫13_寻找关卡特征"]
        for event, status in (("iOS_功夫13_失败", TaskOutcome.FAILED),
                              ("iOS_功夫13_拦截消耗提示", TaskOutcome.BLOCKED)):
            with self.subTest(event=event):
                bad = self.run_outcome(wins + ["功夫13_次数入口", event])
                self.assertEqual(bad["business_status"], status)
                self.assertNotIn("rounds_completed=2", bad["evidence"])
                good = self.run_outcome(wins + ["刷取次数完成", "定位_在主界面"], hits=[event])
                self.assertEqual(good["business_status"], TaskOutcome.PASS)

    def test_infinite_and_unverified_return_are_not_success(self):
        wins = ["埃及8_次数入口", "埃及8_胜利", "埃及8_寻找关卡特征"]
        self.assertEqual(self.run_outcome(wins)["completion_rule"], "farm_rounds_observed")
        self.assertEqual(self.run_outcome(wins + ["刷取次数完成"])["completion_rule"],
                         "farm_home_unverified")
        self.assertEqual(self.run_outcome(wins + ["刷取次数完成", "定位_在主界面"], ok=False)
                         ["business_status"], TaskOutcome.FAILED)

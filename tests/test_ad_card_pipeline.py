"""在宿主模式运行免广告卡测试，避免和 AgentServer 共用动态库。"""

# 模型：GPT-6，思考强度：未知
from pathlib import Path
import subprocess
import sys
import unittest


class AdCardPipelineTest(unittest.TestCase):
    def test_offline_replay(self):
        # 其他用例导入 maa.agent 会切换整个进程的库。原生控制器必须在独立进程创建。
        replay = Path(__file__).resolve().with_name("ad_card_replay.py")
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(replay), "-v"],
            cwd=replay.parents[1], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace", timeout=90,
        )
        self.assertEqual(result.returncode, 0, result.stdout)


if __name__ == "__main__":
    unittest.main()

"""许愿池只检查已选中目标的最高阶徽章，未确认满阶时保留目标。"""

import json
import re
from functools import cache
from pathlib import Path

from maa.agent.agent_server import AgentServer
from maa.context import Context
from maa.custom_recognition import CustomRecognition
from maa.define import OrRecognitionResult
from maa.pipeline import JRecognitionType, JTemplateMatch

# 模型：gpt-6.3-astra，思考强度：ultra
from agent import task_diagnostics as diag


_RANK_FILE = Path(__file__).resolve().parent / "assets" / "resource" / "fragment_max_rank.json"
_BADGES = {
    3: "fragment_challenge/碎片挑战_三阶.png",
    4: "fragment_challenge/碎片挑战_四阶.png",
    5: "fragment_challenge/碎片挑战_五阶.png",
}
_SKIP = "碎片挑战_跳过满阶_ref"


@cache
def _max_ranks() -> dict[str, int]:
    try:
        ranks = json.loads(_RANK_FILE.read_text(encoding="utf-8"))
        if not isinstance(ranks, dict):
            raise ValueError("最高阶数表应为植物名到阶数的映射")
        return ranks
    except (OSError, ValueError):
        # 模型：gpt-6.3-astra，思考强度：ultra
        diag.notice("FragmentRank", "无法读取阶数表，保留目标")
        return {}


@AgentServer.custom_recognition("FragmentRankFilter")
class FragmentRankFilter(CustomRecognition):
    # 模型：gpt-6.3-astra，思考强度：ultra
    @diag.track
    def analyze(self, context: Context, argv: CustomRecognition.AnalyzeArg):
        match = context.run_recognition("碎片挑战_匹配目标_ref", argv.image)
        if not match or not match.hit:
            return None

        # Or 在首个命中处停止。用检索节点名查表，避免从描述文本猜植物名。
        result = match.best_result
        if not isinstance(result, OrRecognitionResult):
            return match.box
        target = next((sub for sub in result.sub_results if sub.hit), None)
        if not target:
            return match.box
        plant = target.name.removeprefix("碎片挑战_检索").removesuffix("_ref")
        rank = _max_ranks().get(plant)
        icon = context.get_anchor("碎片挑战_当前碎片_ref")
        if not icon or not isinstance(rank, int) or rank not in _BADGES:
            return match.box

        # 同卡左下角碎片图标 [267,396,27,26] → 右上角阶标 [337,276,55,55]。
        badge = context.run_recognition_direct(
            JRecognitionType.TemplateMatch,
            JTemplateMatch(
                template=[_BADGES[rank]],
                roi=icon,
                roi_offset=(70, -120, 28, 29),
                threshold=[0.8],
            ),
            argv.image,
        )
        if not badge or not badge.hit:
            return match.box

        # 返回未命中，沿用原点击节点的下一张、翻页或退出分支。
        # 模型：gpt-6.3-astra，思考强度：ultra。只播报阶数表中已确认的植物名。
        diag.progress("碎片挑战", "跳过满阶植物")
        name = plant if re.fullmatch(r"[\u4e00-\u9fff]{1,12}", plant) else "当前植物"
        message = f'<font color="DarkOrange">碎片挑战-{name}已满阶，跳过</font>'
        # 模型：GPT-6，思考强度：未知
        context.run_action(_SKIP, pipeline_override={_SKIP: {"focus": {"Node.Action.Starting": message}}})
        return None

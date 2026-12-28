"""许愿池翻页与满阶过滤。未确认满阶时保留目标。"""

# 模型：GPT-6，思考强度：未知
import json
import re
import time
from functools import cache
from pathlib import Path

import numpy as np
from maa.agent.agent_server import AgentServer
from maa.context import Context
from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition
from maa.define import OrRecognitionResult
from maa.pipeline import JRecognitionType, JTemplateMatch, JWaitFreezes

# 模型：gpt-6.3-astra，思考强度：ultra
from agent import task_diagnostics as diag


_RANK_FILE = Path(__file__).resolve().parent / "assets" / "resource" / "fragment_max_rank.json"
_BADGES = {
    3: "fragment_challenge/碎片挑战_三阶.png",
    4: "fragment_challenge/碎片挑战_四阶.png",
    5: "fragment_challenge/碎片挑战_五阶.png",
}
_SKIP = "碎片挑战_跳过满阶_ref"


# 模型：GPT-6，思考强度：未知。两页都叫许愿池，只有卡面实际变化才进入第二页。
@AgentServer.custom_action("FragmentPageTurn")
class FragmentPageTurn(CustomAction):
    # 取原碎片模板搜索区内的卡面，排除下方描述、碎片数量及上方标题。
    row = (246, 285, 699, 105)
    # 模型：GPT-6，思考强度：未知。列表停下后植物仍有动画，改看随卡片移动的碎片条，避开选中对勾。
    progress_row = (246, 402, 699, 20)
    route = "碎片挑战_滑动结果_ref"

    def _snapshot(self, context, icon):
        x, y, w, h = self.row
        for _ in range(4):
            if context.tasker.stopping:
                break
            image = context.tasker.controller.post_screencap().wait().get()
            if image is not None and image.shape[0] >= y + h and image.shape[1] >= x + w:
                title = context.run_recognition("碎片挑战_识别第一页_ref", image)
                card = context.run_recognition(icon, image)
                if title and title.hit and card and card.hit:
                    return image[y:y+h:4, x:x+w, :3].astype(np.int16)
            time.sleep(0.2)
        return None

    @diag.track
    def run(self, context, argv):
        before = self._snapshot(context, "碎片挑战_碎片index0_ref")
        if before is None:
            return False
        for _ in range(2):
            if context.tasker.stopping:
                return False
            swipe = context.run_action("碎片挑战_滑动卡片_ref")
            if not swipe or not swipe.success:
                return False
            # 模型：GPT-6，思考强度：未知。碎片条只判断停稳，是否换页仍需核对卡面。
            if not context.wait_freezes(wait_freezes_param=JWaitFreezes(
                    time=450, target=self.progress_row, threshold=0.99, rate_limit=100, timeout=3000)):
                diag.record("碎片挑战", "许愿池翻页后碎片条未停稳")
                return False
            after = self._snapshot(context, "碎片挑战_第二页_碎片index0_ref")
            if after is None:
                return False
            # 卡片回弹可能略有错位。允许水平偏差 3 像素，避免把抖动当成换页。
            difference = min(np.abs(before[:, 4:-4:3] - after[:, 4+dx:-4+dx:3]).mean()
                             for dx in range(-3, 4))
            if difference >= 10:
                return context.set_anchor(self.route, "碎片挑战_识别第二页_ref")
        # 单页或已到末尾，明确提示未换页，沿原返回按钮核实已回到难度页。
        return context.set_anchor(self.route, "碎片挑战_卡面未改变_ref")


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
    # 模型：GPT-6，思考强度：未知。只在读描述已命中后执行，沿用这次的植物名，避免下一帧 OCR 漏识。
    @diag.track
    def analyze(self, context: Context, argv: CustomRecognition.AnalyzeArg):
        node = context.tasker.get_latest_node("碎片挑战_读描述_ref")
        read = node.recognition if node else None
        # 此节点只做分支判断，不点击返回的坐标。
        keep = read.box if read and read.box else (0, 0, 1, 1)
        result = read.best_result if read else None
        if not isinstance(result, OrRecognitionResult) or not result.sub_results:
            # 部分宿主可能没有保留子识别详情。缺证据时不能把已命中的目标当作满阶。
            return keep
        match = result.sub_results[0]

        # Or 在首个命中处停止。用检索节点名查表，避免从描述文本猜植物名。
        result = match.best_result
        if not isinstance(result, OrRecognitionResult):
            return keep
        target = next((sub for sub in result.sub_results if sub.hit), None)
        if not target:
            return keep
        plant = target.name.removeprefix("碎片挑战_检索").removesuffix("_ref")
        rank = _max_ranks().get(plant)
        icon = context.get_anchor("碎片挑战_当前碎片_ref")
        if not icon or not isinstance(rank, int) or rank not in _BADGES:
            return keep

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
            return keep

        # 模型：GPT-6，思考强度：未知。返回未命中后沿当前卡片的锚点继续查找。
        # 模型：gpt-6.3-astra，思考强度：ultra。只播报阶数表中已确认的植物名。
        diag.progress("碎片挑战", "跳过满阶植物")
        name = plant if re.fullmatch(r"[\u4e00-\u9fff]{1,12}", plant) else "当前植物"
        message = f'<font color="DarkOrange">碎片挑战-{name}已满阶，跳过</font>'
        # 模型：GPT-6，思考强度：未知
        context.run_action(_SKIP, pipeline_override={_SKIP: {"focus": {"Node.Action.Starting": message}}})
        return None

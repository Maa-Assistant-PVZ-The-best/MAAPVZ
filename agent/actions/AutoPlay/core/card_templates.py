# -*- coding: utf-8 -*-
"""保留原有的 AutoPlay 导入路径，识别算法由选卡模块统一维护。"""

# 模型：GPT-6，思考强度：未知
from agent.select_plant.plant_lib import bgr_to_gray, load_template_png
from agent.select_plant.plant_match import ncc_fft

__all__ = ["bgr_to_gray", "load_template_png", "ncc_fft"]

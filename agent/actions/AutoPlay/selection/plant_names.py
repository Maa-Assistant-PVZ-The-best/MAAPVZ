"""保留原有的 AutoPlay 植物名导入路径。"""
# 模型：GPT-6，思考强度：未知
from agent.select_plant.plant_names import (
    PLANT_OCR_RULES, PlantRuleKey, normalize_plant_name, plant_name_matches,
    plant_name_variants, register_plant_rule,
)

__all__ = [
    "PLANT_OCR_RULES", "PlantRuleKey", "normalize_plant_name", "plant_name_matches",
    "plant_name_variants", "register_plant_rule",
]

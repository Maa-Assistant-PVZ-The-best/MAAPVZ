"""植物名录与图像处理可独立导入。运行时由 agent.main 显式注册选卡动作。"""

# 模型：GPT-6，思考强度：未知。兼容旧宿主使用的顶层 import select_plant。
if __name__ == "select_plant":
    from agent.select_plant import custom_select_plant  # noqa: F401

"""局外神器强化页的图标，名称沿用作业集已有清单。"""
# 模型：GPT-6，思考强度：未知
import json

from .common import IMAGE_DIR, REPO_ROOT

_catalog = REPO_ROOT / "game_assist_tools" / "endless_setup" / "static" / "data" / "artifact.json"
OUTER_ARTIFACTS = {
    item["name"]: item["en"]
    for item in json.loads(_catalog.read_text(encoding="utf-8"))["artifacts"]
    if (IMAGE_DIR / "auto_play" / "artifact" / (item["en"] + ".png")).is_file()
}

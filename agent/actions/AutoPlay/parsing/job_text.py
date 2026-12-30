"""玩家可读的棋盘作业。文本只描述数据，导入仍由原作业校验器检查。"""

# 每行一个设置或动作，卡组用顿号分隔，落点按行、列填写。
import re

from ..core.common import AutoPlayError
from ..recall_series import RECALL_WORLD
from .job import PLAY_NAMES, PLAY_RULES, normalize_editor_job
from .text_steps import dump_steps, parse_step


_LEVEL = {"作业", "入口", "世界", "关卡", "难度", "玩法"}
# 兼容旧卡组和锁定槽数，新文本按锁卡与自选分别填写。
_BOARD = {"卡组", "锁定前", "锁卡", "自选", "多冷却", "自动拾取", "结算超时"}


def _card(text):
    match = re.fullmatch(r"([^<>=]+?)(?:(>=|<=|==|>|<|=)([1-5]))?", text.strip())
    if not match or not match[1].strip():
        raise AutoPlayError(f"卡牌写法有误「{text}」，例如 向日葵>=2")
    card = {"plant": match[1].strip()}
    if match[2]:
        card["tier"] = {"op": match[2], "value": int(match[3])}
    return card


def parse_text(text):
    if not isinstance(text, str) or len(text.encode("utf-8")) > 2 * 1024 * 1024:
        raise AutoPlayError("请使用 2 MB 以内的 UTF-8 作业文本")
    fields, steps = {}, []
    for number, line in enumerate(text.lstrip("\ufeff").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        words = line.split(None, 1)
        key = words[0]
        if key in _LEVEL or key in _BOARD:
            if len(words) != 2 or key in fields:
                raise AutoPlayError(f"第 {number} 行「{key}」缺少内容或重复设置")
            fields[key] = words[1]
        else:
            try:
                steps.extend(parse_step(line))
            except AutoPlayError as exc:
                raise AutoPlayError(f"第 {number} 行：{exc}") from exc

    def required(key):
        if key not in fields:
            raise AutoPlayError(f"作业文本缺少「{key}」")
        return fields[key]

    def integer(key):
        value = required(key)
        if not re.fullmatch(r"[0-9]{1,10}", value):
            raise AutoPlayError(f"「{key}」请填写整数")
        return int(value)

    def enabled(key):
        if required(key) not in ("开", "关"):
            raise AutoPlayError(f"「{key}」请填写开或关")
        return fields[key] == "开"

    def cards(key):
        return [_card(x) for x in re.split("[、，,]", required(key))]

    # 回忆和世界地图都使用相同的玩法、卡槽与战斗步骤。
    scene, gameplay = required("入口"), fields.get("玩法", "")
    if gameplay.replace(" ", "") == "锁卡+自选":
        gameplay = "部分锁卡"
    gameplay = PLAY_NAMES.get(gameplay, gameplay)
    if gameplay not in PLAY_RULES:
        raise AutoPlayError("请按关卡填写玩法，例如「玩法 正常关卡」。可选玩法有" + "、".join(PLAY_NAMES))
    world = required("世界")
    if scene != (RECALL_WORLD if world == RECALL_WORLD else "世界地图"):
        raise AutoPlayError("请检查入口与世界是否一致")
    level = {"world": world, "mode": required("难度"),
             "level": integer("关卡")}
    raw = {"name": required("作业"), "level": level}
    level["gameplay"] = gameplay
    # 卡组顺序与游戏一致，锁定槽位始终排在自选之前。
    if gameplay == "砸罐子":
        if {"卡组", "锁卡", "自选", "锁定前"}.intersection(fields):
            raise AutoPlayError("砸罐子无需填写卡牌")
        raw["cards"] = []
    elif "锁卡" in fields or "自选" in fields:
        if gameplay not in ("部分锁卡", "固定卡组"):
            raise AutoPlayError("只有部分锁卡或全锁卡可填写「锁卡」「自选」")
        if "卡组" in fields or "锁定前" in fields:
            raise AutoPlayError("「锁卡」「自选」不能与「卡组」「锁定前」混用")
        locked = cards("锁卡")
        if gameplay == "部分锁卡":
            level["locked_slots"] = len(locked)
            chosen = [] if fields.get("自选", "自动补齐") == "自动补齐" else cards("自选")
            raw["cards"] = locked + chosen
        else:
            if "自选" in fields:
                raise AutoPlayError("全锁卡只填写「锁卡」")
            raw["cards"] = locked
    else:
        raw["cards"] = cards("卡组")
        if "锁定前" in fields:
            if gameplay != "部分锁卡":
                raise AutoPlayError("只有部分锁卡可填写「锁定前」")
            level["locked_slots"] = integer("锁定前")
    battle = raw["battle"] = {"steps": steps}
    # 兼容旧版导出的开关，只校验写法，不再执行或导出。
    if "自动拾取" in fields:
        enabled("自动拾取")
    if "多冷却" in fields:
        battle["multi_cooldown"] = enabled("多冷却")
    if "结算超时" in fields:
        battle["timeout_ms"] = integer("结算超时")
    return raw


# 导出前回读校验，文本不能完整表达的高级设置留给 JSON。
def dump_text(raw):
    job = normalize_editor_job(raw)
    level = job["level"]
    scene = RECALL_WORLD if level["world"] == RECALL_WORLD else "世界地图"
    rows = ["作业 " + job["name"], "入口 " + scene, "世界 " + level["world"],
            "关卡 " + str(level["level"])]
    # 导出始终包含实际玩法和战斗步骤。
    gameplay = level["gameplay"]
    label = PLAY_RULES[gameplay]["name"]
    rows.extend(["难度 " + level["mode"], "玩法 " + label])
    battle = job["battle"]
    if job["card_script"] or battle["script"]:
        raise AutoPlayError("脚本作业请使用「导出 JSON」")
    if battle.get("replant"):
        raise AutoPlayError("带有循环补种的作业请使用「导出 JSON」")
    if level.get("goal"):
        raise AutoPlayError("文本不能保留关卡目标，请使用「导出 JSON」")
    if {"activate_plants", "feed_cells", "flank_guard", "rail_moves", "freeze_jesters"}.intersection(battle["recognize"]):
        raise AutoPlayError("文本不能保留传送带策略或自动喂豆设置，请使用「导出 JSON」")
    if job.get("farm"):
        raise AutoPlayError("文本不能保留刷取与拾取设置，请使用「导出 JSON」")
    if battle["multi_cooldown"]:
        rows.append("多冷却 开")
    rows.append(f"结算超时 {battle['timeout_ms']}")
    cards = []
    for card in job["cards"]:
        tier = card["tier"]
        cards.append(card["plant"] + (tier["op"] + str(tier["value"]) if tier["value"] else ""))
    if gameplay == "部分锁卡":
        locked = level["locked_slots"]
        rows.append("锁卡 " + "、".join(cards[:locked]))
        rows.append("自选 " + ("、".join(cards[locked:]) or "自动补齐"))
    elif gameplay == "固定卡组":
        rows.append("锁卡 " + "、".join(cards))
    elif gameplay != "砸罐子":
        rows.append("卡组 " + "、".join(cards))
    rows.extend(["", "# 坐标为行,列，时间单位为毫秒"])
    rows.extend(dump_steps(battle["steps"]))
    text = "\n".join(rows) + "\n"
    if normalize_editor_job(parse_text(text)) != job:
        raise AutoPlayError("作业包含文本格式无法完整保留的设置，请使用「导出 JSON」")
    return text

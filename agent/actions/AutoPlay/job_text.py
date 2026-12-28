"""玩家可读的棋盘作业。文本只描述数据，导入仍由原作业校验器检查。"""

# 模型：GPT-6，思考强度：未知。每行一个设置或动作，卡组用顿号分隔，落点按行、列填写。
import re

from .common import AutoPlayError
from .job import PLAY_NAMES, PLAY_RULES, normalize_editor_job
from .text_steps import dump_steps, parse_step


_LEVEL = {"作业", "入口", "世界", "关卡", "天数", "难度", "玩法"}
# 模型：GPT-6，思考强度：未知。兼容旧卡组和锁定槽数，新文本按锁卡与自选分别填写。
_BOARD = {"神器", "卡组", "锁定前", "锁卡", "自选", "多冷却", "自动拾取", "结算超时", "挑战目标"}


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

    scene, gameplay = required("入口"), required("玩法")
    # 模型：GPT-6，思考强度：未知。保留旧写法，导出使用与玩法下拉框一致的名字。
    if gameplay.replace(" ", "") == "锁卡+自选":
        gameplay = "部分锁卡"
    gameplay = PLAY_NAMES.get(gameplay, gameplay)
    if scene not in ("世界地图", "回忆之旅", "时空秘境"):
        raise AutoPlayError(f"未知入口「{scene}」")
    if "关卡" in fields and "天数" in fields:
        raise AutoPlayError("关卡和天数只需填写一项")
    level = {"world": fields.get("世界", scene), "mode": required("难度"),
             "level": integer("天数" if "天数" in fields else "关卡")}
    raw = {"name": required("作业"), "level": level}
    # 模型：GPT-6，思考强度：未知。区分定位、秘境开战、回忆勾选挑战和回忆不选挑战。
    if scene != "回忆之旅" and "挑战目标" in fields:
        raise AutoPlayError("只有回忆之旅可填写「挑战目标」")
    if scene != "世界地图":
        level["scene"] = scene
        if gameplay == "仅定位":
            if steps or _BOARD.intersection(fields):
                raise AutoPlayError("仅定位作业不能包含战斗设置或动作")
            return dict(raw, action="locate")
        if scene == "回忆之旅":
            # 模型：GPT-6，思考强度：未知。与编辑器新建作业一致，只在作者明确指定时全开。
            goals = fields.get("挑战目标", "不选")
            if goals not in ("全开", "不选"):
                raise AutoPlayError("「挑战目标」请填写全开或不选")
            raw["action"] = "memory_challenge" if goals == "全开" else "memory_battle"
        else:
            raw["action"] = "realm_battle"
    level["gameplay"] = gameplay
    # 模型：GPT-6，思考强度：未知。卡组顺序与游戏一致，锁定槽位始终排在自选之前。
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
    if fields.get("神器", "保持当前") != "保持当前":
        raw["artifact"] = fields["神器"]
    battle = raw["battle"] = {"steps": steps}
    # 模型：GPT-6，思考强度：未知。兼容旧版导出的开关，只校验写法，不再执行或导出。
    if "自动拾取" in fields:
        enabled("自动拾取")
    if "多冷却" in fields:
        battle["multi_cooldown"] = enabled("多冷却")
    if "结算超时" in fields:
        battle["timeout_ms"] = integer("结算超时")
    return raw


# 模型：GPT-6，思考强度：未知。导出前回读校验，文本不能完整表达的高级设置留给 JSON。
def dump_text(raw):
    job = normalize_editor_job(raw)
    level = job["level"]
    scene = level.get("scene", "世界地图")
    rows = ["作业 " + job["name"], "入口 " + scene]
    if level["world"] != scene:
        rows.append("世界 " + level["world"])
    rows.append(("关卡 " if scene == "世界地图" else "天数 ") + str(level["level"]))
    gameplay = level.get("gameplay", "仅定位")
    # 模型：GPT-6，思考强度：未知。玩家看到的「全锁卡」对应执行器的固定卡组。
    label = PLAY_RULES[gameplay]["name"] if gameplay in PLAY_RULES else gameplay
    rows.extend(["难度 " + level["mode"], "玩法 " + label])
    if job.get("action") != "locate":
        battle = job["battle"]
        if job["card_script"] or battle["script"]:
            raise AutoPlayError("脚本作业请使用「导出 JSON」")
        if scene == "回忆之旅":
            rows.append("挑战目标 " + ("全开" if job["action"] == "memory_challenge" else "不选"))
        rows.append("神器 " + (job["artifact"] or "保持当前"))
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

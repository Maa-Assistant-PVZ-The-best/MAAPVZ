# -*- coding: utf-8 -*-
"""AutoPlay 作业 JSON 解析 / 校验 / 默认值。

编辑器作业保存在 jobs/auto_play，调试时也可传入文件路径或内联对象。
示例见 agent/actions/AutoPlay/examples/egypt_1_simple.json。

结构（非官方 JSON Schema，字段含义见下）：

```jsonc
{
  "name": "神秘埃及-第1天-简单-常规",
  "level": {
    "world": "神秘埃及",     // 星系名
    "level": 1,              // 关卡号
    "mode": "简单",          // 简单 / 困难
    "gameplay": "常规"       // 常规 / 坚不可摧 / 部分锁卡 / 固定卡组（全锁卡） / 传送带 / 砸罐子
  },
  "cards": [                 // 顺序 = 选卡槽位顺序
    {"plant": "向日葵", "tier": {"op": ">=", "value": 1}},
    {"plant": "豌豆射手", "tier": {"op": ">=", "value": 3}}
  ],
  "battle": {
    "multi_cooldown": true,  // 常规和两种锁卡关：连续种植时，各种植物分别等冷却
    "timeout_ms": 180000,    // 打完一局的等待上限
    // 棋盘不写在这里：按 level.world / level.level 自动解析
    //   board/<世界>/<关卡>.json → board/default.json（见 resolve_board）
    // battle.board_path 仍可显式指定文件（调试用）
    "recognize": { ... },    // 见 DEFAULT_RECOGNIZE
    "steps": [
      {"op": "wait",   "ms": 3000},
      {"op": "restart"},  // 重开本局后从下一步继续，不消耗打关次数
      {"op": "wait",   "until": {"type": "sun", "op": ">=", "value": 100}},
      {"op": "deploy", "plant": "向日葵", "cell": [1, 1]},   // 多冷却时可加 try_next: true，每格只试一次
      {"op": "bean",   "cell": [1, 1]},
      {"op": "shovel", "cell": [1, 1]},
      {"op": "click",  "point": [1230, 190]},                // 屏幕坐标
      {"op": "swipe",  "points": [[200, 400], [900, 200], [1200, 500]],
                       "segment_ms": [300, 300], "hold_ms": [0, 100, 0]}
    ]
  }
}
```

wait.until 支持的 type：
  sun          —— 阳光数字 ≥/≤/== value（读左上角阳光，见 recognize.sun_roi）
  bean         —— 亮着的能量豆点 ≥/≤/== value（点阵见 recognize.bean_points）
  deploy_ready —— 某植物「阳光够 + 卡不冷却」，plant 必填
  image        —— 模板出现/消失（template 必填，absent=true 表示等它消失）
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path, PureWindowsPath
from typing import Any, Dict, List, Optional, Sequence, Tuple

# 模型：GPT-6，思考强度：未知
from .common import AutoPlayError, IMAGE_DIR, log, resolve_path

# 标准 1280x720 无尽/普通关棋盘（与 agent/assets/resource/coords.json 一致）
DEFAULT_ROWS = 5
DEFAULT_COLS = 9
# 2026-12-17 默认棋盘（用户用标定工具「统一网格」调过并保存为 default）：
# 格子 75x90，x0=465 y0=150（步长 92/110）。AutoPlay 生成格子的公式是
# x = x0 + dx*列 - w//2（与 tool 的 default_cells 一致）。
DEFAULT_CELL_W = 75
DEFAULT_CELL_H = 90
DEFAULT_COL_X0 = 465
DEFAULT_COL_STEP = 92
DEFAULT_ROW_Y0 = 150
DEFAULT_ROW_STEP = 110

# 棋盘数据目录：default.json 兜底；<世界>/<关卡>.json 覆盖
_BOARD_DIR = Path(__file__).resolve().parent / "board"
_WORLD_DIR = IMAGE_DIR / "AutoPlay" / "world"
_PLANT_DIR = IMAGE_DIR / "general" / "plants"

# 游戏内卡槽（选卡后 1..8 号槽，1280x720；中心 y 取自 coords.json）
DEFAULT_SLOT_CENTERS = [120, 196, 267, 338, 399, 482, 539, 613]

DEFAULT_RECOGNIZE: Dict[str, Any] = {
    # 阳光数字（左上角，数字在太阳图标右侧）
    # 模型：GPT-6，思考强度：未知。埃及 8 初始 2800，首位在 x=60，加号在 x=138。
    "sun_roi": [55, 8, 81, 50],
    # 卡槽区域（每个槽一块，用于读费用 / 判断冷却）。
    # ★ 宽 112：卡槽的太阳费用数字会伸到 x≈110，旧宽度 88 会把「100」裁成「10」。
    "card_slots": [[10, y - 44, 112, 88] for y in DEFAULT_SLOT_CENTERS],
    # 能量豆（叶子按钮）与铲子
    "bean_point": [480, 679],
    "shovel_point": [1222, 674],
    # 能量豆「点阵」：5 个圆点（实测坐标：x=525/548/572/596/619，y=680）。
    # ★ 绝对亮度阈值，以**非暂停状态**截图为准（2026-12-17 实测，1 豆）：
    #   亮点 ≈ 132.9，暗点 ≤ 77.4 → 阈值 105。暂停遮罩会把画面压暗，不能用暂停态标定。
    "bean_points": [[525, 680], [548, 680], [572, 680], [596, 680], [619, 680]],
    "bean_brightness": 105,
    # 卡牌冷却：卡槽 ROI 平均亮度的绝对值，< 该值即判冷却。
    # ★ 非暂停状态实测（槽3/8 冷却）：冷却 ≈ 67.9~69.7，就绪 ≈ 103.6~134.8。
    #   2026-12-18 实测 85 会在冷却收尾时过早触发（拖拽时卡还点不动），提到 95。
    "ready_brightness": 95,
    # 胜负判定（普通关：胜利「继续」；失败是「僵尸们吃掉了你的脑子!!!」）
    "win_roi": [500, 560, 300, 150],
    "win_text": "继续",
    "lose_roi": [350, 140, 620, 220],
    # ★ 用「僵尸们吃掉了」而不是「脑子」：复活弹窗里也有「要吃掉脑子了」，
    #   用「脑子」会把复活框误判成失败（2026-12-17 实测）。
    "lose_text": "僵尸们吃掉了",
    # 失败前会弹「购买小推车」复活框（20钻石 / 观看广告）—— 绝不点付费项，
    # 只点右上角 X 关掉；关掉后游戏继续，最终会出现失败画面。
    "revive_roi": [300, 140, 700, 140],
    "revive_text": "购买小推车",
    "revive_close_point": [830, 125],
    # 选卡界面
    "no_cards_roi": [0, 640, 150, 70],
    "start_battle_roi": [1070, 640, 190, 70],
    "card_list_roi": [130, 380, 630, 320],
    "tier_badge_point": [305, 190],
    "tier_popup_roi": [360, 250, 560, 140],
    "tier_confirm_point": [780, 458],
    # 世界 / 关卡
    "galaxy_roi": [1100, 600, 180, 120],
    "world_entry_roi": [500, 560, 300, 120],
    # 模型：GPT-6，思考强度：未知。实机标题上缘在 y=82，旧范围截断后会把「天」读成「大」。
    "level_panel_roi": [300, 65, 680, 535],
    # 世界识别：地图最左端的 [500,70,270,220] 与 AutoPlay/world/<世界>.png 模板匹配
    "world_roi": [500, 70, 270, 220],
    # 关卡定位：白色关卡号 OCR 的颜色蒙版（RGB 三通道都 >= 该值算白字）
    "level_ocr_roi": [0, 70, 1280, 600],
    "level_white_min": 190,
    # 关卡星标：在固定区域里模板匹配绿幕星星（method 5 / threshold 0.8）
    "star_roi": [0, 210, 1280, 390],
    "star_threshold": 0.8,
    # 地图左右滑动（前进=内容向左；回起点=内容向右）
    "map_swipe": [[1000, 400], [250, 400]],
    "map_swipe_back": [[300, 400], [1100, 400]],
    "map_max_scrolls": 20,
    # 「任意」植物：卡列表点击点（5 列 x 3 行）与详情标题 OCR 区域
    "card_grid": [[190, 430], [315, 430], [440, 430], [565, 430], [690, 430],
                  [190, 530], [315, 530], [440, 530], [565, 530], [690, 530],
                  [190, 630], [315, 630], [440, 630], [565, 630], [690, 630]],
    "detail_title_roi": [300, 100, 240, 55],
    # 详情面板正文/家族效果区：出现「未解锁」说明这张卡不可用（进槽会禁用开始战斗）
    "detail_locked_roi": [320, 140, 420, 200],
    # 模型：GPT-6，思考强度：未知。仅兼容直接传给调试入口且显式启用的旧配置。
    # 默认（collect_lanes 为空）：按棋盘从上到下扫 行数*2-1 遍
    # （格子中心行 + 相邻两行正中间），每遍都**从左到右**：从最左格左边再扩一格宽
    # 开始、到最右格右边界结束。collect_lanes 保留，作者可自行覆盖
    # （覆盖时也逐条扫、不并发）。
    "auto_collect": {"enabled": False, "interval_ms": 1500, "duration_ms": 150},
    "collect_lanes": [],
}

# 模型：GPT-6，思考强度：未知。玩法由作业指定，关卡号只用于定位。「全锁卡」兼容旧作业中的固定卡组。
# 菜单、文本和运行端共用玩法定义。cards 决定卡组来源，board 决定落点执行方式。
PLAY_RULES = {
    "常规": {"name": "正常关卡", "cards": "select", "board": "cooldown"},
    "坚不可摧": {"name": "坚不可摧", "cards": "select", "board": "formation"},
    "部分锁卡": {"name": "部分锁卡", "cards": "partial", "board": "cooldown"},
    "固定卡组": {"name": "全锁卡", "cards": "fixed", "board": "cooldown"},
    "传送带": {"name": "传送带", "cards": "belt", "board": "belt"},
    "砸罐子": {"name": "砸罐子", "cards": "none", "board": "tapcell"},
}
GAMEPLAYS = tuple(PLAY_RULES)
PLAY_NAMES = {rule["name"]: key for key, rule in PLAY_RULES.items()}
DIRECT_PLAY = tuple(key for key, rule in PLAY_RULES.items() if rule["cards"] not in ("select", "partial"))
EVENT_BATTLES = {"memory_challenge": "回忆之旅", "memory_battle": "回忆之旅", "realm_battle": "时空秘境"}
_ALLOWED_OPS = {"wait", "deploy", "bean", "shovel", "tapcell", "click", "swipe", "restart", "start", "generic"}
_ALLOWED_UNTIL = {"sun", "bean", "deploy_ready", "image"}
_ALLOWED_TIER_OPS = {">=", ">", "<=", "<", "=="}

# 模型：GPT-6，思考强度：未知。活动入口与局内玩法分开，仅登记已经见过的地图。
EVENT_MAPS = {
    "回忆之旅": {"回忆之旅": 8},
    # 模型：GPT-6，思考强度：未知。未核实总天数的地图只限制关号位数，运行时以地图为准。
    "时空秘境": {
        "童话森林·第一章": 7, "童话森林·第二章": 8, "Z公司": None,
        "地宫遗迹": None, "地宫镇魂": None, "圣诞派对": 10,
    },
}

# 模型：GPT-6，思考强度：未知。旧三目标作业仍按原挑战条件校验。
MEMORY_PLANT_LIMIT = 25
MEMORY_OBJECTIVES = ("不使用能量豆过关", "在10秒内击杀10个僵尸", f"不得拥有超过{MEMORY_PLANT_LIMIT}棵植物")


def _check_memory_job(raw, level):
    # 模型：GPT-6，思考强度：未知。仅指定三目标挑战的作业受限，其他回忆关按作者指定的玩法执行。
    battle = raw.get("battle")
    if not isinstance(battle, dict) or not isinstance(battle.get("steps"), list):
        raise AutoPlayError("三目标作业请在棋盘上编排种植步骤")
    if (raw.get("card_script") or raw.get("card_script_path")
            or set(battle) - {"steps", "multi_cooldown", "timeout_ms", "recognize"}):
        raise AutoPlayError("回忆之旅作业请使用棋盘编排")
    rec = battle.get("recognize", {})
    if not isinstance(rec, dict) or set(rec) - {"auto_collect"}:
        raise AutoPlayError("三目标作业不能覆盖识别区域")
    count = 0
    for step in battle["steps"]:
        if not isinstance(step, dict):
            raise AutoPlayError("三目标作业含有无效步骤")
        if step.get("op") == "deploy":
            count += 1
        elif step.get("op") in ("start", "tapcell"):
            continue
        elif step.get("op") == "wait" and ("until" not in step or
                isinstance(step["until"], dict) and step["until"].get("type") in ("deploy_ready", "sun")):
            continue
        elif step.get("op") == "generic" and step.get("action") in ("wave", "timed_wave", "speed", "bean"):
            continue
        else:
            raise AutoPlayError("三目标作业禁止喂豆，仅支持种植、等待、点波、加速和捡豆")
    if level.get("gameplay") != "砸罐子" and not 1 <= count <= MEMORY_PLANT_LIMIT:
        raise AutoPlayError(f"三目标作业需要 1 到 {MEMORY_PLANT_LIMIT} 个种植落点")


# 模型：GPT-6，思考强度：未知。仅定位和开战共用入口与天数检查。
def _event_level(level):
    scene, world = level.get("scene"), level.get("world")
    # 模型：GPT-6，思考强度：未知。地宫俗称只在秘境入口使用，保存时统一为游戏中的名称。
    if scene == "时空秘境" and isinstance(world, str):
        world = {"地宫1": "地宫遗迹", "地宫2": "地宫镇魂", "Z公司大收购": "Z公司"}.get(world, world)
    day, mode = level.get("level"), level.get("mode")
    if (not isinstance(scene, str) or scene not in EVENT_MAPS
            or not isinstance(world, str) or world not in EVENT_MAPS[scene]):
        raise AutoPlayError("暂不支持该活动地图，请选择已适配的活动和章节")
    limit = EVENT_MAPS[scene][world]
    if mode not in ("普通", "困难") or type(day) is not int or not 1 <= day <= (limit or 99):
        days = f"第 1 至 {limit} 天" if limit else "地图上的一位或两位数关号"
        raise AutoPlayError(f"请选择普通或困难，{world}请填{days}")
    return {"scene": scene, "world": world, "mode": mode, "level": day}


def _location_job(raw, level):
    """仅打开并核对详情页，不执行常规选卡和战斗。"""
    destination = _event_level(level)
    if raw.get("action") != "locate" or set(raw) - {"name", "level", "action"}:
        raise AutoPlayError("仅定位作业请勿附带战斗或选卡操作")
    return {"name": raw.get("name") or f"{destination['world']} 第{destination['level']}天",
            "action": "locate", "level": destination}


def _int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _rect(value: Any, where: str) -> Tuple[int, int, int, int]:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise AutoPlayError(f"{where} 应为 [x,y,w,h]，收到 {value!r}")
    return tuple(int(v) for v in value)  # type: ignore[return-value]


def _point(value: Any, where: str) -> Tuple[int, int]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise AutoPlayError(f"{where} 应为 [x,y]，收到 {value!r}")
    return int(value[0]), int(value[1])


# 模型：GPT-6，思考强度：未知。网页和设备共用同一个模板目录及预检，不依赖设备连接。
def _world_templates() -> Dict[str, str]:
    out: Dict[str, str] = {}
    if _WORLD_DIR.is_dir():
        for p in sorted(_WORLD_DIR.glob("*.png")):
            out[p.stem] = f"AutoPlay/world/{p.name}"
    return out


def _template_plant_name(stem: str) -> str:
    """从 `<卡片颜色>_<植物名>[_序号]` 文件名里取植物名（忽略颜色前缀）。"""
    _color, sep, rest = stem.partition("_")
    if not sep or not rest:
        return ""
    base, sep2, variant = rest.rpartition("_")
    if sep2 and base and variant.isdigit():
        return base
    return rest


@lru_cache(maxsize=1)
def _plant_template_index() -> Dict[str, Tuple[Path, ...]]:
    """植物名 -> 同卡模板列表（例如 `白_豌豆射手.png` 与 `白_豌豆射手_1.png`）。"""
    index: Dict[str, List[Path]] = {}
    if _PLANT_DIR.is_dir():
        for path in sorted(_PLANT_DIR.glob("*.png")):
            name = _template_plant_name(path.stem)
            if name:
                index.setdefault(name, []).append(path)
    # 模型：GPT-6，思考强度：未知。回忆之旅的两张卡没有整卡绿幕图，复用选卡器的小图。
    for name, rel in (("铜钱草鼓手", "purple_card/hydrocotyledrummer.png"),
                      ("喇叭花", "orange_card/morningglory.png")):
        ref = IMAGE_DIR / "general" / "plant" / "plant_ref_card" / rel
        if ref.is_file() and name not in index:
            index[name] = [ref]
    return {name: tuple(paths) for name, paths in index.items()}


def _plant_templates(plant: str) -> List[Path]:
    name = str(plant).strip()
    if not name:
        raise AutoPlayError("植物名为空，无法查找卡牌模板")
    templates = list(_plant_template_index().get(name, ()))
    if not templates:
        raise AutoPlayError(
            f"植物「{name}」没有卡牌模板（general/plants 下需有 "
            f"<颜色>_{name}.png 或 <颜色>_{name}_1.png）")
    return templates


def preflight_card_selection(job: Dict[str, Any], *,
                             slots: Optional[List[Dict[str, Any]]] = None) -> None:
    """普通作业在进关前校验，脚本在确定最终槽位后、正式选卡前校验。"""
    if job.get("card_script") and slots is None:
        return

    rec = job["battle"]["recognize"]
    total = len(rec.get("card_slots") or [])
    cards = slots if slots is not None else job.get("cards") or []
    if len(cards) > total:
        raise AutoPlayError(f"选卡预检失败：cards 数量 {len(cards)} 超过卡槽数 {total}")

    missing: List[str] = []
    seen: Dict[str, int] = {}
    for slot, spec in enumerate(cards, 1):
        plant = str(spec.get("plant") or "").strip()
        if not plant or plant == "任意":
            continue
        if plant in seen:
            raise AutoPlayError(f"选卡预检失败：槽位 {seen[plant]} 和 {slot} 重复指定了「{plant}」")
        seen[plant] = slot
        try:
            _plant_templates(plant)
        except AutoPlayError as e:
            missing.append(f"「{plant}」：{e}")
    if missing:
        raise AutoPlayError("选卡预检失败：\n" + "\n".join(missing))


def normalize_job(raw: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise AutoPlayError("作业 JSON 顶层必须是对象")

    level = raw.get("level") or {}
    # 模型：GPT-6，思考强度：未知
    if not isinstance(level, dict):
        raise AutoPlayError("level 必须是对象")
    # 模型：GPT-6，思考强度：未知。活动必须明确指定开战，避免旧定位作业因新增玩法而直接入场。
    action = raw.get("action")
    event = EVENT_BATTLES.get(action) if isinstance(action, str) else None
    if event:
        if level.get("scene") != event or not level.get("gameplay"):
            raise AutoPlayError("请检查活动入口并选择关卡玩法")
        level = {**level, **_event_level(level)}
        if action == "memory_challenge":
            _check_memory_job(raw, level)
    elif action == "locate" or level.get("scene", "世界地图") != "世界地图":
        return _location_job(raw, level)
    world = str(level.get("world") or "").strip()
    if not world:
        raise AutoPlayError("level.world 必填（如 神秘埃及）")
    lv = _int(level.get("level"), 0)
    if lv <= 0:
        raise AutoPlayError("level.level 必须是正整数")
    mode = str(level.get("mode") or "简单").strip()
    if not event and mode not in ("简单", "困难"):
        raise AutoPlayError(f"level.mode 只支持 简单/困难，收到 {mode!r}")
    gameplay = str(level.get("gameplay") or "常规").strip()
    gameplay = PLAY_NAMES.get(gameplay, gameplay)
    # 模型：GPT-6，思考强度：未知。难度和玩法分别保存。只在部分锁卡关填锁住的前 N 槽。
    if gameplay not in GAMEPLAYS:
        raise AutoPlayError(f"未知的关卡玩法：{gameplay}")
    rule = PLAY_RULES[gameplay]
    normalized_level = {"world": world, "level": lv, "mode": mode, "gameplay": gameplay}
    if event:
        normalized_level["scene"] = level["scene"]
    # 模型：GPT-6，思考强度：未知。锁定顺序由作者显式指定，缺失时不能把第一张自选卡当成锁卡。
    locked = level.get("locked_slots", 0)
    if rule["cards"] == "partial":
        if type(locked) is not int or not 1 <= locked <= 7:
            raise AutoPlayError("部分锁卡需手动锁定 1 至 7 张植物。请在卡槽点「锁定」，或在文本中填写「锁卡」")
        normalized_level["locked_slots"] = locked
    elif locked:
        raise AutoPlayError("只有部分锁卡关可填写锁定槽数")
    artifact = raw.get("artifact", "")
    if artifact != "":
        from .artifact_data import OUTER_ARTIFACTS
        if not isinstance(artifact, str) or artifact not in OUTER_ARTIFACTS:
            raise AutoPlayError("没有该神器的局外识别图，请重新选择开战前的神器")

    card_script_raw = raw.get("card_script")
    if card_script_raw is not None and not isinstance(card_script_raw, str):
        raise AutoPlayError("card_script 必须是字符串")
    card_script_path_raw = str(raw.get("card_script_path") or "").strip()
    has_card_script = bool((card_script_raw or "").strip()) or bool(card_script_path_raw)
    if has_card_script and (gameplay in DIRECT_PLAY or locked):
        raise AutoPlayError("传送带与锁卡关请直接填写卡片，不使用选卡脚本")
    cards_raw = raw.get("cards") or []
    vases = rule["board"] == "tapcell"
    if vases and cards_raw:
        raise AutoPlayError("砸罐子无需预选卡组，请在棋盘上标记砸罐顺序")
    if not isinstance(cards_raw, list) or (not cards_raw and not has_card_script and not vases):
        raise AutoPlayError("cards 必须是非空数组（或用 card_script 高级选卡）")
    cards: List[Dict[str, Any]] = []
    for i, c in enumerate(cards_raw):
        if not isinstance(c, dict) or not str(c.get("plant") or "").strip():
            raise AutoPlayError(f"cards[{i}] 缺少 plant")
        # 模型：GPT-6，思考强度：未知。错误的练度不能静默降为原阶或截断小数。
        tier = c.get("tier")
        if tier is None:
            tier = {}
        if not isinstance(tier, dict):
            raise AutoPlayError(f"第 {i + 1} 槽的阶数设置格式错误")
        op = str(tier.get("op") or ">=").strip()
        # 兼容中文写法
        op = {">=": ">=", "大于等于": ">=", "≥": ">=",
              ">": ">", "大于": ">",
              "<=": "<=", "小于等于": "<=", "≤": "<=",
              "<": "<", "小于": "<",
              "==": "==", "=": "==", "等于": "=="}.get(op, op)
        if op not in _ALLOWED_TIER_OPS:
            raise AutoPlayError(f"cards[{i}].tier.op 非法：{op!r}")
        val = tier.get("value")
        if val is not None and not re.fullmatch(r"[0-5]", str(val).strip()):
            raise AutoPlayError(f"第 {i + 1} 槽请填写 1 至 5 阶，0 表示保持原阶")
        val = 0 if val is None else int(val)
        cards.append({"plant": str(c["plant"]).strip(),
                      "tier": {"op": op, "value": val}})

    if len(cards) < locked:
        raise AutoPlayError("请按游戏的顺序填写锁定植物")
    for i, card in enumerate(cards):
        if gameplay in DIRECT_PLAY or i < locked:
            if card["plant"] == "任意" or card["tier"]["value"]:
                raise AutoPlayError(f"第 {i+1} 张由关卡提供，请填写植物名并保持原阶")

    battle = raw.get("battle") or {}
    if not isinstance(battle, dict):
        raise AutoPlayError("battle 必须是对象")

    rec = dict(DEFAULT_RECOGNIZE)
    rec.update(battle.get("recognize") or {})
    # 规范化所有 ROI / 点
    for key in ("sun_roi", "win_roi", "lose_roi", "no_cards_roi",
                "start_battle_roi", "card_list_roi", "tier_popup_roi",
                "galaxy_roi", "world_entry_roi", "level_panel_roi",
                "revive_roi", "world_roi", "level_ocr_roi", "detail_title_roi",
                "star_roi", "detail_locked_roi"):
        rec[key] = _rect(rec[key], f"recognize.{key}")
    rec["revive_close_point"] = _point(rec.get("revive_close_point") or [830, 125],
                                       "recognize.revive_close_point")
    rec["level_white_min"] = _int(rec.get("level_white_min"), 190)
    rec["star_threshold"] = float(rec.get("star_threshold") or 0.8)
    rec["map_swipe"] = [_point(p, "recognize.map_swipe[]") for p in rec.get("map_swipe") or []]
    rec["map_swipe_back"] = [_point(p, "recognize.map_swipe_back[]") for p in rec.get("map_swipe_back") or []]
    rec["map_max_scrolls"] = _int(rec.get("map_max_scrolls"), 20)
    rec["card_grid"] = [_point(p, "recognize.card_grid[]") for p in rec.get("card_grid") or []]
    # 模型：GPT-6，思考强度：未知。未设置、缺少开关或非布尔值均不触发额外滑动。
    ac = rec.get("auto_collect")
    if not isinstance(ac, dict):
        ac = {}
    rec["auto_collect"] = {
        "enabled": not vases and ac.get("enabled") is True,
        "interval_ms": max(0, _int(ac.get("interval_ms"), 1500)),
        "duration_ms": max(0, _int(ac.get("duration_ms"), 150)),
    }
    lanes = []
    for lane in rec.get("collect_lanes") or []:
        if isinstance(lane, (list, tuple)) and len(lane) == 2:
            lanes.append((_point(lane[0], "recognize.collect_lanes[]"),
                          _point(lane[1], "recognize.collect_lanes[]")))
    rec["collect_lanes"] = lanes
    rec["card_slots"] = [_rect(r, "recognize.card_slots[]") for r in rec.get("card_slots") or []]
    if len(rec["card_slots"]) < 8:
        rec["card_slots"] = list(DEFAULT_RECOGNIZE["card_slots"])
    for key in ("bean_point", "shovel_point", "tier_badge_point", "tier_confirm_point"):
        rec[key] = _point(rec[key], f"recognize.{key}")
    rec["bean_points"] = [_point(p, "recognize.bean_points[]")
                          for p in (rec.get("bean_points") or [])]
    rec["bean_brightness"] = float(rec.get("bean_brightness") or 105)
    # 模型：GPT-6，思考强度：未知。空值沿用实测的卡槽亮度阈值，避免冷却未完就开始拖卡。
    rec["ready_brightness"] = float(rec.get("ready_brightness") or DEFAULT_RECOGNIZE["ready_brightness"])

    # 高级脚本（C 风格）：battle.script 内联字符串，或 battle.script_path 文件（相对作业目录）
    script = battle.get("script")
    if script is not None and not isinstance(script, str):
        raise AutoPlayError("battle.script 必须是字符串")
    script = (script or "").strip()
    script_path = str(battle.get("script_path") or "").strip()
    if not script and script_path:
        sp = Path(script_path)
        if not sp.is_absolute():
            sp = Path(str(raw.get("_job_dir") or ".")) / sp
        try:
            script = sp.read_text(encoding="utf-8-sig")
        except Exception as e:
            raise AutoPlayError(f"读取脚本失败：{sp}（{e}）")
        log(f"读取脚本：{sp}")

    steps_raw = battle.get("steps") or []
    if vases and script:
        raise AutoPlayError("砸罐子请用棋盘编排")
    # 模型：GPT-6，思考强度：未知。保留旧作业的串行行为；传送带始终按来卡分支。
    multi = battle.get("multi_cooldown", False)
    if type(multi) is not bool:
        raise AutoPlayError("多冷却必须为开或关")
    if multi and (script or rule["board"] != "cooldown"):
        raise AutoPlayError("多冷却只适用于正常关卡、部分锁卡和全锁卡的棋盘作业")
    if script:
        if steps_raw:
            log("⚠️ battle 同时有 steps 和 script，按 script 执行（steps 忽略）")
        _validate_script(script)
        steps = []
    else:
        if not isinstance(steps_raw, list) or not steps_raw:
            raise AutoPlayError("battle.steps 必须是非空数组（或改用 battle.script 高级脚本）")
        steps = [_normalize_step(s, i) for i, s in enumerate(steps_raw)]
        # 模型：GPT-6，思考强度：未知。复用无尽点击格子动作，玩法之间不隐式转换落点。
        if vases and not any(s["op"] == "tapcell" for s in steps):
            raise AutoPlayError("请在棋盘上点选至少一个要砸的罐子")
        started = False
        for step in steps:
            if vases:
                if not (step["op"] in ("tapcell", "click", "swipe")
                        or step["op"] == "wait" and "until" not in step
                        or step["op"] == "generic" and step["action"] == "speed"):
                    raise AutoPlayError("砸罐子支持点格子、等待、加速、点击和滑动")
            elif step["op"] == "tapcell":
                raise AutoPlayError("请先选择「砸罐子」玩法")
            if step.get("try_next") and not multi:
                raise AutoPlayError("请在多冷却模式下设置「种不上就试下一格」")
            if step["op"] == "start":
                if rule["board"] != "formation" or started:
                    raise AutoPlayError("仅坚不可摧可以在每次布阵后开始一次战斗")
                started = True
            if step["op"] == "restart":
                started = False
            if rule["cards"] == "belt" and step.get("until", {}).get("type") == "sun":
                raise AutoPlayError("传送带无需阳光，请改用等植物到达")
            if step["op"] == "generic" and step["action"] == "form":
                if rule["cards"] == "belt" or (rule["cards"] == "fixed" and step["params"]["slot"] > len(cards)):
                    raise AutoPlayError("本关没有该固定卡槽，无法切换形态")

    # 高级选卡脚本（仅高级脚本作业可用）：card_script 内联 / card_script_path 文件
    card_script = (card_script_raw or "").strip() if isinstance(card_script_raw, str) else ""
    card_script_path = card_script_path_raw
    if card_script and not script:
        raise AutoPlayError("card_script 仅支持高级脚本作业（需要 battle.script）")
    if not card_script and card_script_path:
        if not script:
            raise AutoPlayError("card_script_path 仅支持高级脚本作业（需要 battle.script）")
        sp = Path(card_script_path)
        if not sp.is_absolute():
            sp = Path(str(raw.get("_job_dir") or ".")) / sp
        try:
            card_script = sp.read_text(encoding="utf-8-sig")
        except Exception as e:
            raise AutoPlayError(f"读取选卡脚本失败：{sp}（{e}）")
        log(f"读取选卡脚本：{sp}")
    if card_script:
        if not card_script.strip():
            card_script = ""
        else:
            _validate_script(card_script, label="选卡脚本")

    return {
        **({"action": action} if event else {}),
        "name": str(raw.get("name") or f"{world}-第{lv}关-{mode}-{gameplay}"),
        "level": normalized_level,
        "artifact": artifact,
        "cards": cards,
        "card_script": card_script,
        "card_script_path": card_script_path,
        "battle": {
            "multi_cooldown": multi,
            "board": str(battle.get("board") or "").strip(),
            "board_path": str(battle.get("board_path") or "").strip(),
            "timeout_ms": _int(battle.get("timeout_ms"), 240000),
            "recognize": rec,
            "steps": steps,
            "script": script,
            "script_path": script_path,
            "script_timeout_ms": _int(battle.get("script_timeout_ms"), 600000),
            "script_max_steps": _int(battle.get("script_max_steps"), 200000),
        },
    }


def _validate_script(script: str, label: str = "脚本") -> None:
    """只做语法检查；真正的执行在 battle.run_script_battle。"""
    try:
        from .script import ScriptError, parse
        parse(script)
    except ScriptError as e:
        raise AutoPlayError(f"{label}语法错误：{e}")
    except Exception as e:
        raise AutoPlayError(f"{label}解析异常：{e}")


def _normalize_step(step: Any, index: int) -> Dict[str, Any]:
    if not isinstance(step, dict):
        raise AutoPlayError(f"steps[{index}] 必须是对象")
    op = str(step.get("op") or "").strip()
    if op not in _ALLOWED_OPS:
        raise AutoPlayError(f"steps[{index}].op 非法：{op!r}（允许 {sorted(_ALLOWED_OPS)}）")
    out: Dict[str, Any] = {"op": op}

    # 模型：GPT-6，思考强度：未知。重开不带坐标或次数，不能让外部作业指定确认按钮。
    if op in ("restart", "start"):
        return out

    if op == "generic":
        from .operations import generic_command, generic_step
        action = generic_step(step)
        generic_command(action)
        return action

    if op == "wait":
        if "until" in step:
            until = step["until"]
            if not isinstance(until, dict) or until.get("type") not in _ALLOWED_UNTIL:
                raise AutoPlayError(f"steps[{index}].until.type 非法")
            u = dict(until)
            u["value"] = _int(u.get("value"), 0)
            u["op"] = str(u.get("op") or ">=")
            if u["op"] not in _ALLOWED_TIER_OPS:
                raise AutoPlayError(f"steps[{index}].until.op 非法：{u['op']!r}")
            if u["type"] == "deploy_ready" and not u.get("plant"):
                raise AutoPlayError(f"steps[{index}] deploy_ready 需要 plant")
            if u["type"] == "image" and not u.get("template"):
                raise AutoPlayError(f"steps[{index}] image 需要 template")
            out["until"] = u
            out["timeout_ms"] = _int(step.get("timeout_ms"), 300000)
            out["interval_ms"] = _int(step.get("interval_ms"), 250)
        else:
            out["ms"] = _int(step.get("ms"), 0)
        return out

    if op in ("deploy", "bean", "shovel", "tapcell"):
        if op == "deploy":
            plant = str(step.get("plant") or "").strip()
            if not plant:
                raise AutoPlayError(f"steps[{index}] deploy 需要 plant")
            out["plant"] = plant
            # 模型：GPT-6，思考强度：未知。试种动作只拖一次，避免在同一无效格上重试。
            if "try_next" in step:
                if type(step["try_next"]) is not bool:
                    raise AutoPlayError(f"步骤 {index + 1} 的「种不上就试下一格」必须为开或关")
                if step["try_next"]:
                    out["try_next"] = True
            # 模型：GPT-6，思考强度：未知。未指定时保留局内执行器原有的等待时长。
            if "ready_timeout_ms" in step:
                timeout = _int(step["ready_timeout_ms"], 0)
                if timeout <= 0:
                    raise AutoPlayError(f"步骤 {index + 1} 的部署等待上限必须为正数")
                out["ready_timeout_ms"] = timeout
        cell = step.get("cell")
        if not isinstance(cell, (list, tuple)) or len(cell) != 2:
            raise AutoPlayError(f"steps[{index}].cell 应为 [行, 列]")
        # 模型：GPT-6，思考强度：未知。不能把小数坐标截断到另一格。
        if any(isinstance(v, bool) or (isinstance(v, float) and not v.is_integer()) for v in cell):
            raise AutoPlayError(f"步骤 {index + 1} 的行、列必须是整数")
        r, c = int(cell[0]), int(cell[1])
        if not (1 <= r <= DEFAULT_ROWS and 1 <= c <= DEFAULT_COLS):
            raise AutoPlayError(f"steps[{index}].cell 越界：[{r},{c}]")
        out["cell"] = (r, c)
        out["ms"] = _int(step.get("ms"), 100)
        return out

    if op == "click":
        out["point"] = _point(step.get("point"), f"steps[{index}].point")
        out["ms"] = _int(step.get("ms"), 80)
        return out

    # swipe
    pts = step.get("points")
    if not isinstance(pts, list) or len(pts) < 2:
        raise AutoPlayError(f"steps[{index}].points 至少 2 个点")
    out["points"] = [_point(p, f"steps[{index}].points[]") for p in pts]
    seg = step.get("segment_ms", [step.get("ms", 300)])
    if not isinstance(seg, list):
        seg = [seg]
    out["segment_ms"] = [_int(v, 300) for v in seg]
    hold = step.get("hold_ms", [0] * len(pts))
    if not isinstance(hold, list):
        hold = [hold]
    out["hold_ms"] = [_int(v, 0) for v in hold]
    # 允许只给一个 segment/hold 值，后续按规则展开
    if len(out["segment_ms"]) == 1 and len(pts) > 2:
        out["segment_ms"] *= len(pts) - 1
    if len(out["hold_ms"]) == 1 and len(pts) > 1:
        out["hold_ms"] = out["hold_ms"] * len(pts)
    if len(out["segment_ms"]) != len(pts) - 1:
        raise AutoPlayError(f"steps[{index}].segment_ms 长度应为 {len(pts) - 1}")
    if len(out["hold_ms"]) != len(pts):
        raise AutoPlayError(f"steps[{index}].hold_ms 长度应为 {len(pts)}")
    return out


def load_job_file(path: str | Path, bases: Sequence[Path] = ()) -> Dict[str, Any]:
    p = resolve_path(str(path), bases)
    log(f"读取作业：{p}")
    with open(p, "r", encoding="utf-8-sig") as f:
        raw = json.load(f)
    if raw.get("action") != "locate":
        raw["_job_dir"] = str(p.parent)  # normalize 里解析 script_path 的相对路径用
    job = normalize_job(raw)
    # 把作业所在目录记下来，board 相对路径优先按它找
    job["_job_dir"] = str(p.parent)
    return job


def _parse_param(raw: Any) -> Dict[str, Any]:
    """custom_action_param 可能是 dict / JSON 字符串（含二次编码）。"""
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return {}
        try:
            v = json.loads(s)
        except Exception:
            return {}
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except Exception:
                return {}
        return v if isinstance(v, dict) else {}
    return {}


# 模型：GPT-6，思考强度：未知。目录和指针均不跟随文件链接，包括断链和循环链接。
def auto_play_dir(jobs_dir) -> Path:
    """普通关卡单独保存，不能通过目录链接或当前指针读到其他文件。"""
    directory = Path(jobs_dir).resolve() / "auto_play"
    current = directory / "current.json"
    if any(p.is_symlink() or p.resolve() != p for p in (directory, current)):
        raise AutoPlayError("普通关卡作业目录或当前作业指针不能使用链接")
    return directory


def auto_play_file(directory: Path, code: str) -> Path:
    from agent.jobset import engine

    if not engine.valid_job_code(code) or len(code) > 128 or PureWindowsPath(code).is_reserved():
        raise AutoPlayError("普通关卡作业代码无效")
    path = directory / f"{code}.json"
    # 模型：GPT-6，思考强度：未知。Windows 别名不能绕过作业链引用检查和删除清理。
    if path.is_symlink():
        raise AutoPlayError("普通关卡作业不能使用文件链接")
    actual = path.resolve()
    if actual != path or actual.stem != code:
        raise AutoPlayError("作业路径或代码大小写不符，请刷新作业列表")
    return path


def _check_image_template(template: Any) -> None:
    """等待图片仅可引用随包资源，禁止绝对路径、跨目录引用及外部链接。"""
    names = template if isinstance(template, list) else [template]
    root = IMAGE_DIR.resolve()
    for name in names:
        if not isinstance(name, str) or not name:
            raise AutoPlayError("等待图片需要填写模板名称")
        rel = PureWindowsPath(name)
        if (rel.anchor or ":" in name or ".." in rel.parts or rel.suffix.lower() != ".png"
                or any(part.endswith((" ", ".")) for part in rel.parts)):
            raise AutoPlayError("等待图片只能使用资源目录内的 PNG 模板")
        path = root.joinpath(*rel.parts)
        if path.resolve() != path or not path.is_file():
            raise AutoPlayError(f"等待图片模板不存在或不是本地资源：{name}")


# 模型：GPT-6，思考强度：未知。读取、保存和直接运行旧作业时都忽略旧版拾取设置，保留其他识别参数。
def editor_battle(battle: Dict[str, Any]) -> Dict[str, Any]:
    result = battle.copy()
    rec = result.pop("recognize", {})
    if not isinstance(rec, dict):
        raise AutoPlayError("识别参数 recognize 必须是对象")
    rec = {k: v for k, v in rec.items() if k not in ("auto_collect", "collect_lanes")}
    if rec:
        result["recognize"] = rec
    return result


def normalize_editor_job(raw: Dict[str, Any]) -> Dict[str, Any]:
    """网页导入、保存、运行共用。先排除外部文件，再检查作业，绝不执行脚本。"""
    if not isinstance(raw, dict) or not isinstance(raw.get("level"), dict):
        raise AutoPlayError("请填写关卡信息")
    # 模型：GPT-6，思考强度：未知
    if "name" in raw and not isinstance(raw["name"], str):
        raise AutoPlayError("作业名称必须是文本")
    # 模型：GPT-6，思考强度：未知。仅显式开战的活动作业可以附带卡组与步骤。
    event = isinstance(raw.get("action"), str) and raw["action"] in EVENT_BATTLES
    if not event and (raw.get("action") == "locate" or raw["level"].get("scene", "世界地图") != "世界地图"):
        return _location_job(raw, raw["level"])
    if "action" in raw and not event:
        raise AutoPlayError("无法识别该作业的执行方式，请检查 action")
    if not isinstance(raw.get("battle"), dict):
        raise AutoPlayError("请提供包含 battle 的普通关卡作业")
    if raw["battle"].get("steps") and raw["battle"].get("script"):
        raise AutoPlayError("战斗步骤和脚本只能选一种，请移除不需要的部分")
    raw = dict(raw, battle=editor_battle(raw["battle"]))
    # 关卡识别器只接受 1～200 的关卡号。
    level = raw["level"].get("level")
    if (isinstance(level, bool) or (isinstance(level, float) and not level.is_integer())
            or not 1 <= _int(level, 0) <= 200):
        raise AutoPlayError("关卡号必须是 1 至 200 之间的整数")
    path_keys = {"_job_dir", "script_path", "card_script_path", "board_path", "board"}
    if path_keys.intersection(raw) or path_keys.intersection(raw["battle"]):
        raise AutoPlayError("请使用内联脚本和内置棋盘，普通关卡编辑器不读取外部文件")
    try:
        job = normalize_job(raw)
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        raise AutoPlayError("作业字段格式有误，请检查卡牌、步骤及识别参数") from exc
    if not event and job["level"]["world"] not in _world_templates():
        raise AutoPlayError("请选择已配置识别模板的世界")
    battle = job["battle"]
    if len(battle["recognize"]["card_slots"]) != 8 or len(job["cards"]) > 8:
        raise AutoPlayError("普通关卡只有 8 个选卡槽位")
    for slot, card in enumerate(job["cards"], 1):
        tier = card["tier"]
        if (tier["op"], tier["value"]) in {(">", 5), ("<", 1)}:
            raise AutoPlayError(f"第 {slot} 槽没有符合条件的阶数，请在 1 至 5 阶中选择")
    preflight_card_selection(job)
    names = {c["plant"] for c in job["cards"] if c["plant"] != "任意"}
    board = resolve_board(job) if any("cell" in step for step in battle["steps"]) else {}
    for i, step in enumerate(battle["steps"], 1):
        until = step.get("until", {})
        if step["op"] == "deploy" or until.get("type") == "deploy_ready":
            plant = step.get("plant") or until.get("plant")
            if not isinstance(plant, str) or plant not in names:
                raise AutoPlayError(f"步骤 {i} 使用的「{plant}」未在卡组中指定")
        if "cell" in step and step["cell"] not in board:
            raise AutoPlayError(f"步骤 {i} 的目标格不在当前关卡棋盘内")
        points = [step["point"]] if "point" in step else step.get("points", [])
        if any(not (0 <= x < 1280 and 0 <= y < 720) for x, y in points):
            raise AutoPlayError(f"步骤 {i} 的坐标超出 1280×720 画面")
        durations = [step.get("ms", 0), step.get("timeout_ms", 0), step.get("interval_ms", 0),
                     *step.get("segment_ms", []), *step.get("hold_ms", [])]
        if any(ms < 0 for ms in durations):
            raise AutoPlayError(f"步骤 {i} 的时长不能为负数")
        if until.get("type") == "image":
            _check_image_template(until["template"])
    return job


# 模型：GPT-6，思考强度：未知。单关与作业链都只从本地作业目录读文件，复用编辑器的完整校验。
def _saved_auto_play_job(directory, code):
    try:
        raw = json.loads(auto_play_file(directory, code).read_text(encoding="utf-8-sig"))
    except FileNotFoundError as exc:
        raise AutoPlayError("找不到已保存的作业，请重新选择") from exc
    except (OSError, ValueError, RecursionError) as exc:
        raise AutoPlayError("无法读取作业文件，请在编辑器中重新保存") from exc
    return normalize_editor_job(raw)


# 模型：GPT-6，思考强度：未知。独立于当前单关和无尽的世界绑定，文件名包含点，不能当作作业代码。
def auto_play_chain_path(directory: Path) -> Path:
    path = directory / ".chain.json"
    if path.is_symlink() or path.resolve() != path:
        raise AutoPlayError("作业链不能使用文件链接")
    return path


def read_auto_play_chain(directory: Path) -> list:
    """只读取编排，保留已丢失作业的位置，供编辑器修复。"""
    try:
        rows = json.loads(auto_play_chain_path(directory).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError, RecursionError) as exc:
        raise AutoPlayError("作业链文件无法读取，请重新配置并保存") from exc
    _check_chain_rows(directory, rows)
    return rows


def _check_chain_rows(directory, rows):
    if not isinstance(rows, list):
        raise AutoPlayError("作业链应为按顺序排列的作业列表")
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict) or set(row) != {"code", "count"}:
            raise AutoPlayError(f"作业链第 {index} 项需要指定作业和次数")
        if type(row["count"]) is not int or not 1 <= row["count"] <= 99:
            raise AutoPlayError(f"作业链第 {index} 项的次数应为 1 至 99 之间的整数")
        try:
            auto_play_file(directory, row["code"])
        except AutoPlayError as exc:
            raise AutoPlayError(f"作业链第 {index} 项无效，{exc}") from exc


# 模型：GPT-6，思考强度：未知。同一作业可重复编排，整条链预检完再启动第一局。
def resolve_auto_play_chain(directory: Path, rows: list) -> List[Tuple[Dict[str, Any], int]]:
    _check_chain_rows(directory, rows)
    jobs = {}
    result = []
    for index, row in enumerate(rows, 1):
        code = row["code"]
        if code not in jobs:
            try:
                job = _saved_auto_play_job(directory, code)
                if job.get("action") == "locate":
                    raise AutoPlayError(f"「{job['name']}」仅定位，不能加入连续打关")
            except AutoPlayError as exc:
                raise AutoPlayError(f"请检查作业链第 {index} 项，{exc}") from exc
            jobs[code] = job
        result.append((jobs[code], row["count"]))
    return result


def load_auto_play_chain() -> List[Tuple[Dict[str, Any], int]]:
    from agent.jobset import engine

    with engine._JOB_WRITE_LOCK:
        directory = auto_play_dir(engine.DEFAULT_JOBS_DIR)
        rows = read_auto_play_chain(directory)
        if not rows:
            raise AutoPlayError("请先在自动打关编辑器中配置并保存作业链")
        return resolve_auto_play_chain(directory, rows)


def job_from_param(argv: Any) -> Dict[str, Any]:
    """正式入口读取编辑器的当前作业，调试入口仍支持路径或内联对象。"""
    param = _parse_param(getattr(argv, "custom_action_param", None))
    if param.get("current_auto_play") is True:
        from agent.jobset import engine

        directory = auto_play_dir(engine.DEFAULT_JOBS_DIR)
        code = engine.read_current_code(directory)
        if not code:
            raise AutoPlayError("请先在「自动打关 → 编辑作业」中保存一份作业，再运行当前作业。")
        return _saved_auto_play_job(directory, code)
    src = param.get("job_path") or param.get("job") or param.get("path")
    if isinstance(src, dict):
        raw = dict(src)
        if raw.get("action") != "locate":
            raw["_job_dir"] = str(Path.cwd())  # 内联作业：script_path 相对当前目录
        job = normalize_job(raw)
        job["_job_dir"] = str(Path.cwd())
        return job
    if isinstance(src, str) and src.strip():
        return load_job_file(src.strip())
    raise AutoPlayError(
        "custom_action_param 里没有作业：请写 {\"job\": \"<作业.json 路径>\"}")


# ---------------------------------------------------------------------------
# 棋盘
# ---------------------------------------------------------------------------
def _default_cells() -> Dict[Tuple[int, int], Tuple[int, int, int, int]]:
    cells: Dict[Tuple[int, int], Tuple[int, int, int, int]] = {}
    for r in range(1, DEFAULT_ROWS + 1):
        for c in range(1, DEFAULT_COLS + 1):
            cx = DEFAULT_COL_X0 + DEFAULT_COL_STEP * (c - 1)
            cy = DEFAULT_ROW_Y0 + DEFAULT_ROW_STEP * (r - 1)
            cells[(r, c)] = (cx - DEFAULT_CELL_W // 2, cy - DEFAULT_CELL_H // 2,
                             DEFAULT_CELL_W, DEFAULT_CELL_H)
    return cells

def _load_board_file(path: Path) -> Dict[Tuple[int, int], Tuple[int, int, int, int]]:
    with open(path, "r", encoding="utf-8-sig") as f:
        raw = json.load(f)
    if not isinstance(raw, dict):
        raise AutoPlayError(f"棋盘文件格式错误：{path}")
    rows = _int(raw.get("rows"), DEFAULT_ROWS)
    cols = _int(raw.get("cols"), DEFAULT_COLS)
    cells_raw = raw.get("cells")
    grid = raw.get("grid")
    cells: Dict[Tuple[int, int], Tuple[int, int, int, int]] = {}
    if cells_raw is None and isinstance(grid, dict):
        # 紧凑写法：中心点网格 + 格子尺寸（等价于逐个写 cells，便于手写/生成）
        gx = _int(grid.get("x0"), DEFAULT_COL_X0)
        gy = _int(grid.get("y0"), DEFAULT_ROW_Y0)
        gdx = _int(grid.get("dx"), DEFAULT_COL_STEP)
        gdy = _int(grid.get("dy"), DEFAULT_ROW_STEP)
        gw = _int(grid.get("w"), DEFAULT_CELL_W)
        gh = _int(grid.get("h"), DEFAULT_CELL_H)
        for r in range(1, rows + 1):
            for c in range(1, cols + 1):
                cx = gx + gdx * (c - 1)
                cy = gy + gdy * (r - 1)
                cells[(r, c)] = (cx - gw // 2, cy - gh // 2, gw, gh)
    elif isinstance(cells_raw, list):
        if len(cells_raw) != rows * cols:
            raise AutoPlayError(
                f"棋盘 {path.name}: cells 数量应为 {rows * cols}，收到 {len(cells_raw)}")
        for i, rect in enumerate(cells_raw):
            r, c = divmod(i, cols)
            cells[(r + 1, c + 1)] = _rect(rect, f"{path.name}.cells[{i}]")
    elif isinstance(cells_raw, dict):
        for key, rect in cells_raw.items():
            try:
                r, c = [int(v) for v in str(key).replace("-", "_").split("_")]
            except Exception:
                raise AutoPlayError(f"棋盘 {path.name}: 键 {key!r} 应形如 \"行_列\"")
            if not (1 <= r <= rows and 1 <= c <= cols):
                raise AutoPlayError(f"棋盘 {path.name}: 键 {key!r} 越界")
            cells[(r, c)] = _rect(rect, f"{path.name}.{key}")
    else:
        raise AutoPlayError(f"棋盘 {path.name} 缺少 cells 或 grid")
    log(f"棋盘：{path.name}（{rows}x{cols}，{len(cells)} 格）")
    return cells


def resolve_board(job: Dict[str, Any]) -> Dict[Tuple[int, int], Tuple[int, int, int, int]]:
    """按「世界/关卡覆盖 → default」解析棋盘。

    目录：agent/actions/AutoPlay/board/
      · <世界>/<关卡>.json   —— 该关专用（如 神秘埃及/2.json）
      · default.json         —— 所有没被覆盖的关卡共用
    规则（用户 2026-12-17）：有 <世界>/<关卡>.json 就用它；否则用 default.json。
    battle.board_path 仍可作为调试用的显式覆盖（优先于上面两条）。
    旧的 battle.board 字段已废弃，只打一行提示后忽略。
    """
    battle = job.get("battle") or {}
    job_dir = Path(job.get("_job_dir") or ".")
    explicit = battle.get("board_path")
    if explicit:
        p = resolve_path(str(explicit), [job_dir])
        return _load_board_file(p)

    if battle.get("board"):
        log(f"⚠️ battle.board（{battle.get('board')!r}）已废弃，按 世界/关卡 → default 解析")

    level = job.get("level") or {}
    world = str(level.get("world") or "").strip()
    lv = level.get("level")
    if world and lv:
        p = _BOARD_DIR / world / f"{_int(lv, 0)}.json"
        if p.is_file():
            log(f"棋盘：命中世界-关卡覆盖 {world}/{_int(lv, 0)}.json")
            return _load_board_file(p)

    p = _BOARD_DIR / "default.json"
    if p.is_file():
        log(f"棋盘：{world} 第{lv}关没有覆盖，使用 default.json")
        return _load_board_file(p)

    log("⚠️ 没有 board/default.json，使用 1280x720 内置默认格")
    return _default_cells()

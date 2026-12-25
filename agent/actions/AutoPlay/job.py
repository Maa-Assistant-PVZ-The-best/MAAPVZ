# -*- coding: utf-8 -*-
"""AutoPlay 作业 JSON 解析 / 校验 / 默认值。

作业 JSON **不进仓库**（用户用路径参数传入），这里只负责把它读成统一结构。
示例见 agent/assets/resource/AutoPlay/examples/egypt_1_simple.json。

结构（非官方 JSON Schema，字段含义见下）：

```jsonc
{
  "name": "神秘埃及-第1天-简单-常规",
  "level": {
    "world": "神秘埃及",     // 星系名
    "level": 1,              // 关卡号
    "mode": "简单",          // 简单 / 困难
    "gameplay": "常规"       // 目前只支持 常规
  },
  "cards": [                 // 顺序 = 选卡槽位顺序
    {"plant": "向日葵", "tier": {"op": ">=", "value": 1}},
    {"plant": "豌豆射手", "tier": {"op": ">=", "value": 3}}
  ],
  "battle": {
    "timeout_ms": 180000,    // 打完一局的等待上限
    // 棋盘不写在这里：按 level.world / level.level 自动解析
    //   board/<世界>/<关卡>.json → board/default.json（见 resolve_board）
    // battle.board_path 仍可显式指定文件（调试用）
    "recognize": { ... },    // 见 DEFAULT_RECOGNIZE
    "steps": [
      {"op": "wait",   "ms": 3000},
      {"op": "wait",   "until": {"type": "sun", "op": ">=", "value": 100}},
      {"op": "deploy", "plant": "向日葵", "cell": [1, 1]},   // cell = [行, 列]，1 起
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
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .common import (AGENT_DIR, AutoPlayError, RESOURCE_DIR, log,
                     read_number, resolve_path)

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

# 游戏内卡槽（选卡后 1..8 号槽，1280x720；中心 y 取自 coords.json）
DEFAULT_SLOT_CENTERS = [120, 196, 267, 338, 399, 482, 539, 613]

DEFAULT_RECOGNIZE: Dict[str, Any] = {
    # 阳光数字（左上角，数字在太阳图标右侧）
    "sun_roi": [70, 8, 130, 50],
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
    "level_panel_roi": [400, 100, 520, 500],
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
    # 局内自动拾取（阳光/金币/能量豆）。
    # 默认（collect_lanes 为空）：按棋盘从上到下扫 行数*2-1 遍
    # （格子中心行 + 相邻两行正中间），每遍都**从左到右**：从最左格左边再扩一格宽
    # 开始、到最右格右边界结束。collect_lanes 保留，作者可自行覆盖
    # （覆盖时也逐条扫、不并发）。
    "auto_collect": {"enabled": True, "interval_ms": 1500, "duration_ms": 150},
    "collect_lanes": [],
}

_ALLOWED_OPS = {"wait", "deploy", "bean", "shovel", "click", "swipe"}
_ALLOWED_UNTIL = {"sun", "bean", "deploy_ready", "image"}
_ALLOWED_TIER_OPS = {">=", ">", "<=", "<", "=="}


def _int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _rect(value: Any, where: str) -> Tuple[int, int, int, int]:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise AutoPlayError(f"{where} 应为 [x,y,w,h]，收到 {value!r}")
    return tuple(int(v) for v in value)  # type: ignore[return-value]


def _point(value: Any, where: str) -> Tuple[int, int]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise AutoPlayError(f"{where} 应为 [x,y]，收到 {value!r}")
    return int(value[0]), int(value[1])


def normalize_job(raw: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise AutoPlayError("作业 JSON 顶层必须是对象")

    level = raw.get("level") or {}
    world = str(level.get("world") or "").strip()
    if not world:
        raise AutoPlayError("level.world 必填（如 神秘埃及）")
    lv = _int(level.get("level"), 0)
    if lv <= 0:
        raise AutoPlayError("level.level 必须是正整数")
    mode = str(level.get("mode") or "简单").strip()
    if mode not in ("简单", "困难"):
        raise AutoPlayError(f"level.mode 只支持 简单/困难，收到 {mode!r}")
    gameplay = str(level.get("gameplay") or "常规").strip()
    if gameplay != "常规":
        raise AutoPlayError(f"level.gameplay 目前只支持 常规，收到 {gameplay!r}")

    card_script_raw = raw.get("card_script")
    if card_script_raw is not None and not isinstance(card_script_raw, str):
        raise AutoPlayError("card_script 必须是字符串")
    card_script_path_raw = str(raw.get("card_script_path") or "").strip()
    has_card_script = bool((card_script_raw or "").strip()) or bool(card_script_path_raw)
    cards_raw = raw.get("cards") or []
    if not isinstance(cards_raw, list) or (not cards_raw and not has_card_script):
        raise AutoPlayError("cards 必须是非空数组（或用 card_script 高级选卡）")
    cards: List[Dict[str, Any]] = []
    for i, c in enumerate(cards_raw):
        if not isinstance(c, dict) or not str(c.get("plant") or "").strip():
            raise AutoPlayError(f"cards[{i}] 缺少 plant")
        tier = c.get("tier") or {}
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
        val = 0 if val is None else _int(val, 0)
        if not (0 <= val <= 5):
            raise AutoPlayError(f"cards[{i}].tier.value 应在 0..5，收到 {val}")
        cards.append({"plant": str(c["plant"]).strip(),
                      "tier": {"op": op, "value": val}})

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
    ac = rec.get("auto_collect")
    if not isinstance(ac, dict):
        ac = {"enabled": True, "interval_ms": 1500, "duration_ms": 150}
    rec["auto_collect"] = {
        "enabled": bool(ac.get("enabled", True)),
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
    rec["ready_brightness"] = float(rec.get("ready_brightness") or 85)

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
    if script:
        if steps_raw:
            log("⚠️ battle 同时有 steps 和 script，按 script 执行（steps 忽略）")
        _validate_script(script)
        steps = []
    else:
        if not isinstance(steps_raw, list) or not steps_raw:
            raise AutoPlayError("battle.steps 必须是非空数组（或改用 battle.script 高级脚本）")
        steps = [_normalize_step(s, i) for i, s in enumerate(steps_raw)]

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
        "name": str(raw.get("name") or f"{world}-第{lv}关-{mode}-{gameplay}"),
        "level": {"world": world, "level": lv, "mode": mode, "gameplay": gameplay},
        "cards": cards,
        "card_script": card_script,
        "card_script_path": card_script_path,
        "battle": {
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

    if op in ("deploy", "bean", "shovel"):
        if op == "deploy":
            plant = str(step.get("plant") or "").strip()
            if not plant:
                raise AutoPlayError(f"steps[{index}] deploy 需要 plant")
            out["plant"] = plant
        cell = step.get("cell")
        if not isinstance(cell, (list, tuple)) or len(cell) != 2:
            raise AutoPlayError(f"steps[{index}].cell 应为 [行, 列]")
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
    raw["_job_dir"] = str(p.parent)      # normalize 里解析 script_path 的相对路径用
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


def job_from_param(argv: Any) -> Dict[str, Any]:
    """从 custom action 参数里取作业：支持 job / job_path / path 三种键，值可以是路径或内联对象。"""
    param = _parse_param(getattr(argv, "custom_action_param", None))
    src = param.get("job_path") or param.get("job") or param.get("path")
    if isinstance(src, dict):
        raw = dict(src)
        raw["_job_dir"] = str(Path.cwd())      # 内联作业：script_path 相对当前目录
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

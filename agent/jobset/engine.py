# -*- coding: utf-8 -*-
"""作业集载入与选表（纯数据层，不做任何设备操作）。

作业集 JSON 结构（由 game_assist_tools/endless_setup 网页端导出）：

    {
      "code": "pvz_20260926_015808",
      "name": "心塔",
      "version": "1.0",
      "max_level": 149,
      "world": "冰河世界",           # 主适配世界（2026-10-13 新增，旧作业集无此字段）
      "sub_worlds": ["海盗港湾"],    # 副适配世界（可多选；运行时校验只告警不拦停）
      "plant_notes": {               # 植物备注（阶数/挂件标注，仅展示，运行时不消费）
        "冰西瓜": {"tier": 5, "pendant": "闪耀雪花挂坠"}
      },
      # 作业集标签（2026-10-26 新增，旧作业集无此字段）：打法适配条件，纯标注
      #   分组只活在网页端（打法开关/账号档位/条件与风险/失败建议）
      "tags": ["开僵尸场外加速", "氪佬", "需要月卡"],
      "tables": [
        {
          "from_level": 1,
          "to_level": 50,              # null = 不设上限（一直用到下一张表）
          "lineup": {"plants": [...], "deck": null},
          "slots": {"1": "仙人掌", ...},
          "non_boss": {"plant": [...], "feed": [...], "shovel": [...],
                       "wave": bool, "loop": bool, "once": bool, "sequence": [...]},
          "boss":      {"plant": [...], "feed": [...], "shovel": [...],
                        "wave": bool, "sequence": [...]}
        },
        ...
      ]
    }

新版按 levels 和表序选取第一张覆盖当前关的表，旧版按 from_level 升序切片。
重开换表的目标通常不参与按关选表，全部互相引用时保留全表兜底。
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

# ★ 预留接口（2026-11-01）：字段的**归一化口径**全部收在 reserved.py，
#   engine 只负责「读出来挂到对象上」——这样网页端/agent 两边只有一处权威。
try:                                    # 包内导入（正常路径）
    from . import reserved as _reserved
except ImportError:                     # 直接 python agent/jobset/engine.py
    import reserved as _reserved        # type: ignore[no-redef]

# ---------------------------------------------------------------------------
# 路径
# ---------------------------------------------------------------------------

# <仓库根>/agent/jobset/engine.py  ->  <仓库根>
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _pick_resource_dir() -> Path:
    """定位资源根目录（pipeline / 图片 / 模型等；作业集**不**在这里面）。

    两种布局并存，运行时自动判断：
      - 发行包：<根>/resource/ 存在（MaaFramework 的正式资源目录，
                install.py 把 assets/resource 的内容摊平拷到这里）
      - 开发仓库：没有 <根>/resource/，资源在 <根>/assets/resource/
    """
    packaged = _REPO_ROOT / "resource"
    if packaged.is_dir():
        return packaged
    return _REPO_ROOT / "assets" / "resource"


_RESOURCE_DIR = _pick_resource_dir()

# 公开别名（runtime 等需要定位 pipeline/图片等资源文件时用）
RESOURCE_DIR = _RESOURCE_DIR


def _is_android() -> bool:
    """是否跑在安卓端（与 agent/my_action.py 的 _IS_ANDROID 同一口径）。

    安卓上 <根> 是 MaaFwApp 的 pi 解包树，作业集必须放到它外面 —— 见 jobs_dir_for。
    """
    return (
        os.environ.get("MAA_JOB_EDITOR_ANDROID") == "1"
        or "ANDROID_ROOT" in os.environ
        or "ANDROID_DATA" in os.environ
        or (sys.platform.startswith("linux") and Path("/system/build.prop").is_file())
    )


def jobs_dir_for(root: Path, android: bool = False) -> Path:
    """作业集目录（用户数据）—— ★ 必须落在「更新不会整棵替换」的位置。

    三种布局，判据与 _pick_resource_dir 同源：

      - 安卓（root = pi 解包树）：root/../jobs
        MaaFwApp 升级只整体替换包里带的根级条目（resource/、agent/、
        game_assist_tools/ …），设置里的「重新解压资源」更会把整棵 pi 删了重解。
        只有与 pi 同级才活得下来（见 Android/MaaFwApp/INTEGRATION.md 的
        「更新只整体替换新包根目录下有的条目，其余不动」）。
      - 桌面发行包（root/resource/ 存在）：root/jobs
        包里没有 jobs/ 这一项 -> 差分更新只覆盖/删除包内文件，不会动它。
      - 开发仓库：root/assets/resource/jobs（.gitignore 已排除，夹具也放这儿）

    ★ 2026-10-30 之前作业集在 <根>/resource/jobs，那是包根级条目 ——
      安卓端每次升级都会被清空（用户作业集全丢），才挪到现在的位置。
    """
    if android:
        return root.parent / "jobs"
    if (root / "resource").is_dir():
        return root / "jobs"
    return root / "assets" / "resource" / "jobs"


DEFAULT_JOBS_DIR = jobs_dir_for(_REPO_ROOT, _is_android())

# 历史布局的作业集位置（老用户数据可能还躺在这儿，载入前搬到 DEFAULT_JOBS_DIR）。
# 顺序 = 新 -> 旧；逐个文件搬，目标已有同名文件时不覆盖（新位置优先）。
LEGACY_JOBS_DIRS = [
    _REPO_ROOT / "resource" / "jobs",             # 2026-09-30 ~ 2026-10-30：误放进资源目录
    _REPO_ROOT / "assets" / "resource" / "jobs",  # 更早：包根自建（开发仓库就是这一条）
]

CURRENT_FILE = "current.json"
_SLOT_KEYS = frozenset(str(i) for i in range(1, 9))


class JobSetError(Exception):
    """作业集载入/校验失败。"""


# 模型：gpt-6.3-astra，思考强度：ultra
OUTER_PICK_LIMIT = 80


class OuterPickLimitError(JobSetError):
    """不能截掉阵容必需的植物。提示只包含去重后的数量。"""

    def __init__(self, count: int):
        self.count = count
        super().__init__(
            f"普通关和首领关合计需要 {count} 种植物，局外最多选 {OUTER_PICK_LIMIT} 种。"
            f"请从阵容表中至少减少 {count - OUTER_PICK_LIMIT} 种。"
        )


# 模型：GPT-6，思考强度：未知
def wave_entry_index(blocks):
    """本局首次识别末波时进入第一条有效的末波链。空链和零轮链不能打断前面的动作。"""
    return next((i for i, b in enumerate(blocks)
                 if b.get("enter") == "wave" and b["enabled"] and b["actions"]
                 and not (b["loop"] and b["rule"] in ("count", "any") and b["count"] == 0)), None)


def _norm_chain_blocks(plan: Any, is_boss: bool, normalize) -> Dict[str, Any]:
    """只处理显式导出的自由链。损坏的计划不能静默回退到同表的旧三链。"""
    if (not isinstance(plan, dict) or type(plan.get("version")) is not int
            or plan["version"] not in (1, 2)):
        raise JobSetError("自由链版本无效，请用当前编辑器重新保存")
    blocks, end = plan.get("blocks"), plan.get("end")
    if not isinstance(blocks, list) or not blocks:
        raise JobSetError("自由链至少需要一个板块")

    def seconds(value) -> bool:
        return type(value) in (int, float) and 0 <= value <= sys.float_info.max

    ids = set()
    result = []
    for i, block in enumerate(blocks, 1):
        where = f"自由链第 {i} 块"
        if not isinstance(block, dict):
            raise JobSetError(f"{where} 格式错误")
        key = block.get("id")
        if not isinstance(key, str) or not key.strip() or key in ids:
            raise JobSetError(f"{where} 缺少唯一 ID")
        ids.add(key)
        if (not isinstance(block.get("name"), str) or type(block.get("enabled")) is not bool
                or type(block.get("loop")) is not bool or not isinstance(block.get("actions"), list)):
            raise JobSetError(f"{where} 名称、开关或动作列表无效")
        rule = block.get("rule")
        if rule not in ("count", "time", "any", "all", "wave", "forever"):
            raise JobSetError(f"{where} 退出条件无效")
        # 模型：GPT-6，思考强度：未知
        enter = block.get("enter", "next")
        if enter not in ("next", "wave") or (enter == "wave" and plan["version"] != 2):
            raise JobSetError(f"{where} 进入条件无效，请用当前编辑器重新保存")
        if is_boss and (rule == "wave" or enter == "wave"):
            raise JobSetError(f"{where} BOSS 关不支持末波识别")
        if enter == "wave" and block["loop"] and rule == "wave":
            raise JobSetError(f"{where} 不能同时用最后一波进入和结束循环")
        if (type(block.get("count")) is not int or block["count"] < 0
                or not seconds(block.get("seconds")) or not seconds(block.get("gap"))
                or block.get("clock") not in ("local", "global")
                or block.get("cut") not in ("action", "round")):
            raise JobSetError(f"{where} 轮数、时间或切换方式无效")
        actions = []
        for j, seg in enumerate(block["actions"], 1):
            pos = f"{where} 第 {j} 步"
            if not isinstance(seg, dict):
                raise JobSetError(f"{pos} 动作格式错误")
            freq, every = seg.get("freq", "all"), seg.get("every", 1)
            if freq not in ("all", "first", "every") or type(every) is not int or every < 1:
                raise JobSetError(f"{pos} 执行频率无效")
            if "waitAfter" in seg and not seconds(seg["waitAfter"]):
                raise JobSetError(f"{pos} 动作后等待无效")
            normalized = normalize([seg], None)
            if not normalized or (normalized[0]["type"] != "action"
                                  and len(normalized[0]["cells"]) != len(seg["cells"])):
                raise JobSetError(f"{pos} 缺少有效的落点")
            actions.append({**normalized[0], "freq": freq, "every": every})
        result.append({**block, "actions": actions})

    if (not isinstance(end, dict) or end.get("type") not in ("settle", "restart", "jump")
            or not seconds(end.get("before")) or not seconds(end.get("wait"))):
        raise JobSetError("自由链结束后的动作或等待时间无效")
    # 仅等待结算会写入 pipeline 的毫秒 timeout。
    if end["type"] == "settle" and end["wait"] > 2_147_483_647 / 1000:
        raise JobSetError("等待结算时间过长")
    if end["type"] == "jump" and (not isinstance(end.get("to"), str) or end["to"] not in ids):
        raise JobSetError("自由链回跳目标不存在")
    # 模型：GPT-6，思考强度：未知。v1 保持原字段，只有末波进入需要 v2 调度。
    if plan["version"] == 2 and not any(b.get("enter") == "wave" for b in result):
        raise JobSetError("自由链缺少末波进入条件，请重新保存作业集")
    return {"version": plan["version"], "blocks": result, "end": dict(end)}


def migrate_legacy_jobs(dst: Optional[Path] = None) -> int:
    """把历史布局里的作业集搬到 DEFAULT_JOBS_DIR。返回搬动的文件数。

    只搬 .json（含 current.json）；目标已存在同名文件时**不覆盖**（新位置优先）。
    任一来源读不了就跳过，不抛异常 —— 用户数据问题不该把任务打死。
    """
    dst = Path(dst) if dst is not None else DEFAULT_JOBS_DIR

    moved = 0
    for src in LEGACY_JOBS_DIRS:
        if src == dst or not src.is_dir():
            continue
        try:
            entries = sorted(src.iterdir())
        except OSError:
            continue
        for f in entries:
            if not f.is_file() or f.suffix != ".json":
                continue
            target = dst / f.name
            if target.exists():
                continue
            try:
                dst.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), str(target))
                moved += 1
            except OSError:
                # 单个文件失败不影响其它文件；也不阻断启动
                continue
    return moved


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------

def _as_int(v: Any, default: Optional[int] = None) -> Optional[int]:
    """宽松取整数：None/''/非法值 -> default。"""
    if v is None or v == "":
        return default
    try:
        return int(float(v))
    except (TypeError, ValueError, OverflowError):
        return default


def _norm_plants(v: Any) -> List[str]:
    """规范化植物名列表：去空、去重（保序）、去首尾空白。"""
    if not isinstance(v, (list, tuple)):
        return []
    out: List[str] = []
    seen = set()
    for x in v:
        if not isinstance(x, str):
            continue
        name = x.strip()
        if not name or name in seen:
            continue
        seen.add(name)
        out.append(name)
    return out


def _parse_plant_notes(pn: Any) -> Dict[str, Dict[str, Any]]:
    """解析植物备注：{ 植物名: {"tier": 1-5, "pendant": 挂件名, "costume": True} }。

    仅展示用（运行时不消费），所以这里只做结构校验 + 剪空：
      · 名字不是字符串 / 备注不是 dict -> 跳过
      · tier 越界、pendant 空串、costume 非真值 -> 剪掉
      · 剪完一个字都不剩 -> 整个条目跳过
    旧作业集没有该字段 -> {}。
    """
    out: Dict[str, Dict[str, Any]] = {}
    if not isinstance(pn, dict):
        return out
    for name, note in pn.items():
        if not isinstance(name, str) or not isinstance(note, dict):
            continue
        entry: Dict[str, Any] = {}
        tier = _as_int(note.get("tier"), 0)
        if tier and 1 <= tier <= 5:
            entry["tier"] = tier
        pendant = note.get("pendant")
        if isinstance(pendant, str) and pendant.strip():
            entry["pendant"] = pendant.strip()
        costume = note.get("costume")
        # 布尔：是否需要装扮（旧版字符串装扮名也视为需要）
        if costume is True or isinstance(costume, str) and costume.strip():
            entry["costume"] = True
        if entry:
            out[name] = entry
    return out


# ---------------------------------------------------------------------------
# 单张表
# ---------------------------------------------------------------------------

class Table:
    """一张行为表 = 一个阵容阶段。"""

    def __init__(self, raw: Dict[str, Any], index: int):
        self.index = index
        self.raw = raw if isinstance(raw, dict) else {}

        self.from_level: int = _as_int(self.raw.get("from_level"), 1) or 1
        # to_level 允许 null（= 一直沿用到下一张表的 from_level）
        self.to_level: Optional[int] = _as_int(self.raw.get("to_level"), None)

        # ---- ★ 关卡覆盖（图层模型，2026-10 重构）----
        #   levels 是网页端「布局配置」物化好的覆盖关卡列表（排序去重）。
        #   · 有 levels -> 图层模式：覆盖由 levels 决定，from/to_level 只是派生参考值
        #   · 没有     -> 旧版区间模式：from_level/to_level 区间（向后兼容）
        self.label: str = str(self.raw.get("label") or "").strip()
        self.levels: Optional[frozenset] = None
        _lv = self.raw.get("levels")
        if isinstance(_lv, (list, tuple)):
            _s = set()
            for _x in _lv:
                _i = _as_int(_x, None)
                if _i is not None and _i >= 1:
                    _s.add(_i)
            self.levels = frozenset(_s)

        lineup = self.raw.get("lineup")
        lineup = lineup if isinstance(lineup, dict) else {}
        self.plants: List[str] = _norm_plants(lineup.get("plants"))
        self.deck: Optional[str] = lineup.get("deck") or None

        # ---- 编队（换阵容时用「切换编队」代替「选卡」）----
        #
        # squad = 1..6，表示这一阶段用第几个编队。
        #   · None / 缺省 / 非法值 -> 关闭切换编队，走原来的选卡逻辑（向后兼容）
        #   · 1..6               -> 换阵容时走到「无尽挑战_切换编队」，
        #                           并把 custom 节点「无尽_选择编队」的
        #                           custom_action_param.目标编队 改成该数字
        #                           （2026-10-23 起：编队选择是 SelectPlants 的
        #                             闭环 custom 模式，旧 Or 具名分支已退役）
        #
        # ★ 放在 Table 层（每张表各自一个编队号），和「一张表 = 一个阵容阶段」
        #   的现有模型一致：50 关换编队2、150 关换编队3 这种天然支持。
        self.squad: Optional[int] = _as_int(self.raw.get("squad"), None)
        if self.squad is not None and not (1 <= self.squad <= 6):
            self.squad = None      # 超出 1..6 视为未配置，别把非法值传给 pipe

        # 关闭时留个后门：显式写 squadEnabled=false 可以临时停用而不清掉数字
        if self.raw.get("squadEnabled") is False:
            self.squad = None

        # ---- ★ 重开换表（2026-11-02）----
        #   t.onRestart = {"count": 3, "to": 3}：这张表在本关重开满 count 次
        #   -> 切到第 to 张表（1 起）。count<=0 / to<=0 / to 指向自己 -> 视为未配置。
        #   ★ **被别的表指向的那张表 = 特殊表**（不参与按关卡选表），
        #     身份由 JobSet 派生（见 JobSet.__init__ 的 is_special），这里不存。
        #   ★ 两种键都认：`on_restart`（导出文件里的下划线版）/ `onRestart`（编辑器内存版）
        _or = self.raw.get("on_restart")
        if _or is None:
            _or = self.raw.get("onRestart")
        _or = _or if isinstance(_or, dict) else {}
        _cnt = _as_int(_or.get("count"), 0) or 0
        _to = _as_int(_or.get("to"), 0) or 0
        if _cnt < 1 or _cnt > 9999:
            _cnt = 0
        if _to < 1 or _to == (self.index + 1):
            _to = 0
        self.on_restart: Dict[str, int] = {"count": _cnt, "to": _to}
        # 由 JobSet 派生后回填：True = 特殊表（被别的表 onRestart 指向）
        self.is_special: bool = False

        slots = self.raw.get("slots")
        self.slots: Dict[str, str] = {}
        if isinstance(slots, dict):
            for k, v in slots.items():
                if str(k) in _SLOT_KEYS and isinstance(v, str) and v.strip():
                    self.slots[str(k)] = v.strip()

        # ---- 神器：zh 名（签名/播报用）+ en 代号（运行时覆盖「无尽挑战_神器」template）----
        #   artifact_en / boss_artifact_en 由网页端导出时从神器列表现查写入；
        #   特殊类（葫芦）还有 artifact_body（small/mid/big 体型）。
        _art = lineup.get("artifact")
        self.artifact: Optional[str] = str(_art).strip() if _art else None
        _arten = self.raw.get("artifact_en")
        self.artifact_en: Optional[str] = str(_arten).strip() if _arten else None
        _artbody = self.raw.get("artifact_body")
        self.artifact_body: Optional[str] = str(_artbody).strip() if _artbody else None        # ★ 神器核对文本（2026-11-02，pipe「无尽挑战_核对神器」的 OCR expected）：
        #   网页端从 artifacts.json 的 desc 取「中间那句」导出（描述在游戏里分行
        #   显示，OCR 只稳定读到中间那段）。这里只当字符串列表归一化
        #   （复用 _norm_plants：去空 / 去重保序 / strip，语义完全一致）。
        self.artifact_verify: List[str] = _norm_plants(
            self.raw.get("artifact_verify"))

        # ---- boss 关阵容（boss_lineup：可与普通关不同；缺省 = 沿用普通关）----
        #   网页端导出的是「有效值」（逐槽沿用普通关后的完整槽位），
        #   所以这里不需要再做逐槽合并；boss_lineup 缺失（旧作业集）= 完全沿用。
        bl = self.raw.get("boss_lineup")
        bl = bl if isinstance(bl, dict) else {}
        self.boss_plants: List[str] = _norm_plants(bl.get("plants"))
        # 单独选卡时把所有沿用槽删掉，网页会明确导出空列表。旧表没有这项设置才沿用。
        self._boss_pick = bool(self.boss_plants) or (
            self.raw.get("bossLineupMode") == "plants" and bl.get("plants") == [])
        # ★ 2026-12-06（隐患 R1）：编辑器导出的 `bossSlots` 是**稀疏覆盖层** ——
        #   没写的键 = 沿用普通关同槽；`null` = 已删除（boss 关不用这一格）；
        #   字符串 = 覆盖成这株。引擎原来**完全没读这份数据**，于是
        #   「卡槽满不满 8 格」在 boss 关永远数的是普通关槽位
        #   （`_need_plant_fill` / `_slot_plant_count` 都只认 `table.slots`）。
        _bs = self.raw.get("bossSlots")
        self.boss_slots: Dict[str, Optional[str]] = {}
        if isinstance(_bs, dict):
            for k, v in _bs.items():
                if str(k) not in _SLOT_KEYS:
                    continue
                if v is None:
                    self.boss_slots[str(k)] = None
                elif isinstance(v, str) and v.strip():
                    self.boss_slots[str(k)] = v.strip()
        self.boss_squad: Optional[int] = _as_int(self.raw.get("boss_squad"), None)
        if self.boss_squad is not None and not (1 <= self.boss_squad <= 6):
            self.boss_squad = None
        _bart = bl.get("artifact")
        self.boss_artifact: Optional[str] = str(_bart).strip() if _bart else None
        _barten = self.raw.get("boss_artifact_en")
        self.boss_artifact_en: Optional[str] = str(_barten).strip() if _barten else None
        # ★ boss 侧核对文本（缺省 = 空 -> eff_artifact_verify 回落普通关）
        self.boss_artifact_verify: List[str] = _norm_plants(
            self.raw.get("boss_artifact_verify"))

        # ★★ 2026-12-07（用户定稿）：「循环链跑几圈后收尾」的 N —— **普通关与 boss
        #   共用同一个字段** `endLoopCount`（编辑器面板上的「循环链跑满 N 圈」）。
        #   ★ 「boss 关重开满 N 次 → 收尾」那个触发**已删除**（用户 2026-12-07 要求），
        #     所以这里**不再读**旧字段 `bossEndAfterRestarts`：老作业集里残留的键
        #     一律忽略（留在 JSON 里无害，编辑器下次保存会把它丢掉）。
        #   语义（compile / runtime 都只认这个值）：
        #     N >= 1 -> 循环链跑满 N 圈进收尾链；
        #     N == 0 -> **单次链跑完直接进收尾链，一圈都不跑**。
        #   ⚠️ 不能用 `or 3`：0 是合法值（`0 or 3` 会把它吞成 3，2026-10-24 实测）。
        _n_norm = _as_int(self.raw.get("endLoopCount"), None)
        self.end_loop_rounds = max(0, min(999, _n_norm if _n_norm is not None else 3))
        # ★★ 2026-12-07（用户实报）：「识别僵尸头像」那条路 **boss 关根本用不了** ——
        #   检测节点 `无尽挑战_收尾` 扫的是棋盘右上角 ROI `[586,15,54,57]` 的
        #   「僵尸头像」（= 普通关的「最后一波」标志），boss 关那张图上没有这个东西，
        #   勾了就是永远认不到 -> 收尾链永远等不到。所以 boss 的收尾类型**只认圈数**。
        self.boss_end_type: str = "loops"

        # ★ 失败后行为（**每张表单独**，2026-11-02）：把 MAA option「失败后选项」
        #   搬进网页。三档 stop / reset / continue；
        #   缺失 / 空 / 非法一律 **stop**（注入 next=[]，与 pipe 原值一致 -> 旧作业集行为不变）。
        #   ★ 用户已决定把 MAA 那边那个 option 删掉，所以这里不再有「跟随全局」这一档。
        _fa = str(self.raw.get("fail_after") or "").strip()
        self.fail_after: str = _fa if _fa in ("stop", "reset", "continue") else "stop"

        # 动作后等待：{ "once|card2|2,1|2": 2, ... }（网页端 jobPlacementKey 的键）
        # ★ 普通关与 boss 关各自独立（bossWaitAfter 缺省 -> 空表）
        wa = self.raw.get("waitAfter")
        self.wait_after: Dict[str, Any] = wa if isinstance(wa, dict) else {}
        bwa = self.raw.get("bossWaitAfter")
        self.boss_wait_after: Dict[str, Any] = bwa if isinstance(bwa, dict) else {}

        try:
            self.non_boss = self._norm_rules(self.raw.get("non_boss"), self.wait_after)
            self.boss = self._norm_rules(self.raw.get("boss"), self.boss_wait_after, is_boss=True)
        except JobSetError as exc:
            raise JobSetError(f"表{index + 1} {exc}") from exc

        # ---- ★ 预留接口字段（2026-11-01，见 HANDOFF §10.10）----
        #   用户要求「先留接口、以后再实现」，所以这三个字段**只解析不消费**：
        #     pre_battle    : 开局前额外动作 [{id, side, …参数}]（等待/刷僵尸/
        #                     切换僵尸场外加速/自动刷新下一波）
        #     pick_favorite : 选卡同时标收藏
        #     pick_tiers    : 选卡时自由切换阶数 {槽位号: 1..5}（0 = 不指定，被丢掉）
        #   ★ 缺省 = 空列表 / False / 空表 —— 旧作业集行为与没有它们时**一字不差**。
        #   实现时**不要在这里加逻辑**，去 reserved.py 改 implemented + 编译/注入。
        self.pre_battle: List[Dict[str, Any]] = _reserved.parse_pre_battle(
            self.raw.get("pre_battle", self.raw.get("preBattle")))
        self.pick_favorite: bool = (
            self.raw.get("pick_favorite", self.raw.get("pickFavorite")) is True)
        self.pick_tiers: Dict[int, int] = _reserved.parse_pick_tiers(
            self.raw.get("pick_tiers", self.raw.get("pickTiers")))

    # -- 规则规范化 --------------------------------------------------------

    @staticmethod
    def _norm_rules(raw: Any, wait_after: Optional[Dict[str, Any]] = None, *,
                    is_boss: bool = False) -> Dict[str, Any]:
        """把一张表里的 non_boss / boss 规则块规范化。

        once_chain / loop_chain / end_chain 决定动作顺序，sequence 保留给旧版读取。
        wait_after 是本表的「动作后等待」表，会被挂到链条每一项的 waits 上。
        """
        raw = raw if isinstance(raw, dict) else {}
        wait_after = wait_after if isinstance(wait_after, dict) else {}

        # sequence: 落子顺序 [{slot, order, type, label, cell}, ...]
        # ★ 权威来源是 once_chain / loop_chain（见下）；sequence 只作为旧数据回退。
        sequence: List[Dict[str, Any]] = []
        raw_seq = raw.get("sequence")
        if isinstance(raw_seq, (list, tuple)):
            for item in raw_seq:
                if not isinstance(item, dict):
                    continue
                cell = item.get("cell")
                if not isinstance(cell, str) or not cell.strip():
                    continue
                slot = item.get("slot")
                sequence.append({
                    "slot": str(slot) if slot not in (None, "") else None,
                    "order": _as_int(item.get("order"), 0) or 0,
                    "type": str(item.get("type") or "plant").strip().lower(),
                    "label": item.get("label") or "",
                    "cell": cell.strip(),
                })

        def _chain(raw_chain: Any, which: Optional[str]) -> List[Dict[str, Any]]:
            """规范化 once_chain / loop_chain / end_chain。

            每项：{key, slot, type, label, mode, cells:[格子R_C, ...], waits:[秒,...]}
            链条里段的先后 = 执行先后，段内 cells 的先后 = 该槽落子先后。
            waits 与 cells **等长**，waits[i] 是第 i 个落点动作**之后**要等待的秒数
            （0 表示不等待），来自作业集的 waitAfter。
            """
            out: List[Dict[str, Any]] = []
            if not isinstance(raw_chain, (list, tuple)):
                return out
            for seg in raw_chain:
                if not isinstance(seg, dict):
                    continue
                slot = seg.get("slot")
                key_name = str(seg.get("key") or "").strip()
                typ = str(seg.get("type") or "plant").strip().lower()
                # 通用动作和落子共用时长口径。0 是瞬滑，缺省时才由动作决定默认值。
                ms = seg.get("ms")
                ms_val = (_as_int(ms) if isinstance(ms, (int, float))
                          and not isinstance(ms, bool) and ms >= 0 else None)

                # ★ 通用动作段（点波/捡豆/加速/等待/切换形态）：**没有 cells**，
                #   不能像普通槽那样因为「没落点」被丢掉。
                if typ == "action" or key_name.startswith("ga:"):
                    rec: Dict[str, Any] = {
                        "key": key_name,
                        # ★ 通用动作的参数必须透传（切换形态的 slot/times 等）——
                        #   曾经这里写死 slot=None，下游 generic_dsl 拿不到槽位
                        #   -> 整段编译为空、局内永远不执行（"点不了切换形态"）。
                        "slot": seg.get("slot"),
                        "type": "action",
                        "action": str(seg.get("action") or key_name).strip(),
                        "label": seg.get("label") or "",
                        "cells": [],
                        "waits": [],
                    }
                    # ★ 参数袋透传：times 及未来 params 声明新增的字段原样带下去，
                    #   新增带参动作免改这里（ms 单独处理）。
                    for _k, _v in seg.items():
                        if _k not in rec and _k != "ms":
                            rec[_k] = _v
                    if ms_val is not None:
                        rec["ms"] = ms_val
                    out.append(rec)
                    continue

                raw_cells = seg.get("cells")
                if not isinstance(raw_cells, (list, tuple)):
                    continue
                cells = [c.strip() for c in raw_cells if isinstance(c, str) and c.strip()]
                if not cells:
                    continue
                # 自由链搬动落点后仍保留原形态。逐步导出的等待优先，显式 0 也生效。
                if which is None and "waitAfter" in seg:
                    waits = [seg["waitAfter"]] * len(cells)
                else:
                    waits = _waits_for_seg(key_name, cells, which or str(seg.get("mode") or "once"))
                rec = {
                    "key": key_name,
                    "slot": str(slot) if slot not in (None, "") else None,
                    "type": typ,
                    "label": seg.get("label") or "",
                    "cells": cells,
                    "waits": waits,
                }
                # ★ 无间隔组「」标记必须透传 —— 否则 compile 拿不到，
                #   植物段永远不会进「」块（通用动作段走上面的全字段透传所以没事）。
                if seg.get("noint") is True:
                    rec["noint"] = True
                # ★ 点击格子的连击次数也要透传（同理，别被规范化剥掉）
                _tv = _as_int(seg.get("times"))
                if _tv is not None and _tv > 1:
                    rec["times"] = _tv
                # ★ 连击间隔 comboMs（>0 才带，默认 0 不落盘）
                _gv = _as_int(seg.get("comboMs"))
                if _gv is not None and _gv > 0:
                    rec["comboMs"] = _gv
                # ★ 连击参与识别（默认开不落盘；False = 原子连击 *n，中途不识别）
                if seg.get("comboWatch") is False:
                    rec["comboWatch"] = False
                # ★ 滑动时长（每步独立，2026-12-03）：**这里漏了它**，编译端就永远
                #   回落到作业集缺省值 —— 网页端每步调的 ms 全成了摆设
                #   （2026-12-06 实锤：种植段带的 ms 根本没到 compiler）。
                #   0 是合法值（瞬滑），必须原样透传；非数字/负数当没设置。
                if ms_val is not None:
                    rec["ms"] = ms_val
                # ★★ 整包收下（2026-12-06）：老做法是「照名字一个个挑」——网页端新增的
                #   字段只要忘了在上面加一行，就会在门口被**静默丢掉**（滑动时长 ms 就是
                #   这么丢了两个月，表现成「怎么调都没反应」）。这里和通用动作段统一：
                #   段里写了什么就收什么；上面已经标准化过的键优先，不会被原值覆盖。
                #   下游（compile / dsl）按名字取值，不认识的名字自然不会用到，
                #   以后编辑器再加参数，这里**不用再改**。
                for _k, _v in seg.items():
                    if _k not in rec and _k not in ("ms", "times", "comboMs"):
                        rec[_k] = _v
                out.append(rec)
            return out

        def _waits_for_seg(key_name: str, cells: List[str], which: str) -> List[float]:
            """取这一段里每个格子的「动作后等待」秒数。

            waitAfter 的键格式（网页端 jobPlacementKey 定义）：
                {模式}|{槽位key}|{r},{c}|{seq}
            注意是 **(r, c)** —— 行在前、列在后，不是 (列,行)。

            网页端调用：jobPlacementKey(which, key, entry.r, entry.c, seq)
            而函数签名是 jobPlacementKey(mode, scopeId, r, c, seq)，
            所以键里的 "2,1" = r=2, c=1 = 行2 列1。

            格子名 "格子X_Y" 是 列X_行Y（网页端 '格子'+(c+1)+'_'+(r+1)），
            因此需要把键的 (r,c) 换算成 格子{c+1}_{r+1} 才能对上。

            同一格在链里可能出现多次（seq 不同），取**最大**等待 ——
            网页端对同一格多次落子一般配同一个等待，取最大最接近意图。
            """
            if not isinstance(wait_after, dict) or not wait_after:
                return [0.0] * len(cells)

            # 预处理：{模式|key|r,c|seq: 秒} -> {(模式, key, 格子名): [秒,...]}
            table: Dict[tuple, List[float]] = {}
            for wk, wv in wait_after.items():
                if not isinstance(wk, str):
                    continue
                parts = wk.split("|")
                if len(parts) != 4:
                    continue
                mode, skey, rc, _seq = parts
                try:
                    r_s, c_s = rc.split(",")
                    r = int(r_s)
                    c = int(c_s)
                except (ValueError, AttributeError):
                    continue
                try:
                    sec = float(wv)
                except (TypeError, ValueError, OverflowError):
                    continue
                if not math.isfinite(sec) or sec <= 0:
                    continue
                # (r,c) -> 格子名（列c+1_行r+1）
                cell_name = f"格子{c + 1}_{r + 1}"
                table.setdefault((mode, skey, cell_name), []).append(sec)

            out: List[float] = []
            for cell in cells:
                hits = table.get((which, key_name, str(cell))) or []
                out.append(max(hits) if hits else 0.0)
            return out

        rules = {
            "sequence": sequence,
            "once_chain": _chain(raw.get("once_chain"), "once"),
            "loop_chain": _chain(raw.get("loop_chain"), "loop"),
            "end_chain": _chain(raw.get("end_chain"), "end"),
            # ★ 2026-12-06：战前动作开关（HANDOFF §10.28）。
            #   只认 true/false，其余 -> None（= 不设置）。**不过滤掉**，
            #   否则 runtime._wire_pre_battle 读不到（踩过：设置后不生效）。
            "auto_wave": (True if raw.get("auto_wave") is True
                          else (False if raw.get("auto_wave") is False else None)),
            "zombie_speed": (True if raw.get("zombie_speed") is True
                             else (False if raw.get("zombie_speed") is False else None)),
        }
        if "chain_blocks" in raw:
            rules["chain_blocks"] = _norm_chain_blocks(raw["chain_blocks"], is_boss, _chain)
        return rules

    # -- 查询 --------------------------------------------------------------

    def covers(self, level: Optional[int]) -> bool:
        """第 level 关是否被本表覆盖。

        ★ 图层模式（levels 存在）：覆盖 = levels 集合成员。
        ★ 旧版区间模式（无 levels）：区间的上半是**开区间**：to_level 表示
          「下一张表的起始关」。表1 [from=1, to=50] -> 1~49 关用表1，
          **50 关开始用表2**。to_level 为 None 表示无上限。
        """
        lv = _as_int(level, None)
        if lv is None:
            return False
        if self.levels is not None:
            return lv in self.levels
        if lv < self.from_level:
            return False
        if self.to_level is not None and lv >= self.to_level:
            return False
        return True

    def level_range(self) -> str:
        """覆盖区间的**闭区间**文本（播报/日志唯一口径）。

        ★ 2026-11-01 用户实报「作业表设计 1~30 关，agent 侧报 1~31 关」：
          `to_level` 是**开区间上界**（= 最大关 + 1，见 `covers()`）；
          导出侧也是按「最大关 + 1」写的（`27f-jobset-export.js`），
          但以前 6 处播报点都把它原样打印，于是每一处都多报一关。
          这里统一换算成用户看得懂的闭区间：
            · 图层模式（有 levels）-> 真实 min(levels)~max(levels)
            · 旧版区间模式        -> from_level~(to_level-1)
            · to_level 为空        -> from_level~末
        """
        if self.levels:
            return f"{min(self.levels)}~{max(self.levels)}"
        if self.to_level is None:
            return f"{self.from_level}~末"
        return f"{self.from_level}~{max(self.from_level, self.to_level - 1)}"

    def rules(self, is_boss: bool) -> Dict[str, Any]:
        """按是否 boss 关取种植规则。"""
        return self.boss if is_boss else self.non_boss

    # -- 按关卡形态取有效阵容（boss 未单独配置 -> 沿用普通关）-----------------

    def eff_plants(self, is_boss: bool) -> List[str]:
        if is_boss and self.boss_squad is not None:
            return []
        if is_boss and self._boss_pick:
            return list(self.boss_plants)
        return list(self.plants)

    def eff_slots(self, is_boss: bool) -> Dict[str, str]:
        """本关别**实际在用**的槽位棋盘（键 '1'..'8'，值 = 植物名）。

        · 普通关 = `slots` 原样；
        · boss 关 = `slots` 叠加 `bossSlots` 稀疏覆盖层：
            - 没写的键 -> 沿用普通关同槽；
            - `null` -> 已删除（boss 关不用这格，从结果里去掉）；
            - 字符串 -> 覆盖成这株（与普通关同名的覆盖也算"独立"，但值一样）。
        ★ 2026-12-06 新增：补位判定（`_need_plant_fill`）和日志（`_slot_plant_count`）
          原来只看 `slots`，boss 关会数错格子。
        """
        out: Dict[str, str] = dict(self.slots)
        if not is_boss:
            return out
        for k, v in getattr(self, "boss_slots", {}).items():
            if v is None:
                out.pop(k, None)
            else:
                out[k] = v
        return out

    def eff_squad(self, is_boss: bool) -> Optional[int]:
        # boss_squad 有值 -> boss 关走编队；boss_plants 有值 -> boss 关走选卡；
        # 都没有 -> 沿用普通关的编队设置
        if is_boss:
            if self.boss_squad is not None:
                return self.boss_squad
            if self._boss_pick:
                return None
        return self.squad

    def eff_artifact(self, is_boss: bool) -> Optional[str]:
        if is_boss and self.boss_artifact is not None:
            return self.boss_artifact
        return self.artifact

    def eff_artifact_en(self, is_boss: bool) -> Optional[str]:
        """与 eff_artifact 同源的英文名（boss 专属缺省 = 沿用普通关的 en）。

        ★ 兜底：boss_lineup.artifact 是「有效值物化」（沿用普通关也写具体神器名），
          旧存档可能 boss_artifact_en 为空，只有同一件神器才能沿用普通关模板。
        """
        if is_boss and self.boss_artifact is not None:
            if self.boss_artifact != self.artifact:
                return self.boss_artifact_en
            return self.boss_artifact_en or self.artifact_en
        return self.artifact_en

    def eff_artifact_verify(self, is_boss: bool) -> List[str]:
        """与 eff_artifact 同源的**核对文本**（pipe「无尽挑战_核对神器」的 expected）。

        缺省返回空列表。Boss 侧缺少文本时，仅同一件神器可以沿用普通关的文本。
        """
        if is_boss and (self.boss_artifact_verify or self.eff_artifact(True) != self.artifact):
            return list(self.boss_artifact_verify)
        return list(self.artifact_verify)

    def lineup_sig(self, is_boss: bool) -> tuple:
        """阵容签名（含神器占位）：相同 = 局内卡牌/编队/神器完全一致，
        运行时据此跳过清空卡牌与选卡/编队，直接开始战斗。"""
        sq = self.eff_squad(is_boss)
        if sq is not None:
            return ("deck", sq, self.eff_artifact(is_boss))
        return ("plants", tuple(self.eff_plants(is_boss)), self.eff_artifact(is_boss))

    def __repr__(self) -> str:
        return f"<Table#{self.index} {self.level_range()} plants={self.plants}>"


# ---------------------------------------------------------------------------
# 作业集
# ---------------------------------------------------------------------------

# 模型：gpt-6.3-astra，思考强度：ultra
def _outer_pick_priority(tables: List[Table], order: List[str]) -> List[str]:
    """与编辑器 jobOuterLockedPlants 一致，按表和槽位交错收集普通、首领植物。"""
    locked = {}
    for table in tables:
        # 编队模式也会保留棋盘上的黄框。仅缺失槽位数据的旧文件从选卡名单还原。
        normal = table.slots
        if not isinstance(table.raw.get("slots"), dict):
            normal = {str(i): name for i, name in enumerate(table.plants, 1)}
        boss = table.boss_slots
        mode = table.raw.get("bossLineupMode")
        if not boss and table.boss_plants and (
            mode == "plants" or (mode not in ("", "deck") and table.boss_squad is None)
        ):
            boss = {str(i): name for i, name in enumerate(table.boss_plants, 1)}

        # 沿用槽已经在普通关的同一位置计入，显式删除的首领槽不增加植物。
        for slot in range(1, 9):
            key = str(slot)
            for name in (normal.get(key), boss.get(key)):
                if name:
                    locked[name] = None

    if len(locked) > OUTER_PICK_LIMIT:
        raise OuterPickLimitError(len(locked))
    # 旧文件可混排手选植物。先过滤再补遗漏黄框，名单末尾的必需植物也不能被截掉。
    priority = dict.fromkeys(name for name in order if name in locked)
    priority.update(locked)
    return list(priority)


class JobSet:
    """一份作业集（一个 <code>.json）。"""

    def __init__(self, raw: Dict[str, Any], code: str = "", source: Optional[Path] = None):
        if not isinstance(raw, dict):
            raise JobSetError("作业集根节点必须是 JSON 对象")

        self.raw = raw
        self.code: str = str(raw.get("code") or "").strip() or str(code or "").strip()
        self.name: str = str(raw.get("name") or "").strip() or self.code or "(未命名)"
        self.version: str = str(raw.get("version") or "").strip()
        self.source: Optional[Path] = source
        # 模型：GPT-6，思考强度：未知。仅记录本次选择来源，不改动用户文件。
        self.selection_source = "指定"

        self.max_level: Optional[int] = _as_int(raw.get("max_level"), None)

        # ---- 适配世界（作业集级；网页端「选择世界」导出，2026-10-13 新增）----
        #   world      = 主适配世界（单选）；sub_worlds = 副适配世界（可多选）。
        # 模型：GPT-6，思考强度：未知。适配标注用于导入和提示，用户可将同一文件绑定至其他世界。
        self.world: str = job_world(raw.get("world"))
        sub_worlds = raw.get("sub_worlds")
        self.sub_worlds: List[str] = [
            w.strip() for w in sub_worlds
            if isinstance(w, str) and w.strip()
        ] if isinstance(sub_worlds, (list, tuple)) else []

        # ---- 植物备注（网页端「📝 配置」导出，2026-10-13 新增）----
        #   { 植物名: {"tier": 1-5, "pendant": "挂件中文名", "costume": true} }
        #   —— 仅展示用，运行时不消费。这里只做结构校验后原样保留
        #   （旧作业集无此字段 -> {}）。costume 的选择功能后做，先透传。
        self.plant_notes: Dict[str, Dict[str, Any]] = _parse_plant_notes(raw.get("plant_notes"))

        # ---- 作业集标签（网页端「＋ 选择标签」导出，2026-10-26 新增）----
        #   打法的适配条件，网页端分组显示、数据层平铺：
        #     打法开关（僵尸场外加速 开/关、刷新下一波 开/关）
        #     账号档位（难民/0氪/微氪/氪佬）
        #     条件与风险（需要重开/需要月卡/破阵风险高）
        #     失败建议（失败建议：停止任务/重置后继续打/继续挑战）
        #   一份作业集可挂多个，纯标注（运行时不消费）；这里不设白名单，
        #   白名单只在网页端 41-jobset-tags.js 里，只做「非空字符串」透传。
        raw_tags = raw.get("tags")
        self.tags: List[str] = [
            t.strip() for t in raw_tags
            if isinstance(t, str) and t.strip()
        ] if isinstance(raw_tags, (list, tuple)) else []

        # ---- ★ 预留接口（作业集级，2026-11-01，见 HANDOFF §10.10）----
        #   world_chains: 文件内按世界换表，独立于 jobs/current.json 中的作业链。
        #                 -> {"enable": bool, "items": [{world, table, side, slots, …}]}
        #   mode_check  : 「选择正赛会检查正赛有没有开」
        #                 -> {"enable": bool, "expect": ranked|training|any,
        #                     "on_missing": warn|abort}
        #   ★ 只解析、不消费；缺省 = 未启用 -> 行为与旧作业集完全一致。
        self.world_chains: Dict[str, Any] = _reserved.parse_world_chains(
            raw.get("world_chains"))
        self.mode_check: Dict[str, Any] = _reserved.parse_mode_check(
            raw.get("mode_check"))
        #   ★ 2026-11-02 删掉 special_tables（特殊表）—— 用户定：特殊表本质就是
        #     tables[] 里的一张普通表，用「布局配置 / 关卡区间」决定何时用，
        #     不需要另立一套机制。旧作业集里残留的该键会被**直接忽略**。

        raw_tables = raw.get("tables")
        if not isinstance(raw_tables, (list, tuple)) or not raw_tables:
            raise JobSetError(f"作业集「{self.name}」没有任何行为表（tables 为空）")

        self.tables: List[Table] = [
            Table(t, i) for i, t in enumerate(raw_tables)
        ]

        # 模型：gpt-6.3-astra，思考强度：ultra
        # 局外选卡覆盖所有表（含重开换表）。未配置的旧作业继续复用，明确自动模式
        # 即使没有黄框也从游戏内第一行开始补齐。一键选取和复用都不读取优先名单。
        op = raw.get("outer_pick")
        op = op if isinstance(op, dict) else {}
        mode = str(op.get("mode") or "").strip()
        self.outer_pick_mode = mode if mode in ("oneclick", "confirm") else "auto"
        self.outer_pick_fill_remaining = False
        self.outer_pick_plants: List[str] = []
        if self.outer_pick_mode == "auto":
            order = _norm_plants(op.get("order")) + _norm_plants(op.get("plants"))
            if mode == "auto" or op.get("fill_remaining") is True or order:
                self.outer_pick_fill_remaining = True
                self.outer_pick_plants = _outer_pick_priority(self.tables, order)

        # ---- ★ 特殊表派生（2026-11-02）----
        #   **被别的表 onRestart.to 指向的表 = 特殊表**：不参与按关卡选表，
        #   也不参与「关卡铺满」校验。身份纯派生 —— 作业集文件里不写 special 标记。
        _referenced = set()
        for _t in self.tables:
            _to = int((_t.on_restart or {}).get("to") or 0)
            # 与网页 jobTablesReferencing 一致。关闭换表后残留的目标不能吞掉普通表。
            if _t.on_restart["count"] > 0 and _to >= 1:
                _referenced.add(_to)
        for _t in self.tables:
            _t.is_special = (int(_t.index) + 1) in _referenced
        # 按关卡选表用的池子（特殊表不在里面）
        # 双向重开可能让所有表都被引用。此时仍按原有全表兜底选表，
        # 并让覆盖校验、图层顺序和旧版的排序使用同一个池。保留 tables 中的真实编号。
        self.level_tables: List[Table] = [t for t in self.tables if not t.is_special] or list(self.tables)

        # ★ 图层模式：任一表带 levels（网页端「布局配置」导出）-> 列表顺序即
        #   图层优先级（上面的先盖先赢），**不按 from_level 排序**；
        #   且 1..max_level 必须被铺满，缺关直接报错。
        #   旧版作业集（无 levels）维持原样：按 from_level 升序切片。
        #   ★ 2026-11-02：判定与「铺满」只算**普通表**（特殊表按条件上场，不按关卡）。
        self.layered: bool = any(t.levels is not None for t in self.level_tables)
        if self.layered:
            max_lv = self.max_level if self.max_level else 149
            missing = [lv for lv in range(1, max_lv + 1)
                       if not any(t.covers(lv) for t in self.level_tables)]
            if missing:
                head = "、".join(str(x) for x in missing[:20])
                raise JobSetError(
                    f"作业集「{self.name}」的关卡没有铺满：第 {head}"
                    + (" …" if len(missing) > 20 else "")
                    + f" 关（共 {len(missing)} 关）没有任何阵容表覆盖。"
                    f"请到编辑器的「布局配置」里补齐后重新保存。"
                )
        else:
            # 按 from_level 升序 —— 网页端本就保证有序，这里做一次兜底
            # ★ 只排 level_tables（选表用），**不动 self.tables 的顺序**：
            #   全仓大量 `js.tables[table.index]` 依赖「列表下标 == table.index」，
            #   一旦重排就会错位取到别的表（2026-11-02 加特殊表时踩到）。
            self.level_tables.sort(key=lambda t: (t.from_level, t.index))

    # -- 选表 --------------------------------------------------------------

    def pick_table(self, level: int) -> Table:
        """按当前关卡选表。

        ★ 图层模式（任一表带 levels）：列表顺序 = 图层优先级，
          从上往下找第一张覆盖这一关的表（先盖先赢）。
          没有表覆盖 -> 报错（载入时已校验铺满，这里只是兜底）。

        旧版区间模式：取最后一张 from_level <= level 的表（区间上限是开区间）。
            L=1,  表1[1,50), 表2[50,-)  -> 表1
            L=50, 表1[1,50), 表2[50,-)  -> 表2   ★ 到 50 就换表2

        level_tables 优先只收普通表，全部互相引用时才按全表兜底。
        """
        lv = _as_int(level, None)
        pool = self.level_tables
        if lv is None:
            return pool[0]

        if self.layered:
            for t in pool:
                if t.covers(lv):
                    return t
            raise JobSetError(f"第 {lv} 关没有被任何阵容表覆盖（作业集「{self.name}」）")

        chosen = pool[0]
        for t in pool:
            if t.from_level <= lv:
                chosen = t
            else:
                break
        return chosen

    def stage_of(self, level: int) -> int:
        """当前关属于第几张表（0 起）。"""
        return self.pick_table(level).index

    # -- 便捷访问 ----------------------------------------------------------

    def lineup_at(self, level: int) -> Dict[str, Any]:
        """第 level 关该用的选卡配置。"""
        t = self.pick_table(level)
        return {
            "plants": list(t.plants),
            "deck": t.deck,
            "slots": dict(t.slots),
            "table_index": t.index,
            "from_level": t.from_level,
            "to_level": t.to_level,
            "squad": t.squad,          # 1..6 = 换这个编队；None = 走选卡
        }

    def rules_at(self, level: int, is_boss: bool = False) -> Dict[str, Any]:
        """第 level 关该用的种植规则。"""
        return self.pick_table(level).rules(is_boss)

    def transition_levels(self) -> List[int]:
        """换阵容锚点列表（日志/自检用）。

        旧版：第 2 张表起的 from_level 升序。
        图层模式：所有「归属发生变化的关卡」（owner(lv) != owner(lv-1)）。
        """
        if not self.layered:
            return [t.from_level for t in self.level_tables[1:]]
        out: List[int] = []
        prev: Optional[int] = None
        max_lv = self.max_level if self.max_level else 149
        for lv in range(1, max_lv + 1):
            owner = self.pick_table(lv).index
            if prev is not None and owner != prev:
                out.append(lv)
            prev = owner
        return out

    def __repr__(self) -> str:
        return f"<JobSet {self.code!r} name={self.name!r} tables={len(self.tables)}>"


# ---------------------------------------------------------------------------
# 载入
# ---------------------------------------------------------------------------

def _read_json(path: Path) -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        raise JobSetError(f"文件不存在：{path}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise JobSetError(f"JSON 解析失败 {path}: {e}")
    except OSError as e:
        raise JobSetError(f"读取失败 {path}: {e}")


# 模型：GPT-6，思考强度：未知。作业链是本机的选择，不写入可分享的作业集或表内的 world_chains。
def job_world(name: str) -> str:
    """对齐游戏和编辑器中同一世界的不同写法。"""
    name = name.strip() if isinstance(name, str) else ""
    return {"埃及世界": "神秘埃及", "地宫遗迹": "地宫无尽"}.get(name, name)


def read_job_selection(jobs_dir=None) -> dict:
    """旧 current.json 只有 code，保留它作为编辑器当前选择。"""
    path = Path(jobs_dir or DEFAULT_JOBS_DIR) / CURRENT_FILE
    data = _read_json(path) if path.is_file() else {}
    if not isinstance(data, dict) or not isinstance(data.get("chain", {}), dict):
        raise JobSetError("作业链配置格式错误，请检查 jobs/current.json")
    return {"code": data.get("code") if valid_job_code(data.get("code")) else "",
            "chain": {k: v for k, v in data.get("chain", {}).items() if valid_job_code(v)},
            "fallback": data.get("fallback") if valid_job_code(data.get("fallback")) else ""}


# 模型：GPT-6，思考强度：未知。桌面和安卓共用原编辑器的写锁和原子替换，避免切换时覆盖世界绑定。
_JOB_WRITE_LOCK = threading.RLock()


def valid_job_code(code):
    return (isinstance(code, str) and code.lower() != "current"
            and re.fullmatch(r"[A-Za-z0-9_-]+", code) is not None)


def _write_job_json(path, data, *, indent=None):
    """先在同目录完整写入并关闭，再替换旧文件。"""
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=os.path.dirname(path),
                                      suffix=".tmp", delete=False)
    try:
        with tmp:
            json.dump(data, tmp, ensure_ascii=False, indent=indent)
        os.replace(tmp.name, path)
    finally:
        try:
            os.unlink(tmp.name)
        except FileNotFoundError:
            pass


def _world_names():
    data = _read_json(_REPO_ROOT / "game_assist_tools/endless_setup/static/data/worlds.json")
    return {w["name"] for w in data["worlds"]}


def save_local_job(jobs_dir, code, data, *, create_only=False, importing=""):
    """编译后复查同名文件。导入只自动填空位，已有绑定可在作业链面板修改。"""
    if not valid_job_code(code):
        raise ValueError("作业集代码不合法")
    directory = Path(jobs_dir)
    path = directory / f"{code}.json"
    with _JOB_WRITE_LOCK:
        if create_only and path.exists():
            return None
        world = job_world(data.get("world")) if importing == "1" else ""
        if world and world in _world_names():
            selection = read_job_selection(directory)
            bound = selection["chain"].get(world)
            if bound and bound != code and (directory / f"{bound}.json").is_file():
                world = ""
        else:
            world = ""
        _write_job_json(path, data, indent=2)
        if world:
            selection["chain"][world] = code
            _write_job_json(directory / CURRENT_FILE, selection)
        return world


def delete_local_job(jobs_dir, code):
    """同步解除所有关联。作业文件删除失败时恢复整个指针。"""
    if not valid_job_code(code):
        raise ValueError("作业集代码不合法")
    directory = Path(jobs_dir)
    path = directory / f"{code}.json"
    with _JOB_WRITE_LOCK:
        if not path.is_file():
            raise FileNotFoundError("作业集不存在：" + code)
        old = read_job_selection(directory)
        new = {k: "" if v == code else v for k, v in old.items()}
        new["chain"] = {k: v for k, v in old["chain"].items() if v != code}
        if new != old:
            _write_job_json(directory / CURRENT_FILE, new)
        try:
            path.unlink()
        except OSError:
            if new != old:
                _write_job_json(directory / CURRENT_FILE, old)
            raise
        return old["code"] == code


def update_job_selection(jobs_dir, changes):
    """切换当前文件不能清空作业链，反之亦然。"""
    if not isinstance(changes, dict):
        raise ValueError("作业链参数错误")
    if set(changes) == {"code"}:
        codes = [changes["code"]]
    elif set(changes) == {"chain", "fallback"} and isinstance(changes["chain"], dict):
        chain = changes["chain"]
        if chain.keys() - _world_names():
            raise ValueError("作业链包含未知世界")
        codes = [*chain.values(), changes["fallback"]]
    else:
        # 模型：GPT-6，思考强度：未知。保持 fallback 存储字段，提示与界面统一。
        raise ValueError("请提交当前作业集或完整的作业链和默认作业集选择")
    directory = Path(jobs_dir)
    with _JOB_WRITE_LOCK:
        for code in codes:
            if code == "":
                continue
            if not valid_job_code(code):
                raise ValueError("作业集代码不合法")
            if not (directory / f"{code}.json").is_file():
                raise FileNotFoundError("作业集不存在：" + code)
        selection = read_job_selection(directory)
        selection.update(changes)
        _write_job_json(directory / CURRENT_FILE, selection)


def read_current_code(jobs_dir: Optional[Path] = None) -> str:
    try:
        return read_job_selection(jobs_dir)["code"]
    except JobSetError:
        return ""


def load_jobset(
    code: Optional[str] = None,
    jobs_dir: Optional[Path] = None,
    *,
    world: str = "",
) -> JobSet:
    """载入作业集。

    优先使用显式代码，否则按世界、默认、当前编辑的本地作业集依次选择。
    """
    # 未显式指定目录时，先确保历史布局的数据已迁移到新位置。
    # 放在这里而不是模块导入期：agent 进程可能先于网页端启动。
    if jobs_dir is None:
        try:
            migrate_legacy_jobs()
        except Exception:
            pass

    d = Path(jobs_dir) if jobs_dir else DEFAULT_JOBS_DIR
    if not d.is_dir():
        # ★ 作业集目录是用户数据目录（不在任何发行包里），第一次跑时可能整个
        #   不存在 —— 这里自动补上，让后续报「没有作业集」的可操作错误，
        #   而不是一句「目录不存在」把任务直接打死。
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            raise JobSetError(f"作业集目录不存在且无法创建：{d}")
        # 模型：GPT-6，思考强度：未知。首次启动时提示任务和编辑器中的作业链入口。
        raise JobSetError(
            f"已创建空的作业集目录 {d}\n"
            "请先选「编辑作业集」启动任务，在编辑器顶部点击「配置作业链」导入或分配作业集。"
        )

    # 模型：GPT-6，思考强度：未知。文件被外部移走时允许回退，已存在但内容损坏时仍报告原错误。
    code = (code or "").strip()
    source = "指定"
    if not code:
        selection = read_job_selection(d)
        for label, candidate in (("世界", selection["chain"].get(job_world(world))),
                                 ("默认", selection["fallback"]), ("当前", selection["code"])):
            if candidate and (d / f"{candidate}.json").is_file():
                code, source = candidate, label
                break
    if not code:
        raise JobSetError("没有可用作业集，请在编辑器顶部点击「配置作业链」指定默认作业集，或保存当前作业集")

    # 防目录穿越：code 只允许文件名安全字符
    if any(c in code for c in ("/", "\\", "..")):
        raise JobSetError(f"非法作业集代码：{code!r}")

    path = d / f"{code}.json"
    if not path.exists():
        raise JobSetError(f"作业集文件不存在：{path}")

    job = JobSet(_read_json(path), code=code, source=path)
    job.selection_source = source
    return job


def pick_table(level: int, jobset: JobSet) -> Table:
    """模块级便捷函数：等价于 jobset.pick_table(level)。"""
    return jobset.pick_table(level)

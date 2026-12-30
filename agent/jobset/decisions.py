"""无尽的换表、重选阵容与编队补位规则。只读取本轮输入，不持有设备或任务状态。"""

from __future__ import annotations

from typing import Any, Optional, Tuple


# 卡槽数：不足 8 个正赛就开不了（用户实测口径）
PLANT_SLOT_COUNT = 8


def plan_decision(training: bool, used: Optional[int], table_index: int) -> Tuple[bool, str]:
    """局外换阵的判断（纯函数，便于离线自测）。

    参数
    ----
    training    : 是不是训练模式（true = 每关都重选阵容）
    used        : 当前**已注入**的是第几张表（0 起）；None = 没有记录
    table_index : 计数器算出来本关**该用**第几张表（0 起）

    返回 (need, reason)
    """
    if training:
        # 训练模式：每关都重选（用户要求「无论如何都点一次清空卡牌换阵」）
        return True, "训练模式：每关都重选阵容"
    if used is None:
        # 没有「已注入表」的记录 —— 说明 JobSetLoad 没跑到。
        # 保守起见换一次：宁多重选一次，也别用错阵容开打。
        return True, "无已注入表记录，保守换阵"
    if used != table_index:
        return True, f"表{used + 1} -> 表{table_index + 1}"
    return False, f"沿用表{table_index + 1}"


def lineup_gate_adjust(training: bool, need: bool, table: Any,
                       upcoming_boss: bool, cur_sig,
                       cur_is_boss: Optional[bool] = None,
                       ) -> Tuple[bool, Optional[str]]:
    """阵容维度修正闸门判断（纯函数，便于离线自测）。

    闸门原来只看「表变没变」（plan_decision）。一张表有普通/boss 两套阵容后：

        · 表没变，但下一关形态的阵容 ≠ 当前生效阵容（boss 单独配卡/编队）
          -> 按「变化」走：清空卡牌重选；
        · 表变了，但阵容 == 当前生效阵容 -> 按「未变」走：
          跳过清空/选卡/编队直接开打，只换种植链（compiled 照表切换）。

    训练模式每关必重选（用户设定），不做任何修正。

    签名已知时，按本关实际使用的阵容比较。普通关与 boss 关可以共用阵容。
    签名未知时，进入 boss 关或刚从 boss 关返回普通关都保守重选。

    返回 (need, 修正原因 or None)。
    """
    if training:
        return need, None
    if cur_sig is None:
        if upcoming_boss:
            return True, "阵容签名未知 + boss 关 -> 保守重选 boss 卡组"
        if cur_is_boss:
            return True, "阵容签名未知 + boss 后首关 -> 保守重选普通关卡组"
        return need, None
    target_sig = table.lineup_sig(upcoming_boss)
    if need and cur_sig == target_sig:
        return False, "表切换但阵容相同 -> 跳过清空/选卡，直接开打"
    if not need and cur_sig != target_sig:
        return True, ("阵容与当前生效阵容不同（"
                      + ("boss 关" if upcoming_boss else "普通关")
                      + "配置）-> 重新选卡")
    return need, None


def need_plant_fill(table, is_boss: bool) -> bool:
    """这张表在当前关别下要不要「编队选完再切回植物界面补位」。

    ★ 判定（2026-11-25 修正，用户定）：**数「槽位棋盘」（`slots`）里有几个植物，
      满 8 个就不补，不足 8 个才补**。与「是不是编队模式」无关。

    ⚠️ 原来读的是 `eff_plants()`（= `lineup.plants`，**选卡列表**），那是错的：
      用编队时 `lineup.plants` 本来就是空的（植物由游戏内编队提供），
      于是「槽位里明明 8 个植物都满了」也会被判成「不足 8」-> 每次都白跑一遍补位。
      （用户 2026-11-25 实测：表2 `lineup.plants=[]` 但 `slots` 有 8 个植物）

    ★ 为什么不看游戏画面：槽位数是作业集里的已知数据（`slots` 就是那 8 格棋盘），
      正赛只要求「卡槽满 8 格」，所以配了几个是确定的，不需要识别。
    ★ 只在**编队终点**接补位链（`NODE_SQUAD_PICK.next`），选卡模式不受影响。
    ★ 2026-12-06（隐患 R1）：改成数 `table.eff_slots(is_boss)` ——
      boss 关要叠加 `bossSlots` 覆盖层（没写=沿用、`null`=删掉），
      原来一律数普通关 `slots`，boss 关会判反（该补的不补 / 不该补的白跑）。
    """
    n = slot_plant_count(table, is_boss)
    if n < 0:                                  # 自测桩 / 旧 Table 对象
        return False
    return n < PLANT_SLOT_COUNT


def slot_plant_count(table, is_boss: bool = False) -> int:
    """本关别槽位棋盘里有几个植物（判定/日志共用，单一口径）。

    ★ 2026-12-06：走 `table.eff_slots(is_boss)` —— boss 关叠加 `bossSlots` 覆盖层。
      旧 Table 对象（自测桩）没有这个方法时退回 `slots`，行为与改动前一致。
    """
    try:
        eff = getattr(table, "eff_slots", None)
        if callable(eff):
            slots = eff(bool(is_boss)) or {}
        else:
            slots = getattr(table, "slots", None) or {}
    except Exception:
        return -1
    return sum(1 for _k, _v in slots.items() if _v and str(_v).strip())

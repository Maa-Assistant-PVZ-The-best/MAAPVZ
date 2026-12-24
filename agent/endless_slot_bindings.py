"""Single-ranked-battle binding of authored slot symbols to verified card positions."""
import re

_NUM = "一二三四五六七八"
_TOKEN = re.compile(r"种植物_初始化_第([一二三四五六七八])个槽位(?!\w)")
_binding = None


def used_slots(dsl):
    return {str(_NUM.index(x) + 1) for x in _TOKEN.findall(dsl)}


def commit(task_id, nodes, slots):
    global _binding
    _binding = (task_id, dict(nodes), dict(slots)) if task_id and slots else None


def apply(task_id, node, dsl):
    if not _binding or not task_id or task_id != _binding[0] or not used_slots(dsl):
        return dsl
    _, nodes, slots = _binding
    # No implicit fallback to logical coordinates while a remapped battle is armed.
    if nodes.get(node) != dsl or not used_slots(dsl) <= slots.keys():
        return None
    return _TOKEN.sub(lambda m: "种植物_初始化_第"
                      + _NUM[int(slots[str(_NUM.index(m[1]) + 1)]) - 1]
                      + "个槽位", dsl)

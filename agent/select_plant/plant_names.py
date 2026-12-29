# -*- coding: utf-8 -*-
"""植物 OCR 名称规则表与全字匹配工具。

按植物名登记「原字符/字符组合 -> 可能误识别成的写法」，规则只对登记过的植物生效。
多个植物共用同一套规则时可以合并成元组键：

    ("瓷砖萝卜", "白萝卜"): {"萝": ["夢"], "卜": ["|", ""]}

表示 OCR 可能把「萝」读成「夢」，把「卜」读成「|」或直接漏掉（空字符串）。
未登记规则时仍要求归一化后全字相等，不做包含匹配。
"""
# 模型：GPT-6，思考强度：未知。自动打关和无尽选卡共用同一份 OCR 规则表。
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Mapping, Set, Tuple, Union


# ★ OCR 误识别规则表（可扩展）
#   键：植物正名，或多个正名组成的元组（共用右侧规则）；
#   值：{原字符/字符组合: [可能误识别成的写法, ...]}。
#   空字符串 "" 表示该字符组合没有被 OCR 识别出来；支持多字符组合整体漏识/误识。
#   同一植物可以出现在多个条目里，适用规则会自动合并。
PlantRuleKey = Union[str, Tuple[str, ...]]
PLANT_OCR_RULES: Dict[PlantRuleKey, Dict[str, List[str]]] = {
    ("瓷砖萝卜", "胡萝卜导弹车", "捣蛋萝卜", "复活萝卜", "白萝卜"): {"萝": ["夢"], "卜": ["|", ""]},
    ("菠萝蜜", "旋转菠萝"): {"萝": ["夢"]},
    # 实测错名：黄金蓓蕾 -> 黃金蓓蕾
    ("伏僵塔黄", "蛮族大黄", "黄油毛茛", "小黄梨", "脉冲黄桃", "黄金蓓蕾", "黄金叶"): {"黄": ["黃"]},
    "黄油毛茛": {"茛": ["莨"]},
    "毁灭菇": {"毁": ["毀"]},
    "槲寄冰仙子": {"槲寄": [""]},
    ("僵尸豆荚", "暗影荚兰", "吹风荚兰", "豌豆荚"): {"荚": ["英"]},
}


def register_plant_rule(plant_name: str, source: str, *replacements: str) -> None:
    """给指定植物单独追加一条 OCR 规则，不影响共用规则组的其他植物。"""
    plant = str(plant_name).strip()
    src = str(source)
    if not plant or not src:
        raise ValueError("植物名和原字符组合都不能为空")
    bucket = PLANT_OCR_RULES.get(plant)
    if not isinstance(bucket, dict):
        bucket = {}
        PLANT_OCR_RULES[plant] = bucket
    choices = bucket.setdefault(src, [])
    for replacement in replacements:
        replacement = str(replacement)
        if replacement not in choices:
            choices.append(replacement)


_OCR_NOISE = ("装扮效果", "植物家族效果")
# OCR 归一化口径：去掉详情标题里的杂质文字与常见标点；保留 "|" 供规则表表示误识别字符。
_PUNCT_RE = re.compile(r"[。.;,，；:：！!？?·、\"'“”‘’()（）\[\]【】<>《》x×X*+]+")
# 只允许名称后面粘等级尾巴（如 豌豆射手3 / 瓷砖萝3 / 豌豆射手3阶）。
_GRADE_TAIL_RE = re.compile(r"(?:\d+(?:级|阶)?|级|阶)$")


def normalize_plant_name(text: Any) -> str:
    """去掉空白、装扮/家族效果字样与常见 OCR 标点后转小写；不改变植物全名。"""
    s = str(text or "")
    for noise in _OCR_NOISE:
        s = s.replace(noise, "")
    s = re.sub(r"\s+", "", s)
    s = _PUNCT_RE.sub("", s)
    return s.lower()


def _split_grade_tail(normalized: str) -> Tuple[str, str]:
    m = _GRADE_TAIL_RE.search(normalized)
    if not m:
        return normalized, ""
    return normalized[:m.start()], m.group(0)


def _normalized_rules(rules: Mapping[str, Iterable[str]]) -> Dict[str, Tuple[str, ...]]:
    """把规则中的原字符/替换写法规范化，空字符串保留为「漏识」。"""
    out: Dict[str, Set[str]] = {}
    for source, replacements in rules.items():
        src = normalize_plant_name(source)
        if not src:
            continue
        if isinstance(replacements, str):
            replacements = (replacements,)
        bucket = out.setdefault(src, set())
        for replacement in replacements:
            bucket.add(normalize_plant_name(replacement))
    return {src: tuple(sorted(values)) for src, values in out.items()}


def _expand_ocr_variants(canonical: str, rules: Mapping[str, Iterable[str]]) -> Set[str]:
    """枚举把名称中若干规则片段替换为对应误识别写法后的所有结果（含原名称）。"""
    text = normalize_plant_name(canonical)
    normalized_rules = _normalized_rules(rules)
    variants: Set[str] = set()

    def walk(pos: int, out: str) -> None:
        if pos == len(text):
            if out:
                variants.add(out)
            return
        # 保留原字符
        walk(pos + 1, out + text[pos])
        # 命中某个字符组合 -> 替换为登记的可能写法（含空字符串）
        for source, replacements in normalized_rules.items():
            if text.startswith(source, pos):
                for replacement in replacements:
                    walk(pos + len(source), out + replacement)

    walk(0, "")
    return variants


def _rule_plants(key: PlantRuleKey) -> Tuple[str, ...]:
    if isinstance(key, str):
        return (key,)
    return tuple(str(name) for name in key)


def _rules_by_plant() -> Dict[str, Dict[str, List[str]]]:
    """展开元组键，并按植物合并各自适用的全部规则。"""
    merged: Dict[str, Dict[str, List[str]]] = {}
    for key, rules in PLANT_OCR_RULES.items():
        for plant in _rule_plants(key):
            if not plant:
                continue
            dst = merged.setdefault(plant, {})
            for source, replacements in rules.items():
                choices = (replacements,) if isinstance(replacements, str) else replacements
                bucket = dst.setdefault(source, [])
                for replacement in choices:
                    if replacement not in bucket:
                        bucket.append(replacement)
    return merged


def _plant_variant_sets() -> Dict[str, Set[str]]:
    """每株登记植物各自允许的 OCR 写法集合（共用规则组的植物仍是独立集合）。"""
    out: Dict[str, Set[str]] = {}
    for plant, rules in _rules_by_plant().items():
        variants = _expand_ocr_variants(plant, rules)
        if variants:
            out[plant] = variants
    return out


def plant_name_variants(name: Any) -> Tuple[str, ...]:
    """返回 name 所属规则组的所有可能 OCR 写法（正名在前）；未登记时返回归一化名。"""
    base, _tail = _split_grade_tail(normalize_plant_name(name))
    if not base:
        return ()
    for canonical, variants in _plant_variant_sets().items():
        if base in variants:
            first = normalize_plant_name(canonical)
            return (first, *sorted(variants - {first}))
    return (base,)


def plant_name_matches(ocr_text: Any, expected: Any) -> bool:
    """OCR 标题与期望植物名是否匹配：归一化后全字相等，或命中该植物登记的 OCR 规则。"""
    title, _title_tail = _split_grade_tail(normalize_plant_name(ocr_text))
    expected_base, _expected_tail = _split_grade_tail(normalize_plant_name(expected))
    if not title or not expected_base:
        return False
    matched_rule = False
    for variants in _plant_variant_sets().values():
        if expected_base in variants:
            matched_rule = True
            if title in variants:
                return True
    if matched_rule:
        return False
    return title == expected_base

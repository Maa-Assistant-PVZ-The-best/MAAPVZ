"""L4 Platform Resource Adapter: ReferenceSpace -> FrameSpace pipeline overrides & geometry audit."""
from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ios.calibration import measured, reusable, scene_overrides, search_regions
from ios.geometry import (
    AnchorStrategy,
    CoordSpace,
    LayoutProvider,
    Point,
    Rect,
    Size,
    TransformContext,
    point_transform,
    rect_transform,
)

HERE = Path(__file__).resolve().parent
DEFAULT_PLATFORM_GUARD = HERE / "profiles" / "platform.json"
DEFAULT_IOS_RESOURCES = HERE / "resources"

GEOMETRY_CATEGORIES = (
    "roi",
    "target",
    "target_offset",
    "roi_offset",
    "swipe_begin",
    "swipe_end",
    "multiswipe",
    "custom_action_param",
    "batch_swipe_dsl",
    "agent_dynamic_override",
    "compiled_jobset_geometry",
    "guard_roi",
)


def _strip_json_comments(text: str) -> str:
    """Remove // and /* */ comments outside string literals for audit reading."""
    out: List[str] = []
    i = 0
    n = len(text)
    in_str = False
    esc = False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] not in ("\r", "\n"):
                i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _loads_jsonc(text: str) -> Any:
    """Parse JSONC (//, /* */ comments + trailing commas)."""
    cleaned = _strip_json_comments(text)
    cleaned = re.sub(r",(\s*[}\]])", r"\1", cleaned)
    return json.loads(cleaned)


def audit_pipeline_geometry(pipeline_dir: Path) -> Dict[str, Any]:
    """Audit Android/iOS pipeline JSON files for fixed geometry & custom action params."""
    counts: Dict[str, int] = {k: 0 for k in GEOMETRY_CATEGORIES}
    samples: Dict[str, List[str]] = {k: [] for k in GEOMETRY_CATEGORIES}

    def _record(cat: str, node: str) -> None:
        counts[cat] += 1
        if len(samples[cat]) < 8 and node not in samples[cat]:
            samples[cat].append(node)

    for path in sorted(Path(pipeline_dir).rglob("*.json")):
        try:
            data = json.loads(_strip_json_comments(path.read_text(encoding="utf-8")))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        for node_name, body in data.items():
            if not isinstance(body, dict):
                continue
            if isinstance(body.get("roi"), list) and len(body["roi"]) == 4:
                _record("roi", node_name)
            if isinstance(body.get("target"), list) and len(body["target"]) >= 2:
                _record("target", node_name)
            if "target_offset" in body:
                _record("target_offset", node_name)
            if "roi_offset" in body:
                _record("roi_offset", node_name)
            if isinstance(body.get("begin"), list):
                _record("swipe_begin", node_name)
            if isinstance(body.get("end"), list):
                _record("swipe_end", node_name)
            if isinstance(body.get("swipes"), list):
                _record("multiswipe", node_name)
            cap = body.get("custom_action_param")
            if cap is not None:
                _record("custom_action_param", node_name)
                if isinstance(cap, str) and (
                    "guard:" in cap or "roi:" in cap or "swipe:" in cap or "click:" in cap
                ):
                    _record("batch_swipe_dsl", node_name)
                    if "guard:" in cap:
                        _record("guard_roi", node_name)

    return {"counts": counts, "samples": samples}


class ResourceAdapter:
    """Builds FrameSpace pipeline overrides from iOS safety guards and ReferenceSpace overrides."""

    def __init__(
        self,
        platform_guard_path: Optional[Path] = None,
        ios_resources_dir: Optional[Path] = None,
    ) -> None:
        self.platform_guard_path = Path(platform_guard_path or DEFAULT_PLATFORM_GUARD)
        self.ios_resources_dir = Path(ios_resources_dir or DEFAULT_IOS_RESOURCES)
        self.platform_guard: Dict[str, Any] = {}
        if self.platform_guard_path.is_file():
            self.platform_guard = json.loads(
                self.platform_guard_path.read_text(encoding="utf-8")
            )

    def _translate_node(self, body: Dict[str, Any], ctx: TransformContext) -> Dict[str, Any]:
        out = deepcopy(body)
        strat = AnchorStrategy(str(out.pop("_ios_strategy", "relative")))
        target_strat_raw = out.pop("_ios_target_strategy", None)
        target_strat = AnchorStrategy(str(target_strat_raw)) if target_strat_raw else strat
        # Do NOT translate target_offset or roi_offset — they are relative offsets, not absolute boxes.
        if isinstance(out.get("roi"), list) and len(out["roi"]) == 4:
            x, y, w, h = out["roi"]
            r = rect_transform(
                Rect(float(x), float(y), float(w), float(h), CoordSpace.REFERENCE),
                CoordSpace.FRAME,
                ctx,
                strategy=strat,
            )
            out["roi"] = list(r.as_int_tuple())
        if isinstance(out.get("target"), list):
            t = out["target"]
            if len(t) == 4:
                r = rect_transform(
                    Rect(float(t[0]), float(t[1]), float(t[2]), float(t[3]), CoordSpace.REFERENCE),
                    CoordSpace.FRAME,
                    ctx,
                    strategy=target_strat,
                )
                out["target"] = list(r.as_int_tuple())
            elif len(t) == 2:
                p = point_transform(
                    Point(float(t[0]), float(t[1]), CoordSpace.REFERENCE),
                    CoordSpace.FRAME,
                    ctx,
                    strategy=target_strat,
                )
                out["target"] = list(p.as_int_tuple())
        def _translate_geom(val: Any) -> Any:
            if isinstance(val, list) and len(val) == 4 and all(isinstance(v, (int, float)) for v in val):
                r = rect_transform(
                    Rect(float(val[0]), float(val[1]), float(val[2]), float(val[3]), CoordSpace.REFERENCE),
                    CoordSpace.FRAME,
                    ctx,
                    strategy=strat,
                )
                return list(r.as_int_tuple())
            if isinstance(val, list) and len(val) >= 2 and all(isinstance(v, (int, float)) for v in val[:2]):
                p = point_transform(
                    Point(float(val[0]), float(val[1]), CoordSpace.REFERENCE),
                    CoordSpace.FRAME,
                    ctx,
                    strategy=strat,
                )
                return list(p.as_int_tuple())
            return val

        if isinstance(out.get("begin"), list):
            out["begin"] = _translate_geom(out["begin"])
        if isinstance(out.get("end"), list):
            if out["end"] and isinstance(out["end"][0], list):
                out["end"] = [_translate_geom(item) for item in out["end"]]
            else:
                out["end"] = _translate_geom(out["end"])
        if isinstance(out.get("swipes"), list):
            new_swipes = []
            for sw in out["swipes"]:
                if isinstance(sw, dict):
                    sw_copy = deepcopy(sw)
                    if isinstance(sw_copy.get("begin"), list):
                        sw_copy["begin"] = _translate_geom(sw_copy["begin"])
                    if isinstance(sw_copy.get("end"), list):
                        if sw_copy["end"] and isinstance(sw_copy["end"][0], list):
                            sw_copy["end"] = [_translate_geom(item) for item in sw_copy["end"]]
                        else:
                            sw_copy["end"] = _translate_geom(sw_copy["end"])
                    new_swipes.append(sw_copy)
                else:
                    new_swipes.append(sw)
            out["swipes"] = new_swipes
        for sub_key in ("all_of", "any_of"):
            if isinstance(out.get(sub_key), list):
                new_subs = []
                for item in out[sub_key]:
                    if isinstance(item, dict):
                        sub_item = dict(item)
                        sub_item.setdefault("_ios_strategy", strat.value)
                        new_subs.append(self._translate_node(sub_item, ctx))
                    else:
                        new_subs.append(item)
                out[sub_key] = new_subs
        return out

    def translate_override_map(
        self,
        raw_overrides: Dict[str, Any],
        frame_size: Size,
        ref_size: Size = Size(1558, 720),
        content_rect: Optional[Rect] = None,
    ) -> Dict[str, Any]:
        ctx = TransformContext(
            frame_size=frame_size,
            ref_size=ref_size,
            content_rect=content_rect,
            validate_bounds=False,
        )
        translated: Dict[str, Any] = {}
        for node, fields in raw_overrides.items():
            if isinstance(fields, dict):
                translated[node] = self._translate_node(fields, ctx)
        return translated

    def build_overrides(
        self,
        frame_size: Size,
        ref_size: Size = Size(1558, 720),
        content_rect: Optional[Rect] = None,
    ) -> Dict[str, Any]:
        merged = {}
        # 2. Independent iOS pipeline overrides
        pipe_dir = self.ios_resources_dir / "pipeline"
        if pipe_dir.is_dir():
            for p in sorted(pipe_dir.glob("*.json")):
                if p.name.startswith("projected_"):
                    continue  # draft geometry, never calibration evidence
                data = _loads_jsonc(p.read_text(encoding="utf-8"))
                translated = self.translate_override_map(
                    data, frame_size, ref_size=ref_size, content_rect=content_rect
                )
                for node, fields in translated.items():
                    merged.setdefault(node, {}).update(fields)
        # Platform restrictions always take precedence over calibrated fields.
        for name, fields in self.translate_override_map(
                self.platform_guard, frame_size, ref_size, content_rect).items():
            merged.setdefault(name, {}).update(fields)
        return merged

    def task_overrides(self, android_nodes, frame_size, *, ranked_trial=False):
        """Reuse authored nodes. Translate only missing geometry, never option values."""
        overrides = self.build_overrides(frame_size)
        evidence = measured(android_nodes, frame_size)
        reference = evidence if frame_size == Size(1558, 720) else measured(android_nodes, Size(1558, 720))
        mapped, self.mapping_basis, self.nested_rois = scene_overrides(android_nodes, frame_size, reference)
        # Explicit scene mappings may run before physical validation. Local
        # measurements win, and controller restrictions always take precedence.
        for name, update in mapped.items():
            if name not in self.platform_guard:
                overrides.setdefault(name, {}).update(update)
        self.blocked_fields = {}
        authored = self.audit_task_overrides(list(android_nodes), android_nodes, overrides)
        missing = {item["node"]: item["missing_fields"] for item in authored}
        # Legacy projections below remain useful as inspector previews only.
        ctx = TransformContext(frame_size=frame_size, ref_size=Size(1280, 720), validate_bounds=False)
        for name, source in android_nodes.items():
            body = source["body"]
            dst = overrides.get(name, {})
            if dst.get("enabled") is False:
                continue
            # Legacy OffsetClick carries fixed device coordinates inside the
            # custom action. A translated target=True is not a coordinate map.
            action = body.get("action")
            params = action.get("param", {}) if isinstance(action, dict) else body
            if params.get("custom_action") in {"OffsetClick_x", "OffsetClick_y"}:
                custom = dst.get("action", {})
                param = custom.get("param", {}) if isinstance(custom, dict) else dst
                anchored = param.get("custom_action_param", {})
                if not isinstance(anchored, dict) or not {"initial_x", "initial_y"} <= anchored.keys():
                    self.blocked_fields[name] = ["custom_action_param.initial_x", "custom_action_param.initial_y"]
                    continue
            if name in evidence or name in reference:
                if name in self.platform_guard:
                    raise ValueError(f"校准不能修改平台限制 {name}")
                calibrated = overrides.setdefault(name, {})
                if name in evidence:
                    calibrated.update(evidence[name])
                if name in {"埃及1_滑动", "埃及1_滑回最顶上"}:
                    # The original expected text has no explicit recognizer.
                    # Require the selection header before every measured drag.
                    calibrated.update(recognition="OCR", expected=body["expected"], duration=350, repeat=1)
                elif name in {"导航_滑动寻找星系", "自动打关_切换神器_翻页", "功夫13_神器滑动",
                              "自动打关_滑回起点", "自动打关_寻找关卡_滑动"}:
                    calibrated.update(duration=350, end_hold=0)
                elif name == "创意庭院_创建关卡_滑动":
                    # Single measured swipe, then let the original next check for +.
                    calibrated.update(duration=350, repeat=1)
                elif name == "创意庭院_选择砸罐子_确定":
                    # OCR alone also matches disabled 确定. Require both the
                    # enabled button and the lime check on the vase tile.
                    # Tile center is anchored to the 720p modal center.
                    box = calibrated.pop("roi")
                    tick = [frame_size.w // 2 - 31, 405, 61, 53]
                    calibrated.update(recognition="And", all_of=[
                        {"recognition": "OCR", "expected": body["expected"], "roi": box},
                        {"recognition": "ColorMatch", "roi": box, "lower": [20, 175, 20],
                         "upper": [135, 255, 135], "count": 500},
                        {"recognition": "ColorMatch", "roi": tick, "lower": [0, 180, 0],
                         "upper": [193, 255, 193], "count": 500},
                    ])
                continue
            if name in mapped and name not in missing:
                continue
            if not dst and reusable(body):
                overrides[name] = search_regions(body, frame_size)
                continue
            fields = missing.get(name, [])
            if fields and dst.get("action", body.get("action")) in ("Click", "Swipe", "MultiSwipe", "LongPress"):
                if (set(fields) - {"roi"} or body.get("recognition", "DirectHit") == "DirectHit"
                        or "target_offset" in body):
                    self.blocked_fields[name] = fields
            # Native panels are centered at fixed height. Full-width strips and
            # scrolls use the same relative transform as the existing iOS resources.
            for key in ("roi", "target", "begin", "end", "swipes"):
                val = body.get(key)
                if key in dst or not isinstance(val, list) or not val:
                    continue
                if key == "roi" and ("all_of" in dst or "any_of" in dst):
                    continue
                # A projected gesture without an image match cannot be validated.
                # Leave it visible to the runtime safety gate until calibrated.
                if key != "roi" and body.get("recognition", "DirectHit") == "DirectHit":
                    continue
                center = (frame_size.w >= 1280 and key in ("roi", "target")
                          and len(val) in (2, 4) and isinstance(val[0], int)
                          and (len(val) == 2 or 0 < val[2] < 1000))
                geom = {key: val, "_ios_strategy": "center" if center else "relative"}
                overrides.setdefault(name, {}).update(self._translate_node(geom, ctx))
            for key in ("recognition", "action"):
                part = body.get(key)
                if not isinstance(part, dict) or key in dst:
                    continue
                param = part.get("param", {})
                geom = {k: v for k, v in param.items()
                        if k in ("roi", "target", "begin", "end", "swipes") and isinstance(v, list)}
                if geom:
                    translated = self._translate_node(geom, ctx)
                    if key == "recognition" and name in self.nested_rois:
                        translated["roi"] = self.nested_rois[name]
                    overrides.setdefault(name, {})[key] = {"param": translated}
        # Keep round ranges, checkboxes and next lists owned by PI. Anchor
        # round OCR to the counter so 15/20 cannot also trigger round five.
        for name in ("识别第5回合", "识别第6及以上回合", "识别第7回合"):
            if name in android_nodes:
                checks = deepcopy(android_nodes[name]["body"]["any_of"])
                for check in checks:
                    check["expected"] = ["^" + re.escape(v) + "(回合)?$" for v in check["expected"]]
                    check["roi"] = [round(frame_size.w * 975/1558), 362,
                                    round(frame_size.w * 178/1558), 54]
                overrides.setdefault(name, {})["any_of"] = checks

        # The Android day probe enters a fight with a sunflower and restarts.
        # Read the checkpoint on the map instead. Both palaces share the dialog,
        # but retain separate anchors, original SelectPlants nodes and PI options.
        for index in (1, 2):
            palace = f"地宫{index}"
            prefix = palace + "无尽_"
            mode = prefix + "无尽模式"
            if mode not in android_nodes:
                continue
            confirm = mode + ("_继续" if index == 1 else "_确定")
            key = "iOS_" + palace + "_选阵"
            clear = overrides[prefix + "检查天数_清空卡牌"]["roi"]
            start = overrides[prefix + "检查天数_开始战斗"]["roi"]
            stage = prefix + "识别_开始战斗"
            # Classify only after the actual enter dialog appears. Unknown
            # progress keeps the equipped deck instead of guessing a phase.
            prompt = "iOS_地宫_进入提示"
            selection = LayoutProvider().resolve(frame_size, "selection")
            first_card = selection.rois_frame["selection_deck_slot_1"].as_int_tuple()
            branches = []
            for phase, pattern, route in (
                ("后期", "[2-9]|[1-9][0-9]+", prefix + "切换配置"),
                ("前期", "[01]", prefix + "第一关_清空卡牌"),
            ):
                name = key + "_" + phase
                branches.append(name)
                overrides[name] = {
                    "recognition": "And", "all_of": [prompt, {
                        "recognition": "OCR", "only_rec": phase == "前期",
                        "roi": overrides["iOS_地宫_返回地图"]["roi"],
                        "expected": [f"^当前进度[：:]({pattern})关$"]}],
                    "anchor": {key: route}, "next": [confirm], "post_delay": 0,
                }
            overrides[mode].update(next=branches + [confirm, mode], anchor={key: stage})
            if index == 1 and frame_size == Size(1558, 720):
                # Task rewards and the shop leave both the checkpoint and
                # mode text readable behind their modal shade. Require the
                # unobstructed map, not another tap through an open dialog.
                overrides[mode].update(recognition="And", box_index=0, all_of=[
                    {"recognition": "OCR", "roi": overrides[mode]["roi"],
                     "expected": android_nodes[mode]["body"]["expected"]},
                    "iOS_地宫_返回地图",
                    {"recognition": "ColorMatch", "roi": [92, 6, 69, 56],
                     "lower": [196, 149, 0], "upper": [255, 255, 129], "count": 245},
                    {"recognition": "ColorMatch", "roi": [690, 294, 184, 132],
                     "lower": [0, 117, 137], "upper": [99, 255, 255], "count": 7200},
                ])
            overrides[confirm].update(recognition="And", all_of=[
                {"recognition": "OCR", "expected": ["^确定$"], "roi": overrides[confirm]["roi"]},
                prompt])
            overrides[prefix + "检查天数_清空卡牌"]["action"] = "DoNothing"
            overrides[palace + "_任务开始_重置锁存"] = {"next": ["[Anchor]" + key, stage]}
            overrides[prefix + "切换配置"] = {"roi": clear}
            overrides[prefix + "第一关_清空卡牌"].update(roi=clear, target_offset=[0, 0, 0, 0])
            overrides[prefix + "第一关_寻找植物"] = {"next": [stage]}
            overrides[stage] = {"roi": start}
            # If speed is already active the normal-speed icon is absent.
            overrides[palace + "_后期_判断是否可以加速"] = {
                "next": [prefix + "加速", palace + "_后期_检查卡组是否为后期"]}
            if index == 2:
                overrides[prefix + "第一关_开始战斗"]["roi"] = start
            for suffix in ("第一天", "第二天", "第三天及其以上"):
                item = palace + "_" + suffix
                branch = overrides.setdefault(item, {})
                if suffix != "第三天及其以上":
                    branch["roi"] = overrides["通用_识别天数"]["roi"]
                    branch["color_filter"] = "通用_过滤文字颜色"

            for item, source in android_nodes.items():
                if not item.startswith(palace) or "/secret_realm/" not in source["source_file"].casefold():
                    continue
                body = source["body"]
                edges = body.get("next", [])
                if "通用_重开_暂停" in edges:
                    overrides.setdefault(item, {})["next"] = [v for v in edges if v != "通用_重开_暂停"]
                if item.endswith("检查卡组是否选完") or item.endswith("检查卡组是否为后期"):
                    overrides.setdefault(item, {})["roi"] = list(first_card)
                if body.get("custom_action") != "BatchSwipe":
                    continue
                # A map after a defeat must not immediately start another run.
                dst = overrides.setdefault(item, {})
                recognition = body.get("recognition", "DirectHit")
                if recognition == "DirectHit":
                    dst.update(recognition="And", all_of=["iOS_地宫_战斗中"])
                elif isinstance(recognition, dict) and recognition["type"] == "And":
                    checks = recognition["param"]["all_of"]
                    dst["recognition"] = {"param": {"all_of": ["iOS_地宫_战斗中", *checks]}}
                # PI selects the slot-eight route here (ranged or vine).
                if item == "地宫2_后期_组合动作_后期":
                    continue
                following = [v for v in edges if v != mode]
                if "_第2关_" in item:
                    following = [prefix + "切换配置" if v == prefix + "检查天数_开始战斗" else v
                                 for v in following]
                dst["next"] = ["iOS_地宫_返回地图", *following]

            # Each edge in the Android day/deck/speed dispatch costs another
            # USB frame. Resolve the phase and its deck together on the first
            # playable frame. Pause + deck alone ALSO match the card picker.
            opening = palace + "_开局_"
            hud = "iOS_地宫_战斗中"
            day_color = "通用_过滤文字颜色"
            exits = ["iOS_地宫_返回地图", stage, prefix + "结算"]
            choices = []
            for day, number in (("第一天", "第一关"), ("第二天", "第二关")):
                check = palace + "_" + number + "_检查卡组是否选完"
                choices.append(opening + day)
                overrides[opening + day] = {
                    "recognition": "And", "all_of": [hud, day_color, check, palace + "_" + day],
                    "anchor": android_nodes[palace + "_" + day]["body"]["anchor"],
                    "pre_delay": 0, "post_delay": 0,
                    "next": [*exits, *android_nodes[check]["body"]["next"]],
                }

            # Sweep once BEFORE speeding up. Keep all recurring collections
            # and the PI-selected slot-eight actions in their original nodes.
            late = palace + "_后期_检查卡组是否为后期"
            ready = palace + "_第三天及其以上"
            speed = prefix + "加速"
            after = [*exits, *android_nodes[late]["body"]["next"]]
            sweep = opening + "收阳光"
            boost = opening + "加速"
            choices.append(sweep)
            overrides[sweep] = {
                "recognition": "And",
                "all_of": [hud, day_color, late, "通用_识别天数", ready],
                "anchor": android_nodes[ready]["body"]["anchor"],
                "action": "Custom", "custom_action": "BatchSwipe",
                "custom_action_param": "multi:(" + ";".join(
                    f"{row}阳光起始点,{row}阳光终点,100" for row in range(1, 6)) + ")",
                "pre_delay": 0, "post_delay": 0, "next": [boost, *after],
            }
            overrides[boost] = {
                "recognition": "And", "box_index": 0,
                "all_of": [speed, hud, palace + "_后期_判断是否可以加速"],
                "action": "Click", "target_offset": android_nodes[speed]["body"].get(
                    "target_offset", [0, 0, 0, 0]),
                "pre_delay": 0, "post_delay": 0, "next": after,
            }
            if index == 1 and frame_size == Size(1558, 720):
                # A 95-placement cycle can take longer than a doubled-speed
                # phone round. Preserve the original gesture order and resume
                # offset, but let the formation grow at 1x before boss #10.
                # Only this speed latch changes; ge3 still selects the deck.
                latch = "地宫1_后期_判断是否可以加速"
                gate = deepcopy(android_nodes[latch]["body"]["recognition"])
                gate["param"]["custom_recognition_param"]["compare"] = ">=10"
                overrides[latch]["recognition"] = gate
                # The Android picker samples a board colour which is absent
                # on the iOS boss picker. The actual left health badge is
                # visible on the first playable boss frame instead.
                badge = "地宫1_开局_Boss血条"
                boss = "地宫1_开局_Boss"
                repair = boss + "守线"
                boss_tail = [*exits, repair]
                overrides[badge] = {"recognition": "TemplateMatch",
                                    "template": "endless/frame/boss/地宫之主.png",
                                    "roi": [262, 4, 57, 65], "threshold": 0.82}
                # A sword enrage is a damage deadline even on level 10.
                # Start all verified boss boards at normal speed and recheck
                # lanes frequently. The HUD and portrait, not a second title
                # OCR through flying sun, select this branch.
                overrides[boss] = {
                    "recognition": "And", "all_of": [hud, badge],
                    "action": "Custom", "custom_action": "BatchSwipe",
                    "custom_action_param": overrides[sweep]["custom_action_param"],
                    "next": boss_tail, "pre_delay": 0, "post_delay": 0,
                }
                title = deepcopy(android_nodes["通用_识别天数"]["body"])
                title = {k: title[k] for k in ("recognition", "only_rec", "replace", "color_filter")}
                # A moving sun in the "决战地宫" part of the title made 73
                # appear as 373 and 74 as 弘 on a fresh DayLatch. Keep the
                # inherited colour mask, read just 第…关 and normalise spaces.
                # Only this palace on the measured phone uses the smaller ROI.
                number = opening + "关数"
                title.update(roi=[1039, 73, 117, 44],
                             replace=[*title["replace"], [" ", ""]])
                overrides[number] = {**title, "expected": ["^第[1-9][0-9]{0,2}关$"],
                                     "action": "DoNothing"}
                for check in (ready, latch):
                    recog = deepcopy(overrides[check].get(
                        "recognition", android_nodes[check]["body"]["recognition"]))
                    recog["param"]["custom_recognition_param"]["recognition_name"] = number
                    overrides[check]["recognition"] = recog
                # The wide, unfiltered-by-pattern OCR remains the generic
                # presence check; use the digit crop only for number decisions.
                # The eighth card is not guaranteed. Use it while building
                # the deck or rebuilding after a boss, only with a lit icon.
                # TM_SQDIFF_NORMED: lower means *more* similar. A lit
                # golden bloom scores ~0.010 while a dark card must fail.
                bloom = sweep + "_蓓蕾可用"
                overrides[bloom] = {
                    "recognition": "TemplateMatch", "roi": [95, 575, 111, 80],
                    "template": "land_gong_two/阳光蓓蕾.png", "method": 1,
                    "threshold": 0.055, "action": "DoNothing",
                }
                overrides[sweep + "_开花"] = {
                    "recognition": "And",
                    "all_of": [bloom, {**title, "expected": ["第[3-9]关"]}],
                    "action": "DoNothing",
                }
                # For bosses the original 24-step batch was slower
                # than a breach. Recheck each freshly captured HUD at 1x.
                overrides[repair] = {
                    "recognition": "And", "all_of": [hud], "action": "Custom",
                    "custom_action": "BatchSwipe", "custom_action_param": "ios_palace_guard_v1",
                    "next": boss_tail, "pre_delay": 0, "post_delay": 0,
                    "rate_limit": 0, "timeout": 25000,
                }
                # The level-20 entrance can show the HUD before the
                # metered boss portrait and before coordinate anchors settle.
                # Never relax BatchSwipe's guard: after a refusal, recognise
                # a new frame and allow only one guarded sunflower sweep retry.
                retry = sweep + "_重识别"
                overrides[sweep]["next"].insert(0, boss)
                overrides[boost]["next"] = [boss, *after]
                overrides[retry] = deepcopy(overrides[sweep])
                overrides[retry].update(pre_delay=450, on_error=[])
                overrides[sweep]["on_error"] = [*exits, boss, retry]
                overrides[sweep]["timeout"] = 3500
                # The previous ordinary packet resumes at a saved cursor.
                # After a boss it can restart in column 3 with no economy and
                # both entrances open. On the very next board only, collect a
                # bloom and restore the two entrances before that cursor at 1x.
                rebuild = opening + "重建"
                restore = rebuild + "_后排"
                overrides[rebuild] = deepcopy(overrides[sweep])
                overrides[rebuild].update(
                    all_of=[hud, day_color, late,
                            {**title, "expected": ["第([1-9]1|1[0-4]1)关"]}],
                    next=[*exits, boss, restore],
                )
                recover = []
                for idx, col, row in (
                    (6, 1, 4), (7, 1, 2), (2, 1, 4), (2, 1, 2), (3, 5, 2),
                    (3, 5, 1), (6, 1, 2), (7, 1, 4), (2, 1, 4), (2, 1, 2),
                    (3, 5, 4), (2, 1, 3), (2, 1, 5), (2, 1, 1), (3, 5, 5),
                    (2, 1, 2), (2, 1, 4), (3, 6, 1), (3, 6, 5), (2, 1, 3),
                ):
                    src = "种植物_初始化_第" + "一二三四五六七八"[idx-1] + "个槽位"
                    recover.append(f"swipe:{src},种植物_初始化_格子{col}_{row},65")
                collect = overrides[sweep]["custom_action_param"]
                overrides[restore] = {
                    "recognition": "And", "all_of": [hud],
                    "action": "Custom", "custom_action": "BatchSwipe",
                    "custom_action_param": ("@0.06;" + collect + ";" + ";".join(recover)
                        + ";ref:地宫1无尽_识别_开始战斗;ref:地宫1无尽_结算;every:5;fixed:5:" + collect),
                    "pre_delay": 0, "post_delay": 0, "next": after,
                }
                choices.insert(choices.index(sweep), rebuild)
                choices.insert(0, boss)
            for suffix in ("检查天数_开始战斗", "点击开始战斗"):
                overrides[prefix + suffix].update(next=[*choices, exits[0]], post_delay=0)
        # Day 1 has no inherited formation. One card cannot land on several
        # rows during its cooldown. On the verified phone-wide geometry only,
        # choose the first empty lane after the card is visibly ready.
        gold = "地宫1_第一关_识别蓓蕾并种植"
        if gold in overrides and frame_size == Size(1558, 720):
            battle = LayoutProvider().resolve(frame_size, "battle")
            points = battle.coords_frame
            # Fast imps cross the central junction before the outer lanes.
            # Interleave the two turf lanes to allow the haystack to recharge.
            rows = (3, 2, 5, 4, 1)
            cells = [points[f"种植物_初始化_格子1_{r}"] for r in rows]
            card = points["种植物_初始化_第一个槽位"]
            hud = ["iOS_地宫_战斗中", "通用_过滤文字颜色"]
            checkpoint = ["iOS_地宫_返回地图", "地宫1无尽_结算", "地宫1无尽_识别_开始战斗"]
            ready = "地宫1_第一关_双发冷却结束"
            sun = "地宫1_第一关_补位_收阳光"
            tasks = [f"地宫1_第一关_双发补行{r}" for r in rows]
            route = [*checkpoint, ready, gold, sun]
            sweep = android_nodes["地宫1_后期_组合动作"]["body"]["custom_action_param"].split("fixed:block:")[-1]

            def green(x, y, w, h, count):
                return {"recognition": "ColorMatch", "method": 4, "lower": [80, 140, 0],
                        "upper": [235, 255, 110], "count": count, "roi": [int(x), int(y), w, h]}

            white_price = {"recognition": "ColorMatch", "method": 4, "lower": [231, 231, 231],
                           "upper": [255, 255, 255], "count": 120,
                           "roi": [int(card.x + 3), int(card.y + 10), 47, 22]}
            # Template_蓓蕾 also matches a grey cooldown card. A second
            # attempted drag displays a dark toast, obscuring occupied lanes.
            # Require green on the actual second card; retain a single
            # five-finger sweep instead of replaying each row serially.
            overrides[gold]["recognition"]["param"]["all_of"].append(
                green(110, 167, 63, 37, 300))
            bloom = android_nodes[gold]["body"]["custom_action_param"]
            overrides[gold].update(next=route, custom_action_param=bloom.split(";multi:(")[0] + ";" + sweep)
            overrides[ready] = {
                "recognition": "And", "all_of": [*hud, "Template_双发",
                                                   green(card.x - 30, card.y - 19, 60, 29, 330), white_price],
                "action": "DoNothing", "next": [*checkpoint, *tasks, gold, sun],
                "pre_delay": 0, "post_delay": 0, "rate_limit": 0, "timeout": 5000,
            }
            for r, key, pos in zip(rows, tasks, cells):
                def drag(slot):
                    return f"swipe:种植物_初始化_第{slot}个槽位,种植物_初始化_格子1_{r},100"

                drags = ([drag("五")] if r in (2, 4) else []) + [drag("一")]
                # Maa's inverse is a node-routing rule, not an inline And
                # matcher option. Keep each empty-lane check at the top level.
                overrides[key] = {
                    # The dark cooldown toast dims a repeater, not the
                    # grass. This range keeps the pea and rejects plain turf.
                    **green(pos.x - 38, pos.y - 48, 77, 45, 420), "inverse": True,
                    "lower": [45, 80, 0], "upper": [214, 255, 70],
                    "action": "Custom", "custom_action": "BatchSwipe",
                    "custom_action_param": "@0.1;" + ";".join([*drags, sweep]),
                    "next": route, "pre_delay": 0, "post_delay": 0, "rate_limit": 250,
                }
            overrides[sun] = {
                "recognition": "And", "all_of": hud, "action": "Custom", "custom_action": "BatchSwipe",
                "custom_action_param": "@0.1;" + sweep, "next": route,
                "pre_delay": 0, "post_delay": 0, "rate_limit": 330,
            }
        # Last season's reward dims the lobby but leaves its text readable.
        # Preserve upstream routes, probing only this specific popup first.
        lobby = "无尽挑战_点击开始挑战"
        reward = "iOS_无尽_上期挑战奖励"
        if reward in overrides:
            for source in ("无尽挑战_点击竞技", "无尽挑战_点击无尽挑战"):
                edges = android_nodes.get(source, {}).get("body", {}).get("next", [])
                if lobby in edges and reward not in edges:
                    updated = edges.copy()
                    updated.insert(updated.index(lobby), reward)
                    overrides.setdefault(source, {})["next"] = updated
        # PI supplies the title through the original OCR node. Never run its Android shell command.
        title = "创意庭院_选择砸罐子_输入名字"
        if title in android_nodes and frame_size == Size(1558, 720):
            overrides[title].update(
                action={"type": "Custom", "param": {"custom_action": "CreateYardInputLevelID",
                                                      "custom_action_param": {"ios_title": True}}},
                focus={"Node.Action.Starting": "尝试九键输入默认名。若停留请在 iPhone 输入配置的关卡名并收起键盘"},
            )
        # In-game publication is automatic. QQ/Douyin and save replacement keep
        # their original manual handoffs. The iOS ID is on the FIRST dialog.
        publish = "创意庭院_砸罐子_发布"
        if publish in android_nodes:
            def panel(x, y, w, h):
                return [x + (frame_size.w - 1558) // 2, y, w, h]

            overrides[publish] = {
                "action": "Click", "expected": ["^发布$"], "roi": panel(479, 554, 140, 84),
                "focus": {"Node.Action.Starting": "自测通过，正在游戏内发布关卡"},
                "next": ["iOS_关卡发布成功"], "timeout": 20000, "on_error": [],
            }
            overrides["iOS_关卡发布成功"] = {
                "recognition": "OCR", "expected": ["^发布成功$"], "roi": panel(675, 335, 195, 52),
                "next": ["创意庭院_OCRID"], "on_error": [],
            }
            read_id = overrides["创意庭院_OCRID"]
            read_id["action"]["param"]["custom_action_param"]["roi"] = panel(624, 374, 305, 49)
            read_id.update(next=[publish + "_确定"], on_error=[])
            for suffix, label, box, following in (
                ("_确定", "^发布成功$", [630, 484, 151, 65], "_确定2"),
                ("_确定2", "^已复制[iI][dD]$", [701, 484, 156, 65], "_关闭"),
            ):
                overrides[publish + suffix] = {
                    "enabled": True, "action": "Click", "recognition": "And",
                    "all_of": [
                        {"recognition": "OCR", "expected": ["^确定$"], "roi": panel(*box)},
                        {"recognition": "OCR", "expected": [label], "roi": panel(666, 336, 220, 74)},
                    ],
                    "next": [publish + following],
                }
            share = "创意庭院_分享_点关卡并发布"
            if share in android_nodes:
                action = deepcopy(android_nodes[share]["body"]["action"])
                params = action["param"]["custom_action_param"]
                params.update(card_roi=panel(529, 158, 115, 100), publish_roi=panel(479, 554, 140, 84),
                              confirm_roi=panel(630, 484, 230, 65), ios_publish=True)
                overrides[share] = {
                    "action": action, "next": ["创意庭院_分享_发布_关闭"],
                    "focus": {"Node.Action.Starting": "正在游戏内发布分享关卡，外部分享仍需手机确认"},
                    "timeout": 30000, "on_error": [],
                }
        # The original share subtask uses an embedded Android shell override.
        yard = "创意庭院_分享_建关"
        if yard in android_nodes:
            params = deepcopy(android_nodes[yard]["body"]["custom_action_param"])
            params["pipe_over"][title] = ({"action": overrides[title]["action"]}
                                          if frame_size == Size(1558, 720) else
                                          {"action": "InputText", "input_text": "share"})
            overrides.setdefault(yard, {})["custom_action_param"] = params
        # Both MXU and the CLI must leave these configurable fields to PI.
        for name, key in (("滑回最顶上", "duration"),
                          ("碎片挑战_巨人危机_选择多余植物进行占位", "next"),
                          ("碎片挑战_邪恶入侵_选择多余植物进行占位", "next")):
            overrides.get(name, {}).pop(key, None)
        if ranked_trial:
            overrides["iOS_无尽_开始战斗变灰补位"]["enabled"] = True
        return overrides

    def audit_task_overrides(
        self,
        reachable_nodes: List[str],
        android_nodes: Dict[str, Dict[str, Any]],
        overrides: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """Return reachable nodes that still carry unadapted Android fixed geometry."""
        unadapted: List[Dict[str, Any]] = []
        geom_keys = ("roi", "target", "begin", "end", "swipes")
        for name in reachable_nodes:
            a_body = android_nodes.get(name, {}).get("body", {})
            if not isinstance(a_body, dict):
                continue
            ov = overrides.get(name, {})
            if isinstance(ov, dict) and ov.get("enabled") is False:
                continue
            replaced_by_composite = (
                isinstance(ov, dict)
                and ov.get("recognition") in ("Or", "And")
                and any(
                    isinstance(ov.get(ck), list)
                    and ov[ck]
                    and all(
                        (isinstance(ch, str) and ch in overrides)
                        or (isinstance(ch, dict) and ("roi" in ch or ch.get("recognition") == "DirectHit"))
                        for ch in ov[ck]
                    )
                    for ck in ("any_of", "all_of")
                )
            )
            missing = []
            for k in geom_keys:
                if k == "roi" and replaced_by_composite:
                    continue
                val = a_body.get(k)
                if isinstance(val, list) and len(val) >= 2:
                    if not (isinstance(ov, dict) and k in ov):
                        missing.append(k)
            if missing:
                unadapted.append({"node": name, "missing_fields": missing})
        return unadapted

    def resource_bundle_dir(self) -> Optional[Path]:
        if (self.ios_resources_dir / "image").is_dir():
            return self.ios_resources_dir
        return None

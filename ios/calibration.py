"""Frame measurements and scene-specific iOS translations of upstream geometry."""
import hashlib
import json
from pathlib import Path

STORE = Path(__file__).resolve().parent / "profiles" / "measurements"
FIELDS = ("roi", "target", "begin", "end", "swipes")
TEMPLATES = Path(__file__).resolve().parents[1]
TEMPLATES = (TEMPLATES / "assets" if (TEMPLATES / "assets/interface.json").exists() else TEMPLATES) / "resource/image"


def digest(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def reusable(body):
    """Only search regions. Preserve original matcher, ordering and hit-relative click."""
    if any(k in body for k in (*FIELDS[1:], "target_offset", "roi_offset", "inverse")):
        return False
    kind = body.get("recognition")
    if kind in ("And", "Or"):
        children = body.get("all_of") or body.get("any_of")
        return bool(children) and all(isinstance(c, str) or reusable(c) or
                                      (c.get("recognition") == "TemplateMatch" and "roi" not in c
                                       and reusable({**c, "roi": [0, 0, 1280, 720]}))
                                      for c in children)
    if not isinstance(body.get("roi"), list) or len(body["roi"]) != 4:
        return False
    if kind == "OCR":
        words = body.get("expected")
        return bool(words) and (body.get("action") != "Click" or
                                all(len(s.strip("^$")) >= 3 for s in ([words] if isinstance(words, str) else words)))
    if kind == "TemplateMatch":
        names = body.get("template")
        return bool(names) and all((TEMPLATES / n).is_file() for n in ([names] if isinstance(names, str) else names))
    return False


def search_regions(body, size):
    """Envelope of left/center/right 16:9 anchors at equal height, clipped to FrameSpace."""
    def box(r):
        scale = size.h / 720
        margin = size.w - 1280 * scale
        x, y, w, h = r
        # Click candidates keep the original panel's search width. Never expand
        # a purchase, delete, or indexed match into a neighbouring button.
        narrow = body.get("action") == "Click"
        sx = min(scale, size.w / 1280) if narrow else scale
        inset = max(0, margin) / 2
        l = max(0, round(x * sx + (inset if narrow else min(0, margin))))
        t = max(0, round(y * scale))
        right = min(size.w, round((x + w) * sx + (inset if narrow else max(0, margin))))
        bottom = min(size.h, round((y + h) * scale))
        if right <= l or bottom <= t:
            raise ValueError(f"非法搜索区域 {r}")
        return [l, t, right - l, bottom - t]
    result = {}
    if "roi" in body:
        result["roi"] = box(body["roi"])
    for key in ("any_of", "all_of"):
        if key in body:
            result[key] = [{**c, **search_regions(c, size)} if isinstance(c, dict) else c for c in body[key]]
    return result


def validate(body, fields, size):
    required = {k for k in FIELDS if isinstance(body.get(k), list) and body[k]}
    if not required or set(fields) != required:
        raise ValueError(f"必须且只能测量 {sorted(required)}")

    def point(v, roi=False):
        if not isinstance(v, list) or len(v) not in ((4,) if roi else (2, 4)) or any(type(x) is not int for x in v):
            raise ValueError("坐标应为整数点或矩形")
        x, y, w, h = v if len(v) == 4 else v + [1, 1]
        if min(x, y) < 0 or min(w, h) <= 0 or x+w > size.w or y+h > size.h:
            raise ValueError(f"坐标越界 {v}")

    def end(v, source):
        if isinstance(source[0], list):
            if len(v) != len(source):
                raise ValueError("轨迹长度不匹配")
            for p in v:
                point(p)
        else:
            point(v)

    for key, val in fields.items():
        if key == "swipes":
            if any(s.get("contact", i) >= 5 for i, s in enumerate(body[key])):
                raise ValueError("XDB 触点数量超限，不能通过校准放行")
            if len(val) != len(body[key]):
                raise ValueError("手指数不匹配")
            for swipe, original in zip(val, body[key]):
                if set(swipe) != {"begin", "end"}:
                    raise ValueError("只允许测量手势起止点")
                point(swipe["begin"])
                end(swipe["end"], original["end"])
        elif key == "end":
            end(val, body[key])
        else:
            point(val, key == "roi")
    result = dict(fields)
    if "swipes" in fields:
        result["swipes"] = [{**orig, **measured} for orig, measured in zip(body["swipes"], fields["swipes"])]
    return result


def measured(nodes, size, store=STORE):
    results = {}
    for file in sorted(store.glob(f"{size.w}x{size.h}-*.json")):
        record = json.loads(file.read_text(encoding="utf-8"))
        name = record["node"]
        body = nodes[name]["body"]
        if (record["frame"] != [size.w, size.h] or record["source"] != digest(body)
                or len(bytes.fromhex(record["image"])) != 32 or digest(record) != file.stem.split("-")[-1]
                or name in results):
            raise ValueError(f"证据过期、冲突或已变化 {file.name}")
        results[name] = validate(body, record["fields"], size)
    return results


# Group membership is explicit so an upstream addition cannot inherit a touch
# transform merely by sharing a directory or a substring with a reviewed node.
SCENE_RULES = STORE.parent / "scene_mapping.json"
SECOND_PASS = "iOS_埃及1_领取金币后五轨"


def scene_overrides(nodes, size, reference):
    """Resolve iOS geometry independently of verification status.

    reference is a validated set of 1558x720 observations. It supplies anchors,
    never a claim that a different screen size was physically tested.
    """
    from copy import deepcopy
    from ios.geometry import LayoutProvider

    groups = json.loads(SCENE_RULES.read_text("utf-8"))
    mapped, basis = {}, {}
    scale = size.h / 720
    layout = LayoutProvider().resolve(size, "battle")

    def box(rect, origin=1280, anchor="center"):
        x, y, *extent = rect
        # Fixed-height panels retain spacing. On narrower screens only their
        # horizontal axis contracts. HUD icons retain their respective edges.
        sx = min(scale, size.w / origin) if anchor == "center" else scale
        if anchor == "relative":
            sx = size.w / origin
        margin = size.w - origin * sx
        offset = {"left": 0, "right": margin, "center": margin / 2, "relative": 0}[anchor]
        x, y = round(x * sx + offset), round(y * scale)
        if not extent:
            return [x, y]
        w, h = extent
        return [x, y, max(1, round(w * sx)), max(1, round(h * scale))]

    def point(col, row):
        return list(layout.coords_frame[f"种植物_初始化_格子{col}_{row}"].as_int_tuple())

    # Deck pitch comes from the actual phone layout, not the Android slot ROI.
    slots = [layout.coords_frame[f"种植物_初始化_第{i}个槽位"].as_int_tuple()
             for i in "一二三四五六"]
    for name, data in reference.items():
        if name not in nodes:
            continue
        anchor = "center"
        if name.endswith("点击植物") or name == "导航_点击星系":
            anchor = "right"
        elif name in {"自动打关_寻找关卡_滑动", "自动打关_滑回起点"}:
            anchor = "relative"
        elif name in {"埃及1_向日葵", "埃及1_原始向日葵", "埃及1_仙人掌", "埃及1_滑动", "埃及1_滑回最顶上"}:
            anchor = "left"
        mapped[name] = {k: box(v, 1558, anchor) for k, v in data.items() if k != "swipes"}
        basis[name] = "1558×720 真机测量参考，按 " + anchor + " 锚点换算"

    for rule, names in groups.items():
        for name in names:
            if name not in nodes:
                continue
            body = nodes[name]["body"]
            if name in basis:
                # A subsequently recorded frame is the more specific source.
                continue
            fields = {key: body[key] for key in FIELDS if isinstance(body.get(key), list)}
            if rule in {"modal", "right", "lane", "name-input", "share-card"}:
                anchor = {"right": "right", "lane": "relative"}.get(rule, "center")
                update = {k: box(v, anchor=anchor) for k, v in fields.items()}
                reason = {"right": "右边缘等高定位", "relative": "对战场地横向比例映射",
                          "center": "等高居中面板，保留控件相对面板的偏移"}[anchor]
                if rule == "name-input":
                    reason = "标题 OCR 与同一居中面板内的输入框联动"
                if rule == "share-card":
                    # Keep the original card target inside its template search box.
                    reason = "卡片模板和卡片内目标共用居中锚点"
            elif rule == "palace-day":
                update = {"roi": box([841, 63, 363, 64], 1558, "right")}
                reason = "地宫局内标题与颜色过滤器同区，覆盖右侧关数"
            elif rule == "sentinel":
                # Upstream uses a 1 px ROI with count=2 as an impossible match.
                update, reason = {"roi": [0, 0, 1, 1]}, "保留原版未勾选占位条件，1 像素不足 2 个匹配点"
            elif rule == "duel-toolbar":
                # The duel HUD is independent of the PvE deck. Each side has
                # two columns at x=143/241, with 3 plant rows and 4 zombie rows.
                if name == "升级":
                    target = [225, 108]
                elif "僵尸" in name:
                    slot = {"放一号位僵尸": 1, "放置四号位僵尸": 4,
                            "放置六号位僵尸": 6, "放置巨人位僵尸": 8}[name]
                    target = [143 if slot % 2 else 241, 375 + 61*((slot-1)//2)]
                elif name.startswith(("三阶", "五阶")):
                    target = [143 if name.endswith("1") else 241, 235 if name.startswith("三阶") else 296]
                else:
                    target = [241 if "二号位" in name else 143, 174]
                update = {"target": box(target, 1558, "left")}
                if "roi" in fields:
                    update["roi"] = [*update["target"], 1, 1]
                reason = "双人竞技左栏实测双列卡片、升级和出兵按钮，保持左侧锚点"
            elif rule == "duel-field":
                # 13 columns in [594,1426), top half of the arena. The
                # uninterrupted middle lane avoids pits in the outer rows.
                if name.startswith(("三阶", "五阶")):
                    patch = [736, 193, 534, 42]
                else:
                    col = 1 if "二号位" in name else 2 if "近战" in name else 4
                    patch = [594 + 64*(col-1) + 15, 197, 34, 36]
                update = {"target": box(patch, 1558, "relative")}
                reason = "竞技上半场实测 13 列，按原版起列取中路格内区域，落子效果待验证"
            elif rule in {"deck", "deck-check"}:
                if name.startswith("埃及"):
                    index = 2
                elif "三四号" in name or "五六号" in name:
                    index = (2 if "三四号" in name else 4) + int(name[-1]) - 1
                else:
                    index = 0 if "一号" in name else 1
                duel = not name.startswith("埃及")
                if duel:
                    # The arena deck belongs to a centered 16:9 panel. Its pitch
                    # is 76px at 720p, independent of the 71px battle HUD.
                    x, y = box([66, 120 + index*76])
                else:
                    x, y = slots[index]
                if rule == "deck":
                    update = {"target": [x, y]}
                else:
                    # An empty Android slot template does not correlate reliably
                    # on the iPhone. Require white digits in the cost strip.
                    update = {"roi": [x+1, y+5, 56, 30], "recognition": "ColorMatch",
                              "method": 4, "inverse": False, "count": 80,
                              "lower": [209, 209, 209], "upper": [255, 255, 255]}
                reason = (f"双人对决选卡面板第 {index + 1} 槽，按实测 76 像素间距和价格区定位" if duel
                          else f"左侧第 {index + 1} 槽，按 battle 卡槽中心和价格区域定位")
            elif rule in {"scroll", "rewind", "map-start", "map-forward"}:
                ref = {"scroll": "埃及1_滑动", "rewind": "埃及1_滑回最顶上",
                       "map-start": "自动打关_滑回起点", "map-forward": "自动打关_寻找关卡_滑动"}[rule]
                update = {key: mapped[ref][key] for key in ("begin", "end")}
                update.update(duration=350, end_hold=0)
                reason = "复用同布局实测轨迹 " + ref
            elif rule == "grid":
                # Correspondence from upstream board centers 469 + 91*(col-1).
                # Keep the starting column and direction, walk actual iOS cells.
                arg = body["action"]["param"]["custom_action_param"]
                col = 1 + round((arg["initial_x"] - 469) / 91)
                step = arg["n"]
                cols = range(col, 10) if step < 0 else range(col, 0, -1) if step > 0 else [col]
                if name == "埃及1_检查向日葵冷却并点击_种植":
                    # Each plant has its own OffsetClick cursor. Never wrap the
                    # regular sunflower into the primal sunflower's columns.
                    cols = range(col, 6)
                points = [point(c, r) for c in cols for r in range(1, 6)]
                reason = f"原版起列 {col}，使用 iOS 九列五行格点逐行落子"
            elif rule == "cards":
                # Five columns, three fully visible rows above filter/sort.
                points = [box([287 + 119*c, 439 + 77*r], 1558, "left")
                          for r in range(3) for c in range(5)]
                reason = "按埃及选卡原帧中完整可见的五列三行补位，避开筛选和排序栏"
            elif rule == "collect":
                # Map the original ten strokes into the field between deck and
                # right HUD. Preserve all paths and the original next order.
                strokes = deepcopy(body["swipes"])
                left = point(1, 1)[0] - (point(2, 1)[0] - point(1, 1)[0])
                right = point(9, 1)[0] + (point(9, 1)[0] - point(8, 1)[0])
                for i, stroke in enumerate(strokes):
                    for key in ("begin", "end"):
                        x, y = stroke[key]
                        stroke[key] = [round(left+(x-382)*(right-left)/(1279-382)), round(y*scale)]
                    stroke["contact"] = i % 5
                if len(strokes) != 10:
                    raise ValueError("上游拾币手势数量发生变化")
                update = {"swipes": strokes[:5], "next": [SECOND_PASS]}
                mapped[SECOND_PASS] = {"action": "MultiSwipe", "swipes": strokes[5:],
                                       "next": list(body["next"]), "pre_delay": 0}
                reason = "棋盘范围内保留十条轨迹，按 XDB 五触点分两组依次执行"
            else:
                # 1558x720 reference rectangles from the shared iPhone HUD,
                # pause dialog, selection, world modal and supply cards.
                rect, anchor, reason = {
                    "speed": ([1405, 3, 89, 75], "right", "复用埃及8右上加速模板区"),
                    "clear": ([89, 645, 127, 63], "left", "复用埃及选卡清空卡牌区"),
                    "resume": ([923, 516, 200, 90], "center", "复用暂停页继续按钮"),
                    "level-start": ([655, 647, 252, 73], "center", "复用地图难度弹窗底部开战按钮"),
                    "trial": ([220, 389, 123, 91], "left", "选卡面板首张卡片内检索体验字样"),
                    "sun": ([145, 118, 60, 36], "left", "沿用首槽费用区域"),
                    "supply": ([1074, 231, 122, 65], "center", "补给第四张卡片内识别查看文字"),
                }[rule]
                update = {"roi": box(rect, 1558, anchor)}
                if rule == "supply":
                    update.update(recognition="OCR", expected=["查看"], target=True)
            if rule in {"duel-toolbar", "duel-field"}:
                # Disallow stale queued clicks on a dimmed board or settlement.
                update.update(recognition="And", all_of=["iOS_双人对决_操作栏可见"])
            if rule in {"cards", "grid"}:
                action = deepcopy(body["action"])
                args = action["param"]["custom_action_param"]
                args.update(initial_x=points[0][0], initial_y=points[0][1], ios_points=points)
                update = {"action": action}
            mapped[name], basis[name] = update, reason
    # V2 encodes ROIs under recognition.param. Reuse the exact same centers
    # as the DSL and BatchSwipe, including the phone's safe-area inset.
    nested = {}
    for name, item in nodes.items():
        rec = item["body"].get("recognition")
        if not isinstance(rec, dict):
            continue
        roi = rec.get("param", {}).get("roi")
        if not isinstance(roi, list) or len(roi) != 4:
            continue
        if rec.get("type") == "DirectHit" and name in layout.coords_frame:
            nested[name] = [*layout.coords_frame[name].as_int_tuple(), 1, 1]
        elif name in {"Template_双发", "Template_蓓蕾", "Template_机枪",
                      "地宫2_后期_种婆罗", "地宫2_后期_种茄子婆罗",
                      "地宫2_boss_种婆罗", "地宫2_boss_种茄子婆罗"}:
            # A template may cover two cards. Keep the original patch dimensions.
            x, y, w, h = box(roi, anchor="left")
            index = min(5, max(0, round((roi[1] - 82) / 71)))
            cx, cy = slots[index]
            nested[name] = [cx + x - round(60*scale), cy + y - round((118+71*index)*scale), w, h]
        elif name == "通用_过滤文字颜色":
            nested[name] = mapped["通用_识别天数"]["roi"]
        elif name in {"颜色_鬼火", "地宫2_后期_识别鬼火并种植", "地宫2_boss_识别鬼火并种植"}:
            # Preserve the original strip to the left of the first board column.
            x, y, w, h = roi
            nested[name] = [max(0, point(1, 1)[0] + round((x - 469)*scale)),
                            round(y*scale), round(w*scale), round(h*scale)]
        elif name in {"创意庭院_砸罐子_关卡类型", "创意庭院_砸罐子_关卡名"}:
            nested[name] = box(roi)
    return mapped, basis, nested

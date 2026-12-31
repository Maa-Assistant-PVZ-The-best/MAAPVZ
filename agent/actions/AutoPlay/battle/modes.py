"""关卡提供的植物、布阵按钮和直接开战界面的识别。"""
import time

import numpy as np

# 选卡、锁卡和传送带共用整卡模板、槽位和匹配算法。
from agent.select_plant.catalog import MissingPlantTemplate, plant_templates
from agent.select_plant.inner import DEFAULT_SLOT_ROI
from agent.select_plant.plant_lib import bgr_to_gray, load_template
from agent.select_plant.plant_match import best_peak, ncc_fft

from ..core.common import (AutoPlayError, _box_tuple, box_center, check_stop, click, controller_of,
                           crop, frame_similarity, log, match, ocr_all, ocr_text, screencap, wait_until)
from . import operations


def dismiss_objective(context, img, deadline=None):
    # 宽屏上的目标弹窗仍然居中。
    center = img.shape[1] // 2
    if "通关条件" not in ocr_text(context, img, [center - 138, 138, 262, 74]):
        return False
    for item in ocr_all(context, img, [center - 85, 452, 175, 89]):
        if item["text"].strip() == "继续":
            check_stop(context, deadline)
            click(controller_of(context), *box_center(item["box"]), wait_ms=800)
            log("已确认通关条件")
            return True
    return False


# 功夫 18 录屏为 20:9，暂停和开战靠右，重开菜单居中。
_WIDE_ROIS = {"通用动作_坚不可摧_开始战斗": [1321, 76, 204, 79],
              "通用_重开_暂停": [1500, 4, 96, 78],
              "通用_重开": [444, 513, 719, 84]}


def recognized_button(context, img, node):
    if img.shape[1] == 1600 and node in _WIDE_ROIS:
        result = context.run_recognition(node, img, pipeline_override={node: {"roi": _WIDE_ROIS[node]}})
    else:
        result = context.run_recognition(node, img)
    box = _box_tuple(result.box) if result and result.hit and result.box else None
    if not box and node == "通用_重开":
        # 带「战斗 / 音效」设置页的暂停菜单将按钮移至底栏。先查原位置兼容二次确认。
        roi = [img.shape[1] // 2 - 106, 620, 212, 78]
        result = context.run_recognition(node, img, pipeline_override={node: {"roi": roi}})
        box = _box_tuple(result.box) if result and result.hit and result.box else None
    return box_center(box) if box else None


def start_button(context, img):
    return recognized_button(context, img, "通用动作_坚不可摧_开始战斗")


def reject_purchase(context, img):
    """购买弹窗下仍能看见战斗按钮，识别到标题后停止操作。"""
    title = ocr_all(context, img, [img.shape[1] // 2 - 160, 48, 320, 95])
    if any("购买" in item["text"] for item in title):
        raise AutoPlayError("遇到购买弹窗，请手动关闭后重新启动")


def place_group(context, ctl, steps, board, rec, selected, deadline=None):
    """坚不可摧连续种同卡，整批核对扣费。只有尚未发出手势时才允许回退逐株。"""
    from .battle import card_cost, read_sun

    check_stop(context, deadline)
    if len(steps) < 2:
        return False
    name = steps[0].get("plant")
    if not name or name == "任意" or any(
        s["op"] != "deploy" or s["plant"] != name or s["ms"] != 100
        or s.get("try_next") or s.get("ready_timeout_ms") for s in steps
    ):
        return False
    slots = [int(item["slot"]) for item in selected if item["plant"] == name]
    if len(slots) != 1 or not 1 <= slots[0] <= len(rec["card_slots"]):
        return False
    slot = slots[0]
    cells = [tuple(s["cell"]) for s in steps]
    if len(set(cells)) != len(cells) or any(cell not in board for cell in cells):
        return False

    before = screencap(ctl)
    if not start_button(context, before):
        return False
    reject_purchase(context, before)
    sun = read_sun(context, before, rec)
    cost = card_cost(context, before, rec, slot)
    if sun is None or cost is None or cost <= 0:
        return False
    total = cost * len(cells)
    if sun < total:
        return False

    points = {"来源": box_center(rec["card_slots"][slot - 1])}
    commands = []
    for i, cell in enumerate(cells):
        target = f"落点{i}"
        points[target] = box_center(board[cell])
        commands.append(f"swipe:来源,{target},100")
    # 松手后要留给游戏处理落点。实测无间隔排队时，11 次只落下奇数位的 6 株。
    for i, command in enumerate(commands):
        check_stop(context, deadline)
        operations.batch(context, command, points, deadline)
        if i + 1 < len(commands):
            time.sleep(.1)

    verify_placement(context, rec, sun, total, before, None, deadline)
    log(f"已连续布阵 {name} × {len(cells)}，阳光 {sun} → {sun - total}")
    return True


# 布阵期无冷却，按阳光扣费核验，零费卡看目标格变化。
def verify_placement(context, rec, sun, cost, before, rect, deadline):
    from .battle import read_sun

    def placed(img):
        if cost == 0:
            return frame_similarity(crop(before, rect), crop(img, rect)) < .88
        return read_sun(context, img, rec) == sun - cost

    if not wait_until(context, placed, 3500, desc="布阵扣费", deadline=deadline):
        raise AutoPlayError(f"未确认布阵成功（原有 {sun} 阳光，费用 {cost}），已停在布阵页")


def start_attack(context, ctl, rec, deadline=None, *, verified_point=None):
    """快速布阵复用布阵前已核对的开战坐标，开战后用暂停按钮确认进攻。"""
    from .battle import read_sun

    point = verified_point
    if point is None:
        img = screencap(ctl)
        point = start_button(context, img)
        if not point or read_sun(context, img, rec) is None:
            raise AutoPlayError("无法确认坚不可摧的布阵界面")
    check_stop(context, deadline)
    click(ctl, *point, wait_ms=700 if verified_point is None else 150)

    def started(frame):
        if verified_point is not None:
            reject_purchase(context, frame)
            return not start_button(context, frame) and bool(recognized_button(context, frame, "通用_重开_暂停"))
        return not start_button(context, frame) and read_sun(context, frame, rec) is not None

    if not wait_until(context, started, 10000, desc="坚不可摧开始进攻", deadline=deadline):
        raise AutoPlayError("未确认坚不可摧开始进攻")
    log("布阵完成，已开始战斗")


# 传送带右侧有贯穿整条的亮边和暗边，空带和满带都可核对。
def belt_visible(img):
    rail = img[60:620, 120:128].mean(axis=(0, 2))
    bright = rail[:5].max()
    return bool(bright > 155 and bright - rail[5:].mean() > 65)


def in_battle(context, img, job):
    gameplay = job["level"]["gameplay"]
    # 创意庭院的点罐子节点只查最右列，进场要在整个棋盘找罐子。
    if gameplay == "砸罐子":
        return bool(recognized_button(context, img, "通用_重开_暂停") and
                    match(context, img, "create_yard/罐子.png", roi=(380, 79, 882, 586), threshold=.8))
    if gameplay == "传送带":
        return belt_visible(img) and bool(recognized_button(context, img, "通用_重开_暂停"))
    from .battle import read_sun

    if read_sun(context, img, job["battle"]["recognize"]) is None:
        return False
    if gameplay == "坚不可摧":
        return bool(start_button(context, img))
    return not start_button(context, img) and "选择你的植物" not in ocr_text(context, img, (250, 0, 780, 70))


# 沿用 AutoPlay 对运行时缺图和坏图的报错方式。
def _card_faces(plant):
    try:
        paths = plant_templates(plant)
    except MissingPlantTemplate as exc:
        raise AutoPlayError(str(exc)) from exc
    for path in paths:
        try:
            gray, mask, card = load_template(path)
        except (OSError, ValueError) as exc:
            raise AutoPlayError(f"无法读取「{plant}」的整卡模板 {path.name}：{exc}") from exc
        if card is None:
            raise AutoPlayError(f"需要 110×70 绿幕整卡模板，检查 {path.name}")
        yield gray, mask, card


def _slot_image(img, index):
    if not 0 <= index < len(DEFAULT_SLOT_ROI):
        raise AutoPlayError("卡槽索引超出范围")
    _, y, _, h = DEFAULT_SLOT_ROI[index]
    if img is None or img.ndim != 3 or img.shape[2] < 3 or img.shape[0] < y + h or img.shape[1] < 128:
        raise AutoPlayError(f"未取得第 {index + 1} 槽的完整画面，请检查截图")
    return img[y:y+h, :128]


def _fixed_score(image, plant):
    gray = bgr_to_gray(image)
    best = 0.0
    for template, mask, card in _card_faces(plant):
        scores = ncc_fft(gray, template, mask)
        peak = best_peak(scores, gray, image, card)
        if peak is not None:
            best = max(best, peak[0])
    return best


def slot_score(img, index, plant):
    """返回指定槽位的整卡匹配分数。索引从 0 开始，兼容灰色复制卡。"""
    return _fixed_score(_slot_image(img, index), plant)


def check_given_cards(context, job, count):
    """锁住的卡会变暗，按槽核对图案，不用就绪亮度判断有无。"""
    plants = [c["plant"] for c in job["cards"][:count]]
    # 选卡页的暗色锁卡仍有清晰图案，局内固定卡组受冷却遮罩影响更大。
    threshold = .88 if job["level"]["gameplay"] == "部分锁卡" else .70
    missing = []

    def matches(img):
        missing.clear()
        for i, name in enumerate(plants):
            image = _slot_image(img, i)
            score = _fixed_score(image, name)
            if score < threshold or any(
                _fixed_score(image, other) > score + .03 for other in plants if other != name
            ):
                missing.append(f"槽{i+1}「{name}」")
        return not missing

    if not wait_until(context, matches, 6000, interval_ms=400, desc="核对关卡指定植物"):
        raise AutoPlayError("关卡指定卡与作业不符，请核对" + "、".join(missing))
    log(f"保留关卡指定植物：{plants}")


# 实际拖动只需找第一张可用卡，完整扫描保留重复项供调试。
def belt_cards(img, names, *, first_only=False):
    """仅匹配作业中的候选植物。按实际卡条排序，同名来卡保留多份。"""
    if not belt_visible(img):
        return []
    refs = [(name, card) for name in dict.fromkeys(names) for _, _, card in _card_faces(name)]
    strip = img[:, 9:121]
    gray = bgr_to_gray(strip)
    hits = []
    for y in range(7, 650, 71):
        face = img[y+8:y+62, 14:84]
        if (np.ptp(face, axis=2) > 40).mean() < .06:
            # 上方还有空位时，下方的卡还在移动，暂不拖动。
            break
        # 缩放取整可差 1~2 像素。只比较去掉费用、阶标与快捷键的卡面。
        candidates = [np.s_[y+dy:y+dy+70, x:x+110]
                      for dy in (0, -1, 1, -2, 2) if y+dy+70 <= len(gray)
                      for x in (1, 0, 2)]
        best = .82
        plant = None
        for name, card in refs:
            for area in candidates:
                score = card.score(gray[area], strip[area])
                if score > best:
                    best, plant = score, name
                    if score >= .98:
                        break
        if plant:
            hits.append((plant, (62, y + 34)))
            if first_only:
                break
    return hits

"""关卡提供的植物、布阵按钮和直接开战界面的识别。"""
# 模型：GPT-6，思考强度：未知
from functools import lru_cache

import numpy as np

from .common import (AutoPlayError, _box_tuple, box_center, check_stop, click, controller_of,
                     crop, frame_similarity, log, match, ocr_all, ocr_text, screencap, wait_until)
from .job import _plant_templates


def dismiss_objective(context, img, deadline=None):
    # 模型：GPT-6，思考强度：未知。宽屏上的目标弹窗仍然居中。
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


# 模型：GPT-6，思考强度：未知。功夫 18 录屏为 20:9，暂停和开战靠右，重开菜单居中。
_WIDE_ROIS = {"通用动作_坚不可摧_开始战斗": [1321, 76, 204, 79],
              "通用_重开_暂停": [1500, 4, 96, 78],
              "通用_重开": [444, 513, 719, 84]}


def recognized_button(context, img, node):
    if img.shape[1] == 1600 and node in _WIDE_ROIS:
        result = context.run_recognition(node, img, pipeline_override={node: {"roi": _WIDE_ROIS[node]}})
    else:
        result = context.run_recognition(node, img)
    box = _box_tuple(result.box) if result and result.hit and result.box else None
    return box_center(box) if box else None


def start_button(context, img):
    return recognized_button(context, img, "通用动作_坚不可摧_开始战斗")


# 模型：GPT-6，思考强度：未知。购买弹窗下方仍能看见战斗控件，不能只核对按钮。
def reject_purchase(context, img):
    title = ocr_all(context, img, [img.shape[1] // 2 - 160, 48, 320, 95])
    if any("购买" in item["text"] for item in title):
        raise AutoPlayError("遇到购买弹窗，请手动关闭后重新启动")


# 模型：GPT-6，思考强度：未知。布阵期无冷却，按阳光扣费核验，零费卡看目标格变化。
def verify_placement(context, rec, sun, cost, before, rect, deadline):
    from .battle import read_sun

    def placed(img):
        if cost == 0:
            return frame_similarity(crop(before, rect), crop(img, rect)) < .88
        return read_sun(context, img, rec) == sun - cost

    if not wait_until(context, placed, 3500, desc="布阵扣费", deadline=deadline):
        raise AutoPlayError(f"未确认布阵成功（原有 {sun} 阳光，费用 {cost}），已停在布阵页")


# 模型：GPT-6，思考强度：未知。刷金用刚核对过落点的帧直接开战，减少变身前的等待。
def start_attack(context, ctl, rec, deadline, *, placed_frame=None):
    from .battle import read_sun

    img = screencap(ctl) if placed_frame is None else placed_frame
    point = start_button(context, img)
    if not point or (placed_frame is None and read_sun(context, img, rec) is None):
        raise AutoPlayError("无法确认坚不可摧的布阵界面")
    check_stop(context, deadline)
    click(ctl, *point, wait_ms=700 if placed_frame is None else 150)

    def started(frame):
        # 模型：GPT-6，思考强度：未知。刷金开战后大量阳光遮住数字，改核对暂停键。
        if placed_frame is not None:
            reject_purchase(context, frame)
            return not start_button(context, frame) and bool(recognized_button(context, frame, "通用_重开_暂停"))
        return not start_button(context, frame) and read_sun(context, frame, rec) is not None

    if not wait_until(context, started, 10000, desc="坚不可摧开始进攻", deadline=deadline):
        raise AutoPlayError("未确认坚不可摧开始进攻")
    log("布阵完成，已开始战斗")


# 模型：GPT-6，思考强度：未知。传送带右侧有贯穿整条的亮边和暗边，空带和满带都可核对。
def belt_visible(img):
    rail = img[60:620, 120:128].mean(axis=(0, 2))
    bright = rail[:5].max()
    return bool(bright > 155 and bright - rail[5:].mean() > 65)


def in_battle(context, img, job):
    gameplay = job["level"]["gameplay"]
    # 模型：GPT-6，思考强度：未知。创意庭院的点罐子节点只查最右列，进场要在整个棋盘找罐子。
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


@lru_cache(maxsize=128)
def _card_face(path):
    # 模型：GPT-6，思考强度：未知。锁卡和传送带沿用无尽选卡 Custom 的绿幕掩膜。
    from plant_lib import load_template_png

    return load_template_png(path)


def _fixed_score(gray, plant):
    from plant_match import _ncc_fft

    best = 0.0
    for path in _plant_templates(plant):
        template, mask = _card_face(path)
        scores = _ncc_fft(gray, template, mask)
        if scores is not None and np.isfinite(scores).any():
            best = max(best, float(np.nanmax(scores)))
    return best


def check_given_cards(context, job, count):
    """锁住的卡会变暗，按槽核对图案，不用就绪亮度判断有无。"""
    from select_plant.custom_select_plant import SelectPlants
    from plant_lib import bgr_to_gray

    plants = [c["plant"] for c in job["cards"][:count]]
    # 模型：GPT-6，思考强度：未知。选卡页的暗色锁卡仍有清晰图案，局内固定卡组受冷却遮罩影响更大。
    threshold = .88 if job["level"]["gameplay"] == "部分锁卡" else .70
    missing = []

    def matches(img):
        missing.clear()
        for i, name in enumerate(plants):
            _, y, _, h = SelectPlants.DEFAULT_SLOT_ROI[i]
            gray = bgr_to_gray(img[y:y+h, :128])
            score = _fixed_score(gray, name)
            if score < threshold or any(_fixed_score(gray, other) > score + .03
                                  for other in plants if other != name):
                missing.append(f"槽{i+1}「{name}」")
        return not missing

    if not wait_until(context, matches, 6000, interval_ms=400, desc="核对关卡指定植物"):
        raise AutoPlayError("关卡指定卡与作业不符，请核对" + "、".join(missing))
    log(f"保留关卡指定植物：{plants}")


# 模型：GPT-6，思考强度：未知。埃及 10 的卡由下向上移动，停稳后卡面左上角为 (10, 7 + 71n)。
@lru_cache(maxsize=128)
def _belt_ref(path):
    gray, mask = _card_face(path)
    # 模型：GPT-6，思考强度：未知。实机核对过的局部模板在 110×70 卡面中的位置。
    if gray.shape != (70, 110):
        x, y = {"hydrocotyledrummer": (22, 6), "morningglory": (1, 21)}[path.stem]
        region = np.zeros((70, 110), bool)
        region[y:y+gray.shape[0], x:x+gray.shape[1]] = True
        values = gray.flatten()
        values -= values.mean()
        return region, values / max(np.linalg.norm(values), 1.0)
    visible = mask.astype(bool)
    values = gray[visible]
    values -= values.mean()
    return visible, values / max(np.linalg.norm(values), 1.0)


# 模型：GPT-6，思考强度：未知。实际拖动只需找第一张可用卡，完整扫描保留重复项供调试。
def belt_cards(img, names, *, first_only=False):
    """仅匹配作业中的候选植物。按实际卡条排序，同名来卡保留多份。"""
    from plant_lib import bgr_to_gray

    if not belt_visible(img):
        return []
    refs = [(name, *_belt_ref(t)) for name in dict.fromkeys(names) for t in _plant_templates(name)]
    gray = bgr_to_gray(img[:, 10:120])
    hits = []
    for y in range(7, 650, 71):
        face = img[y+8:y+62, 14:84]
        if (np.ptp(face, axis=2) > 40).mean() < .06:
            # 上方还有空位时，下方的卡还在移动，暂不拖动。
            break
        # 缩放取整可差 1~2 像素。只比较去掉费用、阶标与快捷键的卡面。
        candidates = [gray[y+dy:y+dy+70] for dy in (0, -1, 1, -2, 2) if y+dy+70 <= len(gray)]
        best = .82
        plant = None
        for name, mask, ref in refs:
            for card in candidates:
                pixels = card[mask]
                pixels -= pixels.mean()
                score = float(pixels @ ref) / max(np.linalg.norm(pixels), 1.0)
                if score > best:
                    best, plant = score, name
        if plant:
            hits.append((plant, (62, y + 34)))
            if first_only:
                break
    return hits

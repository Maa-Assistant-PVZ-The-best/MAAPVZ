"""Touch-free recognition of the unique travel-log icon on the iOS daily drawer."""
from __future__ import annotations

from maa.custom_recognition import CustomRecognition
from maa.pipeline import JOCR, JTemplateMatch, JRecognitionType

from ios.controller import classify_frame


NAME = "IOSDailyWoodIcon"
ICON = "travel_wood/旅行原木.png"
WOOD = "旅行原木"
DRAWER_NEIGHBORS = frozenset(("植物探险", "碎片挑战", "活动合集", "好友", "禅境花园", "公告"))
MIN_ICON_SCORE = .85


def _box(item):
    q = getattr(item, "box", None)
    if q is not None:
        return (q.x, q.y, q.w, q.h) if hasattr(q, "x") else tuple(q)
    return ()


def _inside(box, roi):
    if len(box) != 4:
        return False
    x, y, w, h = box
    rx, ry, rw, rh = roi
    return w > 0 and h > 0 and x >= rx and y >= ry and x+w <= rx+rw and y+h <= ry+rh


def _centers(box):
    x, y, w, h = box
    return x + w / 2, y + h / 2


def _dedup(matches):
    boxes = []
    for item in sorted(matches, key=lambda m: float(getattr(m, "score", 0)), reverse=True):
        box = _box(item)
        bx, by = _centers(box)
        # Suppress duplicate peaks on the same icon, never distinct candidates.
        if not any(abs(bx - _centers(old)[0]) < min(box[2], old[2]) * .55
                   and abs(by - _centers(old)[1]) < min(box[3], old[3]) * .55 for old, _ in boxes):
            boxes.append((box, float(item.score)))
    return boxes


class IOSDailyWoodIcon(CustomRecognition):
    def analyze(self, context, argv):
        frame = argv.image
        if classify_frame(frame) != "normal":
            return None
        h, w = frame.shape[:2]
        view = argv.roi
        roi = view.x, view.y, view.w, view.h
        if not _inside(roi, (0, 0, w, h)) or not (.25*w <= roi[2] <= .73*w and .22*h <= roi[3] <= .53*h):
            return None

        icon = context.run_recognition_direct(JRecognitionType.TemplateMatch,
            JTemplateMatch(template=[ICON], roi=roi, threshold=[MIN_ICON_SCORE], order_by="Score"), frame)
        matches = _dedup(m for m in getattr(icon, "filtered_results", ())
                         if _inside(_box(m), roi) and getattr(m, "score", 0) >= MIN_ICON_SCORE)
        if len(matches) != 1:
            return None

        box, score = matches[0]
        bx, by, bw, bh = box
        x, y = _centers(box)
        rx, ry, rw, rh = roi
        # OCR over the whole drawer may merge neighboring icon labels. Read just
        # the label belonging to the found icon, not a fixed screen coordinate.
        left = max(rx, bx - round(.82*bw))
        right = min(rx+rw, bx + round(1.42*bw))
        top = max(ry, by - round(.12*bh))
        bottom = min(ry+rh, by + round(1.58*bh))
        label_roi = left, top, right-left, bottom-top
        label_result = context.run_recognition_direct(JRecognitionType.OCR,
            JOCR(roi=label_roi, threshold=.78, expected=[f"^{WOOD}$"]), frame)
        named = [r for r in getattr(label_result, "filtered_results", ())
                 if "".join(str(getattr(r, "text", "")).split()) == WOOD and _inside(_box(r), label_roi)]
        if len(named) != 1:
            return None
        label_box = _box(named[0])
        lx, ly = _centers(label_box)
        if abs(x-lx) > max(34., label_box[2] * .55) or not (-13 <= ly-y <= h*.105):
            return None

        neighbors = context.run_recognition_direct(JRecognitionType.OCR,
            JOCR(roi=roi, threshold=.76, expected=[f"^{s}$" for s in sorted(DRAWER_NEIGHBORS)]), frame)
        anchors = {"".join(str(getattr(r, "text", "")).split())
                   for r in getattr(neighbors, "filtered_results", ()) if _inside(_box(r), roi)}
        anchors &= DRAWER_NEIGHBORS
        if len(anchors) < 2:
            return None
        return CustomRecognition.AnalyzeResult(box=box, detail={
            "kind": "ios_daily_wood_icon", "score": score, "label": WOOD,
            "drawer_anchors": sorted(anchors),
        })

"""Read-only training-menu identity in centered iOS FrameSpace."""

TRAINING_WORLD_LABELS = {"童话世界": "童话森林", "神秘埃及": "神秘埃及"}

def _ref_roi(frame, spec):
    """Translate a centered 1558x720 reference ROI; fail closed on clipped regions."""
    fh, fw = frame.shape[:2]
    k = fh / 720
    x, y, w, h = spec
    box = (round(fw / 2 + (x - 779) * k), round(y * k), round(w * k), round(h * k))
    x, y, w, h = box
    if min(x, y) < 0 or min(w, h) <= 0 or x+w > fw or y+h > fh:
        raise ValueError("training menu ROI outside current frame")
    return box


def _selected_center(frame, level):
    # Selected center has a bright white strip plus cyan (ordinary) or purple (Boss).
    # Inactive neighboring blue/purple cards also have colored edges, but no white strip.
    def glow(x0):
        x,y,w,h = _ref_roi(frame, (x0,7,92,13))
        b,g,r = frame[y:y+h,x:x+w,:3].transpose(2,0,1)
        white = ((r > 215) & (g > 230) & (b > 240)).mean() > .17
        if not white:
            return False, False
        cyan = ((r < 110) & (g > 140) & (b > 205)).mean() > .12
        purple = ((r > 150) & (g < 120) & (b > 205)).mean() > .12
        return cyan, purple
    # The carousel is left-clamped for the first two tiles, not centered yet.
    x = {1: 300, 2: 495}.get(level, 690)
    want = (False, True) if level % 5 == 0 else (True, False)
    return glow(x) == want and not any(glow(x - 180)) and not any(glow(x + 190))


def matches(frame, level, ocr, *, world="童话世界", first=False):
    """Verify stage, selected tile, world, title and continue button on ONE fresh frame.
    ocr(frame, roi_tuple, expected_regex) must be read-only and return a bool.
    """
    label = TRAINING_WORLD_LABELS.get(world)
    if not label or type(level) is not int or not 1 <= level <= 150 or frame is None:
        return False
    try:
        if not _selected_center(frame, level):
            return False
        for roi, pattern in (
                (({1: 280, 2: 470}.get(level, 670),15,143,47), rf"^第\s*{level}\s*关$"),
                ((604,425,372,60), label),
                ((655,156,258,66), "^无尽训练$"),
                ((911,618,230,88), "^开始训练$" if first else "^继续训练$")):
            if not ocr(frame, _ref_roi(frame, roi), pattern):
                return False
        return True
    except (AttributeError, IndexError, TypeError, ValueError):
        return False

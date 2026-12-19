"""Short, frame-guided repairs for Palace I on verified iOS phone-wide geometry."""

# A direct hit from the boss removes the turf as well as the plant. Restoring the
# rear tile first buys time even when a second row is hit during the cooldown.
NODE = "地宫1_开局_Boss守线"
PREFIX = "种植物_初始化_"
ROWS = (3, 2, 4, 1, 5)
PRIORITY = [(col, row) for row in ROWS for col in (1, 3, 2, 4)]


def _center(coords, name):
    x, y, *rest = coords[name]
    return (int(x + rest[0]/2), int(y + rest[1]/2)) if len(rest) == 2 else (int(x), int(y))


def _slot_ready(frame, coords, idx):
    x, y = _center(coords, f"{PREFIX}第{'一二三四五六七八'[idx - 1]}个槽位")
    price = frame[y+10:y+34, x-2:x+48]
    # A white price alone is not readiness: the face must be lit, too.
    face = frame[y-29:y+16, x-30:x+21]
    return (int((price > 210).all(axis=2).sum()) >= 75
            and int((face.mean(axis=2) > 90).sum()) > 625)


def stone_repeater(frame, coords):
    """One ready repeater for a visibly empty native grey slab, never turf."""
    if (frame is None or frame.shape != (720, 1558, 3)
            or not _slot_ready(frame, coords, 2)):
        return None
    # The PI plants directly on these three slabs. They remain empty when
    # the 95-action loop reaches them during the repeater's cooldown. The
    # ordinary purple track (needs turf) and occupied cells do not qualify.
    for row in (3, 4, 2):
        x, y = _center(coords, f"{PREFIX}格子3_{row}")
        b, g, r = frame[y-41:y+23, x-34:x+36].astype("int16").transpose(2, 0, 1)
        stone = ((r > 43) & (r < 148) & (g >= r-9) & (g <= r+14)
                 & (b > r+4) & (b < r+43))
        leaves = (g > 103) & (g-r > 13) & (g-b > 44) & (b < 85)
        shell = (r > 162) & (r-g > 25) & (b < 88) & (g > 61)
        if stone.sum() > 2700 and leaves.sum() < 580 and shell.sum() < 360:
            return 3, row
    return None


def repair(frame, coords, *, critical_only=False):
    """Return a bounded BatchSwipe script. It does not acquire frames or emit input."""
    if frame is None or frame.shape != (720, 1558, 3):
        return ""
    def slot(idx):
        return f"{PREFIX}第{'一二三四五六七八'[idx - 1]}个槽位"

    def tile(col, row):
        return f"{PREFIX}格子{col}_{row}"

    def center(name):
        return _center(coords, name)

    def ready(idx):
        return _slot_ready(frame, coords, idx)

    def indicators(pos):
        x, y = center(tile(*pos))
        b, g, r = frame[y-39:y+27, x-39:x+39].astype("int16").transpose(2, 0, 1)
        bare = (r > 54) & (r < 142) & (g < 103) & (g > 32) & (b > 46) & (b < 128)
        bare &= (r > g+6) & (b > g+1) & (r > b-15) & (r < b+33)
        shell = (r > 166) & (g > 70) & (g < 172) & (r > g+40) & (b < 90)
        return int(bare.sum()), int(shell.sum())

    positions = PRIORITY
    if critical_only:
        # Insert only for the recorded early-boss breach: insufficient sun
        # (first price explicitly red, not merely cooling) AND lost rear turf.
        x, y = center(slot(1))
        b, g, r = frame[y+10:y+34, x-2:x+48].astype("int16").transpose(2, 0, 1)
        if int(((r > 135) & (g < 88) & (b < 105) & (r > g+62) & (r > b+62)).sum()) < 120:
            return ""
        positions = [(1, 3)]
        if indicators(positions[0])[0] <= 1100:
            return ""
    stats = {pos: indicators(pos) for pos in positions}
    # The sword animation ends the stage regardless of surviving blockers.
    # Each missing torch can halve the damage of an entire row. A stationary
    # turf patch is much greener than the cannon above it, and a standing
    # torch always has a trunk (the passing fireballs do not).
    def surface(pos):
        x, y = center(tile(*pos))
        b, g, r = frame[y-50:y+16, x-36:x+36].astype("int16").transpose(2, 0, 1)
        grass = (g > r+22) & (g > b+9) & (b > 41) & (g > 71) & (r < 120)
        bark = (r > 96) & (r < 220) & (g > 42) & (g < 141) & (b < 66) & (g-b > 18) & (r > g+37)
        leaves = (g > b+48) & (g > r+4) & (g > 133) & (b < 86)
        return int(grass.sum()), int(bark.sum()), int(leaves.sum())

    turf = [i for i in (6, 7) if ready(i)]
    bursts = []
    staged = set()

    def add(idx, pos):
        if idx in staged or len(bursts) >= 6:
            return False
        bursts.append(f"swipe:{slot(idx)},{tile(*pos)},65")
        staged.add(idx)
        return True

    def cover(pos):
        if not turf:
            return False
        return add(turf.pop(0), pos)

    missing = {pos for pos in positions if stats[pos][0] > 1100}
    surfaces = {pos: surface(pos) for pos in positions}
    empty = {pos for pos in positions if surfaces[pos][0] > 2800 and stats[pos][1] < 150}
    gaps = missing | empty
    rear = [p for p in positions if p[0] == 1 and p in gaps]

    # Rear blockers are the only thing that takes priority over restoring
    # a lit lane. Never spend two turf cooldowns on a single empty row while
    # another intact firing row is missing its torch.
    target = None
    if rear and (rear[0] in empty or cover(rear[0])):
        target = rear[0]
        for idx in (2, 5):
            if ready(idx):
                add(idx, target)

    fires = []
    if not critical_only:
        for row in ROWS:
            pos = (4, row)
            if pos not in gaps or surfaces[pos][1] > 650:
                continue
            strength = sum((col, row) not in gaps for col in (1, 2, 3))
            if strength:
                fires.append((strength, pos))
        fires.sort(key=lambda item: -item[0])  # stable: centre wins a tie
        if ready(4):
            for _, pos in fires:
                if pos in empty or cover(pos):
                    add(4, pos)
                    break

        if not fires or not ready(4):
            # The first gun can cost more than all the cheap repairs combined.
            # Spend on an exposed row before upgrading. Never send an upgrade
            # onto bare turf when the base card is still cooling down.
            if target and 2 in staged and ready(1):
                add(1, target)

        # Never divert a rear repair or delay a torch. Spend one base card
        # on a free native tile only after both have had first refusal.
        if not rear and 2 not in staged:
            stone = stone_repeater(frame, coords)
            if stone is not None:
                add(2, stone)

        for pos in positions:
            if pos[0] == 4 or pos == target or pos not in gaps:
                continue
            if pos in missing and not cover(pos):
                continue
            if ready(2):
                add(2, pos)
            if ready(5):
                add(5, pos)
            if not turf or len(bursts) >= 6:
                break

    # Flashing sun, not just the rightmost sunflower column: sword attacks
    # scatter the last available sun near the centre and the top two rows.
    b, g, r = frame[82:642, 551:1410].transpose(2, 0, 1)
    rim = (r > 245) & (g > 235) & (b < 140)
    core = (r > 248) & (g > 247) & (b > 150) & (b < 245)
    if int(rim.sum()) > 700 and int(core.sum()) > 900:
        collect = "multi:(" + ";".join(
            f"{row}阳光起始点,{row}阳光终点,100" for row in range(1, 6)) + ")"
        if not ready(2) or not target:
            bursts.insert(0, collect)
        else:
            bursts.append(collect)
    if not bursts:
        return ""
    return "@0.02;" + ";".join(bursts) + ";ref:地宫1无尽_识别_开始战斗;ref:地宫1无尽_结算;every:8"


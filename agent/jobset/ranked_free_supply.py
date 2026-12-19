"""Read-only, short-lived evidence for Chinese iOS ranked Endless free supply.

A badge is a *recent low-stock signal*, never a prediction of the next stock.
No touch, payment, runner or OCR lives in this module.
"""
QUALITIES = {"橙":"orange","紫":"purple","蓝":"blue","绿":"green","白":"white"}
LOW_BADGE = 2
LOOKAHEAD = 5


def needed_over_window(job, first, n=LOOKAHEAD):
    needs = {}
    for level in range(first, first+n):
        try:
            t = job.pick_table(level)
        except Exception:
            break  # layered sets such as the current one stop at 149
        for name in set(t.eff_slots(level % 5 == 0).values()):
            needs.setdefault(name, []).append(level)
    return needs


def low_priority(job, level, observations):
    """Prefer all, then quality of first upcoming required, lower observed stock on tie."""
    if type(level) is not int or level <= 0 or level%5 != 4 or not isinstance(observations,dict):
        return (), ()
    upcoming = needed_over_window(job, level+1)
    risks = []
    for name, value in observations.items():
        if not isinstance(value,(tuple,list)) or len(value)!=2 or name not in upcoming:
            continue
        q,stock = value
        if q not in QUALITIES or type(stock) is not int or not 0<=stock<=LOW_BADGE:
            continue
        visits = upcoming[name]
        risks.append((visits[0],stock,-len(visits),name,q))
    risks.sort()
    if not risks: return (), ()
    priority = tuple(dict.fromkeys(["all", *(QUALITIES[q] for _,_,_,_,q in risks)]))
    return priority, tuple((name,stock,q) for _,stock,_,name,q in risks)


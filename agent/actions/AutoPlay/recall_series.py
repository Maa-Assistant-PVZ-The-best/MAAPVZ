"""回忆之旅本机作业包。整组运行与连续打关共用同一份只读编号表。"""

import json

from agent.jobset import storage

from .core.common import AutoPlayError


RECALL_WORLD = "回忆之旅"
RECALL_DAYS = 8
PROTECT_GOAL = "生存并保护面临危险的植物"
RECALL_MODES = {"简单": "simple", "困难": "hard"}
# @ 不属于本机作业代码的合法字符。只按白名单解析，不拼接外部输入的路径。
_CODES = {
    f"@recall_{folder}_{day:02d}": (mode, day)
    for mode, folder in RECALL_MODES.items()
    for day in range(1, RECALL_DAYS + 1)
}


def is_recall_code(code):
    return isinstance(code, str) and code in _CODES


def read_recall_job(code, directory=None):
    """返回可在编辑器中另存的原始作业，也校验文件是否放错难度或关号。"""
    if not is_recall_code(code):
        raise AutoPlayError("回忆之旅作业编号无效")
    mode, day = _CODES[code]
    label = f"{RECALL_WORLD} · {mode}第 {day} 天"
    if directory is None:
        from .parsing.job import auto_play_dir

        directory = auto_play_dir(storage.DEFAULT_JOBS_DIR)
    path = directory / "recall" / RECALL_MODES[mode] / f"{day:02d}.json"
    try:
        if not path.is_file() or path.resolve() != path:
            raise AutoPlayError(f"{label} 缺少本机作业，请检查作业包文件 {path}")
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError) as exc:
        raise AutoPlayError(f"{label} 作业包文件无法读取") from exc
    level = raw.get("level") if isinstance(raw, dict) else None
    if (not isinstance(level, dict) or level.get("world") != RECALL_WORLD
            or level.get("mode") != mode or type(level.get("level")) is not int
            or level["level"] != day):
        raise AutoPlayError(f"{label} 作业包文件的世界、难度或关号不符")
    if "base" in raw:
        # 仅允许困难关显式复用同一天的普通阵容，不接受文件名、跨关引用或多层继承。
        if mode != "困难" or raw["base"] != f"@recall_simple_{day:02d}":
            raise AutoPlayError(f"{label} 只能复用同一天的简单作业")
        base = read_recall_job(raw.pop("base"), directory)
        raw = {**base, **raw, "level": {**base["level"], **level}}
    return raw


def load_recall_job(code, directory=None):
    from .parsing.job import normalize_editor_job

    raw = read_recall_job(code, directory)
    try:
        return normalize_editor_job(raw)
    except AutoPlayError as exc:
        mode, day = _CODES[code]
        raise AutoPlayError(f"{RECALL_WORLD} · {mode}第 {day} 天作业校验失败，{exc}") from exc


def load_recall_series(mode):
    """启动前一次性解析全部天数。缺少任一份作业都不能按全关启动。"""
    if not isinstance(mode, str) or mode not in RECALL_MODES:
        raise AutoPlayError("回忆之旅请选择简单或困难")
    return [(load_recall_job(code), 1) for code, (difficulty, _) in _CODES.items() if difficulty == mode]


def recall_catalog(directory=None):
    """作业包文件损坏时仍允许编辑其他作业，整组添加只展示完整的难度。"""
    jobs = []
    groups = {mode: [] for mode in RECALL_MODES}
    for code, (mode, day) in _CODES.items():
        try:
            raw = read_recall_job(code, directory)
        except AutoPlayError:
            continue
        jobs.append({"code": code, "level": raw["level"],
                     "name": str(raw.get("name") or f"{RECALL_WORLD} · {mode}第 {day} 天")})
        groups[mode].append(code)
    return jobs, [{"name": f"{RECALL_WORLD}·{mode}全关", "codes": codes}
                  for mode, codes in groups.items() if len(codes) == RECALL_DAYS]

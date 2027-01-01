"""选卡模板目录和植物名录。编辑器、作业预检和运行时均可独立使用。"""

# 仅依赖标准库，避免在编辑器端初始化图像库或 Maa。
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Tuple


class MissingPlantTemplate(ValueError):
    """指定的局内植物没有可用的整卡文件。"""


def _pick_resource_dir() -> Path:
    """优先读取发行包的 resource，开发仓库使用 assets/resource。"""
    root = Path(__file__).resolve().parent.parent.parent   # <根>/agent/select_plant/ -> <根>
    packaged = root / "resource"
    if packaged.is_dir():
        return packaged
    return root / "assets" / "resource"


RESOURCE_DIR = _pick_resource_dir()
PLANT_DIR = RESOURCE_DIR / "image" / "general" / "plants"

# 中英文对照表（中文名 -> 英文名/品质）
# 注意：对照表在 agent/select_plant/ 下，install.py 整树拷贝 agent/ -> 包里同位
DEFAULT_TABLE_MD = os.environ.get(
    "SELECT_PLANT_TABLE",
    str(Path(__file__).resolve().parent / "植物中英文对照表.md"),
)

# 无尽局外 80 选卡使用独立的品质目录和英文代号。
PLANT_QUALITY_FOLDER = {
    "橙": "orange_card",
    "紫": "purple_card",
    "蓝": "blue_card",
    "绿": "green_card",
    "白": "white_card",
}
_QUALITY_CELLS = set(PLANT_QUALITY_FOLDER)

# 仅登记名录与文件名的精确差异，OCR 误读规则单独维护。
_FILE_ALIASES = {"阿.开.木.木.": "阿开木木"}


def plant_key(plant: str) -> str:
    name = str(plant).strip()
    return _FILE_ALIASES.get(name, name)


# 正则: | 中文名 | `英文名` | 品质 |   （英文名用反引号包裹，品质为 橙/紫/蓝/绿/白）
_ROW_RE = re.compile(
    r"^\s*\|\s*(?P<zh>[^|]+?)\s*\|\s*`?(?P<en>[^`|]+?)`?\s*\|\s*(?P<quality>[橙紫蓝绿白])\s*\|"
)


def load_name_table(table_md=None):
    """解析 植物中英文对照表.md。

    返回中文名和英文名到同一条植物记录的映射。
    """
    table_md = table_md or DEFAULT_TABLE_MD
    table_path = Path(table_md)
    if not table_path.is_file():
        raise FileNotFoundError(f"找不到中英文对照表: {table_path}")

    mapping = {}
    for line in table_path.read_text(encoding="utf-8").splitlines():
        m = _ROW_RE.match(line)
        if not m:
            continue
        zh = m.group("zh").strip()
        en = m.group("en").strip()
        quality = m.group("quality").strip()
        if not zh or not en or quality not in _QUALITY_CELLS:
            continue
        # 英文参数也能找到以中文名保存的绿幕整卡。
        mapping[zh] = {"zh": zh, "en": en, "quality": quality}
        mapping.setdefault(plant_key(zh), mapping[zh])
        mapping.setdefault(en, mapping[zh])
        mapping.setdefault(en.lower(), mapping[zh])
    return mapping


def resolve(name, table_md=None):
    """把用户输入的中文名（或英文名）解析为 (英文名, 品质)。

    找不到时返回 (None, None)。
    """
    mapping = load_name_table(table_md)
    rec = mapping.get(str(name).strip())
    if not rec:
        return None, None
    return rec["en"], rec["quality"]


def endless_template_index(directory: Path, en=None) -> Dict[str, List[Path]]:
    """局外单个品质目录。普通图、同名编号图、原皮肤子目录依次作为候选。"""
    if not directory.is_dir() or directory.is_symlink():
        return {}
    target = en.lower() if en is not None else None
    index: Dict[str, List[Path]] = {}
    subdirs = []
    with os.scandir(directory) as entries:
        for entry in sorted(entries, key=lambda item: item.name.lower()):
            name = entry.name.lower()
            if name.endswith(".png") and entry.is_file(follow_symlinks=False):
                # 英文代号本身可以包含下划线，只移除最后的纯数字后缀。
                key = re.sub(r"_[0-9]+$", "", name[:-4])
                if target is None or key == target:
                    index.setdefault(key, []).append(Path(entry.path))
            elif (target is None or name == target) and entry.is_dir(follow_symlinks=False):
                subdirs.append((name, entry.path))
    for name, subdir in subdirs:
        with os.scandir(subdir) as files:
            paths = sorted(Path(f.path) for f in files if f.name.lower().endswith(".png")
                           and f.is_file(follow_symlinks=False))
        if paths:
            index.setdefault(name, []).extend(paths)
    return index


def scan_endless_images(root, rarity=None, en=None):
    """两个编辑器展示与选卡相同的首选图，只有编号图时也可用。"""
    out = {}
    for q, folder in PLANT_QUALITY_FOLDER.items():
        if rarity is not None and rarity != q:
            continue
        index = endless_template_index(Path(root) / folder, en)
        out[q] = {"images": {name: paths[0].relative_to(root).as_posix()
                             for name, paths in index.items()}}
    return out


# 整卡同名的普通、超装和备用图都归到一个中文名下。
_FILENAME = re.compile(r"[白绿蓝紫橙]_(?P<name>[^_]+)(?:_(?P<variant>\d+))?")


def template_variant(stem: str):
    """返回整卡文件名的数字后缀，普通图无序号。"""
    match = _FILENAME.fullmatch(stem)
    return match["variant"] if match else None


def plant_template_index() -> Dict[str, Tuple[Path, ...]]:
    """SelectPlants 和两个编辑器共用局内整卡目录，补图或移除图片后刷新清单。"""
    try:
        return _scan_plant_templates(PLANT_DIR, PLANT_DIR.stat().st_mtime_ns)
    except FileNotFoundError:
        return {}


@lru_cache(maxsize=1)
def _scan_plant_templates(directory: Path, _mtime_ns: int) -> Dict[str, Tuple[Path, ...]]:
    index: Dict[str, List[Path]] = {}
    for path in sorted(directory.glob("*.png")):
        match = _FILENAME.fullmatch(path.stem)
        if match and path.is_file() and not path.is_symlink():
            index.setdefault(match["name"], []).append(path)
    return {name: tuple(paths) for name, paths in index.items()}


def plant_templates(plant: str) -> List[Path]:
    name = plant_key(plant)
    if not name:
        raise MissingPlantTemplate("植物名为空，无法查找卡牌模板")
    templates = list(plant_template_index().get(name, ()))
    if not templates:
        raise MissingPlantTemplate(
            f"植物「{name}」没有卡牌模板（general/plants 下需有 "
            f"<颜色>_{name}.png 或 <颜色>_{name}_1.png）")
    return templates


# 备用图与超装的后缀都可为数字，仅名录登记的序号算超装。
def annotate_plant_templates(plants):
    """为编辑器的植物记录填入局内可用性和已收集的超装数。"""
    index = plant_template_index()
    for plant in plants:
        paths = index.get(plant_key(plant["name"]), ())
        expected = {str(n) for n in plant.get("super_variants", ())}
        variants = {template_variant(path.stem) for path in paths}
        count = len(expected & variants)
        plant["has_img"] = bool(paths)
        plant["super_count"] = count
        plant["super"] = "collected" if count else ("missing" if expected else "none")

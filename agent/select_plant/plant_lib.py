"""按品质查找局外模板，解析选卡图像和对应掩膜。"""

# 保留单独运行截图工具时的模块导入方式。
from functools import lru_cache
import os
from pathlib import Path

import numpy as np

if __package__:
    from .card_match import CardFace
    from .catalog import DEFAULT_TABLE_MD, PLANT_DIR, RESOURCE_DIR, load_name_table, resolve
else:
    from card_match import CardFace
    from catalog import DEFAULT_TABLE_MD, PLANT_DIR, RESOURCE_DIR, load_name_table, resolve


# 仅局外 80 株保留按品质和英文名查找的模板目录。
ENDLESS_TEMPLATE_DIR = os.environ.get(
    "SELECT_PLANT_ENDLESS_TEMPLATE_DIR",
    str(RESOURCE_DIR / "image" / "general" / "plant" / "plant_ref_endless"),
)

# 品质 -> 目录名（英文目录名，避免网页端/工具链的中文路径问题）
QUALITY_FOLDER = {
    "橙": "orange_card",
    "紫": "purple_card",
    "蓝": "blue_card",
    "绿": "green_card",
    "白": "white_card",
}


def quality_dir(template_dir, quality):
    """品质 -> 目录路径。"""
    folder = QUALITY_FOLDER.get(quality)
    if not folder:
        raise ValueError(f"未知品质: {quality!r}（应传入 橙/紫/蓝/绿/白）")
    return Path(template_dir) / folder


def resolve_templates(en_name, quality, template_dir=None):
    """返回无尽局外植物（英文名 + 品质）的全部候选模板 PNG 路径。

    - 平坦:        <品质>/<en>.png
    - 皮肤子夹:    <品质>/<en>/<en>*.png
    - 命中其一即算命中。

    返回 list[Path]；找不到返回 []
    """
    template_dir = template_dir or ENDLESS_TEMPLATE_DIR
    qdir = quality_dir(template_dir, quality)

    candidates = []

    # 对照表保留英文原名，资源文件名使用小写。兼容用户自定义模板目录里的旧拼写。
    filename = en_name.lower()
    flat = qdir / f"{filename}.png"
    if not flat.is_file() and filename != en_name:
        flat = qdir / f"{en_name}.png"
    if flat.is_file():
        candidates.append(flat)

    # 皮肤子文件夹（多个模板）
    subdir = qdir / filename
    if not subdir.is_dir() and filename != en_name:
        subdir = qdir / en_name
    if subdir.is_dir():
        for f in sorted(subdir.iterdir()):
            if f.is_file() and f.suffix.lower() == ".png":
                candidates.append(f)

    return candidates


# 选卡、锁卡和传送带共享解码后的只读模板。
@lru_cache(maxsize=256)
def load_template(path):
    """返回灰度图、掩膜和局内整卡参照。局外模板只有前两项有效。"""
    from PIL import Image

    with Image.open(path) as im:
        im = im.convert("RGBA")
    arr = np.asarray(im, dtype=np.uint8)  # HxWx4
    r = arr[..., 0].astype(np.float32)
    g = arr[..., 1].astype(np.float32)
    b = arr[..., 2].astype(np.float32)
    gray = 0.299 * r + 0.587 * g + 0.114 * b

    alpha = arr[..., 3].astype(np.float32)
    # 半透明按 alpha 作为 mask 权重（>=1 算有效）
    mask = (alpha > 16).astype(np.float32)
    if float(mask.sum()) <= 4.0:
        mask = None  # 无有效 alpha，当作普通图，走灰度匹配
    # 选卡、锁卡、传送带共用绿幕整卡，局外模板沿用原始 alpha。
    card = None
    if Path(path).resolve().parent == PLANT_DIR.resolve():
        if gray.shape != (70, 110):
            raise ValueError(f"局内绿幕模板必须为 110×70，检查 {Path(path).name}")
        keep = (g < 250) | (r > 10) | (b > 10)
        keep[:, 74:] = False           # 阶数和费用
        keep[15:52, 42:71] = False     # 模拟器按键提示
        keep[:23, :24] = False         # 家族标志
        keep[:7, :] = keep[-7:, :] = False
        mask = (keep & (alpha > 16)).astype(np.float32)
        if mask.sum() < 4:
            raise ValueError(f"局内绿幕模板缺少有效像素，检查 {Path(path).name}")
        card = CardFace(gray, mask, arr[..., 2::-1])
    gray.setflags(write=False)
    if mask is not None:
        mask.setflags(write=False)
    return gray, mask, card


def load_template_png(path):
    """保留原来只读取灰度图和掩膜的接口。"""
    gray, mask, _ = load_template(path)
    return gray, mask


# ===========================================================================
# 3. 图像读写（兼容中文路径）
# ===========================================================================


def imread_any(path, rgb=False):
    """读任意路径图片（含中文）-> numpy HxWx3 uint8（BGR 或 RGB）。"""
    from PIL import Image

    with Image.open(str(path)) as im:
        im = im.convert("RGB")
    arr = np.asarray(im, dtype=np.uint8)  # HxWx3
    # cv2 默认 BGR，PIL 为 RGB；这里统一转 BGR 以兼容既有 "cv2-match scenes" 语义
    if rgb:
        return arr
    return arr[..., ::-1].copy()


def bgr_to_gray(img):
    """HxWx3(BGR) -> HxW float32 灰度。"""
    b = img[..., 0].astype(np.float32)
    g = img[..., 1].astype(np.float32)
    r = img[..., 2].astype(np.float32)
    return 0.299 * r + 0.587 * g + 0.114 * b

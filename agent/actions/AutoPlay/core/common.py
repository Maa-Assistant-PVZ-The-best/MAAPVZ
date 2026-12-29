# -*- coding: utf-8 -*-
"""AutoPlay 公共层 —— 日志 / 截图 / 点击 / 分段滑动 / OCR / 模板匹配 / 路径。

设计约束（与仓库其它模块保持一致）：
  · 不 import cv2：目标 venv 没有 opencv，图像只用 numpy + PIL；
  · 一切路径从 __file__ 相对推算（开发仓库与发行包两种布局都认）；
  · 日志一律 stderr、带 [AutoPlay] 前缀；
  · 不依赖 MAA pipeline 节点，识别/动作全部走 Context 直调，方便单测与调试。

坐标一律是 **1280x720 横屏** 的游戏内坐标（MAA 截图同尺度）。
"""

from __future__ import annotations

import re
import sys
import time
# 模型：GPT-6，思考强度：未知
from html import escape
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

# 模型：GPT-6，思考强度：未知。编辑器只用路径与作业校验，图像与设备依赖在运行时加载。
if TYPE_CHECKING:
    import numpy as np


LOG_PREFIX = "[AutoPlay]"


# ---------------------------------------------------------------------------
# 日志
# ---------------------------------------------------------------------------
def log(msg: str) -> None:
    print(f"{LOG_PREFIX} {msg}", file=sys.stderr, flush=True)


def log_exc(where: str, exc: BaseException) -> None:
    import traceback

    log(f"❌ {where} 失败：{type(exc).__name__}: {exc}")
    traceback.print_exc(file=sys.stderr)


# 模型：GPT-6，思考强度：未知。整局进度和种植进度共用同一个临时提示，不改全局节点。
def _notify(context, message):
    node = "自动打关_作业提示"
    text = escape(message[:180]).replace("{", "&#123;").replace("}", "&#125;")
    try:
        context.run_action(node, pipeline_override={node: {
            "action": "DoNothing", "pre_delay": 0, "post_delay": 0,
            "focus": {"Node.Action.Starting": text},
        }})
    except Exception:
        log("宿主未能显示作业提示")


class AutoPlayError(RuntimeError):
    """作业/流程层面的可读错误：打日志后按任务失败返回。"""


# ---------------------------------------------------------------------------
# 路径
# ---------------------------------------------------------------------------
# core 子包位于 AutoPlay 下，按实际层级回到 agent。
AGENT_DIR = Path(__file__).resolve().parents[3]   # <root>/agent
REPO_ROOT = AGENT_DIR.parent                       # <root>


def resource_dir() -> Path:
    """资源根：发行包是 <root>/resource，开发仓库是 <root>/assets/resource。"""
    packaged = REPO_ROOT / "resource"
    if packaged.is_dir():
        return packaged
    return REPO_ROOT / "assets" / "resource"


RESOURCE_DIR = resource_dir()
IMAGE_DIR = RESOURCE_DIR / "image"


def image_path(rel: str) -> Path:
    """MAA 风格的模板相对路径 -> 磁盘绝对路径（相对 image/）。"""
    p = Path(rel)
    if p.is_absolute():
        return p
    return IMAGE_DIR / p


def rel_image_path(p: Path) -> str:
    """磁盘路径 -> MAA 模板相对路径（尽量相对 image/，失败则回退绝对路径）。"""
    p = Path(p).resolve()
    try:
        return p.relative_to(IMAGE_DIR.resolve()).as_posix()
    except Exception:
        return str(p)


def resolve_path(value: str, bases: Sequence[Path] = ()) -> Path:
    """把作业里写的路径解析成真实文件。

    依次尝试：绝对路径 -> 调用方给的基础目录 -> agent/ -> 仓库根。
    """
    p = Path(str(value)).expanduser()
    if p.is_absolute() and p.is_file():
        return p
    candidates: List[Path] = []
    if not p.is_absolute():
        for b in bases:
            candidates.append(Path(b) / p)
        candidates.append(AGENT_DIR / p)
        candidates.append(REPO_ROOT / p)
    candidates.append(p)
    for c in candidates:
        try:
            if c.is_file():
                return c.resolve()
        except OSError:
            continue
    raise AutoPlayError(f"找不到文件：{value}（尝试过 {len(candidates)} 个位置）")


# ---------------------------------------------------------------------------
# 停止检查
# ---------------------------------------------------------------------------
def is_stopped(context: Any) -> bool:
    """任务被用户在 GUI 里停止时，长循环要能及时退出。

    MAA 的 tasker 在停止期间 running 仍为 True（当前 action 返回后才变 False），
    所以要同时看 stopping / running 两个标记（与 SelectPlants 同一口径）。
    """
    try:
        t = getattr(context, "tasker", None)
        if t is None:
            return False
        for attr in ("stopping", "running"):
            v = getattr(t, attr, None)
            if callable(v):
                v = v()
            if attr == "stopping" and v is True:
                return True
            if attr == "running" and v is False:
                return True
        return False
    except Exception:
        return False


# 模型：GPT-6，思考强度：未知
def check_stop(context: Any, deadline: Optional[float] = None) -> None:
    if is_stopped(context):
        raise AutoPlayError("任务已被停止")
    if deadline is not None and time.time() >= deadline:
        raise AutoPlayError("脚本执行超时")


# ---------------------------------------------------------------------------
# 控制器动作
# ---------------------------------------------------------------------------
def controller_of(context: Any):
    """取 controller。

    ★ 必须**只取一次**并缓存：MAA 的 ``context.tasker.controller`` 每次访问都会
    重新取一个 Controller 包装对象；实测（2026-12-17，edit: AgentServer 代理模式）
    再取一次之后，用**旧**的包装对象截图会 `access violation`。
    把缓存挂在 context 上，同一次 custom action 内始终复用同一个对象。
    """
    cached = getattr(context, "_autoplay_controller", None)
    if cached is not None:
        return cached
    ctl = getattr(getattr(context, "tasker", None), "controller", None)
    if ctl is None:
        raise AutoPlayError("拿不到 controller（context.tasker.controller 为空）")
    try:
        setattr(context, "_autoplay_controller", ctl)
    except Exception:
        pass
    return ctl


# 模型：GPT-6，思考强度：未知。嵌套调用 SelectPlants、BatchSwipe 时只替换控制器访问，
# 识别、操作和停止信号仍由原 Context / Tasker 实时提供，不修改 Maa 对象。
class _CustomProxy:
    def __init__(self, source: Any, **overrides):
        self._source = source
        self.__dict__.update(overrides)

    def __getattr__(self, name: str):
        return getattr(self._source, name)


def custom_context(context: Any):
    tasker = _CustomProxy(context.tasker, controller=controller_of(context))
    return _CustomProxy(context, tasker=tasker)


def screencap(ctl: Any, retries: int = 3) -> np.ndarray:
    import numpy as np

    last: Optional[BaseException] = None
    for _ in range(max(1, retries)):
        try:
            img = ctl.post_screencap().wait().get()
            if img is not None and getattr(img, "size", 0) > 0:
                # ★ 必须深拷贝：MAA 的 ImageBuffer 随 Job 对象释放，直接返回会
                #   在稍后读像素时 access violation（2026-12-17 实测）。
                return np.array(img, copy=True)
        except Exception as e:  # pragma: no cover - 设备抖动
            last = e
        time.sleep(0.2)
    raise AutoPlayError(f"截图失败：{last}")


def click(ctl: Any, x: float, y: float, wait_ms: int = 60) -> None:
    ctl.post_click(int(round(x)), int(round(y))).wait()
    if wait_ms:
        time.sleep(wait_ms / 1000.0)


def drag(ctl: Any, x1: float, y1: float, x2: float, y2: float, duration_ms: int = 80) -> None:
    """单段直线滑动（按下 -> 直线移动 -> 抬起）。"""
    ctl.post_swipe(int(round(x1)), int(round(y1)),
                   int(round(x2)), int(round(y2)),
                   duration=int(duration_ms)).wait()


# 模型：GPT-6，思考强度：未知
def swipe_path(ctl: Any,
               points: Sequence[Sequence[float]],
               segment_ms: Sequence[int],
               hold_ms: Sequence[int],
               *, pause: Optional[Callable[[float], None]] = None) -> None:
    """按点序列做多段直线滑动。

    points:     [(x,y), ...] 至少 2 个，依次经过；
    segment_ms: 每段耗时（长度 = 点数-1）；
    hold_ms:    到达每个点后停留（长度 = 点数；最后一点通常 0）。
    pause:      局内传入可中断的等待函数（秒），零停留时也检查停止。

    实现方式：逐段 post_swipe（每段都是独立按下-移动-抬起），段与段之间按
    hold_ms 停一下。这样能严格保证「在起点按下 -> 经过每个中间点 -> 终点」，
    且每段时长独立。代价是段与段之间会抬一次手指（若需要「全程不抬手」的
    连续拖拽，应由 BatchSwipe 的 MultiSwipe/滑动处理，这里不做）。
    """
    pts = [(int(round(p[0])), int(round(p[1]))) for p in points]
    if len(pts) < 2:
        raise AutoPlayError(f"swipe 至少需要 2 个点，收到 {len(pts)} 个")
    n = len(pts) - 1
    seg = [int(v) for v in segment_ms]
    hold = [int(v) for v in hold_ms]
    if len(seg) == 1 and n > 1:
        seg = seg * n
    if len(seg) != n:
        raise AutoPlayError(f"segment_ms 长度应为 {n}，收到 {len(seg)}")
    if len(hold) != len(pts):
        raise AutoPlayError(f"hold_ms 长度应为 {len(pts)}，收到 {len(hold)}")
    for i, (x1, y1) in enumerate(pts):
        if pause is not None:
            pause(hold[i] / 1000.0)
        elif hold[i]:
            time.sleep(hold[i] / 1000.0)
        if i < n:
            x2, y2 = pts[i + 1]
            drag(ctl, x1, y1, x2, y2, seg[i])


# ---------------------------------------------------------------------------
# 识别（全部走 MAA 直调）
# ---------------------------------------------------------------------------
# 模型：GPT-6，思考强度：未知
def _ensure_direct():
    try:
        from maa.pipeline import JOCR, JRecognitionType, JTemplateMatch
    except ImportError as exc:
        raise AutoPlayError("当前 maa 版本不支持 run_recognition_direct，AutoPlay 无法识别") from exc
    return JOCR, JRecognitionType, JTemplateMatch


def _box_tuple(box: Any) -> Optional[Tuple[int, int, int, int]]:
    """兼容 maa 不同版本：box 可能是 Rect 对象，也可能是 [x,y,w,h] 列表。"""
    if box is None:
        return None
    if hasattr(box, "x"):
        return (int(box.x), int(box.y), int(box.w), int(box.h))
    if isinstance(box, (list, tuple)) and len(box) >= 4:
        return (int(box[0]), int(box[1]), int(box[2]), int(box[3]))
    return None


def ocr_all(context: Any, image: np.ndarray, roi: Sequence[int]) -> List[Dict[str, Any]]:
    """OCR 一个 ROI，返回全部结果 [{text, box, score}]，按 x 排序。"""
    JOCR, JRecognitionType, _ = _ensure_direct()
    if image is None:
        return []
    r = tuple(int(v) for v in roi)
    try:
        detail = context.run_recognition_direct(
            JRecognitionType.OCR, JOCR(roi=r), image)
    except Exception as e:
        log(f"OCR 异常（roi={r}）：{e}")
        return []
    if detail is None or not getattr(detail, "hit", False):
        return []
    out: List[Dict[str, Any]] = []
    for item in (getattr(detail, "all_results", None) or []):
        box = _box_tuple(getattr(item, "box", None))
        text = (getattr(item, "text", "") or "").strip()
        if box is None or not text:
            continue
        out.append({
            "text": text,
            "box": box,
            "score": float(getattr(item, "score", 0.0) or 0.0),
        })
    out.sort(key=lambda d: (d["box"][0], d["box"][1]))
    return out


def ocr_text(context: Any, image: np.ndarray, roi: Sequence[int]) -> str:
    items = ocr_all(context, image, roi)
    if not items:
        return ""
    # 取分数最高的一条；分数相同取最长文本
    items.sort(key=lambda d: (d["score"], len(d["text"])), reverse=True)
    return items[0]["text"]


def first_int(text: str) -> Optional[int]:
    m = re.search(r"\d+", str(text))
    return int(m.group(0)) if m else None


def read_number(context: Any, image: np.ndarray, roi: Sequence[int]) -> Optional[int]:
    """读 ROI 内的数字（把同一行里被 OCR 切开的数字拼回去）。"""
    items = [d for d in ocr_all(context, image, roi) if re.search(r"\d", d["text"])]
    if not items:
        return None
    items.sort(key=lambda d: d["box"][0])
    digits = "".join(re.sub(r"\D", "", d["text"]) for d in items)
    return int(digits) if digits else None


def read_bottom_number(context: Any, image: np.ndarray, roi: Sequence[int]) -> Optional[int]:
    """读 ROI 里最靠下那一行的数字 —— 卡槽里「阶数在上、费用在下」。

    实测（2026-12-17）：OCR 会把「50」拆成两个结果（"5" 和 "0"），只取最下面
    那一条会读成 5。这里把**同一行**（y 中心相差 ≤25px）的数字按 x 拼起来再转整数。
    """
    items = [d for d in ocr_all(context, image, roi) if re.search(r"\d", d["text"])]
    if not items:
        return None
    items.sort(key=lambda d: (d["box"][1] + d["box"][3] / 2.0, d["box"][0]))
    anchor = items[-1]
    ay = anchor["box"][1] + anchor["box"][3] / 2.0
    row = [d for d in items
           if abs((d["box"][1] + d["box"][3] / 2.0) - ay) <= 28]
    row.sort(key=lambda d: d["box"][0])
    digits = "".join(re.sub(r"\D", "", d["text"]) for d in row)
    return int(digits) if digits else None


def match(context: Any, image: np.ndarray, templates: Any,
          roi: Optional[Sequence[int]] = None,
          threshold: float = 0.7,
          green_mask: bool = False) -> Optional[Dict[str, Any]]:
    """模板匹配，返回 {box, score} 或 None。

    templates: 单个相对路径（"get_gold_coins/星系.png"）或路径列表。
    green_mask: true = 忽略纯绿 (0,255,0) 背景（绿幕模板，如星星/阶数图标）。
    """
    _, JRecognitionType, JTemplateMatch = _ensure_direct()
    if image is None:
        return None
    tpl = [templates] if isinstance(templates, (str, Path)) else list(templates)
    tpl = [rel_image_path(Path(t)) if isinstance(t, Path) else str(t) for t in tpl]
    r = tuple(int(v) for v in (roi if roi else (0, 0, 0, 0)))
    try:
        detail = context.run_recognition_direct(
            JRecognitionType.TemplateMatch,
            JTemplateMatch(template=tpl, roi=r, threshold=[float(threshold)],
                           green_mask=bool(green_mask)),
            image,
        )
    except Exception as e:
        log(f"模板匹配异常（{tpl}）：{e}")
        return None
    if detail is None or not getattr(detail, "hit", False) or detail.best_result is None:
        return None
    box = _box_tuple(getattr(detail.best_result, "box", None))
    if box is None:
        return None
    return {"box": box,
            "score": float(getattr(detail.best_result, "score", 0.0) or 0.0)}


def match_all(context: Any, image: np.ndarray, templates: Any,
              roi: Optional[Sequence[int]] = None,
              threshold: float = 0.7,
              green_mask: bool = False,
              method: int = 5) -> List[Dict[str, Any]]:
    """模板匹配的全部命中（detail.all_results），过滤 score>=threshold，按分数从高到低。"""
    _, JRecognitionType, JTemplateMatch = _ensure_direct()
    if image is None:
        return []
    tpl = [templates] if isinstance(templates, (str, Path)) else list(templates)
    tpl = [rel_image_path(Path(t)) if isinstance(t, Path) else str(t) for t in tpl]
    r = tuple(int(v) for v in (roi if roi else (0, 0, 0, 0)))
    try:
        detail = context.run_recognition_direct(
            JRecognitionType.TemplateMatch,
            JTemplateMatch(template=tpl, roi=r, threshold=[float(threshold)],
                           method=int(method), green_mask=bool(green_mask)),
            image,
        )
    except Exception as e:
        log(f"模板匹配异常（{tpl}）：{e}")
        return []
    if detail is None or not getattr(detail, "hit", False):
        return []
    out: List[Dict[str, Any]] = []
    for d in getattr(detail, "all_results", None) or []:
        box = _box_tuple(getattr(d, "box", None))
        if box is None:
            continue
        score = float(getattr(d, "score", 0.0) or 0.0)
        if score >= float(threshold):
            out.append({"box": box, "score": score})
    out.sort(key=lambda h: -h["score"])
    return out


def box_center(box: Sequence[int]) -> Tuple[int, int]:
    x, y, w, h = [int(v) for v in box[:4]]
    return x + w // 2, y + h // 2


# ---------------------------------------------------------------------------
# 像素小工具
# ---------------------------------------------------------------------------
def crop(image: np.ndarray, box: Sequence[int]) -> np.ndarray:
    x, y, w, h = [int(v) for v in box[:4]]
    H, W = image.shape[:2]
    x = max(0, min(x, W - 1))
    y = max(0, min(y, H - 1))
    w = max(1, min(w, W - x))
    h = max(1, min(h, H - y))
    return image[y:y + h, x:x + w]


def mean_saturation(image: np.ndarray, box: Sequence[int]) -> float:
    """ROI 平均饱和度（0..1）。卡牌变灰/冷却时明显下降。"""
    # 模型：GPT-6，思考强度：未知
    import numpy as np

    sub = crop(image, box).astype(np.float32)
    b, g, r = sub[..., 0], sub[..., 1], sub[..., 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    sat = np.where(mx > 1.0, (mx - mn) / np.maximum(mx, 1.0), 0.0)
    return float(sat.mean())


def mean_brightness(image: np.ndarray, box: Sequence[int]) -> float:
    import numpy as np

    sub = crop(image, box).astype(np.float32)
    return float((0.299 * sub[..., 2] + 0.587 * sub[..., 1] + 0.114 * sub[..., 0]).mean())


def point_brightness(image: np.ndarray, x: int, y: int, r: int = 4) -> float:
    """以 (x,y) 为中心的小方块平均亮度（用于数「亮着的豆点」）。"""
    return mean_brightness(image, [x - r, y - r, r * 2, r * 2])


# ---------------------------------------------------------------------------
# 轮询
# ---------------------------------------------------------------------------
# 模型：GPT-6，思考强度：未知
def wait_until(context: Any,
               predicate: Callable[[np.ndarray], bool],
               timeout_ms: int,
               interval_ms: int = 200,
               desc: str = "条件",
               tick: Optional[Callable[[], None]] = None,
               deadline: Optional[float] = None) -> bool:
    """轮询：predicate 每 interval 截一帧判定；tick 每 ~50ms 调一次（用于自动拾取在等待中推进）。

    tick 与 predicate 解耦：tick 可以频繁跑（用于推进扫描线），predicate 仍按
    interval 截图判定；predicate 命中即返回，tick 的进度保留到下次等待继续。
    """
    ctl = controller_of(context)
    start = time.time()
    timeout = max(0, int(timeout_ms)) / 1000.0
    last_log = 0.0
    next_pred = 0.0
    interval = max(0.02, interval_ms / 1000.0)
    while True:
        check_stop(context, deadline)
        if tick is not None:
            tick()
        now = time.time()
        if now >= next_pred:
            img = screencap(ctl)
            try:
                if predicate(img):
                    check_stop(context, deadline)
                    return True
            except AutoPlayError:
                raise
            except Exception as e:
                log(f"等待「{desc}」判定异常（继续）：{e}")
            next_pred = time.time() + interval
        elapsed = time.time() - start
        if elapsed >= timeout:
            log(f"⏳ 等待「{desc}」超时（{timeout_ms}ms）")
            return False
        if elapsed - last_log >= 5.0:
            log(f"… 仍在等待「{desc}」（已 {elapsed:.1f}s）")
            last_log = elapsed
        time.sleep(0.05)


# 模型：GPT-6，思考强度：未知。实机返回主界面时底栏先出现，转圈结束前点击会被吞掉。
def loaded_frame(context: Any) -> np.ndarray:
    frame = None

    def ready(img):
        nonlocal frame
        waiting = context.run_recognition("定位_全局_等待通讯", img)
        if waiting and waiting.hit:
            return False
        frame = img
        return True

    if not wait_until(context, ready, 30000, desc="界面加载完成"):
        raise AutoPlayError("等待界面加载超时，已停止导航")
    return frame


def save_debug(image: np.ndarray, tag: str) -> Optional[Path]:
    """失败时把截图落到 debug/autoplay/，方便回看（不参与流程）。"""
    try:
        from PIL import Image as _Image

        out = REPO_ROOT / "debug" / "autoplay"
        out.mkdir(parents=True, exist_ok=True)
        name = time.strftime("%Y%m%d_%H%M%S") + f"_{tag}.png"
        path = out / name
        _Image.fromarray(image[..., ::-1] if image.shape[-1] == 3 else image).save(path)
        log(f"📷 调试截图：{path}")
        return path
    except Exception as e:
        log(f"调试截图失败：{e}")
        return None


def frame_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """两帧相似度（0..1）：缩到 96x54 灰度后比较平均绝对差。"""
    try:
        # 模型：GPT-6，思考强度：未知
        import numpy as np
        from PIL import Image as _Image

        ga = np.asarray(_Image.fromarray(a[..., ::-1] if a.shape[-1] == 3 else a)
                        .convert("L").resize((96, 54)), dtype=np.float32)
        gb = np.asarray(_Image.fromarray(b[..., ::-1] if b.shape[-1] == 3 else b)
                        .convert("L").resize((96, 54)), dtype=np.float32)
        diff = float(np.abs(ga - gb).mean())
        return max(0.0, 1.0 - diff / 128.0)
    except Exception:
        return 0.0


def mask_light_text(image: np.ndarray, roi: Sequence[int], threshold: int = 190) -> np.ndarray:
    """颜色蒙版：把 ROI 里的亮色文字抠出来，返回「白底黑字」的新图（OCR 更容易读）。

    只在 ROI 内做；阈值是 RGB 三通道都 >= threshold 的像素算文字。用于地图上的
    白色关卡数字（用户 2026-12-18 要求 OCR 加颜色蒙版以缩小误差）。
    """
    import numpy as np

    sub = crop(image, roi).astype(np.uint8)
    mask = ((sub[..., 0] >= threshold) & (sub[..., 1] >= threshold)
            & (sub[..., 2] >= threshold))
    out = np.full(sub.shape, 255, dtype=np.uint8)
    out[mask] = 0
    return out

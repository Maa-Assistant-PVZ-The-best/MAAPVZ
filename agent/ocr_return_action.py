import json
import re
import sys
import time
import threading
# 模型：GPT-6，思考强度：未知
from functools import cache
from pathlib import Path
from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition
from maa.context import Context

# 模型：gpt-6.3-astra，思考强度：ultra
from agent import task_diagnostics as diag

# 直接 OCR 能力（用于“识别数字并比较”）。老版本不支持时降级为仅引用节点模式。
try:
    from maa.pipeline import JRecognitionType, JOCR
    _DIRECT_RECO = True
except Exception:
    _DIRECT_RECO = False


# ==================== 共用工具 ====================

_OCR_CACHE = {}          # key -> (timestamp, hit, text, num)
_OCR_CACHE_TTL = 3.0     # 秒


# 模型：GPT-6，思考强度：未知
_TREASURE = "幸运宝藏_识别幸运宝藏"
# 只允许明确的奖励名和短数量。未知 OCR 可能是弹窗、账号或输入内容。
_REWARD = re.compile(
    r"(?:恭喜(?:你|您)?)?(?:获得了?)?[：:]?"
    r"(?:(?P<before>[1-9][0-9]{0,5})[个枚颗张片]?)?"
    r"(?P<name>金币|钻石|红水晶|水晶|能量豆|装扮碎片|神器碎片|植物碎片|碎片|"
    r"普通宝箱|稀有宝箱|装扮碎片宝箱|超[Zz]钥匙|阳光|营养液|幸运草|"
    r"(?P<plant>[一-龥.]{2,16}?)(?:装扮碎片|碎片)?)"
    r"(?:[xX×*+]?(?P<after>[1-9][0-9]{0,5}))?[！!]?"
)


# 模型：GPT-6，思考强度：未知
@cache
def _reward_plants():
    # 模型：GPT-6，思考强度：未知。只读取随包提供的名录，不加载截图模块。
    from agent.select_plant.catalog import load_name_table
    table = Path(__file__).resolve().parent / "select_plant" / "植物中英文对照表.md"
    return frozenset(load_name_table(table))


def _reward_label(text):
    if not isinstance(text, str) or len(text) > 48:
        return None
    m = _REWARD.fullmatch(text.replace(" ", ""))
    if not m or (m["before"] and m["after"]):
        return None
    if m["plant"]:
        try:
            if m["plant"] not in _reward_plants():
                return None
        except (ImportError, OSError, UnicodeError):
            return None
    count = m["before"] or m["after"]
    return f"{m['name']}×{count}" if count else m["name"]


# 模型：GPT-6，思考强度：未知
def _treasure_text(detail):
    # 提示有时被 OCR 拆为名称和数量。只拼同一行相邻框，整句仍须通过奖励白名单。
    words = getattr(detail, "filtered_results", None) or []
    if len(words) < 2:
        return getattr(words[0] if words else detail.best_result, "text", "") or ""
    boxes = sorted(((*word.box, word.text) for word in words), key=lambda b: b[0])
    for (x, y, w, h, _), (nx, ny, nw, nh, _) in zip(boxes, boxes[1:]):
        gap = nx - (x + w)
        if not -min(w, nw) / 4 <= gap <= max(h, nh):
            return ""
        if abs((y + h / 2) - (ny + nh / 2)) > min(h, nh) / 2:
            return ""
    return "".join(box[-1] for box in boxes)


def _parse_param(raw):
    """兼容：dict / 单层 JSON 字符串 / 双层 JSON 字符串。"""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        for _ in range(2):
            try:
                parsed = json.loads(raw)
            except Exception:
                return None
            if isinstance(parsed, dict):
                return parsed
            raw = parsed
    return None


def _extract_number(text):
    m = re.search(r'-?\d+(?:\.\d+)?', text or "")
    if not m:
        return None
    s = m.group()
    return float(s) if "." in s else int(s)


def _parse_compare(compare):
    m = re.match(r'^\s*(<=|>=|==|!=|<|>)\s*(-?\d+(?:\.\d+)?)\s*$', str(compare or "").strip())
    if not m:
        return None
    return m.group(1), float(m.group(2))


def _do_compare(num, cmp_spec):
    if num is None or cmp_spec is None:
        return False
    op, bound = cmp_spec
    if op == "<":
        return num < bound
    if op == "<=":
        return num <= bound
    if op == ">":
        return num > bound
    if op == ">=":
        return num >= bound
    if op == "==":
        return num == bound
    if op == "!=":
        return num != bound
    return False


def _cache_key(recognition_name, roi=None):
    if roi and len(roi) == 4:
        return f"{recognition_name}|{int(roi[0])},{int(roi[1])},{int(roi[2])},{int(roi[3])}"
    return recognition_name


def _cached_reco(context, image, recognition_name, roi=None, ttl=_OCR_CACHE_TTL):
    """引用节点识别 + 短期缓存。返回 (hit, text, num)。"""
    # 模型：GPT-6，思考强度：未知。连续领奖共用同一个 ROI，每一帧都必须重新识别。
    treasure = recognition_name == _TREASURE
    key = _cache_key(recognition_name, roi)
    now = time.time()
    cached = None if treasure else _OCR_CACHE.get(key)
    if cached and now - cached[0] < ttl:
        return cached[1], cached[2], cached[3]

    try:
        override = {}
        if roi and len(roi) == 4:
            override[recognition_name] = {"roi": tuple(int(v) for v in roi)}
        detail = context.run_recognition(recognition_name, image, pipeline_override=override)
    except Exception:
        # 模型：gpt-6.3-astra，思考强度：ultra
        diag.record("OCR", "引用识别失败")
        return (False, "", None)

    hit = bool(detail is not None and detail.hit)
    text = ""
    num = None
    if hit:
        try:
            # 模型：GPT-6，思考强度：未知
            text = _treasure_text(detail) if treasure else getattr(detail.best_result, "text", "") or ""
            num = _extract_number(text)
        except Exception:
            pass

    if hit and not treasure:
        _OCR_CACHE[key] = (now, hit, text, num)
    return (hit, text, num)


# ==================== 旧版：CustomAction ====================

@AgentServer.custom_action("returnOCR")
class ReturnOCR(CustomAction):
    # 模型：gpt-6.3-astra，思考强度：ultra
    @diag.track
    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        if not argv.custom_action_param:
            return CustomAction.RunResult(success=True)

        param = _parse_param(argv.custom_action_param)
        if not isinstance(param, dict):
            # 模型：gpt-6.3-astra，思考强度：ultra
            diag.record("OCR", "识别参数格式错误")
            return CustomAction.RunResult(success=False)

        roi = param.get("roi", [])
        hold_position = param.get("hold_position", [])
        hold_before = param.get("hold_before", 0.0)
        click_before = param.get("click_before", [])
        wait_before = param.get("wait_before", 500)
        click_target = param.get("click_target", [])
        hold_after = param.get("hold_after", 0.0)
        compare = param.get("compare", "")
        recognition_name = param.get("recognition_name", "")
        ttl = float(param.get("ttl", _OCR_CACHE_TTL))

        if not compare and not recognition_name:
            return CustomAction.RunResult(success=False)

        def do_tap(box, hold_seconds=0.0):
            if not box or len(box) != 4:
                return
            x = box[0] + box[2] // 2
            y = box[1] + box[3] // 2
            if hold_seconds > 0:
                context.tasker.controller.post_swipe(x, y, x, y, duration=int(hold_seconds * 1000)).wait()
            else:
                context.tasker.controller.post_click(x, y).wait()

        hit = False
        text = ""
        num = None
        # 模型：GPT-6，思考强度：未知
        if hold_position and len(hold_position) == 4 and hold_before > 0:
            x = hold_position[0] + hold_position[2] // 2
            y = hold_position[1] + hold_position[3] // 2
            tasker = context.tasker
            controller = tasker.controller
            treasure = recognition_name == _TREASURE
            if tasker.stopping:
                return CustomAction.RunResult(success=False)
            try:
                if not controller.post_touch_down(x, y).wait().succeeded:
                    diag.record("OCR", "按下失败")
                    return CustomAction.RunResult(success=False)
                # 奖励名只在按住时出现。首帧不明确时保持同一次按压，最多补采两帧。
                for attempt in range(3 if treasure else 1):
                    time.sleep(hold_before if not attempt else 0.2)
                    if tasker.stopping:
                        break
                    try:
                        shot = controller.post_screencap().wait()
                        image = shot.get() if shot.succeeded else None
                    except Exception:
                        diag.record("OCR", "截图失败")
                        continue
                    if image is None:
                        continue
                    matched, value, number = self._recognize(context, image, param, ttl)
                    if matched:
                        hit, text, num = matched, value, number
                        if not treasure or _reward_label(text):
                            break
            finally:
                released = controller.post_touch_up().wait().succeeded
            if not released or tasker.stopping:
                return CustomAction.RunResult(success=False)
            if wait_before > 0:
                time.sleep(wait_before / 1000.0)
        elif click_before:
            do_tap(click_before, 0)
            if wait_before > 0:
                time.sleep(wait_before / 1000.0)
            image = context.tasker.controller.post_screencap().wait().get()
            hit, text, num = self._recognize(context, image, param, ttl)
        else:
            image = context.tasker.controller.post_screencap().wait().get()
            hit, text, num = self._recognize(context, image, param, ttl)

        if not hit:
            diag.record("OCR", "未匹配目标")
            return CustomAction.RunResult(success=False)

        # 模型：gpt-6.3-astra，思考强度：ultra
        # 保留宿主的 info: 协议。只展示白名单结果，不回显外部传入的前缀。
        # 模型：GPT-6，思考强度：未知
        if recognition_name == _TREASURE:
            label = _reward_label(text)
            diag.progress("幸运宝藏", "检查奖励", confirmed=bool(label))
            color = "SeaGreen" if label else "DarkOrange"
            message = label or "未能确认奖励内容，请在游戏中查看"
            print(f'info:<font color="{color}">幸运宝藏-{message}</font>', file=sys.stderr, flush=True)

        if click_target:
            do_tap(click_target, hold_after)

        return CustomAction.RunResult(success=True)

    def _recognize(self, context, image, param, ttl=_OCR_CACHE_TTL):
        if param.get("compare"):
            return self._number_compare(context, image, param)
        return self._node_reference(context, image, param, ttl)

    def _number_compare(self, context, image, param):
        if not _DIRECT_RECO:
            return (False, "", None)
        roi = param.get("roi")
        roi_t = tuple(int(v) for v in roi) if roi and len(roi) == 4 else (0, 0, 0, 0)
        try:
            ocr = JOCR(roi=roi_t)
            detail = context.run_recognition_direct(JRecognitionType.OCR, ocr, image)
        except Exception:
            # 模型：gpt-6.3-astra，思考强度：ultra
            diag.record("OCR", "识别数字失败")
            return (False, "", None)
        text = ""
        num = None
        if detail is not None and detail.hit and detail.best_result is not None:
            text = getattr(detail.best_result, "text", None) or ""
            num = _extract_number(text)
        cmp_spec = _parse_compare(param.get("compare"))
        return (_do_compare(num, cmp_spec), text, num)

    def _node_reference(self, context, image, param, ttl=_OCR_CACHE_TTL):
        name = param.get("recognition_name")
        if not name:
            return (True, "", None)
        roi = param.get("roi")
        hit, text, num = _cached_reco(context, image, name, roi, ttl)
        if param.get("compare"):
            cmp_spec = _parse_compare(param.get("compare"))
            return (_do_compare(num, cmp_spec), text, num)
        return (hit, text, num)

    # 保留原静态方法签名，避免外部引用失效
    _extract_number = staticmethod(_extract_number)
    _parse_compare = staticmethod(_parse_compare)
    _do_compare = staticmethod(_do_compare)


# ==================== 新版：CustomRecognition ====================

# ⚠️ 待删（零引用）：识别层数字比较闸门，功能被 DayLatchCheck 覆盖；
#    pipe/task/interface 全库零引用，可直接删。〔退役清单 2026-10-25〕
@AgentServer.custom_recognition("returnOCRReco")
class ReturnOCRRecognition(CustomRecognition):
    """识别层判断：
       - hit=True  → 本节点成立，走 next 第一个候选
       - hit=False → 本节点不成立，框架自动尝试 next 的下一个候选

    参数（三种模式任选）：
      1) 引用节点 + 数字比较（天数判断）：
         {"recognition_name": "通用_识别天数", "compare": ">=3", "ttl": 3}
      2) 仅引用节点：只要 hit 就成立
         {"recognition_name": "某识别节点"}
      3) 裸 OCR ROI + 数字比较：
         {"roi": [...], "compare": ">=100"}
    """
    # 模型：gpt-6.3-astra，思考强度：ultra
    @diag.track
    def analyze(self, context: Context, argv: CustomRecognition.AnalyzeArg):
        param = _parse_param(argv.custom_recognition_param)
        if not param:
            return CustomRecognition.AnalyzeResult(box=None, detail="no param")

        recognition_name = param.get("recognition_name")
        compare = param.get("compare")
        roi = param.get("roi")
        ttl = float(param.get("ttl", _OCR_CACHE_TTL))

        # 模式 1 / 2：引用节点
        if recognition_name:
            hit, text, num = _cached_reco(context, argv.image, recognition_name, roi, ttl)

            if compare:
                ok = _do_compare(num, _parse_compare(compare))
                if ok:
                    return CustomRecognition.AnalyzeResult(
                        box=(0, 0, 100, 100),
                        detail=f"{recognition_name}={num} {compare}"
                    )
                return CustomRecognition.AnalyzeResult(
                    box=None,
                    detail=f"{recognition_name}={num} not {compare}"
                )

            if hit:
                return CustomRecognition.AnalyzeResult(box=(0, 0, 100, 100), detail=text or "hit")
            return CustomRecognition.AnalyzeResult(box=None, detail="miss")

        # 模式 3：裸 OCR ROI + 比较
        if compare and _DIRECT_RECO:
            roi_t = tuple(int(v) for v in roi) if roi and len(roi) == 4 else (0, 0, 0, 0)
            try:
                ocr = JOCR(roi=roi_t)
                detail = context.run_recognition_direct(JRecognitionType.OCR, ocr, argv.image)
            except Exception:
                # 模型：gpt-6.3-astra，思考强度：ultra
                diag.record("OCR", "直接识别失败")
                return CustomRecognition.AnalyzeResult(box=None, detail="ocr fail")

            num = None
            text = ""
            if detail is not None and detail.hit and detail.best_result is not None:
                text = getattr(detail.best_result, "text", "") or ""
                num = _extract_number(text)

            if _do_compare(num, _parse_compare(compare)):
                return CustomRecognition.AnalyzeResult(box=(0, 0, 100, 100), detail=f"{text} ok")
            return CustomRecognition.AnalyzeResult(box=None, detail=f"{text} not {compare}")

        return CustomRecognition.AnalyzeResult(box=None, detail="no mode")


# ==================== 锁存（DayLatch，支持多 key） ====================

_LATCH_LOCK = threading.Lock()
_LATCH = {}   # key -> bool


@AgentServer.custom_recognition("DayLatchCheck")
class DayLatchCheck(CustomRecognition):
    """锁存判断（支持多把锁）：
       - 该 key 已锁 → 直接 hit，不再 OCR
       - 未锁 → OCR 比较，命中则锁定并 hit

       参数：
       {
           "key": "ge3",                           # 锁的标识，默认 "default"
           "recognition_name": "通用_识别天数",
           "compare": ">=3"
       }
    """
    # 模型：gpt-6.3-astra，思考强度：ultra
    @diag.track
    def analyze(self, context, argv):
        param = _parse_param(argv.custom_recognition_param) or {}
        key = param.get("key", "default")
        recognition_name = param.get("recognition_name", "通用_识别天数")
        compare = param.get("compare", ">=3")

        with _LATCH_LOCK:
            if _LATCH.get(key, False):
                return CustomRecognition.AnalyzeResult(
                    box=(0, 0, 100, 100), detail=f"[{key}] locked"
                )

        hit, _text, num = _cached_reco(context, argv.image, recognition_name, None, _OCR_CACHE_TTL)
        if hit and _do_compare(num, _parse_compare(compare)):
            with _LATCH_LOCK:
                _LATCH[key] = True
            # 模型：gpt-6.3-astra，思考强度：ultra
            diag.record("DayLatch", "已锁定天数")
            return CustomRecognition.AnalyzeResult(
                box=(0, 0, 100, 100), detail=f"[{key}] first hit {num}"
            )

        return CustomRecognition.AnalyzeResult(
            box=None, detail=f"[{key}] not yet (num={num})"
        )


@AgentServer.custom_action("DayLatchReset")
class DayLatchReset(CustomAction):
    """解锁：
       - 不传 key：清空所有锁
       - 传 key：只清该 key 的锁

       参数：{"key": "ge3"}  或  {}
    """
    # 模型：gpt-6.3-astra，思考强度：ultra
    @diag.track
    def run(self, context, argv):
        param = _parse_param(argv.custom_action_param) or {}
        key = param.get("key")
        with _LATCH_LOCK:
            if key is None:
                _LATCH.clear()
                # 模型：gpt-6.3-astra，思考强度：ultra
                diag.record("DayLatch", "已重置所有天数锁")
            else:
                _LATCH[key] = False
                diag.record("DayLatch", "已重置天数锁")
        return CustomAction.RunResult(success=True)

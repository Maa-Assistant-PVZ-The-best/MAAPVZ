# -*- coding: utf-8 -*-
"""创意庭院 —— 关卡 ID 的 OCR 提取与输入（CustomAction）。

对应节点
--------
创意庭院_OCRID   -> CreateYardOCRLevelID
    在 roi 内 OCR，把 "关卡ID：and*********" 解析成 "and*********" 存进单例。

创意庭院_InputID -> CreateYardInputLevelID
    从单例取出 ID，用 `input text` 输入到当前输入框。
"""

import json
import re
import shutil
import subprocess
from typing import Any, Dict, Optional, Tuple

from maa.agent.agent_server import AgentServer
from maa.context import Context
from maa.custom_action import CustomAction

# 模型：gpt-6.3-astra，思考强度：ultra
from agent import task_diagnostics as diag

try:
    from maa.pipeline import JRecognitionType, JOCR

    _DIRECT_OCR = True
except Exception:  # 老版本 maafw 没有 run_recognition_direct
    _DIRECT_OCR = False


# ===========================================================================
# 进程级单例：跨 CustomAction 保存变量
# ===========================================================================

class LevelIDStore:
    """进程级单例，跨 CustomAction 共享解析结果。

    用法：
        LevelIDStore().set("level_id", "and*********")
        LevelIDStore().get("level_id")
    """

    _instance: Optional["LevelIDStore"] = None
    _values: Dict[str, str] = {}

    def __new__(cls) -> "LevelIDStore":
        if cls._instance is None:
            inst = super().__new__(cls)
            inst._values = {}
            cls._instance = inst
        return cls._instance

    def set(self, key: str, value: str) -> None:
        self._values[key] = value or ""

    def get(self, key: str, default: str = "") -> str:
        return self._values.get(key, default)

    def clear(self, key: Optional[str] = None) -> None:
        if key is None:
            self._values.clear()
        else:
            self._values.pop(key, None)


LEVEL_ID_STORE = LevelIDStore()
DEFAULT_KEY = "level_id"

# 模型：GPT-6，思考强度：未知。只去掉完整的关卡编号标签，保留 OCR 对 1D、lD 的兼容。
_LEVEL_ID_RE = re.compile(r"关卡[ \t]*[Iil1][ \t]*[Dd][ \t]*[:：=]?[ \t]*")
_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")


def parse_level_id(text: str, keyword: str = "关卡ID") -> str:
    """OCR 和剪贴板共用完整字段校验，不从其他内容中猜测关卡编号。"""
    if not isinstance(text, str):
        return ""

    text = text.strip()
    m = _LEVEL_ID_RE.match(text)
    if not m and keyword and keyword != "关卡ID":
        kw = re.escape(keyword).replace(r"\ ", r"[ \t]*")
        m = re.match(kw + r"[ \t]*[:：=]?[ \t]*", text)
    if m:
        text = text[m.end():]

    # 64 是输入保护上限。兼容 and 前缀后的纯字母编码及带数字的其他编号。
    if not _TOKEN_RE.fullmatch(text):
        return ""
    if any(ch.isdigit() for ch in text) or (text.lower().startswith("and") and len(text) > 3):
        return text
    return ""


def _extract_text(detail) -> str:
    """从 RecognitionDetail（或兼容 dict 形态）里取出 OCR 文本。"""
    # 模型：GPT-6，思考强度：未知。未命中的 OCR 结果可能仍携带候选文本。
    hit = detail.get("hit") if isinstance(detail, dict) else getattr(detail, "hit", None)
    if detail is None or hit is False:
        return ""

    best = getattr(detail, "best_result", None)
    if best is not None:
        text = getattr(best, "text", None)
        if text:
            return str(text).strip()

    if isinstance(detail, dict):
        for key in ("best_result", "best"):
            item = detail.get(key)
            if isinstance(item, dict) and item.get("text"):
                return str(item["text"]).strip()

    for attr in ("text", "detail"):
        value = getattr(detail, attr, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _recognize_text(context: Context, image, roi) -> str:
    """在 roi 内跑一次 OCR，返回识别到的原始文本。"""
    x, y, w, h = (int(v) for v in roi)
    roi_t: Tuple[int, int, int, int] = (x, y, w, h)

    if _DIRECT_OCR and hasattr(context, "run_recognition_direct"):
        try:
            detail = context.run_recognition_direct(
                JRecognitionType.OCR, JOCR(roi=roi_t), image
            )
            text = _extract_text(detail)
            if text:
                return text
        except Exception:
            diag.record("CreateYardID", "改用节点识别")

    try:
        detail = context.run_recognition(
            "CreateYardOCRLevelID_OCR",
            image,
            pipeline_override={
                "CreateYardOCRLevelID_OCR": {
                    "recognition": "OCR",
                    "roi": list(roi_t),
                }
            },
        )
        return _extract_text(detail)
    except Exception:
        diag.record("CreateYardID", "识别失败")
        return ""


def _parse_param(raw) -> dict:
    """宽松解析 custom_action_param（dict / JSON 串 / 双层 JSON 串 / 空）。"""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        s = raw.strip()
        if len(s) >= 2 and s.startswith('"') and s.endswith('"'):
            s = s[1:-1]
        for _ in range(2):
            try:
                data = json.loads(s)
            except Exception:
                return {}
            if isinstance(data, dict):
                return data
            if not isinstance(data, str):
                return {}
            s = data
    return {}


# ===========================================================================
# CustomAction：OCR 提取关卡 ID
# ===========================================================================

@AgentServer.custom_action("CreateYardOCRLevelID")
class CreateYardOCRLevelID(CustomAction):
    """在指定 roi 内 OCR，解析出关卡 ID 并存入单例。

    custom_action_param:
        roi:     [x, y, w, h]，默认 [610, 210, 290, 45]
        keyword: 前缀关键字，默认 "关卡ID"
        key:     单例里的变量名，默认 "level_id"
    """

    DEFAULT_ROI = [610, 210, 290, 45]

    @diag.track
    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        param = _parse_param(argv.custom_action_param)

        roi = param.get("roi") or self.DEFAULT_ROI
        if not isinstance(roi, (list, tuple)) or len(roi) != 4:
            diag.record("CreateYardID", "使用默认识别区域")
            roi = self.DEFAULT_ROI

        keyword = str(param.get("keyword") or "关卡ID")
        key = str(param.get("key") or DEFAULT_KEY)
        # 模型：GPT-6，思考强度：未知。新发布时先失效旧编号，复玩只读缓存，不会触发此节点。
        LEVEL_ID_STORE.clear(key)

        try:
            image = context.tasker.controller.post_screencap().wait().get()
        except Exception:
            diag.record("CreateYardID", "截图失败")
            return CustomAction.RunResult(success=False)

        if image is None:
            diag.record("CreateYardID", "截图为空")
            return CustomAction.RunResult(success=False)

        raw_text = _recognize_text(context, image, roi)
        level_id = parse_level_id(raw_text, keyword)
        if not level_id:
            diag.record("CreateYardID", "未识别到关卡编号")
            diag.notice("CreateYardID", "未能识别本次发布的关卡编号，已停止搜索。")
            return CustomAction.RunResult(success=False)

        LEVEL_ID_STORE.set(key, level_id)
        diag.record("CreateYardID", "已识别关卡编号")
        return CustomAction.RunResult(success=True)


# ===========================================================================
# CustomAction：用 Shell input text 输入关卡 ID
# ===========================================================================

def _escape_input_text(text: str) -> str:
    """转义 adb shell `input text` 的特殊字符（空格必须写成 %s）。"""
    out = text.replace("\\", "\\\\")
    for ch in "\"'`$&|;<>()*?#~":
        out = out.replace(ch, "\\" + ch)
    return out.replace(" ", "%s")


def _controller_of(context: Context) -> Any:
    """兼容不同版本获取控制器对象。"""
    for path in ("tasker.controller", "controller", "_controller"):
        obj: Any = context
        for part in path.split("."):
            obj = getattr(obj, part, None)
            if obj is None:
                break
        if obj is not None:
            return obj
    return None


def _controller_info(context: Context) -> Dict[str, Any]:
    try:
        info = getattr(_controller_of(context), "info", None)
        # 模型：GPT-6，思考强度：未知。保留剪贴板输入原先对对象形式连接信息的支持。
        if isinstance(info, dict):
            return info
        return {k: getattr(info, k, None) for k in ("adb_path", "adb_serial")}
    except Exception:
        return {}


# run_action 里临时生成的节点名（无需预先存在）
_SHELL_NODE = "CreateYardInputLevelID_Shell"


def _input_text_via_shell_action(context: Context, text: str) -> bool:
    if not hasattr(context, "run_action"):
        return False

    shell_cmd = "input text " + _escape_input_text(text)
    node = _SHELL_NODE
    try:
        detail = context.run_action(
            node,
            pipeline_override={
                node: {
                    "action": {"type": "Shell", "param": {"cmd": shell_cmd}},
                    "next": [],
                }
            },
        )
    except Exception:
        diag.record("CreateYardID", "输入动作异常")
        return False

    if detail is None:
        diag.record("CreateYardID", "输入动作未启动")
        return False
    if not detail.success:
        diag.record("CreateYardID", "输入动作失败")
        return False

    diag.record("CreateYardID", "已通过动作输入")
    return True


def _input_text_via_shell(context: Context, text: str) -> bool:
    """依次尝试：原生 Shell action -> 直接调用 adb。"""
    shell_cmd = "input text " + _escape_input_text(text)

    if _input_text_via_shell_action(context, text):
        return True

    info = _controller_info(context)
    adb_path = info.get("adb_path") or shutil.which("adb")
    if not adb_path:
        diag.notice("CreateYardID", "未找到 adb，无法输入关卡编号。")
        return False

    adb_serial = info.get("adb_serial")
    cmd_line = [adb_path]
    if adb_serial:
        cmd_line += ["-s", adb_serial]
    cmd_line += ["shell", shell_cmd]

    try:
        result = subprocess.run(cmd_line, capture_output=True, text=True)
    except Exception:
        diag.record("CreateYardID", "调用输入工具异常")
        return False

    if result.returncode != 0:
        diag.record("CreateYardID", "调用输入工具失败")
        return False

    diag.record("CreateYardID", "已通过工具输入")
    return True


@AgentServer.custom_action("CreateYardInputLevelID")
class CreateYardInputLevelID(CustomAction):
    """从单例取出关卡 ID，用 Shell `input text` 输入。

    custom_action_param:
        key:  单例里的变量名，默认 "level_id"
        text: 直接指定要输入的文本（填了就忽略单例），默认空
    """

    @diag.track
    def run(self, context: Context, argv: CustomAction.RunArg) -> CustomAction.RunResult:
        param = _parse_param(argv.custom_action_param)

        key = str(param.get("key") or DEFAULT_KEY)
        text = str(param.get("text") or "").strip()

        if not text:
            text = LEVEL_ID_STORE.get(key, "")
        if not text:
            diag.record("CreateYardID", "缺少关卡编号")
            return CustomAction.RunResult(success=False)

        if _input_text_via_shell(context, text):
            diag.record("CreateYardID", "输入动作完成")
            return CustomAction.RunResult(success=True)
        return CustomAction.RunResult(success=False)

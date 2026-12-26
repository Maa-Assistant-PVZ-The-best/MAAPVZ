import json
import os
import sys
import time
from pathlib import Path

from maa.agent.agent_server import AgentServer
from maa.context import Context
from maa.custom_action import CustomAction

# 模型：gpt-6.3-astra，思考强度：ultra
from agent import task_diagnostics as diag
from PIL import Image

# 智能获取根目录（兼容开发与 PyInstaller 打包）
if getattr(sys, "frozen", False):
    ROOT_DIR = Path(sys.executable).parent
else:
    ROOT_DIR = Path(__file__).parent.parent

_screenshot_counter = {}
_offset_state_map = {}
_plant_states = {}
SCREENSHOT_DIR = ROOT_DIR / "screenshots"


def _get_plant_state(
    name: str, level: int = None, initial_count: int = None, initial_counts: dict = None
) -> dict:
    """获取或初始化指定植物的计数状态，支持单独设置某阶初始运行次数。
    如果状态已存在但对应阶的 run_counts 为 0，仍会应用 initial_count。
    """
    if name not in _plant_states:
        state = {
            "level": 1,
            "counts": {1: 0, 2: 0, 3: 0, 4: 0},
            "run_counts": {1: 0, 2: 0, 3: 0, 4: 0},
        }
        _plant_states[name] = state
    else:
        state = _plant_states[name]

    # 应用 initial_count（如果该阶尚未运行过）
    if initial_count is not None and level is not None and level in (1, 2, 3, 4):
        if state["run_counts"][level] == 0:
            state["run_counts"][level] = int(initial_count) - 1
    elif initial_counts:
        for k in (1, 2, 3, 4):
            if state["run_counts"][k] == 0:
                v = initial_counts.get(k) or initial_counts.get(str(k))
                if v is not None:
                    state["run_counts"][k] = int(v) - 1

    return state


@AgentServer.custom_action("CleanupMaafwBakLogs")
class CleanupMaafwBakLogs(CustomAction):
    @diag.track
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        try:
            keep_count = 3
            if argv.custom_action_param:
                param_dict = json.loads(argv.custom_action_param)
                count_value = param_dict.get("save_log_count", "")
                if count_value and str(count_value).isdigit():
                    keep_count = int(count_value)
            cleanup_maafw_bak_logs(context, keep_count=keep_count)
            return CustomAction.RunResult(success=True)
        except Exception:
            diag.notice("日志清理", "日志清理执行异常。")
            return CustomAction.RunResult(success=False)


def cleanup_maafw_bak_logs(context=None, keep_count: int = 3):
    try:
        debug_folder = ROOT_DIR / "debug"
        if not debug_folder.exists():
            diag.record("日志清理", "未找到日志目录")
            return
        log_files = list(debug_folder.glob("maafw.bak.*.log"))
        if not log_files:
            diag.record("日志清理", "未找到框架备份")
            return
        log_files.sort(reverse=True)
        to_delete = log_files[keep_count:]
        for f in to_delete:
            f.unlink()
        diag.record("日志清理", "清理完成", count=len(to_delete))
    except Exception:
        diag.notice("日志清理", "框架备份清理失败。")


def get_node_name_from_argv(argv):
    candidates = [
        "node",
        "node_name",
        "name",
        "task_node",
        "current_node",
        "recognition_name",
    ]
    for attr in candidates:
        if hasattr(argv, attr):
            val = getattr(argv, attr)
            if val is not None and isinstance(val, str):
                return val
    return None


# ⚠️ 待删（旧逻辑）：纵向偏移点击（点不中按步进挪着点），碎片挑战在用；
#    碎片挑战重构完后删除。替代：选卡→SelectPlants，种植→BatchSwipe。〔退役清单 2026-10-25〕
@AgentServer.custom_action("OffsetClick_y")
class OffsetClick(CustomAction):
    """原版：每次点击 x 增加 dx，每 max_hits 次后重置，重置时 y 减去 n，x 回到初始值+dx"""

    @diag.track
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        try:
            node_name = get_node_name_from_argv(argv)
            if node_name is None:
                diag.record("OffsetClick", "节点名缺失")
                node_name = "DefaultNode"

            key = f"OffsetState_{node_name}"
            state = _offset_state_map.get(key)

            param = {}
            if argv.custom_action_param:
                try:
                    param = json.loads(argv.custom_action_param)
                except:
                    pass

            initial_x = param.get("initial_x")
            initial_y = param.get("initial_y")
            if initial_x is None or initial_y is None:
                diag.record("OffsetClick", "缺少初始坐标")
                return CustomAction.RunResult(success=False)

            dx = param.get("dx", 50)
            max_hits = param.get("max_hits", 3)
            n = param.get("n", 100)

            if state is None:
                state = {
                    "current_x": initial_x,
                    "base_y_offset": 0,
                    "hit_count": 0,
                    "initial_x": initial_x,
                    "initial_y": initial_y,
                }
                _offset_state_map[key] = state
                diag.record("OffsetClick", "初始化纵向偏移")

            current_y = state["initial_y"] + state["base_y_offset"]
            will_reset = (state["hit_count"] + 1) >= max_hits

            if will_reset:
                new_offset = state["base_y_offset"] - n
                click_y = state["initial_y"] + new_offset
                click_x = state["initial_x"]
                diag.record("OffsetClick", "重置点击")
            else:
                click_x = state["current_x"]
                click_y = current_y
                diag.record("OffsetClick", "普通点击")

            context.tasker.controller.post_click(click_x, click_y, contact=0)

            if will_reset:
                state["current_x"] = state["initial_x"] + dx
                state["base_y_offset"] -= n
                state["hit_count"] = 0
                diag.record("OffsetClick", "纵向偏移已重置")
            else:
                state["current_x"] += dx
                state["hit_count"] += 1

            return CustomAction.RunResult(success=True)
        except Exception:
            diag.record("OffsetClick", "点击异常")
            return CustomAction.RunResult(success=False)


# ⚠️ 待删（旧逻辑）：横向偏移点击，埃及刷金币在用；刷金币重构完后删除。
#    替代：选卡→SelectPlants，种植→BatchSwipe。〔退役清单 2026-10-25〕
@AgentServer.custom_action("OffsetClick_x")
class OffsetClickSwapped(CustomAction):
    """
    交换版：每次点击 y 增加 dy，每 max_hits 次后重置，重置时 x 减去 n，y 回到初始值
    参数：
        initial_x, initial_y: 初始坐标（必需）
        dy: 每次点击 y 的增加量（默认 50）
        max_hits: 触发重置的点击次数（默认 3）
        n: 重置时 x 的减少量（默认 100）
    """

    @diag.track
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        node_name = get_node_name_from_argv(argv)
        if node_name is None:
            diag.record("OffsetClick", "节点名缺失")
            node_name = "DefaultNode"

        key = f"OffsetSwapped_{node_name}"
        state = _offset_state_map.get(key)

        param = {}
        if argv.custom_action_param:
            param = json.loads(argv.custom_action_param)

        initial_x = param.get("initial_x")
        initial_y = param.get("initial_y")
        if initial_x is None or initial_y is None:
            diag.record("OffsetClick", "缺少初始坐标")
            return CustomAction.RunResult(success=False)

        dy = param.get("dy", 50)
        max_hits = param.get("max_hits", 3)
        n = param.get("n", 100)

        if state is None:
            state = {
                "current_y": initial_y,
                "base_x_offset": 0,
                "hit_count": 0,
                "initial_x": initial_x,
                "initial_y": initial_y,
            }
            _offset_state_map[key] = state
            diag.record("OffsetClick", "初始化横向偏移")

        current_x = state["initial_x"] + state["base_x_offset"]
        will_reset = (state["hit_count"] + 1) >= max_hits

        if will_reset:
            new_x_offset = state["base_x_offset"] - n
            click_x = state["initial_x"] + new_x_offset
            click_y = state["initial_y"]
            diag.record("OffsetClick", "重置点击")
        else:
            click_x = current_x
            click_y = state["current_y"]
            diag.record("OffsetClick", "普通点击")

        context.tasker.controller.post_click(click_x, click_y, contact=0)

        if will_reset:
            state["current_y"] = state["initial_y"]
            state["base_x_offset"] -= n
            state["hit_count"] = 0
            diag.record("OffsetClick", "横向偏移已重置")
        else:
            state["current_y"] += dy
            state["hit_count"] += 1

        return CustomAction.RunResult(success=True)


# ⚠️ 待删（零引用）：按节点名单清偏移，被 ResetAllOffsets 取代；
#    pipe/task/interface 全库零引用，可直接删。〔退役清单 2026-10-25〕
@AgentServer.custom_action("ResetOffset")
class ResetOffset(CustomAction):
    """
    重置指定节点的偏移状态（使其下次点击时从初始值重新开始）
    参数（custom_action_param）可选：
    {
        "node_name": "节点名"   // 如果不提供，则使用当前执行此动作的节点名
    }
    """

    @diag.track
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        param = {}
        if argv.custom_action_param:
            param = json.loads(argv.custom_action_param)

        target_node = param.get("node_name")
        if target_node is None:
            target_node = get_node_name_from_argv(argv)

        if target_node is None:
            diag.record("OffsetClick", "重置目标缺失")
            return CustomAction.RunResult(success=False)

        key_y = f"OffsetState_{target_node}"
        key_x = f"OffsetSwapped_{target_node}"

        removed_y = _offset_state_map.pop(key_y, None) is not None
        removed_x = _offset_state_map.pop(key_x, None) is not None

        if removed_y or removed_x:
            diag.record("OffsetClick", "已重置偏移")
        else:
            diag.record("OffsetClick", "无需重置偏移")

        return CustomAction.RunResult(success=True)


# ⚠️ 待删（旧逻辑）：清 OffsetClick 系累计偏移，碎片挑战开局在用；
#    随 OffsetClick_x/_y 一起退役。〔退役清单 2026-10-25〕
@AgentServer.custom_action("ResetAllOffsets")
class ResetAllOffsets(CustomAction):
    """
    重置所有节点的偏移状态（清空整个状态字典）
    不需要任何参数
    """

    @diag.track
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        global _offset_state_map
        count = len(_offset_state_map)
        _offset_state_map.clear()
        diag.record("OffsetClick", "偏移已清空", count=count)
        return CustomAction.RunResult(success=True)


# 模型：gpt-6.3-astra，思考强度：ultra
# ---------- 点击并计数 ----------
# ⚠️ 待删（功能已关停）：定向测序列已下架（小工具界面只剩「暂无工具」）；
#    找图点击+按阶计数的整套测量件随功能一起删（含配套 pipe mini_tools/Detection_Order*.json）。〔退役清单 2026-10-25〕
@AgentServer.custom_action("ClickAndCount")
class ClickAndCount(CustomAction):
    @diag.track
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        param = {}
        if argv.custom_action_param:
            try:
                param = json.loads(argv.custom_action_param)
            except Exception:
                diag.record("ClickAndCount", "参数解析失败")
                return CustomAction.RunResult(success=False)

        template = param.get("template", "")
        plant_name = param.get("name", "default")
        specified_level = param.get("level", None)
        threshold = param.get("threshold", 0.7)
        roi = param.get("roi", None)
        delay = param.get("delay", 0)
        reset_after = param.get("reset_after", 0)
        initial_count = param.get("initial_count", None)
        initial_counts = param.get("initial_counts", None)
        force_initial = param.get("force_initial", False)

        # 处理 repeat 参数
        repeat_param = None
        if "repeat" in param:
            try:
                repeat_param = int(param["repeat"])
                if repeat_param < 1:
                    diag.record("ClickAndCount", "重复次数不足")
                    return CustomAction.RunResult(success=False)
            except (ValueError, TypeError):
                diag.record("ClickAndCount", "重复次数格式错误")
                return CustomAction.RunResult(success=False)

        if not template:
            diag.record("ClickAndCount", "模板缺失")
            return CustomAction.RunResult(success=False)

        # 合并初始化：仅调用一次 _get_plant_state，确保 initial_count 仅作用于 run_counts
        init_level = specified_level if specified_level is not None else 1
        state = _get_plant_state(
            plant_name,
            level=init_level,
            initial_count=initial_count,
            initial_counts=initial_counts,
        )

        level = specified_level if specified_level is not None else state["level"]
        if level not in (1, 2, 3, 4):
            diag.record("ClickAndCount", "阶数无效")
            return CustomAction.RunResult(success=False)

        # force_initial 现在只重置运行次数，不修改累计点击次数
        if force_initial and initial_count is not None:
            state["run_counts"][level] = int(initial_count) - 1
            diag.record("ClickAndCount", "计数已初始化")

        # 确定本次点击次数
        if repeat_param is not None:
            actual_repeat = repeat_param
        else:
            run_count = state["run_counts"][level] + 1
            state["run_counts"][level] = run_count
            actual_repeat = run_count

        diag.record("ClickAndCount", "准备识别", threshold=threshold, count=actual_repeat)

        recognition_param = {
            "recognition": "TemplateMatch",
            "template": template,
            "threshold": threshold,
        }
        if roi is not None:
            recognition_param["roi"] = roi

        reco = context.run_recognition(
            "click_and_count_recog",
            context.tasker.controller.cached_image,
            {"click_and_count_recog": recognition_param},
        )

        if reco is None:
            diag.record("ClickAndCount", "识别未返回结果")
            return CustomAction.RunResult(success=False)

        diag.record("ClickAndCount", "识别完成", confirmed=reco.hit)
        if hasattr(reco, "results") and reco.results:
            diag.record("ClickAndCount", "候选数量", count=len(reco.results))
            for res in reco.results[:5]:
                diag.record("ClickAndCount", "候选分数", score=res.score)
        elif reco.best_result:
            diag.record("ClickAndCount", "最佳匹配", score=reco.best_result.score)
        else:
            diag.record("ClickAndCount", "无候选结果")

        if not reco.hit:
            return CustomAction.RunResult(success=False)

        box = reco.best_result.box
        x = box[0] + box[2] // 2
        y = box[1] + box[3] // 2

        for i in range(actual_repeat):
            context.tasker.controller.post_click(x, y).wait()
            if delay > 0:
                time.sleep(delay / 1000.0)

        state["counts"][level] += actual_repeat
        if specified_level is None:
            state["level"] = level

        diag.record("ClickAndCount", "完成点击", count=actual_repeat)

        if (
            repeat_param is None
            and reset_after > 0
            and state["run_counts"][level] >= reset_after
        ):
            state["run_counts"][level] = 0
            diag.record("ClickAndCount", "运行次数已重置")

        return CustomAction.RunResult(success=True)


# ⚠️ 待删（功能已关停）：定向测序列的序数截图取证件，随功能一起删。〔退役清单 2026-10-25〕
@AgentServer.custom_action("TakeCountScreenshot")
class TakeCountScreenshot(CustomAction):
    # ...（未改动）
    @diag.track
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        param = {}
        if argv.custom_action_param:
            try:
                param = json.loads(argv.custom_action_param)
            except Exception:
                diag.record("SaveScreenshot", "参数解析失败")
                return CustomAction.RunResult(success=False)

        folder_name = param.get("name", "default")
        state = _get_plant_state("default")
        counts = state["counts"]
        total = sum(counts.values())
        if total == 0:
            diag.record("SaveScreenshot", "尚未点击")
            return CustomAction.RunResult(success=True)

        folder_path = SCREENSHOT_DIR / folder_name
        folder_path.mkdir(parents=True, exist_ok=True)

        filename = (
            f"一阶{counts[1]}次_"
            f"二阶{counts[2]}次_"
            f"三阶{counts[3]}次_"
            f"四阶{counts[4]}次.png"
        )
        filepath = folder_path / filename

        image = context.tasker.controller.cached_image
        if image is None:
            diag.record("SaveScreenshot", "截图为空")
            return CustomAction.RunResult(success=False)

        rgb_image = image[..., ::-1]
        Image.fromarray(rgb_image).save(str(filepath))
        diag.record("SaveScreenshot", "业务截图已保存")
        return CustomAction.RunResult(success=True)


# ⚠️ 待删（功能已关停）：ClickAndCount 计数表的清表件（含轮次），随定向测序列一起删。〔退役清单 2026-10-25〕
@AgentServer.custom_action("ResetPlantCount")
class ResetPlantCount(CustomAction):
    @diag.track
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        count = len(_plant_states)
        _plant_states.clear()
        diag.record("ClickAndCount", "计数已清空", count=count)
        return CustomAction.RunResult(success=True)


# ⚠️ 待删（功能已关停）：ClickAndCount 计数表只清点击保轮次的件，随定向测序列一起删。〔退役清单 2026-10-25〕
@AgentServer.custom_action("ResetCounts")
class ResetCounts(CustomAction):
    @diag.track
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        for plant_name, state in _plant_states.items():
            state["counts"] = {1: 0, 2: 0, 3: 0, 4: 0}
        diag.record("ClickAndCount", "点击次数已重置")
        return CustomAction.RunResult(success=True)


@AgentServer.custom_action("SaveScreenshot")
class SaveScreenshot(CustomAction):
    @diag.track
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        param = json.loads(argv.custom_action_param) if argv.custom_action_param else {}

        # 如果提供了 filename，直接使用（兼容旧用法）
        filename = param.get("filename")
        fmt = param.get("format", "png").lower()
        if fmt not in ("png", "jpg", "jpeg"):
            fmt = "png"

        # 如果未提供 filename，则使用 base_name 自动编号
        if filename is None:
            base_name = param.get("base_name", "screenshot")
            count = _screenshot_counter.get(base_name, 0)
            if count == 0:
                file_name = base_name
            else:
                file_name = f"{base_name}{count}"
            _screenshot_counter[base_name] = count + 1
            file_name = f"{file_name}.{fmt}"
        else:
            if not filename.endswith(f".{fmt}"):
                file_name = f"{filename}.{fmt}"
            else:
                file_name = filename

        # 处理保存路径（支持相对路径自动拼接 ROOT_DIR）
        save_dir = param.get("save_path", "./screenshots")
        save_path = Path(save_dir)
        if not save_path.is_absolute():
            save_path = ROOT_DIR / save_path
        save_path.mkdir(parents=True, exist_ok=True)
        filepath = save_path / file_name

        # 获取截图
        image = context.tasker.controller.cached_image
        if image is None:
            return CustomAction.RunResult(success=False)

        # 保存图片
        rgb_image = image[..., ::-1]  # BGR -> RGB
        Image.fromarray(rgb_image).save(str(filepath))
        diag.record("SaveScreenshot", "业务截图已保存")
        return CustomAction.RunResult(success=True)


# 模型：gpt-6.3-astra，思考强度：ultra
@AgentServer.custom_action("PasteClipboard")
class PasteClipboard(CustomAction):
    @diag.track
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        # ---------- 1. 确保 pyperclip 可用 ----------
        try:
            import pyperclip
        except ImportError:
            import subprocess, sys

            diag.record("PasteClipboard", "正在安装剪贴板组件")
            try:
                subprocess.check_call(
                    [sys.executable, "-m", "pip", "install", "pyperclip"]
                )
                import pyperclip

                diag.record("PasteClipboard", "剪贴板组件安装成功")
            except Exception:
                diag.notice("PasteClipboard", "剪贴板组件安装失败。")
                return CustomAction.RunResult(success=False)

        # ---------- 2. 读取剪贴板 ----------
        try:
            text = pyperclip.paste()
        except Exception:
            diag.notice("PasteClipboard", "无法读取剪贴板。")
            return CustomAction.RunResult(success=False)

        if not text:
            diag.record("PasteClipboard", "剪贴板为空")
            return CustomAction.RunResult(success=True)

        # ---------- 3. 获取 ADB 信息 ----------
        adb_path = None
        adb_serial = None

        # 3a. 尝试从控制器信息中获取（推荐）
        try:
            ctrl_info = context.tasker.controller.info
            if isinstance(ctrl_info, dict):
                adb_path = ctrl_info.get("adb_path")
                adb_serial = ctrl_info.get("adb_serial")
            else:
                adb_path = getattr(ctrl_info, "adb_path", None)
                adb_serial = getattr(ctrl_info, "adb_serial", None)
        except Exception:
            diag.record("PasteClipboard", "未获取到连接信息")

        # 3b. 如果失败，尝试从系统 PATH 中查找 adb
        if not adb_path:
            import shutil

            adb_path = shutil.which("adb")
            if not adb_path:
                diag.notice("PasteClipboard", "未找到 adb，请检查安装和 PATH。")
                return CustomAction.RunResult(success=False)

        # 如果序列号仍未获取，尝试从 adb devices 自动获取（仅当只有一个设备时）
        if not adb_serial:
            import subprocess

            try:
                result = subprocess.run(
                    [adb_path, "devices"], capture_output=True, text=True
                )
                lines = result.stdout.strip().split("\n")[1:]  # 跳过标题
                devices = [
                    line.split("\t")[0]
                    for line in lines
                    if line.strip() and "device" in line
                ]
                if len(devices) == 1:
                    adb_serial = devices[0]
                    diag.record("PasteClipboard", "已检测到设备")
                elif len(devices) > 1:
                    diag.notice("PasteClipboard", "检测到多个设备，请指定目标设备。")
                    # 这里可以继续执行，但可能出错，由用户自行选择
                else:
                    diag.notice("PasteClipboard", "没有已连接的设备。")
                    return CustomAction.RunResult(success=False)
            except Exception:
                diag.notice("PasteClipboard", "自动检测设备失败。")

        # ---------- 4. 转义文本 ----------
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        escaped = escaped.replace("\r\n", " ").replace("\n", " ")
        if len(escaped) > 3800:
            diag.notice("PasteClipboard", "内容过长，已截断至 3800 字符。")
            escaped = escaped[:3800]

        # ---------- 5. 执行 ADB 命令 ----------
        if adb_serial:
            cmd = f'"{adb_path}" -s {adb_serial} shell input text "{escaped}"'
        else:
            cmd = f'"{adb_path}" shell input text "{escaped}"'
        import subprocess

        result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        if result.returncode != 0:
            diag.record("PasteClipboard", "输入失败")
            return CustomAction.RunResult(success=False)
        else:
            diag.record("PasteClipboard", "发送成功")
            return CustomAction.RunResult(success=True)


# ============================================================
# 作业集（JobSet）：打开本地编辑网页
# ============================================================
import socket
import subprocess
import webbrowser

# ---- 平台检测 ----
# 优先级:显式环境变量 > Android 系统特征 > Linux + build.prop
_IS_ANDROID = (
    os.environ.get("MAA_JOB_EDITOR_ANDROID") == "1"
    or "ANDROID_ROOT" in os.environ
    or "ANDROID_DATA" in os.environ
    or (sys.platform.startswith("linux") and Path("/system/build.prop").is_file())
)

# 网页工具目录：<仓库根>/game_assist_tools/endless_setup
JOB_EDITOR_DIR = ROOT_DIR / "game_assist_tools" / "endless_setup"
JOB_EDITOR_SERVER = JOB_EDITOR_DIR / ("pvz_android.py" if _IS_ANDROID else "pvz.py")
JOB_EDITOR_URL = "http://127.0.0.1:5000"
JOB_EDITOR_LOG = JOB_EDITOR_DIR / "flask.log"


def _is_port_open(
    host: str = "127.0.0.1", port: int = 5000, timeout: float = 1.0
) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _pick_flask_python():
    """挑一个装了 flask 的解释器。

    Android：直接用 sys.executable（agent bundle 的 python3，
             flask 闭包已在 pure.zip 里）。用 `-c "import flask"` 探测一次。
    PC：原逻辑（.venv / install/python/python.exe 或 D:\\ana\\python.exe / python）。
    """
    if _IS_ANDROID:
        exe = sys.executable
        if not exe:
            diag.notice("OpenJobEditor", "缺少解释器，无法启动编辑器。")
            return None
        try:
            probe = subprocess.run(
                [exe, "-c", "import flask"],
                capture_output=True,
                timeout=10,
            )
            if probe.returncode != 0:
                diag.record("OpenJobEditor", "加载网页服务依赖失败")
                return None
        except Exception:
            diag.record("OpenJobEditor", "解释器检查失败")
            return None
        return exe

    # PC 原逻辑
    candidates = [
        sys.executable,
        # 发行包布局：install/python/python.exe / python/bin/python3
        str(ROOT_DIR / "python" / "python.exe"),
        str(ROOT_DIR / "python" / "bin" / "python3"),
        # 开发布局：<仓库根>/.venv
        str(ROOT_DIR / ".venv" / "Scripts" / "python.exe"),
        str(ROOT_DIR / ".venv" / "bin" / "python3"),
        r"D:\ana\python.exe",
        "python",
    ]
    for exe in candidates:
        if not exe:
            continue
        is_path = ("\\" in exe) or ("/" in exe)
        if is_path and not Path(exe).exists():
            continue
        try:
            probe = subprocess.run(
                [exe, "-c", "import flask"], capture_output=True, timeout=8
            )
            if probe.returncode == 0:
                return exe
        except Exception:
            continue
    return None


def _open_browser(url: str) -> bool:
    """Android 上优先 `am start`;PC 上 webbrowser.open。"""
    if _IS_ANDROID:
        try:
            r = subprocess.run(
                ["am", "start", "-a", "android.intent.action.VIEW", "-d", url],
                capture_output=True,
                timeout=5,
            )
            if r.returncode == 0:
                diag.record("OpenJobEditor", "已唤起浏览器")
                return True
            diag.record("OpenJobEditor", "未能唤起浏览器")
        except FileNotFoundError:
            diag.record("OpenJobEditor", "尝试系统浏览器")
        except Exception:
            diag.record("OpenJobEditor", "唤起浏览器异常")

    try:
        return bool(webbrowser.open(url))
    except Exception:
        diag.record("OpenJobEditor", "浏览器打开失败")
        return False


@AgentServer.custom_action("OpenJobEditor")
class OpenJobEditor(CustomAction):
    """打开作业集编辑网页；服务未启动则先拉起 Flask

    PC     :game_assist_tools/endless_setup/pvz.py
    Android:game_assist_tools/endless_setup/pvz_android.py
    """

    @diag.track
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        try:
            # 1) 校验网页工具存在
            if not JOB_EDITOR_SERVER.exists():
                diag.notice("OpenJobEditor", "未找到作业集编辑器。")
                return CustomAction.RunResult(success=False)

            # 2) 挑解释器
            exe = _pick_flask_python()
            if not exe:
                diag.notice("OpenJobEditor", "未找到安装了 Flask 的 Python 环境。")
                return CustomAction.RunResult(success=False)

            # 3) 构造启动参数
            env = os.environ.copy()
            popen_kwargs = {
                "cwd": str(JOB_EDITOR_DIR),
                "env": env,
            }

            if _IS_ANDROID:
                # 标记 Android 环境（给 pvz_android.py 留的钩子）
                env["MAA_JOB_EDITOR_ANDROID"] = "1"
                # PID 文件放到 endless_setup 目录（pi-root 下通常可写）
                env.setdefault(
                    "MAA_PVZ_EDITOR_PIDFILE",
                    str(JOB_EDITOR_DIR / ".maapvz_pvz_editor.pid"),
                )
                # 日志重定向到 endless_setup/flask.log，便于 adb / MFA 日志排查
                try:
                    log_fp = open(JOB_EDITOR_LOG, "ab", buffering=0)
                    log_fp.write(
                        f"\n\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} "
                        f"OpenJobEditor start {exe} {JOB_EDITOR_SERVER} =====\n".encode(
                            "utf-8"
                        )
                    )
                    popen_kwargs["stdout"] = log_fp
                    popen_kwargs["stderr"] = subprocess.STDOUT
                except OSError as e:
                    diag.notice("OpenJobEditor", "无法写入编辑器日志。")
            else:
                # PC 保持原行为：CREATE_NO_WINDOW（POSIX 上 getattr 返回 0 也可传，
                # 但只在 Windows 上加更清晰）
                popen_kwargs["creationflags"] = getattr(
                    subprocess, "CREATE_NO_WINDOW", 0
                )

            # 4) 后台拉起服务（--reuse：已在跑且是记录在案的实例就复用；
            #    端口被旧实例/残留 python 占着则由 pvz.py 自己杀掉接管——
            #    不能只靠"端口通了就直接用"，否则旧代码实例会一直吃请求）
            # --reuse：OpenJobEditor 呼出用——已在跑且是记录在案的实例就复用
            proc = subprocess.Popen(
                [exe, str(JOB_EDITOR_SERVER), "--reuse"],
                **popen_kwargs,
            )
            # Popen 已 dup fd 到子进程；父进程这边的 file object 可以关了
            log_fp = popen_kwargs.get("stdout")
            if log_fp is not None:
                try:
                    log_fp.close()
                except Exception:
                    pass

            # 5) 等待服务就绪（最多 12 秒）
            ready = False
            for _ in range(24):
                if _is_port_open():
                    ready = True
                    break
                time.sleep(0.5)

            if not ready:
                diag.notice("OpenJobEditor", "编辑器服务启动超时，请检查服务日志。")
                return CustomAction.RunResult(success=False)

            # 6) 打开浏览器
            ok = _open_browser(JOB_EDITOR_URL)
            if not ok:
                diag.notice("OpenJobEditor", f"请手动打开作业集编辑器 {JOB_EDITOR_URL}")

            if ok:
                diag.record("OpenJobEditor", "浏览器已打开")
            return CustomAction.RunResult(success=True)

        except Exception:
            diag.notice("OpenJobEditor", "编辑器启动异常。")
            return CustomAction.RunResult(success=False)

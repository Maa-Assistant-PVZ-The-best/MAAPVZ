import json
import os
import sys
import time
from pathlib import Path

from maa.agent.agent_server import AgentServer
from maa.context import Context
from maa.custom_action import CustomAction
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
        except Exception as e:
            print(f"日志清理执行异常: {e}")
            return CustomAction.RunResult(success=False)


def cleanup_maafw_bak_logs(context=None, keep_count: int = 3):
    try:
        debug_folder = ROOT_DIR / "debug"
        if not debug_folder.exists():
            print("[日志清理] debug文件夹不存在")
            return
        log_files = list(debug_folder.glob("maafw.bak.*.log"))
        if not log_files:
            print("[日志清理] 无符合格式的日志")
            return
        log_files.sort(reverse=True)
        to_delete = log_files[keep_count:]
        for f in to_delete:
            f.unlink()
        print(f"[日志清理] 完成!保留最新 {keep_count} 个日志")
    except Exception as e:
        print(f"[日志清理] 异常:{e}")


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
    attrs = [a for a in dir(argv) if not a.startswith("_")]
    print(f"[DEBUG] argv 属性: {attrs}")
    return None


# ⚠️ 待删（旧逻辑）：纵向偏移点击（点不中按步进挪着点），碎片挑战在用；
#    碎片挑战重构完后删除。替代：选卡→SelectPlants，种植→BatchSwipe。〔退役清单 2026-10-25〕
def _ios_offset_click(context, key, points):
    """Walk the mapped cells using the same cursor/reset keys as OffsetClick."""
    state = _offset_state_map.setdefault(key, {})
    index = state.get("ios_index", 0) % len(points)
    x, y = points[index]
    ok = context.tasker.controller.post_click(x, y, contact=0).wait().succeeded
    if ok:
        state["ios_index"] = index + 1
    return CustomAction.RunResult(success=ok)


@AgentServer.custom_action("OffsetClick_y")
class OffsetClick(CustomAction):
    """原版：每次点击 x 增加 dx，每 max_hits 次后重置，重置时 y 减去 n，x 回到初始值+dx"""

    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        try:
            node_name = get_node_name_from_argv(argv)
            if node_name is None:
                print(
                    "[OffsetClick] 警告：无法获取节点名称，使用固定键'DefaultNode'，状态可能串扰"
                )
                node_name = "DefaultNode"

            key = f"OffsetState_{node_name}"
            state = _offset_state_map.get(key)

            param = {}
            if argv.custom_action_param:
                try:
                    param = json.loads(argv.custom_action_param)
                except:
                    pass

            if param.get("ios_points") and os.environ.get("MAAPVZ_PLATFORM") == "ios":
                return _ios_offset_click(context, key, param["ios_points"])
            initial_x = param.get("initial_x")
            initial_y = param.get("initial_y")
            if initial_x is None or initial_y is None:
                print(f"[OffsetClick][{node_name}] 缺少 initial_x 或 initial_y")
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
                print(
                    f"[OffsetClick][{node_name}] 初始化: x={initial_x}, y基={initial_y}, dx={dx}, max_hits={max_hits}, n={n}"
                )

            current_y = state["initial_y"] + state["base_y_offset"]
            will_reset = (state["hit_count"] + 1) >= max_hits

            if will_reset:
                new_offset = state["base_y_offset"] - n
                click_y = state["initial_y"] + new_offset
                click_x = state["initial_x"]
                print(
                    f"[OffsetClick][{node_name}] 重置点击 ({click_x}, {click_y}) (第{state['hit_count']+1}次)"
                )
            else:
                click_x = state["current_x"]
                click_y = current_y
                print(
                    f"[OffsetClick][{node_name}] 正常点击 ({click_x}, {click_y}) (第{state['hit_count']+1}次)"
                )

            context.tasker.controller.post_click(click_x, click_y, contact=0)

            if will_reset:
                state["current_x"] = state["initial_x"] + dx
                state["base_y_offset"] -= n
                state["hit_count"] = 0
                print(
                    f"[OffsetClick][{node_name}] 重置后: y偏移={state['base_y_offset']}, x起点={state['current_x']}"
                )
            else:
                state["current_x"] += dx
                state["hit_count"] += 1

            return CustomAction.RunResult(success=True)
        except Exception as e:
            import traceback

            traceback.print_exc()
            print(f"OffsetClick 异常: {e}")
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

    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        node_name = get_node_name_from_argv(argv)
        if node_name is None:
            print(
                "[OffsetClick_x] 警告：无法获取节点名称，使用固定键'DefaultNode'，状态可能串扰"
            )
            node_name = "DefaultNode"

        key = f"OffsetSwapped_{node_name}"
        state = _offset_state_map.get(key)

        param = {}
        if argv.custom_action_param:
            param = json.loads(argv.custom_action_param)

        if param.get("ios_points") and os.environ.get("MAAPVZ_PLATFORM") == "ios":
            return _ios_offset_click(context, key, param["ios_points"])
        initial_x = param.get("initial_x")
        initial_y = param.get("initial_y")
        if initial_x is None or initial_y is None:
            print(f"[OffsetClick_x][{node_name}] 缺少 initial_x 或 initial_y")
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
            print(
                f"[OffsetClick_x][{node_name}] 初始化: x基={initial_x}, y基={initial_y}, dy={dy}, max_hits={max_hits}, n={n}"
            )

        current_x = state["initial_x"] + state["base_x_offset"]
        will_reset = (state["hit_count"] + 1) >= max_hits

        if will_reset:
            new_x_offset = state["base_x_offset"] - n
            click_x = state["initial_x"] + new_x_offset
            click_y = state["initial_y"]
            print(
                f"[OffsetClick_x][{node_name}] 重置点击 ({click_x}, {click_y}) (第{state['hit_count']+1}次)"
            )
        else:
            click_x = current_x
            click_y = state["current_y"]
            print(
                f"[OffsetClick_x][{node_name}] 正常点击 ({click_x}, {click_y}) (第{state['hit_count']+1}次)"
            )

        context.tasker.controller.post_click(click_x, click_y, contact=0)

        if will_reset:
            state["current_y"] = state["initial_y"]
            state["base_x_offset"] -= n
            state["hit_count"] = 0
            print(
                f"[OffsetClick_x][{node_name}] 重置后: x偏移={state['base_x_offset']}, y起点={state['current_y']}"
            )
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
            print("[ResetOffset] 错误：无法确定要重置的节点名")
            return CustomAction.RunResult(success=False)

        key_y = f"OffsetState_{target_node}"
        key_x = f"OffsetSwapped_{target_node}"

        removed_y = _offset_state_map.pop(key_y, None) is not None
        removed_x = _offset_state_map.pop(key_x, None) is not None

        if removed_y or removed_x:
            print(f"[ResetOffset] 已重置节点 '{target_node}' 的状态")
        else:
            print(f"[ResetOffset] 节点 '{target_node}' 没有偏移状态记录，无需重置")

        return CustomAction.RunResult(success=True)


# ⚠️ 待删（旧逻辑）：清 OffsetClick 系累计偏移，碎片挑战开局在用；
#    随 OffsetClick_x/_y 一起退役。〔退役清单 2026-10-25〕
@AgentServer.custom_action("ResetAllOffsets")
class ResetAllOffsets(CustomAction):
    """
    重置所有节点的偏移状态（清空整个状态字典）
    不需要任何参数
    """

    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        global _offset_state_map
        count = len(_offset_state_map)
        _offset_state_map.clear()
        print(f"[ResetAllOffsets] 已清空所有偏移状态，共 {count} 条记录")
        return CustomAction.RunResult(success=True)


# ---------- 点击并计数（已添加调试日志） ----------
# ⚠️ 待删（功能已关停）：定向测序列已下架（小工具界面只剩「暂无工具」）；
#    找图点击+按阶计数的整套测量件随功能一起删（含配套 pipe mini_tools/Detection_Order*.json）。〔退役清单 2026-10-25〕
@AgentServer.custom_action("ClickAndCount")
class ClickAndCount(CustomAction):
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        param = {}
        if argv.custom_action_param:
            try:
                param = json.loads(argv.custom_action_param)
            except Exception as e:
                print(f"[ClickAndCount] 参数解析失败: {e}")
                return CustomAction.RunResult(success=False)

        template = param.get("template", "")
        plant_name = param.get("name", "default")
        specified_level = param.get("level", None)
        threshold = param.get("threshold", 0.7)
        roi = param.get("roi", None)
        delay = param.get("delay", 0)
        reset_after = param.get("reset_after", 0)
        initial_count = param.get("initial_count", None)
        # 调试日志：打印接收到的 initial_count
        print(f"[ClickAndCount] 调试 - initial_count 原始值: {initial_count}")
        initial_counts = param.get("initial_counts", None)
        force_initial = param.get("force_initial", False)

        # 处理 repeat 参数
        repeat_param = None
        if "repeat" in param:
            try:
                repeat_param = int(param["repeat"])
                if repeat_param < 1:
                    print("[ClickAndCount] repeat 必须 >= 1")
                    return CustomAction.RunResult(success=False)
            except (ValueError, TypeError):
                print("[ClickAndCount] repeat 必须是整数")
                return CustomAction.RunResult(success=False)

        if not template:
            print("[ClickAndCount] 缺少 template 参数")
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
            print(f"[ClickAndCount] 无效的阶数 {level}，仅支持 1~4")
            return CustomAction.RunResult(success=False)

        # force_initial 现在只重置运行次数，不修改累计点击次数
        if force_initial and initial_count is not None:
            state["run_counts"][level] = int(initial_count) - 1
            print(
                f"[ClickAndCount] 强制初始化运行次数：{plant_name} {level}阶={initial_count - 1}"
            )

        # 确定本次点击次数
        if repeat_param is not None:
            actual_repeat = repeat_param
            mode_str = f"手动固定({actual_repeat}次)"
        else:
            run_count = state["run_counts"][level] + 1
            state["run_counts"][level] = run_count
            actual_repeat = run_count
            mode_str = f"自动递增(第{run_count}次运行)"

        try:
            res = context.tasker.controller.resolution
            print(f"[ClickAndCount] 当前截图分辨率: {res[0]}x{res[1]}")
        except:
            pass

        roi_str = f", roi={roi}" if roi else ""
        reset_str = (
            f", 重置阈值={reset_after}"
            if (reset_after > 0 and repeat_param is None)
            else ""
        )
        print(
            f"[ClickAndCount] 准备识别: 植物={plant_name}, 模板={template}, 阶数={level}, 阈值={threshold}, {mode_str}, 实际点击={actual_repeat}次, 延迟={delay}ms{roi_str}{reset_str}"
        )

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
            print("[ClickAndCount] 识别返回 None")
            return CustomAction.RunResult(success=False)

        print(f"[ClickAndCount] 识别完成，命中状态: {reco.hit}")
        if hasattr(reco, "results") and reco.results:
            print(f"[ClickAndCount] 候选结果数量: {len(reco.results)}")
            for idx, res in enumerate(reco.results[:5]):
                print(f"  候选{idx}: box={res.box}, score={res.score:.4f}")
        elif reco.best_result:
            print(
                f"[ClickAndCount] 最佳匹配: score={reco.best_result.score:.3f}, box={reco.best_result.box}"
            )
        else:
            print("[ClickAndCount] 未获取到任何候选结果（请检查资源包是否加载）")

        if not reco.hit:
            return CustomAction.RunResult(success=False)

        box = reco.best_result.box
        x = box[0] + box[2] // 2
        y = box[1] + box[3] // 2

        for i in range(actual_repeat):
            print(f"[ClickAndCount] 第 {i+1}/{actual_repeat} 次点击，坐标: ({x}, {y})")
            context.tasker.controller.post_click(x, y).wait()
            if delay > 0:
                time.sleep(delay / 1000.0)

        state["counts"][level] += actual_repeat
        if specified_level is None:
            state["level"] = level

        print(
            f"[ClickAndCount] 完成 {actual_repeat} 次点击 {plant_name} {level}阶，该阶累计点击: {state['counts'][level]}次"
        )

        if (
            repeat_param is None
            and reset_after > 0
            and state["run_counts"][level] >= reset_after
        ):
            state["run_counts"][level] = 0
            print(
                f"[ClickAndCount] {plant_name} {level}阶运行次数已达 {reset_after}，已重置为 0（下次从 1 开始）"
            )

        return CustomAction.RunResult(success=True)


# ⚠️ 待删（功能已关停）：定向测序列的序数截图取证件，随功能一起删。〔退役清单 2026-10-25〕
@AgentServer.custom_action("TakeCountScreenshot")
class TakeCountScreenshot(CustomAction):
    # ...（未改动）
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        param = {}
        if argv.custom_action_param:
            try:
                param = json.loads(argv.custom_action_param)
            except Exception as e:
                print(f"[TakeCountScreenshot] 参数解析失败: {e}")
                return CustomAction.RunResult(success=False)

        folder_name = param.get("name", "default")
        state = _get_plant_state("default")
        counts = state["counts"]
        total = sum(counts.values())
        if total == 0:
            print(f"[TakeCountScreenshot] 尚未点击过，不保存截图")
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
            print("[TakeCountScreenshot] 截图失败：cached_image 为空")
            return CustomAction.RunResult(success=False)

        rgb_image = image[..., ::-1]
        Image.fromarray(rgb_image).save(str(filepath))
        print(f"[TakeCountScreenshot] 截图已保存: {filepath}")
        return CustomAction.RunResult(success=True)


# ⚠️ 待删（功能已关停）：ClickAndCount 计数表的清表件（含轮次），随定向测序列一起删。〔退役清单 2026-10-25〕
@AgentServer.custom_action("ResetPlantCount")
class ResetPlantCount(CustomAction):
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        count = len(_plant_states)
        _plant_states.clear()
        print(
            f"[ResetPlantCount] 已清空所有植物计数器（含运行次数），共 {count} 条记录"
        )
        return CustomAction.RunResult(success=True)


# ⚠️ 待删（功能已关停）：ClickAndCount 计数表只清点击保轮次的件，随定向测序列一起删。〔退役清单 2026-10-25〕
@AgentServer.custom_action("ResetCounts")
class ResetCounts(CustomAction):
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        for plant_name, state in _plant_states.items():
            state["counts"] = {1: 0, 2: 0, 3: 0, 4: 0}
        print(f"[ResetCounts] 已重置所有植物的点击次数，保留运行次数")
        return CustomAction.RunResult(success=True)


@AgentServer.custom_action("SaveScreenshot")
class SaveScreenshot(CustomAction):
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
        print(f"[SaveScreenshot] 已保存: {filepath}")
        return CustomAction.RunResult(success=True)


@AgentServer.custom_action("PasteClipboard")
class PasteClipboard(CustomAction):
    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        if os.getenv("MAAPVZ_IOS_RUNTIME_CONFIG"):
            # The phone clipboard is not the Windows clipboard. Read the ID in game.
            from create_yard_id import CreateYardInputLevelID
            return CreateYardInputLevelID().run(context, argv)
        # ---------- 1. 确保 pyperclip 可用 ----------
        try:
            import pyperclip
        except ImportError:
            import subprocess, sys

            print("[PasteClipboard] pyperclip 未安装，正在自动安装...")
            try:
                subprocess.check_call(
                    [sys.executable, "-m", "pip", "install", "pyperclip"]
                )
                import pyperclip

                print("[PasteClipboard] pyperclip 安装成功")
            except Exception as e:
                print(f"[PasteClipboard] 自动安装失败: {e}")
                return CustomAction.RunResult(success=False)

        # ---------- 2. 读取剪贴板 ----------
        try:
            text = pyperclip.paste()
        except Exception as e:
            print(f"[PasteClipboard] 读取剪贴板失败: {e}")
            return CustomAction.RunResult(success=False)

        if not text:
            print("[PasteClipboard] 剪贴板为空")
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
        except Exception as e:
            print(f"[PasteClipboard] 从控制器获取 ADB 信息失败: {e}")

        # 3b. 如果失败，尝试从系统 PATH 中查找 adb
        if not adb_path:
            import shutil

            adb_path = shutil.which("adb")
            if not adb_path:
                print("[PasteClipboard] 未找到 adb，请确保 adb 已安装并在 PATH 中")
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
                    print(f"[PasteClipboard] 自动检测到设备: {adb_serial}")
                elif len(devices) > 1:
                    print("[PasteClipboard] 检测到多个设备，请手动指定序列号")
                    # 这里可以继续执行，但可能出错，由用户自行选择
                else:
                    print("[PasteClipboard] 未检测到已连接的设备")
                    return CustomAction.RunResult(success=False)
            except Exception as e:
                print(f"[PasteClipboard] 自动检测设备失败: {e}")

        # ---------- 4. 转义文本 ----------
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        escaped = escaped.replace("\r\n", " ").replace("\n", " ")
        if len(escaped) > 3800:
            print(f"[PasteClipboard] 文本过长，截断至 3800 字符")
            escaped = escaped[:3800]

        # ---------- 5. 执行 ADB 命令 ----------
        if adb_serial:
            cmd = f'"{adb_path}" -s {adb_serial} shell input text "{escaped}"'
        else:
            cmd = f'"{adb_path}" shell input text "{escaped}"'
        print(f"[PasteClipboard] 执行命令: {cmd[:200]}...")
        import subprocess

        result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        if result.returncode != 0:
            print(
                f"[PasteClipboard] 执行失败 (code {result.returncode}): {result.stderr}"
            )
            return CustomAction.RunResult(success=False)
        else:
            print(f"[PasteClipboard] 发送成功，文本长度: {len(text)}")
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
            print("[OpenJobEditor] sys.executable 为空，无法启动编辑器")
            return None
        try:
            probe = subprocess.run(
                [exe, "-c", "import flask"],
                capture_output=True,
                timeout=10,
            )
            if probe.returncode != 0:
                err = (probe.stderr or b"").decode("utf-8", "replace").strip()[:300]
                print(f"[OpenJobEditor] bundle 解释器 import flask 失败：{err}")
                return None
        except Exception as e:
            print(f"[OpenJobEditor] 探测 bundle 解释器失败：{type(e).__name__}: {e}")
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
                print("[OpenJobEditor] am start 打开浏览器成功")
                return True
            err = (r.stderr or b"").decode("utf-8", "replace").strip()
            print(f"[OpenJobEditor] am start 失败：{err or r.returncode}")
        except FileNotFoundError:
            print("[OpenJobEditor] 未找到 am 命令，回落到 webbrowser")
        except Exception as e:
            print(f"[OpenJobEditor] am start 异常：{type(e).__name__}: {e}")

    try:
        return bool(webbrowser.open(url))
    except Exception as e:
        print(f"[OpenJobEditor] webbrowser.open 异常：{type(e).__name__}: {e}")
        return False


def _tail_log(lines: int = 30) -> None:
    """启动失败时打印日志尾部（Android 排查用）。"""
    if not JOB_EDITOR_LOG.is_file():
        return
    try:
        text = JOB_EDITOR_LOG.read_text(encoding="utf-8", errors="replace")
        for line in text.splitlines()[-lines:]:
            print(f"    {line}")
    except Exception as e:
        print(f"[OpenJobEditor] 读取日志失败：{type(e).__name__}: {e}")


@AgentServer.custom_action("OpenJobEditor")
class OpenJobEditor(CustomAction):
    """打开作业集编辑网页；服务未启动则先拉起 Flask

    PC     :game_assist_tools/endless_setup/pvz.py
    Android:game_assist_tools/endless_setup/pvz_android.py
    """

    def run(
        self, context: Context, argv: CustomAction.RunArg
    ) -> CustomAction.RunResult:
        try:
            # 1) 校验网页工具存在
            if not JOB_EDITOR_SERVER.exists():
                print(f"[OpenJobEditor] 找不到网页工具: {JOB_EDITOR_SERVER}")
                return CustomAction.RunResult(success=False)

            # 2) 挑解释器
            exe = _pick_flask_python()
            if not exe:
                print("[OpenJobEditor] 未找到装了 flask 的 Python")
                if not _IS_ANDROID:
                    print(
                        r"    .venv\Scripts\python.exe -m pip install -r requirements.txt"
                    )
                return CustomAction.RunResult(success=False)

            # 3) 构造启动参数
            env = os.environ.copy()
            # The desktop MXU agent and its editor must share the install's
            # jobs/current.json, even with an old MAAPVZ_DIR in the shell profile.
            if not _IS_ANDROID and env.get("PI_CONTROLLER"):
                env["MAAPVZ_DIR"] = str(ROOT_DIR.resolve())
            if not _IS_ANDROID:
                # Both desktop entries use the original editor's identity-aware launch.
                env.pop("MAAPVZ_IOS_RUNTIME_CONFIG", None)
                env.pop("MAAPVZ_EDITOR_OWNER", None)
                if sys.platform == "win32" and env.get("PI_CONTROLLER"):
                    # Agent 和 --open-browser 都可能在一次任务后退出。只绑定真实桌面宿主。
                    import exit_watchdog
                    owner, _ = exit_watchdog._watch_owner(exit_watchdog._ancestor_chain())
                    if owner:
                        env["MAAPVZ_EDITOR_OWNER"] = str(owner[0])
                proc = subprocess.run(
                    [exe, "-X", "utf8", "-B", str(JOB_EDITOR_SERVER), "--open-browser"],
                    cwd=JOB_EDITOR_DIR, env=env, capture_output=True,
                    text=True, encoding="utf-8", errors="replace", timeout=20,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                if proc.stdout or proc.stderr:
                    print((proc.stdout + proc.stderr).strip())
                return CustomAction.RunResult(success=proc.returncode == 0)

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
                    print(f"[OpenJobEditor] 打开日志文件失败（继续不重定向）：{e}")
            # Android continues to use the existing pvz_android.py launcher.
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
                print("[OpenJobEditor] 服务启动超时")
                if _IS_ANDROID:
                    _tail_log(30)
                else:
                    print(f"[OpenJobEditor] 看日志: {JOB_EDITOR_LOG}")
                return CustomAction.RunResult(success=False)

            # 6) 打开浏览器
            ok = _open_browser(JOB_EDITOR_URL)
            if not ok:
                print(
                    f"[OpenJobEditor] 无法自动打开浏览器，请手动访问 {JOB_EDITOR_URL}"
                )

            print(f"[OpenJobEditor] 已打开 {JOB_EDITOR_URL}（解释器: {exe}）")
            return CustomAction.RunResult(success=True)

        except Exception as e:
            import traceback

            traceback.print_exc()
            print(f"[OpenJobEditor] 异常: {type(e).__name__}: {e}")
            return CustomAction.RunResult(success=False)

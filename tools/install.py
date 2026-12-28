import sys
import io

# 修复 Windows 控制台编码
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')
from pathlib import Path

import shutil
import sys

try:
    import jsonc
except ModuleNotFoundError as e:
    raise ImportError(
        "Missing dependency 'json-with-comments' (imported as 'jsonc').\n"
        f"Install it with:\n  {sys.executable} -m pip install json-with-comments\n"
        "Or add it to your project's requirements."
    ) from e

from configure import configure_ocr_model


working_dir = Path(__file__).parent.parent.resolve()
version = len(sys.argv) > 1 and sys.argv[1] or "v0.0.1"

# the first parameter is self name
if sys.argv.__len__() < 4:
    print("Usage: python install.py <version> <os> <arch> [mfa|mxu]")
    print("Example: python install.py v1.0.0 win x86_64")
    print("         python install.py v1.0.0 win x86_64 mxu")
    sys.exit(1)

os_name = sys.argv[2]
arch = sys.argv[3]
# 第四个参数选择发行包形态：mfa（默认，MFAAvalonia）或 mxu（MXU）。
# 两者共用 resource / agent / 网页工具，UI 宿主、更新 RID 和 MaaFramework 的摆放位置不同：
#   MFA: runtimes/<rid>/native + MaaAgentBinary
#   MXU: maafw/ + maafw/MaaAgentBinary（目录约定见 https://github.com/MaaXYZ/MXU）
target = sys.argv[4].lower() if len(sys.argv) > 4 else "mfa"
if target not in ("mfa", "mxu"):
    print(f"Unknown install target: {target} (expected 'mfa' or 'mxu')")
    sys.exit(1)

install_path = working_dir / ("install-mxu" if target == "mxu" else "install")


# 模型：gpt-6.3-astra，思考强度：ultra
# copytree 不读取 .gitignore。开发作业、故障现场和 /save_config 的本机输出
# 都可能在源目录里；过滤具体名称，保留 pipeline/dbug/debug.json 等正式资源。
def _local_artifact(parent: Path, name: str) -> bool:
    name = name.casefold()
    return (
        name in {
            "jobs", "debug", "log", "logs", ".tmp_logs", ".tmp_maafw_logs",
            "cache", ".cache", "__pycache__", ".pytest_cache", ".mypy_cache",
            ".ruff_cache", ".venv", ".ds_store", "thumbs.db",
            "maa_option.json", "maa_pi_config.json", ".env",
        }
        or (parent.name.casefold() == "endless_setup" and name == "config.json")
        or name.endswith((".log", ".pid", ".pyc", ".pyo", ".tmp", ".bak"))
        or ".log." in name
    )


def _is_link(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def _ignore_local_files(directory, names):
    parent = Path(directory)
    if _is_link(parent):
        raise SystemExit("安装源目录是链接，请使用独立的源码目录打包。")
    return {name for name in names if _local_artifact(parent, name) or _is_link(parent / name)}


def _check_install_output():
    """合并复制不会清理旧包。发现残留时在首次写入前中止，绝不删除用户数据。"""
    if _is_link(install_path):
        raise SystemExit("安装目录是链接，请使用独立的输出目录打包。")
    if not install_path.exists():
        return

    # CI 会预先放入宿主和嵌入式 Python。只深入本项目的目录，避免误判运行库缓存。
    managed = {"resource", "agent", "game_assist_tools", "config"}
    written = managed | {
        "runtimes", "libs", "maafw", "maaagentbinary",
        "interface.json", "readme.md", "license", "agents.md",
    }
    pending = [install_path]
    while pending:
        parent = pending.pop()
        for item in parent.iterdir():
            name = item.name.casefold()
            check_link = parent != install_path or name in written
            if _local_artifact(parent, name) or (check_link and _is_link(item)):
                raise SystemExit(
                    f"{install_path.name} 中已有本地数据或链接（{item.relative_to(install_path)}）。"
                    "已停止打包，未清理已有文件。请在干净的工作目录中重新构建。"
                )
            if parent == install_path and name not in managed:
                continue
            if item.is_dir():
                pending.append(item)


def get_dotnet_platform_tag():
    """自动检测当前平台并返回对应的dotnet平台标签"""
    if os_name == "win" and arch == "x86_64":
        platform_tag = "win-x64"
    elif os_name == "win" and arch == "aarch64":
        platform_tag = "win-arm64"
    elif os_name == "macos" and arch == "x86_64":
        platform_tag = "osx-x64"
    elif os_name == "macos" and arch == "aarch64":
        platform_tag = "osx-arm64"
    elif os_name == "linux" and arch == "x86_64":
        platform_tag = "linux-x64"
    elif os_name == "linux" and arch == "aarch64":
        platform_tag = "linux-arm64"
    else:
        print("Unsupported OS or architecture.")
        print("available parameters:")
        print("version: e.g., v1.0.0")
        print("os: [win, macos, linux, android]")
        print("arch: [aarch64, x86_64]")
        sys.exit(1)

    return platform_tag


def _copy_agent_binary():
    """把 MaaAgentBinary 放到各 UI 约定的位置。"""
    deps_dir = working_dir / "deps"
    share_source = deps_dir / "share" / "MaaAgentBinary"
    if not share_source.exists():
        share_source = deps_dir / "MaaAgentBinary"
    if share_source.exists():
        # MXU 从 maafw/ 加载运行库，AgentBinary 也跟随放在 maafw 下；
        # MFA 则沿用包根的 MaaAgentBinary/。
        dest = install_path / "maafw" / "MaaAgentBinary" if target == "mxu" else install_path / "MaaAgentBinary"
        shutil.copytree(
            share_source,
            dest,
            dirs_exist_ok=True,
        )
    else:
        print("Warning: MaaAgentBinary not found, skipping.")


def install_deps():
    print("=== [DEBUG] Running install_deps (with auto-flatten) ===")
    deps_dir = working_dir / "deps"
    print(f"[DEBUG] deps_dir = {deps_dir}")

    bin_source = deps_dir / "bin"
    if not bin_source.exists():
        # 尝试自动扁平化：查找以 MAA- 开头的子目录
        subdirs = [d for d in deps_dir.iterdir() if d.is_dir() and d.name.startswith("MAA-")]
        if subdirs:
            print(f"Found MaaFramework subdirectories: {subdirs}")
            for sub in subdirs:
                print(f"Moving contents of {sub} to {deps_dir}")
                for item in sub.iterdir():
                    dest = deps_dir / item.name
                    if dest.exists():
                        if dest.is_dir():
                            shutil.rmtree(dest)
                        else:
                            dest.unlink()
                    shutil.move(str(item), str(dest))
                sub.rmdir()
            print("Finished flattening deps directory.")
        # 再次检查 bin_source
        if not bin_source.exists():
            print('Please download the MaaFramework to "deps" first (missing bin directory).')
            print('请先下载 MaaFramework 到 "deps"（缺少 bin 目录）。')
            sys.exit(1)

    # 验证关键库文件存在（Windows 用 .dll，其他用 .so 或 .dylib）
    if os_name == "win":
        if not (bin_source / "MaaFramework.dll").exists():
            print("Error: MaaFramework.dll not found in bin directory.")
            sys.exit(1)
    else:
        if not (bin_source / "libMaaFramework.so").exists() and not (bin_source / "libMaaFramework.dylib").exists():
            print("Error: MaaFramework library not found in bin directory.")
            sys.exit(1)

    print(f"[DEBUG] Using binary source: {bin_source}")

    # MXU 直接在项目根目录加载 maafw/ 下的运行库，不走 MFA 的 runtimes/<rid>/native。
    if target == "mxu":
        shutil.copytree(
            bin_source,
            install_path / "maafw",
            ignore=shutil.ignore_patterns(
                "*MaaDbgControlUnit*",
                "*MaaThriftControlUnit*",
                "*MaaRpc*",
                "*MaaHttp*",
                "*MaaNode*",
                "*MaaPiCli*",
                "*.node",
            ),
            dirs_exist_ok=True,
        )
        _copy_agent_binary()
        return

    # 复制二进制文件
    if os_name == "android":
        shutil.copytree(
            bin_source,
            install_path,
            dirs_exist_ok=True,
        )
    else:
        shutil.copytree(
            bin_source,
            install_path / "runtimes" / get_dotnet_platform_tag() / "native",
            ignore=shutil.ignore_patterns(
                "*MaaDbgControlUnit*",
                "*MaaThriftControlUnit*",
                "*MaaRpc*",
                "*MaaHttp*",
            ),
            dirs_exist_ok=True,
        )

    _copy_agent_binary()
    if os_name == "macos":
        libs_dir = install_path / "libs"
        libs_dir.mkdir(parents=True, exist_ok=True)
        
        # 从 bin_source 复制所有 .dylib 到 libs/（确保完整性）
        for dylib in bin_source.glob("*.dylib"):
            dest = libs_dir / dylib.name
            shutil.copy2(dylib, dest)
            # macOS 动态库需要可执行权限
            dest.chmod(0o755)
        print(f"Copied macOS dynamic libraries to {libs_dir}")

        
def install_resource():
    configure_ocr_model()

    # 模型：gpt-6.3-astra，思考强度：ultra
    shutil.copytree(
        working_dir / "assets" / "resource",
        install_path / "resource",
        ignore=_ignore_local_files,
        dirs_exist_ok=True,
    )

    # 作业集（用户数据）在这里**不预建**：正式落点是 <包根>/jobs（包外），
    # 由 agent / 网页编辑器首次使用时自己创建。口径见
    # agent/jobset/engine.py 的 jobs_dir_for()。
    # ★ 千万别让作业集回到 resource/ 下面 —— 那是包根级条目，安卓端 App
    #   升级会把整棵 resource/ 删掉重解，用户作业集被清空（2026-10-30 事故）。

    # 复制 interface.json（只一次）
    shutil.copy2(
        working_dir / "assets" / "interface.json",
        install_path,
    )

    interface_path = install_path / "interface.json"
    with open(interface_path, "r", encoding="utf-8") as f:
        interface = jsonc.load(f)

    # 设置版本
    interface["version"] = version

    # 模型：GPT-6，思考强度：未知。只改包内副本，Android 打包仍从原始 MaaPVZ 替换 RID。
    if target == "mxu":
        interface["mirrorchyan_rid"] = "MaaPVZ_MXU"

    # ★ MFA 不支持 PI 的 setting[]（那是 MXU 侧扩展字段；MaaFramework v5.14.2 随包
    #   发布的 interface.schema.json 根节点 additionalProperties: false，里面没有它）。
    #   带着它，MFA 一按开始就在命令线程上建分区：CreateSettingItem 用对象初始化器写
    #   EnableSetting -> RequestSetOption -> TaskQueueView.SetOption 第一句读 DataContext
    #   -> VerifyAccess 抛异常，任务链初始化中断且 isTaskRunActive 不复位，之后所有
    #   开始请求被忽略。_Setting_ 合成条目的 InterfaceItem 为 null，SynchronizeTaskItems
    #   匹配不到它 -> 每次开始都重建 -> 必然复现，不是偶发。
    #   MFA 靠 global_option 就能渲染"全局选项"行并在提交任务时合并覆盖，所以 MFA 包
    #   只留 global_option；MXU 的设置页按 setting 分区渲染，必须保留（见 install-mxu.yml）。
    #   这段长期保留即可：MFA 本来就不需要这个字段，不是等上游修好再删的临时补丁。
    if target != "mxu" and interface.pop("setting", None) is not None:
        print("mfa: dropped PI setting[] (unsupported by MFAA; global_option kept)")

    # 修正 agent 配置
    if "agent" in interface:
        if target == "mxu":
            # MXU 在项目根目录启动子进程，路径统一用 ./ 前缀；child_args 固定为
            # “-u ./agent/main.py”，与 MXU 的日志/停止行为对齐。
            interface["agent"]["child_exec"] = "./python/python.exe" if os_name == "win" else "./python/bin/python3"
            interface["agent"]["child_args"] = ["-u", "./agent/main.py"]
            # debug_session 是 MFA 宿主的扩展字段，不在 PI V2 schema 内；
            # MXU 严格按 schema 解析，输出时去掉，避免未知字段被拒绝。
            interface["agent"].pop("debug_session", None)
            interface["title"] = f"MaaPVZ {version} | 植物大战僵尸2小助手"
        else:
            if os_name == "win":
                interface["agent"]["child_exec"] = "python\\python.exe"
            else:
                interface["agent"]["child_exec"] = "python/bin/python3"

            if "child_args" in interface["agent"] and len(interface["agent"]["child_args"]) >= 2:
                script_path = interface["agent"]["child_args"][1]
                if script_path.startswith(".."):
                    interface["agent"]["child_args"][1] = "agent/main.py"

    with open(interface_path, "w", encoding="utf-8") as f:
        jsonc.dump(interface, f, ensure_ascii=False, indent=4)
        
def install_chores():
    shutil.copy2(
        working_dir / "README.md",
        install_path,
    )
    shutil.copy2(
        working_dir / "LICENSE",
        install_path,
    )
    shutil.copy2(
        working_dir / "docs" / "imgs" / "logo.ico",
        install_path / "resource" / "logo.ico",
    )
    # ★ PNG 版图标：interface.json 的 icon 引用它（ico 是 Windows 专用格式，
    #   Mac/Linux 的 MFA 宿主不认，PNG 全平台可显示）。
    shutil.copy2(
        working_dir / "docs" / "imgs" / "logo.png",
        install_path / "resource" / "logo.png",
    )
    shutil.copy2(
        Path(__file__).parent / "AGENTS.md",
        install_path,
    )


def install_agent():
    # 模型：gpt-6.3-astra，思考强度：ultra
    shutil.copytree(
        working_dir / "agent",
        install_path / "agent",
        ignore=_ignore_local_files,
        dirs_exist_ok=True,
    )


def install_game_assist_tools():
    """复制网页工具目录（作业集编辑器）。

    OpenJobEditor 动作按 <仓库根>/game_assist_tools/endless_setup/pvz.py 定位脚本，
    不复制的话发行包内该路径必然缺失，动作恒定失败（见 0930 日志）。
    """
    source = working_dir / "game_assist_tools"
    if not source.exists():
        print("Warning: game_assist_tools not found, skipping.")
        return
    # 模型：gpt-6.3-astra，思考强度：ultra
    shutil.copytree(
        source,
        install_path / "game_assist_tools",
        ignore=_ignore_local_files,
        dirs_exist_ok=True,
    )


if __name__ == "__main__":
    # 模型：gpt-6.3-astra，思考强度：ultra
    _check_install_output()
    install_deps()
    install_resource()
    install_chores()
    install_agent()
    install_game_assist_tools()

    print(f"Install to {install_path} successfully.")

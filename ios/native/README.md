# iOS USB：MaaFramework 原生视频适配

MAAPVZ 仍使用 xdb 提供的现有 iOS USB 服务，不修改 xdb 本体。验证依赖为 MaaFramework
5.16.1（上游源码 ea944bd7b75f649851dc4807295966b3676bc821）和 xdb Server 1.7.0。
补丁修复横屏缩放视频按原始屏幕尺寸裁切失败、反复回退 ScreenshotService，并要求
动作后的严格更新帧。仅在开启 normalize_scaled_video 时启用；不强制 Stream，也保留
真实取帧失败时的原生 PNG 回退。该开关不改变植物、动作次序或任务胜负判定。

## Windows x64 构建与打包

这是 MAAPVZ 对固定 MaaFramework 5.16.1 的局部依赖补丁，不是维护独立框架分支。
以后官方版本升级时，先验证官方 iOS 视频帧方向、投影和输入后的帧新鲜度，再决定移除补丁。
源补丁不会进入 Android 编译，也不修改外置 xdb Server 或包中官方 xdb_client.dll。

windows-x64-lock.json 锁定 MaaFramework tag/源码 commit、六个 gitlink、真正参与编译的
MaaUtils 和 XDeviceBridge 源码、MaaDeps 3.0.2（含 OpenCV、ZLIB 和 nlohmann_json 3.12.0）、
CMake 4.3.3 / Ninja 1.13.2 官方发行资产及 SHA-256。补丁按 LF 内容校验。XDeviceBridge
只构建客户端；不构建、不替换服务器。CMake 配置禁止 FetchContent 临时下载。

Windows x64 安装 Git、curl 和带 C++ 桌面开发组件的 Visual Studio。
CI 使用 windows-2025 / VS 2022 v143（14.44）；本地验证允许 VS 2026 v145（14.51）。
两者均要求 Windows SDK 10.0.26100.0，启动后核对实际 MSVC 构建号和 x64 目标。
日志/清单记录实际工具链；不同工具链不保证 DLL 二进制哈希一致。

       python -X utf8 ios/native/build_windows_x64.py build --profile ci --workspace <全新构建目录>
       python -X utf8 ios/native/build_windows_x64.py build --profile local --workspace <全新构建目录>

编译输出为 release/MaaIOSControlUnit.dll 及不含机器路径的 native-build.json。
如需复用下载，只将原有已校验的资产目录交给 --download-cache；源树总从官方固定 tag 重新获取。
任一下载哈希、源码/子模块、补丁应用、编译或导出符号异常都会明确失败。

Windows iOS CI 仍使用原版官方下载搭出完整 MXU/maafw 包，只在新的暂存目录替换两处
MaaIOSControlUnit.dll（maafw/ 和嵌入式 Python 的 maa/bin/），从编译清单取 SHA-256，
编译时与原版发行版一样显式设置原生版本（MAA_HASH_VERSION=v5.16.1），而不是\n默认 DEBUG_VERSION。同时给 MXU 控制器和 CLI 启用 normalize_scaled_video。\n本地可按下列方式复现同一安装步骤：

       python -X utf8 ios/tools/package_mxu.py --dest <独立未运行的MXU包> --native-ios-dll <新DLL> --native-ios-sha256 <构建清单SHA256>
       python -X utf8 ios/native/build_windows_x64.py verify-package --package <独立未运行的MXU包> --receipt <native-build.json> --framework-version v5.16.1

最后一步检查两个预期路径、哈希、AMD64 PE、嵌入式 Python maafw 5.16.1、配置，
分别在两个独立进程加载各自目录的官方核心和补丁 DLL，调用纯版本 API，要求两者均为\nv5.16.1。不创建设备控制器，不接触 xdb 或真机。
CI 中任何一步失败都会中止该 iOS 工件，不回退未经修复的官方 DLL。
无 iOS 标记的 MXU 及 Android 作业不执行这些步骤。仓库只保留补丁与构建源码，不提交 SDK 或 DLL。

## 验证边界

历史 iPhone 12/Windows USB 同场各 200 次样本，原生截图调用 P95 819.45 → 16.49ms；
该数字不是画面年龄或每个动作后的新鲜帧承诺。后续正式包需重新验收；不要把未启用的
独立缓存/动态场景看门器或原始真机日志当作正式功能。

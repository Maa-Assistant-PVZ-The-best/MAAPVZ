# MaaPVZ iOS 通用适配架构

面向 iPhone / iPadOS 的通用 `FrameSpace`（短边归一化 720p）适配架构，完整复用原版任务逻辑、作业集引擎（`JobSetLoad` / `JobSetPlan` / `JobSetFight`）与 `BatchSwipe` 调度语义，不再拼接 1280×720 画面，也不在设备控制器中混入游戏业务逻辑。

通用资源与节点覆盖在打包前离线校验。用于自动回归的最小匿名截图见 [回放夹具](tests/fixtures/README.md)；原始历史实机记录不在发行包内。

## Windows 点选启动（iPhone 验证包）

Windows 发行包独立于源码目录。不要把本地 jobs、账号配置、原始日志或截图复制到分发包里。

1. 在 Windows 准备好 USB 驱动、XDB Server（至少 1.6.0）、开发者模式、信任配对和 DDI。保持手机解锁。此包已包含 MaaFramework 客户端和 Python 环境，不会替你安装驱动或更改系统设置。
2. 双击包根的 `MaaPVZ.exe`，完成首次引导，在右侧选 **iOS 真机** 和目标手机。多机无法核实指定目标时，仅保留要运行的 iPhone 连接。
3. 先将游戏停在横屏主页，取消全选，只勾选 **签到** 并点击 **开始任务**。在运行日志检查结果。确认可用后再选日常、无尽或其他预设。只有选中「开始登录」才会启动游戏。不要同时启动命令行 Runner。
4. 无尽沿用原版作业集入口和编辑器。发行包使用包根 `jobs`，源码使用 `assets/resource/jobs`。首次运行可双击同包 `game_assist_tools/endless_setup/pvz.bat`（无须连接设备）。连接后也可以在「无尽挑战」的「作业集模式」选原「编辑作业集」点开始。导入、保存并选中作业集后，切换为「使用本地作业集」；两边都读包根的 jobs/current.json。没有内置个人作业。正式入口按保存的选卡、编队、动作与补给配置执行，卡槽不符时停止。专项测试脚本不随包分发。
5. 按原版配置使用游戏资源。庭院自建关卡通过自测后**直接在游戏内公开发布**，刷取结束时原版会清理关卡。仅存档分歧和 QQ、抖音等外部分享需在手机处理，等待上限 180 秒。创意庭院在 1558×720 系统拼音九键上自动输入「砸罐子」。其他布局或候选不匹配时，请在 iPhone 核对或补全配置名称并收起键盘。搜索使用发布成功弹窗中的 ID，不读取 Windows 剪贴板。

### 核验范围

当前是独立的 Windows MXU 验证构建。静态入口和模拟回放不能证明全部游戏分支已通过真机验收。框架任务退出与业务完成分开记录，桌面运行结果在 `debug/ios-进程号/task-任务号.json`。本轮 106 个节点均可按映射执行，未真机测试只作标注。横屏变竖屏、设备变化和后续上游新增且没有 iOS 映射的固定动作仍受运行时保护。遇到未确认结果时先看手机画面，尤其不要直接重跑有消耗的操作。

| 原版入口 | 当前验证重点与限制 |
|---|---|
| 开始登录、关闭游戏 | 使用本机 iOS 控制器和国服包名，从游戏开始页启动到主页真机通过，冷启动、存档分歧和关闭待验证 |
| 签到 | 真机签到已复查高亮格及返回主页。领取动画期间可能显示 UNCONFIRMED，先核对日历，不要补签 |
| 好友点赞、潘妮秘宝、旅行原木 | 复用原节点，待分别验证可领取与当日已完成 |
| 植物探险、免广告卡、碎片挑战 | 检查增加次数、立即完成、消耗来源和次数用尽。未实付验证 |
| 无尽挑战 | 训练、正赛沿用原作业集。按世界、神器与编队逐项补验。最后一关按 OCR 搜索，金币查看已用补给截图定位，是否消耗遵循原设置 |
| 刷胜场/金币 | 复用原版埃及 1、功夫 13、埃及 8 入口和次数选项。埃及 8 修正局内标题、开战按钮和先落子后开战；埃及 1 保留两组五触点拾币。指定次数结束后核对同关地图，再确认已回主页。当前改动未在真机连续刷取验收 |
| 时空秘境 | iOS 地宫一／二开局减少分节点反复截图，核对战斗栏、天数和卡组后再操作；后期先扫阳光再加速。开局加速及第 10 关能否不重开仍须真机复测 |
| 双人对决 | 已实测一局，出兵入队、失败结算及返回大厅已确认。植物落地及胜利结算仍待验 |
| 创意庭院 | 1558×720 已实测首个收藏关失败结算、建关、坚果设置、命名、五罐通关及返回列表。另已实测九键命名、自动发布、两种 ID 配置、连续刷取至 30/30 和返回主页。自动删除、刷赞和外部分享未实测 |
| 幸运宝藏、活动合集 | 待活动开放核对免费领取、次数及结算 |
| 小工具、日志清理、dbug | 原版工具暂无可用项。iOS 不执行批量日志清理和调试入口 |

### 构建与检查

Windows 的 iOS 构建使用 MXU v2.13.0-beta.3 和 MaaFramework 5.16.1。保留原版 MXU 及 MFA 构建。独立构建在原版 MXU 包生成后添加 iOS 资源。视频几何补丁的独立构建、DLL 哈希与安装步骤见 [原生补丁说明](native/README.md)；不要覆盖正在使用的安装。

```powershell
# 指定准备好的独立 MXU 输出目录，不要使用正在运行的 install-mxu。
$MxuOutput = "C:\path\to\new-mxu-package"
.\.venv\Scripts\python.exe -X utf8 ios\tools\package_mxu.py --dest $MxuOutput
$env:MAAPVZ_MXU_DIR = $MxuOutput
.\.venv\Scripts\python.exe -X utf8 ios\tools\smoke_mxu.py
```

第二条命令默认使用模拟控制器和匿名回放夹具。追加 `--live-home` 仅在一台已连接的 iPhone 上验证入口和主页，不触控、不启动游戏。该检查会占用设备连接，勿与桌面任务同时运行。

## 五层架构

| 层级 | 模块 | 职责 |
|---|---|---|
| L1 设备控制层 | `ios/device.py`、`ios/controller.py` | USB 设备发现（`xdb`）、`IOSPlatformController` 原生 `FrameSpace` 截屏与触控、手势映射锁、Dry Run、输入耗时遥测（零业务逻辑）。 |
| L2 坐标转换层 | `ios/geometry/`（`spaces.py`、`transform.py`、`grid.py`、`anchors.py`、`layout.py`、`provider.py`） | `RawSpace` / `FrameSpace` / `ReferenceSpace` / `SemanticSpace` 显式转换，9 种配置驱动锚定策略、9×5 网格插值与单格覆盖、布局缓存与坐标提供器。 |
| L3 布局与场景层 | `ios/scenes/`（`detector.py`、`resolver.py`）、`ios/profiles/` | 基于视觉锚点的可组合场景识别（基础场景 + 弹窗叠加），未知或低置信度场景安全阻断与诊断截图。 |
| L4 平台资源适配层 | `ios/resource_adapter.py`、`ios/resources/` | iOS 安全保护（防误购/付费次数/存档覆盖）、`ReferenceSpace -> FrameSpace` 节点几何转换、12 类几何审计。 |
| L5 原版业务逻辑层 | `agent/main.py`、`agent/actions/batch_swipe.py`、`agent/jobset/dsl.py` | Android 默认行为 100% 不变；iOS 通过环境变量 `MAAPVZ_IOS_RUNTIME_CONFIG` 注入动态坐标与内存守卫 ROI 覆盖。 |

## 候选布局族（`ios/profiles/reference.json`）

- `phone-wide`（`1558×720`）：全面屏 iPhone（当前已完成 iPhone 12 实机无尽局内截图离线校准）。
- `phone-classic`（`1280×720`）：传统 16:9 iPhone（骨架，待实机验证）。
- `tablet-mini`（`1100×720`）：iPad mini 系列（骨架，待实机验证）。
- `tablet-wide`（`1040×720`）：11 英寸 / 全面屏 iPad（骨架，待实机验证）。
- `tablet-classic`（`960×720`）：传统 4:3 iPad（骨架，待实机验证）。

## 常用命令

```powershell
# 1. 设备发现与截图
.\.venv\Scripts\python.exe -X utf8 ios\runner.py devices
.\.venv\Scripts\python.exe -X utf8 ios\runner.py shot

# 2. 启动可视化 Layout Inspector（Web 界面）
.\.venv\Scripts\python.exe -X utf8 ios\tools\layout_inspector.py serve --image ios\tests\fixtures\replay\inspector-battle.png

# 3. 命令行场景检查 / 导出坐标 / 渲染标注 / 作业集 Dry Run
.\.venv\Scripts\python.exe -X utf8 ios\tools\layout_inspector.py check --image ios\tests\fixtures\replay\inspector-battle.png --scene auto
.\.venv\Scripts\python.exe -X utf8 ios\tools\layout_inspector.py export-coords --width 1561 --height 720 --scene battle
.\.venv\Scripts\python.exe -X utf8 ios\tools\layout_inspector.py render --image ios\tests\fixtures\replay\inspector-battle.png --scene battle --out ios\runs\battle_overlay.png
.\.venv\Scripts\python.exe -X utf8 ios\tools\layout_inspector.py dry-run --jobset ios\tests\fixtures\jobsets\ios-regression-fixture.json --image ios\tests\fixtures\replay\inspector-battle.png --chain end

# 4. 运行单元测试与回归检查
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s ios/tests -v
.\.venv\Scripts\python.exe -X utf8 -m compileall -q ios agent
.\.venv\Scripts\python.exe -X utf8 check_resource.py assets\resource
```

## 新设备校准 SOP

1. 使用 `ios\tools\layout_inspector.py shot` 或离线截图获取目标设备横屏 720p `FrameSpace` 截图（禁止非等比拉伸）。
2. 运行 `layout_inspector.py check --image <截图>` 确认自动匹配的布局族与 `content_rect`。
3. 如实机 UI 与参考族存在差异，启动 `layout_inspector.py serve --image <截图>`：
   - 标注关键语义点与锚定策略（`left` / `right` / `top` / `bottom` / `center` / `relative`）。
   - 用 4 角点生成 9×5 网格并微调特殊格点。
   - 截取场景视觉锚点模板并验证识别分数。
4. 仅在完成真实截图核对或实机触控验证后，再将对应条目标记为 `verified-offline` 或 `verified-live`。

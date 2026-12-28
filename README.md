<div align="center">
  <img src="./docs/imgs/logo.png" alt="MaaPVZ" width="128">
</div>

# MaaPVZ - 植物大战僵尸2自动化脚本

基于图像识别技术的《植物大战僵尸2》自动化工具。

## 快速开始

1. 在 [Release页面](https://github.com/Maa-Assistant-PVZ-The-best/MAAPVZ/releases/latest) 下载最新版本（暂不可用）；文件名带 `MXU` 的包使用 **[MXU](https://github.com/MaaXYZ/MXU)** 界面（Windows 解压后运行 `MaaPVZ.exe`），其余包使用 MFAAvalonia。
2. 在模拟器设置里将分辨率调整为平板 **720p(1280×720)** 或 **1080p(1920×1080)**，并**锁定屏幕旋转**为横屏以达到最佳运行效果。
3. 调整软件配置，选择对应渠道服与任务，然后启动。

📖 完整使用教程见官网 **[MaaPvz 用户手册](https://daoyanxiaoz.github.io/Maapvz_User_md/)**。

## 主要功能

### 日常

- [x] 启动游戏（支持4399、小米、B服、华为、TapTap、应用宝等主流渠道服）
- [x] 每日签到
- [x] 免广告卡（每日50钻、潘妮秘宝、超Z钥匙等）
- [x] 植物探险（多世界、支持双倍碎片）
- [x] 日志清理
- [x] 关闭游戏

### 无尽挑战（重构版）

- [x] 无尽挑战：**作业集模式**——按关卡区间自动换阵容、选卡、局内种植、神器补给、148 关全程无人值守
- [x] 作业集编辑器：网页端可视化管理阵容表/卡槽/boss 关覆盖，保存即预编译
- [x] 智能选卡（局内/编队/局外 80 选）与组合动作引擎（多指种植、识别触发中断、断点续做）

### 战斗类

- [x] 碎片挑战（巨人危机、邪恶入侵，支持自定义植物配置）
- [x] 双人对决（支持自选/帮选模式，僵尸释放时机及强化buff配置）
- [x] 创意庭院（刷点赞/金币，OCR 关卡 ID）
- [x] 时空秘境 / 潘妮秘宝 / 刷胜场金币 / 幸运宝藏 / 旅行原木（测试中）

## 如何参与开发

1. 环境依赖：`Python >= 3.12`，参考 `requirements.txt` 安装依赖。
2. 本项目基于 **[MaaFramework](https://github.com/MaaXYZ/MaaFramework)** 驱动，Pipeline 配置存放于 `assets/resource/pipeline/` 目录。
3. 本项目前端支持 **[MFAAvalonia](https://github.com/SweetSmellFox/MFAAvalonia)** 与 **[MXU](https://github.com/MaaXYZ/MXU)** 两种宿主；MXU 包由 `tools/install.py <version> <os> <arch> mxu` 生成，目录约定见 MXU 文档。
4. 提交代码前，请配置 Pre-commit Hooks 以确保代码格式规范（参考 `.pre-commit-config.yaml`）

### 定位编辑器

在 Windows 上双击 [定位编辑器.bat](game_assist_tools/定位编辑器.bat)。左侧「载入已有导航」会列出项目中的任务导航。单击任务名即可查看起点、动作、后继和原节点 JSON。也可以按 Ctrl+F 搜索任务名、菜单或文件名，按回车载入首项。

- **接入原任务**，点「复制引用」，将带引号的节点名粘贴到前置检查的 `next` 列表中。该导航仍会执行原任务的后继。
- **新任务走同一路线**，点「复用起点和动作」，填写任务名称和后继。仅复用起点与公共动作，不带入原任务的局部覆盖。包含专用分支的导航可复制完整 JSON 对照。
- **从头编写**，点「新建导航」，填写任务名称，选择起点定位，按顺序双击添加导航动作，再选择或手填任务后继。浏览已有导航后可点「继续编辑」返回草稿。

点「复制片段」可粘贴到已有 Pipeline 对象中。工具不会直接写入资源文件。点「查看开发规范」可直达[定位编辑器教程](https://daoyanxiaoz.github.io/Maapvz_User_md/开发文档/开发规范.html#定位编辑器)。

工具从 `pipeline/pos`、已有导航的起点和 `general_action/go_to_where` 中检索节点。新增公共点击时让 `next` 保持为空，保存后点「重新扫描」。默认优先使用本任务的等待通讯节点，找不到时使用全局等待。子链必须成功才能执行后续动作时，勾选「严格模式」。

也可在仓库根目录执行以下命令，省略 `--片段` 会输出带外层花括号的完整 JSON。

```powershell
.\game_assist_tools\定位编辑器.bat --检索 日常
.\game_assist_tools\定位编辑器.bat --任务 庆典礼包 --动作 导航_点击日常 导航_活动合集 --后继 庆典礼包_点击入口 --片段
```

📚 开发文档（命名规范 / Custom 使用教程 / 文件位置）：
**[MaaPvz 开发文档](https://daoyanxiaoz.github.io/Maapvz_User_md/开发文档/开发文档.html)**
· 仓库内另有 `AGENTS.md`（协作铁律精简版）与 `game_assist_tools/endless_setup/HANDOFF.md`（作业集编辑器专题）。

## 鸣谢

感谢以下开发者对本项目作出的贡献：

[![Contributors](https://contrib.rocks/image?repo=Maa-Assistant-PVZ-The-best/MAAPVZ)](https://github.com/Maa-Assistant-PVZ-The-best/MAAPVZ/graphs/contributors)

## 交流反馈

- QQ群：669689256
- GitHub Issues：[提交问题](https://github.com/Maa-Assistant-PVZ-The-best/MAAPVZ/issues)

## 重要声明

本项目基于 [MIT](https://opensource.org/licenses/MIT) 许可证开源，相关细则如下：

- **使用：** 本项目使用者可以按自己的意愿自由使用本软件。对于由此可能产生的损失，本项目开发者不负任何责任。
- **分发：** 允许任何人自由分发本软件，但必须保留原有版权声明，不得删除或隐瞒原作者信息。
- **传播：** 原则上允许自由传播，但不希望在游戏官方媒体或官方社群下提及本软件，以免引起不必要的麻烦，希望各位理解。
- **图像：** `MaaPVZ 图标` 及相关游戏截图素材著作权归原作者及游戏厂商所有，仅限非商业用途使用。

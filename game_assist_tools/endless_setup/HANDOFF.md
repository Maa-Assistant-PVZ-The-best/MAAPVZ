# MAAPVZ 作业集 / 无尽挑战 —— 交接文档

> 工作区：`D:\maapvz\MAAPVZ`
> 网页端（作业集编辑器）：`game_assist_tools\endless_setup\static\`
> 运行时：`agent\jobset\*`（Python，CustomAction）

---

## 0. 一句话现状

**网页端（作业集编辑器）已可用；运行时已跑通「选卡 / 切换编队 + 种植 + 换阵容 + 补给 + 收尾」。**

收尾链的运行时接线**已完成**（早期版本这里是缺口，现已补齐）：
收尾检测 → 收尾链 → 结算 → 收尾超时后动作。

**2026-10-01 新增/改动（本轮）**：

| 功能 | 说明 | 文档 |
| --- | --- | --- |
| 通用动作「切换形态」 | 棋盘右侧「通用动作」→ 更多 → 切换形态 | §10.1 |
| 落子动作「点击格子」 | 左侧落子区 → 更多 → 点击格子 | §10.2 |
| **落子动作注册表** | 新增落子动作只改一个文件 | §10.3 |
| 通用动作参数系统 | 声明式参数（弹窗/chip/导出全自动） | §10.2 |
| **同格可重复落子** | 所有动作、所有形态都放开上限 | §10.4 |
| maafw 降到 5.13.0 | 与 VS Code 插件对齐（协议错配修复） | §12 |

> ⚠️ **环境版本约束**：`requirements.txt` 的 `maafw` 必须与 VS Code 插件
> 「Maa Pipeline Support」的预期版本一致，否则报
> `Protocol version mismatch`。详见 §12。

**2026-10-30 新增/改动（编辑器，见 §10.7）**：

| 功能 | 说明 |
| --- | --- |
| **撤销/重做重构** | 快照从「两块棋盘」升级成「棋盘 + 链条 + 槽位形态 + 等待 + 补给」整表快照，带上下文键（不跨表/不跨作业集）；记录点统一挂 `jobSaveLocal()` |
| **快捷键闸口** | `jobHotkeyBlocked()` + `JOB_MODAL_SELECTORS`，弹窗开着时 Ctrl+Z/Y、W/S/Q/E 一律让开（修「布局配置里 Ctrl+Z 同时撤销主棋盘」） |
| **boss 落子即固化** | boss 棋盘落子把该槽从「沿用」升级成「显式覆盖」；普通关改植物/清槽只动普通关棋盘 |
| **复制阵容** | **两步**：先点来源表 → 再勾「普通关 / boss 关」（两个复选框，可单勾可双勾）（§10.7-D） |
| **替换指定表** | 植物选择器右侧「替换指定表」：点表再点植物 = 把那张表（普通关/boss 关分开）的该植物换掉（§10.7-E） |
| **删除植物** | 槽位 ✕ 弹二选一：只删本表这一株 / 删掉所有表里的这一株（普通关 + boss 关，含棋盘落点）（§10.7-E） |
| **槽位自动左移** | 删中间槽不再报错，后面的槽顶上来；boss 覆盖层压实后显式封尾，不再出现中间空槽；**旧作业集载入时自动压实**（不留手动按钮）（§10.7-E） |

**2026-10-31 改动（编辑器）**：

| 功能 | 说明 |
| --- | --- |
| **替换指定表 → 多选** | 右栏 **一张表一个大块，里面普通关 / boss 关两个小块左右并排**（`_jobReplaceCard`）；可同时勾多张表 / 多个关别，点一株植物就把这些地方的 A 全部换掉（§10.7-E ①） |
| **正在编辑默认打勾** | 打开选择器时「正在编辑」那一小块默认勾上（`jobResetReplaceSel`）；只勾这一处时点植物 = 老选卡流程，勾了别的表就一并改当前槽 |
| **boss 关小块灰掉** | boss 侧没有**显式覆盖**这株（纯沿用）时，那个小块灰色不可点，写「没用·沿用」 |
| **boss 关追问** | 要改的普通关里，若同一张表 **boss 关也在用 A** 且没勾，面板停下问「一起替换 / boss 关不动」（`_jobReplacePending`）（§10.7-E ①） |
| **格内落子顺序（方块窗）** | 右键一个多落点的格子 → `#cellQueueModal`：按链条顺序铺成方块（角标 = 棋盘 `#N`），**跨植物/跨动作拖拽**可改本格执行顺序，单次/循环/收尾分组建模各自排序（§10.8） |
| **Ctrl+右键 = 清空整格** | 右键不再直接清多落点格；清空整格改成 Ctrl+右键（单落点格右键仍直接清空）（§10.8） |
| **Ctrl+左键 = 直接删槽** | 左侧槽位胶囊 ✕：直接点是「只删本表 / 删所有表」二选一，**Ctrl+点直接删本表这一槽**（§10.8） |

**2026-10-31 改动（运行时播报，见 §10.9）**：

| 功能 | 说明 |
| --- | --- |
| **关卡数播报前置** | 原来只有「过关（点继续挑战）」才播关卡号，开局第一关一句话都没有。现在：加载作业集播一次 + 自动计数校准后播一次 + 过关播「第N关已过 → 当前关卡：N+1」 |

**2026-10-31 追加（世界选择：地宫无尽）**：

| 功能 | 说明 |
| --- | --- |
| **世界列表加「地宫无尽」** | 选择世界弹窗（37）末尾、**童话世界之后**多一格「地宫无尽」立绘（`static/worlds/mausoleum.png`）。它**不是** `task/endless_ref` 的「选择世界」case —— 地宫跑的是 `secret_realm` 任务、不注入「当前世界」，所以 `_check_world` 不比对、不会误报告警 |

改动面（三处 + 一张图，全部是**追加一行**）：

| 位置 | 改什么 |
| --- | --- |
| `static/js/20-jobset-core.js` | `JOB_WORLDS` 末尾追加 `'地宫无尽'` |
| `static/js/37-jobset-world.js` | `JOB_WORLD_IMG` 追加 `'地宫无尽': 'mausoleum.png'`（图库顺序 = `JOB_WORLDS` 顺序，所以自动排最后） |
| `static/js/40-jobset-mech.js` | `WORLD_MECHANICS` 追加空表条目（机制格未实测，`verified` 未置 true → 不画）｜**2026-12-04 起数据已搬到 `static/mech.json`**，见下 |
| `static/worlds/mausoleum.png` | 拆包「选择世界图」立绘，来自远程作业集仓 `img/worlds/` |

**2026-11-01 改动（★ 预留接口，**只留接口、不写实现**，见 §10.10）**：

| 功能 | 说明 |
| --- | --- |
| **预留接口注册表** | 新增网页端 `static/js/16-jobset-reserved.js` + agent 侧 `agent/jobset/reserved.py`，两表同名同 id，`selfcheck` §22 拿真实 JS 做漂移比对 |
| **开局前额外动作** | 等待 / 刷僵尸 / 切换僵尸场外加速 / 自动刷新下一波 —— 字段 `pre_battle`，**不执行** |
| **选卡相关** | 选卡同时标收藏（`pick_favorite`）/ 选卡时自由切换阶数（`pick_tiers`）—— 字段存得住，无人消费 |
| **局内相关** | 植物主动技能（落子动作 `skill`，已进注册表但**不可达**）/ 切换形态·智能（`ga:form` 将来多 `plant` 字段） |
| **局外相关** | 世界作业链（`world_chains`）/ 正赛模式检查（`mode_check`）—— 运行时只播一句「未实现」 |
| **运行时只播提示** | `runtime._reserved_notice()`：只 log 不 override，去重；两个调用点 = 将来真正要动的位置 |
| **顺带修预存在红灯** | `selfcheck` §18「世界 case 共 16 个」写死 16（用户后加了第 17 个 case「地宫」）→ 改成「**注入当前世界的** case 恰好 16 个」 |

**2026-11-02 追加（★ 预留接口，见 §10.10-B 第 12~13 行）**：

| 追加项 | 说明 |
| --- | --- |
| **局内切换自动点波**（`autoWaveIn`） | 战斗中拨「自动点波」开关（与开局前的 `refreshWave` 是否同一开关**未验证**） |
| **局内切换僵尸场外加速**（`zombieSpeedIn`） | 战斗中拨「僵尸场外加速」（与开局前的 `zombieSpeed` 是否同一处**未验证**） |
| 顺手 | §10 那四条「未来要加的东西」**全部已实现**（复核见 §10 的状态表） |
| ~~特殊表~~ | **2026-11-02 已彻底删除**（数据字段 + 注册表 + 断言 + 文档）：用户定「特殊表本质就是 `tables[]` 里的一张普通表，用布局配置/关卡区间决定何时用」，不需要另立机制 |

**2026-12-04 改动（★ 地图机制层数据外置，见 §0）**：

| 改动 | 说明 |
| --- | --- |
| **机制格数据改读 JSON** | 新增 `data/mech.json`（`types` + `worlds`）；`40-jobset-mech.js` 不再硬编码 `MECH_TYPES` / `WORLD_MECHANICS`，启动时 `jobMechLoad()` 用 `fetch('/static/data/mech.json')` 读取，到达后补一次 `renderAllBoards()`（首屏渲染早于数据，那时机制层是空操作）。★ 2026-12-11 从 `static/mech.json` 迁入 `data/`，旧文件已删 |
| **改格子只改 JSON** | 坐标口径仍是 `[行(1-5), 列(1-9), 类型]`（1 起，与角标 C/R 相反）；`verified:true` 才渲染、`boss:false` = boss 棋盘不画、`mark:false` = 只刷底色不插图标 —— 语义全部不变 |
| **宽松校验** | 坐标越界 / 类型没登记 / 条目写法不对 -> **只丢那一条**并 `console.warn`；文件缺失或 JSON 语法错 -> 底部状态栏提示、机制层不画，其余功能不受影响 |
| **顺带修** | 切主世界改成 `renderAllBoards()`（原来只刷「当前编辑的那块」棋盘，另一块的颜色块要等下一次落子/换表才更新） |
| **修：落子后机制色块消失** | `base.css` 末尾皮肤覆盖段的 `.cell.has { background: 渐变 }` 与 `.cell.mech-bg-gold/tunnel/terracotta` **特异性相同且排在后面**，种上植物后机制底色被整个盖掉（斜纹格因组合选择器胜出而幸免）。改成 `.cell.has.mech-bg-*` 也写 `background`（含斜纹组合），落子后机制色常驻、边框换落点蓝 |
| **维护口径** | 新机制类型 = JSON 的 `types` 加一条 + `base.css` 加 `.cell.mech-bg-<类型>`；新世界名必须与 `JOB_WORLDS` 完全一致，否则选择世界弹窗里选不到 |

**2026-12-06 改动（后端小修 + 门禁补条）**：

| 改动 | 说明 |
| --- | --- |
| **补给旁路：改成"约束"而不是"检查脚本"** | 用户 2026-12-06 定：「这些更需要约束，而不是找补」→ **删掉 `check_supply_bypass.py`**。补给不可能绕过选卡靠的是两条设计：① **骨架固定**（运行时只翻 action，next 与识别一律不动）；② **`神器补给_确定.next` 是常量** `[清空卡牌, 自己]`（runtime `_SUPPLY_CONFIRM_ORIG` 每次重写，后盖赢）。前提：**补给屏之后必定是 boss 关**（伤了只影响 boss 卡组） |
| **`JobSetLoad` 补 3 个重置 key** | `loop_gate_cnt` / `loop_gate_key`：循环计数门原来只按 (表,关卡) 自愈，**任务停在某关、重新开始又填同一关 → 计数接着上次数**，表现为「首圈就跳收尾链」。`world_checked`：世界校验原来整进程只跑一次，换作业集/换世界后不再校验 |
| **boss 槽位覆盖层接进引擎（R1）** | `Table.boss_slots` + `eff_slots(is_boss)`；补位判定/日志改走它。原来 Python **完全没读 `bossSlots`**，boss 关一直数普通关槽位（该补的不补 / 不该补的白跑）。selfcheck 补 3 条断言 |
| **神器链断言改规则** | 用户为「有时点不到神器」在 `神器.next` 末位加了「选择神器_滑动」兜底；selfcheck 从「末位必须是核对神器」改成「先核对、不许直接接装备、末位允许翻页兜底」（保留防回退意图） |
| **删掉 selfcheck 的全量异值扫描** | 按用户决定：「约定写进交接文档，不靠兜底脚本」。§18 的两条全 task 扫描（异值多写入者 / 静态键保全）整段删除，改写成 **§10.26 选项覆盖协议**；`selfcheck` 因此从「常亮红」变回 **exit 0 全绿** |
| **重开计数改成"必经节点"（不再猜时间）** | 旧法：`JobSetFight` 里用 **2 秒时间窗**猜「是不是同一次进关」——单次链跑超 2 秒会**多记**一次、2 秒内真重开会**少记**一次。新法：`进入到局内(_boss) -> 重开计数(_boss)` 作为**唯一计数点**（每个进关事件一次），`收尾重开` 不再单独计数，`_special_on_fight_enter` 整段删除。详见 §10.24-C |
| **boss 关收尾链** | 新增 `bossEndOrder`；boss 专用节点 `组合动作_收尾_boss`。★ **触发方式后来改过两次**：2026-12-06 是「本关重开满 N 次」，2026-12-07 按用户要求**删掉**该触发，改成与普通关统一的「循环链跑满 N 圈」（共用 `endLoopCount`）。详见 **§10.27 / §10.30** |
| **战前动作链设计（只写文档，未实现）** | 用户定稿：「选卡/编队/神器/刷新下一波/场外加速 = 同类战前动作，固定顺序、按需接线，本质同源」。写了 **§10.28**：拼装器模型 + 现有实现定位（函数/行）+ 新增一种战前动作的 7 步配方 + 5 个必守的坑；并确认预留接口 12 项里有 4 项是 2 个开关（→10 项） |

**2026-12-05 改动（★★ 有机前端接成「可选皮肤」，见 §10.25）**：

| 改动 | 说明 |
| --- | --- |
| **两套前端可选** | 同一份 `index.html` + 同一份作业集 JSON：**经典**（原来的界面，默认）／**有机**（新视觉与交互层）。切换后**自动刷新**（`jobFrontendCommit` 里 `location.reload`；被未保存改动拦住时有「立即刷新」兜底）；只存本机 `localStorage`，不进作业集 |
| **三个入口** | ① **教学看完弹一次**（`job-guide-done` → `18-frontend-ask.js` 的底部横条，选完记住不再问）；② **工具栏「📋 总览」右边那颗 `🌿 界面：…`**（点一下切另一套，标签跟着变）；③ `⚙ 高级设置 → 前端外观`。另有 `?ui=organic` / `?ui=classic` 临时覆盖（不写存储） |
| **门控唯一出口** | `17-frontend-mode.js` 的 `jobFrontendIsOrganic()`；有机层每个文件首行自检、`44` 反向自检 —— 两套手机壳**互斥**，只能装配一个 |
| **新增文件** | `17` 模式开关 / `18` 首次选择提示 / `48` 有机核心（标尺·碎裂·标本展·植物轮盘）/ `49` 顺序链星体舞台 / `50` 载入动画族 / `51` 有机手机壳 / `css/organic.css` / `vendor/three.min.js` |
| **剥离离线件** | 离线版的 `fetch` 模拟、`jobSave`→下载、离线横幅与 9 行"导出"文案**一律没搬**；服务端作业集库（`/list_jobs` `/save_job` …）原样保留 |
| **three.js 懒加载** | 仓库版不内嵌 669KB：`48` 在页面 load 时异步拉 `static/vendor/three.min.js`；没有它只是"没有碎裂/没有星体"，**不影响任何功能** |
| **门禁** | `repro_registry` 新增 §10（门控/分层/DOM 契约）＋ §7 多一条 `organic.css !important ≤ 121`（冻结，只准降）；新增 `tests/repro_organic.js` |

**2026-11-02 追加（★★ 神器链加固，见 §10.21）**：

| 改动 | 说明 |
| --- | --- |
| **jumpback 置顶** | 选神器链 10 个节点里 8 个的 `next` **第一位**统一挂 `[JumpBack]定位_全局_服务器通讯中` |
| **OCR 核对** | 点开卡片后新增 `无尽挑战_核对神器`（`roi [264,326,752,175]`），`expected` 由 runtime 注入 |
| **核对文本来源** | `data/artifact.json` 的 `desc` → `35` 的 `jobArtifactVerifyText`（取**中间那句**）→ `27f` 导出 `artifact_verify` → `engine` → `runtime` 注入（★ 原为 `static/artifacts.json`，2026-12-11 已迁到 `data/`） |
| **装完复核** | 新增 `无尽挑战_确认已装备`（OCR「卸下」，`max_hit 3`） |
| **滑动上限 + 兜底** | `选择神器_滑动` 加 `max_hit 6`；新增 `无尽挑战_神器_未找到`（播报后关界面，绝不空链） |
| **max_hit 清零** | `runtime._clear_artifact_hits()`：`max_hit` 是任务累计的，不清零第二关就滑不动 |

**2026-11-02 追加（★★ 编队植物补位，见 §10.22）**：

| 改动 | 说明 |
| --- | --- |
| **判定** | 编队模式 **且** 该关别植物 `<8` → 卡槽不满、正赛开不了（纯作业集数据，零识别；正赛/训练一致） |
| **做法** | **串联不是替换**：编队照常选完 → 点回「植物」页签 → SelectPlants 的 **0 植物 + 占位填充**把空槽填满 |
| **pipe（用户亲写）** | `02_endless_plant_choose_ref.json` 新增 `无尽挑战_植物补位_返回` / `无尽挑战_植物补位` |
| **runtime** | `_need_plant_fill()` + `_inject_artifact` 里改写 `无尽_选择编队.next` / `无尽挑战_植物补位.next`（补位后仍能接神器） |
| **每次换表检查** | 判定放在 `_inject_artifact` —— 它是 `_apply_table → _inject_lineup → _inject_artifact` 这条换表必经链的末点 |

**2026-11-02 追加（P0 收官：`jobPinSteps` 身份换 sid ＋ 等待撤回 ＋ 文档订正）**：

| 改动 | 说明 |
| --- | --- |
| **`jobPinSteps` 身份换地基** | 从「钉落点对象引用」改成「钉稳定 `sid`」，对象引用只作 sid 算不出来时的兜底 → `gidx` 彻底降级为「写兼容字段 `picked` 的下标」。§4.7 那两条边界（标记滑位 / 悬空键）全部关闭，**P0 正式收官**。验证 `fuzz_drag 500×150` 0 首错 |
| **「等待」预留项撤回** | 上一轮把它实现成 `pre_delay` 注入能跑通，但**用户决定先不要**（2026-11-02），代码已整体回滚：`implemented` 回到 `false`、`pre_battle_dsl` 回到恒空、`_inject_pre_battle_wait` 删除。两条实现路子记在 §10.10-B 第 1 行备查 |
| **文档订正 4 处** | ①§5 键列表补上 `special_tables`（原写「5 个键」）②§4.6「sids 必须两边一起改」被 §4.55 推翻（Python 不用改）③§10.7-G 的 P0 标「全部收官」、P1 轻量版已做/彻底版未做、P2 P3 已做、P4 不做 ④§10.21-F 的 5 条未验证 → 用户实测「没啥问题」（原文保留备查） |

**2026-11-02 追加（★ 失败后选项搬进网页 · 每张表单独设；特殊表 UI 撤回）**：

| 改动 | 说明 |
| --- | --- |
| **★ 失败后选项搬进网页** | 每张阵容表一个 **`fail_after`**（`stop` 默认 / `reset` / `continue`），UI 在**阵容表表单行** `#tfFailAfter`（挨着「boss 关」下拉）。runtime 换表时覆盖 `无尽挑战_提示_返回地图.next`（那个 option 本来做的就是这件事）→ **这张表说了算**。★ 用户已把 MAA 那边那个 option **删掉**，所以不再有「跟随全局」这一档；默认 `stop` 注入 `next=[]`，与 pipe 原值一致。见 §10.23 |
| **特殊表：已彻底删除** | 先撤了 UI（按钮 + 弹窗 + `46-jobset-special.js`），随后按用户「特殊表本身就也是一张表，加载后和普通表没区别」**把整套概念也删了**：`special_tables` 字段、`JOB_SPECIAL_TRIGGERS`、`reserved.py` 的 SPECIAL_*、engine 字段、selfcheck/repro 断言全部移除。旧作业集里残留的该键会被**当未知键忽略**（无害） |

**2026-11-02 追加（📋 设置总览：所有配置一处可查）**：

| 改动 | 说明 |
| --- | --- |
| **工具栏「📋 总览」** | 独立弹窗 `#jobOverviewModal`，**按表分组的设置中心**：一张表一个卡片 —— 上半是三行 option（**选卡/编队号 · boss 关阵容 · 失败后**），下半是**补给独立区块**；最下面一行是「开局前动作（未实现）」。全部可直接改。<br>★ **补给分两类**（25 的约定）：有顺序项带 `① ② ③`（顺序 = 优先拿哪个）；`pinned` 项（**「查看」**）**没有顺序**，单独显示成开关。<br>改完：当前表同步回主表单（`jobFillForm`）→ 重绘 → `jobSaveLocal`。作业集级全局项（局外选卡 / 识别速率 / 世界 / 标签）**刻意不放** |
| **纯数据层可测** | `jobOverviewTables()`（读）+ `jobOverviewApply(idx, field, value)`（**option 唯一写入口**）＋ `jobOverviewToggleSupply(idx, candId)`（**补给按指定表**选/取消；25 的 `jobToggleSupplyItem` 只认 currentTable，这里不能复用）→ `repro_undo_boss` E 节 **15 条**断言覆盖；`jobRenderOverview()` 才碰 DOM |
| **新弹窗三处登记** | `index.html` + `base.css`(`#jobOverviewModal`) + `27e` 的 `JOB_MODAL_SELECTORS`（`repro_registry` 已验：面板型弹窗 19 个全登记） |

**2026-11-02 改动（编辑器 · 移动端，见 §10.11 / §10.12）**：

| 功能 | 说明 | 位置 |
| --- | --- | --- |
| **棋盘尺寸变量化** | `.cell` 与同格缩略图的 9 个定位/尺寸全部由 `--cell` + `--u` 等比推导（桌面值一字不差） | `base.css` 顶部「棋盘尺寸变量」 |
| **手机 / 窄屏断点** | ≤900px：整页收缩、两栏上下堆叠、棋盘一屏放下（~38px/格）、弹窗贴底整屏、链条按钮改右下角浮动 | `base.css` 末尾「移动端 / 窄屏」 |
| **`⤢ 放大` 棋盘开关** | 手机专用（桌面 `display:none`）：切 58px/格 + 棋盘自己横滑；状态存 localStorage | `index.html` + `27` 的 `jobApplyBoardZoom` |
| **链条 `↑` `↓` 移一位** | **触屏不支持 HTML5 拖拽**，这是手机上改种植顺序的入口（复用 `jobApplyDrop`） | `27` 的 `jobNudgeSelected` + 吸附栏 |
| **格内方块 `←` `→`** | 同上，本格内执行顺序的入口（复用 `jobCellQueueMove`） | `43` 的 `_cqBuildBlock` |
| **★ 手机四屏 App 壳（v2）** | 底部导航：🎯棋盘 / 🪴槽位 / 🔗顺序 / 💾作业集；表条（切表 + 当前动作 + 状态镜像）；**长按 = 右键**；桌面零影响 | `44-jobset-mobile.js` ★新增 + `base.css` 末尾一节（见 §10.13） |

> ★ 第一版把按钮一律放大到 ≥34px，用户实测反馈「**按键太大**」→ **已回退**（见 §10.11-E）。
> ★ 第二版是「压窄桌面版」，用户反馈「**没怎么改，不好适配**」→ 推翻重做成四屏壳（§10.13）。

**2026-11-02 改动（运行时 · ★ 识别过程日志，见 §10.17）**：

> 用户原话：「给自定义动作，局外局内的选卡加上识别过程中给详细的日志，
> 现在给的日志只有 ocr 核对那一条，局外选卡又没日志」。

| 功能 | 说明 |
| --- | --- |
| **选卡逐帧识别日志** | `SelectPlants` 两个模式都逐帧打：目标、roi、阈值、尺度、候选数、**最高分（低于阈值也打）**、否定卡位、踩点、滑动相似度、回顶次数 |
| **局外 80 选卡也有日志了** | 入口横幅 + 每帧「目标 #k 最高分 x.xxx（阈值 y）」+ 结束时「按序选中 = [(植物, 屏N, 分数)] + 耗时」 |
| **编队选择日志** | 每轮 OCR 可见数字、**每个数字的近白占比**、白字集合、判据是否满足 |
| **自定义动作日志** | `JobSetPlan` 打「关卡→表」依据 + 阵容签名判定；`JobSetStage` 打 boss 判定的来源；`JobSetAutoCount` 打 OCR 候选；`_apply_outer_pick` 打 mode/株数/注入的识别几何 |
| **新参数「详细日志」** | `SelectPlants` 的 `custom_action_param`，缺省 `true`；关掉只留结论行（`[SelectPlants][识别]` 前缀不变） |
| **`match_plants(threshold=None)`** | 新增「不设阈值」探针模式 —— 只给日志用，计算量与 `find_best` 完全相同（NCC 相关图本来就整幅算完） |

**2026-11-02 追加：局外选卡阈值降到 0.8（用户要求，其余不变）**

| 位置 | 改什么 | 备注 |
| --- | --- | --- |
| `pipeline/endless_ref/06_endless_80plant_choose/0601_80plant_choose_1.json` | `无尽80植物编辑方案1_准备选择80个植物` 的 `custom_action_param.匹配阈值` **0.9 → 0.8** | 这是**生效的那一份**；runtime 注入只覆盖「无尽局外选卡 / 植物列表」，阈值从 pipe 合并 |
| `agent/select_plant/custom_select_plant.py` | 新增常量 `ENDLESS_THRESHOLD = 0.80`；参数里**没写** `匹配阈值` 时，局外 80 选卡回落 0.80 | 局内 8 槽仍是 **0.90**（那里靠 OCR 名字核对，阈值必须紧）；pipe 显式写了就以 pipe 为准 |

> 为什么要区分：局外界面卡牌**没有文字**、也没有核对手段，0.90 偏紧容易漏认；
> 而且它后面还有「按名除名 + 触底回顶重扫」兜着，误点的代价比局内小。

---

**📌 口径更正与补档（2026-12-06 整理，一次说清；细节仍以上面正文各节为准）**：

| 位置 | 旧口径（正文里已被推翻/更正） | 以哪段为准 |
| --- | --- | --- |
| §10.21-D | 「核对神器 `expected` 默认 `["神器"]`，没配也不卡死」 | **2026-11-25 起：表里配了核对文本才注入，没配就完全不碰该字段**（原兜底会让神器链卡死） |
| §10.22-B | 「补位判定数 `lineup.plants`」→ 又改成「数 `slots`」 | **2026-12-06 起：数 `eff_slots(is_boss)`**（普通关 = slots；boss 关 = slots 叠加 `bossSlots` 覆盖层） |
| §10.24-C | 「主计数点 = `收尾重开 → 重开计数_收尾`」 | **2026-12-06 起：唯一计数点 = `进入到局内(_boss) → 重开计数(_boss)`**；收尾重开不再单独计数 |
| §9 / §11（历史记录） | 「`check_graph` 报 3 个 / 6 个空 next」 | **实测 10 个**，全是运行时注入的空壳 |
| §0（本节） | 12-04 之后的改动没登记 | `custom_select_plant.py`（f4403d8「避免识别拓式字体为吹风英兰」）、`secret_realm/land_palace_i` 和 `secret_realm/land_palace_ii` 的 roi 修正（9433951 等） |

---

## 0.1 ★ 给下一个 AI 的开工清单（先读这一节，能省掉一半 token）

**改动前必读顺序**（只读这三处，别通读全仓）：

1. 本节 + **§10.7**（2026-10-30 那一轮的全部坑与约定）；
2. 要改的那个文件的**顶部注释块**（`42-jobset-batch.js` / `04-cards.js` 撤销段 /
   `27a-jobset-steps.js` 步骤模型段 / `24-jobset-fields.js` 的 `jobSegPlacements` 都写了"为什么"）；
   ★ `27` 已于 2026-11-02 按主题拆成 `27a`~`27f`，映射表见 §1。
3. `AGENTS.md` 七条铁律 + 门禁表。

> **★ 只是想加数据（植物 / 动作 / 神器 / 世界 / 标签 / 挂件 / 地图机制）？**
> **直接读 §14，不用看别处** —— 全部在 `static/data/*.json`，改完 Ctrl+F5 生效，
> 不用改代码、不用重启。§14 里有每种数据的字段表、写错了会怎样、对应门禁。

**编辑器高频定位（编辑器 = `static/js/*`，38 个文件、共享全局作用域、数字前缀=加载顺序）**：

| 想改什么 | 去哪 |
| --- | --- |
| **加/改数据（植物/动作/神器/世界/标签/挂件/地图机制）** | **`static/data/*.json`（唯一真源）—— 详见 §14** |
| 数据模型 / 表字段 / 关卡覆盖 | `20-jobset-core.js`（`jobNewTable` 是字段总表） |
| 槽位、棋盘落子、槽号搬迁 | `21-jobset-levels.js`（`placePlantOnBoard` / `jobSyncSlotPlantOnBoard` / `jobClearNormalSlot`） |
| 链条顺序、槽位键 | `22-jobset-chain.js` + `27a-jobset-steps.js`（`jobResolveSteps` / `jobStoreSteps`） |
| 链条块渲染 / 拖拽接线 | `27c-jobset-chain-render.js` + `27b-jobset-stepcfg.js`（`jobApplyDrop` 在 27a） |
| 槽位胶囊 / 植物选择器 / 更多列表 | `27d-jobset-slots.js` + `27e-jobset-hotkeys.js` |
| 撤销 / 重做 | `04-cards.js`（引擎）＋ 记录点挂 `29-jobset-init.js` 的 `jobSaveLocal()` |
| 快捷键 | `27e-jobset-hotkeys.js` 的 `jobHotkeyBlocked` / `JOB_MODAL_SELECTORS` |
| 落子动作（喂豆/铲子/点击格子…） | `15-board-actions.js`（注册表，唯一入口，见 §10.3） |
| **预留接口（没实现的功能都在这）** | `16-jobset-reserved.js` ＋ `agent/jobset/reserved.py`（见 §10.10） |
| 棋盘右键 / Ctrl+右键 / 格内顺序方块窗 | `08-board-data.js`（右键分支）＋ `43-jobset-cell-queue.js`（§10.8） |
| 槽位 ✕（含 Ctrl+左键直接删） | `27d-jobset-slots.js` 的槽位胶囊 ＋ `42` 的 `jobDeleteSlotHere` |
| 导出 / jobBuild / jobSave | `27f-jobset-export.js` |
| 通用动作（点波/捡豆/切换形态…） | `24-jobset-fields.js` 定义 + `agent/jobset/dsl.py` 编译（见 §10.2） |
| 槽位连续化 / 替换 / 删除植物 | `42-jobset-batch.js` |
| 布局（1-149 关图层） | `34-jobset-layout.js` |
| **手机 / 窄屏样式** | `base.css` **顶部** `--cell` 变量（棋盘缩放的唯一入口）＋ **末尾**「移动端 / 窄屏」一节（见 §10.11） |
| **前端外观（经典 / 有机）** | `17-frontend-mode.js`（判据 + `?ui=`）＋ `18-frontend-ask.js`（教学看完弹一次）；有机层 = `48`~`51` + `css/organic.css`（§10.25） |
| **战前动作（选卡 / 编队 / 神器 / 刷新下一波 / 场外加速）** | **设计见 §10.28（拼装器模型）**；运行时唯一入口 `_inject_lineup()`（`runtime.py:973`） |
| 存/取作业集、作业集列表 | `28-jobset-io.js` |

**门禁（编辑器改动只需要这两条，不需要跑 Python）**：

```powershell
cd game_assist_tools\endless_setup
node --check static\js\<改过的文件>.js          # 每个改过的文件都要
node tests\repro_undo_boss.js ; node tests\repro_copy_scope.js ;
node tests\repro_slot_compact.js ; node tests\repro_cell_queue.js ;
node tests\repro_shuipi.js ; node tests\repro_reserved.js ; node tests\repro_nudge.js ;
node tests\repro_mobile.js ;
node tests\repro_registry.js ;                  # 静态登记检查（不开浏览器，改任何「登记表」必跑）
node tests\repro_action_dsl.js ;                # 动作 DSL 跨语言契约（改 data/action/*.json 必跑）
node tests\repro_dirty.js ;                     # 未保存改动防护
node tests\repro_sid.js ;                       # 步骤稳定身份 sid（P0 第一步）
node tests\repro_swipe_ms.js ;                  # 滑动时长：旧作业集只带作业集级 swipe_ms -> 载入时固化到每个滑动段
node tests\repro_organic.js ;                   # 有机前端：门控 / 装配 / 两套手机壳互斥（§10.25）
node tests\fuzz_drag.js 200 100                 # 链条相关必跑
```

**当前基线（2026-12-11，编辑器侧全绿）**：**55 个 JS** `node --check` 通过；上述 **14 套**回归全过；
`fuzz_drag 200×100 → 0 会话首错`；`selfcheck.py` 全部通过；临时脚本（`zz*` / `_*` / `.tmp_*`）为空。
**2026-12-12 更新**　`check_graph.py` 将有依据的空出口分为动态接线、识别守卫、
JumpBack 回跳和终点。加 `--strict-empty` 可按原口径列出全部 18 项并返回 1。
未知空出口、悬挂回跳、反向断路及本目录 JSON 解析错误仍会让默认检查失败。
`selfcheck.py` §13b 用模拟上下文核对动态节点实际写入的 next 和跳转目标。
改动自定义动作后也要跑 `node tests/repro_custom.js`、`node tests/repro_mobile.js`。
手机选择器和存档读写分别由 `node tests/repro_mobile_pickers.js` 和
`..\..\.venv\Scripts\python.exe -X utf8 -B tests/repro_job_storage.py` 回归。读写测试使用临时目录。

**三条最容易踩的坑**（都踩过）：

1. **新弹窗必须两处登记**：`base.css` 那组 `#jobPickModal, #tableCopyModal {...}` 的
   id 选择器（样式是**按 id 逐条写的**，只加 HTML 会"点了没反应"）＋
   `27-jobset-board.js` 的 `JOB_MODAL_SELECTORS`（键盘闸口）。
2. **槽号被五处数据引用**（槽位表 / boss 覆盖层 / 形态 / 动作后等待 / 棋盘落点+链条段），
   任何"挪槽"必须走 `jobCompactSlots()`，禁止就地改号。
3. **boss 槽位是稀疏覆盖层**："没写键 = 沿用普通关同槽"。所以
   ① boss 落子即固化成显式覆盖；② 普通关改植物/清槽只动普通关棋盘；
   ③ 压实后尾部要显式置 `null`，否则删掉的槽会"自己长回来"。
4. **跑不了无头浏览器**（§7）：一切布局/CSS 类改动只能靠用户 Ctrl+F5 眼看，
   逻辑用 `node tests\*.js` 兜底。
5. **撤销记录点必须放在渲染之后**（§10.8-H，2026-10-31 用户实锤）：
   渲染会改数据（`jobEnsureSeq` 补 seq/ord、`jobGetChainOrder` 写回覆盖率段），
   先把 `jobSaveLocal()` 存了就等于记了个"渲染前"的旧快照 ——
   用户按 Ctrl+Z 第一下**看起来没反应**（状态栏还说已撤销），得按第二下。
   正确顺序永远是：**改数据 → 重绘 → 最后 `jobSaveLocal()`**。

---

## 1. 三层架构

| 层 | 位置 | 职责 |
| --- | --- | --- |
| 网页（编辑器） | `game_assist_tools\endless_setup\static\` | 可视化配置，导出作业集 JSON |
| 数据（作业集） | 用户数据目录，口径见 `agent/jobset/engine.py` 的 `jobs_dir_for()`：开发仓库 `assets/resource/jobs/`、桌面发行包 `<包根>/jobs/`、安卓 `<pi>/../jobs/`（**必须在包外**，否则更新清空，见 §12.1「作业集目录」） | 每个阵容一张表 |
| 运行时（执行） | `agent/jobset/*` + pipeline → 驱动 BatchSwipe | 解析作业集并注入管道 |

执行层**复用两个成熟动作，不重写**：

- `agent/actions/batch_swipe.py` → `BatchSwipe`（组合动作 DSL）
- `agent/select_plant/custom_select_plant.py` → `SelectPlants`（选卡）

### 网页端文件结构（已拆分）

`index.html` 原本是 7995 行的单文件，现已拆分为多文件：

```
static/
├── index.html          # 仅 head + 资源引用 + body 结构
├── data/               # 手维数据（植物/世界/标签/挂件/神器/机制/动作），详见 §14
├── button/             # 通用动作 / 落子动作的图标（webp）
├── card_bg/            # 卡槽品质底图 rare_0..4
├── plant/              # 植物立绘
├── supply/             # 补给图标
├── css/
│   ├── base.css            # 手写主样式
│   ├── organic.css     ★   # 「有机」前端样式层 —— **只在有机模式由 17 注入**（§10.25）
│   └── vendor-fluent.css   # 第三方 Fluent UI 样式
├── vendor/
│   └── three.min.js    ★   # three.js r160（MIT，669KB），有机层懒加载；缺了只少 3D
└── js/
    ├── 01-options.js … 14-onload.js              # 选项树编辑器（section 1–14）
    ├── 15-board-actions.js ★                     # 落子动作注册表（扩展入口）
    ├── 16-jobset-reserved.js ★                   # 预留接口注册表（只留接口不写实现，§10.10）
    │                                             # 必须在 15 之后、20 之前加载
    └── 20-jobset-core.js … 41-jobset-tags.js     # 作业集编辑器
                                                  # （37 世界 / 38 备注 / 41 标签 …）
    ├── 27a-jobset-steps.js ★                    # 【2026-11-02 由 27-jobset-board.js 拆出】
    │                                             #   步骤模型 / 链解析 / 唯一 drop 出口
    ├── 27b-jobset-stepcfg.js ★                   #   步骤参数弹窗 + 拖拽接线 + ↑↓移一位 + 棋盘缩放
    ├── 27c-jobset-chain-render.js ★              #   链条渲染（一株一块 / 无间隔组 / 通用动作块）
    ├── 27d-jobset-slots.js ★                     #   槽位面板 + 拖拽自动滚动 + 链条抽屉
    ├── 27e-jobset-hotkeys.js ★                   #   更多列表 + 快捷键 + 键盘闸口 + 植物选择器
    ├── 27f-jobset-export.js ★                    #   jobBuild 导出 / jobSave / 元信息
    └── 42-jobset-batch.js ★                      # 批量替换植物 + 槽位连续化（压实）
                                                  # 必须最后加载（Ctrl 不到的扩展点）
    └── 43-jobset-cell-queue.js ★                 # 格内落子顺序方块窗（右键棋盘格）+ Ctrl 右键清空
                                                  # 见 §10.8；排在 42 之后
    └── 44-jobset-mobile.js ★                     # 手机端 App 壳（四屏 + 底部导航 + 长按=右键）
                                                  # 必须最后加载（要包 jobLoadTable 等）；桌面零影响
                                                  # 见 §10.13
    └── 45-jobset-dirty.js ★                      # 未保存改动防护（脏标记 / beforeunload / 三入口确认）
                                                  # 见 §10.16
                                                  # （46 = 特殊表弹窗，2026-11-02 已按用户要求撤回，编号不复用）
    └── 47-jobset-overview.js ★                   # 📋 表设置总览：按表分组列出 option，**可直接改**
                                                  # 读 jobOverviewTables / 写 jobOverviewApply（纯函数，可测）
    ├── 17-frontend-mode.js ★                     # 前端外观（经典 / 有机）—— 门控**唯一出口**
    │                                             # 必须在 16 之后、20 之前：44 与 48~51 都读它
    ├── 18-frontend-ask.js ★                      # 首次「选哪套界面」横条（教学看完弹一次）
    ├── 48-organic-core.js ★                      # 有机层①：切表标尺/残影、删表碎裂、作业集标本展、植物轮盘
    ├── 49-organic-sequence.js ★                  # 有机层②：顺序链星体舞台（左链表 + 右 three.js）
    ├── 50-organic-loader.js ★                    # 有机层③：5 种载入动画
    └── 51-organic-mobile.js ★                    # 有机层④：手机三屏壳（与 44 互斥，只能装配一个）
```

> ⚠️ **关键**：Flask 的静态目录挂载在 **`/static/`**（`Flask(static_folder=STATIC_DIR)`），
> 不是根路径。所以 `index.html` 里的引用必须是 `/static/css/...`、`/static/js/...`；
> 写成相对路径 `css/...` 会 404。
>
> 数字前缀表示加载顺序，`<script>` 为非 module 模式，所有文件共享全局作用域。
>
> ★ `15-board-actions.js` **必须排在 `08-board-data.js` 之前**加载
> （棋盘渲染要用注册表判定动作）。

---

## 2. 作业集运行时（`agent/jobset/`）

| 文件 | 职责 |
| --- | --- |
| `engine.py` | 载入作业集，`pick_table(level)` 选表 |
| `reserved.py` ★ | **预留接口**：注册表 / 解析 / 恒空编译 / 提示文案（只留接口不写实现，§10.10） |
| `level_tracker.py` | 关卡计数器 + 得分期望 |
| `dsl.py` | 格子名 → BatchSwipe DSL |
| `runtime.py` | 全部 CustomAction / CustomRecognition |
| `report.py` | 打印作业集解析结果（调试） |
| `selfcheck.py` | 离线自测（无设备） |
| `check_graph.py` | 检查管道断路 / 悬挂引用 |

**CustomAction 清单（10 个）**：
`JobSetLoad` `JobSetFight` `JobSetLevel` `JobSetSlot` `JobSetInfo`
`JobSetReset` `JobSetRollback` `JobSetStage` `JobSetFightPlan` `JobSetEndRestart`

**CustomRecognition**：`JobSetStageChanged`

### 关键机制

- **每段一个节点**：链里第 i 段 → 独立节点（名字带段号），顺序严格跟链走。
- **关卡融合**：首帧采信 OCR；后续与「上次识别值 +1」比对；连续自洽则重同步；
  分数满 100 转纯计数。
  - 参数：`init_score=50` / `score_max=100` / **`penalty=30`** / `gain=30` / `tolerance=2`
  - **`penalty=30` 的由来**：基准帧读错一次（如 `81→21`）后，比对基准被钉在错值上，
    之后每帧**正确的** OCR 都被算成「偏差过大」，只能靠「分数触底 → 回头信 OCR」爬出来。
    - `penalty=10`：要扣 **5 次**才触底 → 太慢（实测锁在错值上好几关）
    - `penalty=50`：扣 **1 次**就触底 → 太快，任何**单帧** OCR 误读（如 `87→89`）
      都会被直接采信，把错误固化
    - `penalty=30`：**第 2 次**触底 → 计数器持续跑偏能较快纠正，
      同时给单帧误读留一次容错（见 §9 观察项）
- **换阵容**：`JobSetStage` 锁表 → `JobSetRollback`（count-1，分数不变）→
  调用 `通用_重开_暂停` → 跳回 `无尽挑战_识别开始战斗_清空卡牌` 重新走选卡流程。
- **三条链**：`once_chain` / `loop_chain` / `end_chain`。
  单次链为空时 fallback 到 `无尽局内_循环种植`。
- **节点覆盖**：`next` 覆盖成
  「`无尽局内_继续挑战`（固定首位）+ 中间按链顺序 + 链尾」。
- **滑动时长**：**每一步独立**（`chain` 段上的 `ms`，0 = 瞬滑；缺省固定 80ms =
  `24` 的 `JOB_SWIPE_MS_DEFAULT` / `compile.py` 的 `SWIPE_MS_DEFAULT`）；⚙ 弹窗里调的是这一步，
  多选后工具栏「⚙ 滑动时长」可一次批量改所有勾选的滑动步骤。
  管道里连续滑动会「第二个滑不出来」，通常把该步调到 80~100ms。
  ★ 作业集级「总水阀」（`swipeMs` / `jobMeta.swipeMs`）已于 2026-12-06 **删除**
  （用户判定它是错误设计）：它允许被设成 0、又会在载入时「固化到每个滑动段」，
  曾把一份作业集的 443 个种植段写成 0ms（瞬滑）。现在不再读 / 不再写 / 不导出 /
  不迁移它（旧文件里的该字段原样留着、无害）；空值（''/null/非法）一律当「没设置」
  -> 80，只有**显式写的 0** 才是瞬滑。
- **换阵 = 选卡 或 切换编队**：见 §2.1，编队模式会跳过整套选卡流程。

### 2.1 切换编队（用编队代替选卡）

> 需求原话：「换阵使用换编队的话就不需要选卡逻辑了」「需要重开的，也需要确认自己在选卡界面」

**作业集字段**：每张表一个 `squad`（1-6），跟着 `from_level` 走。缺省/越界/`squadEnabled:false` → `None`（走选卡）。

```jsonc
{ "from_level": 50, "lineup": {"plants": []}, "squad": 2 }
```

**运行时只改两个字段**（`runtime.py` 的 `_squad_param` / `_inject_squad`）：

| pipe 节点 | 字段 | 值 |
| --- | --- | --- |
| `无尽挑战_识别开始战斗_清空卡牌` | `next` | `["无尽挑战_切换编队"]`（默认 `["无尽挑战_选取植物"]`） |
| `无尽_选择编队`（custom 节点） | `custom_action_param` | `{"编队选择": true, "目标编队": N}`（默认目标 0=占位） |

> ⚠️ 2026-10-28 起 `无尽_选择编队.next` 也归运行时管（它是「编队模式下的选卡终点」，
> 神器链的唯一入口挂在这里 + `选取植物.next`，见 §10.5）。编队注入本身仍然只动上面两个字段。

注入点共 **4 处**：`JobSetLoad`（预计表预热）、`JobSetStage` 首次锁定、`JobSetStage` 换阵容、`_apply_table`（切表辅助）。

> ⚠️⚠️ **2026-10-23 重写：编队选择 = SelectPlants 的「编队选择」custom 模式！**
>
> 旧写法（`无尽_切换编队序号` Or 节点 + 具名分支 `识别编队1/2` 写 expected）
> 已退役。死穴：目标编队=当前编队时数字渲染变色，OCR 永认不出 -> 死循环。
>
> - 新链：`清空卡牌 -> 切换编队(点配队) -> 过滤编队颜色 -> 确认在编队界面
>   -> 无尽_选择编队(Custom) -> 选取植物_开始战斗`。
> - custom 内部闭环：整列 OCR（roi 沿用 `[132,125,77,566]`）找目标号 -> 点击
>   -> 等 500ms -> **白字核对**（白色集合 = {1,天生白} ∪ {当前选中}；
>   目标≠1 看目标变白，目标=1 看白色集合收窄为 {1}）-> 不对就反向滑回顶重选；
>   滑动带 `end_hold=1500` 防惯性过冲。
> - `squad=None` 回滚：next 还原成选卡 + 目标编队清 0（防残留）。
> - `selfcheck.py` 第 10 节会**自动对照真实 pipe 文件**（含新版结构断言），
>   pipe 结构变了会立刻报出来。

- **未配置时会主动回滚**（把 `next` 还原成「选取植物」、`expected` 清空），
  否则从编队表切回选卡表会残留上次设置。
- **`expected` 必须是字符串列表** —— 写数字 MAA 会当非法 expected，识别永不命中。
- **「确认在选卡界面」不用额外加节点**：就靠「清空卡牌」那个 OCR ——
  它认到「清空卡牌」才 Click 并走 `next`。认不到就超时，**不会误点编队**。

**网页端**：「换阵」下拉框（`tfLineupMode` = `plants`/`deck`）+ 编队号下拉（`tfDeckNo`，1-6）。
`jobBuild` 导出 `squad`；`jobApplyLoaded` 反向同步回 `lineupMode`/`deckNo`。
`jobSyncForm` 把编队号夹在 1-6。

---

## 3. 收尾链（已接通）

### 目标 pipeline 节点

```
assets\resource\pipeline\endless_ref/03_endless_fight\03_1_endless_fight_end\03_1_01_endless_fight.json
```

包含两个**空壳节点**（`enabled: false`，由运行时按作业集注入）：

```jsonc
{
    // 收尾检测：僵尸头像出现在右上角 = 最后一波
    "无尽挑战_收尾": {
        "recognition": "TemplateMatch",
        "template": ["endless/frame/僵尸头像.png"],
        "green_mask": true,
        "roi": [586, 15, 54, 57],
        "enabled": false,
        "action": "DoNothing",
        "pre_delay": 0,
        "post_delay": 15000,
        "next": []
    },
    // 收尾超时后动作 = 「重开」时的落点
    "无尽挑战_收尾重开": {
        "action": "Custom",
        "custom_action": "JobSetEndRestart",
        "enabled": false,
        "pre_delay": 0,
        "post_delay": 0,
        "next": []
    }
}
```

### 语义

**检测到最后一波 → 执行一次收尾链 → 等结算 → 若超时则按配置执行后续动作。**

### 运行时注入

`JobSetFight` 会把收尾链按「每段一个节点」生成（同 `_build_seg_nodes`），
链尾节点的 `next` 结构为：

```
["无尽局内_继续挑战", <收尾超时后动作>]
```

先识别「继续挑战」（结算画面）点它过关；识别不到（收尾超时）时，
落到「收尾超时后动作」：

| 配置 | 链尾 `next` 第二项 | 行为 |
| --- | --- | --- |
| `sub` + `once` | `无尽局内_单次种植` | 执行一轮单次动作 |
| `sub` + `loop` | `无尽局内_循环种植` | 继续循环种植（默认） |
| `sub` + `end` | `无尽挑战_收尾` | 重新执行收尾动作 |
| `restart` | `无尽挑战_收尾重开` | 重开当前关卡 |

> ⚠️ `无尽挑战_收尾重开` 的壳节点是 `enabled: false`，
> 运行时注入时**必须显式置 `enabled: True`**，否则节点不会执行。

### `JobSetEndRestart`（收尾超时 = 重开）

- **不增加计数器**：重开打的还是同一关，重开后重新识别天数会得到同一关 →
  计数器判「抖动」不推进，因此**不需要**显式 `rollback_one`。
- 调用 `通用_重开_暂停` 重开。
- 重开后跳回 **`无尽挑战_选取植物_开始战斗`**（直接开局，**不重新选卡**）。

---

## 4. 收尾参数（网页端「棋盘下侧」面板）

仅当**普通关棋盘上放了「收尾」形态的落子**时才显示。
**收尾仅对普通关生效 —— boss 关不能有收尾。**

| 字段 | 含义 | 默认 |
| --- | --- | --- |
| `endPostDelay` | 「收尾前等待」= `无尽挑战_收尾` 检测节点 `post_delay` | 15000 |
| `endLastPostDelay` | 「收尾超时时间」= 收尾链最后一个动作 `post_delay` | 6000 |
| `endAfterAction` | 「收尾超时后动作」= `sub` / `restart` | `sub` |
| `endSubAction` | 「子动作」= `once` / `loop` / `end` | `loop` |

### boss 关禁掉收尾（三重防护）

1. `jobSlotMode()`：boss 棋盘下 `end` 读取时归一化为 `loop`。
2. `jobToggleSlotMode()`：boss 棋盘下只在 `单次 ↔ 循环` 之间切换。
3. `jobNormalizeBossEndModes()`：**切到 boss 关 tab 时立即把残留的 `end` 改回 `loop`** 并保存。

---

## 5. 作业集 JSON 结构（当前网页导出）

```jsonc
{
  "code": "...", "name": "...", "max_level": 149,
  // 适配世界（2026-10-13 新增；37-jobset-world.js 弹窗编辑；运行时 JobSetPlan 首跑校验告警。
  //   ★ 当前世界注到 JobSetPlan 双节点 param —— 别注 JobSetLoad：option 会合是
  //     同节点同字段整体替换，会顶掉起始关卡 option 的 起始关卡/重置，2026-10-22 事故）
  "world": "冰河世界",              // 主适配世界（最佳适配）；"" / 缺省 = 未标注
  //   取值白名单 = 网页端 20-jobset-core.js 的 JOB_WORLDS（16 常规世界 +「地宫无尽」）；
  //   「地宫无尽」是编辑器侧的标注值，task/endless_ref 没有这个「选择世界」case，
  //   所以 GUI 不注入「当前世界」-> _check_world 直接跳过比对（不会误报）。
  "sub_worlds": ["海盗港湾"],       // 副适配世界（候选，可多选，与主世界互斥）
  // 植物备注（2026-10-13 新增；38-jobset-notes.js 弹窗编辑；仅展示，运行时不消费）
  //   costume = 布尔：是否需要装扮（🎭 模式下点植物切换，与阶数同款交互）
  "plant_notes": { "冰西瓜": { "tier": 5, "pendant": "闪耀雪花挂坠", "costume": true } },
  "artifact_notes": { "风扇": { "tier": 2 } },   // 神器备注（同 plant_notes 口径）
  // 作业集标签（2026-10-26 新增；「📝 配置」弹窗顶部的「标签」行，41-jobset-tags.js）
  //   tags = 打法开关 + 账号档位 + 条件与风险 + 失败建议（见 §5.1）。
  //   点一下加上、再点一下摘掉，不限个数；数据层是**平铺字符串数组**，
  //   分组（「选择标签」弹窗的小标题）只活在网页端界面。
  //   ★ 纯标注：不参与运行时、也不给植物备注分套
  "tags": ["开僵尸场外加速", "氪佬", "需要月卡"],
  // ★★ 预留接口（2026-11-01 建 —— 详见 §10.10）——
  //   **作业集级 3 个 + 表级 3 个**（表级见下面 tables 里）；**全部恒为默认值**
  //   （还没有界面能改它们），旧作业集没有它们，读进来 = 未启用 = 行为不变。
  //   ⚠️ 「开局前动作 → 等待」曾实现过（pre_delay 方案），用户决定先不要、已回滚，
  //      所以这里仍然是「存得住但不会执行」。
  //   ⚠️ 2026-11-02 删掉了 `special_tables`（特殊表）—— 用户定：那就是 tables[] 里
  //      的一张普通表，用布局配置/关卡区间决定何时用。旧文件残留该键会被忽略。
  "reserved_version": 1,
  "world_chains": { "enable": false, "items": [] },        // 世界作业链（按世界换阵容）
  "mode_check": { "enable": false, "expect": "ranked", "on_missing": "warn" },  // 正赛检查
  "tables": [{
    "from_level": 1, "to_level": ...,
    "lineup": { "plants": [...], "mode": ..., "deck_no": ... },
    "slots": { "1": "粉丝心...", ... },
    // ---- 表级预留字段（side = both|normal|boss；全部「存得住但不执行」）----
    "pre_battle": [{ "id": "wait", "side": "both", "ms": 3000 }],  // 开局前额外动作（未实现）
    "pick_favorite": false,                                        // 选卡同时标收藏（未实现）
    "pick_tiers": { "1": 5 },                                      // 选卡时自由切换阶数（未实现）
    // ★ 失败后行为（2026-11-02，**每张表单独**）：stop（默认）/ reset / continue
    //   runtime 换表时覆盖「无尽挑战_提示_返回地图.next」；默认 stop = 注入 []（= pipe 原值）
    "fail_after": "stop",
    // 三条链的顺序（拖动 chip 调整）
    "slotOrder": [{key, from, to, picked?, order?}],
    "loopOrder": [...], "endOrder": [...],
    "waitAfter": { "once|card2|2,1|2": 3 },
    "slotModes": { "card1": "once|loop|end", ... },
    // 收尾参数（仅普通关）
    "endPostDelay": 15000, "endLastPostDelay": 6000,
    "endAfterAction": "sub", "endSubAction": "loop",
    // boss 关同构（前缀 boss）
    "bossSlotOrder": [...], "bossLoopOrder": [...], "bossEndOrder": [...],
    "bossWaitAfter": {}, "bossSlotModes": {},
    // 补给（每个阵容独立）
    "supplyPicks": [{"id": "all", "name": "全...", "img": "..."}],
    "non_boss": {
       "once_chain": [{"key","slot","type","label",...}],
       "loop_chain": [...], "end_chain": [...],
       "sequence": [...]        // 兼容旧字段
    },
    "boss": { "once_chain": [...], "loop_chain": [...], "end_chain": [...] }
  }]
}
```

**`waitAfter` 键格式**：`{模式}|{槽位key}|{r},{c}|{seq}`
——注意是 **(r, c) 行在前列在后**（网页端 `jobPlacementKey(mode,scopeId,r,c,seq)`）。
例：`once|card2|2,1|2` = 单次链 / 槽2 / 行2列1 = **格子2_3**。

**`slotOrder` 段格式**：`{key, from, to, picked?, order?}`

- `from:0, to:null` = 该槽全部落点（按 seq）
- `picked:[0,2]` = 指定下标（不连续时用）
- `order:[2,0,1]` = **块内自定义顺序**（拖动 chip 后写入）

### 5.1 作业集标签（2026-10-26；2026-10-27 加两组）

**标签**（`41-jobset-tags.js`）：入口在「📝 配置」弹窗顶部那一行 ——

```
标签：（未选择）  [已加的标签…]  ＋ 选择标签
```

- 点「＋ 选择标签」**跳出另一个弹窗**（`#tagPicker`，z-index 压在备注弹窗上面）分组列出全部标签，
  点哪个就加进「标签」那一行，再点一次摘掉；关掉弹窗即生效。不限个数（不做互斥校验）。
- 分组只是**界面层的排版**（`JOB_TAG_GROUPS`，展开成平铺白名单 `JOB_TAGS`）：
  | 分组 | 标签 |
  |---|---|
  | 打法开关 | `关僵尸场外加速` `开僵尸场外加速` `关刷新下一波` `开刷新下一波` |
  | 账号档位 | `难民` `0氪` `微氪` `氪佬` |
  | 条件与风险 | `需要重开` `需要月卡` `破阵风险高` |
  | 失败建议 | `失败建议：停止任务` `失败建议：重置后继续打` `失败建议：继续挑战` |
- 「失败建议」三条**故意带前缀**：导出后平铺在 JSON 里单看也知道是「打失败之后怎么处理」，
  不会和普通动作名混淆（改名前先问用户，改名 = 老作业集标签被洗掉）。
- 标签**只是作业集级标注**（导出 `tags`）：说明这份作业集适合什么开关/什么账号档位/有什么前置条件。
  ★ 它**不影响**植物阶数/挂件标注 —— 标注仍然只有一套（`plant_notes` / `artifact_notes`），
  点标签不会切换、也不会把角标变淡（早期做过的「按标签分套」已按用户要求撤掉）。
- 选择弹窗（`#jobPickModal`）里由 `/list_jobs` 带回显示成小 chip。
- agent 侧（`engine.py` JobSet）**不设白名单**，只收非空字符串、原样透传；
  唯一权威白名单是网页端 `41-jobset-tags.js` 的 `JOB_TAGS`。

**备注分套 —— 已撤掉（2026-10-27 核实）**：

- 早期做过「标签行下面再加一条『标注』行，按标签分套覆盖 `通用`」的方案，用户要求撤掉后
  代码里已经没有任何残留：`38-jobset-notes.js` 里没有分套逻辑，`engine.py` 也没有
  `tag_notes` 字段，全仓 grep `tag_notes` / `notes_sets` 均为空。
- 现状：标注**只有一套**（`plant_notes` / `artifact_notes`），标签就只是标签。
  别再照着旧记忆把它加回来；要加先问用户。

---

## 6. 验证方法

```powershell
cd D:\maapvz\MAAPVZ
.venv\Scripts\python.exe check_resource.py assets/resource     # pipeline 校验
.venv\Scripts\python.exe agent\jobset\selfcheck.py             # 引擎离线自测
.venv\Scripts\python.exe agent\jobset\check_graph.py           # 断路检查
.venv\Scripts\python.exe agent\jobset\report.py                # 打印作业集解析
```

**网页端验证**：改完 JS 后对每个文件跑 `node --check`；
启动服务后确认所有 `/static/...` 资源返回 200。

---

## 7. 环境

> 版本对齐、插件下载源等**踩坑记录**见 **§12**，这里只列日常使用的路径。

- Python：`.venv`（3.12，**无 flask**）；Flask 工具用 `D:\ana\python.exe`（flask 1.1.1）
- 启动网页：双击 `pvz.bat`（会自动挑带 flask 的解释器），端口 **5000**
- 无头浏览器：`C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`
- 补给图片素材：`game_assist_tools\endless_setup\static\supply\`

> ⚠️ **本环境无法跑无头浏览器**：Edge 在受限沙箱下启动即崩
> （`mojo platform_channel: 拒绝访问 0x5`，IPC 被禁）。
> 所以**改 CSS / 布局后无法自动验证**，必须人工在浏览器里看（Ctrl+F5 强刷）。
> 见 §10.3「踩过的坑」里的教训 2。

---

## 8. 🚨 交接给下一个 AI 的硬性要求

1. **写完后必须删除所有测试脚本。**
   本项目约定：临时脚本用 `_` 或 `zz` 前缀，用完立刻删。
   收工前跑一次：

   ```powershell
   Get-ChildItem -File | Where-Object { $_.Name -like "zz*" -or $_.Name -like "_*" }
   Get-ChildItem game_assist_tools\endless_setup\static -File |
       Where-Object { $_.Name -like "zz*" -or $_.Name -like "_*" }
   ```

   两个都应为空。

2. **不要动 `tools\` 目录**（`tools\AGENTS.md` 明令禁止，那是构建产物）。

3. 改 pipeline 后跑 `check_resource.py`；改 Python 后跑 `selfcheck.py`。
4. **改编辑器 JS 后**：每个改过的文件 `node --check`，再跑 `tests\*.js`（5 套，
   见 §11）；碰链条/拖拽/撤销/落点顺序必须加跑 `node tests\fuzz_drag.js 200 100`。
5. **交给你的是「用户实测过的编辑器」**：任何布局 / CSS / 弹窗改动都无法在本环境
   自动验证（§7 跑不了无头浏览器），改完必须让用户 Ctrl+F5 看一眼再说"完成"。
6. **新功能优先"长在现有交互上"**：用户明确讨厌多出来的独立按钮/独立弹窗
   （"批量替换"按钮就是被要求撤掉的）——替换挂植物选择器右栏、删除挂槽位 ✕ 上就是范例。

---

## 9. 已知问题 / 注意

- **浏览器缓存**：改完网页端必须 `Ctrl+F5` 强刷（不用重启 Flask）。
- **Python 改动**：需**完全重启 MAA/Agent 进程**（模块只在启动时 import 一次）。
- **Pipeline JSON 改动**：重启 MAA 或重载资源。
- **`_apply_supply` 不覆盖 `无尽局内_补给` 的 `enabled`** —— 用户明确要求 custom 不抢这个字段。
- `check_graph.py` 会报 **3 个「空 next」**，均为**有意保留的空壳节点**，
  且都是 `enabled: false`，属正常：
  - `01_endless_plant_ref.json 无尽挑战_检查是否需要选植物`
  - `01_endless_plant_ref.json 无尽挑战_选植物`
  - `endless_html_ref.json 无尽挑战_编辑作业集`
- `selfcheck.py` 的断言**已改成从常量/实际数据推导**，不再硬编码：
  - 扣分额用 `DEFAULT_INIT_SCORE - DEFAULT_PENALTY` 算，改 `penalty` 不会再假失败
  - 「至少一张表有植物列表」放宽为「**有植物 或 有编队号**」——
    编队模式的表 `plants` 本来就是空的，属正常
  - 截至最近一次运行：**全部通过，无失败项**

### 9.2 ★ 链条拖拽稳定性大修（2026-10-24，水皮报"喂豆互换"顺藤摸出 6 个结构性 bug）

**症状**（水皮原话）：循环链和单次链都有喂豆时，把一边的喂豆拖到另一边，
两条链里的同槽喂豆**位置互换**；同链拖拽也会错序；「不是关闭重开才触发」。

**根因是一个家族**：链是棋盘的派生视图，段存储用 **gidx（同槽第几个）** 指认落点，
而 gidx 由 (seq, ord/扫描序) 排序导出 —— 任何落点成员变动（mode 翻转/删除/重载）
都会让 gidx 重排，挂在 gidx 上的一切（picked/noint/times/uid）全部滑位。

**修复点**（全在 `static/js/27-jobset-board.js`，配套语义见代码注释）：

1. **`jobStoreSteps` 存盘即所见**：不再跳过 `synthesized` 步骤 —— 旧做法让
   同链拖拽/删除/成组/调参把所有"未固化落点"丢回浮动位按 seq 重排（= 同链拖完乱跳）。
2. **跨链翻转 mode 时 seq 按目标形态重编号**（`jobNextSeq`）—— 旧 seq 是源形态
   作用域的，带过去和目标已有落点**撞号**，撞号后靠 ord/扫描序兜底，
   保存重开后 ord 按行主序重建 → picked 指向另一个物理落点（= 水皮的"重开后互换"）。
   「动作后等待」的 waitAfter 键尾含旧 seq，迁移时用新 seq 重建。
3. **`jobPinSteps` 钉引用**：跨链搬运的源链重建、删除步骤，都在**变动前**给每个
   植物步骤钉上落点**对象引用**，变动后按引用刷回新 gidx、死者剔除。
   旧代码跨链源链靠"翻转后重新解析"（段上的 noint 滑到别的落点），
   删除靠"事后按 jobStepId 找回"（uid 按 key#gidx 继承 → 删错下一步）。
4. **通用动作摘除按 uid 精确命中**：同样的动作出现多次且中间隔着别的步骤时，
   按指纹摘第一个会把链序弄反（uid 兜底指纹）。
5. **`jobResolveSteps` 不再做 noint 归一化**（只留 `jobStoreSteps` 出口归一）——
   视图层归一化会直接改步骤对象，浮动补位落进「」组中段时组员被当孤立剥标记，
   后续存储把被剥对象写回 = 无间隔组静默解散。
6. **浮动补位跳过「」组**：落点补位若会插进无间隔组中段，顺延到组尾之后。
7. **跨链载荷补齐链侧字段**：植物带 times/comboMs/comboWatch/noint，
   通用带 noint + 自定义参数袋 + **神器快照**（旧版神器跨链后变裸「使用神器·?」）。

**回归测试台**（Node 直接跑，vm 沙箱加载真实编辑器 JS）：

- `tests/fuzz_drag.js [会话数] [每会话操作数]` —— 随机操作序列
  （放喂豆/加通用/同链拖拽/跨链单步/多选组搬/保存重开/删除/无间隔），
  逐步校验"视图 == 用户意图模型"，首错即停打印事前模型+事前/事后 raw。
  当前 200 会话 × 100 操作 **0 失败**。
- `tests/repro_shuipi.js` —— 水皮原始场景确定性回归
  （单次[喂豆5-5,喂豆5-3] → 搬出 → 保存重开 → 搬回 → 位置不变）。

### 9.1 观察项（暂不改，先攒数据）

- **`_ocr_self_consistent()` 的判据是「严格 +1」**，所以同一帧内连续读到同一个值
  （`samples = [82, 82, 82]`）反而被判为**不自洽**。反直觉，但目前影响不大
  （`penalty=30` 后的「触底重信 OCR」更可靠），先观察。
- **`locked`（纯计数器）模式跑偏后无法自愈**：它只判断「天数变没变」。
  实测在**锁定那刻基数正确**时能一路跟住，所以暂不动；
  但若发现锁定后长跑偏，需要在这里加保险。
- **OCR 本身的误读**（`81→21`、`87→89`）：这是识别精度问题，**不是 replace 表能解决的**
  （那两条现有规则 `g→9`/`G→6`/`《→8` 都是「非数字→数字」，
  而这两次是**数字变数字**；加 `2→8` 会误伤真正的第 2 关/第 20 关）。
  真要修得动 `roi` / `threshold` 或改数字模板匹配，**需要实际截图才能判断**。

---

## 10. 原「未来要加的东西」——**四条已全部落地**（2026-11-02 逐条复核代码）

> 本节原是 2026-10-01 登记的「已登记但未开工」。**2026-11-02 复核（编辑器 JS + agent Python 两边都 grep 过）：
> 四条都已实现**，落点见下表；下面的原文需求描述保留作留档，别再当成「还没做」重提一遍。

| # | 需求 | 状态 | 落点 |
| --- | --- | --- | --- |
| 1 | HTML 适配无尽局外选 80 个植物 | ✅ 已实现 | 编辑器 `static/js/32-jobset-outer.js`（`#outerPicker`，`index.html` L715 起）＋ `base.css` 的 `#outerPicker` 段（行内样式已搬出，含手机全屏版）；字段 `outer_pick`，存取链路 `27f`（导出 L360）/ `28`（读回 L464）/ `29`（缓存 L42）；运行时侧 `_apply_outer_pick`（§13.2）。含收藏（与局内**分开算**）、稀有度页签、三种排序、调整顺序、补齐空选；导出时校验「`auto` 模式必须够 80 个」（`27f` L420） |
| 2 | 使用神器 | ✅ 已实现 | 通用动作 `ga:artifact`（`24` 的 `JOB_ARTIFACT_ACTION`，插入时**快照** `artName/artType/artBody`）＋ 落子动作 `artifactswipe`（`15` L61-70，拖拽类神器如魔豆：从神器初始化位置拖到格子，图标跟随当前神器）。覆盖 `click/swipe/hold`、`special` 的葫芦小/中/大体型、相机拍照/打印（§10.5 / §10.6） |
| 3 | 通用动作「滑飞弹」 | ✅ 已实现 | 编辑器 `JOB_MISSILE_ACTION`（`24` L182-194，id `missile`，默认 10ms × 连击 20，`comboWatchOff` = 原子连击；`27b` L168-184 有专属「滑动时长」行）；agent `GENERIC_SWIPE_PAIR`（`dsl.py` L230-232，坐标键「滑飞弹点位1」→「滑飞弹点位2」，编译成 `swipe:点A,点B,时长`） |
| 4 | 两个坐标之间的动作 | ✅ 需求已覆盖 | ①「从 A 滑到 B」= `GENERIC_SWIPE_PAIR` 这一**族**（`dsl.py` L192 注释明写「新增同类动作只需加一行」），滑飞弹是该族第一例；② 任意两个坐标点用 `ga:custom`（`24` L123-142：`click / swipe / hold / multi`，从坐标表挑键名）；③「点 A 再点 B」用两段 `ga:custom` click 表达 |

> ⚠️ **唯一没做的只是 `15-board-actions.js` 里那个 `pairMode`**（「在棋盘上一次落两个格子当起点/终点」）——
> 至今仍是注释里的写法示例（`15` L72-88），全仓 grep `pairMode` **只命中注释与本文档**，零实现。
> 结论：**能力已被上表第 3/4 行覆盖**，`pairMode` 只是「更省事的落子交互」，不是新功能。
> 真要做得先定交互（点两次 / 拖拽）、段的 `cells` 语义（`[起点,终点]` 还是 `cells2`）、
> 以及与 `dslType` 的映射（`tap` 是单点，双点/新滑动要新的 `dslType`，见 §10.3 约束 2），
> 然后照 §10.3 加注册表一条（换唯一 `armedNo`、配图、`inMore`）。

**原登记描述（留档；状态已被上表取代，别再照它判断「还没做」）**：

1. **HTML 适配无尽局外选择 80 个植物**
   —— 网页端支持在「无尽局外」（非局内）场景下从 80 个植物中选择。

2. **使用神器**
   —— 支持「使用神器」这一动作。
   ★ **归类取决于交互**：
   - 若是「点击某个固定坐标/格子」→ 走 **落子动作**（§10.3），加注册表一条即可
   - 若是「按槽位点 N 次」→ 走 **通用动作**（§10.2 A），加 `GENERIC_SLOT_CLICK` 一行
   - 坐标表里已有 `神器_初始化_神器位置` / `神器_初始化_葫芦小体型`，可能可复用

3. **通用动作增加「滑飞弹」**
   —— `JOB_GENERIC_ACTIONS` 目前只有 `wave`（点波）/ `bean`（捡豆）/ `speed`（加速）。
   ★ 照 §10.2 的流程加：坐标表 + `GENERIC_SLOT_CLICK`（若按槽位）或
   `generic_dsl` 新分支 + `JOB_MORE_ACTIONS` 一个定义。

4. **两个坐标之间的动作**（用户提出，尚未细化）
   —— 例如「点 A 再点 B」「从 A 滑到 B」。
   ★ 已有预留：`15-board-actions.js` 的注释里给了 `pairMode` 的写法示例，
     但**一次落两个格子**的交互（怎么选起点/终点）还没设计。
     若要做，需要先定：
     - 落子交互（点两次？还是拖拽？）
     - 段的 `cells` 语义（`[起点, 终点]` 还是新增 `cells2`）
     - agent 端编译（`tap` 是单点，双点/滑动要新的 `dslType`，见 §10.3 约束 2）

---

## 10.1 已完成的：「切换形态」通用动作

> 入口是棋盘右侧通用动作按钮组**末端的「更多」按钮**（`#moreList` → `#morePicker`）。

**交互**：选槽位 1-8 + 填点击次数 → 插入到指定链。

| 项 | 说明 |
| --- | --- |
| 坐标 | `coords.json` 顶层键 `槽1切换形态` … `槽8切换形态` |
| 动作语义 | **纯点击**，不做形态档位换算 —— 填几次就点几次 |
| 间隔 | **不加**。要控制节奏由用户在链里插「等待」段（等待仍是合法链段） |
| 上限 | 槽位 1-8；次数 1-20（`GENERIC_FORM_TIMES_MAX`） |

**段形状**：`{ key: 'ga:form', ga: 'form', slot: N, times: M }`

**DSL 编译**（`dsl.py` → `generic_dsl(action, coords, ms, slot, times, params)`）：

```
slot=3 times=2  ->  click:槽3切换形态;click:槽3切换形态
```

> ★ 新增的通用动作请**统一走 `params` 参数袋**（把整个段传进去），
> 不要再往函数签名里加位置参数。`slot`/`times` 两个位置参数只为向后兼容保留。

> ⚠️ **槽位越界不夹取**：`slot=9` 一律返回 `None` 并记 `missing`，
> **不能悄悄退化成槽 8** —— 那会点错槽位的按钮。次数越界才夹取（1..20）。

**网页端**：`JOB_FORM_ACTION`（`24-jobset-fields.js`）用 **`params` 声明**参数
（见 §10.2 C）；`jobGenericActionById` 从 `JOB_ALL_GENERIC_ACTIONS` 取，
**但按钮组仍只渲染 `JOB_GENERIC_ACTIONS` 的 3 项** —— 扩展动作只从「更多」进。

**易丢字段的四处坑（都已接好，改动时务必留意）**：

| 位置 | 函数 | 不通会怎样 |
| --- | --- | --- |
| `23-jobset-end.js` | 重载映射 | 存盘后重载，参数被静默丢掉 |
| `27-jobset-board.js` | `jobSegsToSteps` | 每次渲染重建对象，参数丢失 |
| `27-jobset-board.js` | `jobStepsToSegs` | 存盘写回时参数丢失 |
| `27-jobset-board.js` | `jobStepId`/`jobSegFingerprint`/`jobCarryUids` | 参数不同的段撞成同一 id，勾选/拖动串位 |

> ★ 这四处**已改成由 `jobActionParams(ga)` 驱动**（`jobParamsIdentity` /
> `jobParamsGroupKey`）—— 只要 `params` 声明写对就自动覆盖。
> 「等待」的 `ms` 是同样性质的参数，当初就是照它先例加的。

**boss 关防护**：boss 关没有收尾链。`jobCycleMoreTarget` / `jobCycleGenTarget`
在目标非法（残留 `'end'`）时先规范化再切；`jobConfirmMorePicker` /
`jobConfirmGenPicker` 另有兜底 —— boss 棋盘下 `'end'` 一律改走 `'loop'`，
**绝不往 boss 的 `end_chain` 写东西**。

**验证**：`selfcheck.py` 第 8 节共 21 条断言（坐标键齐全 / 次数展开 / 缺省回落 /
越界夹取 / 槽位越界判无效 / `ga:` 前缀等价 / **参数袋形式** / **驱动表坐标齐全**）。

---

## 10.2 ★ 如何新增一个通用动作（可扩展性指南）

> 这一节是本项目**最该先读**的部分。2026-10-01 做了一次重构，
> 把「带参数的通用动作」做成了**声明式**：加动作只改**一张表 + 一个定义**，
> 弹窗 UI、chip 内联编辑、段存盘、导出 JSON、DSL 编译**全部自动跟随**。

### A. 如果是「按槽位点 N 次」这一族（最省事）

例如要做「滑飞弹」「使用神器（按槽位）」：

**① 坐标表** `agent/assets/resource/coords.json` 加键，模板必须形如 `槽N<后缀>`：
```jsonc
"槽1滑飞弹": [x, y], ... "槽8滑飞弹": [x, y]
```

**② 后端一张表** `agent/jobset/dsl.py` → `GENERIC_SLOT_CLICK` 加一行：
```python
GENERIC_SLOT_CLICK = {
    "form":  {"coord": "槽{n}切换形态", "slot_max": 8, "times_max": 20},
    "fling": {"coord": "槽{n}滑飞弹",   "slot_max": 8, "times_max": 20},  # ← 新增
}
```
`generic_dsl` **不用改** —— 它靠这张表驱动。

**③ 前端一个定义** `static/js/24-jobset-fields.js`：
```js
const JOB_FLING_ACTION = {
    id: 'fling', name: '滑飞弹', icon: '🚀', img: '',
    desc: '从指定槽位滑出飞弹',
    params: [
        { key: 'slot',  type: 'int', label: '槽位', min: 1, max: 8, def: 1, prefix: '槽' },
        { key: 'times', type: 'int', label: '次数', min: 1, max: 20, def: 1, suffix: '次' }
    ]
};
// 挂到「更多」列表里
const JOB_MORE_ACTIONS = [JOB_FORM_ACTION, JOB_FLING_ACTION];
```
**弹窗、chip、导出、存盘都不用改。**

做完跑：`selfcheck.py`（第 8i 条会自动检查新动作的坐标是否齐全）。

### B. 如果是「任意形态」的新动作

1. `dsl.py` → `generic_dsl` 里加一个 `elif aid == "xxx":` 分支，
   参数**一律从 `merged`（也就是整个段）里取**，不要新增位置参数。
2. `24-jobset-fields.js` → 加定义（`params` 写你需要的字段）+ 挂进 `JOB_MORE_ACTIONS`。
3. 其余自动。

### C. 参数声明（`params`）字段说明

| 字段 | 含义 |
| --- | --- |
| `key` | 段上的字段名，也是导出 JSON 的键 |
| `type` | 目前只有 `'int'` |
| `label` | 弹窗里的标签 |
| `min`/`max` | 取值范围（UI 与导出都按它夹取） |
| `def` | 默认值（缺省/非法时回落） |
| `prefix`/`suffix` | 显示单位（如 `槽` / `次`），chip 上会渲染成两侧小字 |
| `width` | chip 里控件宽度 px（默认 34，**不建议低于 34**） |

### D. ⚠️ 布局红线（踩过三次坑，务必先读）

**背景**：链条侧栏 `#seqDrawer` 是**固定 360px**（`.seq-drawer-body` 再各扣 12px padding、
`.seq-chain` 扣边框），**块头可用宽度只有约 334px**。而块头里还要放
拖柄 / 序号 / 图标 / 名字 / 勾选框 / ⏱ / ✕ —— 留给参数控件的空间很有限。

1. **不要「常显」多个输入框**。「切换形态」最初把槽位+次数两个 `input` 一直显示，
   结果**数字被压得看不见**（视觉上像「被遮住」）。
   现在改成 **摘要态 + 点击展开**：
   - 默认只渲染一个纯文本 chip（`jobParamsSummary`，如 `槽3 丨 2次`），
     **纯文本宽度自适应，永远不会被压没**；
   - 点它才换成输入框，`focusout` 自动收回。
   - 摘要态实测占用 257px（余量 77px），编辑态才短暂变宽。
2. **`type="number"` 的 spinner 必须关掉**。上下箭头占约 16px，
   窄框里会把数字挤没。`jobBuildParamControl` 里用内联样式关
   （`appearance:textfield` + `::-webkit-*-spin-button`），
   CSS 类里也写了 `::-webkit-inner-spin-button` 兜底。
   用户明确要求「删掉槽位的上下选择」。
3. **宽度必须用内联样式锁死四件套**（`width`/`minWidth`/`maxWidth`/`flexBasis`）。
   全局规则 `select, input { width:100% }` 在 flex 行里会撑满整行，
   把后面的勾选框 / ✕ **挤出 `.seq-chain`（`overflow:hidden`）的可视区** ——
   表现为「按钮不见了」，但 DOM 里其实存在（我第一次就是这么被骗的）。
4. `.seq-chain-head` 已加 `flex-wrap: wrap` 作为兜底：最差掉到第二行，不会再被裁掉。
   **但不要依赖它** —— 换行会让块头变高，看起来很难看。

> **教训**：这个项目的布局问题**无法靠读 CSS 推算出来**（我算过两次预算都说"放得下"，
> 实际都被裁了）。改动块头/弹窗布局后，**必须在浏览器里实际看一眼**（Ctrl+F5 强刷）。

### E. 参数丢失的四处（新增参数时逐一确认）

| 位置 | 函数 | 不通会怎样 |
| --- | --- | --- |
| `23-jobset-end.js` | 重载映射 | 存盘后重载，参数被静默丢掉 |
| `27-jobset-board.js` | `jobSegsToSteps` | 每次渲染重建对象，参数丢失 |
| `27-jobset-board.js` | `jobStepsToSegs` | 存盘写回时参数丢失 |
| `27-jobset-board.js` | `jobStepId` / `jobSegFingerprint` / `jobCarryUids` | 参数不同的段撞成同一 id，勾选/拖动串位 |

> ★ 这四处**已经改成由 `jobActionParams(ga)` 驱动**（`jobParamsIdentity` /
> `jobParamsGroupKey`）。只要新动作的 `params` 声明写对，它们会自动覆盖；
> 但请**务必实测一次「插入 → 保存 → 重载」**确认参数还在。

---

## 10.3 ★★ 如何新增一个「落子动作」（注册表驱动）

> **落子动作** = 摆在棋盘上的动作（喂豆 / 铲子 / 点击格子），
> 与「链上的通用动作」（点波 / 捡豆 / 切换形态）是**两套不同的东西**。

### 唯一入口：`static/js/15-board-actions.js`

以前新增一个落子动作要在 **6 个文件**里各改一处（左侧按钮 / 弹窗 /
棋盘渲染 / 链渲染 / 落子 / 导出），极容易漏。现在**只改这一个文件**：

```js
// 15-board-actions.js
const JOB_BOARD_ACTIONS = [
    { id: 'feed',   name: '喂豆', icon: '🫘', imgKey: 'feed',   armedNo: 9,  dslType: 'feed',   builtin: true },
    { id: 'shovel', name: '铲子', icon: '🧤', imgKey: 'shovel', armedNo: 10, dslType: 'shovel', builtin: true },
    { id: 'tapcell', name: '点击格子', icon: '👆', imgKey: 'tapcell', armedNo: 11, dslType: 'tap', inMore: true,
      desc: '选中后在棋盘落子，执行时点一下那个格子' },

    // ★★★ 新增动作就加在这里 ★★★
    // { id: 'dragcell', name: '格子间滑动', icon: '↔️', armedNo: 12, dslType: 'drag',
    //   desc: '从起点滑到终点', inMore: true }
];
```

**图标**：在 `24-jobset-fields.js` 的 `JOB_UI_IMG` 里加一行
（图片放 `static/button/<名字>.webp`），然后注册表的 `imgKey` 指向它：

```js
// 24-jobset-fields.js
const JOB_UI_IMG = {
    ...
    tapcell: 'static/button/点击格子.webp'
};
```

> 没配 `imgKey` 时 `jobBoardActionImg()` 会**回退到铲子占位**
> （方便先把功能跑通、后补图）。

加完之后**自动生效**的部分：
左侧按钮、左侧「更多」弹窗、棋盘落子、棋盘标记渲染、链上的块、
链段导出、存盘重载、W/S 键盘循环、状态提示、取消选择弹窗图标、
同格缩略图计数、`jobSlotKeyOf` / `jobSlotLabel`。

> ★ 但**「常驻显示 / W/S 可达」是有条件的** —— 新动作落子之前，
> 左侧不显示、W/S 也循环不到它。见 **§10.3.2**。

### ⚠️ 三个必须注意的约束

1. **`armedNo` 必须唯一，且 ≥ 9**（1-8 是植物槽）。
   建议从 11 往后递增。重复会导致选错动作。
2. **`dslType` 决定 agent 怎么编译**。目前 agent 端（`dsl.py` / `runtime.py`）
   只认这几种，**新增 dslType 需要同步改 agent**：

   | dslType | 编译结果 | 说明 |
   | --- | --- | --- |
   | `plant` | `swipe:种植物_初始化_第N个槽位,种植物_初始化_格子C_R,80` | 从卡槽滑到格子 |
   | `feed` | `swipe:种植物_初始化_能量豆位置,种植物_初始化_格子C_R,80` | 从能量豆滑到格子 |
   | `shovel` | `swipe:种植物_初始化_铲子位置,种植物_初始化_格子C_R,80` | 从铲子滑到格子 |
   | `tap` | `click:种植物_初始化_格子C_R` | **纯点击**，无起点 |

   > ★ **坐标键名一律是完整形式** `种植物_初始化_格子<列>_<行>`，
   > 由 `find_grass_point()` 从作业集里的短名 `格子C_R` 解析出来。
   > 上面表格里的 `格子C_R` 只是简写，**实际 DSL 里绝不会是裸 `格子1_1`**
   > （coords.json 里根本没有裸键，实测只有 `种植物_初始化_格子1_1` 这种）。

   > 起点逻辑在 `dsl.py:chain_dsl` 与 `runtime.py:_build_chain_nodes` 两处，
   > **两边都要改**（它们各有一份同样的 if/elif）。

3. **`item.type` 用动作自己的 `id`**（见 `jobBoardActionItem`）。
   棋盘样式靠**统一类**选中，不再按 type 逐个列举：
   - 标记容器挂 `job-mark`（`.cell .tag.job-mark` 负责定位/尺寸/透明底）
   - 标记图片挂 `job-mark-img`（`.cell .tag .job-mark-img` 负责 100% 撑满）
   - `type` 只用于附加语义，CSS 不依赖它与子类名配对

   > ⚠️ **不要**再写 `.tag.feed .tag-feed-img` 这种「父 type + 子类名」配对选择器。
   > 两者一旦对不上（比如新动作复用了 feed 的 type 却用别的图片类），
   > 选择器就不命中，图片退回**原始尺寸**（如 500×500），
   > 被 `.cell{overflow:hidden}` 裁成「只剩中心一小块」——
   > 这正是「喂豆/铲子/点击格子只显示图片正中心」那个 bug 的成因。

### 10.3.1 单格数量上限与「+N」角标

- **落子不再去重**：同一格可以放任意多个（植物 / 喂豆 / 铲子 / 点击格子
  / 未来扩展），单次与循环形态都放开。见 `21-jobset-levels.js` 的
  `placePlantOnBoard`。
- **渲染封顶 9 个**：CSS 只定义了 `job-p1`..`job-p9` 这 9 个坐标（3×3 摆满），
  第 10 个起没有定位，硬渲染会全堆在一起。
  所以渲染时 `_pIdx >= JOB_CELL_MAX_MARKS` 直接跳过，多出来的在
  **右下角显示红底「+N」角标**（`.cell .job-overflow`）。
- 常量 `JOB_CELL_MAX_MARKS = 9` 在 `08-board-data.js` 顶部。
  **改它必须同步改 CSS 里的 `.job-pN` 定位规则**，否则角标数和实际位置会对不上。

### 🚨 踩过的坑（都已在代码里修好，列出来避免重犯）

| 坑 | 症状 | 说明 |
| --- | --- | --- |
| `runtime.py` 白名单一刀切 | **静默不执行** | `if key not in _SLOT_NODE_NAME: continue` 把新动作丢了 |
| `jobSlotKeyOf` 写死 feed/shovel | 新动作被当成 `card11` | 已改成先查注册表 |
| slotModes 初始化写死 | 新动作拿不到默认形态 | `29-jobset-init.js` / `28-jobset-io.js` 两处 |
| `jobSlotLabel` 写死 | 显示 `槽null` | 已改成先查注册表 |
| **CSS 父子配对选择器脱钩** | 标记**只剩图片正中心** | 见 §3 的警告；已改统一类 `job-mark` / `job-mark-img` |
| 同格数量限制写死 | 喂豆/铲子**不能叠放** | 旧代码注释说"单次允许重复"但代码无条件拦截；已全部放开 |
| 新增渲染**忘了删旧的** | 喂豆显示**两个** | 重构时只加不删的典型事故 |

> **教训 1**：改这类「多处联动」的代码，测试要断言**「恰好 N 个」**而不是
> **「至少有」** —— 「两个喂豆」那条就是只断言"存在"才漏掉的。
>
> **教训 2**：**CSS 类名契约要单独测**。纯逻辑测试（元素创建了、文字对了）
> 查不出「JS 挂的类名和 CSS 选择器对不上」这类问题，
> 而它恰恰表现为「东西在 DOM 里但看不见 / 显示错位」。
> 改 CSS 后请务必在浏览器实际看一眼（Ctrl+F5 强刷）。
>
> **教训 3**：**别用「父元素 type + 子元素类名」的配对选择器**做样式。
> 两个维度要同时正确才生效，太脆。用**一个统一类**表达「这是一类东西」，
> 用**另一个类**表达「具体是哪一种」。

### 验证清单（新增落子动作后逐项过）

```
.venv\Scripts\python.exe agent\jobset\selfcheck.py     # 第 8/9 节：form + tap 端到端
node --check <改过的每个 js>
```
外加**手工确认**：左侧出现按钮 / 「更多」里有条目 / 能往棋盘落子 /
链上出现块（名字不是 null）/ 导出 JSON 里 type 正确 /
**真机跑一次确实执行了**。

新增动作后建议全局搜一遍，确认没有写死旧动作名的地方：
```powershell
Select-String -Path game_assist_tools\endless_setup\static\js\*.js `
  -Pattern "key === 'feed'|type === 'feed'|'shovel'" -Encoding UTF8
```
剩下的大多应是「注册表未加载时的兜底」，属正常。

---

## 10.3.2 ★「更多」落子动作的常驻规则 + W/S 可达性（2026-10-01 第二轮）

> 需求原话：「ws 可以呼出左边面板的更多动作，这很不合理，应该是，
> 选择完（注意是左侧）更多动作后，那个动作只要有一个在棋盘里就常驻显示，
> 这个时候才能 ws 呼出，其余时间则不可以，boss 和普通关要单独设置」

### 规则

| 项 | 规则 |
| --- | --- |
| 常驻条件 | 该动作**在对应关卡的棋盘上还留着落子**（任意形态：单次/循环/收尾） |
| 内置动作 | 喂豆 / 铲子 —— `builtin:true`，**永远**常驻、永远可 W/S |
| 扩展动作 | `inMore:true`（点击格子…）—— **没落在棋盘上就不显示、W/S 也不可达** |
| 关别隔离 | **普通关与 boss 关各自独立统计**，各读各的 `boardEarly` / `boardLate` |
| 选中放行 | 已 arm 的动作**即使棋盘上没有落子**也留在面板与循环表里（否则落不了子 / 切不走） |

### 实现（三处，必须同源）

```js
// 22-jobset-chain.js —— 唯一判据，面板与 W/S 共用
function jobBoardActionHasPlacement(act)      // 该关棋盘上有落子？
function jobBoardActionCycleable(act)         // builtin || hasPlacement

// 27-jobset-board.js —— jobSlotCycleList(cur) 每次现算，不再是常量
// 08-board-data.js  —— renderAllBoards() 里补 jobRenderSlots()
```

> ⚠️ **`JOB_SLOT_CYCLE` 常量已删除，改成 `jobSlotCycleList(cur)` 函数。**
> 原因：常量只在脚本加载时算一次；用户「选更多动作 → 落子」之后循环列表不更新，
> 于是落完子按 W/S 仍然找不到它（反之清掉棋子后仍能循环到）。
> **每次按 W/S 都重新计算**才是正确语义。
>
> ⚠️ **`renderAllBoards()` 现在会调 `jobRenderSlots()`** ——
> 否则落下第一个 / 清掉最后一个落子时，左侧按钮不会立即出现/消失，
> 与 W/S 的可达性错位（面板看不见却能按 W/S 选中）。
>
> ⚠️ **切 tab 时清掉「扩展动作」的选中态**（`08-board-data.js` 的 `initTabs`）：
> 否则在普通关 arm 了「点击格子」再切到 boss 关，
> 它会因为 `isArmed` 而在 boss 关凭空常驻 / 被 W/S 循环到。
> 内置的喂豆/铲子不受影响。

### 验证

临时脚本断言过 16 条（已删除）：空盘不可达 / 有落子可达 / **boss 与普通关双向隔离** /
形态无关 / boss 不数收尾 / **清掉落子后立即退出循环表** / 已 arm 时留在表内。
`selfcheck.py` 与 `check_resource.py` 保持全绿，27 个 JS 文件 `node --check` 通过。

---

## 10.4 同格重复落子（已放开）
**现状：同一格可以放任意多个落子**（植物 / 喂豆 / 铲子 / 点击格子 / 未来扩展），
单次与循环形态都放开，不再去重、不设上限。

改的是 `21-jobset-levels.js` 的 `placePlantOnBoard`，删掉了三道限制：

```js
// 删掉的
if (cellArr.some(it => it.id === act.id && jobItemMode(it) === mode)) return false;
if (mode === 'loop' && _same >= 1) return false;
if (mode === 'once' && _same >= 12) return false;
```

> **这原本就是个 bug**：旧代码注释写着「同一格：同形态只允许一个；
> **单次允许重复**（但喂豆通常一格一个）」，但代码是无条件 `return false` ——
> 注释和实现矛盾，喂豆/铲子因此无法像植物那样叠放。
> 换句话说「植物能叠」是意外（走的是另一条 `_same >= 12` 分支），
> 「喂豆不能叠」才是那个写漏的拦截。

**唯一保留的限制**：植物槽必须先在槽位面板配了植物名才能落子
（否则 `jobFindPlant` 拿不到图，放上去也没意义）。

### 渲染侧的配套：9 个封顶 + 「+N」角标

CSS 只定义了 `job-p1`..`job-p9`（3×3 摆满）九个坐标，第 10 个起没有定位。
所以渲染时最多画 9 个，多出来的在**右下角显示红底「+N」**：

- 常量 `JOB_CELL_MAX_MARKS = 9` 在 `08-board-data.js` 顶部
- 角标类 `.cell .job-overflow`（`base.css`）
- 悬停提示「本格还有 N 个未显示（共 M 个）」

> ⚠️ **改 `JOB_CELL_MAX_MARKS` 必须同步改 CSS 的 `.job-pN` 定位规则**，
> 否则角标数和实际能摆的位置会对不上。

### 确认没有环节会合并重复

实测过（同格 3 次点击格子 + 3 株植物）：

```
jobPlacementsOf()  → 原样返回，不去重，按 seq 稳定排序
chain_dsl()        → click:...格子4_3 ×3 + swipe:...格子4_3 ×3，count=6
```

**没有**任何 `Set` / `dedup` 会吃掉重复（`10-export.js` 的 `deduplicateNodes`
只作用于旧的选项树节点，与棋盘无关）。

---

## 10.5 ★ boss 关独立阵容 + 神器占位 + 阵容相同跳过选卡（2026-10-03）

一张阵容表现在有**两套选卡阵容**：普通关（`lineup`）+ boss 关（`boss_lineup`），
外加**神器占位字段**（`artifact`，暂无图片资源、网页端暂无 UI，pipe 端用户自己写）。

### 网页端模型（20/24/27/28/29/32 + index.html）

- 表新增字段：`bossLineupMode`（`''`=沿用普通关 | `'plants'` | `'deck'`）、
  `bossDeckNo`、`bossSlots`（boss 槽位**三态覆盖层**：key 不存在 = 沿用普通关同槽；
  `null` = 已删除（boss 关不用这个槽）；字符串 = 覆盖）、
  `artifact` / `bossArtifact`（占位，null）。
- **语境助手**（`24-jobset-fields.js`）：`jobBossSlotState(t, i)` 三态判定 /
  `jobSlotNameCtx(t, i, bossCtx)`（blocked → ''）/ `jobSlotInherited` /
  `jobEffSlots(t, bossCtx)` / **`jobBossSlotsDiffer(t)`**（有任何删除或值不同的
  覆盖 = 不一致；覆盖成同名植物算一致）。
  凡是「显示/编辑槽位植物名」的地方一律走这里，**不要再直接读 `t.slots[i]`**
  （boss 语境下那是错的）。
- **「boss 关」阵容下拉是数据驱动的**（`21` 的 `jobRefreshBossLineupUI`，
  由 `jobRenderSlots` 在每次槽位增删后调用）：
  槽位一致 → 只显示「沿用普通关」（mode 锁定 `''`，悬停提示沿用）；
  不一致 → 只提供「单独选卡 / 切换编队」（没有沿用项），mode 自动落到 `plants`。
  例外：`mode='deck'` 本身算「不一致」（编队不需要槽位覆盖，否则会被静默抹掉）；
  编队退回沿用的路径 = 先切「单独选卡」。
- boss 棋盘 tab（'late'）下槽位栏编辑的是 `bossSlots` 覆盖层，三态 UI：
  沿用槽半透明（✕ = **删除沿用**，只清 boss 棋盘的该槽落点）；
  覆盖槽正常色（✕ = 取消覆盖回沿用）；
  已删除槽半透明 + 红色虚线框（↩ = 恢复沿用，点槽体 = 选植物变成覆盖）。
  `placePlantOnBoard` 按目标棋盘取有效植物名，boss 覆盖改动只同步 `boardLate`。
- 导出（`jobBuild`）：`lineup`/`boss_lineup` 都带 `artifact`；
  `boss_lineup` 永远是**有效值**（逐槽沿用后的完整 8 槽 / 编队号），
  `boss_squad` 是运行时读的权威字段；`bossSlots`/`bossLineupMode` 等编辑器
  状态字段一并导出（读回用）。导入（28）有反向推导：
  手写 JSON 只给 `boss_squad` → 反推 `bossLineupMode='deck'`。
- 局外选卡锁定集合（32 `jobOuterLockedPlants`）= 普通槽位 ∪ boss 有效槽位。

### ★ 骨架固定、只翻动作（2026-10-28 用户定稿）

**一条固定路线，永不拆节点、永不换识别：**

```
识别开始战斗(OCR) -> 清空卡牌(OCR) -> 选取植物 -> (选取神器?) -> 开始战斗
                                      └ 编队模式: 切换编队 -> 无尽_选择编队 ┘
```

运行时**只翻动作 + 只接一个 next**，其余全交给 pipe 静态值：

| 情形 | 清空卡牌 | 选取植物 / 选择编队 | next 接线 |
| --- | --- | --- | --- |
| 阵容变 | `action: Click` | `action: Custom` | 终点 `next → [开始战斗]` |
| 阵容不变 | `action: DoNothing`（只认不点） | `action: DoNothing`（不真选） | 同上 |
| 神器要换 | 按阵容（同上两行） | 按阵容（同上两行） | 终点 `next → [选取神器]` |

- **`recognition` 永不覆盖**：`清空卡牌` 的 OCR 就是「确实站在选卡界面」的闸口，
  认不到就超时 —— 不会瞎点。（旧版阵容不变时改成 `DirectHit`，等于把闸口拆了：
  任何画面都「识别成功」，然后带着 60s 超时去 OCR「开始战斗」，重开过渡态最易炸。）
- **神器唯一入口 = 选卡终点**（`选取植物.next` / `无尽_选择编队.next`）：
  神器不换 → `选取神器` 压根不在链上，节点保持 pipe 原样（OCR 认「神器」）；
  要换 → 终点接过去，装完靠 `关闭神器界面.next = [开始战斗]`（pipe 静态）开打
  —— 植物在进神器链**之前**就换完了，所以神器链终点固定回开始战斗。
- **补给确定/闸门/首关入口一律进骨架**，不再各自塞一条神器分支：
  `神器补给_确定.next` 永远 `[清空卡牌, 自己]`，`识别开始战斗.next` 永远
  `[清空卡牌]`，未变闸门平时直跳开始战斗、要换神器时换成 `_JUMP_SAME_ART`
  （多插一站 清空卡牌）。
- **为什么这样就「不冲突」**：字段分工 —— `next` 归 `_inject_artifact`
  （要不要接神器），`action` 归 `_inject_lineup`（要不要真做），两个函数各写
  各的字段，MAA 按字段合并，谁都不会把对方顶掉。

### agent 端（engine / runtime）

- `engine.Table`：`boss_plants` / `boss_squad` / `boss_artifact` / `artifact`；
  有效值访问器 `eff_plants(is_boss)` / `eff_squad(is_boss)` / `eff_artifact(is_boss)`；
  **`lineup_sig(is_boss)`** = `("deck", squad, artifact)` 或 `("plants", tuple(plants), artifact)`。
- **阵容相同 → 只认不做**：`_STATE["lineup_sig"]` 记录当前生效阵容。
  `_inject_lineup(context, table, is_boss)` 统一所有注入点
  （JobSetFight 首锁/换表、JobSetPlan 换阵）：
  签名相同 → `清空卡牌.action = DoNothing` + `选取植物.action = DoNothing`
  （不清卡、不选卡、不切编队），识别与 next 一概不动；
  不同 → 两个动作还原 `Click` / `Custom` + 正常注入。首次进关（签名 None）必真选。
- **⚠️ 快照原则（2026-10-24 定稿）**：「还原用快照」**只收 runtime 自己会改的
  字段**。MAA override 按字段合并，没写的字段永远保持 pipe 现值 ——
  expected/roi/template 故意不收，pipe 改了也不会被还原顶掉（实锤过：pipe 给
  「选取神器」加 OCR 单字兜底「神」「器」，全量快照恢复时把兜底顶掉）。
  2026-10-28 起进一步收紧：
  · `_CLEAR_CARDS_ORIG` = `{action, next}`（**recognition 不在里面**，永不写）；
  · `_ARTIFACT_PICK_ORIG` **整份删除**（选取神器彻底退出 runtime 管辖）；
  · 新增 `_CHOOSE_PLANTS_ACTION_ORIG`（action）/ `_CHOOSE_PLANTS_NEXT_ORIG`（next）
    / `_SQUAD_PICK_NEXT_ORIG`（next）—— 动作与 next 分家，各归各的注入函数；
  · `关闭神器界面.next`、`识别开始战斗.next` 变成 pipe 静态值，runtime 不再碰。
  selfcheck §13 断言：字段集恰好是上面这些 + 值与 pipe 逐项一致 + 选取神器无快照。
  （闸门 next 清单 `_JUMP_*_ORIG` / `_SUPPLY_CONFIRM_ORIG` 仍是全量照抄 ——
  next 本来就是整表替换、runtime 全权负责，pipe 改了必须同步，同样有断言。）
- **闸门阵容维度修正**（`lineup_gate_adjust`，纯函数）：表没变但形态阵容不同
  → 翻「变化」重选；表变了但阵容相同 → 翻「未变」跳过。训练模式不修正
  （每关必重选是用户设定）。boss 预判用计数器 `lv % 5 == 0`（与补给预告同口径）。
- **★ 训练模式双层豁免**（踩过的坑）：闸门修正挡训练只翻了 next 分支，
  但 `_inject_lineup` 的签名相同分支会把节点**本身**的动作翻成空动作
  —— 分支走对了、节点被废了。所以 `_inject_lineup` 里还有第二道：
  `_STATE["training"]` 为真时永不 neuter（`JobSetPlan` 每关写入该标记，
  Fight/Stage 的节点参数里没有「训练模式」键，只能走状态；
  `JobSetLoad` 重置/新开局时清空）。
- 预热（`_prewarm_for_level`）：首关是 5 的倍数时用 boss 阵容预热；
  预热**不写** `lineup_sig`（首关必须真选）。

### 验证

selfcheck §13 全覆盖（解析/签名/快照一致性/只认不做/神器终点接线/闸门修正/补给），
全部通过。

### 补给屏旁路 bug（2026-10-24 水皮实锤 → 2026-10-28 结构性消失）

**症状**：boss 关槽位覆盖的植物永远不进卡组（"不会去修改卡槽"），
换到哪个槽都一样 —— 与槽位无关。

**当时的机制**：boss 关开局前必弹补给屏；闸门「变化」的 next 里
`无尽局内_补给` 排第一，流程被补给接管；补给终点 `神器补给_确定`
的 pipe 原值 next = `[开始战斗]`，被无条件还原 → 选卡整段旁路。

**现在为什么不会再犯**：`神器补给_确定.next` 是**常量** `[清空卡牌, 自己]`，
不存在「按 lineup_changed 分流」的分支可漏；清不清卡/选不选植物由骨架的
`action` 决定 —— 图上「补给→开始战斗」的旁路路径已经不存在。
（以前靠 `check_supply_bypass.py` 枚举路径来证明；2026-12-06 用户决定删掉那个脚本，
改为"约束优先"——见下面的 2026-12-06 注。）

**回归**：selfcheck §13「补给」2 条断言（`_SUPPLY_CONFIRM_ORIG` 与 pipe 常量一致）。

**教训**：决策层（闸门/注入/sig）全对不代表流程对 —— pipe 里任何
**终点节点的静态 next**（补给确定、神器界面关闭）都是选卡入口的同层节点。
后来干脆把所有分支收成一条骨架（只翻动作），这类「漏还原」问题从根上没了。

> ★ **2026-12-06 用户确认（重要前提）**：**「补给屏之后必定是 boss 关」** ——
>   补给只在 boss 关前弹。所以这条旁路一旦复发，**受伤的永远只有 boss 关的卡组**
>   （普通关根本走不到补给屏）。
>   **同一天用户定：删掉 `check_supply_bypass.py`，不靠检查器兜底** ——
>   理由是「这些更需要约束，而不是找补」。约束就是上面两条：
>   **骨架固定（只翻 action）+ `神器补给_确定.next` 常量**。
>   要动补给/终点 next 时，照这两条核对即可（别再指望脚本报警）。

### ⚠️ 计数器落后 1 格（2026-10-29 追查中；一次错误修复已回退）

**现象**：某一局 bot 说自己在 107 关，游戏里实际是 108 关；真 boss 关（104）被按
105 处理并出现「已自动偏移」。

**已确认**：
- 主界面「第 X 关」**就是本关要打的关卡**（2026-10-29 实跑：识别到「第111关」
  时游戏里确实是 111 关）。❌ 曾经据此加过 `+1` 偏移（以为显示的是「已通过」
  那一关），实跑立刻多算 1 关，**已回退**，别再给计数器加偏移。
- `snap_boss()` 的静默对齐是「掩盖现场」的元凶：±2 偏差内它直接把计数器改掉、
  只写一行「已自动偏移」，于是「104 关被当成 boss 关」看不出根因。
  **已改**：偏差对齐时额外打一行 `⚠️ 计数器与 boss 关不符（偏差 +1）…`，
  `selfcheck` 有断言盯着（不许再静默）。

**待查（下次复现看这两行）**：
1. `📟 自动计数：识别到「第X关」` —— 用户观测「第一关不报数，第二关才报，且报的是
   上一关的号」＝ **自动计数的触发时机/取帧偏晚**，不是换算口径。
2. `过关计数：A -> B` 之间有没有缺一次（换了阵容重开 / 收尾重开 / 手动重开任务
   都可能是漏 tick 的点）。

**2026-10-29 21:58 那次日志（起始关卡=110）**：计数器全程正确 —— 预热按
`110 % 5 == 0` 判 boss、头像命中 `boss关，当前关卡数：110`、`过关计数：110 -> 111`
都对得上，**没有偏移行**。所以「落后 1 格」在那一局没有复现。
同一份日志暴露了另一件事：**`📟 自动计数` 一次都没出现**（节点没被触发，OCR 没认到
「第」），计数器全程等于 option「起始关卡」，而日志一个字都不提 —— 已于 2026-10-29 补：
`JobSetAutoCount` 成功时置 `_STATE["autocount_seen"]`，`JobSetPlan` 发现没置位就
**只提醒一次** `⚠️ 本次任务「自动计数」没跑成…关卡号完全来自 option「起始关卡」= N`。

### ⚠️ 覆盖 action 把自定义动作名冲掉 → `Action is null` → 整局 Task.Failed（2026-10-29 实锤）

**症状**：跑到某关选卡时任务直接失败，agent 侧只看到 `Tasker.Task.Failed`（很像"莫名其妙"）。

**MAA 侧证据**（`agent/debug/maafw.log` / `assets/debug/maafw.log`）：
```
22:24:18 Node.Action.Starting   无尽挑战_选取植物
22:24:18 [WRN] custom action target rect is empty ... [param.name=]
22:24:18 [ERR] Action is null [node_name=无尽挑战_选取植物] [param.name=]
22:24:18 Node.Action.Failed → 22:24:19 Tasker.Task.Failed
```
即：节点 `action` 还是 `Custom`，但**自定义动作名是空的**，MAA 找不到动作 → 动作失败 → 整局挂。

**根因**：骨架里「阵容不变 -> 只认不做」要翻动作，旧写法只覆盖 `action`
（`{"action": "DoNothing"}` / `{"action": "Custom"}`）——一旦 MaaFW 把这次覆盖
当成**整套动作**重建，`custom_action` 就丢成空串，留下「action=Custom + 空动作名」的半截状态。

**修复**：覆盖动作时**永远把 `custom_action` 一起写全**
（`_CHOOSE_PLANTS_ACTION_ORIG = {"action": "Custom", "custom_action": "SelectPlants"}`，
关动作时写 `{"action": "DoNothing", "custom_action": "SelectPlants"}`）。
selfcheck 加 2 条断言：快照必须带 custom_action、关动作时也必须带。
**规矩**：以后凡是要 override 一个 Custom 节点的 `action`，必须同时写 `custom_action`；
只覆盖 `custom_action_param` 才是安全的（「无尽_选择编队」就是这种，不动动作）。

### ⚠️ boss 关误用普通关卡组（2026-10-29 用户日志实锤，已修）

**症状**：第一次进 boss 关（计数 5/50/105…）走普通关路线：卡组还是上一关的普通关植物，
到了局内才靠头像认出「这是 boss 关」，然后才回头换卡。

**日志证据（两条独立 bug，同一个现象）**：

1. 局外闸门判成「未变」——日志里 `📋 当前关卡: 50 本关: boss关`、`⚔️ 第 50 关是 boss 关`
   后面**没有** `★ 阵容维度修正` 那一行。
   原因：任务刚起手时 `lineup_sig` 恒为 `None`，`lineup_gate_adjust` 的
   「签名未知 -> 保守不修正」这条规则对 boss 关是**反的**。
2. 局内阶段确认注入了普通关——日志里 `boss关，当前关卡数：105` 紧跟
   `已注入选卡植物（普通关）：[…杜英投手, 复活萝卜]`。
   原因：`JobSetStage` 调 `JobSetStage._apply_table(context, js, table)` **没传 `is_boss`**，
   里面回退读 `_STATE["is_boss"]`，而那个 state 只有 `JobSetFight` 写 ——
   阶段确认先跑（或那关 Fight 走普通关变体）时读到 False，boss 关被按普通关注入+锁定。

**修复**：
- `lineup_gate_adjust` 加两条规则：`cur_sig is None` + 本关 boss -> **一律重选**；
  新增 `cur_is_boss`（当前生效卡组的形态，`_STATE["lineup_is_boss"]`）与本关形态
  不同 -> **一律重选**。`_inject_lineup` 两个分支都记形态，
  `JobSetLoad` 重置 / `关卡回落` 时清空。
- `JobSetStage` 的两处 `_apply_table` 改成显式传 `is_boss`；
  `_apply_table` 回退读 state 时打警告（这坑不许再静默）。

**验证**：selfcheck §13 新增 4 条闸门断言 + 形态记录断言；用真实作业集
`assets/resource/jobs/pvz_20261029_003417.json` 跑状态机：起始关卡=103 时
第 105 关现在是 `★ 阵容维度修正：本关形态与当前生效卡组不同（boss 关配置）-> 重新选卡`
+ `清空卡牌 Click` + boss 卡组；`JobSetStage(是boss关=True)` 直接注入 boss 卡组。

**教训**：「签名未知」在普通关是安全方向（沿用），在 boss 关是**危险方向**
（拿错卡组打 boss）；凡是「保守」分支都要问一句：对另一种形态也保守吗？

## 10.6 相机神器（特殊类第二种，2026-10-25）

相机神器与葫芦同为 `special` 类，子模式走 `artBody` 通道（与葫芦体型共用
全部链路：编辑器体型子图标 / 段快照 / 导出 / dsl 编译）：

- **子模式**：`capture`（拍照）/ `print`（打印）。
  拍照 = 点神器位置 → 点「神器_初始化_相机复制」[707,570]；
  打印 = 点神器位置 → 点「神器_初始化_相机粘贴」[794,570] → sleep0.5 → 再点粘贴。
  （dsl.py `artifact` special 分支按 artBody 分流；连击展开重复，与葫芦同款。）
- **资源**：识别模板 `god_vessel/artifact_camera/{capture,print}.png`
  （在 bodytype/ 下 —— `/artifacts` 扫它得出 bodytypes 列表）；
  编辑器图标 `static/artifact/artifact_camera/bodytype/{capture,print}.webp`；
  主图 `god_vessel/artifact_camera/artifact_camera{,_1}.png`。
- **artifacts.json**：相机 type = `special`（编辑器按 bodytypes 自动出
  「拍照/打印」子按钮；中文名映射在 35 的 `ART_BODY_CN` 与 24 的摘要里）。
- **坐标**：`神器_初始化_相机复制/粘贴` 与 pipe 初始化节点都是现成的。
- selfcheck §8k 有编译断言（拍照/打印/连击展开/葫芦回归）。

**加下一种特殊类神器的流程**：拆包按钮图 → god_vessel/<en>/bodytype/<key>.png
+ static/artifact/<en>/bodytype/<key>.webp → artifacts.json type=special →
35/24 加中文名 → dsl.py special 分支加点击序列 → selfcheck 断言。

## 10.7 ★★ 撤销重构 + boss 关 / 普通关植物彻底分离（2026-10-30，用户实报）

> 用户原话：「落子撤销后重新落子，顺序链结构会不一致」「boss 关植物和普通关分离不彻底：
> boss 关选取了植物 a 落子后，普通关换植物 b，那 boss 关也不会把植物 a 变成植物 b」

### A. 撤销不可靠（两个独立根因）

| # | 根因 | 现象 |
| --- | --- | --- |
| 1 | 撤销快照**只存 boardEarly/boardLate 两块棋盘数组**，而链条顺序活在表的 `slotOrder/loopOrder/endOrder/boss*Order` 上 | 拖 chip 后 Ctrl+Z：撤掉的是**上一次落子**，链顺序没回退 → 链段里的 `picked` 下标按落点位置算，落点少一个就整体滑位 → **同一条链被拆成两段、顺序乱掉** |
| 2 | 快照**不认上下文**（不存表号/作业集），`jobLoadTable()` 换掉全局棋盘却不做任何处理 | 切表/换作业集后 Ctrl+Z → **上一张表的棋盘被灌进当前表** |

**现在的模型**（`04-cards.js` 顶部已写清楚，改代码前必读）：

- 快照 = `{ ctx, boardEarly, boardLate, t }`；`t` 是当前表除「身份字段」外的全部内容
  （`JOB_UNDO_TABLE_IDENTITY`：表名/覆盖关系/色块/头像 —— 它们归布局配置弹窗自己的 Ctrl+Z）。
- 跨表批量替换、删除植物由 `jobUndoBatch` 合并成一步。快照的 `changes` 额外记录其他目标表中实际变化的字段，普通落子仍只拍当前表。
- 布局里的改色、头像、名称、关卡覆盖只保存 `jobTableIdentity` 对应的字段，撤回时保留当前棋盘。表的增删、调序需要完整快照。若跨表批次关联的字段已被另外修改，撤销和重做会中止并重建基线。
- **栈顶 == 当前状态**（记录即所见）：`jobUndoRecord()` 内容不变就自动去重；
  撤销 = 回退到「上一份快照」，重做 = 反向。
- 快照带 `ctx = 作业集 code + 表序号`，**上下文一变就清栈**（`jobUndoReset()`：
  `jobLoadTable` / `jobApplyLoaded` / `jobResetEditor` 三处）；撤销时若上下文对不上
  直接拒绝并提示，绝不撤错表。
- **统一记录点 = `jobSaveLocal()`**（29-jobset-init.js 顶部）。全仓所有改数据的入口
  都会调它，所以落子 / 拖链条 / 切形态 / 改等待 / 补给 / 收尾参数一次全覆盖。
  老的 `saveBoardState()` 保留成 `jobUndoRecord()` 的同义别名（老调用点不用改）。
- 还原走 `jobUndoApply()`：棋盘 + 表字段**一起**换，然后统一重绘
  （`renderAllBoards / jobRenderTabs / jobFillForm / jobRenderSlots /
  jobRenderSeqChains / updatePreview`），最后 `jobSaveLocal()` 保证
  **视图 == 引擎导出 == 本地缓存**。
- 还原时清 `_jobLastSteps`（uid 配对缓存）、`jobSeqSel`（勾选）、`jobLastDrop`，
  否则勾选/uid 会指向旧对象。
- `08-board-data.js` 里旧的两处 `undoStack.pop()`（"操作失败就撤销刚记的那笔"）
  改成 `jobUndoDiscard()` —— 新模型是「记录当前状态 + 去重」，
  直接 pop 会误删一笔合法历史。

### B. Ctrl+Z 跨面板串扰（同族）

`04-cards.js` 的 document 级 keydown 以前只挡 `INPUT/TEXTAREA`，
所以在「🧩 布局配置」里按 Ctrl+Z 会**同时**撤销布局和主棋盘。

修法：把「打字中 / 有没有弹层开着」抽成**唯一判据**
`jobHotkeyBlocked(e)` + `JOB_MODAL_SELECTORS`（都在 `27-jobset-board.js`），
`jobInstallSlotHotkeys` 与 `04-cards.js` 的快捷键共用它；弹窗开着时
Ctrl+Z/Y 和 W/S/A/D 一律让开，弹窗自己的撤销（`34` 的 `jobLayoutUndo`）照常工作。

> ⚠️ **新增弹窗必须往 `JOB_MODAL_SELECTORS` 加一行**（根元素 id + 打开时挂的
> class），否则那个弹窗里按 W/S/Q/E/Ctrl+Z 会漏到主界面。

### C. boss 关 / 普通关植物分离（三处）

模型没变（`bossSlots` 三态：不存在=沿用 / `null`=已删除 / 名字=覆盖），
**变的是"什么时候从沿用变成覆盖"**：

1. **boss 棋盘落子 = 立即固化为显式覆盖**（`21-jobset-levels.js` 的 `placePlantOnBoard`）。
   在 boss 棋盘上放植物 a 的那一刻，若该槽还是「沿用」，就写
   `t.bossSlots[slot] = a`（值相同、语义变成"独立"），并给一行状态提示。
   之后普通关怎么改都不影响 boss。
2. **改普通关槽位植物只同步普通关棋盘**（`jobSyncNormalSlotPlant`）。
   旧 `jobSyncSlotPlantEverywhere` 把 boardEarly / boardLate **两块都改**，
   这正是"普通关换 b，boss 关的 a 跟着变 b"的直接原因。
   现在 boardLate 不动；若该槽仍「沿用」且 boss 棋盘上有落点，就地固化成覆盖
   （`jobBossBoardPlantName()` 取那株植物）。
3. **清空普通关槽位只清普通关棋盘**（`jobClearNormalSlot`）。
   旧 `jobPurgeSlotFromBoard` 两块都清。现在 boss 侧同理先固化再保留。

配套语义：一旦 boss 与普通关真的不一致，`jobBossSlotsDiffer()` 自然为真 →
「boss 关阵容」下拉自动变成「单独选卡」（原逻辑，未改）。
如果 boss 落的是**同一株**植物，覆盖值相同 → 仍算一致 → 继续「沿用普通关」，
不会平白给用户多出一套阵容配置。

> boss 关的植物选择器本来就是全植物列表（普通关在用的植物当然也在候选里），
> 这一点没动；改的只是"选中之后会不会被普通关带着走"。

### D. 复制阵容支持「勾选复制哪一侧」（2026-10-30，用户要求）

> 用户原话：「复制阵容会直接复制一整个表，可以选择只复制 boss，或者只复制普通关」
> 后续：「选择表后再选择复制 boss 关 / 普通关，或者都复制，你改成多选框好了」

`#tableCopyModal` 现在是**两步**（用户要求「点击那个表后再选择复制哪个阵容」）：

1. **第 1 步：选表** —— 每张来源表一行卡片，点一下选中（`_jobCopyTarget = i`）。
   卡片上已经写着两侧各会搬什么（`jobCopySideSummary`），但**还没有复选框**。
2. **第 2 步：选复制哪一侧** —— 两个复选框 `☑ 普通关` `☑ boss 关`（可只勾一个、可都勾），
   下面是「取消 / 📋 复制到当前表」，左上角「↩ 重选表」退回第 1 步。
   勾选状态**按来源表序号分别记**（`_jobCopySidesByTable` + `jobCopySidesOf(i)`），默认两个都勾。
   Esc 在第二步先退回选表，再按一次才关弹窗。

两个都勾 = 整表（走老的全量拷贝分支）；只勾一个 = 只搬那一侧；
两个都不勾 = 直接拒绝并提示，一个字段都不改。
- 老的那行「整表 / 只普通关 / 只 boss 关」胶囊按钮已删除（`jobBuildCopyScopeRow` /
  `jobCopyScope` 都没了）。`jobCopyTableFrom(srcIdx, sides)` 现在接受
  `{normal,boss}` 对象，同时**保留** `'normal' | 'boss' | 'all'` 字符串写法（回归测试在用）。
- 卡片比原来的列表宽，`#tableCopyModal .jp-panel` 在 `base.css` 里单独放宽到 460px。

字段切分（`JOB_COPY_NORMAL_FIELDS` / `JOB_COPY_BOSS_FIELDS`，对着 `jobNewTable` 逐个归类）：

| 范围 | 拷什么 |
| --- | --- |
| 只普通关 | `lineupMode/deckNo/slots/artifact`、三条链（`slotOrder/loopOrder/endOrder`）、`slotModes/waitAfter`、收尾参数（`end*`）、`boardEarly`、`waveEnabled/loopPlant/oncePlant` |
| 只 boss 关 | `bossLineupMode/bossDeckNo/bossSlots/bossArtifact`、`bossSlotOrder/bossLoopOrder/bossSlotModes/bossWaitAfter`、`boardLate`、`supplyPicks`（补给是 boss 专属） |
| 整表 | 老行为：内容全拷，表的身份字段（表名/覆盖/levels/色块/头像）不拷 |

**两个必须的固化步骤**（不做就会出现"孤儿植物"，写在这里防回退）：

1. **只拷普通关**：拷之前先 `jobFreezeBossInheritedSlots(cur)` —— 目标表 boss 侧
   "还在沿用、但棋盘上已有落点"的槽就地固化成显式覆盖。否则 boss 关的植物会跟着
   新槽位一起变（就是 §10.7-C 那个"分离不彻底"的翻版，只是入口换了）。
2. **只拷 boss 关**：拷完用 `jobFreezeBossInheritedSlots(cur, cur.boardLate)` ——
   来源表 boss 侧可能整片是"沿用"（`bossSlots` 里没键），拷过来后若保持沿用，
   这些落点会被**目标表的普通关槽位**解释 → 植物名对不上。必须用来源 boss 棋盘上
   的植物固化成覆盖。

> 复制后统一走 `jobAfterCopyRender()`（重绘 + 刷新 boss 阵容下拉 + 存本地缓存 + 状态提示）；
> 状态提示里会带「已固化 N 个」。
> 现在有撤销兜底（§10.7-A），复制错了可以直接 Ctrl+Z。

### E. 指定表替换 / 删除植物 + 槽位连续化（2026-10-30，`42-jobset-batch.js`）

> 用户原话：「槽8有植物的时候不能把槽7的植物去掉，期望应该是7植物去掉后
> 槽8植物变成槽7植物」「boss关的槽位配置还是有槽6到槽9中间会有空着的情况」
> 「点击编辑替换这个植物的时候，右边有一个替换指定表，然后点击后跳出包含有
> 这个植物的表（boss和普通关分离），点击后可以进行替换」
> 「点击删除也是同理，会跳出删除所有表的这个植物还是删除这个表普通关的植物」

> ⚠️ **没有独立按钮**：先做过一版"🔄 批量替换"按钮 + 独立弹窗，用户要求撤掉
> —— 功能要长在**原本就在用的交互**上：替换挂在植物选择器右侧，删除挂在槽位 ✕ 上。

**① 「替换指定表」= 植物选择器的右栏（`#plantReplacePanel`）**

- 点槽位胶囊的 ✎ 打开选择器，**右栏**列出"这个槽现在用的植物 A"在**所有表**里的分布。
- **版式（2026-10-31 用户定稿）**：**一张表 = 一个大块，里面「普通关 / boss 关」两个小块左右并排**
  （早期是"每处一行"的竖向列表，用户明确要求改成左右，理由「方便点击」）。
  每个小块两行：`☑/☐ + 关别` / `槽 1/3 · 5 株`；右上角 8px 小字标 `编辑`（正在编辑）/ `也在用`（boss 追问候选）。
  面板 `#plantReplacePanel` 宽度相应从 236px 放宽到 **256px**（`index.html`）。
  - **boss 小块有没有这株决定能不能勾**（用户要求）：boss 侧只认**显式覆盖**
    （`jobReplaceSideInfo` / `jobSideUsesPlant(t,'boss',A)`），没有就 `opacity:.45` **灰掉且不挂点击事件**，
    副标题写「没用·沿用」；有才可勾。纯沿用的不用勾：改普通关它自己会跟着变。
  - **「正在编辑」那一处默认打勾**（用户要求）：打开选择器 `jobResetReplaceSel()` 就种上这个勾
    （执行完 `jobApplyReplaceNow` 也会回到这个默认态）。它是 A 的来源，永远**可以**取消勾选。
- 交互（2026-10-31 起**多选**）：**勾若干处 → 再点左边的植物 = 把这些地方的 A 一起换成它**
  （勾几处就换几处，不用一张表来一遍）。点小块只 toggle 勾选（`jobToggleReplaceTarget`）。
  - 状态：`_jobReplaceSel = { '表序号|normal'|'表序号|boss': true }`（对象而非数组，toggle 是 O(1) 且天然去重）。
    底部按钮 `✕ 只保留正在编辑这一处 / ✕ 全部取消勾选` = `jobCancelReplaceArm()`（一键清空）。
  - **勾选集合跟着数据走**：`jobRenderReplacePanel` 每次渲染都拿 `jobReplaceCards(A)` 做一次交集，
    换完/删掉/切槽位之后已经不含 A 的地方自动退出勾选（不会留下指向空处的幽灵目标）；
    「正在编辑」那一个键永远保留。
  - 老的单选入口 `jobArmReplaceTarget(table, side)` 保留（只选一处），内部/回归在用。
- ★ **谁改当前槽**：只勾「正在编辑」这一处时 `jobTryApplyReplaceFlow` **直接返回 false**，
  点植物照老样子走 `jobConfirmPick`（去重 / 卡条连排 / 落子态 / 关选择器 / boss 固化全在它里面）。
  一旦还勾了别的表，就先 `jobTryPickCurrentSlot(dst)`（内部再调 `jobConfirmPick`，同样的老流程）
  再批量替换其它表 —— **两边都不丢语义**。换句话说：勾着它就是"连当前槽一起换"。
- ★ **boss 关追问**（用户要求「如果 boss 关有就询问 boss 关需不需要替换」）：
  会被改动的普通关（**含「正在编辑」那一处**）里，同一张表的 boss 关**也在用 A**（显式覆盖）
  且没被勾时，**不立刻执行**，而是把这次操作挂进 `_jobReplacePending`
  （`{src, dst, targets, bossExtra, blocked, pickCurrent}`），面板顶部弹一块黄色追问：
  `✅ 一起替换（含 boss 关 N 处）` / `➡️ boss 关不动（只换普通关）` / `✕ 取消`。
  - 追问阶段**一个字段都不改**（回归断言盯着），点按钮才落 `jobApplyReplaceNow`。
  - **只有显式覆盖才算"boss 关自己用了它"**：纯沿用的不用问 —— 换普通关它自动跟着变（问了反而是噪音）。
  - **反方向不问**（勾 boss 关不动普通关）：用户只要求 boss 侧这一句。
  - 追问期间点植物 = 重新算一遍（先清 pending）；点任意小块 toggle 也会清 pending。
- 执行 `jobApplyReplaceNow(src, dst, list, blocked, pickedCurrent)` → 逐处 `jobReplacePlantInTable(t, side, src, dst)`：
  改该侧槽位 + 同步该侧棋盘落点（非当前表用它自己的 `t.boardEarly/t.boardLate`，见 `jobSideBoardOf`）；
  汇总成一条状态提示（列出换了哪几处、共几个槽），然后统一走 `jobAfterPlantChange`（重绘 + 存本地 + Ctrl+Z 可撤销）。
  - ★ 普通关分支会先 `jobFreezeBossInheritedSlots(t, 该表 boss 棋盘)`：普通关槽位一变，
    纯沿用的 boss 槽会跟着变（§10.7-C 同族），必须先把"沿用 + 已有落点"的槽固化成覆盖。
- **同一植物不能占两个槽**：`jobSideUsesPlant` 命中的**那一处**跳过（进 `blocked`），其余照换，
  状态提示里写明「跳过 X（已经在用 Y）」—— 早期是整次拒绝，多选下那样会让人以为全没生效。
- 数据源：`jobReplaceCards(name)` → `[{table, normal:{uses,slots,placements}, boss:{...}}]`；
  某类落点计数 `jobCountPlantOnBoard`。（老的 `jobListPlantLocations` 还在，删除弹窗在用。）

**② 「删除这个植物」= 槽位胶囊 ✕ 的二选一（`#plantDeleteModal`）**

- 弹窗里固定两项：
  1. **只删这张表的这一株（当前关别）** → `jobDeleteSlotHere(ctx)`：
     清槽位 + 清**该侧**落点 + 压实（普通关清完还会给 boss 侧做一次查漏压实）。
  2. **删掉所有表里的这一株** → `jobDeletePlantEverywhere(name)`：
     所有表的普通关槽位 + boss 覆盖槽全清，两侧棋盘按**植物名**清落点
     （`jobPurgePlantOnBoard`，能顺带清历史孤儿），各表各自压实。
- 弹窗顶部会列出"这株植物在全部表里的分布"，让用户看清影响面。
- boss 胶囊的三种状态里，只有**覆盖槽**的 ✕ 走这个弹窗（"删除沿用 / 恢复沿用"
  是槽位配置操作，不是删植物，保持原样）。

> 🚨 **弹窗必须有 CSS**：本项目的弹窗样式是**按 id 逐条写的**
> （`#jobPickModal, #tableCopyModal { ... }` 那一大段），新建弹窗只加 HTML
> 不会自动套上遮罩/面板 —— 表现是"点了没反应"（内容其实渲染在页面最底部）。
> 新增弹窗时**必须把 id 追加到 `base.css` 那组选择器**里，
> 并加进 `27-jobset-board.js` 的 `JOB_MODAL_SELECTORS`（键盘闸口）。
> `#batchReplaceModal` 就是这么漏过一次的（2026-10-30 实锤，现已撤掉）。

**③ 槽位连续化 `jobCompactSlots(t, isBoss, boardArg)`（本文件最重要的函数）**

把"占用中的槽"按原顺序压到 1..n，中间的空槽 / boss 已删除槽被顶掉。
**槽号被五处数据引用，必须一起搬，漏一处就是孤儿数据**：

| 处 | 普通关 | boss 关 |
| --- | --- | --- |
| 槽位 | `t.slots` | `t.bossSlots`（压实后**一律写成显式覆盖**） |
| 棋盘 | `boardEarly` 里 `it.id='cardN'` | `boardLate` 同理 |
| 三条链 | `slotOrder/loopOrder/endOrder` 的 `seg.key` | `bossSlotOrder/bossLoopOrder` |
| 形态 | `slotModes` 的键 `cardN` | `bossSlotModes` |
| 动作后等待 | `waitAfter` 的键 `once\|cardN\|r,c\|seq` | `bossWaitAfter` |

> 链条段里的 `picked/from,to/order` 是**该槽内部**的落点下标 —— 整槽一起搬，
> 所以这些下标不用改。被删除槽的段整段丢弃。
> 压实后清 `jobArmedSlot / jobSeqSel / _jobLastSteps`（都指向旧槽号）。

**④ 四处调用点**

1. 普通关槽位 ✕ → 弹「只删本表 / 删所有表」（见 ②）→ 选"只删本表"时走
   `清空 → jobClearNormalSlot → 压实`，也就是**槽8 的植物会顶到槽7**（用户要求的行为）。
   之后顺手给 boss 侧做一次查漏压实（纯沿用时恒等，只有历史空洞会被清理）。
2. boss 槽位 ✕ 的"覆盖"分支改为弹同一个删除弹窗；"删除沿用 / 恢复沿用"两个分支
   仍各自补了 `jobCompactSlots(t,true)`。
3. 删除所有表里的这株（`jobDeletePlantEverywhere`）。
4. **载入即压实（用户明确要求：不留"压实"按钮）** —— `jobCompactAllTables()`：
   - `28-jobset-io.js` 的 `jobApplyLoaded`（服务端载入作业集）在 `jobLoadTable(0,true)`
     **之前**调一次；
   - `29-jobset-init.js` 的 `jobInit`（刷新恢复本地缓存）在 `jobLoadTable` **之前**调一次。
   - 它压**所有表**，并显式传各表自己的 `t.boardEarly / t.boardLate`
     （此刻全局棋盘只是当前表的拷贝，所以 `jobCompactSlots` 才有 `boardArg` 这个参数）。
   - 旧数据里"中间空槽"因此再也不会进到界面上。

> ⚠️ **boss 覆盖层的坑**：boss 槽位"没写键 = 沿用普通关同槽"。所以压实后
> **尾部多出来的槽必须显式置 `null`（已删除）**，否则第 n+1 号槽会重新沿用普通关
> 那一槽的植物 —— 等于删掉的槽自己长回来。这就是"boss 槽位中间空着/乱长"的根因之一。
>
> ⚠️ **普通关清槽会牵动 boss**：`jobClearNormalSlot` 会把 boss 侧**所有**
> "沿用 + 有落点"的槽一次性固化（不只是被清的那一槽）。因为普通关压实时槽号会变，
> 只固化一槽会让其它沿用槽指到别的植物上 → boss 关静默丢株。

### F. 回归测试（新增，别再删）

```powershell
node game_assist_tools\endless_setup\tests\repro_undo_boss.js     # 撤销/链条 + boss 分离
node game_assist_tools\endless_setup\tests\repro_copy_scope.js    # 复制阵容的三种范围
node game_assist_tools\endless_setup\tests\repro_slot_compact.js  # 槽位压实 + 替换指定表（多选/boss 追问/面板结构） + 删除这株
```

另外三套回归（`tests/fuzz_drag.js`、`tests/repro_shuipi.js`、`tests/repro_cell_queue.js`）必须一起保持全绿。

### G. 已和用户对齐、但**尚未开工**的优化（下一轮挑着做）

> 2026-10-30 审计结论，按「风险 / 价值」排的，用户已认可这个顺序。
> ⚠️ 动手前先问一句用户现在要做哪个，别自己全做。

| 级别 | 事项 | 关键位置 | 状态 | 说明 |
| --- | --- | --- | --- | --- |
| ~~P0~~ **已做** | ~~**链条段身份从"位置下标"改成"稳定 id"**~~ | `24` 的 `jobSegPlacements`、`27a` 的 `jobStepsToSegs/jobSegsToSteps` | ✅ **全部收官**：步骤带 `sid` + 段里写 `sids`（§10.20 第一/二步）＋ 清 `waitAfter` 悬空键（第三步）＋ `jobPinSteps` 身份换成 sid（§4.6）。`fuzz_drag 500×150` 0 首错 | — |
| P1 | **触摸端可用**（安卓 Web 已适配，但拖拽全废） | 链条块 / 补给卡 / 布局涂抹走 HTML5 `draggable`；全仓零 pointer 事件 | **轻量版 ✅ 已做**（§10.12 的 `↑/↓`、`←/→`，已覆盖链条与补给卡）；**彻底版未做** | 彻底版 = 改 Pointer Events（约 300 行，要跑长 fuzz）。属于单独一轮 |
| ~~P2~~ **已做** | ~~**未保存改动防护**~~ | ~~全仓无 dirty 标记、无 `beforeunload`~~ | ✅ `45-jobset-dirty.js`（§10.16） | 脏标记 / `beforeunload` / 三入口确认 / 顶部胶囊 |
| ~~P3~~ **已做** | ~~**拆分 `27-jobset-board.js`**~~（2026-11-02 已拆成 27a~27f，见 §1） | 链条 / 落子 / 快捷键 / 自动滚动 / 植物选择器 | ✅ | 纯搬移，只减未来 bug |
| P4 | boss 关交互小优化 | `27d` 的槽位胶囊 | **不做**（2026-11-02 用户明确说「那不需要加 🔒」） | 原设想：给「已独立化的 boss 槽」加 🔒 角标让「落子即固化」看得见；用户评估后认为不需要 |

---

## 10.8 ★★ 格内落子顺序方块窗 + 右键/ Ctrl 键语义（2026-10-31，`43-jobset-cell-queue.js`）

> 用户原话：
> 「ctrl+左键点击 x 可以直接去除整个多个植物挤占的槽位」
> 「直接右键点击这个多个格子覆盖的落子位置时，显示的是方块格式的样子，
> （长得和棋盘差不多，角标保留，按照放置顺序排序，不同链不影响，
>  可以拖拽修改这个格子的放置顺序，最左上角就是最先放）
>  **右键去除整个格子则是 ctrl+右键**」
> 追问后补充：「不同链条做区分，支持跨植物修改，右键点击清空的特性保留」；
> Ctrl+左键那条是**左侧槽位胶囊的 ✕**（不是棋盘格子）。

### A. 三个新手势（都在现有交互上长出来，没有新增独立按钮）

| 手势 | 位置 | 行为 |
| --- | --- | --- |
| **右键**（格内 ≥2 个落子） | 棋盘格子 | 打开「格内落子顺序」方块窗（`#cellQueueModal`） |
| **右键**（格内 1 个落子） | 棋盘格子 | 直接清空这一格（老行为保留；内部改走安全删除） |
| **Ctrl+右键** | 棋盘格子 | **直接清空整格**（不弹窗） |
| **Ctrl+左键** | 左侧槽位胶囊 ✕ | 不问「只删本表 / 删所有表」，**直接删掉本表这一槽**（= 弹窗第一项） |

- 棋盘右键分支在 `08-board-data.js` 的 `contextmenu` 里，改完的判定顺序：
  `Ctrl → 清空` / `多落点 → 方块窗` / `其余 → 直接清空`。
- 槽位 ✕ 的 Ctrl 分支在 `27-jobset-board.js`（普通关一处 + boss 覆盖一处），
  走 `jobDeleteSlotHere({name, side, slot})` + `jobAfterPlantChange()`（42），
  语义与删除弹窗里的「只删这张表的这一株」完全一致。

### B. 方块窗长什么样（`43-jobset-cell-queue.js` 渲染）

```
┌ 格内落子顺序   第 (3, 4) 格 · 共 5 项                     ✕ ┐
│ ［单次］2 项                                        ← 左上最先 │
│  ┌──────┐ ┌──────┐                                          │
│  │🫘 ①✕ │ │🌱 ③✕ │   ← 拖拽换顺序；右上角 ✕ 只删这一个        │
│  └──────┘ └──────┘                                          │
│ ［循环］1 项                                                 │
│  ┌──────┐                                                   │
│  │🌱 ④✕ │                                                   │
│  └──────┘                                                   │
│ [☑ 多选删除] [🗑 清空整格]              拖动方块调整顺序…    │
└──────────────────────────────────────────────────────────────┘
```

- **按链条顺序排**（不是按棋盘格子数组的"放置先后"）：排序键 = `jobBuildGlobalSeq`
  的全局序号，跟棋盘上的 `#N` 角标**同源**，所以两边永远一致；拖完一起重编号。
- **不同链做区分**：单次 / 循环 / 收尾分组（boss 关只有前两组），
  **拖拽只允许同组内**（跨形态是两条独立的链，先后没有可比性）。
- 方块样式复用棋盘那套味道：品质底图 `card_bg/rare_N.webp` + 立绘/动作图标 + 角标，
  动作图标走 `15-board-actions.js` 注册表（`jobBoardActionImg`），新动作自动支持。

### C. 拖拽到底改了什么（★ 最容易搞错的一点）

**执行顺序不存在棋盘格子的数组顺序里**，而在**链条的步骤列表**里
（`jobResolveSteps`：一株一步，`{kind:'plant', key, gidx}`）。
所以重排 = 把「本格那几个落点对应的步骤」在步骤列表里换位，再 `jobStoreSteps` 压回段格式：

```js
// jobCellQueueReorder(which, orderedItems)
positions = 本格这些步骤在 steps 里的下标（升序，**位置集合不变**）
want      = 期望顺序对应的步骤对象
out[positions[i]] = want[i]        // 只换内容，不挪位置
jobStoreSteps(t, which, board, out)
```

这样保证：**别的步骤的相对顺序一个都不动**（回归第 1 节断言了
`['card1#0','card1#1','feed#0','feed#1']` → `['feed#0','card1#1','card1#0','feed#1']`）。
相邻同槽会自动并回一段，中间被别的槽插开就自动拆段 —— 完全交给 `jobStepsToSegs`，
**不要去改 `seq` / `picked`**（那是 §9.2 那一族 bug 的入口）。

### D. 删除必须「先钉引用再删」

`jobCellQueueDeleteItems(items)`（单个 ✕ / 多选删除 / 清空整格 都走它）：

1. 三条链各自 `jobResolveSteps` + `jobPinSteps`（把每个步骤钉到**落点对象引用**上）；
2. 用**删除前**的 `jobPlacementsOf` 把「要删的 item」翻译成 `key#gidx`，标成 victims；
3. 从棋盘删（按对象身份 `indexOf(item)`，不按 gidx）；
4. `unpin()` 把 gidx 按引用刷成删除后的编号，恰好 `alive && !victims` 的留下 → `jobStoreSteps`。

顺序反了就会删错下一步（§9.2 fuzz 实锤过），回归第 2 节专门断言
「两颗豌豆的落点对象没串位、gidx 重排后仍指向原来那两个」。

### E. 上下文失效保护

`_cqCtx = { r, c, board }` 存的是**当时那块棋盘的数组引用**。`jobLoadTable`
（换表）和 `initTabs`（切普通关/boss 关）都会把全局棋盘换成新数组，所以两处都补了
`jobCloseCellQueue()`；`jobCellQueueAlive()` 还会现算一次
`jobCurrentBoard() === _cqCtx.board`，对不上就拒绝一切拖拽（回归第 5 节）。

> ★ 例外：`jobCellQueueClear(r, c)` 是给**棋盘右键**用的，它**不看**弹窗上下文，
> 按当前棋盘来（临时借一个上下文，做完原样还回去）。

### F. 弹窗登记（踩过的坑，别漏）

新弹窗两处必登记 —— 都做了：
`base.css` 里独立一块 `#cellQueueModal` 样式（本仓弹窗样式**按 id 逐条写**，没有公共类）＋
`27-jobset-board.js` 的 `JOB_MODAL_SELECTORS` 补一行 `#cellQueueModal.cq-open`（键盘闸口，
否则在方块窗里按 W/S/Ctrl+Z 会漏到主界面）。按钮绑定在 `29-jobset-init.js` 的 `jobInit`（`jobBindCellQueue`）。

### G. 回归

```powershell
node game_assist_tools\endless_setup\tests\repro_cell_queue.js
```

7 节 51 条断言：本格重排（跨植物/跨动作、别的步骤不动、角标同源、自动拆并段）
/ 单个删除（gidx 不串位）/ Ctrl+右键清空整格 / 单次循环分组隔离 + 跨链拖拽拒绝 /
上下文失效保护 / **弹窗 DOM 结构**（分组、方块数、角标、✕ 只删一个、删完自动刷新）/
**Ctrl+Z 一次就能撤回**（见下面的 H）。

### H. ⚠️ 踩坑实录：Ctrl+右键清空后 Ctrl+Z「按一下没反应」（2026-10-31 用户实锤）

**症状**：Ctrl+右键清空一格 → 按一次 Ctrl+Z，状态栏照常报「↩ 已撤销」，
**但格子还是空的**；再按一次才真的回来。

**根因**：`jobAfterCellQueueChange` 里把 `jobSaveLocal()`（撤销记录点）写在了
**渲染之前**。而**渲染不是只读的**：

| 渲染函数 | 它干了什么（会改数据） |
| --- | --- |
| `renderBoard`（08） | `jobEnsureSeq` / `jobEnsureOrd` 给落点补 `seq` / `ord` |
| `jobRenderSeqChains` / `jobBuildGlobalSeq` | `jobGetChainOrder`（23 末尾）会把「覆盖率修复」补出来的段**写回** `t[field]` |

撤销快照（`04-cards.js` 的 `jobUndoSnapshot`）的 sig 是「棋盘 + 整表」算的，
所以「先存快照 → 再渲染」记下的是**渲染前**的旧状态；等用户按 Ctrl+Z，
`undoBoard()` 开头那次 `jobUndoRecord()` 发现 sig 变了、又压一条 ——
于是第一次撤销只是回到"看起来一模一样"的那份旧状态，白按一下。

**规矩（全仓通用，别再犯）**：
> **改数据 → 重绘 → 最后再 `jobSaveLocal()`。**
> 撤销记录点必须排在所有「会写盘/写表/写棋盘」的动作**之后**。
> 参考既有路径：`renderAllBoards(); updatePreview(); jobSaveLocal();`（落子/清盘）、
> `jobAfterChainChange()`（拖链/删步，**2026-12-11 已修正成这个顺序**，见下面的 H2）、
> `jobAfterPlantChange()`（替换/删植物）。

**现在**：`jobAfterCellQueueChange()` 的顺序是
`jobSaveCurrentBoard() → 渲染(jobRenderSeqChains/CurrentBoard/updatePreview/弹窗) → jobSaveLocal()`；
另外 `jobCellQueueDeleteItems()` 动手**前**还会记一笔（同 `placeOp` 里的 `saveBoardState()`，
内容没变会被 `jobUndoRecord` 去重，零成本）当保险。

**回归**：`repro_cell_queue.js` 第 7 节用「渲染桩会补 `ord`」模拟这个副作用，
断言「撤销栈只长一条 + 按一次 Ctrl+Z 就撤回」。
反向验证过：把记录点挪回渲染之前，这两条立刻红（栈变成 3、格子仍是 0）。

### H2. ⚠️ 同一族又犯一次：顺序链**拖动**后 Ctrl+Z 不能撤回（2026-12-11 用户实报）

**症状**：拖动顺序链里的块（改种植顺序）→ 按一次 Ctrl+Z，状态栏报「↩ 已撤销」，
**但链顺序一点没变**；再按一次才回退（并且会连带撤掉别的改动）。

**根因**：和 H 一模一样 —— `27a-jobset-steps.js` 的 `jobAfterChainChange()`（拖链 /
删步 / 插等待 / 跨链搬运的**统一收尾**）把 `jobSaveLocal()` 写在了重绘**之前**：

```js
// 旧（bug）              // 现在
jobSaveCurrentBoard();    jobSaveCurrentBoard();
jobSaveLocal();     ←❌   jobRenderSeqChains();      ← 渲染（会补 seq/ord、写回段）
jobRenderSeqChains();     jobRenderCurrentBoard();
jobRenderCurrentBoard();  jobSaveLocal();            ← ✅ 最后记录
```

`jobUndoSnapshot` 的 sig 是「棋盘 + 整表」算的，先记快照就记下了**渲染前**的状态；
`undoBoard()` 开头那次 `jobUndoRecord()` 发现 sig 变了又压一条 → 第一次撤销白按。
H 那一轮只修了 `jobAfterCellQueueChange`，**这条同族路径漏了**，所以这次是旧病复发。

**顺带一起纠正的同族入口**（它们同样把记录点写在重绘前）：

| 文件 | 入口 | 说明 |
| --- | --- | --- |
| `27c-jobset-chain-render.js` | 等待块的 `ms` 输入框 | 改毫秒后先 `jobSaveLocal()` 再 `jobRenderSeqChains()` |
| `26-jobset-supply-pick.js` | `jobReorderInSeg`（段内 chip 拖拽） | 同上 |
| `30-jobset-generic.js` | `jobConfirmGenPicker` / 第二级插入 | 插入通用动作后先记录 |
| `33-jobset-custom.js` | `jobConfirmCustomPicker` | 插入自定义动作后先记录 |
| `35-jobset-artifact.js` | 神器体型按钮 / 选神器 / 清神器 | 三处 |
| `25-jobset-supply.js` | `jobToggleSupplyItem` / 删卡 / `jobCommitSupplyOrder` | 三处 |

> ⚠️ 判定标准很简单：**同一个函数里只要 `jobSaveLocal()` 出现在任何
> `jobRender*` / `renderAllBoards` / `updatePreview` 之前，就是 bug**（哪怕
> 那个渲染看起来"只画界面"）—— 这些渲染最终都会调到 `jobEnsureSeq` 或
> `jobGetChainOrder`，两者都会改数据。

**回归**：`repro_undo_boss.js` 新增第 **A0** 节，走**真实的 `jobApplyDrop`**
（与 UI 的 drop 事件同一条路），并且用「渲染桩真的会改数据」模拟副作用，断言：
① 拖动生效；② 撤销栈只长一条；③ **按一次 Ctrl+Z 就撤回**。
反向验证过：把 `jobAfterChainChange` 换回旧顺序，A0 第 4 条立刻红
（`afterUndo1` 仍是 `2-2,1-1`）。

> 为什么之前的测试没抓到：`repro_undo_boss.js` 的 A 节是**手动改 `T.loopOrder`**
> 造出的"拖动"，且渲染桩是空的（只读），两个条件同时成立才复现 —— 缺一个就绿。

---

## 10.9 ★★ 关卡数播报时机（2026-10-31，用户实报「只有点继续挑战才播报」）

> 用户原话：「使用本地作业集时，关卡数的播报有问题，只有点击继续挑战时才会播报，
> 但实际上点击继续挑战时已经下一关了，可以把播报的输出日志提前吗？
> 比如在加载作业集的时候就播报一遍，然后后续点击继续挑战再告诉用户处于第几关」

### 为什么原来会缺

关卡号原来**只有一个播报点**：`JobSetPlan`（挂在 `无尽局内_过关_正赛/训练` 两个节点上）
写 `focus = 当前关卡：N`。而那个节点是**点完「继续挑战」之后**才跑的，所以：

- 它报的 N 是**下一关**（正要开打的那一关）—— 口径没错，但时机在过关之后；
- **开局的第一关永远没有播报**（第一关还没过关，Plan 没跑过）；
- 本地作业集更糟：`option「使用本地作业集」` case 只挂了
  `无尽模式_重构` / `无尽挑战_选择世界`，**没挂「无尽_起始关卡」**
  （`assets/resource/task/endless_ref/endless_ref.json`），
  所以 `JobSetLoad` 拿到的计数器是 **0**，开局那一刻根本不知道在第几关。

### 现在的三处播报（都在 `agent/jobset/runtime.py`）

| 时机 | 写在哪 | 文本 | 函数 |
| --- | --- | --- | --- |
| 加载作业集（开局） | `无尽挑战_加载作业集代码` | `已加载作业集：xx` + **`当前关卡：N`** + 当前使用块 | `JobSetLoad` + `_focus_level_line` |
| 自动计数校准后 | `无尽挑战_自动计数` | `当前关卡：N`（真实关卡号） | `JobSetAutoCount` |
| 过关（继续挑战） | `无尽局内_过关_正赛/训练` | `第N关已过 → 当前关卡：N+1` | `JobSetPlan` + `_plan_level_msg` |

- **`_focus_level_line(lv, known)`**：计数器为 0（本地作业集没配起始关卡）时**不许硬播
  「当前关卡：1」**，改播 `当前关卡：待识别（等主界面「第X关」自动计数校准）` ——
  否则用户会以为要打第 1 关。
- **`JobSetAutoCount` 是「第一关」唯一能报准的地方**：它 OCR 主界面「第X关」之后
  立刻 `_set_focus(NODE_AUTO_COUNT, ...)`（和 `JobSetPlan` 写自己要播的焦点同一用法：
  **节点自己的 custom action 里写，节点完成时弹**）。
  ⚠️ 解析失败的早退分支也**必须**写一遍（按计数器现值）——`focus` 是节点上的
  **粘滞字段**，不写就会把上一轮的「当前关卡：111」在新一轮开局原样再弹一次。
- **`_plan_level_msg(lv, before, counted)`**：只有 `计数` 参数为真（= 本节点刚点完
  继续挑战）才把「第 N 关已过」带上；`before` 取 `tracker.state.last_before_tick`。
  别在没计数的调用点用它 —— state 里的 `last_before_tick` 会是一笔旧账。

### 验证

`selfcheck.py` §14 新增 4 条断言（已知/未知两种文案 + 过关带「已过」+ 没计数只播当前关卡），
现共 **全部通过**；播报文案是纯函数拼的，不涉及 pipe。

> ⚠️ 这类改动**没法在无头环境验证渲染时机**（§7）：`focus` 到底在哪一刻弹
> 只能真机看一眼。若真机上「自动计数」那条没出现，先确认节点有没有被触发
> （日志里有没有 `📟 自动计数：识别到…`），而不是怀疑 `_set_focus`。

### ★ 2026-11-01 修「关卡播报晚一关」+ 播报文案定稿（用户实报「boss 关在第四关」）

**症状**：用户看到 `第3关已过→当前关卡:4` 紧跟 `boss关`，认定「第4关是 boss 关」；
且 `过关计数` / `📋 状态行` 都显示 5，三处口径互相打架。

**根因（框架日志实证，不是推断）**：`focus` 是**随事件携带**的 —— 事件发出那一刻
MaaFW 就把节点当前的 focus 抄进 `details_json`。而 `_set_focus` 是**在动作执行中**
才覆写的，所以：

```
21:58:17.129  Node.Action.Starting       focus = "第113关已过 → 114"   ← 旧的
21:58:17.146  override 写入                 focus = "第114关已过 → 115"
21:58:17.157  Node.Action.Succeeded      focus = "第113关已过 → 114"   ← 仍旧
21:58:17.161  Node.PipelineNode.Starting focus = "第114关已过 → 115"   ← 新文案首现
```

（`assets/debug/maafw.bak.2026.10.30-22.08.43.201.log`，同一次动作内）
而 App 侧对**整串写法**的 focus 只在 `Node.Action.Starting` 取值
（`MaaFwApp/.../runner/FocusMessage.kt:107`）→ 每条关卡播报**慢一次过关**才显示。
boss 播报是 pipe 里的静态 focus（实时），两者必然错位一格。
统计：143 次 `过关计数` ↔ 142 条 `[Focus]`，且每条值恒等于真实值 − 1。

**修法**：
1. `_set_focus` 改写成**字典写法 + 按 `FOCUS_EVENT = "Node.PipelineNode.Starting"`
   分键**（老版本 MaaFW 不认时退回整串，晚一拍但不至于没播报）。`selfcheck §14`
   有断言盯着「必须是分键写法」。
2. 文案按用户 2026-11-01 定稿：`关卡数:2` / boss 关 `关卡数:5-boss关`；
   不再播「第N关已过 → 当前关卡：N+1」（`_focus_level_line` 是唯一实现，
   `_plan_level_msg` 委托它、`before`/`counted` 仅为兼容保留）。
3. 顺带修**区间多一关**：`to_level` 是开区间上界（= 最大关 + 1），以前 6 处
   播报点原样打印 → 设计 1~30 被报成 1~31。现在统一走
   `Table.level_range()`（唯一出口，闭区间；图层模式取 levels 的 min~max）。

**教训**：`override_pipeline` 写 focus ≠ 立刻显示。凡是「运行时写 focus」的播报，
都要问一句「这条事件发出时，focus 是不是已经是我要写的那份？」——不是的话，
要么换事件分键，要么换播报通道（agent 用户可见行是实时的）。

### ★ 同一轮修的三件「播报口径」小事（2026-11-01）

1. **`判定=snap` 是假的"已修正"痕迹**：`snap_boss()` 无条件先写 `last_verdict="snap"`，
   于是每个 boss 关都打 `判定=snap`，读起来像刚纠正过 —— 实际 5→5 是空操作
   （用户据此以为计数器被修正了）。现在 `describe()` 拼 `last_snap` 的结论：
   `snap(未改动)` / `snap(58→60)` / `snap(跳过)`。
2. **「自动计数没跑成」那句报错了数**：它用的是本节点 **tick 之后**的计数器，
   却写成「option 起始关卡 = N」→ 填 1 报 2。现在 `JobSetLoad` 记下
   `_STATE["option_start"]`（option 原值），警告报「option 原值 + 此刻计数器」两个数。
3. **起手锚点对账（只读探测，绝不改用户填的值）**：`无尽挑战_自动计数` 只挂在
   「主界面点开始挑战」那条路径上（`01:45-86`）；任务若已在选卡/结算界面起手，
   走的是 `无尽挑战_识别开始战斗`（`02:2-23`），**根本不经过它** —— 实测
   2026-11-01 两局（143 / 72 关）框架日志里该节点出现 **0 次**，计数器全程
   = option + 过关次数，绝对值从未被核对。
   现在 `JobSetLoad` 用 `_probe_auto_count()` 照一帧、跑一次该节点的识别：
   **读到只对账、不改数**（用户 2026-11-01 定稿：手填「起始关卡」时本来就不走
   自动计数，option 是他给的事实）；读不到就闭嘴（不点击、不改流程、无噪音）。

   > **★ 更正一条容易想错的事**：`±5 的整数倍` 这类整体偏差，**boss 头像、
   > 补给屏、snap 全都发现不了** —— 因为补给屏跟着**真实**关卡走，偏 5k 时补给
   > 出现的那一刻计数器上仍是 5 的倍数，两边「看起来一致」。所以别再指望
   > 「补给屏当第二锚点」能抓它（曾以为能，错了）；**只有绝对读数**（主界面
   > 「第X关」的 OCR，也就是本节的探测 / 自动计数节点）能戳破。

**「（未校准）」的位置**：只在**开局那一条**播报上带一次（用户要求
「运行时只弹一次」）：`关卡数:5-boss关（未校准）`；每关的 `关卡数:N` 一律不带。

---

## 10.10 ★★ 预留接口总表（2026-11-01，**只留接口、不写实现**）

> 用户原话：「作业集后续还能适配的选项（**帮我做接口，不要写实际的功能，
> 做接口存留，给未来做适配**）……全部做预留接口，以后再进行实际开发」。

本轮**一行功能都没实现**，做的是「数据 + 注册表 + 挂钩点 + 门禁」四件事：
字段存得住、导出得出去、agent 认得出、跑起来**什么都不做**（只播一句「未实现」）。

### A. 两个唯一入口（注册表 = 权威，两边 id 必须一致）

| 侧 | 文件 | 内容 |
| --- | --- | --- |
| 网页端 | **`static/js/16-jobset-reserved.js`** ★新增 | **五张**注册表 + 默认值 + 导出/读回 + 恒空编译入口 |
| agent | **`agent/jobset/reserved.py`** ★新增 | 同名镜像 + 解析/归一化 + 恒空编译 + 提示文案 |

> ★ `16` 的加载位置有两条硬要求：**在 15 之后**（往落子动作注册表补一条不可达的
> 预留动作）、**在 20 之前**（`jobNewTable`/`jobBuild`/`jobApplyLoaded` 都要调它）。
> 注册表漂移由 `selfcheck.py` §22b 拿**真实 JS 文件**正则比对，改一边不改另一边会红。

### B. 十二项功能 × 接口落点（实现时照这张表走）

> ★ **2026-12-06 用户确认：本表 12 项里有 4 项是 2 个开关** ——
> `zombieSpeed`（开局前）≡ `zombieSpeedIn`（局内）、`refreshWave`（开局前）≡ `autoWaveIn`（局内），
> 所以实际是 **10 项**。落地方式统一看 **§10.28「战前动作链」**（战前版走拼装器；局内版走链上通用动作段）。
> 其中 **刷僵尸（`spawn`）做不了**（技术力未到）。

| # | 功能（用户原话） | 数据字段 | 导出键 | 实现时的挂钩点 | 状态 |
| --- | --- | --- | --- | --- | --- |
| 1 | 等待（等待指定时间再开） | `t.preBattle[]` `id:'wait'` `ms` | `pre_battle` | 两条路任选：**a)** 注入「开始战斗」节点的 `pre_delay`（不碰 next、与神器闸门零冲突，只能表达「开战前等 N 毫秒」）；**b)** 按 §10.10-E 在选卡终点与开始战斗之间插一条链。<br>⚠️ 2026-11-02 把 a) **完整实现过并过了门禁，但用户决定先不要，已整体回滚**（见 §11） | 未实现 |
| 2 | 刷僵尸（技术力未到） | `id:'spawn'` `times` | `pre_battle` | 同上 + coords 新键（手法待实测） | 未实现 |
| 3 | 切换僵尸场外加速 | `id:'zombieSpeed'` `on` | `pre_battle` | 同上（开关点击/状态识别） | 未实现 |
| 4 | 自动刷新下一波 | `id:'refreshWave'` `on` | `pre_battle` | 同上 | 未实现 |
| 5 | 选卡同时标收藏 | `t.pickFavorite` | `pick_favorite` | SelectPlants 的 `custom_action_param` 加开关 + `_inject_lineup` 注入 | 未实现 |
| 6 | 选卡时自由切换阶数 | `t.pickTiers` `{cardN:1..5}` | `pick_tiers` | 选卡前阶数界面（新链站）+ `_inject_lineup` | 未实现 |
| 7 | 植物主动技能（从槽位位置拖过去） | 落子动作 `skill`（已进 15 注册表，**不可达**） | 段 `type:'skill'` + `slot` | `compile.build_chain_nodes` 的 `RESERVED_SEG_TYPES` 分支 → 换成 `src = dsl.form_point(coords, seg['slot'])`（坐标 `槽N切换形态` 现成） | 未实现 |
| 8 | 切换形态更智能（选植物→点几下） | `JOB_INBATTLE_RESERVED` `formSmart` | `ga:form` 段多 `plant` 字段 | `24` 加参数控件类型 `'plant'` + `dsl.generic_dsl` 的 form 分支 | 未实现 |
| 9 | 世界作业链（导入一次、识别当前世界换阵容） | `jobReservedTop.worldChains` | `world_chains{enable,items[]}` | `runtime._reserved_notice` 的 JobSetLoad 调用点 → 换成真替换（当前世界 `_check_world` 已在读） | 未实现 |
| 10 | 正赛检查（选正赛会检查有没有开） | `jobReservedTop.modeCheck` | `mode_check{enable,expect,on_missing}` | 同上 | 未实现 |
| 11 | **局内切换自动点波** | `JOB_INBATTLE_RESERVED` `autoWaveIn` | 通用动作 id `autoWaveIn` | `dsl.generic_dsl` 的 `RESERVED_GENERIC_ACTIONS` 分支 → 换真编译（开关坐标待拆包） | 未实现 |
| 12 | **局内切换僵尸场外加速** | 同上 `zombieSpeedIn` | 同上 | 同上 | 未实现 |

> ★ **第 11~12 项是 2026-11-02 追加的**（用户原话：「局内切换自动点波和僵尸场外加速也要改，
> 都预留一下」）。
>
> ⚠️ **原第 11 项「特殊表」已彻底删除**（2026-11-02）。它曾登记 `JOB_SPECIAL_TRIGGERS`
> （restart/fail 两个触发条件）+ `special_tables{enable,triggers,table,side,use}`，
> 用户最终定性：「**特殊表他本身其实也是一个表，加载后和普通表没有区别**」
> → 那就是 `tables[]` 里的一张普通表，用「布局配置 / 关卡区间」决定何时用它，
> 不需要另立一套「满足条件就换表」的机制。字段、注册表、断言、文档全部移除；
> 旧作业集里残留的 `special_tables` 键会被当未知键忽略。
>
> ⚠️ **第 11/12 项 id 带 `In` 后缀**是为了不和开局前那两个（`refreshWave` /
> `zombieSpeed`）撞 id（撞了 agent 侧会认错成开局前动作）。局内的「自动点波」与
> 开局前的「自动刷新下一波」、局内外的「僵尸场外加速」是不是同一个游戏开关 ——
> **未验证**，实测确认后再决定是否合并 id。

### C. 数据结构（导出长这样）

```jsonc
{
  "reserved_version": 1,                 // 预留接口版本（形状变了 +1）
  "world_chains": {                      // 作业集级（未启用）
    "enable": false,
    "items": [{ "world": "海盗港湾", "table": 1, "side": "both",
                "slots": { "1": "豌豆射手" }, "lineup": [], "squad": null,
                "artifact": null }]
  },
  "mode_check": { "enable": false, "expect": "ranked", "on_missing": "warn" },
  "tables": [{
    "pre_battle": [                      // 开局前动作（顺序 = 执行顺序）
      { "id": "wait",        "side": "both", "ms": 3000 },
      { "id": "spawn",       "side": "boss", "times": 1 },
      { "id": "zombieSpeed", "side": "both", "on": 1 },
      { "id": "refreshWave", "side": "both", "on": 1 }
    ],
    "pick_favorite": false,              // 选卡同时标收藏
    "pick_tiers": { "1": 5, "3": 2 }     // 选卡阶数（0/越界会被丢掉）
  }]
}
```

- `side` = `both`（默认，普通关 + boss 关都执行）/ `normal` / `boss`。
  **故意不拆两条数组**：拆了 90% 的项两边重复，以后加维度更难。
- `pick_tiers` 与 `38-jobset-notes.js` 的 `plant_notes.tier` **不是一回事**：
  前者是**要真去点界面**的配置，后者是**给人看的备注**（运行时不消费），故意分开存。

### D. 「缺省不改变行为」——三条硬约定（都有门禁盯着）

1. **旧作业集没有这些键 → 解析成空/假/未启用**，行为与旧版一字不差
   （`selfcheck` §22e 旧作业集五条断言 + `repro_reserved` §5）。
2. **一个界面都不加**（用户要求「不要写实际的功能」）：
   `implemented:false` 的项一个都进不了面板；预留落子动作 `builtin:false` +
   `inMore:false` → 左侧看不见、「更多」里没有、W/S 循环不到，也落不了子
   （`repro_reserved` §7 五条断言）。
3. **编译入口恒空**，且**绝不退化成别的东西**：
   - `jobPreBattleCompile()` / `reserved.prebattle_dsl()` 返回
     `{dsl:'', missing:['…未实现']}`；
   - `dsl.generic_dsl` 见到 `RESERVED_GENERIC_ACTIONS` 只报「预留」；
   - `compile.build_chain_nodes` 见到 `RESERVED_SEG_TYPES` **明确告警后跳过**
     —— 绝不能落到通用起点逻辑变成 `click:格子N_M`（那是静默错动作）。

### E. 运行时只播一句提示（不改 pipeline）

`runtime.py` 的 `_reserved_notice(context, js, table, is_boss)`：
**只 log，一个 `override_pipeline` 都不写**，去重键 = `代码 + 表 + 关别`，
两个调用点就是将来真正要动的两个位置：

| 调用点 | 管哪些 |
| --- | --- |
| `JobSetLoad`（载入作业集之后） | 作业集级：世界作业链 / 正赛检查 |
| `_inject_lineup`（每关选卡前） | 表级：开局前动作 / 选卡标收藏 / 选卡自由阶数 |

> ⚠️ 实现「开局前动作」时要注意：它插的是**选卡终点与「开始战斗」之间**，
> 和神器闸门（`_inject_artifact`）写**同一批节点的 next** —— 必须合起来算，
> 各自 override 会互相顶掉（§10.5「字段分工」的坑）。

### F. 真要实现某一项时的固定六步

1. 注册表把该项 `implemented` 改 `true`（**两边都改**）；
2. 要点击的先去 `agent/assets/resource/coords.json` 补坐标键；
3. 编译：`pre_battle_dsl` / `generic_dsl` / `build_chain_nodes` 对应分支补上；
4. 注入：`_reserved_notice` 换成真正的 `override_pipeline`（注意 D/E 的约束）；
5. 界面：**长在现有交互上**（§10.2 A/B 的通用动作、§10.3 的落子动作），
   **不要加独立按钮/独立弹窗** —— 用户明确讨厌（§8 第 6 条）；
6. 门禁：`selfcheck` §22 把「恒空」断言换成真实编译断言、
   `repro_reserved` 同步、本表状态改「已实现」。

### G. 门禁

```powershell
cd game_assist_tools\endless_setup
node --check static\js\16-jobset-reserved.js
node tests\repro_reserved.js          # 8 节 40+ 条：注册表/导出/读回/不可达/编译恒空
cd ..\..
.\.venv\Scripts\python.exe -X utf8 agent\jobset\selfcheck.py   # §22 共 38 条（含 JS↔PY 漂移）
```

### H. 本轮顺带修掉的预存在红灯（**不是本轮引入**）

1. **`selfcheck` §18 一直是红的**：「世界 case 共 16 个」写死 16，而用户后来
   在 `endless_ref.json` 加了第 17 个 case「地宫」——它**故意不写 Plan 双节点**
   （地宫跑 `secret_realm`、不注入「当前世界」，见 §0 地宫无尽）。
   现在判据改成：**注入「当前世界」的 case 恰好 16 个** + 任何 case 都不许碰
   `无尽挑战_加载作业集代码`（那条会造成起始关卡被顶掉）。
2. **`check_graph.py` 的空 next 从 6 个变成 10 个**（全部预存在，本轮没碰任何
   pipeline 文件）：`01_endless_plant_ref.json` 的「检查是否需要选植物」；
   `0300_endless_fight.json` 的「单次种植 / 循环种植 / 恭喜过关 /
   继续挑战_守卫 / jumpback_继续挑战 / 完成」；`endless_end_or_loop.json`
   的「无尽挑战_结束」；`endless_html_ref.json` 的「编辑作业集」；
   `endless_out.json` 的「提示_返回地图」。退出码 1 属预期。

---

## 10.11 ★★ 移动端 M1「排版收缩」（2026-11-02）

> 用户原话：「手机打开网页端的 UI 可以再优化一下吗…安卓打开现在操作很难受，
> 可不可以让安卓浏览器打开的和电脑不一样」。

### A. 手机上原来「难受」的四个硬事实（都是查出来的，不是感觉）

| # | 事实 | 位置 | 后果 |
| --- | --- | --- | --- |
| 1 | 棋盘列宽**写死 68px**，`.cell{width:68px}` | `08-board-data.js` 的 `gridEl.style.gridTemplateColumns`、`index.html` 两个 `#gridEarly/#gridLate` 行内样式 | 9 列 ≈ **676px**，390px 手机必横向溢出 |
| 2 | 同格缩略图 9 个定位是硬编码 px（`4/25/35/46/58/27/17/3`） | `base.css` 的 `.job-n1..n9` | **所以不能简单把格子改小**，一改缩略图就错位 |
| 3 | 两栏是**行内固定宽**（槽位列 `flex:0 0 380px`、棋盘列 `min-width:420px`） | `index.html` | 420 在 390 屏上把整页顶出横向滚动条 |
| 4 | 全仓 **0 个** `touchstart/pointerdown`，拖拽全靠 HTML5 `draggable`（7 处） | grep | 链条排序 / 补给排序 / 方块窗拖拽在触屏**全废**；另加右键 / Ctrl 手势在手机上根本不存在 |

### B. 本轮做了什么（**只做排版收缩，不碰交互语义**）

1. **棋盘尺寸变量化**（`base.css` 顶部「棋盘尺寸变量」一节）：
   ```css
   :root{ --cell:68px; --u:calc(var(--cell)/68);          /* 1 个基准像素 */
          --thumb-inset:calc(4*var(--u)); --thumb-gap:calc(4*var(--u));
          --thumb-1:calc(58*var(--u)); --thumb-2:calc(27*var(--u)); --thumb-3:calc(17*var(--u)); }
   ```
   `.cell` 的 `width/height/**border-width**/padding` 与 `.job-n1..n9` 的 9 组定位全部改走变量。
   - **边框与内边距也必须按 `--u` 缩**：缩略图是相对**内边距盒**定位的，
     边框固定 2px 时，小格子上 3×3 会挤出格边被 `overflow:hidden` 裁掉。
   - 桌面 `--u` 恒等于 `1px` → **渲染结果与改造前逐像素一致**（4/25/35/46/58/27/17/3 全部原样还原）。
   - ★ **以后想缩放棋盘只改 `--cell` 一个值**，别在别处再写死这些数字
     （这跟 §10.3.1「改 `JOB_CELL_MAX_MARKS` 必须同步改 CSS」是同一类坑，现在从结构上消失了）。
2. **网格列宽走变量**：`08-board-data.js` 的 `repeat(${cols}, 68px)` → `repeat(${cols}, var(--cell))`；
   `index.html` 两个棋盘的**行内** `grid-template-columns` 同步改成 `var(--cell)`
   （行内样式优先级高，不改就是死值）。
3. **窄屏断点 `@media (max-width:900px)`**（`base.css` 末尾「移动端 / 窄屏」）：
   - `--cell: clamp(28px, calc((100vw - 80px)/9), 46px)` —— 390px 宽 → ≈34px/格，整盘 ≈342px **一屏放下**；
   - 两栏上下堆叠（`!important` 压行内固定宽）、通用动作条从棋盘右侧**移到棋盘下方横排**；
   - 局外 80 选卡 6 列 → 3 列；
   - 弹窗统一**贴底整屏**（`.jp/.cq/.cc/.ja/.lz/.sc/.artp/.gp/.mp/.cp/.sp/.wp/.np/.tp/.rp-panel`），
     关闭按钮 26px → 34px；`#moreList`/`#boardMoreList` 是贴着按钮小菜单，**故意不动**；
   - 链条抽屉整屏 + `#seqToggle` 从「右缘竖条」改成**右下角浮动圆角块**（原来会盖住棋盘最后一列）。
4. **触屏命中区 `@media (pointer: coarse)`**：按钮/tab/勾选框加大到 ≥34px / 18px，去掉点击高亮。

### C. 本轮**没做**（下一批 M2，明确留给后面）

> ✅ **2026-12-06 补记：这两条后来都做了** ——
> · 长按 = 右键：`44`（经典壳）与 `51`（有机壳）都已实现；
> · 手机信息架构：`44` 是四屏、`51` 是三屏，桌面专属重交互在手机上走提示。
> 下面原文保留作当时记录。

- **长按 = 右键**（格内方块窗）、Ctrl 变体（清空整格 / 删槽）——手机上没有替代入口。
- 手机版信息架构（底部三格导航：槽位 / 链条 / 棋盘），桌面专属重交互（布局涂抹 / 对照）在手机上提示去电脑改。

> 注：**补给卡排序**已在 §10.12 的表里补上（补给卡下 `←` `→`，走 `jobCommitSupplyOrder`），
> 这里原先写的「仍然只有拖拽」已过期。

### E. ★ 第一版上机/模拟器反馈与修订（2026-11-02 当天）

用户在电脑上用「DevTools 设备模拟」看的，三条反馈 + 处理：

| 反馈 | 原因 | 处理 |
| --- | --- | --- |
| **棋盘太小** | `--cell` 只到 ~34px（页边距/面板内边距/间缝吃掉了 80px） | 手机断点里把页面 chrome 压到最小（页边距 4、面板 8、间缝 **4→2**）→ **~38px/格**；再加一个 `⤢ 放大` 开关 |
| **按键太大** | 第一版在 `pointer:coarse` 里把 `.btn` 一律 `min-height:34px` + 加大 padding | **全部回退**（只留 `-webkit-tap-highlight-color`）。教训写进 CSS 注释：手机上缺的是**手势**，不是更大的按钮 |
| **拖拽用不了** | HTML5 `draggable` 在触屏不工作 | 补了按钮替代入口 → 见 **§10.12** |

**`⤢ 放大` 开关**（手机专用，桌面不占位）：

- `index.html` 的「🎯 布阵棋盘」标题行末尾一个 `#boardZoomBtn`，CSS 里默认 `display:none`，
  **只在 `max-width:900px` 里 `display:inline-flex`** —— 桌面不多一个按钮。
- 点一下 → `body.board-zoom` → `--cell: 58px` + `.board-main{overflow-x:auto}`：
  **格子变大、棋盘自己左右滑**（页面整体不横滚）。再点回到「适应屏幕」。
- 状态存 localStorage（`jobBoardZoom`），刷新保持。函数：`jobApplyBoardZoom` /
  `jobToggleBoardZoom` / `jobRestoreBoardZoom`（都在 `27-jobset-board.js`，紧邻 `jobRenderSeqChains` 上方），
  绑定在 `29-jobset-init.js`。
- 为什么用 `body` 挂变量而不是 `:root`：`--cell` 定义在 `:root`，而 CSS 变量可被后代覆盖 ——
  `body.board-zoom` 声明的 `--cell` 会让 `#gridEarly` 的行内 `repeat(9, var(--cell))` 直接吃到新值。

### D. 验证（诚实版）

- 门禁：`node --check` 40 个 JS 全过；6 套 `tests\*.js` 全过；`fuzz_drag 200×100` **0 会话首错**。
- **CSS 无法本环境验证**（§7 无头浏览器跑不了）→ 必须「手机浏览器 / DevTools 响应式 + Ctrl+F5」肉眼确认。
  要 PC 起服务用手机看，`pvz.py` / `pvz_android.py` 绑的是 `127.0.0.1`（需临时改 `0.0.0.0` 才能局域网访问，
  且作业集接口无鉴权，别长期开）。

---

## 10.12 ★★ 手机没有拖拽 → 「↑ / ↓ 移一位」按钮（2026-11-02）

> 用户原话：「有些拖拽相关的用不了」（在电脑的 DevTools 设备模拟里看的）。

### A. 为什么会有这块

排序原本只有一条路：HTML5 `draggable`（`27` 的链条块、`43` 的格内方块、`25` 的补给卡）。
**触屏浏览器不支持 HTML5 draggable** —— 手指按上去根本不触发 `dragstart`，
于是手机上「种植顺序」「格内执行顺序」都改不了。这是**能力缺失**，不是样式问题。

### B. 做了什么（三条，全部复用拖拽的同一条出口）

| 位置 | 入口 | 内部调用的函数 | 说明 |
| --- | --- | --- | --- |
| 链条（单次 / 循环 / 收尾） | **按住块头左侧的拖柄 `⠿` 直接拖** | 同链 `jobApplyDrop()` / 跨链 `jobMoveStepsToChain()` | 见下面 B2：触屏真拖拽（用户实报「手机端链条拖不动」后补的） |
| 链条（单次 / 循环 / 收尾） | **勾选块 → 抽屉顶部吸附栏的 `↑` `↓`** | `jobNudgeSelected(dir)` → `jobApplyDrop()` | 与「勾选后拖拽」**同一个 drop 出口**，所以整组搬 / 无间隔组跟随 / 摘出再插入的语义完全一致 |
| 格内方块窗（`#cellQueueModal`） | **每个方块下面 `←` `→`** | `jobCellQueueMove()` | 与拖拽同一个出口（横向排布，所以是左右） |
| 补给顺序（boss 关） | **每张补给卡下面 `←` `→`**（只在 `body.m-app` 显示） | `jobCommitSupplyOrder(list, sortable)` | 与拖拽同一个出口；`查看` 是开关、不在 sortable 里，所以不会被挪动 |

> ★ **铁律**：以后再加「替代拖拽」的入口，**必须调这几个已有出口**
> （`jobApplyDrop` / `jobMoveStepsToChain` / `jobCellQueueMove`），
> **不许自己写第二套排序逻辑** —— §9.2 那 6 个结构性 bug 全在「下标换算」上，
> 第二套就是第二次踩。

#### B2. 触屏真拖拽（2026-11-02 补，用户实报「手机端的链条拖不动」）

⚠️ 上一轮只给了 `↑/↓`，但那要**先勾选**才出现 —— 用户要的是「能拖」。
`44-jobset-mobile.js` 的 `bindChainTouchDrag()` 用 **Pointer Events** 补了真拖拽：

- **只有拖柄 `.seq-grip` 能发起**：CSS 里单独给它 `touch-action:none`，
  块体其它地方仍是滚动 —— 整块都禁用滚动的话，链一长就翻不了页。
  （手机断点里拖柄被做成 26×36 的蓝灰小方块，比桌面那个 `⠿` 小字好抓得多。）
- 落点判定**全部复用**：`jobNearestBlockInList`（就近插入，块缝里也接得住）、
  `jobMarkDropTarget` / `jobClearSeqOver`（蓝色落点线）。
- 提交只有两个出口：同链 `jobApplyDrop`、跨链 `jobMoveStepsToChain`
  （boss 不许进收尾由下层拦）；勾选多项 → `jobDragGroupFor` 整组搬。
- 落点就是自己 → **什么都不做**（不产生无意义的撤销点）。
- 拖到屏幕上下边缘会**自动滚抽屉**（`-14/+14` 每帧）。
- 指针的 `move/up` 挂在 **window** 上（不是手柄上）：手柄被重渲染、
  或 `setPointerCapture` 不被支持时也不会「拖到一半丢事件」。

> 需要数据侧配合的一行：`27` 的 `jobRenderOneChain` 给 `.seq-section`
> 补了 `sec.dataset.which = which` —— 手机端靠它判断「松手落在哪条链」，
> **不要去解析 class 名**。

细节：

- `jobNudgeSelected(dir)` 作用于**当前勾选项**（没勾 = 空操作、不写盘、不记撤销点）：
  同一条链勾 N 项 → 整组挪一位；跨链勾选 → **每条链各自在自己链内挪**（链之间不可混排）。
- 到顶/到底 → 数据不变 + `setStatus('⚠️ 已经是最前面了')`（**不许静默错位**）。
- 按钮样式 `#seq-selbar-move`（`.seq-selbar-move`），在吸附栏里、`「」无间隔组` 左边；
  吸附栏本来就「只有勾选了东西才出现」，所以**没勾选时界面上不多任何按钮**。
- 提示文案同步改了（不然手机上写着"拖动"会误导）：抽屉头 `拖拽排序` → `拖拽 / 勾选后 ↑↓`，
  抽屉说明补一行「手机 / 触屏不支持拖动」；格内弹窗 `cqHint` 也带上 `← / →`。

### C. 回归（新增，别再删）

```powershell
node tests\repro_nudge.js      # 5 节 15 条：单块上/下移、到顶到底不动+提示、
                               # 整组挪（组内顺序不变）、跨链各挪各的、没勾选=空操作
```

---

## 10.13 ★★ 手机端触屏工作区（2026-12-12）

宽度不超过 900px 时启用手机布局。粗指针触屏设备放宽到 1180px，横过来也能继续编辑。
两种外观共用原有棋盘、作业数据和撤销记录。新增界面块仍在 `44-jobset-mobile.js` 的
`screenGroups()` 登记。常驻块放 `shared`，只在单个页面显示的块放对应页。

| 范围 | 入口和维护要点 |
| --- | --- |
| 经典界面 | `static/index.html`、`base.css`、`mobile.css`、`44-jobset-mobile.js`。竖屏底栏切页，横屏左侧导航。选卡后直接选单次、循环或收尾，格内编辑和槽位替换都可点按。长按也可用。 |
| 顺序与自定义动作 | `mobile-actions.css`、`22`、`24`、`27a–27d`、`30`、`33`。移动步骤仍走 `jobMoveStepsToChain` 等现有入口。格内多选确认层要高于格内队列。 |
| 选择器与布局 | `mobile-pickers.css`、`27e`、`28`、`34–36`、`42`。检查搜索、连选、软键盘、普通关与 boss 关切换。 |
| 有机界面 | `mobile-motion.css`、`49–51`。棋盘、顺序、作业集三页。卡槽与工具常驻棋盘，顺序页可收起星图。手机保留顺序页进场动画，连续选卡跳过装饰动画。 |
| 共同逻辑 | `44` 根据 `visualViewport` 调整键盘可见区。支持 `CloseWatcher` 时先关顶层弹窗，再从子页回棋盘。原生 dialog 由浏览器接管，其他环境保留关闭按钮。 |

回归时在两种外观里分别检查窄屏和横屏。用非空作业执行选卡、放置、格内多选删除、撤销、重做、移动步骤、打开布局公式并逐层关闭。默认棋盘应完整显示九列，放大后只在棋盘内横向滚动。另跑 `repro_mobile.js`、`repro_organic.js` 和本节上方的测试。

### 旧版四屏设计记录（2026-11-02，以下尺寸和手势以本节开头为准）

> 用户原话：「……没怎么改，不好适配，**手机端你直接重新改 ui 吧，按照你想要的样子来，
> 越顺手越好，最好可以找到别人现成的例子**」。

### A. 为什么前两版白做了（记下来别再犯）

前两版都是「把桌面版压窄」：缩小格子、放大按钮、弹窗贴底。
问题是——**这个页面同时装着四件不相干的事**（棋盘 / 槽位 / 链条 / 存档），
手机屏一次只放得下一件。压窄的结果是一条 3000px 长的页面，
用户每次都得上下翻几百像素找东西。**"适配"这条路本身就不对，得换信息架构。**

### B. 现成的做法（用户要的"别人的例子"）

| 参考 | 借了什么 |
| --- | --- |
| [Material Design · Bottom navigation](https://material.io/design/components/bottom-navigation.html) / [M3](https://m3.material.io/) | **底部导航放 3–5 个目的地，图标 + 短文字**；一级导航不要塞进抽屉 |
| [Apple HIG · Interface essentials](https://developer.apple.com/ios/human-interface-guidelines/overview/interface-essentials/) | 一屏一件事；触控目标别做太小（这也是「按钮别乱放大、要放大的是内容」的依据） |
| [Best Practices for Mobile App Navigation Menus](https://appinstitute.com/best-practices-for-mobile-app-navigation-menus/) | **底部 tab bar 优于侧边抽屉**；二级功能才进"更多" |

### C. v2 长什么样（`static/js/44-jobset-mobile.js` + `base.css` 末尾一节）

```
┌───────────────────────────────┐
│ [◀] 表A（1/3）· 覆盖 40 关 [▶][🧩] │ ← 表条第 1 行：现在哪张表、一键切
│ [🌱 槽2 · 豌豆射手]  🗑️ 已清空…   │ ← 表条第 2 行：**拿在手上的动作** + setStatus 镜像
├───────────────────────────────┤
│  [普通关] [boss关]              │
│      9 × 5 棋盘（一屏放下）       │ ← 点格子 = 落子；**长按 = 右键**（方块窗/清格）
│  🌱1 🌱2 🌱3 … 🫘 🧤 👆（动作条）  │
│  [🧹清空]            [⤢ 放大]    │
└───────────────────────────────┘
│  🎯棋盘   🪴槽位   🔗顺序   💾作业集 │ ← 底部导航（4 项，fixed）
```

| 屏 | 内容 | 实现 |
| --- | --- | --- |
| 🎯 棋盘（默认） | 表条 + 普通关/boss关 + 棋盘 + 动作条 + 清空/放大 | `#mTableBar` + `#colBoard` |
| 🪴 槽位 | 8 槽位配置（点槽 = 选植物） | `#colSlots` |
| 🔗 顺序 | **复用现有抽屉**（手机上本来就是整屏）+ 勾选后 `↑↓` | `jobOpenSeqDrawer()` |
| 💾 作业集 | 选择/保存/删除/远程/世界/配置/布局/复制/局外选卡 + 撤销重做 | `#jobsetPanel` + `.toolbar` |

顺手干掉的三处「手机上的坑」：
- 大标题 + 🌱新手教程 → 隐藏（`body.m-app h1`）；
- 「✕ 关闭后台」→ 隐藏（手机上太容易误触，见 `20`/`pvz.py` 的端口逻辑）；
- 右缘的浮动「种植顺序」条 → 隐藏（底部导航已替代，且它原来会盖住棋盘最后一列）。

### D. 实现要点 / 踩点（改这块之前必读）

1. **不搬 DOM**：只给块挂/摘 `.m-hide`（`display:none`）。
   `appendChild` 搬节点会让 `getBoundingClientRect()`、自动滚动、拖拽命中判定全部
   按新位置重算 —— 那些地方没一个在手机上验证过，别给自己找事。
2. **门控是 `body.m-app`**（`44` 在 `matchMedia('(max-width:900px)')` 命中时加）：
   **桌面一行样式都不会变**。这是硬要求——桌面版是用户实测过的。
3. **长按 = 右键**：不是"长按自己写一套该干什么"，而是给格子**派发一个真的
   `contextmenu` 事件**（`ev.__mSynthetic = true`），直接复用
   `08-board-data.js` 那条右键分支（多落点→方块窗 / 单落点→清格 / Ctrl→清空整格）。
   三件配套细节：① 长按后紧跟的 click 在**捕获阶段**吞掉（否则又落一次子）；
   ② 手指滑动 >10px 就取消（那是滚动页面）；③ 记 `_lastNativeCtx`，
   系统自己弹过 contextmenu 就不再补一次。
4. **「顺序」屏的闭环**：用户关抽屉有 ✕ / 点遮罩 / Esc 三条路，而 ✕ 的事件是
   **绑定时就抓住原函数值**的（`addEventListener('click', jobCloseSeqDrawer)`），
   所以"包一层 jobCloseSeqDrawer"没用 → 用 **MutationObserver 盯
   `#seqDrawer` 的 class**，一关就 `setTab('board')`。不做这条，
   用户关掉抽屉后会停在**空白屏**。
5. **`#mTableBar` 是 `.flex-row` 的 flex 子项**，必须 `flex: 1 1 100%`，
   否则它会和槽位列并排（一个很隐蔽的排版错）。
6. `#mTableBar` 第 2 行镜像 `setStatus` 的消息 —— 手机上 `#jobStatus` 在作业集屏里，
   不镜像的话「已清空 / 已调整顺序 / ⚠️已经是最前面」这些反馈**一个字都看不到**。
7. ★ **新增一块界面时必须往 `44` 的 `screenGroups()` 里登记**，
   否则它在手机上要么永远看不见、要么一直挂着。

### E. 回归

```powershell
node tests\repro_mobile.js     # 11 节 62 条：桌面零影响 / 切屏 / 抽屉关闭回棋盘 /
                               # setStatus 镜像 / 长按派发 contextmenu / 滑动与空格子不误触
```

> 注意：这套测试用的是**假 DOM**（不跑浏览器），盯的是"显示哪块、派发什么事件"，
> 不盯样式。样式仍然只能手机 / DevTools 手机模拟 + Ctrl+F5 眼看。

### F. 还没做（下一步）

> ✅ **2026-12-06 补记**：补给卡排序**已经做了** —— 每张卡下面 `←` `→`（`body.m-app` 显示），
> 走 `jobCommitSupplyOrder`，见 §10.12 的表。下面原文保留作当时记录。

- **补给卡排序**仍只有拖拽（`25` 的扇子叠图布局特殊，往卡片里塞按钮有视觉风险）。
- 槽位 ✕ 的 Ctrl 变体（手机上就是那个二选一确认弹窗，够用）。

### G. ★ 第二轮（2026-11-02 当天接着改，用户说「再适配一轮」）

第一轮做完，手机上还有几处「点下去会骂人」的地方，这轮全补上了：

| # | 问题 | 改法 |
| --- | --- | --- |
| 1 | **植物选择器 / 局外 80 选卡**是**行内样式**写死的 1140px / 640px 居中浮层 + 5/6 列网格 + 右侧 256px「替换指定表」栏 → 手机上每格只有 ~70px，右边还挤一条侧栏 | `body.m-app #plantPicker > div:first-child{width:100vw;height:100dvh}`（行内样式只能 `!important` 压）+ 网格改 **3 列** + 替换栏**折到下面**（`max-height:34vh`） |
| 2 | 选植物得先跳「槽位」屏再跳回「棋盘」，不能直接落子 | 棋盘屏加 **「槽位快选条」**（`#mSlotStrip`，8 个槽一行横滑）：点已配好的槽 = 直接拿它去落子；点空槽 = 直接开选植物 |
| 3 | 落错子**没法撤销**（手机按不了 Ctrl+Z；撤销按钮在「作业集」屏） | 表条加 **↩ / ↪**（调 `undoBoard()` / `redoBoard()`），排在切表按钮后面 |
| 4 | 「长按 = 更多」**没有任何提示**，没人会发现 | 表条第二行空态固定显示 `点格子落子 · 长按格子 = 格内顺序 / 清空`（有消息时被消息顶掉，6s 后自动回落） |
| 5 | **z-index 打架**：植物选择器是 9999、底部导航 10050 → 全屏选择器**底部一条被导航盖住**（关闭按钮正好在那条里） | `body.m-app #plantPicker/#outerPicker{z-index:10060}`；抽屉比导航矮一层，`#seqDrawer{padding-bottom:56px}` 让内容不被压 |

另外两处「顺手」：

- **选完植物自动切回「棋盘」屏**（包一层 `jobConfirmPick`）—— 选植物的目的就是去落子，
  停在槽位屏等于让用户再点一次导航，而且他会以为没生效。
- **槽位屏改 2 列大卡**：8 个胶囊原来是 `inline-flex` + 每项后面跟一个
  `flex-basis:100%` 的换行 `<span>`；手机改成 `grid` 2 列，并且必须
  `#jobSlots > span{display:none}` —— 那些换行 span 在 grid 里会**占掉格子**。

> ⚠️ 快选条与表条都是 `44` 用 `createElement` 建出来的（不在 `index.html` 里），
> 所以 **`screenGroups()` 要登记它们**，否则切屏时会留在屏幕上。

回归扩到 **11 节 62 条**（新增：槽位快选条「点槽=拿它 / 点空槽=选植物」、
表条 ↩↪ 真的调到 `undoBoard`/`redoBoard`、空态提示文案、
**槽位长按动作单**「替换→`jobOpenPicker` / 删除→`jobOpenPlantDelete(name,'normal',slot)`」、
空槽长按不长动作单而是直接选植物）。

### H. ★ 槽位长按 = 「✎ 替换植物 / 🗑 删除这株」动作单（2026-11-02）

> 用户原话：「选择植物后长按可以选择替换，或者删除」。

**为什么必须做**：桌面上这两个入口是槽位胶囊里的 ✎ 和 ✕ —— **6px 的小字**，
手指压根戳不中；而「换一株 / 删掉这一株」是手机上最常干的两件事。

| 动作 | 转调的既有入口 | 等价于桌面上的 |
| --- | --- | --- |
| ✎ 替换植物 | `jobOpenPicker(slot)` | 点胶囊里的 ✎ |
| 🗑 删除这株（普通关） | `jobOpenPlantDelete(name, 'normal', slot)` | 点胶囊里的 ✕ → 「只删本表 / 删所有表」二选一 |
| 🗑 删除这株（boss 关） | `jobDeleteSlotHere({name, side:'boss', slot})` | Ctrl+点 ✕ |

- 长按位置**两处都支持**：棋盘屏的「槽位快选条」+ 槽位屏的胶囊。
- **空槽长按不长动作单**，直接开选植物（没有「替换/删除」可言，少一次点击）。
- 槽号从 `dataset.slot` 读 —— 为此在 `27` 的 `jobRenderSlots` 里补了两行
  `chip.dataset.slot / chip.dataset.plant`。**不要去解析 `槽N: 名字` 那段文本**。
- 新弹窗按规矩登记了：`JOB_MODAL_SELECTORS` 补 `'#mSlotSheet.m-open'` +
  `base.css` 独立 `#mSlotSheet` 样式块（本仓弹窗样式按 id 逐条写，没有公共类）。
- 事件复用：长按逻辑抽成了 `bindLongPressOn(el, resolve, onLong)`
  （棋盘格与槽位共用一套：480ms / 滑动 10px 取消 / 吞掉随后的 click / 轻微震动）。

---

## 10.14 ★★ 静态登记检查：把「必须手工同步的表」变成门禁（2026-11-02）

> `tests/repro_registry.js` —— **不开浏览器、只扫源码**。5 节 70 条。

### 为什么要有它

这个项目有几处**约定**，漏一处就**静默失效**：不报错、界面看起来正常，只有用户按下去才发现没反应。
以前这些全靠读 §10 的警告条 + 人的记性，这轮把它们变成一条命令。

| # | 检查 | 漏了会怎样 |
| --- | --- | --- |
| 1 | `index.html` 的**面板型弹窗**（`<div id="X">` + `<div class="Y-panel">`）⟷ `base.css` 有没有 `#X` 样式 ⟷ `JOB_MODAL_SELECTORS` 有没有 `#X.` 条目 | ①没样式 = 「点了没反应」（`#batchReplaceModal` 漏过一次）②没登记 = 弹窗里按 W/S/Ctrl+Z 漏到主界面 |
| 2 | `44` 的 `screenGroups()` 是否登记了每个屏块；`index.html` 里每个 `id="colXxx"` 是否被登记；`TABS` 里每个屏名是否都有 `data-mtab` 按钮 | 那个块在手机上**永远看不见**，或切屏时一直挂着；某个屏永远进不去 |
| 3 | `dataset` 契约：`27` 写 `dataset.slot / act / which` ⟷ `44` 读同名 | 手机端长按 / 连点切链 / 拖拽**静默不工作**（桌面完全看不出来） |
| 4 | `44` **包了一层**的全局函数（`setStatus` / `jobLoadTable` / `jobApplyLoaded` / `jobRenderSlots` / `jobConfirmPick`）在别的文件里是否还有定义 | 被包的函数一改名，44 包了个 null，手机端功能静默消失 |
| 5 | `08` 的 `JOB_CELL_MAX_MARKS` 是否等于 `base.css` 里最大的 `.job-pN` | 「+N」角标数和实际能摆的位置对不上（§10.3.1 那条老坑） |
| 6 | **唯一入口**：`jobStoreSteps` / `jobApplyDrop` / `jobMoveStepsToChain` / `jobCellQueueMove` /
  `jobCommitSupplyOrder` / `jobSaveLocal` / `jobResolveSteps` / `jobSegsToSteps` / `jobStepsToSegs` /
  `jobPinSteps` / `jobBuild` / `setStatus` **全仓恰好 1 处定义** | 有人复制粘贴出第二份排序/写盘逻辑 = §9.2 那族 bug 重演（AGENTS.md 铁律 9） |
| 7 | **预算门禁**（只能降不能升）：`index.html` 行内 `style` ≤ 66 · `base.css` 的 `!important` ≤ 46 ·
  原生 `alert/confirm/prompt` ≤ 16 | 新代码图省事再塞行内样式/`!important`/系统弹窗，样式和体验会重新变脆 |
| 8 | 落子动作注册表：每个 `imgKey` 在 `JOB_UI_IMG` 里有图 · `armedNo` 不重复且 ≥ 9 | 新动作悄悄回退成铲子占位 / 撞号导致 W/S 选错动作 |
| 9 | **段字段跨语言契约**：`key/from/to/ms/slot/times/comboMs/comboWatch/noint`
  在 `agent/jobset/dsl.py`＋`compile.py` 与编辑器 `27a` 两边都还在 | 任一边改字段名 → Python **静默读不到**，编译出的动作少一截，真机才炸 |

### 使用

```powershell
cd game_assist_tools\endless_setup
node tests\repro_registry.js      # 5 节 70 条，退出码 0 = 全过
```

★ **新增任何一处登记点时必须同步跑它**：

- 新弹窗 → 三处登记齐（`index.html` / `base.css` / `JOB_MODAL_SELECTORS`）；
- 新屏块 → 进 `44` 的 `screenGroups()`；
- 新 `dataset` 约定 → 写方读方都要有；
- `44` 新包一个全局函数 → 那个函数必须真实存在（它自己也会被扫出来）。

---

## 10.15 ★ 手机「?」：操作速查 + 自检 `jobMobileDiag()`（2026-11-02）

表条右端一个 `?`（`44` 里动态建的 `#mHelpSheet`），一张卡片两件事：

1. **手势速查**（7 条）：点格子 / 长按格子 / 点槽 / 连点槽 / 长按槽 / 按住拖柄 / 勾选后 ↑↓。
   为什么要：手机上有一半功能是**手势**，不讲没人会发现（用户就两次踩在「不知道有这个」上）。
2. **🩺 诊断信息** → `jobMobileDiag()` 的结构化 JSON，显示在卡片里并**尝试复制到剪贴板**：

   ```
   视口 / 触摸屏 / 手机模式 / 当前屏 / 屏可见（每屏 shown·hidden·missing）/
   cell变量（--cell 实际值）/ 棋盘放大 / 格子实测宽 / 棋盘总宽 /
   整页横向溢出 / 打开的弹窗
   ```

   ★ 用途很实在：**我在这个环境里看不到屏幕**，每次排查手机样式都只能让用户"描述现象"。
   有了它，用户点一下「?」→「🩺 诊断信息」→ 把 JSON 贴给我，我直接看数。
   ★ 全程**只读**：不改数据、不写 localStorage、不触发撤销记录点（`repro_mobile` 第 11 节盯着）。
   ★ 也可以在控制台直接 `jobMobileDiag()`（已挂到 window）。

---

## 10.16 ★★ 未保存改动防护（`45-jobset-dirty.js`，2026-11-02）

> 老账 §10.7-G 的 **P2**，一直没做。这是唯一会**真丢用户数据**的一条。

### 问题

本地缓存（localStorage）是 300ms 自动存的，**但写回作业集文件必须手点 💾**。
这两件事界面上完全看不出来，于是：换作业集 / 新建 / 删作业集 / 误关标签页 → 改动没了。

### 做法（只加护栏，不改任何既有流程）

| 件 | 实现 |
| --- | --- |
| **脏标记** | `JSON.stringify(jobBuild())` 与「基线」比对 —— 口径和保存导出的**完全一致** |
| 触发 | 复用 `jobSaveLocal` 的 300ms 防抖，计算后随本地缓存保存 `dirty`。页面离开时通过 `pagehide` 补写仍在等待的缓存 |
| 基线刷新 | 载入磁盘文件、新建和删除成功后按编辑器内容重建。保存成功时只用实际发出的 JSON 更新基线，`jobSetCurrent` 不改变保存状态 |
| 提示 | 桌面左下角和手机作业集标题旁的 `#jobDirtyBadge` 仅提示改动，点击「保存此作业集」才会打开命名框 |
| 关页面 | `beforeunload`：脏时 `preventDefault` + `returnValue = ''` |
| 三个会丢东西的入口 | `jobApplyLoaded` 和 `jobResetEditor` 在替换内容前确认，拒绝时返回 `false`。删除先核对文件代码，把未保存提示并入删除确认 |

### ★ 为什么不把脏标记塞进 `jobSaveLocal` 里面

`jobSaveLocal` 也是**渲染副作用**的落点（§10.8-H：渲染会补 seq/ord、回写覆盖率段）。
在里面直接置脏会把「只是渲染了一下」当成改动 → 满屏误报。
所以这里**只比签名**。渲染来回补的字段最终值不变，签名就不变，也就不会误报。

### 回归

```powershell
node tests\repro_dirty.js      # 切换、导入、保存、删除、缓存恢复和延迟响应
```

> 缓存只保留草稿标记，避免另存一份完整的磁盘版本。刷新后恢复的未保存草稿会继续提示，直到保存或确认放弃。
> 导入时保留文件代码供后续保存使用，`jobMeta.detached` 阻止草稿选中并误删同名本地文件。

### 保存和读回

- 保存入口仍是 `jobSave`。命名使用 `#jobSaveModal`，支持回车、取消和 Esc。没有 `showModal` 的旧浏览器回退到 `prompt`。
- 新建、导入和改名保存使用 `If-None-Match: *`。服务端返回 412 和 `status=exists` 时才询问是否覆盖。保存当前文件仍直接写入。
- 桌面和安卓分别打包 `pvz.py` 和 `pvz_android.py`。两端都保留 `current.json` 给当前指针使用，文件先写到同目录临时文件，再原子替换。写入锁的范围是单个服务进程。改后要重启编辑器服务并刷新网页。
- 文件和缓存共用 `jobPrepareTables` 和 `jobRestoreOuterPick`。缓存优先保留编辑状态，磁盘上的 `bossLineupMode: ""` 表示沿用普通关，`boss_squad` 是当次导出时的有效值。头像和色块跟随作业集保存。
- `jobExportChains` 每张表构建普通关和 Boss 关各三条链，兼容字段 `sequence` 直接从本侧单次链和循环链展平。编辑和撤销时不保留能再生成的 `compiled`、`non_boss` 和 `boss` 副本。
- 从仓库根目录执行 `.\.venv\Scripts\python.exe -X utf8 game_assist_tools\endless_setup\tests\repro_job_storage.py`，可在临时目录测试两端的重名保护、写入失败、删除和指针恢复。

---

## 10.17 ★★ 选卡 / 自定义动作的「识别过程日志」（2026-11-02）

> 用户原话：「给自定义动作，局外局内的选卡加上识别过程中给详细的日志，
> 现在给的日志只有 ocr 核对那一条，局外选卡又没日志」。

### 为什么要有这一节

原来的日志只打**结论**（「核对 #1: ocr='豌豆射手' … ok=True」「选中 **X**」），
于是用户看到的现象是：

| 场景 | 旧日志给的 | 缺什么 |
| --- | --- | --- |
| 局内 8 槽选卡 | 只有核对那一条 | 每帧找了什么、几个候选、最高分多少、差阈值多少、为什么下滑 |
| 局外 80 选卡 | **几乎没有** | 同上，而且连「这一轮到底跑没跑」都看不出来 |
| 编码（编队选择） | 可见数字 + 白字集合 | 每个数字的**近白占比**（判据的原始量）、为什么判不满足 |
| 自定义动作 | 播报/注入结果 | 「关卡→表」怎么算的、boss 判定哪来的、OCR 候选是哪些 |

排查这类问题真正要看的量是「**这一帧的最高分 vs 阈值**」——
差 0.01（阈值略紧）和差 0.40（模板/roi 根本不对）是两种完全不同的故障，
而旧日志两者都只写「没找到」。

### 日志约定

| 项 | 约定 |
| --- | --- |
| 前缀 | `[SelectPlants][识别] …`（**结论行也是这个前缀**，方便一条检索） |
| 逐帧行 | `_ilog()` —— 受开关控制 |
| 结论行 | `_wlog()` —— **永远打**（不受开关影响）：入口横幅 / 放弃明细 / 完成汇总 |
| 开关 | `SelectPlants` 的 `custom_action_param` 加 `"详细日志": true`（缺省开） |
| runtime | `[JobSet] …` 前缀照旧（与原有播报同一路），新增的都是判定依据行 |

典型逐帧行（局外 80 选卡）：

```
[SelectPlants][识别] 局外 帧7 屏2 目标 #3 **磁力菇**：最高 0.812（阈值 0.90，未过阈值） 最高点=magnetoshroom@(431,712):0.812x1 剩 78 个
[SelectPlants][识别]   帧7 未命中 -> 下滑 1 步（屏 2->3）
[SelectPlants][识别]   滑动后相似度 0.412（阈值 0.96，连续『没动静』 0/2）
```

局内 8 槽：

```
[SelectPlants][识别] #2 帧4 屏1：候选 2 个（去重 1，已否定 1）最高 0.934（阈值 0.90，过阈值） 最佳=peashooter@(214,601):0.934x1，可用→点击
[SelectPlants][识别]   核对明细：OCR文本='豌豆射手3'（roi=[258, 100, 312, 46]）名字匹配=True；槽位识别最高分=0.000（阈值 0.90）未走槽位判定（OCR 读到字，以名字为准）
```

### 关键实现点（改动时别踩）

1. **`plant_match.match_plants(threshold=None)`** = 「不设阈值探针」。
   阈值只做**结果过滤**，NCC 相关图本来就整幅算完 —— 所以拿最高分**不加任何计算量**。
   命中判定改成调用方自己比 `score >= threshold`（语义没变，只是把过滤往外挪了一层）。
2. **`_slot_has` 现在委托 `_slot_score`**（后者返回最高分）；
   两处判据不再各写一份、不会漂移。
3. **`_white_ratios` / `_white_digits`** 拆开：`_white_digits` 仍是唯一判据
   （`ratio=0.10` 常量只在它里面），`_white_ratios` 只提供日志要的占比。
4. **逐帧日志量**：局外 80 选卡一局几百帧 × 每帧 1~3 行。嫌吵就在 pipe 的
   `custom_action_param` 里加 `"详细日志": false`（结论行仍保留）。
5. `frame` / `best_score` / `picked_log` 这三个是**日志专用**累加量，
   不参与任何判定 —— 改判定逻辑时不要顺手把它们接进条件里。

---

## 10.17.1 ★★ 拆分 27-jobset-board.js（2026-11-02，只搬代码不改逻辑）

> 编号说明：本节原来也叫 §10.17（与「识别过程日志」撞号），2026-12-06 改为 10.17.1。

> 老账 §10.7-G 的 **P3**。4025 行、把「链条解析 / 渲染 / 槽位面板 / 快捷键 / 植物选择器 / 导出」
> 全塞在一个文件里，任何改动都要在巨文件里二次施工。

### 怎么拆的

| 新文件 | 原 27 行号 | 内容 |
| --- | --- | --- |
| `27a-jobset-steps.js` | 1~1103 | 步骤模型 / 链解析（`jobResolveSteps` / `jobStoreSteps`）/ `jobApplyDrop` |
| `27b-jobset-stepcfg.js` | 1104~1624 | 步骤参数弹窗 + 拖拽接线（`jobWireDropTarget`）+ `jobNudgeSelected` + 棋盘缩放 |
| `27c-jobset-chain-render.js` | 1625~2235 | 链条渲染：一株一块 / 无间隔组 / 通用动作块 |
| `27d-jobset-slots.js` | 2236~2954 | 槽位面板 `jobRenderSlots` + 拖拽自动滚动 + 链条抽屉 |
| `27e-jobset-hotkeys.js` | 2955~3516 | 更多列表 + 快捷键 + `JOB_MODAL_SELECTORS` + 植物选择器 |
| `27f-jobset-export.js` | 3517~4026 | `jobBuild` / `jobSave` / `jobSetCurrent` / 元信息 |

### 三条硬约束（再拆别踩）

1. **只搬代码、一行逻辑都不改**。拆分脚本先做「可逆校验」（把 6 段拼回去必须与原文逐字节相等），
   再删原文件 —— 这一步过了才敢继续。
2. **切点只能落在顶层 `function` / `const` 前面**，尤其不能切进 `27d` 里那 4 个顶层的
   `document.addEventListener(...)`（拖拽自动滚动那段），它一破整页拖拽就废。
3. **文件是 classic script、共享全局作用域**：函数跨文件互调没问题（调用时才解析），
   但顶层 `const/let` 只在本文件加载后可用 —— 所以 `index.html` 的 `<script>` 顺序必须 a→f。

### 连带改动

- `index.html`：一个 `27-jobset-board.js` 标签 → 6 个（顺序 a~f），文件清单注释同步。
- `tests/*.js`（10 个测试）：加载列表里的旧文件名一并换成 6 个（否则沙箱里加载不到，测试会
  静默变成"空跑"）。
- `tests/repro_registry.js`：原来是 `J('27-jobset-board.js')` 精确读那个文件，拆分后改成
  **全仓拼接检索**（`ALL_JS`）—— 同一契约可能落在任意 27x 文件里，按文件名找是脆的。
- 本文档：§0.1 定位表 / §1 文件树 / P3 标记已更新；**历史章节里的旧文件名不改写**（那是当时的记录）。

### 验证

```
6 个新文件逐个 node --check        → 全过
10 套 repro_*.js                   → 全过
fuzz_drag.js 200 100               → 0 会话首错（拆分的真正护栏）
```

---

## 10.18 ★ 行内样式搬进 CSS：两个弹层（2026-11-02）

### 做了什么

`#plantPicker`（植物选择器）和 `#outerPicker`（局外 80 选卡）这两个弹层，
原来把 **60+ 条尺寸全写在 `index.html` 的 `style=""` 里**，后果：
① 手机端每一项覆盖都得 `!important`（谁改行内样式就一起崩）；② 想统一调尺寸得改 HTML。

现在：

| 项 | 之前 | 之后 |
| --- | --- | --- |
| 两个弹层的尺寸/网格/行距 | `index.html` 行内 `style` | **`base.css` 新一节**（`#plantPicker` / `#outerPicker` 按 id 写） |
| 手机端覆盖 | 逐条 `!important` | **不再需要**（`body.m-app #id` 特异性天然高于 `#id`） |
| `index.html` 行内样式数 | 92 | **66** |
| `base.css` 里 `!important` 数 | 77 | **46** |

★ **只有 `display` 保留在行内**：全仓有多处代码读写 `el.style.display` 判断开关状态，
  改成 CSS 控制会改变语义。所以 `#plantPicker` / `#outerPicker` / `#outerModeMenu`
  三个元素仍是 `style="display:none"` 开关（CSS 里不再重复写 display）。
★ 槽位胶囊（`27d` 的 `jobRenderSlots` 生成）**仍是行内样式**，所以手机端「槽位屏 2 列」
  那几条还保留 `!important` —— 要彻底清干净，得先改 `jobRenderSlots` 的建 DOM 方式。

### 没做的两件（明确留给单独一轮）

| 事项 | 为什么这一轮不做 |
| --- | --- |
| **测试公共脚手架**（把 10 个测试各自的假 DOM/桩抽成 `tests/harness.js`） | 只迁一两个文件反而留下两套写法；要一次性迁完 10 个，属于独立一轮的纯重构 |
| **P0 链条段身份**（位置下标 `picked/gidx` → 稳定 id） | 它会**改段存储格式**，老作业集需要迁移；必须在单独一轮里做，并用真实作业集 + `fuzz_drag` 长时间跑 |

---

## 10.19 ★ 测试公共脚手架 `tests/harness.js`（2026-11-02）

### 做了什么

原来每个测试**各自手写一份假 DOM**（`mkEl` ≈ 30 行）+ 自己的断言函数，10 个测试 = 10 份
略有差别的副本。后果是「测试桩能力不一致」：有的桩支持「先 createElement 再设 id」，有的不支持，
排查时会被桩本身的缺陷误导。

现在 `tests/harness.js` 统一提供：

| 导出 | 内容 |
| --- | --- |
| `mkEl(tag, reg?)` | 假元素：classList（含 `toggle(name, force)`）、`dataset`、事件（`_h[type]` 是**数组**、配 `listeners(type)`）、`closest`、`querySelector(.tag / .m-tb-txt)`、`querySelectorAll`（走 `__qsa` 白名单）、`appendChild/insertBefore`、`getBoundingClientRect`（68×44）、**id 一赋值就登记进 reg**（与浏览器一致） |
| `ok / eq / done(title)` | 断言（计数在 harness 内部），`done()` 负责收尾 `process.exit` |
| `mkClassList` | 独立可复用 |

已迁移 **5 个**自带 `mkEl` 的测试：`repro_cell_queue` / `repro_nudge` / `repro_slot_compact` /
`repro_mobile` / `repro_dirty`（各自本地实现 → `const mkEl = H.mkEl`）。
其余 5 个测试本来就没有假 DOM（直接用 `jobNewTable` 之类），不需要动。

### 迁移时踩到并修掉的

- 旧本地桩把事件处理器存成**单个函数**（`el._h.click = fn`），harness 存**数组**（一个元素可能挂多个）。
  两处测试顺着旧形状写（`firstX._h.click(...)` / `b._h && b._h.click`），已改成 `listeners('click')`。
  ★ 这条记下来：**以后写测试碰事件，一律走 `el.listeners(type)`**，不要去摸 `_h`。

### 门禁

```
10 套 repro_*.js   → 全过（迁移前后断言数不变）
fuzz_drag 200 100  → 0 会话首错
```

---

## 10.20 ⏳ P0「链条段身份换地基」—— 只写了方案，没动手（2026-11-02）

> 这是 §10.7-G 的 P0，也是历史上「拖完互换 / 撤销错乱」那一整族的**根**。
> **本轮没有实现**，原因写在第 4 条：它会改**段存储格式**，必须单独一轮 + 用真实作业集验收。

### 1. 现状（为什么会有这族 bug）

链段的持久化形状是 `{key, from, to, picked:[下标], order:[下标], noint, times, ...}`，
其中 `picked / from / to / order` 都是**「该槽在该链里的第 N 个落点」这种位置下标**。
只要落点成员一变（删一个、翻转形态、重载），下标就整体滑动 —— 挂在它上面的一切标记
（`picked/noint/times/uid`）全部跟着滑到别的落点上。§9.2 的 6 个 bug、以及后来 `jobPinSteps`
那套「先钉对象引用再改」的补丁，全是为了绕开这一点。

### 2. 目标形状

把下标换成**落点自己的稳定身份**：

```jsonc
// 落点 = 棋盘上的一个 item，它的身份信息本来就有（见 21/08 的 item 形状）
//   key(cardN/feed/…) + row + col + seq
// 段：picked 从 [0,2] 变成 ["card1@2,1#1", "card1@2,1#3"]
{ "key": "card1", "sids": ["card1@2,1#1","card1@2,1#3"], "noint": true }
```

好处：删/加别的落点**不会改变**任何 sid；跨链搬运也不用再「钉引用」。
`jobPinSteps` / `jobStepIdentity` / `gidx` 那一套补丁可以整体退役。

### 2.5 ★ 一个关键发现：稳定键**其实已经有了**（2026-11-02 勘察）

`24-jobset-fields.js` 里已经有 `jobPlacementKey(mode, scopeId, r, c, seq)`，
产出形如 `once|card1|2,1|3` 的**落点稳定键** —— 它现在专门用来挂「动作后等待」
（`waitAfter` 的键），也就是说「落点身份」这件事项目里早就做对了，
**只是链段存储没用它**（段里存的仍是 `picked` 位置下标）。

这条让 P0 的成本和风险都降了一档：

- 不需要新设计 id 格式，直接复用 `jobPlacementKey`（口径已经过实测）；
- 段里加一个 `sids: ["once|card1|2,1|3", …]` 即可，迁移时把 `picked` 逐个翻译成 sids；
- `waitAfter` 与 `sids` 从此同源 —— 以前「删落点后 waitAfter 键悬空」的问题也会一并消失。

### 2.6 ⚠️ 真正的工作量在「身份解析要拿到棋盘」

`jobStepId(st)` 现在是 `key + '#' + gidx`（纯位置），被 `jobCarryUids` / `jobPickId` /
`jobApplyDrop` 的兜底匹配 / 勾选集合共用。要改成 sid，就得知道落点在哪一格：

```
jobStepId(which, st, board)      // ← 需要加两个参数：链名 + 棋盘
```

**调用点约 15 处**（27a / 43 / 44 / 测试里都有）。所以 P0 的实际顺序应该是：

1. 先加 `jobSidOfPlacement(which, key, pl)` / `jobSegSids(...)`（纯新增，行为不变）；
2. 把 `jobStepId` 换成 sid 版并**改全部调用点**（这一步一次性做完，不能半途）；
3. 段存储改 `sids` + 迁移（读旧写新）；
4. 退役 `jobPinSteps` / gidx 补丁；
5. `fuzz_drag` 跑 500×150 + 真实作业集前后对读。

### 3. 实施步骤（建议一次提交一步）

| # | 步骤 | 门禁 |
| --- | --- | --- |
| 1 | 加 `jobSidOfPlacement(item)` / `jobSegSids(seg)`：**新旧双读**（有 `sids` 用 sids，没有就把 `picked` 当下标翻译成 sids） | 现有 10 套 + fuzz 全绿（行为不变） |
| 2 | 所有写入口改成**只写 `sids`**（`picked/from/to/order` 保留写一份给旧运行时？→ 不保留，改 runtime 侧不用它） | + 新增 `repro_sid.js`：删/加落点后 sid 不漂 |
| 3 | 删掉 `jobPinSteps` / gidx 相关补丁与注释 | fuzz 加长到 500×150 |
| 4 | 迁移：载入旧作业集时把 `picked` 翻译成 `sids`（`jobMigrateSegs`），并**立刻回写**（存一次就变成新格式） | 用真实作业集跑 `report.py` + 手动对读 |
| 5 | 文档：§9.2 的教训保留、但补一句「已在 P0 根治」；`AGENTS.md` 铁律 7 之后的提交要求不变 | — |

### 4. 为什么这轮没做（重要）

- 第 4 步是**数据迁移**：你现有的作业集（`assets/resource/jobs/*.json`）会从下标格式换成 sids。
  迁移写错 = 你辛苦配的链条错位，而且**保存一次就固化**；
- 它必须在没有别的批次在飞的时候做，并且要有**一份你真实的作业集**做前后对读；
- 我这一轮的上下文已经不足以「改完 + 反复 fuzz + 真实数据核对」，硬上等于拿你的数据赌。

### 4.5 ★ 已落地：第一步（2026-11-02，段存储未动）

按用户「你试试能不能改」的要求，只做了**能安全收口的那一层**：

| 改了什么 | 位置 |
| --- | --- |
| 新增 `jobSidOfPlacement(which, key, pl)` / `jobStepSid(which, st, board)`：直接复用已有的 `jobPlacementKey`（`链\|槽\|行,列\|seq`） | `27a-jobset-steps.js` 顶部 `jobStepId` 上方 |
| 植物步骤在解析时**盖上 `st.sid`**（两个创建点都盖了：`jobSegsToSteps` 与 `jobResolveSteps` 的「补位」分支） | 同上 |
| `jobStepId` / `jobStepIdentity`：植物步骤**优先用 sid**，拿不到才退回 `key#gidx`（老数据/兜底不炸） | 同上 |
| `jobCarryUids` 的植物分支：配对键从 `key#gidx` 换成 **sid** | 同上 |

**没动的**：段存储格式（还是 `picked` 下标）→ **老作业集不需要迁移**，载入即用。

**这一层治好了什么**：删掉/新增别的落点后，`gidx` 前移不再导致步骤「换身份」，
于是 uid 继承（勾选、拖动配对）跟着稳定 —— §9.2 那族里「删一格后勾选跑到别的株上」
这一类从根上消失了。

**回归**：`tests/repro_sid.js`（4 节 12 条）——
①步骤带 sid ②删中间那株后剩下两步的 sid/stepId/uid 全不变
③新增落点不改已有 sid ④没有 sid 的老步骤仍按 `key#gidx`（兜底不炸）。
全套 11 套回归 + `fuzz_drag 200×100` 全绿。

**剩下的**（下一轮）：把段存储从 `picked` 下标换成 `sids` + `jobMigrateSegs` 迁移，
然后退役 `jobPinSteps` 那套「先钉引用再改」的补丁。到那一步才算 P0 收官。

### 4.55 ★ P0 第二步已落地：段里写 `sids`（2026-11-02，老数据零影响）

**关键事实（勘察真实作业集 `火气珊瑚.json` 后确认）**：

- 编辑器真源是表的 `slotOrder / loopOrder / endOrder / boss*Order`，段形如
  `{key, from:-1, to:-1, picked:[0,1]}` —— **位置下标**（滑位的根就在这）；
- 导出给运行时的是 `non_boss.*_chain`，形如 `{key, slot, type, label, mode, cells:["格子3_1"]}`
  —— **格子名**，本来就稳定；
- 所以 Python 侧读的是 `cells`（+ `noint` 等），**根本不看 `slotOrder`**。

→ 结论：只要**在 `slotOrder` 类段里补一个 `sids`**，Python 完全不用改，
  旧作业集也不用迁移（没有 `sids` 就走老逻辑）。

| 端 | 改动 |
| --- | --- |
| `27a` `jobStepsToSegs` | 段里新增 `sids`（与 `picked` **一一对应**、顺序一致）；`picked/from/to` 照旧写；
  合并/单元素归一化时同步维护；任一项为空或长度对不上就**整个丢掉 sids**（宁可不写也不写半截） |
| `24` `jobSegPlacements` | 段带 `sids` 且长度与下标一致时，**按 stable id 找落点**（`jobPlacementKey` 比对）；
  找不到 = 这株没了 → 丢掉（等价于原来的「严格读棋盘」）；没有 `sids` → 老逻辑一字不改 |
| Python | **没动** |

**治好的症状**（`repro_sid` 第 5 节是判定性用例）：
同格放两株、链里只挑了第 2 株，然后把第 1 株删掉 →
老格式下 `picked:[1]` 越界，这株被当成“新落点”**补到链尾**（顺序错、可能把「」组打散）；
新格式下它靠 sid 认回自己，**留在原位**。

**真实作业集验证**：把 `火气珊瑚.json` 复制到 `assets/resource/jobs/` 跑 `report.py` ——
解析正常（该文件没有 `sids`，走的就是老路径，行为不变）；探针文件已删除。

**还没做的**：编辑器**首次保存**后会把 `sids` 写进文件（体积略增），届时可以再观察一轮；
`jobPinSteps` 仍然保留（等 `sids` 在真实数据上跑过一轮再退役）。

### 4.57 ★ P0 第三步：清理「动作后等待」悬空键（2026-11-02）

`waitAfter` 的键是 `jobPlacementKey`（形如 `once|card1|2,1|3`）。以前删落点 / 清空格子 /
删槽位时**没有任何地方清理它** —— 文件里会一直攒着指向“不存在的落点”的键。
现在无害（读时找不到落点自然不生效），但会让作业集越存越胖，也妨碍以后按 key 做校验。

- 新函数：`jobPruneWaitAfter(t, board, which)`（在 `27a`）
- 清理时机：`jobStoreSteps` 末尾 —— **链条唯一的写盘出口**，不用去改 08 / 42 / 43 那些散落的删除入口
- 判定：键能拆成 `mode|槽|r,c|seq` 时，在两块棋盘上都找不到该落点就删；**认不出来的键一律保留**（不敢删）
- 回归：`repro_sid` 第 6 节 —— 悬空键被清、有效键与「认不出来的键」都保留

### 4.6 剩余的收尾工作（⚠️ 本节已被 §4.55 修正，别再照原计划做）

> **2026-11-02 订正**：本节原先写着「段存储换成 sids 必须**两边一起改**
> （Python 优先读 `sids` 且兼容旧 `picked`）」—— **这个判断是错的**，已被
> **§4.55** 的勘察推翻：Python 侧读的是导出后的 `non_boss.*_chain[*].cells`
> （格子名，本来就稳定），**根本不看 `slotOrder` / `picked`**。
> 所以 `sids` 只需编辑器写、Python 一字不动（§4.55 已落地并验过真实作业集）。

**真正剩下的只有一件 —— 已做（2026-11-02）**：

| 事项 | 结果 |
| --- | --- |
| **`jobPinSteps` 身份换地基** | ✅ **已完成**：实现从「钉落点对象引用」换成「钉稳定 sid」（`jobSidOfPlacement` = 链\|槽\|r,c\|seq），对象引用只留作 sid 算不出来时的兜底。<br>**函数本身保留**（3 个调用点仍需要「变动后按身份把步骤对回落点 + 剔除失效步骤」这个能力），退役的是**它背后那套 gidx/引用身份**：现在 `gidx` 退化成「写兼容字段 `picked` 用的下标」，算错也不影响身份（`jobSegPlacements` 见到 `sids` 就按 sid 找落点）→ §4.7 边界 2「删落点后无间隔组标记滑到别人头上」从根上消失。<br>验证：11 套 `repro_*.js` 全绿 + `fuzz_drag 500×150` 0 首错。 |

### 4.7 已知边界（先记着，别当没有）

1. **同格同槽两个落点 `seq` 相同** → sid 会撞成同一个。正常数据不会出现（`jobNextSeq` 保证递增），
   但**手改 JSON** 可能造出来；真遇到时行为是「这两株被当成同一株」（勾选会一起动）。
   如果要彻底防，得在 sid 里加“同 sid 内第几个”——但那又引入位置依赖，所以**故意不做**，先记录。
2. ~~**段存储这一轮没动**，所以 `picked/noint/times` 仍是位置下标…~~
   **✅ 2026-11-02 已解决**：段里已写 `sids`（§4.55），`jobPinSteps` 的身份也换成 sid（§4.6）——
   `picked` 现在只是**兼容字段**，算错也不影响身份。「删落点后无间隔组标记滑到别人头上」不再可能。
3. ~~`waitAfter` 的键虽然也是 `jobPlacementKey`（同源），但**删落点时仍然没人清理**它~~
   **✅ 2026-11-02 已解决**：`jobPruneWaitAfter()` 在 `jobStoreSteps`（链条唯一写盘出口）里清悬空键，见 §4.57。

### 5. 下次开工前需要准备

1. 一份真实作业集文件名（我会先把它复制一份到临时位置做对读）；
2. 允许我把 `fuzz_drag` 跑到 **500 会话 × 150 操作**（约几分钟）；
3. 明确「旧格式还要不要兼容」——建议：**读旧写新**，只保留 1 个版本的兼容。

---

## 10.21 ★★ 神器链加固：jumpback 置顶 + OCR 核对 + 装完复核（2026-11-02）

> 用户原话：「核对ocr的roi在这 `[264,326,752,175]`，目的是识别看看是不是正确的文本，
> 文本字段会分行，建议使用中间的文字……文本在 `static/artifacts.json` 有记载」
> （★ 该文件 2026-12-11 已迁到 `static/data/artifact.json`，用户原话保留）
> 「`[JumpBack]定位_全局_服务器通讯中` 要在 next 最顶上，把 jumpback 和 ovr 核对都整上」

改的是 pipe 的**选神器链**（`06_endless_god_vessel/0601_endless_god_vessel.json`），
不是「局内用神器」（那是 `ga:artifact` 段 ＋ `artifactswipe` 落子动作，见 §10.5 / §10.6）。

### A. 链改成什么样（10 个节点）

```
选取神器 → 神器界面 ─┬→ 神器(TemplateMatch) → ★核对神器 ─┬→ 装备神器 → ★确认已装备 → 关闭神器界面 → 开始战斗
                     │                                    ├→ 已装备神器 ─────────┘
                     └→ 选择神器_滑动(max_hit 6) ←────────┘（核对不中 → 继续翻页）
                                          └→ ★神器_未找到 → 关闭神器界面（保持原装备）
```

| 改动 | 说明 |
| --- | --- |
| **每节点 next 首位** | `[JumpBack]定位_全局_服务器通讯中` —— loading 遮罩期任何识别都不可信，必须优先吃这一帧（`定位_全局_服务器通讯中` 是现成全局节点，见 `pos/ref_back_to_home_v1/global/global.json`） |
| **★ `无尽挑战_核对神器`（新）** | 点开卡片后 OCR 详情页描述文本，认对才装备。`roi [264,326,752,175]`；`expected` 默认 `["神器"]` = **不做核对也不卡死**，真正值由 runtime 注入 |
| **★ `无尽挑战_确认已装备`（新）** | 点完装备再认「卸下」，确认到才关界面；`max_hit 3`，认不到就重点装备，再不行落「关闭神器界面」 |
| **`选择神器_滑动` 加 `max_hit 6`** | 原来是 next 自循环 = 无限滑；滑满仍未命中就落到兜底 |
| **★ `无尽挑战_神器_未找到`（新）** | 兜底 + 播报（`focus`）「没找到目标神器，保持原装备继续」→ 关闭界面。**绝不空链** |
| `神器.next` | 从「装备神器 / 已装备神器」改成 `[JB, 核对神器]` |

**嵌套顺序原则**：`jumpback → 主路径 → 兜底`，每个 next 都必须有出路
（`check_graph.py` 那条「正向未命中不能没有后继」的规矩）。

### B. 核对文本从哪来（三步，别在 agent 里另造）

```
data/artifact.json 的 desc（唯一权威；★ 2026-12-11 前是 static/artifacts.json）
  → 35-jobset-artifact.js：jobArtifactVerifyText(name)   ← 取「中间那句」
  → 27f 导出：artifact_verify / boss_artifact_verify      ← 和 artifact_en 同套路
  → engine.py：Table.artifact_verify / boss_artifact_verify + eff_artifact_verify(is_boss)
  → runtime._inject_artifact：注入 核对神器.expected
```

★ **为什么必须导出时算**：`artifacts.json` 只在编辑器的 `static/` 下，agent 包里没有；
而 `en`（`artifact_en`）本来就是导出时现查写入，这里完全同构，不引入新依赖。

**算法三条规则**（`jobArtifactVerifyText`）：

1. 按 `，。、；：,.;:!?！？` 切句，**丢掉 <4 字的片段**；
2. 剩 1~2 句 → 全用（OCR `expected` 是「任一命中」）；剩 ≥3 句 → **只取正中那句**；
3. 一句都切不出（desc 缺失/太短）→ 回退 `["神器"]`。

> ⚠️ 规则 1 是实打实踩出来的：**「闪电神器」**的 desc 是
> 「对全场僵尸附加随机电荷，电荷能造成眩晕，**减速**，百分比减血等效果。」
> 不丢短片段的话中间句算成「减速」两个字 —— 任何界面都能命中，等于没核对。

**为什么取中间那句**：游戏里描述**分行显示**，OCR 只稳定读到中间那段。例：
desc「全场随机扔下10个罐子，罐子里会随机掉出僵尸，植物卡片和阳光。」→ 中间句「罐子里会随机掉出僵尸」。

当前 38 件神器的计算结果（抽查）：投罐＝`罐子里会随机掉出僵尸`、闪电＝`电荷能造成眩晕`、
葫芦＝`将全场指定体型僵尸吸入葫芦中秒杀`、相机＝`使用相机完成拍照 | 使用相片完成植物回溯`。

### C. 三个必须守住的坑

| 坑 | 为什么 | 现在怎么治 |
| --- | --- | --- |
| **`max_hit` 是整个任务累计的** | 无尽里每关都可能换神器 → 不清零的话**第二关滑动节点就已被耗尽**，表现为「神器在后面页却怎么也不翻页」 | `runtime._clear_artifact_hits()`：每次真正进链前 `context.clear_hit_count()`（老 maafw 没这方法就静默跳过）。同款解法见 `agent/create_yard_hits.py` |
| **核对节点的 `expected` 是新晋 runtime 管辖字段** | §10.5 快照原则：runtime 改过的字段必须能在还原时写回 pipe 原值 | 新增常量 `_ARTIFACT_VERIFY_ORIG = {"expected": ["神器"]}`，`selfcheck` §13 拿它跟 pipe 实值比对 |
| **不能为了「兜底」去改 `选取神器` 的识别字段** | 旧版「神器没变就改 DirectHit」曾被回退；`选取神器` 至今零 runtime 管辖 | 本次只改它的 `next`（pipe 自身），`selfcheck` 仍断言它 `recognition==OCR`、`action==Click` |

### D. runtime 改动（`agent/jobset/runtime.py`）

```python
NODE_ARTIFACT_VERIFY = "无尽挑战_核对神器"
_ARTIFACT_VERIFY_ORIG = {"expected": ["神器"]}
_ARTIFACT_HIT_NODES = ("无尽挑战_选择神器_滑动", "无尽挑战_确认已装备")
NODE_JUMPBACK_COMM = "定位_全局_服务器通讯中";  JB_COMM = "[JumpBack]" + NODE_JUMPBACK_COMM
```

`_inject_artifact` 的「要换」分支多两件事：注入 `核对神器.expected`、清 max_hit。
没配核对文本时**只提醒一次**（`_STATE["artifact_verify_warned"]` 去重，避免每关刷屏）。

> ★★ **2026-11-25 修正（用户决定，重要）**：`核对神器.expected` 改成
> **「表里配了核对文本才注入，没配就完全不碰这个字段」**。
> 原来的兜底 `["神器"]` 是错的：**有些神器的详情页 OCR 文本里根本不含「神器」二字**
> —— 按「神器」去核对必然认不到 → 核对节点失败 → 整条神器链卡死。
> 配套改动：
> ① pipe 侧 `0601_endless_god_vessel.json` 的 `无尽挑战_核对神器` **删掉 `expected`**
>    （用户亲手删的，别再加回去）；
> ② `_ARTIFACT_VERIFY_ORIG` 改成空 `{}`（该字段不再纳入快照还原）；
> ③ selfcheck 两条断言改成「快照为空 且 pipe 不写死」「没核对文本时不注入 expected」。
> ⚠️ 谁要把 `expected` 加回 pipe 或还原兜底，会直接把这个 bug 带回来。

**2026-12-12 补充**　首次未配置核对文本时仍保持原状。若本任务曾写入文本，
切到无文本的神器时，`runtime.py` 只撤销它自己写的值，恢复写入前的文本或空列表。
动态记录保存在 `_STATE["artifact_verify_original"]`，管线与静态快照继续留空。

### E. 门禁（`selfcheck.py` §13 新增 7 条，全绿）

- 8 个链节点 `next[0]` 都是 `JB_COMM`（漏一个就红 ← 防回退）
- `核对神器`：**快照为空 且 pipe 不再写死 expected**（2026-11-25 改，见上）
- `核对神器.roi == [264,326,752,175]`
- `神器.next` 末位 = `核对神器`
- `滑动` / `确认已装备` 都有 `max_hit`
- 兜底 `神器_未找到` 存在且 next 回 `关闭神器界面`、且 `滑动.next` 末位是它
- `eff_artifact_verify`：旧作业集无字段→空；去空去重保序；boss 空→沿用普通关

另外跑过：`check_resource.py assets\resource` ✅、`check_graph.py`（仍只有那 10 个预存在空 next）✅、
编辑器 11 套 `repro_*.js` ✅、`fuzz_drag 200×100` ✅。

### F. ⚠️ 未验证 / 待实测（真机跑了才知道）

> **2026-11-02 用户实测反馈：下面 5 条「基本上都测了，没啥问题」。**
> 保留原文备查（这些坑在**新增神器 / 改文案 / 加卡片**时会再次出现）：
> ①`artifacts.json` 是手抄的 → 以后加新神器仍要顺手核对 desc 与游戏文案；
> ② 长句折行 → 若将来某件神器文案更长，再给算法加「超 10 字追加中心切片」；
> ③ 全局「服务器通讯中」含单字「服」的误命中 → 真抖动就新建严格版节点；
> ④ 局内两个开关与开局前是否同一处；⑤ 编队满 8 + 作业集只写 3 株时占位填充会不会乱点。

1. **`artifacts.json` 的 `desc` 与游戏内实际文案是否一致** —— 对不上的神器会一直认不到，
   表现为走「神器_未找到」兜底（保持原装备开打，不换）。逐条实测后可能要校正 desc。
2. **长句可能被折行切断**（棱镜塔 17 字、全息 18 字）。若实测认不到，再给
   `jobArtifactVerifyText` 加一条「超 10 字追加中心 6 字切片」的规则。
3. **`定位_全局_服务器通讯中` 的 expected 含单字「服」** —— 在「选择你的神器」这种文字密集
   界面有误命中风险（一旦误命中会一直 JumpBack）。若实测抖动，就新建严格版节点
   （roi 限屏幕中央 + 只留「服务器通讯中/更新数据」）给这条链专用。

> **生效方式**：改的是 pipe → **重启 MAA 或重载资源**；编辑器 JS 改动 Ctrl+F5。
> 作业集必须**重新保存一次**才会带上 `artifact_verify`（旧作业集没有该字段 = 不核对但也不卡死）。

---

## 10.22 ★★ 编队植物补位：编队选完再切回植物界面补满 8 格（2026-11-02）

> 需求原话：「使用编队时检测到植物不全时切回去补位（正赛植物没满开不了）」
> 口径确认：「植物不全，这个表的植物不足 8 个并且使用编队模式的时候就是不全」
> 「**先去使用编队，然后编队选完后再切回植物界面补**」「训练和正赛一致」
> 「**每次切换表的时候都检查一次**」

### A. 关键点：**串联，不是替换编队**

```
清空卡牌 → 切换编队(点配队) → 过滤编队颜色 → 确认在编队界面
        → 无尽_选择编队（SelectPlants 编队选择，注入目标编队 N）
        → ★ 无尽挑战_植物补位_返回（点回「植物」页签）
        → ★ 无尽挑战_植物补位（SelectPlants：0 植物 + 占位填充）
        → (选取神器?) → 开始战斗
```

编队**照常选**，选完再补一刀把空槽填满 —— 编队功能不受影响。
（早期我把这条理解成「植物 <8 就放弃编队」，是错的；`plants: []` 的纯编队表也因此不会被误判。）

### B. 判定（纯数据，零识别）

```python
def _need_plant_fill(table, is_boss) -> bool:
    # ★ 2026-12-06 修正：数「本关别实际在用的槽位」= table.eff_slots(is_boss)
    #   （普通关 = slots；boss 关 = slots 叠加 bossSlots 覆盖层），满 8 个就不补
    n = _slot_plant_count(table, is_boss)   # 内部就是 len(eff_slots 里有名字的)
    if n < 0:                               # 自测桩 / 旧 Table
        return False
    return n < PLANT_SLOT_COUNT             # = 8
```

> ⚠️ **2026-11-25 事故记录（别再犯）**：原来读的是 `eff_plants()`，也就是
> `lineup.plants`（**选卡列表**）。但用编队时 `lineup.plants` 本来就是空的
> （植物由游戏内编队提供），而用户实际填的 8 个植物在 **`slots`（槽位棋盘）** 里
> —— 于是「槽位明明满 8 个」被判成「不足 8」→ 每关都白跑一趟补位。
> 实测数据：表2 `lineup.plants=[]`、`slots=8 个`（宇宙蘑菇/暗影荚兰/暗影豌豆/…）。
> 同一天还试过「OCR 数卡槽」，实测完全不可靠（读 3 块全是「虎头菇」、只落 1 格），
> **已全部回退** —— 判据只能来自作业集字段，不能来自运行时识别。

- **只用作业集字段**，不看游戏画面（正赛只要求「卡槽满 8 格」，槽位棋盘配了几格是已知的）

> ★ **2026-12-06 再修正（隐患 R1）**：判据从「`table.slots`」改成「`table.eff_slots(is_boss)`」——
>   boss 关要叠加编辑器导出的 **`bossSlots` 稀疏覆盖层**（没写的键 = 沿用普通关同槽，
>   `null` = 已删除）。引擎原来**完全没读 `bossSlots`**，于是 boss 关永远数的是普通关槽位：
>   该补的不补（卡槽不满，正赛开不了）／不该补的白跑一趟补位。
>   实测 `pvz_20261007_222722.json`：表 1~3 都是 `slots=8` + `bossSlots={6:电能豌豆,7:超级机枪射手}`，
>   `eff_slots(True)` 合并后仍是 8 格 —— 以前这份覆盖数据在 Python 侧是不存在的。
>   selfcheck 补了 3 条断言（boss 删格要补 / boss 换株不补 / 普通关不串味）。

- **与编队模式无关**：只要槽位满 8 就不补（用户原话：「和编队没关系，只要满 8 个就不补」）
- **正赛 / 训练一致**，不分开判（与神器闸门那种「分开判」不同）
- ★ 判定放在 `_inject_artifact` 里 → 该函数是**所有换表路径的必经点**
  （`_apply_table` → `_inject_lineup` → `_inject_artifact`；预热 `force=True` 也走它），
  所以天然满足「每次切换表都检查一次」。命中时播报一次（同表+同关别只播一次）。

### C. pipe 侧（用户 2026-11-02 亲自写的两个节点，在 `02_endless_plant_choose_ref.json`）

| 节点 | 识别 / 动作 | next |
| --- | --- | --- |
| `无尽挑战_植物补位_返回` | OCR `["植物"]`，`roi [729,96,79,601]`，Click，`post_delay 2000` | `[无尽挑战_植物补位]` |
| `无尽挑战_植物补位` | Custom `SelectPlants`，param `{选后回顶: true, 占位填充: true}`（**不给植物列表** = 不选具体卡，直接占位填满） | `[无尽挑战_选取植物_开始战斗]`（runtime 会按神器需求改写） |

> 「植物列表为空 → 跳过选卡、滑回顶部、依次点填充位」是 SelectPlants **现成能力**
> （`custom_select_plant.py` L475 那条注释就是为它写的），所以补位不用改 agent 选卡代码。

### D. runtime 侧（`_inject_artifact`，唯一写 `无尽_选择编队.next` 的地方）

| 场景 | `无尽_选择编队.next` | `无尽挑战_植物补位.next` |
| --- | --- | --- |
| 不补位 + 不换神器 | `[开始战斗]`（`_SQUAD_PICK_NEXT_ORIG`，原样） | `[开始战斗]`（`_FILL_NEXT_ORIG`） |
| 不补位 + 换神器 | `[选取神器]` | `[选取神器]` |
| **补位** + 不换神器 | **`[植物补位_返回]`** | `[开始战斗]` |
| **补位** + 换神器 | **`[植物补位_返回]`** | `[选取神器]` |

- **为什么补位节点的 next 也归 runtime**：`植物补位.next` 在 pipe 里写死 `[开始战斗]`，
  若不接管，「编队 + 补位 + 换神器」三者同时发生时会**绕过神器**。
- 新常量：`NODE_FILL_RETURN` / `NODE_FILL` / `_FILL_NEXT_ORIG` / `PLANT_SLOT_COUNT = 8`。
- 顺序固定为 **先补位、后神器**（对齐骨架 `选卡 → 神器 → 开始战斗`）。

### E. 门禁（`selfcheck.py` §13 新增 9 条，全绿）

`_FILL_NEXT_ORIG` 与 pipe 一致 / 返回节点点「植物」页签且接补位节点 /
补位节点是 SelectPlants + 占位填充且不给植物列表 /
`_need_plant_fill` 三态（编队+3 要补、编队+8 不补、无编队不补）/
补位注入两态（编队终点、补位终点）/ 补位+神器组合两态（神器不被绕过、先补位后神器）。

### F. 注意

- **卡槽满 8 后不换阵容就跳过选卡**：下一关阵容签名相同 → 骨架直跳开始战斗，
  卡槽保持上一关那 8 格（本来是满的），**不需要每关都补**。
- 旧作业集没有 `squad` → `eff_squad` 为 None → 永远不补位，行为与改动前一字不差。
- 生效：runtime 改动要**重启 agent/MAA**；pipe 改动要**重载资源**。

## 10.23 ★★ 失败后选项搬进网页（每张表单独设，2026-11-02）

> 用户需求：「要不尝试把 maa option 里面的失败后选项改到网页的 option 里面？」
> 后续定稿：「就留一个失败后选项在网页上，**每个表单独设置**失败后选项」

### A. 为什么这件事很便宜（机制真相）

MAA option「失败后选项」（`task/endless_ref/endless_ref.json`）做的**唯一**一件事，就是给
`无尽挑战_提示_返回地图` 写 `pipeline_override`：

| GUI 选项 | 生效的覆盖 |
| --- | --- |
| 停止任务（默认） | `next = []`（pipe 原值） |
| 重置后继续打 | `next = ["无尽挑战_方案1_失败后重置"]` + `focus` |
| 继续挑战 | `next = ["无尽挑战_方案2_失败后继续"]` + `focus` |

**所以 runtime 用同一招就能接管**：运行时 `override_pipeline` 发生在 GUI option 之后 → **后盖赢**。
不用改 interface、不用改 GUI，「作业集这张表 > MAA 全局选项」。

### B. 数据与 UI

| 项 | 内容 |
| --- | --- |
| 字段 | **表级** `t.failAfter`（`stop` 默认 / `reset` / `continue`），导出成表里的 `fail_after` |
| 默认 | **`stop`** —— 注入 `next=[]`，与 pipe 原值一致 → 旧作业集行为不变 |
| UI | **阵容表表单行** `#tfFailAfter`（挨着「boss 关」下拉，不新开按钮）；回填 `jobFillForm`、写回 `jobSyncForm` |
| 归一化 | `jobNormFailAfter()`（`20-jobset-core.js`）：非法值 / 中文显示名 / `''` / `undefined` **一律 → `stop`** |
| ★ 没有「跟随全局」这一档 | 2026-11-02 用户定稿：他**自己把 MAA 里那个 option 删掉了**，默认改由网页定。所以 runtime **每次都注入**三档之一，绝不"不碰"（否则那个节点会被上一张表的值粘住） |

### C. runtime（`_inject_fail_after`，在 `_inject_lineup` 里每关调用）

```python
NODE_FAIL_BACK = "无尽挑战_提示_返回地图"
_FAIL_BACK_ORIG = {"next": [], "focus": "恭喜你！无尽坠机了！"}   # pipe 原值（快照）
FAIL_BACK_PLANS = {"stop": ([], …), "reset": (["方案1"], …), "continue": (["方案2"], …)}
```

两条行为：

1. **每次都注入**（`want` 归一到三档，缺省 stop），`next` + `focus` 一起写。
2. **幂等**：`_STATE["fail_after"]` 记住上次注入的值，同一张表再调**一个 override 都不写**
   （所以只有换表时才真正动 pipeline、不刷日志）。

`_STATE["fail_after"]` 在 `JobSetLoad` 的重置块里一起清空（新任务重新注入）。

### D. 门禁

- `selfcheck.py` §13 新增 6 条：快照与 pipe 一致 / 三个方案节点名真实存在 /
  配了 reset 就接方案1 且 focus 跟着换 / 幂等 / 换到没配的表按默认 stop 注入 /
  首次也照样注入 stop / `Table` 层非法值归一成 stop
- `repro_undo_boss.js` D 节 5 条：新建表默认 `stop` / 三个合法值原样 /
  空串·非法值·中文名 → `stop` / `undefined`·`null` → `stop` / **两张表各自独立互不覆盖**

> ⚠️ 「失败**计数**」现在不做 —— 它原本是给「特殊表」当触发条件用的，而特殊表已在
> 2026-11-02 彻底删除（见 §10.10-B 的说明）。这里只负责**失败后怎么做**，不计数。
> ⚠️ 你删掉 MAA 那个 option 之后，`无尽挑战_提示_返回地图` 的 next 会回落到 pipe 原值 `[]`；
> runtime 默认注入的也是 `[]`，所以**删与不删行为一致**，不用担心顺序。

---

## 10.24 ★★ 重开换表（表级 onRestart，2026-11-02）

**2026-12-12 更新**　网页的 `20–21`、`23`、`28`、`34`、`47` 与
`agent/jobset/engine.py` 统一按关选表范围。被重开引用的表仅在换入时参与。
若全部表都被引用，则用全部表计算覆盖并选表，保留原表编号。旧表加载时保留 boss 独立空阵容。

`compile.py` 的 `route_restart` 会修正旧 v3 的部分收尾去向，再跑单次不会多计一次重开。
若旧的 0 圈作业缺少本表循环动作，或入口同时接了收尾和末波检测，须在新版编辑器重新保存。
运行时不会沿用上一表的动作。`pvz.py` 和 `pvz_android.py` 同步兼容带 BOM 的存档，
并拒绝以空值误覆盖或删除存档。回归覆盖见 `selfcheck.py`、`repro_copy_scope.js`、
`repro_dirty.js` 和 `repro_undo_boss.js`。

> 用户原话：「使用 n 表重开 n 次后，可以选择使用特殊表，特殊表如果有重开，如果设定了上面的条件，
> 也会一直重开到切换表。例如我在第10关一直重开至3次，切换表b，表b重开3次切换表c，一直打到11关，切回原来的表」
> 追加口径：「被别的表引用就算特殊表」「fail 暂时不支持」「切表时按表b的计数重新数」
> 「不要加上限，让用户自己改」「删掉时给红色提示且不让保存」

### A. 数据：**表级一个字段**，没有独立的「特殊表」实体

```jsonc
"tables": [
  { "from_level": 1, "to_level": 50, "on_restart": {"count": 3, "to": 3} },   // 表1 -> 表3
  { "from_level": 50, "to_level": null },                                     // 表2 普通
  { "from_level": 1, "to_level": null, "on_restart": {"count": 2, "to": 4} }, // 表3(特殊) -> 表4
  { "from_level": 1, "to_level": null }                                       // 表4(特殊)
]
```

- `count` = 本关重开满几次；`to` = 切到第几张表（1 起）；任一为 0 = 不切换
- **被引用即特殊表**：`engine` 派生 `t.is_special`，文件里**不写** special 标记
- `count` 夹 1..9999；`to` 自引用 / 越界 / 非法 -> 0

### B. 选表分池（engine）

- `referenced = {t.on_restart["to"] ...}` -> `t.is_special` -> `self.level_tables`（普通表池）
- `pick_table(lv)` **只在 `level_tables` 里选**；`layered` 铺满校验也只看它
- ⚠️ **不再 sort `self.tables`**（只 sort `level_tables`）：全仓大量 `js.tables[t.index]`
  依赖「下标 == index」，重排会错位（本轮踩过）

### C. 运行时状态机（runtime）

```python
_STATE["special"] = {"lv": 10, "active": 3, "chain": [1], "restart": 0}
```

- **重开信号（2026-12-06 定稿：全仓只有**一个**计数点）**：
  · **唯一计数动作**为 `JobSetRestartTick`。无换表配置时，进局节点执行单次链，
    再进 `无尽挑战_重开计数(_boss)`。参与重开换表的来源和目标表在进局节点执行计数，
    下一站由 `无尽局内_单次种植` 或 `无尽局内_BOSS关种植` 执行生效表的单次链。
    ⚠️ **接线由 `compile.build_fight_override` 注入**，不是 pipe 里写的 ——
    `进入到局内.next` 每次都会被 compiled 整体覆盖，**在 pipe 里接 next 会被冲掉**
    （2026-12-06 踩过：计数节点根本走不到）。`02_endless_plant_choose_ref.json` 里
    那两个计数节点只是**壳**（名字/默认 next 由 pipe 提供，接线由编译层负责）。
  · **收尾重开不再单独计数**：`无尽挑战_收尾重开.next` 现在直接回
    `["通用_重开_暂停", "无尽局内_继续挑战"]`（那条路最后也会回到「进入到局内」，
    两处都接 = 同一次重开计两次）。`无尽挑战_重开计数_收尾` 节点保留但**不再接线**。
  · **旧的兜底已删除**：`JobSetFight` 里的 `_special_on_fight_enter`（2 秒时间窗猜
    「是不是同一次进关」）整段移除 —— 它有两个方向的错：
    单次链跑超过 2 秒 -> 后面那次被**误判成重开**（多记）；
    真在 2 秒内又重开 -> 被**吞掉**（少记）。现在靠 pipe 必经点，不猜时间。
  ⚠️ **绝不能用关卡号判「过关 vs 重开」**：训练模式下失败也会点「继续训练」
  把关卡号 +1，两者根本分不开 —— 实测日志 `无尽挑战_收尾重开` 出现 **432 次**、
  计数却 **0 次**，这就是「一直重开、永不切表」的真正原因（踩过两次）
  ⚠️ 普通关没有经过 `JobSetStage`，只有 Boss 校正有这一步，进关计数不能挂在那里。
- `_pick_table(js, lv, is_boss)` 是**唯一选表入口**（原来 6 处 `js.pick_table` 全收口）；
  `active` 有值就直接返回那张表 -> 顺带**豁免 `covers` 检查**（特殊表常故意越界救场）
- 命中：`chain.append(当前表)`（**只记录轨迹，不防回头**）、`active = to`、`restart = 0`（**切表清零**）
- ★ **允许切回已经用过的表**（2026-11-02 用户定）：原先禁止「回头」导致
  「表2 重开 N 次 -> 切回表1」被拦死，表现为**一直重开、永远切不回去**。不设总次数上限、不防回头
- ★ **自己造成的重开不计数**。换阵容前设置 `_STATE["self_restart"] = True`，
  由 `JobSetRestartTick` 读取并清除，首次进关和过关时也会清除。换阵子任务失败时撤销标记。
- `compile.route_restart` 也适配旧 v3 编译块。达到重开阈值时，同阵容直接执行新表单次链。
  不同阵容时临时把单次链入口接到收尾重开，沿现有回跳重新选卡。再次进局恢复单次链和
  收尾重开开关，自动换阵这一次不计数。框架拒绝写入则回退本次重开计数和切表记录。
  这两个分支已做离线接线测试，游戏内换卡时机待实机验证。
- 过关时清空重开记录，按新关卡选表。自动计数回落到新一轮时，清除上一轮的阵容、锁表和圈数。
- `_special_state(lv, create=False)` 是只读查询（预热/局外预判拿「下一关」来问，
  在那里重建会把切好的链清掉 —— 本轮踩过）

### D. 编辑器

| 位置 | 改动 |
| --- | --- |
| `20` | `jobNewTable` 默认 `onRestart:{count:0,to:0}`；`jobNormOnRestart` / `jobTablesReferencing` / `jobTableIsSpecial` / `jobValidateOnRestart` |
| `27f` | 每表导出 `on_restart`；**保存前跑校验，不通过就红字拦下不保存**（用 setStatus，不弹系统窗 - 有预算上限） |
| `28` | 读回归一化 `t.onRestart` |
| `23` + `index.html` | ★ **收尾参数面板（🚩，棋盘下侧）也加了「重开换表」**：**两选一** ——「不换表」/「重开 n 次后换表」；**选了后者才出现**次数（**最低 1**，填 0 自动抬到 1）+ 目标表下拉（不含自己）。放在这儿是因为「收尾超时后动作 = 重开」正是重开的主要来源之一；与总览同一份数据（`t.onRestart`），两边实时同步 |
| `47` 总览 | 卡头 `特殊表 · 被表X 引用`；「重开换表」行同样是**两选一**（不换表 / 重开 n 次后换表），选了才出次数与目标表 |

**保存校验两条**：① 悬空引用（`to` 指向不存在的表）② **普通表起始关卡撞车**
（仅非图层模式；专门抓「特殊表失去引用后变回普通表」）。
> `34-jobset-layout.js` 的「布局配置」可以删表和调层。被其他表引用的目标须先解除引用，调整表序后重算目标编号。
> 表序变化会重置棋盘撤销栈，布局弹窗内的 Ctrl+Z 可恢复表序和引用。整表复制若会让当前表指向自己，保留目标表原有的换表设置。

### E. 门禁

- `selfcheck` §13 新增 9 条：派生身份 / level_tables / pick_table 跳过 / 归一化 /
  3 次命中 / 命中后返回特殊表 / 链式接力 / 换关失效
- `repro_undo_boss` F 节新增 10 条：归一化 / 引用查询 / 派生 / 悬空拦截 / 撞车拦截 /
  自引用置 0 / 改次数生效

## 10.25 ★★ 有机前端：可选皮肤（默认经典 · 切换后刷新生效）（2026-12-05）

> 需求原话：「保留本地仓库的设计，希望保留成可选项，让用户自由选择优化版和这一版本的前端」
> 「刷新生效，默认就是经典风格」
> 「初次载入看完教学后，可以自由选择使用那套前端」

### A. 一句话

**数据层一行没动**：同一份 `index.html`、同一份作业集 JSON、同一套 `/list_jobs` `/save_job`，
只是多了一层「可选皮肤」——**经典**（原界面，默认）与**有机**（新视觉/交互层）二选一。

> ⚠️ 有机层**不能**做成"第二个 HTML"：它没有自己的 DOM，全靠包裹
> `#gridEarly / #jobSlots / #plantGrid / #seqChains / #colBoard` 这些既有节点。
> 所以只能是"同一份页面 + 可开关的一层"。

### B. 两个入口 / 存储 / 生效方式

| 项 | 说明 |
| --- | --- |
| **教学看完弹一次** | `36` 在两个完成点（交互指引「完成」/ 静态课题「看完了」）调 `jobGuideDone()` → 派 `job-guide-done` → `18-frontend-ask.js` 弹底部横条（经典 / 有机） |
| **常驻入口** | `⚙ 高级设置 → 前端外观`（`#jobFrontendSel`，`31` 的弹窗里一行下拉） |
| **工具栏快捷开关** | `📋 总览` 右边那颗 `#jobFrontendBtn`：标签恒为「`🌿 界面：`当前那套」，点一下切另一套；有机态挂 `.jf-organic` 淡绿底。与上面两处**同一份数据**，`29` 的 `jobInit` 里 `jobFrontendBindToolbar()` 绑定（幂等，`jobInit` 多次调用不会重复挂） |
| **存储** | `localStorage['jobFrontend']` = `classic` / `organic`；`['jobFrontendAsked']` = 问过没有。**只是本机 UI 偏好，不进作业集 JSON、不调 `jobSaveLocal`** |
| **生效** | **自动刷新**：三个入口都调 `17` 的 `jobFrontendCommit()`（存偏好 → 状态栏提示 → 160ms 后 `location.reload()`）。有机层是启动时"装配"的（包全局函数 / 搬 `#seqChains` / 换手机壳），所以只能整页重来；**切换后必须刷新**这件事已经由代码代劳，用户不用再按 Ctrl+F5。若此时有未保存改动，`45` 的 `beforeunload` 会拦一下 —— 取消就停在原页，横条里还有「立即刷新」兜底。`?ui=` 覆盖期间只写存储、不刷新（刷了也还是覆盖值） |
| **调试覆盖** | `?ui=organic` / `?ui=classic`：只影响本次打开，**不读也不写**存储；此时首次提示也不弹 |
| **默认** | `classic`（2026-12-05 用户定） |

### C. 文件与加载顺序

```
16-jobset-reserved → 17-frontend-mode → 18-frontend-ask → 06 … 43 → 44 → 45 → 47
                    → 48-organic-core → 49-organic-sequence → 50-organic-loader → 51-organic-mobile
```

| 文件 | 作用 | 关键约束 |
| --- | --- | --- |
| `17-frontend-mode.js` | 判据唯一出口：`jobFrontendMode()` / `jobFrontendIsOrganic()` / `jobFrontendSet()` / `jobFrontendApplyCss()` | 必须 **16 之后、20 之前**：`44` 与 `48~51` 都要读它 |
| `18-frontend-ask.js` | 首次「选哪套界面」横条（只由教学完成事件触发）＋ 工具栏快捷开关的标签同步/绑定 | 只写 localStorage；创建 DOM 用 `createElement`（可被测试看见） |
| `48-organic-core.js` | 切表标尺/残影、删表碎裂、作业集「标本展」、植物样本轮盘、动效开关 | 建 `window.OB`；`48` 必须最先加载 |
| `49-organic-sequence.js` | 顺序链星体舞台（左链表 + 右 three.js 轨道） | 旧 `#seqDrawer` 被 `organic.css` 关掉，`#seqChains` 搬进「批量台账」 |
| `50-organic-loader.js` | 5 种载入动画（world/plant/chain/outer/layout） | 纯覆盖层，点一下跳过 |
| `51-organic-mobile.js` | 手机三屏壳（顶栏 + 工具坞 + 擦除模式） | **与 `44` 互斥** |
| `css/organic.css` | 有机层全部样式（含 `#seqDrawer{display:none}`） | **只准由 `17` 注入**，不许进 `index.html` 的 `<link>` |
| `vendor/three.min.js` | three.js r160（MIT，669KB） | 懒加载；缺失只少 3D，不影响功能 |

### D. 门控写法（每个有机文件首行）

```js
(function () {
'use strict';
if (typeof jobFrontendIsOrganic !== 'function' || !jobFrontendIsOrganic()) return;
```

`44` 是**反向**的（同一行判真就 `return`）。`typeof` 兜底是为了单元测试单独加载某文件时不炸。

### E. 有机层做了什么（7 个交互范式，全部转调原函数）

| # | 经典 | 有机 |
| --- | --- | --- |
| 1 | 右缘抽屉 `#seqDrawer` + 勾选批量栏 | 全屏「星体舞台」：左三段链表（单次→循环→收尾），右 three.js 轨道演示；旧 `#seqChains` DOM 搬进「批量台账」保留全部原能力 |
| 2 | 链条拖拽 = HTML5 `draggable`（触屏废） | **Pointer Events** 手写（鼠标/触屏同一套，触屏只有拖柄起拖） |
| 3 | 植物选择器 = 网格 + 右侧「替换指定表」 | 多一个「◎ 轮盘」模式（16 格环形）；「装入槽位」= 转调原卡片 click（查重/替换/boss 固化全保留） |
| 4 | 作业集弹窗 = 列表 + 页脚 | 左栏 SVG「标本展」+ 右栏当前作业集 8 槽×6 表缩略 + 拖拽导入 |
| 5 | 切表 = tab 点一下 | 标尺 `#obRuler` + 旧棋盘残影退场 + 扫描线 + 新棋盘逐格入场 |
| 6 | 删表 = 直接删 | 棋盘碎裂（面板画进 canvas 当贴图 + three.js 三角崩落），布局弹窗让位 900ms |
| 7 | 手机 = 四屏 + 表条 + 快选条 + 「?」 | 三屏（棋盘/顺序/作业集）+ 顶栏（切表/撤销）+ 底部工具坞 + **擦除模式** |

> ★ 数据写入口**全部**是原函数：`jobApplyDrop / jobMoveStepsToChain / jobDeleteStep /
> jobOpenStepCfg / jobInsertWaitAfter / jobSaveLocal / jobCycleTable / undoBoard …`。
> 有机层里"第二套界面"是**渲染器**，不是第二套排序/写盘逻辑（AGENTS 铁律 9）。

### F. 从离线版剥离了什么（用户要求保留本地仓库设计）

| 离线版的件 | 处理 |
| --- | --- |
| `window.fetch` 模拟（13 个接口） | **不搬** —— 会把 `/list_jobs` `/load_job` 变成空/404，等于砍掉服务端作业集库 |
| `jobSave` 改成浏览器下载、`jobPickLabel` 改「导入/导出」 | **不搬** —— 保存仍走 `/save_job` 写包外 jobs 目录 |
| 离线横幅、隐藏 `#jobSelect` | **不搬** |
| `28 / 36 / 45 / 47` 里 9 行「导出」文案 | **不搬**（保留「💾 保存此作业集」口径） |
| `36` 的 `targetSel: '#seqDrawer'` 改动 | **不 fork 36**：`49` 在有机模式运行时把这两步的锚点/文案改掉 |
| 22.9MB 单文件（21.5MB base64 资源） | 不进仓库；资源仍从 `/static/...` 取 |

### G. 五个必须守住的地方（都踩过/都有断言）

1. **`organic.css` 绝不许进 `index.html`**：一旦写成 `<link>`，经典模式也会吃到
   `#seqDrawer{display:none}`、`body{background:…}` 这些覆盖 ——「经典零变化」当场没了。
   `repro_registry` §10 断言 `index.html` 里没有它。
2. **两套手机壳互斥**：`44` 与 `51` 都写 `body.m-app`、都包 `setStatus`、都重建 `#mNav`。
   门控必须一正一反；`repro_organic` §3 两头都测（有机时 44 不定义 `jobMobileDiag`）。
3. **`three.js` 不内嵌 + 必须能降级**：`48` 在 load 后异步拉 `vendor/three.min.js`；
   没有它时 ① 删表直接走原删除 ② 星体舞台显示 `organic.css` 里那条「没有 WebGL」提示，
   左侧链表/拖拽照常。`webglOK()` 必须**现算**（不能在 48 加载时算一次然后缓存）。
4. **`#orbStage` 登记是静态的**：写在 `27e` 的 `JOB_MODAL_SELECTORS` 里，
   **不许**在 `49` 里 `push`（运行时 push 的门禁扫不到，等于没登记）。
5. **`#seqChains` 只有一处 DOM**：`49` 把它 `appendChild` 进舞台台账 ——
   原来的 `jobRenderSeqChains()` 仍按 id 找到它，所以勾选/无间隔组/批量参数一条都不用重写。
   别为了"干净"复制一份 DOM。
6. **全屏层要清点经典 chrome 的 fixed 元素**（2026-12-06 用户实报）：舞台右上角的
   「批量台账」被 `#shutdownWrap`（`position:fixed` + `z-index:10100`，div 透明但带 22px
   悬停热区）压住 —— 按钮点不到、悬停还浮出红「✕ 关闭后台」。
   修法：`base.css` 里 `body.ob-seq #shutdownWrap{display:none}`（用「类 + id」压过
   `#shutdownWrap` 的 id 规则，不靠感叹号）。以后再加全屏层，先 grep 一遍
   `position: fixed` + 高 `z-index` 的经典元素。

### H. 门禁

```powershell
cd game_assist_tools\endless_setup
node --check static\js\17-frontend-mode.js ; node --check static\js\18-frontend-ask.js
node --check static\js\48-organic-core.js ; node --check static\js\49-organic-sequence.js
node --check static\js\50-organic-loader.js ; node --check static\js\51-organic-mobile.js
node tests\repro_organic.js        # 门控 / 装配 / 手机壳互斥 / 首次提示 / 工具栏开关（6 节 50+ 条）
node tests\repro_registry.js       # §7 多一条 organic.css !important ≤ 121（冻结，只准降）
                                   # §10 门控 / 分层 / 隐式 DOM 契约
```

`repro_registry` §7 现在是 **4 条预算**：`index.html` 行内 ≤66、`base.css` `!important` ≤46、
**`organic.css` `!important` ≤121（新，冻结）**、原生弹窗 ≤16。
`121` 是整段搬来时的实测值 —— 这条预算的用意是"**新代码别再往里加**"，不是"新文件随便写"。

### I. 验证（2026-12-05）

- 54 个 JS `node --check` 全过；**13 套** `repro_*.js` 全过；`fuzz_drag 200×100` → 0 会话首错。
- `organic.css` 与来源块**逐行比对 0 差异**（356 行）；`vendor/three.min.js` 669,912 字节、语法通过。
- 四个有机文件与来源块对比：差异**只有**注释头 + 门控 + 下述三处有意改动
  （`48` 的 `hasWebGL→webglOK`/`loadThree`、`49` 的静态登记与教程补丁）。
- ⚠️ **外观/动画/3D 本环境无法验证**（§7 无头浏览器跑不了）：
  必须你 Ctrl+F5 切一次、手机真机或 DevTools 手机模拟看一眼。
  `?ui=organic` 可以不改设置直接对比两版。

### J. 没做 / 下一步

- **补给卡排序**仍只有拖拽（`25` 的扇子布局特殊，有机层没动它）。
- 有机层的 Pointer Events 只覆盖**链条**，布局涂抹 / 补给卡 / 格内方块仍走 HTML5 拖拽。
- `44`（经典手机壳）里那 130 行 `#mTableBar / #mSlotStrip` 样式**保留**——
  经典模式还要用；不要因为"有机层不用"就删掉。

---

## 10.26 ★★ 选项覆盖协议（写进文档的约定，不靠兜底脚本）（2026-12-06）

> 用户原话：「这个可以删，这应该写在交接文档默认的约定协议，而不是通过这种兜底手段来保证没问题」

### A. 框架事实（一切规矩的来源）

MAA 的 option 会合是**逐字段赋值**，而 `custom_action_param` 是**一个整体对象**：

```
管道默认        { "重置": true }
某 option 写入  { "作业集代码": "xxx" }        ← 不是合并，是**整块替换**
结果            { "作业集代码": "xxx" }        ← 「重置」「起始关卡」一起消失
```

**比喻**：这个口袋里只放一张纸，谁贴新纸旧纸就整张扔，不是"在纸上补两行"。

### B. 三条约定（违反 → 静默错，不报错）

1. **同一个节点的 `custom_action_param` 只允许一个 option 写者。**
   （不同字段互不影响：写 `.next` 不会碰 `.custom_action_param`。）
2. **改 `custom_action_param` 时，必须把 pipe 里该节点的静态键带全。**
   漏一个 = 那个键静默消失（典型：漏写 `重置` → 新任务不清状态）。
3. **想改识别行为（roi / template / expected / next）请改对应字段，别整块重写参数。**

### C. 当前作业集的写者分布（核对过，2026-12-06）

| 节点 | 字段 | 唯一写者 | 备注 |
| --- | --- | --- | --- |
| `无尽挑战_加载作业集代码` | `custom_action_param` | `无尽_起始关卡`（`{重置:true, 起始关卡}`；管道默认也是 `{重置:true}`） | 同值，不丢 |
| `无尽挑战_加载作业集代码` | `next` | `何处开启 = 主界面` | **故意**换掉默认 4 项（主界面开局不需要"识别开始战斗"） |
| `无尽挑战_自动计数` | roi / next 等 | 单一写者 | 这类覆盖**正常**，不算冲突 |

### D. 反例（别再犯）

2026-10-22：「选择世界」的某个 case 也去写 `无尽挑战_加载作业集代码.custom_action_param`
（只写了 `当前世界`）→ 起始关卡/重置被整块顶掉 → 计数器从 0 起 → 第 2 关摆的还是第 1 关的表。
**现在的修法**：当前世界改注到 `无尽局内_过关_正赛/训练` 的 param，不再碰 JobSetLoad。

### E. 根治路线（未做，登记为待办）

把 `重置 + 起始关卡` 从 `JobSetLoad` 的 param 里**拆到独立节点**
（新 CustomAction，只记录这两个值；`JobSetLoad` 从状态读）。
拆完以后那个口袋只有一个写者，**物理上不可能被顶**——这就是"不靠打补丁"的终点。

### F. 已删除的检查器（2026-12-06）

`selfcheck.py` §18 原来有一条**全 task 扫描**：
「(节点,字段) 无异值多写入者」+「option 写 param 均保住 pipe 静态键」。
按用户要求**整段删除**——这两条改为本节的约定。
（§18 只保留定点检查：世界 case 不许碰 JobSetLoad / 注入当前世界的 case 恰好 16 个 / Plan 双节点带训练模式与计数。）
恢复代码可查 git 历史（2026-12-06 之前的 `selfcheck.py`）。

### G. 已知的"异值多写"（别的功能，记录备查，不属于作业集）

| 文件 | 节点.字段 | 两个写者 |
| --- | --- | --- |
| `create_yard/create_yard.json` | `创意庭院_确认自己在创意庭院.next` | 「使用收藏关卡」/「每日分享奖励」 |
| `secret_realm/secret_realm.json` | `地宫2无尽_第一关_寻找8槽.custom_action_param` | 「地宫2_藤蔓植物」/「地宫2_远程植物」 |
| （旧白名单里的三条） | `get_gold_coins` 星系_进入世界.next / `secret_realm` 寻找8槽.template / `star_game` 打开pvz_识别登录.next | 用户 2026-10-22 / 10-25 决定暂不处理 |

> 这几处**真的会互相覆盖**（不是误报），只是都属于别的功能。
> 哪天要修：先确定"两个开关同时打开时应该走哪条路"，再合并成一份写入。

---

## 10.27 ★★ boss 关收尾链：重开满 N 次后收尾（2026-12-06）

> 用户原话：「boss关应该也加收尾链，且收尾链只能重开n次后收尾」
> 「沿用普通关那套『收尾超时后动作』：sub / restart / settle —— 已有的配置直接生效」

### A. 规则（一句话）

**boss 关也能配一条收尾链，触发条件是「本关重开满 N 次」或「循环链跑满 N 圈」——谁先到算谁。**

```
打 boss → 循环链一圈一圈转（每圈回来进一次「圈数闸门」）
          · 数到 N 圈          → 跑 boss 收尾链
          · 或本关重开满 N 次  → 跑 boss 收尾链
        → 链尾按「收尾超时后动作」走（继续挑战 / 子动作 / 重开 / 等结算）
```

> ★ 2026-12-06 实机补的：一开始只有「重开次数」触发，结果 boss 打不死时
> 循环链会**无限自转**（日志实测 7 圈/6 秒），永远等不到重开 → 收尾链永远不执行。
> 所以加了**圈数闸门** `无尽局内_循环种植_boss`（JobSetFight 计数门模式，
> 每圈回来数一次），两个条件共用同一个 N。


### B. 数据与节点

| 项 | 值 |
| --- | --- |
| 表级字段 | `bossEndOrder`（boss 收尾链顺序）<br>+ **boss 专属收尾去向**：`bossEndAfterAction` / `bossEndSubAction` / `bossEndSettleMs`（**null = 沿用普通关**）<br>⚠️ 原文的 `bossEndAfterRestarts`（重开满 N 次）**已于 2026-12-07 删除**，圈数改用普通关的 `endLoopCount`，见 §10.30 |
| boss 收尾节点 | `无尽挑战_组合动作_收尾_boss`（pipe `0301_endless_fight_1plent.json` 新增壳） |
| 触发点 | `无尽挑战_重开计数_boss`（`JobSetRestartTick`）把**自己的 next** 掰向收尾节点（粘滞字段，每次进门都重写；未达阈值时从编译块里读回原始 next 还原） |
| 计数接线 | 由 `compile.build_fight_override` 塞进 `进入到局内_boss.next` 首位 —— **不是** pipe 里写的（pipe 的 next 会被 compiled 覆盖） |
| 与普通关的隔离 | 普通关用 `组合动作_收尾` +「最后一波」；boss 用 `_boss` 节点 + 重开计数，互不覆盖 |
| N=0 | 编译期根本不生成 boss 收尾节点（行为与旧版一致：boss 不收尾） |

### C. 语义细节（实现时守住的几条）

1. **首次进关 / 过关进新关**：计数归位，不算重开（`JobSetRestartTick` 里的 `first`/`just_passed`）。
2. **自己换表触发的重开**（`self_restart`）：不计数，并且**强制把 next 写回种植入口** ——
   否则上一次的收尾路由会残留，新表一上来就跑收尾。
3. **触发后 `restart` 清零**：语义是「每重开 N 次收尾一次」，不是「满 N 次以后永远收尾」。
   想改成"之后每次都收尾"，把 `_route_boss_end` 里那句清零去掉即可。
4. **收尾链尾接 `restart` 时**：`无尽挑战_收尾重开` 默认 `enabled:false`，runtime 在触发 boss 收尾时按需打开。
5. **普通关专属的三项对 boss 不适用**：`endType`（detect/loops）、`endPostDelay`（收尾前等待）、
   `endLoopCount`（循环次数）只在普通关面板出现。boss 的「收尾超时后动作 / 子动作 / 等待结算」
   有**自己的一套**（`bossEndAfterAction` / `bossEndSubAction` / `bossEndSettleMs`，空 = 沿用普通关）。
6. **boss 不挂「最后一波」检测**：`has_end` 对 boss 为真时，链的 next 里**不能**再塞
   `无尽挑战_收尾`（那会跳到普通收尾链 `组合动作_收尾`，跑错链）。编译里三处
   `if has_end and not loops_gate` 都已补 `and not is_boss`。
7. **计数只在编译层注入的节点上**：`JobSetStage` 里原来那段「同关再次进入 = 重开」
   的计数已删除（否则与计数节点双计）；`self_restart` 标记留给计数节点去 pop。


### D. 改动面（4 层）

| 层 | 文件 | 改什么 |
| --- | --- | --- |
| pipe | `0301_endless_fight_1plent.json` | 新增 `无尽挑战_组合动作_收尾_boss` 壳 |
| 编译 | `compile.py` | `has_end` 允许 boss（要求 N>0）；boss 收尾节点改名；`has_end` 的「最后一波」ref 仅普通关；`sub=end` 时 boss 指回自己；N=0 不生成节点 |
| 运行时 | `runtime.py` | 新增 `_route_boss_end()`；`JobSetRestartTick` 在真实重开后按 N 路由；自己换表时强制回种植 |
| 编辑器 | `20`（字段）/`22`（形态放开 boss end）/`23`（面板 + N 输入）/`27a`+`27b`（拖拽放开）/`27f`（导出 `bossEndOrder` + `end_chain` + N）/`28`（读回）/`42`（压实搬 `bossEndOrder`） | 见各文件注释 |

### E. 编辑器怎么用

1. 进 boss 棋盘 → 右键某株植物切到 **🚩 收尾**（boss 也有第三态了）；
2. **面板跟着当前 tab 走**（2026-12-06 修）：`#earlyEndParams` 原来写死在 `#tabEarly` 里，
   切到 boss tab 时整块跟着隐藏 → boss 永远看不到参数。现在 `jobRenderEndParams()` 会把它
   **挪进当前 tab**（boss → `#tabLate`，普通关 → `#tabEarly`），节点不重建、监听不丢。
   显示条件是**本关别自己的棋盘有收尾落子**（普通关看 `boardEarly`/`endOrder`，
   boss 看 `boardLate`/`bossEndOrder`）—— 两边完全分开。
   boss 下只显示两行：**「重开几次后收尾」（0=关闭）** + **「收尾超时后动作」**（boss 自己那份）；
   普通关专属的「收尾类型 / 收尾前等待 / 循环链重复」在 boss 下自动隐藏。
3. 收尾链的步骤在「种植顺序」抽屉的收尾段里编辑（boss 棋盘下就是 boss 收尾链）；
   **有机前端（星体舞台）也显示 boss 的收尾链**（2026-12-06 修：`available()` 原来把 boss 砍成两条）。

### F. 未验证 / 要真机确认

- **整条链路只在离线编译验证过**（自测脚本建 Table → `build_fight_override`：N=3 生成节点、N=0 不生成）；
  真机还没跑过。重点看日志：
  `★ 重开换表计数：表X 本关第 N 次重开` → `♻️ boss 关本关重开已满 N 次 -> …跑 boss 收尾链`。
- 「收尾链尾 = restart」会走进 `收尾重开`，此时**重开计数会再 +1**（收尾重开本身不算重开，但流程会回到
  「进入到局内」→ 计数节点），所以 N 的节奏要实测确认符合预期。
- 普通关的收尾行为**一行没动**。

---

## 10.28 ★★ 战前动作链：一个"拼装器"，按需接线（2026-12-06 定稿，**待实现**）

> 用户原话（2026-12-06）：
> 「在切换神器后面，如果神器不需要切换就在切换编队后面，如果都不需要切换但需要做战前动作
> 则需要这样写，**相当于自由搭配的拼图，本质同源**。你看神器：初始时切换一次，后续换表
> 如果一致则不需要切换，不一致则切换，一样的道理。**包括选卡和神器，也是属于战前动作的**。」

### A. 一句话模型

**选卡 / 编队切换 / 神器切换 / 刷新下一波 / 场外加速，是同一类东西 = 战前动作。**
它们排成一条**固定顺序**的链，运行时按"这次需不需要做"**按需接线**（不需要的整段跳过）：

```
选取植物（选卡，永远在）
  └→ [编队切换]     ← 配了"编队号"才在链上
      └→ [神器切换] ← 配了神器且"与当前不同"才在链上
          └→ [刷新下一波] ← 配了才在链上
              └→ [场外加速] ← 配了才在链上
                  └→ 开始战斗
```

**跳过的写法**：不是留空，而是让**上一个在链上的动作直接连到下一个在链上的动作**
（例：神器不用换 → 编队终点直接连战前动作；都不需要 → 选卡终点直接连开始战斗）。

### B. 每一步的"要不要做"= 签名比较（已有两个先例）

| 动作 | 状态签名（`_STATE`） | 判定 |
| --- | --- | --- |
| 选卡/编队 | `lineup_sig` | 相同 → 清空卡牌/选取植物翻成 `DoNothing`（只认不做）；不同/未知 → 完整清空+选卡 |
| 神器 | `artifact_sig` | 相同 → 不接神器链；不同/首次 → 接 |
| 刷新下一波（待做） | 新增 `autoWave_sig` | 同上 |
| 场外加速（待做） | 新增 `zombieSpeed_sig` | 同上 |

★ **首次进关一律强制做一次**（签名 `None` = 局内状态未知）。
★ 签名只在**真的做了**之后才更新；跳过时保持原值。

### C. 目标形状：把"散写 next"收成一个函数

现在这些 next 是**散在多处**写的（都在 `_inject_artifact()` 里）：

| 常量（快照原值） | 行 | 作用 |
| --- | --- | --- |
| `_JUMP_SAME_ORIG` | `runtime.py:629` | 「未变闸门」的 next 原值 |
| `_SUPPLY_CONFIRM_ORIG` | `runtime.py:636` | 补给终点 next 原值 |
| `_CHOOSE_PLANTS_NEXT_ORIG` | `runtime.py:659` | 选卡终点 next 原值 |
| `_SQUAD_PICK_NEXT_ORIG` | `runtime.py:661` | 编队终点 next 原值 |

**目标**：新增 `_wire_pre_battle(context, table, is_boss)`（建议放在 `_inject_lineup` 之前），
职责只有一件 —— **先全部还原成快照，再按 `steps` 顺序重接**：

```python
def _wire_pre_battle(context, table, is_boss):
    # ① 先还原所有"会被覆盖"的 next（防粘滞）
    # ② steps = 这次需要做的动作（按 A 的固定顺序，只留需要的）
    # ③ 依次：prev.next = [step_i]；最后一个 step.next = [开始战斗]
    # ④ 没在链上的节点：next 保持①的还原值
```

这样"某处漏还原"从结构上消失（以前 §10.5 那类事故的根），
新加一种战前动作也只是往 `steps` 里加一项。

### D. 现有实现的定位（照着改，别另起炉灶）

> 行号是 **2026-12-06 的快照，会随改动漂移**；**以函数名 / 常量名 / 节点名为准**，行号只当"大概在哪儿"。

| 层 | 编队 | 神器 | 新动作该放哪 |
| --- | --- | --- | --- |
| 数据字段 | `lineup.squad` / `boss_squad` | `lineup.artifact` / `artifact_en` / `artifact_body` / `artifact_verify` / `boss_*` | 表级字段（普通/boss 各一份，`null`=沿用） |
| 编辑器字段总表 | `20-jobset-core.js` 的 `jobNewTable`（`squad` / `deckNo`） | 同上（`artifact*`） | 同处加字段 |
| 编辑器导出 | `27f-jobset-export.js:250`（`squad`）/ `:252`（`boss_squad`） | `27f:262`（`artifact_en`）起 | 同处加导出键 |
| 编辑器读回 | `28-jobset-io.js` 的 boss 段（`bossSlotModes` 附近） | 同上 | 同处归一化 |
| 运行时入口 | `_inject_lineup()`（`runtime.py:973`）—— **所有换表路径的必经点** | 由 `_inject_lineup` 内部调 `_inject_artifact()`（`:1126`） | 也挂这里（或收进 §C 的 `_wire_pre_battle`） |
| 编队注入 | `_inject_squad()`（`runtime.py:1265`）→ `_squad_param()` 写 `目标编队` | — | 新动作照抄"写节点 param"这一步 |
| 局外闸门 | `lineup_gate_adjust()`（`runtime.py:1362`） | 无（神器自己比较签名） | 新动作自己比较签名即可 |
| pipe 节点 | `02_endless_plant_choose_ref.json:55`（切换编队）/ `:101`（确认在编队界面）/ `:118`（选择编队） | `0601_endless_god_vessel.json:18`（选取神器）/ `:92`（神器）/ `:113`（核对）/ `:135`（装备）/ `:213`（关闭神器界面） | 新增节点，`next` 写静态兜底 + `//会被覆盖` 注释 |
| 快照常量 | `_CHOOSE_PLANTS_NEXT_ORIG` / `_SQUAD_PICK_NEXT_ORIG` | `_JUMP_*_ORIG` / `_SUPPLY_CONFIRM_ORIG` | 新增 `_XXX_NEXT_ORIG` |
| 门禁断言 | selfcheck §13（`_SUPPLY_CONFIRM_ORIG` 与 pipe 常量一致等） | 同上 | 新增断言 |

### E. 新增一种战前动作的固定配方（7 步，照着做）

1. **数据**：`20-jobset-core.js` 的 `jobNewTable` 加字段（普通 + boss，`null` = 沿用普通关）；
2. **编辑器 UI**：放在「表设置 / 棋盘下侧」那一类面板里（**不要**做成链条段 —— 战前动作不是链上的一步）；
3. **导出/读回**：`27f-jobset-export.js` 加导出键 + `28-jobset-io.js` 加归一化（非法值归 `null`）；
4. **pipe 节点**：新节点写静态 `next` 兜底，字段旁标 `//会被覆盖`（说明由 runtime 拼）；
5. **运行时**：在 `_wire_pre_battle()` 的 `steps` 里加一项 + 自己比较签名（首次强制、相同跳过）；
6. **快照 + 断言**：新增 `_XXX_ORIG` 常量；`selfcheck` 加「与 pipe 原值一致」断言；
7. **文档**：本表 + `AGENTS.md` 铁律 9 的入口表各补一行。

### F. 五个必须守住的坑（都踩过）

1. **next 是粘滞字段**：每次进门都要**先还原再拼**，不能只拼不还（否则上次的链会残留）。
2. **双变体注入**：普通/ boss 两套 compiled 会一起 merge；新节点要么各一份（`_boss` 后缀），
   要么两边写同一个值（否则后注入的会顶掉先注入的）。
3. **override 一个 Custom 节点的 `action` 时必须同时写 `custom_action`**（否则 `Action is null`，
   整局 Task.Failed，2026-10-29 实锤）。
4. **带 `max_hit` 的节点进链前要清命中数**（`_clear_artifact_hits()`，任务累计、不清第二关起就滑不动）。
5. **未接线 = 不执行**：pipe 里不要给新节点写"永远往前走"的 next，否则不配置时也会跑。

### G. 战前版 vs 局内版（同源不同位）

| | 战前（本条链） | 局内（链上的通用动作） |
| --- | --- | --- |
| 刷新下一波 | 开战前把"自动刷新"开关打开/关闭 | 链上点一次「下一波」（`ga:wave`，已有） |
| 场外加速 | 开战前把加速开关打开/关闭 | 链上点一次「加速」（`ga:speed`，已有） |

★ 两者**共用同一份表级配置**，但落点不同：战前走本链，局内走 `compile.build_chain_nodes` 的段。
★ 局内版**不需要**新节点/新骨架 —— 它就是一个通用动作段。

### H. 12 项预留接口的合并结论（2026-12-06 用户确认）

- **`zombieSpeed`（开局前）≡ `zombieSpeedIn`（局内）= 同一个游戏开关**；
- **`refreshWave`（开局前）≡ `autoWaveIn`（局内）= 同一个游戏开关**；
- 于是 §10.10-B 的 **12 项 → 10 项**。数据层要兼容旧 id（读旧键、写新键，不能把旧作业集的配置当未知键丢掉）。
- 其中**刷僵尸（`spawn`）做不了**（技术力未到）；**场外加速**等用户给坐标/状态判定后再做。

### I. 当前进度（2026-12-06）

**编辑器 UI（已完成）**

| 项 | 位置 |
| --- | --- |
| UI 入口 | 「局外选卡」右边一颗 **「⏱ 战前动作」**按钮（`#battlePreBtn`，带已配置项数角标 `#battlePreBadge`）→ 弹窗 **`#battlePreModal`**（三处登记：index.html + base.css + 27e 的 `JOB_MODAL_SELECTORS`） |
| 弹窗内容 | **战前等待**（毫秒，默认 0）+ **自动刷新下一波** + **场外加速**；**只作用于普通关** —— 在 boss 关 tab 打开时控件全部禁用、顶部提示「boss 关不使用战前动作」（用户 2026-12-06 定） |
| 总览（47） | 每张表加了这三行（战前等待 / 自动刷新 / 场外加速），可直接改（与弹窗同一份数据）；**只显示普通关** |
| 数据字段（表级） | `t.battleWaitMs`（毫秒，默认 0）+ `t.autoWave`（自动刷新下一波）+ `t.zombieSpeed`（场外加速），值 = `null`（不设置）/ `true`（开）/ `false`（关） |
| 默认值 | `20-jobset-core.js` 的 `jobNewTable`（等待 0、其余 `null`） |
| 弹窗逻辑 | `21-jobset-levels.js`：`jobFillBattlePre` / `jobOnBattlePreChange` / `jobOpenBattlePre` / `jobCloseBattlePre` / `jobBindBattlePre` / `jobSyncBattlePreBadge` / `jobBattlePreSide`（辅助 `jobTriToSel` / `jobSelToTri`） |
| 变更绑定 | `29-jobset-init.js`：`jobBindBattlePre()` |
| 复制阵容 | `21` 的 `JOB_COPY_NORMAL_FIELDS` / `JOB_COPY_BOSS_FIELDS`（已带上，boss 侧含两项） |
| 导出 | `27f-jobset-export.js`：表级 `battleWaitMs` / `battle_wait_ms` + `non_boss.auto_wave` / `non_boss.zombie_speed`（**运行时读 snake_case 这两项**；boss 侧不导出） |
| 读回 | `28-jobset-io.js`：开关只认 `true/false`（其余归 `null`）；等待非数字/负数归 0 |
| 规范化 | `engine._norm_rules()` **必须原样带出** `auto_wave` / `zombie_speed` —— 它原来只返回 `sequence/once_chain/loop_chain/end_chain`，把这两项过滤掉了（2026-12-06 实机「总览设了不生效」的根因） |

**后端接线（已完成，2026-12-06）**

| 项 | 位置 |
| --- | --- |
| pipe 节点 | `07_endless_on_the_fight/0701`（`_战前动作` 链头 + `_等待`）、`0702`（`_暂停` / `_开/关场外加速` / `_开/关刷新下一波` / `_继续`） |
| 拼装器 | `_inject_lineup` 调用 `_wire_pre_battle`。首关预热、阶段确认、换表、同表过关都经过该入口。 |
| 沿用阵容 | 配置战前动作时，未变分支回到选卡流程，清卡和选卡使用空动作。暂停识别失败时继续尝试开始战斗。 |
| 接线 | 插在**选卡终点 → 开始战斗之间**（用户 2026-12-06 定：先暂停拨开关、再点开始战斗，否则「战前等待」没意义）：<br>· 不需要神器 → `选取植物 / 选择编队(→补位) / 补位返回` 的 next 改成 `[_战前动作]`<br>· 需要神器 → 神器链出口 `关闭神器界面.next = [jumpback, _战前动作]`（由 `_STATE["artifact_gate"]` 区分）<br>· 链：`_战前动作 → [_等待(post_delay=N)] → [_暂停 → 开关… → _继续] → 开始战斗` |
| 还原 | 每次进表**先全部还原**（8 个节点的 next 回快照）再按需接线 —— next 是粘滞字段 |
| 语义 | 只翻 next（`_等待` 额外写 `post_delay`）；开关"条件"由识别模板天然表达：目标「开」放 `_开X`（只匹配"当前=关"），已经开 → 识别不到 → 落到下一个候选 |
| 关别 | **只对普通关接线**；`is_boss` 时只做还原、直接 return（用户 2026-12-06：boss 关不需要战前动作） |
| 顺序 | **场外加速 → 刷新下一波**（用户 2026-12-06 给的例子） |

★ **pipe 笔误已修**：`_开场外加速` 原来模板写的是 `多选框_打开`（和"关"重复），
按语义改成 `多选框_关闭`（2026-12-06）。

### J. 还没定、动手前必须问用户

1. ~~点波 / 加速谁先~~ **已定（2026-12-06）：场外加速 → 刷新下一波**；
2. ~~是否识别开关状态~~ **不需要**：目标状态决定放哪个节点（`_开X` 只匹配"当前=关"），
   「已经是目标状态 → 识别不到 → 自动跳过」由 next 的语义天然表达；
3. **开局前与局内是不是同一个按钮**：目前**同一条链**（进局内后暂停拨开关），
   如果以后要"局内链上再点一次"，那是通用动作段，另算；
4. **战前等待是否也要分侧**：现在 `battle_wait_ms` 是**表级共用**（pipe 只有一个等待节点）。

---

## 10.29 ★★ 收尾链五连修：重开按钮是死的 + 圈数计步器不清零（2026-12-07）

> 用户实报（2026-12-07）：「boss 关收尾链有时不重开直接超时结算，有时循环链只执行一次，
> 还没执行满就进入收尾链了」；「普通关貌似也有 bug，前端设置的次数和游戏实际执行的
> 循环次数不一致」；「任务开始应该在加载作业集时就重置掉上一个作业集的重开次数值」。

### A. 五个 bug（按严重度）

| # | 病灶 | 表现 | 落在哪 |
| --- | --- | --- | --- |
| 1 | 写 `无尽挑战_收尾重开.enabled` 的那段被包在 `if not is_boss:` 里 → **boss 变体从不写**，节点一直是 pipe 的 `enabled:false` | 收尾链整条跑完 → 框架把「收尾重开」候选**整个跳过**（连识别都不跑）→ 干等 20s（默认 timeout）→ 整局 `Task.Failed` | `compile.py` 收尾链装配段 |
| 2 | 唯一能补救的 `_route_boss_end()` 里那句 `{NODE_END_RESTART: {...}}` —— **`NODE_END_RESTART` 在 runtime 里根本没定义**，一直抛 `NameError`，又被 `except Exception: pass` 吞掉 | 就算「重开满 N 次」真的触发，也不会有任何动静（这个补丁从没生效过） | `runtime.py` |
| 3 | 圈数计步器按 `(表号, 关卡号)` 键控，而**重开不改关卡号**；「重置作业集状态」的清零清单里又只写了普通关那份（`loop_gate_*`），**boss 那份（`boss_gate_*`）跨任务都不清** | 上一次没数够的残数被下一次接着数：阈值 3、上次停在第 3 圈 → 这次跑 **1 圈**就收尾 | `runtime.py` |
| 4 | 同一个 N 两边含义不同：普通关 `cnt > N` = **N+1 圈**；boss `cnt >= N` = **N 圈** | 前端设 3，普通关跑 4 圈、boss 跑 3 圈 —— 用户实报的「设的次数和实际圈数不一致」 | `runtime.py` 两处计数门 |
| 5 | 载入作业集时**只在「重置」标记为真时**才清粘滞状态 → 换作业集/重开任务把上一份的**重开次数、重开换表指针（`special.active/chain`）、圈数残数**带进来 | 新作业集一上来就踩着旧的重开次数（提前触发阈值），或停在旧作业集才有的「特殊表」上 | `runtime.py` `JobSetLoad` |

### B. 日志实证（12-07 最后一次失败，`debug/maafw.log`）

```
17:55:43.022  boss 循环链：第 3 圈（阈值 3）-> 进收尾链
17:56:05.359  收尾_boss 动作成功（8 段，22332ms）—— 收尾链本身没问题
17:56:05.380  NextList = [无尽局内_继续挑战, 无尽挑战_失败, 无尽挑战_收尾重开]
17:56:05.446  只识别「继续挑战」-> Failed
17:56:05.457  只识别「失败」     -> Failed     ← 第三项「收尾重开」一次都没试过
17:56:25.458  收尾_boss Failed（正好 20.1s = MAA 默认 timeout）
17:56:25.487  任务失败：无尽挑战(beta)
```

计步器继承的现场（12-07，`logs/log-20261207.log`）：

```
16:10:31  boss 循环链：第 1 圈（阈值 2）-> 继续循环
16:11:08  已重置作业集状态（重新开始任务）
16:12:16  boss 循环链：第 2 圈（阈值 2）-> 进收尾链     ← 这次只跑 1 圈
```

扫过 11-18~12-07 全部日志：**17 次**「重置后第一次进门的圈数已经 >1」；
12-07 一天 81 次进收尾链，其中 **58 次以手动重启任务收场**（boss 没死 → 干等 → 失败），
只有 20 次靠 boss 恰好死了过关 —— 这就是「时好时坏」的观感来源。

### C. 改了什么

| 层 | 文件 | 改法 |
| --- | --- | --- |
| 编译 | `compile.py` | `NODE_END_RESTART.enabled` 的写入**移出 `if not is_boss:`**，普通/boss 各按自己那份 `end_after_action` 写；新增常量 `NODE_END_CHAIN`（普通关收尾链名） |
| 运行时 | `runtime.py` `_inject_fight()` | 双变体 merge 是 upsert（boss 在后会顶掉 normal）→ 「收尾重开」**按并集写一次**（任一变体需要就开；另一侧的收尾链 next 里根本不挂它，开着无害）；同时把开关状态打进日志 |
| 运行时 | `runtime.py` `_route_boss_end()` | 删掉那句坏的 `NODE_END_RESTART` 写入（单一写者 = 编译块 + `_inject_fight`），保留「还原 next」逻辑 |
| 运行时 | `runtime.py` `_loop_gate()`（**新**，取代 `_boss_loop_gate`） | 普通关 loops 收尾与 boss 收尾**共用一个闸门函数**；口径统一 `cnt >= N`（总圈数 = N，N=0 → 至少 1 圈） |
| 运行时 | `runtime.py` `_reset_loop_gates()`（**新**） | 普通关 + boss 两份计步器一起归零；`JobSetRestartTick` **每个进关事件**都调一次 |
| 运行时 | `runtime.py` `_reset_run_state()`（**新**） | 把原来 `if 重置:` 分支那一大坨提取成函数；**载入作业集成功后无条件调**（bug 5） |
| 编辑器 | `index.html` / `20` / `23` | 文案改成「循环链跑满 N 圈」（原「重复 N 次」会被读成 N 圈，实际跑 N+1）；收尾类型下拉同步 |
| 门禁 | `selfcheck.py` §20 | 断言按新口径改（N=1 跑 1 圈、N=3 跑 3 圈）；新增 6 条：boss 链尾接重开 → 节点被启用 / 接 settle → 保持关闭 / 两边共用一个闸门函数 / 口径 `cnt >= N` / 每次进关清计步器 / 编辑器文案 |

### D. 口径变化的影响（★ 用户已知情）

- **普通关设 N 现在就跑 N 圈**（原来 N+1 圈）→ 以前按「额外重复」配的数字要复核一遍。
- boss 侧不变（本来就是 N 圈），现在两边终于一致。
- ~~`N=0` 语义两边都是「至少跑 1 圈就收尾」~~ **已被 §10.30 改掉：N=0 = 单次链跑完直接收尾**。
- 日志文案变了：`循环链已重复 N 次 -> …` → **`循环链已跑满 N 圈 -> …`**（grep 关键字要换）。

### E. 还没验证的（下一次真机要盯这几行）

> ⚠️ **必须先做一步**：编译块（`compiled`）是**存在作业集 JSON 里**的。
> 这版修复之前保存的作业集，boss 变体里**根本没有**「收尾重开」这一项 ——
> **用编辑器把作业集重新保存一次**，否则 bug 1 不会生效。
> 没重存的话日志会直接吼：
> `⚠️ 作业集的 boss 编译块里没有「收尾重开」开关（旧版保存的）—— 请用编辑器重新保存一次`

1. `已载入作业集…（重开次数/换表指针/圈数 已归零）`；
2. `收尾重开按钮：已启用（普通关 关 / boss 开）` —— 这条只要不是「已启用」，
   boss 收尾链就仍然会跑完干等，**直接看这一行就能定位**；
3. `boss 循环链：第 1 圈（阈值 N）` —— 每次重新进关必须是「第 1 圈」，
   不是的话说明还有别的地方在续数；
4. `♻️ boss 关本关重开已满 N 次` —— 修好 1+2 之后这条路**才第一次有可能跑起来**
   （以前因为收尾重开是死的，「重开」根本不会发生 → 计数永远是 0 → 这条永远不触发）。

---

## 10.30 ★★ N=0 改成「单次链跑完直接收尾」+ boss 设置向普通关看齐（2026-12-07）

> 用户原话：「填0改成单次链直接进入收尾链吧，boss关设置要和普通关差不多」

### A. 一句话

**普通关选择按圈数收尾时，与 boss 共用同一个 N。普通关选择识别僵尸头像时忽略 N。**
`N>=1` = 跑满 N 圈再收尾；**`N=0` = 单次链跑完直接进收尾链，一圈都不跑。**

### B. 数据（唯一出口）

| 项 | 值 |
| --- | --- |
| 共用字段 | **`t.endLoopCount`**（编辑器「循环链跑满 N 圈」输入框） |
| 读出口 | `engine.Table.end_loop_rounds` —— **普通关与 boss 都只读 `endLoopCount`**（2026-12-07 起；旧字段 `bossEndAfterRestarts` 已删除，残留的键读回时会被丢掉） |
| 谁消费 | `compile.build_fight_override`（`loop_rounds` / `gate_off`）与 `runtime._loop_gate_config()` —— **同一个属性，不许再各读各的 raw 字段** |
| N=0 怎么实现 | 有可执行的收尾动作时，单次链跑完直接进入收尾，不注入圈数闸门。若收尾后的子动作选了「循环动作」，依然注入本表循环链，避免误用上张表的动作。 |
| 等待结算 | 首次覆盖前记录普通关、Boss 各自的 timeout，后续切换到子动作或重开时恢复。 |
| 收尾后重放 | 「单次动作」走独立重放节点，跳过重开计数。「收尾动作」在按圈数收尾时直接重放本关收尾链。 |
| 空收尾链 | 若全部动作因坐标缺失等原因被跳过，按未配置收尾处理，并输出提示。 |
| runtime 兜底 | `_loop_gate()` 里 `n<=0` 时第一次进门就掰向收尾（旧编译块万一还把闸门接在链上，也不会白转一圈） |

### C. 编辑器（boss 面板与普通关对齐）

改前 boss 关只显示「重开 N 次后收尾 / 收尾超时后动作」两行，收尾类型和圈数被砍掉 →
boss 只能用「重开」触发收尾（而那条路在收尾重开是死的时候永远等不到，见 §10.29）。

改后两边**同一套控件**：

| 行 | 普通关 | boss |
| --- | --- | --- |
| 收尾类型（detect / loops） | ✔ | ✔ **但「识别僵尸头像」置灰**（见下面的 F） |
| 收尾前等待（仅 detect） | ✔ | ✘（boss 永远不走 detect） |
| **循环链跑满 N 圈**（仅 loops） | ✔ | ✔（新放开，**字段共用 `endLoopCount`**） |
| 收尾超时后动作 / 子动作 / 等待结算 | ✔ | ✔ |

「本关重开满 N 次 → 也跑收尾链」已于 2026-12-07 删除。boss 只按圈数收尾。

### F. ★ boss 关没有「僵尸头像」→ 收尾类型强制圈数（2026-12-07 用户实报）

> 用户原话：「boss关还是有不一样的，boss关识别不了僵尸头像，不能用识别头像功能」

「识别僵尸头像」这条路是普通关专用的：检测节点 `无尽挑战_收尾` 扫的是
`endless/frame/僵尸头像.png`，ROI `[586,15,54,57]` —— 那是普通关棋盘右上角的
**「最后一波」标志**。boss 关那张图上没有这个东西，勾了就是永远认不到。

所以 boss 的收尾类型**硬绑 loops**，三层都钉住：

| 层 | 位置 | 做法 |
| --- | --- | --- |
| 数据 | `engine.Table.boss_end_type` | 恒为 `"loops"` |
| 编译 | `compile.build_fight_override` | `is_boss` 时 `end_type = "loops"`（即使作业集里写着 `detect` 也忽略）→ 不挂 `无尽挑战_收尾` 检测节点，循环链改走圈数闸门 |
| 编辑器 | `23-jobset-end.js` | `jobEndParams(t, true).type` 恒为 `loops`；下拉框里「识别僵尸头像」置灰并写明「boss 关不可用」；`jobOnEndTypeChange` 在 boss 下直接弹回 loops、不写表 |

★ 「收尾前等待」（`endPostDelay`）只作用于 detect 的检测节点，所以 boss 面板里也不显示。

### D. 回归（`selfcheck.py` §13b、§20，网页端 `tests/repro_custom.js`）

- `N=0`（普通关按圈数 / boss）：单次链 next 直接含收尾链、不含任何「循环」节点；
  `无尽局内_循环种植(_boss)` **不在 override 里**；
- `N>=1`：循环链节点在、闸门节点在，单次链仍先落循环链；
- **`endType=detect` 的 boss 表**：编译出的 override 里**不含** `无尽挑战_收尾`，
  且照样走 `无尽局内_循环种植_boss` 闸门；
- 编辑器侧断言：`23-jobset-end.js` 里有 `boss ? 'loops'`（强制圈数）；
- **「重开满 N 次」已删除**：agent 侧（`runtime.py` / `compile.py`）不再出现
  `bossEndAfterRestarts`；`index.html` 里 `earlyBossEndRow` / `earlyBossEndAfterRestarts` 都已移除；
- 老作业集的兼容：读回时 `28-jobset-io.js` 会把残留的 `bossEndAfterRestarts` 键删掉。
- 网页端自定义动作支持 boss 收尾链。已误存到循环链的旧动作需要手动移回收尾链，
  再保存以更新 `compiled`。多指手势按一个动作计数，任意一指缺少坐标时跳过整个手势。
- 多指已经提交后执行失败会停止批次，只有确定未启动才能串行重试。异步组会等所有已提交动作
  返回，断点保留在首个失败位置。相同任务和参数下续做时跳过其后已确认成功的异步动作。
  原子连击仍以整个动作为单位重试。
- 经典手机端拖动取消、失焦、切表时放弃本次操作。点波和定时点波互换时更新执行模板。
  原生定时点波支持 1–100 CPS、1–600000 ms，网页保留超范围输入并显示警告。

### E. 口径速查表（改完后）

| 表里填 | 普通关实际 | boss 实际 |
| --- | --- | --- |
| 0 | 单次链 → 收尾（0 圈） | 单次链 → 收尾（0 圈） |
| 1 | 跑 1 圈 → 收尾 | 跑 1 圈 → 收尾 |
| 3 | 跑 3 圈 → 收尾 | 跑 3 圈 → 收尾 |

★ 触发方式：普通关可选「识别僵尸头像（最后一波）」或「跑满 N 圈」；
**boss 只有「跑满 N 圈」**（没有头像可认，也不再有「重开满 N 次」那个触发）。

### G. ★ 「本关重开满 N 次 → 也跑收尾链」已删除（2026-12-07 用户要求）

> 用户原话：「把本关重开满：2 次 → 也跑收尾链（与上面的圈数谁先到算谁）删了」

删得干净，不是只藏界面：

| 层 | 文件 | 做了什么 |
| --- | --- | --- |
| 界面 | `index.html` | 整行 `#earlyBossEndRow`（含输入框与提示）删除 |
| 编辑器 | `23-jobset-end.js` | `setV('earlyBossEndAfterRestarts')`、`jobOnBossEndAfterInput`、绑定、显隐一行、圈数↔次数同步逻辑全删 |
| 默认值 | `20-jobset-core.js` | `jobNewTable` 不再产出 `bossEndAfterRestarts` |
| 导出 | `27f-jobset-export.js` | 不再导出该键 |
| 读回 | `28-jobset-io.js` | 旧作业集残留的键**直接删除**（`delete t.bossEndAfterRestarts`） |
| 数据 | `engine.py` | `end_loop_rounds` 只读 `endLoopCount`，不再考虑 boss 侧单独的值 |
| 编译 | `compile.py` | 删掉 `_boss_end_n` 与「N=0 就不生成 boss 收尾节点」那套判定（`has_end` 只看收尾链是否为空） |
| 运行时 | `runtime.py` | 整个 `_route_boss_end()` 删除（含两处调用点）；`_loop_gate_config` 只读 `endLoopCount` |

**为什么该删**：这条触发要求「本关已经重开满 N 次」，而 boss 关的重开**只能由收尾链产生** ——
要重开得先触发收尾，要触发收尾得先重开满 N 次，**自锁**。日志实证：12-06 / 12-07 两天
`★ 重开换表计数` 与 `♻️ boss 关本关重开已满` 各出现 **0 次**，这条路从来没跑起来过。
删掉之后 boss 与普通关共用同一条「跑满 N 圈」触发，逻辑只剩一份。

★ `无尽挑战_重开计数_boss` 节点**保留**：它同时是「重开换表」的计数点（由 compile 接在
`进入到局内_boss` 后面），和收尾链无关。

### H. ⚠️ 事故：删代码时丢了一个常量 → boss 循环链无限自转（2026-12-07 实测）

> 用户原话：「实测了一下，普通关没问题了，boss关一直重复循环了，不去执行收尾链」

**病灶**：`NODE_LOOP_ENTRY_BOSS`（boss 圈数闸门节点名 `无尽局内_循环种植_boss`）
原来只定义在旧的 `_boss_loop_gate()` 函数体里。2026-12-07 把两个闸门合并成一个
`_loop_gate()` 时，那份定义没跟着搬 —— `_loop_gate_parts()` 里一用就抛
`NameError`，被上层 `except` 吞掉 → 闸门的 `next` 从来没被掰向收尾链 →
**循环链一圈接一圈地自转**。普通关没事，因为它的常量本来就在模块级。

**为什么 selfcheck 没拦住**：当时的 boss 断言只检查编译产物（`build_fight_override`
的返回），**没有真的驱动一次 `JobSetFight` 的计数门**。普通关有功能真测、boss 没有。

**修法**：
1. 在 `runtime.py` 模块级补上 `NODE_LOOP_ENTRY_BOSS`（与普通关那几个常量放在一起）；
2. `selfcheck.py` §20 新增 3 条断言：
   - `★runtime 模块级节点名常量齐全（防 NameError 被吞导致死循环）` —— 逐个
     `hasattr(runtime, 名字)`，9 个节点名一个都不能少；
   - `★功能: boss N=2 跑两圈才进收尾链（不再无限自转）` —— 真跑 3 次计数门，
     断言序列是 `循环 → 收尾 → 循环`；
   - `★功能: boss N=0 进门直接收尾（一圈都不跑）`。

**教训（写在这里，下次动 runtime 前先看）**：凡是在**函数体里**定义节点名常量的，
合并/搬迁函数时必须把它提到模块级；`selfcheck` 里凡是「只测编译不测运行」的分支，
都要补一条真跑，否则异常会被 `except` 悄悄吞掉。

---

## 11. 最近验证结果（全绿基线）

**2026-12-05 实测（★★ 有机前端接成可选皮肤，见 §10.25）**：

```
node --check 54 个 JS                              → 全过（含新增 17/18/48/49/50/51）
13 套 repro_*.js                                   → 全过（新增 repro_organic.js：5 节 40 条）
  · 经典模式零副作用（不建 OB/obOrbit/obMobile、不注入 CSS、不包 setStatus）
  · 有机模式装配（17 注入 organic.css + body.ob-on；48/49/50/51 各就位）
  · 两套手机壳互斥（有机时 44 不定义 jobMobileDiag；经典时照常装配）
  · 首次「选界面」提示（教学完成才弹、只问一次、?ui= 不弹、选完自动刷新 + 手动刷新兜底）
  · 工具栏开关（🌿 界面：…）标签同步 / 点一下换壳并自动刷新 / 重复绑定不重复挂监听
  · 源码级：49 不运行时 push 登记表；27e 有 '#orbStage.on'
fuzz_drag 200 100                                  → 0 个会话有首错
repro_registry §7                                  → 新预算 organic.css !important = 121（冻结）
repro_registry §10                                 → 门控/分层/DOM 契约全过
organic.css vs 离线源块                             → 逐行一致（0 差异，356 行）
vendor/three.min.js                                → 669,912 bytes，node --check 通过
⚠️ 外观 / 动画 / 3D 本环境无法验证（§7）：需 Ctrl+F5（或 ?ui=organic）肉眼确认
```

本轮改动文件：

```
game_assist_tools/endless_setup/static/js/17-frontend-mode.js   ★新增 前端外观判据（门控唯一出口 + ?ui=）
game_assist_tools/endless_setup/static/js/18-frontend-ask.js    ★新增 首次「选哪套界面」横条 + 工具栏快捷开关（标签同步/幂等绑定）
game_assist_tools/endless_setup/static/js/48-organic-core.js    ★新增 有机层①（标尺/碎裂/标本展/轮盘）
game_assist_tools/endless_setup/static/js/49-organic-sequence.js ★新增 有机层②（星体舞台）
game_assist_tools/endless_setup/static/js/50-organic-loader.js  ★新增 有机层③（载入动画）
game_assist_tools/endless_setup/static/js/51-organic-mobile.js  ★新增 有机层④（手机三屏壳）
game_assist_tools/endless_setup/static/css/organic.css          ★新增 有机层样式（只在有机模式注入）
game_assist_tools/endless_setup/static/vendor/three.min.js     ★新增 three.js r160（懒加载）
game_assist_tools/endless_setup/static/index.html               引入 17/18/48~51；高级设置加「前端外观」行 + 工具栏「🌿 界面」按钮
game_assist_tools/endless_setup/static/js/29-jobset-init.js     jobInit 里绑定工具栏快捷开关（jobFrontendBindToolbar）
game_assist_tools/endless_setup/static/js/31-jobset-adv.js      前端外观下拉的回填/写回/状态提示（改完同步工具栏标签）
game_assist_tools/endless_setup/static/js/44-jobset-mobile.js   开头加反向门控（有机模式不装配）
game_assist_tools/endless_setup/static/js/27e-jobset-hotkeys.js JOB_MODAL_SELECTORS 加 '#orbStage.on'
game_assist_tools/endless_setup/static/js/36-jobset-guide.js    教学完成派 job-guide-done（两个出口）
game_assist_tools/endless_setup/static/css/base.css             #jobAdvModal .ja-sel + #jobFrontendAsk 样式 + .jf-organic；
                                                                作业集弹窗改「卡片墙」（960px / 2~3 列 / 高度封顶 86vh，多作业集不再撑高弹窗）；
                                                                植物网格改自适应、右侧替换栏窄屏收窄；
                                                                body.ob-seq 时隐藏 #shutdownWrap（压住舞台「批量台账」）
game_assist_tools/endless_setup/tests/harness.js                假 DOM 补 removeChild（18 收起横条要用；旧桩没有）
game_assist_tools/endless_setup/tests/repro_organic.js          ★新增 门控/装配/互斥/首次提示/工具栏开关（6 节 50+ 条）
game_assist_tools/endless_setup/tests/repro_registry.js         §7 预算拆条 + §10 有机层门禁 + 登记项放宽到全仓 JS
game_assist_tools/endless_setup/HANDOFF.md                      §0 / §0.1 / §1 / §10.25 / §11
```

**2026-11-02 实测（★ 重开换表 / 特殊表派生，见 §10.24）**：

```
node --check 20 / 27f / 28 / 47                  → OK
agent import runtime / engine                    → OK
selfcheck.py §13                                 → 新增 9 条「重开换表」断言全 OK
                                                   （派生身份 / level_tables / pick_table 跳过 /
                                                    归一化自引用与负数 / 3 次命中切表 /
                                                    active 生效 / 链式接力 / 换关失效）
repro_undo_boss.js                               → 新增 F 节 10 条全过
编辑器 11 套 repro_*.js                           → 全过（含 repro_registry 预算门禁）
⚠️ selfcheck 全局仍 exit 1，唯一 FAIL 是**预存在**的「异值多写入者」
⚠️ **未上真机**：重开计数靠「同关再次进入 JobSetStage」这个推断，需实测确认
```

本轮改动文件：

```
agent/jobset/engine.py             ★Table.on_restart / is_special；JobSet.level_tables /
                                    pick_table 改池子 / layered 只算普通表 / 不再 sort self.tables
agent/jobset/runtime.py            ★_special_state / _pick_table（6 处收口）/ _special_restart_tick /
                                    _log_once；Stage 先 tick 再选表；Plan 的 covers 与 Stage 的 seen
                                    对特殊表豁免；JobSetLoad 清 special/stage_lv/log_once
.../static/js/20-jobset-core.js    onRestart 默认值 + 4 个纯函数（归一化/引用/特殊表/校验）
.../static/js/27f-jobset-export.js 导出 on_restart + 保存前校验（setStatus 红字，不弹系统窗）
.../static/js/28-jobset-io.js      读回归一化 onRestart
.../static/js/47-jobset-overview.js 卡头「特殊表·被表X引用」+「重开换表」行
.../static/css/base.css            .ov-sp-badge / .ov-num
.../tests/repro_undo_boss.js       F 节 10 条断言
agent/jobset/selfcheck.py          §13 新增 9 条断言
game_assist_tools/endless_setup/HANDOFF.md   §10.24 + §11
```

**2026-11-02 实测（删除特殊表 + 📋 设置总览）**：

```
node --check 16 / 47 / 29 / 27e                  → OK
agent 侧 import runtime / engine / reserved      → OK
编辑器 11 套 repro_*.js                           → 全过
repro_reserved.js                               → 全过（catalog 14 → 12 项；特殊表 11 条断言已删）
repro_undo_boss.js                              → E 节 15 条「表设置总览」断言全过：
                                                  每表一条记录 / 植物数只数有名槽 / 补给数量 /
                                                  选卡+编队号 / boss 关阵容 / 写入口改值生效 /
                                                  编队号 99 夹到 6 / 值没变返回 false / 非法值归一 / 越界表忽略 /
                                                  补给追加到末尾 / 再点取消 / 不存在的补给忽略
selfcheck.py §22                                → 全 OK（去掉 SPECIAL_TRIGGERS / special_tables 相关断言；
                                                  作业集级提示 3 项 → 2 项、首次 6 行 → 5 行、总 9 → 8 行）
⚠️ selfcheck 全局仍 exit 1，唯一 FAIL 是**预存在**的「异值多写入者」
   （create_yard.json + secret_realm.json，用户近期 pipe）
```

本轮改动文件：

```
game_assist_tools/endless_setup/static/index.html          「📋 总览」按钮 + #jobOverviewModal + 引入 47
game_assist_tools/endless_setup/static/js/47-jobset-overview.js  ★新增（只读总览）
game_assist_tools/endless_setup/static/css/base.css        #jobOverviewModal / #jobTableForm .tf-lbl·.tf-sel
game_assist_tools/endless_setup/static/js/16-jobset-reserved.js  ★删除第五张注册表（特殊表）与全部 helper
game_assist_tools/endless_setup/static/js/27e-jobset-hotkeys.js  JOB_MODAL_SELECTORS 加 ov-open
game_assist_tools/endless_setup/static/js/29-jobset-init.js      jobInit 调 jobOverviewInit
agent/jobset/reserved.py           ★删除 SPECIAL_TRIGGERS / SPECIAL_USES / parse_special_tables /
                                     special_tables_armed·decide·summary；catalog 少一组
agent/jobset/engine.py             ★删除 JobSet.special_tables
agent/jobset/selfcheck.py          ★删除 §22 的特殊表断言；提示行数 3→2 / 6→5 / 9→8
tests/repro_reserved.js            ★删除特殊表断言；catalog 14 → 12
tests/repro_undo_boss.js           E 节 8 条（总览）+ D 节 5 条（失败后）断言
game_assist_tools/endless_setup/HANDOFF.md   §0 / §1 / §5 / §10.10-B·C / §10.23 / §11
```

**2026-11-02 实测（📋 设置总览）**：

```
node --check 27e / 29 / 47                      → OK
编辑器 11 套 repro_*.js                          → 全过
repro_undo_boss.js                              → 新增 E 节 8 条「总览数据层」断言全过：
                                                  行数=表数 / 固定 9 列 / 失败后按表分别显示 / 编队号 /
                                                  植物数只数有名槽 / 收尾区分 loops / 关键项齐全 / 未配不崩
repro_registry.js                               → 面板型弹窗 19 个全登记（含 #jobOverviewModal 的样式 + 键盘闸口）
⚠️ 弹窗外观（宽表横向滚动、手机贴底）本环境无法验证 —— 请 Ctrl+F5 点「📋 总览」看一眼
```

本轮改动文件：

```
game_assist_tools/endless_setup/static/index.html          「📋 总览」按钮 + #jobOverviewModal + 引入 47
game_assist_tools/endless_setup/static/js/47-jobset-overview.js  ★新增：jobOverviewData（纯数据）+ jobRenderOverview + 开关
game_assist_tools/endless_setup/static/css/base.css        #jobOverviewModal 一组样式（无 !important / 无行内样式）
game_assist_tools/endless_setup/static/js/27e-jobset-hotkeys.js  JOB_MODAL_SELECTORS 加 ov-open
game_assist_tools/endless_setup/static/js/29-jobset-init.js      jobInit 调 jobOverviewInit
game_assist_tools/endless_setup/tests/repro_undo_boss.js         E 节 8 条断言 + 加载 31/47
game_assist_tools/endless_setup/HANDOFF.md                       §1 / §0 / §11
```

**2026-11-02 实测（★ 失败后选项搬进网页 · 每表单独设；特殊表 UI 撤回）**：

```
node --check 20 / 21 / 27e / 27f / 28 / 29 / 31     → OK
agent 侧 import runtime / engine                     → OK
编辑器 11 套 repro_*.js                              → 全过（含 repro_registry：行内样式 66 条预算没破）
repro_undo_boss.js                                  → 新增 D 节 5 条「failAfter 每表独立」断言全过
                                                      （默认 stop / 三值原样 / 空串·非法·中文名→stop / undefined·null→stop / 两表独立）
selfcheck.py §13                                    → 新增 6 条「失败后行为」断言全 OK：
                                                      快照=pipe原值 / 方案节点存在 / reset 注入 + focus / 幂等 /
                                                      换到没配的表按默认 stop 注入 / 首次也照样注入 / 非法值归一成 stop
⚠️ selfcheck 全局仍 exit 1，唯一 FAIL 是**预存在**的「异值多写入者」
   （create_yard.json + secret_realm.json，用户近期 pipe）
⚠️ UI 外观（阵容表表单行多出来的「失败后」下拉）本环境无法验证 —— 请 Ctrl+F5 看一眼
```

本轮改动文件：

```
game_assist_tools/endless_setup/static/index.html            「失败后」下拉（#tfFailAfter，无新增行内 style）
game_assist_tools/endless_setup/static/css/base.css          #jobTableForm .tf-lbl / .tf-sel（替代行内样式）
game_assist_tools/endless_setup/static/js/20-jobset-core.js  ★JOB_FAIL_AFTER_OPTIONS / jobNormFailAfter；newTable 默认 ''
game_assist_tools/endless_setup/static/js/21-jobset-levels.js  jobFillForm 回填 + jobSyncForm 写回
game_assist_tools/endless_setup/static/js/27f-jobset-export.js 每表导出 fail_after
game_assist_tools/endless_setup/static/js/28-jobset-io.js     读回时按表归一化（fail_after / failAfter 都认）
game_assist_tools/endless_setup/static/js/29-jobset-init.js   tfFailAfter 进表单绑定列表
game_assist_tools/endless_setup/tests/repro_undo_boss.js     D 节 5 条断言
agent/jobset/engine.py             ★Table.fail_after（stop/reset/continue，其余归一成 ''）
agent/jobset/runtime.py            ★NODE_FAIL_BACK / _FAIL_BACK_ORIG / FAIL_BACK_PLANS
                                   ＋ _inject_fail_after()（幂等 + 残留还原）+ JobSetLoad 重置 fail_after
agent/jobset/selfcheck.py          §13 新增 6 条断言
撤回：static/js/46-jobset-special.js（删除）、#specialTableModal、工具栏按钮、.stm-* 样式、
     27e 的登记条目、29 的 jobSpecialInit 与 specialTables 缓存、16 的 ToForm/FromForm
game_assist_tools/endless_setup/HANDOFF.md   §0 / §1 / §5 / §10.10-B 第 11 行 / §10.23 / §11
```

**2026-11-02 实测（P0 收官：`jobPinSteps` 身份换 sid ＋ 等待撤回）**：

```
node --check static\js\27a-jobset-steps.js     → OK
编辑器 11 套 repro_*.js                        → 全过
node tests\fuzz_drag.js 500 150                → **500 会话 × 150 操作，0 个会话有首错**（P0 收官的判定性验证）
node tests\repro_reserved.js                   → 全过（等待已撤回：implemented 全 false / 编译恒空）
selfcheck.py §22                               → 全 OK（同上，回到「全部未实现」口径）
⚠️ selfcheck 全局仍 exit 1，唯一 FAIL 是**预存在**的「异值多写入者」
   （create_yard.json + secret_realm.json，用户近期 pipe）
```

本轮改动文件：

```
game_assist_tools/endless_setup/static/js/27a-jobset-steps.js   ★jobPinSteps 改「sid 优先 + 引用兜底」
game_assist_tools/endless_setup/tests/repro_registry.js         登记说明同步（不再是「P0 后可退役」）
game_assist_tools/endless_setup/static/js/16-jobset-reserved.js wait 撤回（implemented=false / 编译恒空）
game_assist_tools/endless_setup/tests/repro_reserved.js         同步回滚
agent/jobset/reserved.py          wait 撤回（implemented=False / pre_battle_dsl 恒空 / 删 pre_battle_wait_ms）
agent/jobset/runtime.py           删 _inject_pre_battle_wait / _BATTLE_START_ORIG
agent/jobset/selfcheck.py         §22 断言回滚
game_assist_tools/endless_setup/HANDOFF.md   §0 / §4.6 / §4.7 / §10.7-G / §10.10-B / §11
```

**2026-11-02 实测（预留接口 ① 等待落地 + 文档订正）**：

```
node --check static\js\16-jobset-reserved.js   → OK
node tests\repro_reserved.js                   → 全过（wait 已实现 / 其余 3 项仍空壳 /
                                                 jobPreBattleCompile 真编译 sleep / 0ms=空 / 混配只编译已实现项）
selfcheck.py §22                               → 全 OK：pre_battle_dsl(wait)=sleep:1.5、0ms=空、未实现项仍空、
                                                 pre_battle_wait_ms 累加+关别过滤、提示不再报 wait 未实现（3→2/6→5/9→7）、
                                                 注入 pre_delay=2500 / 没配回 0 / 快照原值 0
⚠️ selfcheck 全局仍 exit 1，唯一 FAIL 是**预存在**的「异值多写入者」
   （create_yard.json + secret_realm.json，用户近期 pipe，本轮未碰）
```

本轮改动文件：

```
game_assist_tools/endless_setup/static/js/16-jobset-reserved.js  wait.implemented=true；
                                                                jobPreBattleCompile 真编译 wait（sleep）
game_assist_tools/endless_setup/tests/repro_reserved.js          同步断言（wait 已实现 / 其余未实现）
agent/jobset/reserved.py          PREBATTLE_ACTIONS.wait.implemented=True；pre_battle_dsl 真编译 wait；
                                 新增 pre_battle_wait_ms()（累加 + 关别过滤 + 跳过未实现项）；
                                 reserved_notice_lines 跳过已实现项
agent/jobset/runtime.py           ★新增 _BATTLE_START_ORIG / _inject_pre_battle_wait()
                                 （在 _inject_lineup 里、early-return 之前调用，写「开始战斗」pre_delay）
agent/jobset/selfcheck.py         §22 断言改写 + 新增等待注入 3 条
game_assist_tools/endless_setup/HANDOFF.md   §0 / §5 / §4.6 / §10.7-G / §10.10-B / §10.21-F / §11
```

**2026-11-02 实测（★★ 编队植物补位，见 §10.22）**：

```
check_resource.py assets\resource   → All directories checked（exit 0）
agent\jobset\check_graph.py         → 无新增告警（补位两节点都被引用且都有 next）
selfcheck.py §13                    → 新增 9 条补位断言全 OK；全局 exit 1 的 FAIL 有 2 条，均**非本轮引入**：
                                      ① 至少一张表有植物列表或编队号 —— 当前 current.json 指向刚存的
                                         jobs/test.json，三张表 plants 都空、squad 都 None（**数据**问题，
                                         给任意一张表配植物/编队号即绿）
                                      ② create_yard / secret_realm 的异值多写入者（用户近期 pipe，预存在）
```

本轮改动文件：

```
assets/resource/pipeline/endless_ref/02_endless_plant_choose_ref.json   ← 用户亲写两个补位节点
agent/jobset/runtime.py            ★NODE_FILL_RETURN / NODE_FILL / _FILL_NEXT_ORIG / PLANT_SLOT_COUNT
                                    ＋ _need_plant_fill() / _log_plant_fill()（同表+同关别只播一次）
                                    ＋ _inject_artifact 两个分支改写编队终点与补位终点
agent/jobset/selfcheck.py          §13 新增 9 条补位断言
game_assist_tools/endless_setup/HANDOFF.md   §0 / §10.22 / §11
```

**2026-11-02 实测（★★ 神器链加固：jumpback 置顶 + OCR 核对 + 装完复核，见 §10.21）**：

```
check_resource.py assets\resource   → All directories checked（exit 0）
agent\jobset\check_graph.py         → 仍只有那 10 个**预存在**空 next（本链新增节点都有出路，无新增告警）
selfcheck.py §13                    → 新增 7 条断言全 OK（jumpback 置顶 / 核对快照 / roi / max_hit /
                                      兜底链 / eff_artifact_verify）；全局仍 exit 1，唯一 FAIL 是**预存在**的
                                      create_yard.json + secret_realm.json（用户近期 pipe，本轮未碰）
编辑器 11 套 repro_*.js              → 全过
node tests\fuzz_drag.js 200 100     → 0 个会话有首错
核对文本端到端抽查                   → 投罐「罐子里会随机掉出僵尸」/ 闪电「电荷能造成眩晕」/
                                      葫芦「将全场指定体型僵尸吸入葫芦中秒杀」/ 未知名 → ["神器"]
```

本轮改动文件：

```
assets/resource/pipeline/endless_ref/06_endless_god_vessel/0601_endless_god_vessel.json
                                  ★整链改造：8 个节点 next 首位挂 jumpback；新增 核对神器 /
                                    确认已装备 / 神器_未找到；滑动加 max_hit；神器.next 改接核对
agent/jobset/runtime.py            ★NODE_ARTIFACT_VERIFY / _ARTIFACT_VERIFY_ORIG（快照）/
                                    _ARTIFACT_HIT_NODES / NODE_JUMPBACK_COMM + _clear_artifact_hits()
                                    ＋ _inject_artifact 注入核对文本（缺失时只提醒一次）
agent/jobset/engine.py             Table.artifact_verify / boss_artifact_verify + eff_artifact_verify(is_boss)
agent/jobset/selfcheck.py          §13：关闭神器界面 next 断言改 [JB, 开始战斗]；新增神器链 7 条断言
game_assist_tools/endless_setup/static/js/35-jobset-artifact.js   ★jobArtifactVerifyText（desc → 中间句）
game_assist_tools/endless_setup/static/js/27f-jobset-export.js    ★导出 artifact_verify / boss_artifact_verify
game_assist_tools/endless_setup/HANDOFF.md                        §0 / §10.21 / §11
```

**2026-11-02 追加实测（预留接口 3 项：特殊表 + 局内两个开关，见 §10.10-B 第 11~13 行）**：

```
node --check static\js\16-jobset-reserved.js        → OK
node tests\repro_reserved.js                        → 全过（接口在、功能不在；新增 11 条特殊表断言）
编辑器 11 套 repro_*.js                              → 全过
node tests\fuzz_drag.js 200 100                     → 0 个会话有首错
selfcheck.py §22                                    → 全过（新增：特殊表触发 2 项 / 局内 4 项 /
                                                      漂移比对 JOB_SPECIAL_TRIGGERS / 判定恒不换表 / 提示 6 行）
⚠️ selfcheck.py 全局仍 exit 1，唯一 FAIL 是**预存在**：
   create_yard.json: 创意庭院_确认自己在创意庭院.next <- ['使用收藏关卡','每日分享奖励']
   secret_realm.json: 地宫2无尽_第一关_寻找8槽.custom_action_param <- ['地宫2_藤蔓植物','地宫2_远程植物']
   （都在用户近期提交的 pipe 里，本轮没碰任何 pipe JSON）
```

本轮改动文件：

```
game_assist_tools/endless_setup/static/js/16-jobset-reserved.js  ★新增 JOB_SPECIAL_TRIGGERS（重开/失败两个触发条件）
                                                                 ＋ JOB_INBATTLE_RESERVED 追加 autoWaveIn / zombieSpeedIn
                                                                 ＋ special_tables 默认值/导出/读回/摘要/恒不换表判定
game_assist_tools/endless_setup/tests/repro_reserved.js          ★同步（注册表 4+2+4+2+2 = 14 项 + 特殊表 11 条断言）
agent/jobset/reserved.py                                         ★同名镜像：SPECIAL_TRIGGERS / parse_special_tables /
                                                                 special_table_decide（恒不换表）/ 提示文案
agent/jobset/engine.py                                           JobSet.special_tables（只解析不消费）
agent/jobset/selfcheck.py                                        §22 断言同步（含 JOB_SPECIAL_TRIGGERS 漂移比对）
game_assist_tools/endless_setup/HANDOFF.md                       §0 / §10 / §10.10A-C / §11
```

**2026-11-02 实测（运行时：选卡/自定义动作的识别过程日志，见 §10.17）**：

```
agent\jobset\selfcheck.py           → 全部通过（exit 0）
agent\jobset\check_supply_bypass.py → exit 0   （该脚本 2026-12-06 已按用户要求删除，见 §10.5）
check_resource.py assets\resource   → exit 0
agent\jobset\check_graph.py         → exit 1，10 条「空 next」
                                      ★ 全是 **预存在**（v3 布局把 next 交给运行时注入：
                                        单次/循环种植、恭喜过关、继续挑战_守卫、完成…
                                        以及 3 个老空壳）。本轮只改 Python，没碰任何 pipe JSON。
无设备冒烟（临时脚本已删）           → 局外命中/未命中、局内点击即成功/放弃、
                                     槽位预检查、编队选择、格式化函数全部无异常
```

本轮改动文件：

```
agent/select_plant/custom_select_plant.py  ★识别过程日志：_ilog/_wlog/_probe_cands + 逐帧明细
                                            （局内 8 槽 / 局外 80 / 编队选择）；新参数「详细日志」
agent/select_plant/plant_match.py           match_plants(threshold=None) 探针模式（日志用，零额外算力）
agent/jobset/runtime.py                     _sig_text / _reco_digest + Plan/Stage/Fight/AutoCount/
                                            _apply_outer_pick 的识别依据日志
assets/resource/pipeline/endless_ref/06_endless_80plant_choose/0601_80plant_choose_1.json
                                            局外选卡 匹配阈值 0.9 -> 0.8（§10.17 追加）
game_assist_tools/endless_setup/HANDOFF.md  §0 表格 + §10.17 + §11
```

**2026-11-02 实测（移动端：四屏 App 壳 + 拖拽按钮替代，见 §10.11~§10.13）**：

```
node --check static\js\*.js        → 41 个文件，0 失败
tests\repro_*.js（11 套）          → 全过（undo_boss / copy_scope / slot_compact / cell_queue /
                                     shuipi / reserved / nudge / mobile / registry / **dirty**）
tests\fuzz_drag.js 200 100         → 200 会话 × 100 操作，0 个会话有首错
CSS / 外观                          → 本环境**无法验证**（§7），需真机 / Ctrl+F5 / DevTools 手机模拟
```

本轮改动文件：

```
game_assist_tools/endless_setup/static/js/44-jobset-mobile.js  ★新增 手机四屏壳（切屏 / 表条 / 长按 / 触屏拖拽 / 「?」速查+自检）
game_assist_tools/endless_setup/static/js/45-jobset-dirty.js   ★新增 未保存改动防护（脏标记 / beforeunload / 三入口确认 / 胶囊）
game_assist_tools/endless_setup/tests/repro_mobile.js          ★新增 壳层回归（12 节 77 条）
game_assist_tools/endless_setup/tests/repro_nudge.js           ★新增 ↑/↓ 移一位回归（5 节 15 条）
game_assist_tools/endless_setup/tests/repro_registry.js        ★新增 静态登记检查（9 节 131 条，见 §10.14）
game_assist_tools/endless_setup/tests/repro_dirty.js           ★新增 未保存防护回归（见 §10.16）
game_assist_tools/endless_setup/static/js/25-jobset-supply.js  补给卡 ← / →（手机改顺序，走 jobCommitSupplyOrder）
game_assist_tools/endless_setup/static/css/base.css            棋盘尺寸变量化 + 移动端断点 + App 壳 + .sc-nav + 速查卡 + 脏胶囊
game_assist_tools/endless_setup/static/index.html              棋盘行内 grid -> var(--cell)；#colSlots/#colBoard；
                                                               #mNav 底部导航；⤢ 按钮；引入 44 / 45
game_assist_tools/endless_setup/static/js/08-board-data.js      gridTemplateColumns 走 var(--cell)
game_assist_tools/endless_setup/static/js/27-jobset-board.js    jobNudgeSelected / 棋盘缩放 / 吸附栏 ↑↓ / dataset 契约
game_assist_tools/endless_setup/static/js/29-jobset-init.js     绑定 #boardZoomBtn + 恢复缩放
game_assist_tools/endless_setup/static/js/43-jobset-cell-queue.js  方块 ← → + 提示文案
game_assist_tools/endless_setup/HANDOFF.md                     §10.11 / §10.12 / §10.13 + §0/§0.1/§1/§11 同步
```

**编辑器（2026-11-01 收工时实测）**：

```
node --check static\js\*.js            → 40 个文件，0 失败
node tests\repro_undo_boss.js          → 撤销/链条一致性 + boss 分离（25 条）
node tests\repro_copy_scope.js         → 复制阵容两侧复选框（含"都不勾=拒绝"）
node tests\repro_slot_compact.js       → 槽位压实 + 替换指定表 + 删除这株 + 载入压实
                                          （第 7/7b/8/9a/9b/9c/10 节 = 多选目标 / 正在编辑默认勾
                                           / boss 追问两分支 / 同植物跳过 / 面板左右并排结构）
node tests\repro_cell_queue.js         → 格内落子方块窗（§10.8）：本格重排 / 单个删除 /
                                          Ctrl+右键清空整格 / 单次循环分组隔离 / 上下文失效保护
                                          / 弹窗 DOM 结构（46 条）
node tests\repro_shuipi.js             → 水皮场景回归
node tests\repro_reserved.js           → 预留接口（§10.10）：8 节 —— 注册表齐全 / 全部未实现 /
                                          导出默认值 / 导出配了值 / 读回(含脏数据) / 摘要+关别过滤
                                          + 编译恒空 / 预留落子动作不可达
node tests\fuzz_drag.js 200 100        → 200 会话 × 100 操作，0 个会话有首错
Get-ChildItem -File . -Filter zz*      → 空（临时脚本必须删干净，见 §8）
```

**运行时（Python，2026-11-01 实测）**：

```
selfcheck.py                       →  全部通过
                                     第 8 节 form 21 条 / 第 9 节 tap 8 条
                                     第 10 节 squad 14 条（含与真实 pipe 对照）
                                     §18 世界 case（改为「注入当前世界的恰好 16 个」）
                                     §22 预留接口 38 条（含 JS↔PY 注册表漂移比对）
check_resource.py assets/resource  →  All directories checked
check_graph.py                     →  仅预存在空壳告警，无悬挂引用（见下方更正）
```

> **更正**：§9 曾写 `check_graph.py` 报「3 个空 next」，后来记成 6 个。**2026-11-01 实测是 10 个**，
> 且全部为预存在、非本轮引入（本轮没碰任何 pipeline 文件）：
> `01_endless_plant_ref.json` 的 `无尽挑战_检查是否需要选植物`；
> `0300_endless_fight.json` 的 `无尽局内_单次种植` / `无尽局内_循环种植` / `无尽局内_恭喜过关` /
> `无尽局内_继续挑战_守卫` / `无尽挑战_jumpback_继续挑战` / `无尽挑战_完成`；
> `endless_end_or_loop.json` 的 `无尽挑战_结束`；`endless_html_ref.json` 的 `无尽挑战_编辑作业集`；
> `endless_out.json` 的 `无尽挑战_提示_返回地图`。都是运行时注入的空壳 / 自我终止节点。
> 另注：`check_graph.py` 退出码为 **1**（`sys.exit` 在有问题时），属预期。

本轮（2026-11-01：**预留接口**，见 §10.10）改动文件：

```
agent/jobset/reserved.py          ★新增  预留接口注册表（解析 / 恒空编译 / 提示文案）
agent/jobset/engine.py                    Table: pre_battle / pick_favorite / pick_tiers
                                          JobSet: world_chains / mode_check（一律缺省=不变）
agent/jobset/dsl.py                       GENERIC_RESERVED 分支：见到预留 id 只报「未实现」
agent/jobset/compile.py                   RESERVED_SEG_TYPES：预留落子动作告警后跳过
                                          （绝不退化成 click —— 那是静默错动作）
agent/jobset/runtime.py                   _reserved_notice（只 log 不 override）+ 两个调用点
                                          JobSetLoad / _inject_lineup；重置清去重集合
agent/jobset/selfcheck.py                 §22 预留接口 38 条；§18 世界 case 断言改「注入的 16 个」
.../static/index.html                     ★ 引入 16-jobset-reserved.js（15 之后、20 之前）
.../static/js/16-jobset-reserved.js ★新增  四张注册表 + 默认值 + 导出/读回 + 恒空编译入口
.../static/js/20-jobset-core.js           jobNewTable 调 jobReservedDefaults
.../static/js/27-jobset-board.js          jobBuild 导出 表级/作业集级预留字段
.../static/js/28-jobset-io.js             jobApplyLoaded 读回；jobResetEditor 清空
.../tests/repro_reserved.js       ★新增  预留接口回归（8 节）
```

本轮（2026-10-01：切换形态 + 点击格子 + 落子动作注册表 + 重复落子）改动文件：

```
agent/assets/resource/coords.json           槽1..槽8切换形态 坐标（用户提供）
agent/jobset/dsl.py                          GENERIC_FORM_* / GENERIC_SLOT_CLICK（驱动表）
                                             generic_dsl 新增 params 参数袋 + slot/times
                                             chain_dsl 对 tap 类不设起点
agent/jobset/runtime.py                      _build_chain_nodes 透传 params；
                                             ★ 植物槽白名单不再一刀切（否则新动作静默丢弃）
agent/jobset/selfcheck.py                    第 8 节 form 21 条 + 第 9 节 tap 8 条断言
.../static/index.html                        #moreList/#morePicker/#boardMoreList 三个弹窗；
                                             引入 15-board-actions.js
.../static/js/15-board-actions.js   ★新增   落子动作注册表（唯一扩展入口）
.../static/js/08-board-data.js               标记渲染走注册表；统一类 job-mark/-img；
                                             JOB_CELL_MAX_MARKS + 「+N」角标
.../static/js/21-jobset-levels.js            placePlantOnBoard 走注册表；★ 放开同格重复
.../static/js/22-jobset-chain.js             jobAllSlotKeys / jobSlotKeyOf 走注册表
.../static/js/23-jobset-end.js               重载时保留 slot/times
.../static/js/24-jobset-fields.js            JOB_FORM_ACTION / 参数声明系统 /
                                             jobBuildParamControl / JOB_UI_IMG.tapcell
.../static/js/27-jobset-board.js             段<->步骤 保留参数；chip 摘要+展开；
                                             导出带参数；左侧落子区注册表渲染
.../static/js/28-jobset-io.js                slotModes 默认值走注册表
.../static/js/29-jobset-init.js              slotModes 默认值走注册表；绑定棋盘「更多」
.../static/js/30-jobset-generic.js           #moreList/#morePicker 两级弹窗；chip 兜底
.../static/css/base.css                      #morePicker/#moreList/#boardMoreList 样式；
                                             统一 job-mark/-img；.job-overflow 角标
```

本轮（编队注入适配 Or 节点，见 §2.1）改动文件：

```
agent/jobset/runtime.py     具名分支 expected 注入（识别编队1/2）；
                            _squad_param 改走 any_of（顶层 expected 对 Or 无效）
                            typing 补 List
agent/jobset/selfcheck.py   第 10 节 squad 14 条（含与真实 pipe 对照的漂移检测）
assets/resource/pipeline/endless_ref/02_endless_plant_choose_ref.json
                            （用户改动：切换编队序号 1 个 any_of -> 2 个）
```

本轮（编队 + 槽位同步 + 补给 + 快捷键 + 关卡融合）改动文件：

```
agent/jobset/engine.py            Table.squad / lineup_at 暴露 squad
agent/jobset/runtime.py            _squad_param / _inject_squad（4 处注入）
agent/jobset/level_tracker.py     DEFAULT_PENALTY 10 -> 30
agent/jobset/selfcheck.py         断言改为常量推导
game_assist_tools/endless_setup/static/index.html         换阵下拉 + 编队号 + 去掉 #supplyPinned
game_assist_tools/endless_setup/static/css/base.css       删掉固定项样式
.../static/js/21-jobset-levels.js  编队号夹在 1-6
.../static/js/25-jobset-supply.js  「查看」不进补给顺序区
.../static/js/26-jobset-supply-pick.js  「✓ 已选择」角标
.../static/js/27-jobset-board.js   W/S/F 快捷键、槽位植物同步、squad 导出
.../static/js/28-jobset-io.js      squad -> lineupMode/deckNo 反向同步
```

本轮（「更多」动作常驻 + W/S 可达性，见 §10.3.2）改动文件：

```
.../static/js/22-jobset-chain.js   ★新增 jobBoardActionHasPlacement / jobBoardActionCycleable
.../static/js/27-jobset-board.js   ★删 JOB_SLOT_CYCLE 常量 -> jobSlotCycleList(cur) 函数
                                   jobRenderSlots 常驻判定改走 jobBoardActionHasPlacement
.../static/js/08-board-data.js     renderAllBoards() 补 jobRenderSlots()；
                                   initTabs 切关时清掉扩展动作的选中态
```

---

## 12. 环境版本约束（踩过一次坑）

### maafw 版本必须与 VS Code 插件对齐

```
requirements.txt :  maafw==5.13.0
.venv 实际       :  5.13.0
插件预期         :  5.13.0   （Maa Pipeline Support / nekosu.maa-support 513.0.0）
```

**不对齐的后果**（实测报错）：

```
[ERR][AgentClient.cpp][L179] Protocol version mismatch
  client: ["v5.12.2"=v5.12.2] [kProtocolVersion=7]
  server: [resp.version=v5.14.2] [resp.protocol=8]
[ERR][AgentClient.cpp][L181] Please update AgentClient
→ AgentClient connect failed → agentStopped
```

**成因**：提交 `675675b`（"perf:更新maafw和mfa版本"）把 `maafw` 从 `5.10.4`
升到了 `5.14.2`，而插件当时只到 `5.12.2`（protocol 7），项目侧是 protocol 8。

**修法**：`6e4ae13`（"将仓库的maafw版本降到与插件对齐的版本"）降到 `5.13.0`。

> ⚠️ **以后再升级 `maafw`，先确认插件支持到哪个版本**。
> 插件内置的预期版本可以从它的 `out/extension.mjs` 里查到：
> `@maaxyz/maa-node` 的 `devDependencies` 值。

### VS Code 插件下载 framework 卡住

插件下载源**不读** `~/.npmrc`，它有自己的内置表：

```js
static registries = {
    npm:  "https://registry.npmjs.org",     // 默认，国内常超时
    cnpm: "https://registry.npmmirror.com"  // 淘宝源
};
```

切换方式：`Ctrl+Shift+P` → **`Maa: 选择下载源`** → 选 `cnpm`。

下载卡死时会在
`%APPDATA%\Code\User\globalStorage\nekosu.maa-support\native\install\`
留下空的 `.prepare-*` 暂存目录和 `native.lock` 锁，
**需要完全退出 VS Code** 再重试。

### 其他环境事实

| 项 | 值 |
| --- | --- |
| Python | `.venv`（3.12，**无 flask**）；Flask 工具用 `D:\ana\python.exe`（flask 1.1.1） |
| 启动网页 | 双击 `pvz.bat`（自动挑带 flask 的解释器），端口 **5000** |
| 无头浏览器 | `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe` |
| 补给图片素材 | `game_assist_tools\endless_setup\static\supply\` |
| 退出看门狗 | `agent/exit_watchdog.py`：关闭宿主（MFA/VSCode）时 `AgentServer.join()` 不返回，python.exe 残留。基础路径=**祖先进程监控**（toolhelp32 快照记录祖先链 **最多 6 层** 的 PID 与 exe 名，1.5s 轮询，消失或 PID 被复用即判宿主已关 → 2s 后 `os._exit`；2026-10-07 从 2 层放宽——扩展链路变成 `python <- powershell <- Code.exe`，Code 在第 3 层，2 层够不到导致 dev 模式失效、"停任务即退"不武装）。**VSCode 扩展宿主（祖先含 Code.exe）额外武装停止即退出**，双保险：① `Tasker.Task` 终态事件 sink（客户端是否转发没保证）；② 长动作循环里的协作检查 `_stopped()`（custom_select_plant）观测到停止即 `on_task_stopped()`——**action 运行期间是唯一可靠观测点**（句柄有效；action 外即被回收）。扩展每次 startTask 会 agent start race 重拉死进程 → 停=自杀=下次跑新代码（dev 循环刚需；扩展复用进程导致旧代码驻留，容易误判"改动没生效"）。**桌面端 MFAAvalonia 绝不停止即退**：它停任务后不重拉只复用，自杀后第二次任务 custom 全废（2026-10-04 打包版实测）。轮询 `tasker.running` 路线废弃（句柄 action 结束即回收，报 `tasker not found`/误自杀）。⚠️ `_stopped` 必须查 `stopping` 而不只 `running`——停止期间 running 要等当前 action 返回才变 False（鸡生蛋），SelectPlants 曾因此停任务后还多滑 20s |

---

## 12.1 ★ 作业集目录必须在「包外」（2026-10-30 踩坑）

**现象**：用户更新一版就发现本地作业集全没了。

**成因**：2026-09-30 的 `perf:更换打包目录地址` 把作业集从
`<根>/assets/resource/jobs` 挪进了 MaaFramework 的资源目录
`<根>/resource/jobs`。安卓端 `<根>` 是 MaaFwApp 的 **pi 解包树**，而
`resource/` 是包里带的**根级条目**：

- App 升级时 `versionCode` 与 `pi/pi.version` 标记对不上 →
  `PiInstaller.install(wipe=false)` 先按上一份包的清单把
  `resource/`、`agent/`… 整棵 `deleteRecursively()` 再重解；
- 设置页「重新解压资源」走 `reinstall()`，`wipe=true` 直接把整棵 pi 删掉；
- 包里又没有作业集（`prepare_android_pi.py` 明确清掉），重解后就是**空白**，不可恢复。

MaaFwApp 自己的契约写在 `Android/MaaFwApp/INTEGRATION.md`：
> 更新只整体替换新包根目录下有的条目（`resource/`、`tasks/`、`agent/` 这些），
> 其余不动。所以记录、缓存放 `debug/`、`config/` 这类包里没有的目录。

**现在的位置**（唯一口径：`agent/jobset/engine.py` 的 `jobs_dir_for()`，
`pvz.py` / `pvz_android.py` 各留一份同口径实现，selfcheck §21 断言不漂移）：

| 布局 | 作业集目录 | 为什么安全 |
| --- | --- | --- |
| 安卓（`<根>` = pi 解包树） | `<根>/../jobs` | 与 `pi` 同级；升级只替换包内根级条目，重解资源也不会删它 |
| 桌面发行包 | `<根>/jobs` | 包里没有 `jobs/` 这一项，差分更新/解压覆盖都不碰 |
| 开发仓库 | `<根>/assets/resource/jobs` | `.gitignore` 已排除，测试夹具也用它 |

**迁移**：`migrate_legacy_jobs()` 会把历史位置（`<根>/resource/jobs`、
`<根>/assets/resource/jobs`）里的 `*.json` 搬到新位置，同名不覆盖；
agent 在 `load_jobset()` 前搬一次，网页端在启动时搬一次。

**以后再加新功能**：**任何用户数据都不要写进 `resource/`、`agent/`、
`game_assist_tools/` 这三个根级条目**，否则下次更新一起没（`debug/`、
`config/` 是包外安全区的惯用名）。

---

## 13. 归档：历史设计文档（2026-10-03 并入本节，原独立文件已删除）

> 三份文档的**有效信息全部压在这里**，实施过程细节（阶段勾选清单等）去 git 历史里找。
> 运行时会被代码读取的 md 只有 `agent/select_plant/植物中英文对照表.md`（数据表，不在此列）。

### 13.1 作业集数据流重构定案（原 `REFACTOR_PLAN.md`，阶段 1–6 已于 2026-10-02 收官）

- **总原则**：HTML 负责「算」，运行时负责「盖」。作业集 JSON 里**没有** pipe 字段；
  `compiled` 预编译块（`format:2`）在编辑器保存时生成，运行时 `override_pipeline(compiled)` 零翻译。
  ⚠️ **改了 `agent/jobset/compile.py` 必须重启编辑器再重存作业集**：编辑器是常驻进程，
  Python 模块缓存不更新，重存烘焙的还是旧 override（2026-10-04 踩过：加了
  `无尽挑战_失败` 进链 next，重存三次都还是旧的——杀编辑器进程重开才好）。
- **覆盖顺序钉死**：compiled 先盖，编队/补给/选卡后盖（后盖赢）；
  永不覆盖 `无尽局内_继续挑战.next`（顶掉训练模式的血泪）。
  三链 next = `[继续挑战 → 收尾(有收尾链时) → 无尽挑战_失败 → 落点]`，顺序=优先级；
  `无尽挑战_失败` 节点在 `endless_ref/endless_out.json`，失败后行为由
  interface 选项「无尽挑战_失败后选项」over（停止/重置/继续）。
- **关卡判断三件套**：boss = 头像模板匹配；结束 = 结算按钮匹配；
  关卡号 = 起始关卡 + 过关计数器（数字 OCR 不稳已砍，实测 81→21、87→89）。
  计数器挂在「点继续挑战/继续训练」之后——重开不经过该点，天然不误加；
  boss 关对齐 5 的倍数自愈。状态行刷新时机 = 识别到「开始战斗」。
- **everyN 读作业集顶层**（历史上误读表级字段恒为 None → 恒为 10）。
- **端口僵尸事故**：Werkzeug 的 SO_REUSEADDR 在 Windows 允许多进程绑同一端口
  → 旧进程吃掉所有请求、日志被截断成只有启动行。`pvz.py` 启动前裸 bind 试占；
  排查用 `netstat -ano`（`Get-NetTCPConnection` 会漏报监听 socket）。
  **2026-10-04 起改为挤占接管**：端口被占时读共享 PID 文件
  `~/.maapvz_pvz_editor.pid`（格式 `pid|实例根目录`；不用 %TEMP%——会被运行环境
  重定向；不用 CIM/WMI——部分环境拒绝访问，exe 名用 toolhelp32 快照查）。
  规则：记录在案且**同根目录** + `--reuse`（OpenJobEditor 呼出）→ 复用退出；
  其余（pvz.bat 手动重启 / 外来检出 / 未登记的 python 残留）→ taskkill 接管；
  非 python 占用 → 报错退出不抢。⚠️ OpenJobEditor（agent/my_action.py）
  必须总是 `Popen pvz.py --reuse` 而不是"端口通了就直接用"——
  否则旧代码实例一直吃请求，接管逻辑永远不会执行（踩过）。

### 13.2 SelectPlants 局外 80 选卡 SPEC（原 `agent/select_plant/SPEC_endless_select.md`）

- **背景**：局外 80 选卡界面卡片**没有文字** → OCR 核对不可用；漏选必须报错而非默默跳过。
  模板在 `plant_ref_endless`（手动截图，目录结构同 `plant_ref_card`，`resolve_templates` 复用）。
- **设计**：不新建 custom，`SelectPlants` 全部开关化，**缺省值 = 旧行为**：
  `无尽局外选卡`（80 模式，隐含不做核对/槽位检查/占位填充）、`核对`、`占位填充`、
  `槽位上限`（仅单目标）、`尺度`（局外缺省 `[1.0]`，手截图同尺度）、`局外点击间隔`、
  `模板目录`（按模式自动选，`__file__` 相对推算，pipeline 不写绝对路径）。
- **严格顺序 + 当前帧优先**（两种模式共有）：放完一个**不回顶**，下一个先看当前帧；
  当前帧没有就**顺势往下滑**（2026-10-03 改，不再直接回顶），滑到底才反弹回顶；
  **触底反弹不算失败次数**——选中/点到任何东西就清零，连续 `最多重试`（默认 6）次
  触底都没进展才放弃。80 卡位顺序 = 优先级。
  旧「一帧多目标」模式**已废弃**（点击顺序由界面布局决定 ≠ 列表顺序）。
- **防呆**：按名除名——点过的植物移出待选集（重复点 = 取消选中）。
- **性能**：`_TPL_CACHE` 模板磁盘缓存（84 模板×多尺度每帧太贵）。
- **接线**：闸口节点 `无尽挑战_检查是否需要选植物` 的 `next` 留空，由 runtime
  `_apply_outer_pick`（挂在 JobSetLoad）按作业集 `outer_pick.mode` 覆盖分流：
  `auto` → 清空→自动选→确定；`oneclick` → 一键选择→确定；`confirm` → 直接确定。
  注入前先读 pipe 节点现有参数合并（`custom_action_param` 整体替换）。
  auto 但 plants 为空 → 退化为「复用当前配置」+ 告警，不卡界面。

### 13.3 SelectPlants 动态回顶 SPEC（原 `agent/select_plant/SPEC_backtop.md`）

- **回顶次数 = 本轮实际下滑次数 + 3**（每轮回顶后 `slide_count` 清零，+3 永远贴合列表真实长度）。
- ❗ **回顶坐标固定** `(381,401) → (381,611)`（往下刷 = 列表往上翻），
  **不能**复用滑动坐标的反向（实测有 bug）。
- **解耦**：`最多滑动步数`=40（单轮下扫上限）与 `最多重试`=6（回顶重扫上限）是两个计数器
  ——旧版混用导致最多只扫 6 屏，靠写死的 `repeat=30` 硬顶。
- `回顶.duration` 缺省 600（旧的 80 是配 30 连刷用的）；显式传 `回顶.repeat` 仍走旧固定次数。
- 验收 selfcheck：`agent\select_plant\selfcheck_backtop.py`。

---

## 14. 数据外置：改 JSON 就改界面（2026-12-10 ~ 12-11 收官）

> **本节是「加数据」的唯一入口文档。** 以前散在 `static/data/PLANTS.md`、
> `static/data/action/README.md`、`HANDOFF_JSON_化交接.md` 三份文件里，
> 2026-12-11 合并到这里，那三份已删除。
>
> 一句话：**所有手工维护的数据都在 `static/data/`，改完 Ctrl+F5 生效，不用改代码、不用重启。**

### 14.1 数据文件总表

| 文件 | 管什么 | 加东西要动哪 | 门禁 |
|---|---|---|---|
| `data/plants.json` | 318 条植物（name/en/rarity/rare/img） | 加一条 + 放一张 `plant/<en>.webp` | §8e |
| `data/refs.json` | 品质映射 / 卡背图模板 / 神器类型 / 植物属性定义 | 加品质 / 加属性 | §8e |
| `data/worlds.json` | 17 个世界名 + 立绘文件名 | 加世界 | — |
| `data/tags.json` | 标签分组 | 加标签 | — |
| `data/pendants.json` | 45 个挂件（名 + 图标） | 加挂件 | — |
| `data/artifact.json` | 38 件神器（含 bodies 子模式 dsl/img） | 加神器 | §8c |
| `data/mech.json` | 地图格子机制（按世界叠机制标记） | 加机制类型 / 改格子 | §8d |
| `data/action/board.json` | 落子动作（喂豆/铲子/点击格子…） | 加落子动作 | §8b |
| `data/action/generic.json` | 通用动作（点波/切换形态/滑飞弹…） | 加通用动作 | §8b |

**加载方式统一**（照搬 `plants.json` 的既有模式）：

```
fetch('/static/data/xxx.json')  →  填充全局变量  →  到达后补画一次
```

入口在 `14-onload.js`。动作清单由 `jobLoadActions()` 并行读取，加载成功后才调用
`jobInit()` 恢复缓存。首次绘制会规范化并写回动作链，过早恢复会丢掉加速等通用动作。
加载失败时保留草稿并提示重试。其余对照表在 `jobInit()` 后异步加载并补画。

**图片资源**仍在 `static/plant/`、`static/card_bg/`、`static/artifact/`、`static/button/`
等目录，由 JSON 用路径引用 —— **换图只换文件，路径不变就不用动 JSON**。

---

### 14.2 植物信息（`data/plants.json`）

#### 加一个新植物 = 两步

**① 往 `data/plants.json` 加一条：**

```json
{ "name": "新植物名", "en": "newplant", "rarity": "橙", "rare": 4,
  "img": "static/plant/newplant.webp" }
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `name` | ✔ | 中文名。**作业集里存的就是它**，改名等于让老存档失效 |
| `en` | ✔ | 英文代号。必须与图片文件名、`plant_ref_card` 模板目录名一致 |
| `rarity` | ✔ | 品质名：`白`/`绿`/`蓝`/`紫`/`橙`（必须是 `refs.json` 里登记过的） |
| `rare` | ✔ | 品质序号 `0~4`。**必须与 `rarity` 对得上**（门禁会拦） |
| `img` | ✔ | 立绘路径，相对 `static/` |

**② 把图片放到 `static/plant/<en>.webp`**（文件名必须等于 `en`）。

就这两步。不用改 JS、不用改 Python、不用重启。

#### 品质（rarity / rare）怎么用

品质决定三件事，**全部来自 `data/refs.json`，代码里没有硬编码**：

```jsonc
// data/refs.json
"plantRarity": {
  "白": { "rare": 0, "color": "#94a3b8" },
  "绿": { "rare": 1, "color": "#22a65e" },
  "蓝": { "rare": 2, "color": "#2d7aff" },
  "紫": { "rare": 3, "color": "#7c3aed" },
  "橙": { "rare": 4, "color": "#f5b40a" }
},
"cardBg": { "path": "static/card_bg/rare_{rare}.webp" }
```

| 用途 | 取值 |
|---|---|
| 卡背图 | `cardBg.path` 把 `{rare}` 换成序号 -> `static/card_bg/rare_4.webp` |
| 配色 | `plantRarity.<品质>.color` |
| 筛选按钮 | `rarities` 数组**倒序**生成（橙 → 白） |

**加一个新品质（比如「红」）**：① `rarities` 加 `"红"`（顺序有语义：局外选卡分布按它扣减）
② `plantRarity` 加 `"红": { "rare": 5, "color": "#dc2626" }` ③ 放一张 `rare_5.webp`。
界面筛选按钮自动多一个「红」，卡背图自动对上 —— 不用改代码。

> ⚠️ `rare` 序号必须**唯一且从 0 起连续**。跳号或重号会让卡背图串档，§8e 会拦。

#### 写错了会怎样（§8e 全拦）

| 写错的地方 | 后果（都是**静默错**） |
|---|---|
| `img` 指向的文件不存在 | 界面上一个**破图**（`onerror` 藏掉 = 看起来没图，不报错） |
| `rarity` 不在 `plantRarity` 里 | 卡背图永远退回白卡（看不出错） |
| `rare` 与 `rarity` 对不上 | 同一植物两处显示不同品质 |
| `en` / `name` 重复 | 选植物时永远选到第一个 |
| 新品质 `rare` 跳号/重号 | 卡背图串档 |
| 新品质没放 `card_bg/rare_<n>.webp` | 破图 |

#### 代码里的唯一出口（别在别处再写一份）

品质相关的四个函数全在 **`static/js/38-jobset-notes.js`**：

| 函数 | 干什么 |
|---|---|
| `jobRarityToRare(品质名)` | 品质名 -> 序号 `0~4`（未知按 0） |
| `jobPlantRare(p)` | 植物对象 -> 序号（`p.rare` 优先，其次查表） |
| `jobCardBgPath(序号或品质名)` | 卡背图路径（**别再手拼 `'static/card_bg/rare_' + n`**） |
| `jobRarityColor(品质名)` | 品质配色 |

> 2026-12-11 前这四件事散在 6 个文件里手拼（`08`/`27d`/`27e`/`32`/`43`/`48`），
> 加一个品质要改 6 处。现在全部走上面四个函数，§8e 会拦「又冒出一份手拼」。

**后端**读 `data/plants.json` 的入口：`pvz.py` 与 `pvz_android.py` 各有一个
`_load_plants_json()`（`/plants` 接口用）。它们还会扫模板目录，给每条植物**运行时注入**
`has_img` / `super` / `super_count` / `has_img_endless` —— 这些**不在 JSON 里**，是后端现扫的实况。

---

### 14.3 动作清单（`data/action/`）

`board.json` = **落子动作**（摆在棋盘上的：喂豆/铲子/点击格子…），用在左侧落子按钮区 + 「更多」弹窗。
`generic.json` = **通用动作**（直接插进顺序链的：点波/切换形态/滑飞弹…），用在棋盘右侧。

> **2026-12-10 起全部动作从 JS 搬到这里，这里是唯一真源。**
> `15-board-actions.js` 与 `24-jobset-fields.js` 里只剩加载器和空壳。

#### DSL 字段：两个名字，一眼分清性质

| 字段 | 值是什么 | 能不能直接粘去调试 |
|---|---|---|
| `dsl` | **完整串**，零占位符 | ✅ 能，原样就是运行时执行的动作 |
| `dslTemplate` | **模板**，带 `{名字}` | ❌ 不能，要先把占位符换成值 |
| `repeatParam` | 做几次由哪个参数决定（不写 = 1 次） | — |
| `dslPick` | `dslTemplate` 写成查找表时，拿哪个字段的值当键 | — |

**占位符只有两种**（没有循环、没有条件、没有坐标查找）：

| 占位符 | 换成 |
|---|---|
| `{名字}` | 该参数在段上的值；**段上没给值 = 这个动作不做**（不瞎猜） |
| `{ms秒}` | 毫秒转秒（`1000`→`1`，`500`→`0.5`），给 `sleep` 用 |

落子动作另有 `{src}` / `{dst}` / `{ms}` —— 落点来自棋盘，不是动作参数。

#### 字段速查

**`generic.json`（通用动作）**

| 字段 | 必填 | 说明 |
|---|---|---|
| `id` | ✔ | 段上的键，导出后是 `ga:<id>` |
| `name` | ✔ | 显示名 |
| `icon` / `img` / `desc` | | 图标与说明 |
| `button` | | `true` = 进棋盘右侧按钮组（只有 wave/bean/speed） |
| `inMore` | | `true` = 进「更多」弹窗 |
| `hidden` | | `true` = 无界面入口但仍是合法链段（如「等待」） |
| `params` | | 参数声明 `{ key, type:'int', label, min, max, def, prefix, suffix }` |
| `comboWatchOff` | | `true` = 原子连击（滑飞弹用） |
| `customPicker` | | `true` = 走专属弹窗（自定义动作用） |

**`board.json`（落子动作）**

| 字段 | 必填 | 说明 |
|---|---|---|
| `id` | ✔ | 存进作业集的键，如 `tapcell` |
| `name` | ✔ | 显示名 |
| `dslType` | ✔ | 没有 DSL 规格时决定 agent 怎么执行：`plant`/`feed`/`shovel`/`tap`/`artifactswipe` |
| `armedNo` | ✔ | W/S 选中编号，**≥9 且全仓不重复**（1-8 是植物槽） |
| `desc` / `icon` / `imgKey` / `img` | | 展示信息 |
| `builtin` | | `true` = 常驻不放「更多」 |
| `inMore` | | `false` = 不进「更多」 |
| `color` | | 左侧 chip 边框色 |

> `board.json` 的 `actions` 目前是**空数组** —— 内置四条（feed / shovel / tapcell / artifactswipe）
> 定义在 `15-board-actions.js` 里。同 `id` 会被忽略（内置优先）。

#### 动作最终编译成什么（BatchSwipe DSL）

每条链最终都变成 pipeline 节点的 `custom_action_param`，交给
`agent/actions/batch_swipe.py`（`BatchSwipe`）执行。

一条**完整**链长这样（`compile.py` 真实输出）：

```
开头不识别;
guard:无尽局内_恭喜过关|无尽局内_继续挑战_守卫|无尽训练_继续训练@@roi:642,580,312,135|312,583,312,135;
ref:无尽局内_继续挑战_守卫|无尽挑战_失败|无尽训练_继续训练;
swipe:种植物_初始化_第一个槽位,种植物_初始化_格子2_2,80;
click:下一波
```

拆开是三层：

| 层 | 例子 | 谁加的 |
|---|---|---|
| **链级前缀** | `开头不识别` / `guard:…` / `ref:…` / `@0.1` / `every:3` | `compile.py` 统一加，**不属于任何动作** |
| **动作序列** | `swipe:…,80` / `click:下一波` | 由各动作的 dsl / dslTemplate 按链顺序拼起来 |
| **分隔** | `;` 分动作 | — |

**动作级语法**（本引擎用到的部分）：

| 写法 | 含义 |
|---|---|
| `click:<坐标键>` | 点一下 |
| `swipe:<起>,<终>,<毫秒>` | 滑动（毫秒 = 滑多久，0 = 瞬滑） |
| `sleep:<秒>` | 等待（支持小数，如 `sleep:0.5`） |
| `multi:(f1,t1,ms;f2,t2,ms;…)` | 多指**同时**按下→移动→抬起（2~5 指） |
| `timed_wave:<坐标键>,<CPS>,<毫秒>` | 按目标频率点波 |
| `<动作>*<N>` | 连击 N 次，次间不插间隔，整体算 1 个动作 |

> ⚠️ `multi:(…)` 里的 `;` 是**手指分隔符**，不是动作分隔符。编译时按「顶层分号」切
> （`dsl.split_dsl_pieces()`），括号里的不切。**按裸 `;` 切会把一个多指动作拆成两个坏片段**
> ——这是 2026-12-10 修掉的真 bug。

**现有 9 个通用动作的真实编译结果**（已用 `dsl.py` 逐条实测比对）：

```
wave        click:下一波
bean        multi:(1阳光起始点,1阳光终点,100; …5 条)
speed       click:加速
timed_wave  timed_wave:下一波,15,5000
form        click:槽3切换形态;click:槽3切换形态    （slot=3 times=2）
missile     swipe:滑飞弹点位1,滑飞弹点位2,10*20    （times=20 ms=10 原子连击）
wait        sleep:1                                （ms=1000；500 -> sleep:0.5）
custom      click:下一波                           （act=swipe -> swipe:起点,终点,600）
artifact    click:神器_初始化_神器位置             （special -> 再跟子模式步骤）
```

**落子动作编译成什么**：由 `dslTemplate` 决定，不再写死在 Python 里。

| 占位符 | 替换成 |
|---|---|
| `{src}` | 起点坐标键（来自 `from`，或按 `dslType` 默认） |
| `{dst}` | 落点坐标键（`种植物_初始化_格子<列>_<行>`） |
| `{ms}` | 这一步的滑动时长（缺省 80） |

现有四条：

| 动作 | dslTemplate | 实际编译结果 |
|---|---|---|
| 喂豆 | `swipe:{src},{dst},{ms}` | `swipe:种植物_初始化_能量豆位置,种植物_初始化_格子2_2,80` |
| 铲子 | `swipe:{src},{dst},{ms}` | `swipe:种植物_初始化_铲子位置,种植物_初始化_格子2_2,80` |
| 神器拖拽 | `swipe:{src},{dst},{ms}` | `swipe:神器_初始化_神器位置,种植物_初始化_格子2_2,80` |
| 点击格子 | `click:{dst}` | `click:种植物_初始化_格子2_2` |

**要一个「从别处拖到格子」的新动作，不用改 Python**：

```json
{ "id": "dragcell", "name": "拖动", "armedNo": 14, "dslType": "tap",
  "from": "神器_初始化_神器位置",
  "dslTemplate": "swipe:{src},{dst},{ms}", "inMore": true }
```

模板可以写多段（`;` 分隔）：`"dslTemplate": "click:{dst};sleep:0.3"`。

**兼容**：老作业集导出的段里**没有** `dsl`/`dslTemplate` → `compile.py` 走原来的
`dslType` 硬编码分支，**行为一字不变**（153 例逐字比对验证过，见 14.6）。

#### 神器子动作也走同一套

`data/artifact.json` 里每件 special 神器的每个子模式都有 `dsl` —— **完整可粘的
`custom_action_param` 字符串**：

```json
"print": { "coord": "神器_初始化_相机粘贴", "label": "打印",
           "img": "static/artifact/artifact_camera/bodytype/print.webp",
           "dsl": "click:神器_初始化_神器位置;click:神器_初始化_相机粘贴;sleep:0.5;click:神器_初始化_相机粘贴" }
```

| 字段 | 含义 |
|---|---|
| `coord` | 这个子模式对应哪个按钮（界面/校验用，**不参与执行**） |
| `label` | 界面上按钮显示的文字 |
| `img` | 子模式按钮的**图标路径**（换图/换目录改这里，JS 不用动） |
| `dsl` | 完整执行串（原样执行，所见即所得） |

> `img` **不写是合法的** —— 退回老规矩 `static/artifact/<en>/bodytype/<key>.webp`。
> §8c 会对着磁盘查文件存不存在，写错就是一个**没有报错的破图**。

**四种数据的区别**：

| | 场景 | 占位符 |
|---|---|---|
| 通用动作 `dsl` | 没有变量 | 无（完整串） |
| 通用动作 `dslTemplate` | 带界面参数 | `{参数名}` `{ms秒}` |
| 落子动作 `dslTemplate` | 有「落点格子」的动作 | `{src}` `{dst}` `{ms}` |
| 神器 `bodies[*].dsl` | 固定几步，没有变量 | 无（完整串） |

#### ⚠️ 关键限制：界面能加 ≠ 运行时能跑

**编辑器只负责「配」，真正的执行在 Python 那边（`agent/jobset/dsl.py`）。**

- 落子动作 `dslType` 写错、又没给 `dslTemplate` → `compile.py` 没有对应分支 → 该段运行时被跳过
- 通用动作 `id` 全新、又没给 `dsl`/`dslTemplate` → `generic_dsl` 没有分支 → 编译时告警「预留」，**不会乱点**

两种情况都**不会静默做错事**，但也不会执行。加载时 `console.warn` 会明确告诉你。

**反过来：写了 `dsl`/`dslTemplate` 就不需要 Python 有对应分支** —— 只要坐标键在
`agent/assets/resource/coords.json` 里，它就能跑。这是「改 JSON = 改执行」的全部意义。

**写错了会怎样**：

| 写错的地方 | 后果 |
|---|---|
| 坐标键不在 coords.json | 这个动作**不做**，日志报「坐标表里没有「X」」 |
| `{参数}` 没在 params 里声明 | 运行时取不到值 -> 动作**不做** |
| `{参数}` 声明了但段上没值 | 动作**不做**，日志报「段上没给值」 |
| `repeatParam` 指向不存在的参数 | §8b 直接红 |

**一律「宁可不做，也不点错位置」。**

#### 要加一个「真能跑」的新动作

**情况 A：能写成动作串（不用改 Python，推荐）** —— 直接在 `dsl`/`dslTemplate` 里写 BatchSwipe 动作串。

**情况 B：要拼出「动态结构」（要改 Python）** —— 比如「多指」，手指数由用户当场勾选，
动作串长度都定不下来。只能在 `agent/jobset/dsl.py` 的 `generic_dsl` 里加分支：

1. `dsl.py` → `generic_dsl` 加 `elif aid == "xxx":` 分支，拼出 BatchSwipe DSL
2. `generic.json` 加一条（**不要**写 `dsl`/`dslTemplate`，让 Python 分支接管）
3. `52-jobset-actions.js` 的 `JOB_GENERIC_IDS_KNOWN` 加上 `'xxx'`
4. 跑 `selfcheck.py`

**落子动作同理**：`compile.py` 的起点分支加 `elif typ == "xxx":`，`board.json` 加一条，
再把 `'xxx'` 加进 `52-jobset-actions.js` 的 `JOB_DSL_TYPES_OK`。

> ⚠️ 改**已有作业集在用**的动作 `id`，那些作业集会读不回（存档里存的是 `id`）。
> 改 `id` 等于让老数据失效，要改先问一下。
>
> ★ 改 `dsl`/`dslTemplate` **不影响已插入的段** —— 插入时会把规格快照进段，
> 老段照旧按当时的样子跑。想让老段用上新写法，重新插一次即可。

---

### 14.4 其他数据（简表）

| 文件 | 结构要点 |
|---|---|
| `data/worlds.json` | `worlds[] = { name, img }`。**顺序 = 选择世界弹窗顺序**；立绘路径在这里 |
| `data/tags.json` | `groups[] = { name, tags[] }`。分组只影响排版；平铺白名单由它现算 |
| `data/pendants.json` | `pendants[] = { name, img }`。中文名 -> 图标 |
| `data/artifact.json` | `artifacts[] = { name, en, type, desc, img, defaultBody?, bodies? }`。`type` = click/swipe/hold/special |
| `data/mech.json` | `types{ 类型: {icon,label} }` + `worlds{ 世界: {verified,boss,mark,note,cells} }` |

**`mech.json` 专有规则**（坐标口径与闸门）：

- `cells` 坐标 = `[行(1-5), 列(1-9), 类型]`，从 1 起 —— **与棋盘角标相反**（C = 列、R = 行）
- `verified:true` **才渲染**（其余世界只是草稿，不上棋盘）—— 无尽机制与普通关不同，只能实测
- `boss:false` = boss 棋盘不画；`mark:false` = 只刷底色/描边，不插图标和悬停说明
- 同一格多机制 = 写多条（地宫 2,8 / 3,6 / 4,8 同时是坑道和兵马俑 -> `base.css` 画灰棕斜纹）
- 新机制类型 = `types` 加一条 + `base.css` 加 `.cell.mech-bg-<类型>`（**只加 types 不加 CSS = 有类名没样式**）
- 世界名必须与 `data/worlds.json` 的 name 完全一致，否则**永远选不到**
- 纯显示层：不参与导出、不影响落子、不进作业集数据

---

### 14.5 门禁

改完 `static/data/` 下任何文件后跑（在 `game_assist_tools\endless_setup` 下）：

```powershell
node tests\repro_registry.js      # §8b 动作 / §8c 神器 / §8d 机制 / §8e 植物
node tests\repro_action_dsl.js    # 动作 DSL 的跨语言契约（编辑器写 ↔ Python 读）
```

| 小节 | 查什么（**全是静默错**） |
|---|---|
| **§8b** 动作 | `dslType` 是 agent 认的类型 / `armedNo` 撞号或 `<9` / `imgKey` 有对应图 / `id` 重复 / 参数是 `int` 型 / `dsl` 里**不许**有占位符 / `dslTemplate` 占位符声明过 / `repeatParam` 指向真实参数 / 不许旧语法（`{@坐标}`/`{#i}`/`repeat:`/`combo:`） |
| **§8c** 神器 | `name`/`en` 不重复 / `type` 合法 / `special` 必须有 `bodies` / `bodies[*].coord` 在 coords.json 里 / `bodies[*].img` 文件真实存在且以 `static/` 开头 |
| **§8d** 机制 | 世界名在 `worlds.json` 里 / 类型已登记 / 坐标不越界 / 每类型有 `.cell.mech-bg-*` 样式 / `verified:true` 必须有格子 / 40 只读新路径 |
| **§8e** 植物 | `img` 文件存在 / `rarity` 已登记 / `rare` 与 `rarity` 一致 / `name`/`en` 不重复 / 品质序号唯一且连续 / 每档卡背图存在 / 没有第二份手拼或第二份 `RARITY_TO_RARE` |

`repro_action_dsl` 查**跨语言**这一侧：

- 四个快照点（插入 / 导出 / 存盘 / 段⇄步骤）都带上了 DSL 规格
- Python 读的字段名与编辑器写的完全一致
- 每条动作的规格形状合法、占位符都声明过
- 旧引擎函数已删除，但「认旧语法并忽略」的能力还在（老作业集不能炸）

Python 侧另跑：

```powershell
.\.venv\Scripts\python.exe -X utf8 agent\jobset\selfcheck.py    # 含 §8z 动作 DSL 规格
```

---

### 14.6 这一轮踩过的坑（压缩，别重犯）

#### 设计上

1. **把简单问题复杂化**：用户要的是「能改 JSON」，第一版做成了「能写模板语言」
   （`{@坐标}` / `{#i}` / `repeat:` / `combo:`，约 250 行引擎）。多出来的表达能力
   没换到易用性，反而增加学习成本 —— **已全部推倒**，现在只有 `dsl`（完整串）和
   `dslTemplate`（`{名字}` + `{ms秒}` 两种占位符）。
2. **没先确认格式就跑**：用户给了明确样例串，却按自己的理解设计了另一套语法。
   **涉及设计取舍的改动，先贴一个小样例确认格式再动手。**
3. **字段命名绕**：模板叫 `dsl` 但值不是 DSL。现在名字本身说明性质：
   `dsl` = 能直接粘去跑，`dslTemplate` = 不能。
4. **中间过程没让用户看**：一次改 22 个文件才汇报，返工成本高。

#### 实现上（两个真 bug，已修）

| bug | 表现 | 现在 |
|---|---|---|
| `multi:(…)` 被按裸 `;` 切开 | 捡豆编译成两个坏片段（`坐标表里没有「(1阳光起始点」`） | `split_dsl_pieces()` 按**顶层**切 |
| 旧模板路径吞掉 `comboWatch` | 滑飞弹设了「原子连击」却展开成 20 条（不识别失效） | 旧语法段回落到硬编码分支，`comboWatch` 重新生效 |

#### 行为一致性怎么保证的

新建离线基线脚本（**不入库**），把「动作 × 参数组合 -> 编译结果」全量落盘，改前改后逐字比对：

```
通用动作 114 例 + 落子动作 39 例 = 153 例
比对结果：不一致 0 例
```

覆盖：9 个通用动作 × 各种参数/连击/越界值、5 种落子动作 × 有无模板/起点/时长、
预留动作、未知动作、旧语法段、神器 5 个子模式。另有 1 例**故意**差异
（就是上面第二个 bug），脚本里显式白名单标注。

**方法论**：「先把改前的编译结果全量落盘，改完逐字 diff」——以后改 `dsl.py`
建议照做。品质映射（14.2）也是同款验证：318 条植物逐条比对 `jobPlantRare` 结果。

#### 新增的 Python API（`agent/jobset/dsl.py`）

| 函数 | 干什么 |
|---|---|
| `dsl_spec_of(seg)` | 取段上的规格（`dslTemplate` 优先，其次 `dsl`；查找表按 `dslPick` 查） |
| `render_dsl(spec, values)` | 把 `{名字}` 换成值 —— **只做这一件事** |
| `dsl_missing_coords(spec, coords)` | 校验坐标键真实存在，否则整段不做 |
| `split_dsl_pieces(text)` | 按**顶层**分号切动作（`multi:(…)` 里的 `;` 是手指分隔符，不切） |
| `repeat_pieces(pieces, n, gap, watch)` | 连击展开（单片段 + `watch=False` → 原生 `*N`） |
| `compile_dsl_spec(seg, coords)` | 上面几样串起来，返回 `{dsl, missing, count}` |
| `is_legacy_dsl(spec)` | 认旧语法 → **忽略**该字段（老段回落硬编码，绝不硬渲染） |

`generic_dsl()` 与 `compile.build_chain_nodes()` 都是「规格优先，编不出就报错不做」。

#### 迁移类改动的一般做法（三次都用这套）

| 步骤 | 做法 |
|---|---|
| 1 | 新文件**字节级复制**（比 SHA256），不是手抄 |
| 2 | 逐项比对语义等价（38 条神器逐条 / 17 个世界逐格 / 318 条植物逐条） |
| 3 | 读取方**新路径优先**，旧路径兜底 |
| 4 | 门禁断言「新路径存在 + 旧路径不许再被引用」 |
| 5 | 确认无误后删旧文件，再把兜底分支移除、门禁断言反转 |

> ⚠️ **兜底只认 404**：新文件存在但**写坏了**（JSON 语法错）必须原地报错，
> 不能悄悄拿旧文件顶上 —— 否则会出现「明明改了 JSON，界面却没变」这种最难查的错觉。
> （`40-jobset-mech.js` 里就是这么写的，迁移结束后兜底已移除。）

## 15. 多链编排与作业执行

### 编辑种植顺序

- 空表从一条链开始。桌面点「种植顺序」，手机点「顺序」。点「添加链条」可以新建任意数量的链条，点链名可以改名、调整位置、复制或设置单次、循环、收尾、跳过。普通关和 Boss 关分别编排，共用表级重开换表规则。
- 槽位选链和棋盘角标共用类型色，灰色单次、黑色循环、红色收尾，白底横线表示未编排。普通关末尾的单次链默认标红，移到中间后恢复灰色。手选「收尾」或「单次」可固定标记，旧版 `id=end` 默认标红。标红的链在当前位置执行一次，放在中间仍会继续执行下一条链。
- Boss 关默认不加收尾链，末尾单次链仍为单次。需要时点「添加链条」，再选「收尾」。Boss 关无法识别最后一波，前面的循环链可按轮数或时间结束。已有作业的收尾链、结算、重开和回跳设置保留。
- 槽位、工具、通用动作和自定义动作都可选择实际执行链条或「未编排」。落子目标在当前页面按阵容表、关别和槽位或工具分别记忆。桌面可用下拉框、右键或 F 切换。落子后可在格内查看链条和执行位置。
- 单击动作可调参、移动、复制、移除或插入等待。桌面可拖到任意链条的指定位置或空链，松手不展开设置。按住 Shift 点击首尾两项可连选，拖动选中项即可整组移动。「多选」支持全选本链、批量调参和设置无间隔组。有机界面可点星图定位动作，手机可收起星图。
- 「添加动作」支持新建与搜索复用。复用的动作共享连击和滑动时长等参数，执行位置各自设置频率和无间隔组。「移除这步」只移除当前执行位置。彻底删除会移除所有引用，植物还会从棋盘移除。
- 可从「未编排」直接拖入链条，也可点开动作调参或指定链条。点垃圾桶可直接删除该动作和对应棋盘落点。点「撤销」可恢复。
- 关闭、返回棋盘、按 Esc 或点「完成」会应用到本地草稿。点「取消」放弃本次编辑。输入无效时留在编辑器中。切表或切关前会提示应用草稿。刷新或离开页面时，浏览器在 `pagehide` 时应用有效修改。
- 只有作业集主界面的「保存此作业集」会打开命名框，确认后才会编译、写入文件并设为当前。取消命名保留草稿。未保存提示只显示状态。

### 链条执行规则

| 设置 | 实际执行 |
|---|---|
| 单次、循环、跳过 | 单次执行全部动作一次。循环链从头到尾跑一遍算一轮。跳过保留配置。 |
| 附带动作 | 循环链里的每一步都能单独设置。点「附带动作」旁的问号可查看示例。比如补种保持每轮都执行，喂豆选「每几轮执行一次」并填 3。每执行 3 轮，就喂豆一次。单次和收尾链不显示此设置。 |
| 循环结束条件 | 默认在中间跑 3 轮，在末尾一直循环到本局结束。可选跑够轮数、计时结束、轮数或时间先到、轮数和时间都到，普通关还可选检测到最后一波。0 轮表示已达到轮数条件。手动设置的条件随链条移动。 |
| 计时 | 从本链开始或从本次进局开始执行时，包含等待和轮间间隔。到时可做完当前动作或跑完本轮。一次动作展开的多个点击和动作后等待会一起完成。 |
| 空链条 | 通常直接跳过。启用末波信号的空循环仍等待既有末波识别，避免旧作业提前收尾。 |
| 最后一条链 | 先按配置等待。单次链执行一次，有限循环达到结束条件后退出，随后按设置等待结算、重开本关或回到指定链条。选择「一直循环」且有可执行动作时，持续到本局结束，不执行收尾处理。回跳按链条 ID 寻址，重新计轮及本链时长，保留本局计时。回跳后整段都没有执行动作时转为等待结算。 |

### 维护与验证

1. `53-jobset-blocks.js` 使用 `blockRef` 关联棋盘项和通用动作。旧作业首次编辑时按有效动作、末波等待和跳转目标生成链条，保留旧参数。仅查看和取消不改写。`54-jobset-block-editor.js` 统一管理链条和动作草稿及撤销历史。`49-organic-sequence.js` 负责舞台，`55-jobset-block-space.js` 按实际链条绘制星图。无 WebGL 时使用 Canvas 预览。
2. 编辑态使用 `blockPlan` 与 `bossBlockPlan`。`finishing` 记录手选颜色，`autoRule` 记录循环条件是否跟随位置。已有明确条件的旧循环保持原设置。`27f-jobset-export.js` 生成 `non_boss.chain_blocks` 或 `boss.chain_blocks`，只带实际的 `rule`，保留旧版存储字段以兼容动作解析。两个服务的 `/list_jobs` 都返回 `chain_blocks_version`。旧进程缺少该标记时网页会阻止写盘，避免丢失编排。
3. `engine.py` 校验，`compile.py` 复用原有动作编译器，`runtime.py` 注入普通和 Boss 变体。进局经过重开计数后，`BatchSwipe` 调用 `agent/actions/chain_blocks.py` 调度。结算与失败优先于下一条链，末波只结束对应循环链条。
4. 从仓库根运行 `agent/jobset/test_chain_blocks.py` 和 `agent/jobset/selfcheck.py`，均用仓库虚拟环境。当前未选作业时给自检传 `--job <已有文件名去掉 .json>`，不改当前选择。编辑器目录下另跑 `tests/repro_blocks.js`、`tests/repro_block_editor.js`、`tests/repro_action_reload.js`、`tests/repro_custom.js`、`tests/repro_dirty.js`、`tests/repro_registry.js` 和 `tests/repro_job_storage.py`。

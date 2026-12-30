# AGENTS.md — MaaPvz 协作铁律（精简版）

PVZ2 自动化（MAA 框架）。详细开发规范见官网：
**[开发规范 — MaaPvz 用户文档](https://daoyanxiaoz.github.io/Maapvz_User_md/开发规范.html)**
（本页只列不可违反的硬规则与门禁命令；理由、示例、表格都在官网那篇。）

请使用 [everything-maa](https://github.com/KhazixW2/Everything-Maa/tree/main) 中专门为 coding agent 提供的 skills

## 术语约定

用户未特别说明时，「作业集」和「作业集编辑器」默认指无尽挑战的作业集和编辑器。只有用户明确提到「自动打关」（AutoPlay）时，才按自动打关的作业集和编辑器理解。

## 铁律（不可违反）

1. **无尽机制只信实测/拆包**——普通关资料禁止推断无尽行为；推断结论必须标注「未验证」。
2. **快照原则**——runtime 的还原快照只收它自己改动的字段（通常 recognition/action/next）；
   pipe 里 `//会被覆盖` 标记的字段改动必须同步 runtime 对应快照常量，逐项核对还原值。
3. **不覆盖优于打补丁**——runtime 与 pipe 打架时，优先让 runtime 别碰该字段。
4. **英文资源路径统一用小写蛇形命名**（`lower_snake_case`）。`assets/resource` 下的英文目录和文件名一律小写，单词用下划线分隔，例如 `pipeline/endless_ref/04_endless_supply.json`。改名时同步更新 Interface 导入、Pipeline 模板和代码中的路径引用。
   植物模板文件名以 `植物中英文对照表.md` 中的英文名为准，使用小写。OCR 别名白名单制，不开模糊匹配。
5. **卡槽连续**——槽 1 起不允许中间空槽（游戏卡条紧排）。
6. **禁绝对路径**——一切路径从 `__file__` 相对推算；日志走 stderr 带模块前缀；
   Python 调用统一 `.\.venv\Scripts\python.exe -X utf8`。
7. **小步提交**——一次功能/修复一次 commit，提交前门禁全绿。
8. **AI 一律不许碰 `git commit` / `git push`**——提交与推送**只能用户本人执行**
   （2026-11-02 用户明确要求：「不要帮我提交啊」「所有 push 必须我自己来」）。
   AI 只改工作区文件；改完只列出「改了哪些文件 + 建议的 commit message + 跑了哪些门禁」，
   由用户自己决定怎么提交。**理由**：commit 错了还能 `reset`，push 出去就是远端历史。
9. **先找现成的，不擅自造新东西**——本项目已经为「加功能」备好了固定入口。
   新增功能**必须挂在既有入口上**；需要新能力时**改那个已有函数**，
   绝不在旁边长一个新的（`jobApplyDrop2`、`stepStoreNew` 这类一律禁止）：

   | 要加的东西 | 唯一入口 |
   |---|---|
   | 落子动作（喂豆/铲子/点击格子…） | `15-board-actions.js` 注册表（HANDOFF §10.3） |
   | 通用动作（点波/捡豆/切换形态…） | `24` 的定义 + `params` 声明 + `dsl.py` 的 `generic_dsl`（§10.2） |
   | 链条 / 格内 / 补给的排序写回 | `jobApplyDrop` / `jobMoveStepsToChain` / `jobCellQueueMove` / `jobCommitSupplyOrder`（§10.12） |
   | 改完数据的记录点 | `jobSaveLocal()`（§10.7-A，**改数据 → 重绘 → 最后记录**） |
   | 新弹窗 | `index.html` + `base.css` + `JOB_MODAL_SELECTORS` 三处登记（§10.7-E） |
   | 手机端新界面块 | `44-jobset-mobile.js` 的 `screenGroups()`（§10.13） |
   | 跨文件传值 | `dataset`，写方读方都要在（§10.14） |
   | 预留 / 未实现功能 | `16-jobset-reserved.js` ＋ `agent/jobset/reserved.py` 两边同改（§10.10） |

   **动手前先 `grep`**：同名函数 / 类名 / 常量是否已存在；存在就改它。
   改完自行核对以下四项
   ①关键函数被写了第二份 ②漏登记 ③预算被顶高（行内样式 /`!important`/原生弹窗）
   ④新落子动作忘了配图或 `armedNo` 撞号。

10. **在提交说明中记录模型和思考强度**。Agent 参与的改动，在 commit 正文末尾单独写一行 `模型：<模型名称>，思考强度：<强度>`。无法确认的字段填 `未知`，不得猜测。
    代码注释、文档字符串和资源说明只保留技术内容。由用户手动提交时，把这一行附在建议的提交信息中。提交和推送权限仍按第 8 条执行。

11. **验证后清理测试脚本**。优先在命令行或内存中临时验证，能用现有 Pipeline 解决的任务尽量少写 Python。
    如需临时测试、回放或复现脚本，验证后删除本次生成的脚本和缓存，不保留到项目中，不提交，也不要在 CI 中引用。
    保留项目的资源加载、节点引用和语法检查。用户明确要求保留某项测试时按用户要求执行。

12. **改完资源 JSON / JSONC 后按 VS Code 保存格式排版**。每次新增或修改 `assets/` 下的 JSON / JSONC 内容后，用 VS Code 内置 JSONC 格式化器或等效工具格式化所改文件。每层 4 个空格，非空对象和数组逐项换行，单元素数组也展开，空对象和空数组保留 `{}`、`[]`。保留注释、键顺序和数组顺序，去掉尾逗号，不在文件末尾额外加换行。交付前再格式化一次，确认没有差异。

13. **Python 改动按模块化、可扩展的方式组织**。将资源读取、识别判断和设备操作分开，共享能力只维护一份，通过公开接口调用。新增植物、模板或规则时，优先扩展数据或对应的业务模块，避免在各入口重复添加分支。编辑器和离线校验导入数据模块时不应触发设备初始化或动作注册。

14. **编辑器按功能拆分界面模块**。把读写、状态转换和界面渲染分开，通过明确的接口复用。新增功能接入现有页面入口，保留已保存的作业格式和接口兼容性。桌面与安卓共用的功能需核对两端的脚本加载、路由和打包清单。

## 改动后的检查

| 改动 | 命令 |
|---|---|
| agent Python | `.\.venv\Scripts\python.exe -X utf8 -m compileall -q agent` |
| pipeline 节点 | `.\.venv\Scripts\python.exe -X utf8 agent\jobset\check_graph.py` |
| 资源文件 | `.\.venv\Scripts\python.exe -X utf8 check_resource.py assets\resource` |
| 编辑器 JS | `node --check static\js\<文件>.js` |
| 编辑器界面和交互 | 核对受影响的页面和操作，按第 11 条清理临时验证文件 |

## 生效矩阵

编辑器静态文件 → 浏览器 Ctrl+F5；agent/pipeline/资源 → 构建包更新后重启 MaaPvz；
坐标表/作业集 JSON → 编辑器实时重读。

## 专题长文档

作业集编辑器架构与踩坑史：`game_assist_tools/endless_setup/HANDOFF.md`

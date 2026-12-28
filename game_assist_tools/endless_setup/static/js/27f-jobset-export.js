// 27f-jobset-export.js —— 原 27-jobset-board.js 第 3517~4026 行：导出 jobBuild / jobSave / 元信息
// ★ 拆分只搬代码、不改逻辑（2026-11-02）。所有文件共享全局作用域，
//   按数字前缀顺序加载；映射表见 HANDOFF §1「作业集编辑器文件结构」。

function jobBuildChain(t, board, which, forceBoss, visit) {
    const out = [];
    if (!t || !board) return out;
    jobEnsureSeq(board);
    // ★ 传入 board：让 jobGetChainOrder 的覆盖率修复用**正确的棋盘**
    //   （导出 boss 链时要用 bossBoard，不能靠 tab 猜）
    // ★ forceBoss：导出 boss 链必须显式传 true —— bossBoard 取的是
    //   t.boardLate（表自己的 boss 棋盘），它的引用不等于全局 boardLate
    //   （全局那份是当前编辑表的拷贝），靠 === 判断会误判成普通关，
    //   结果读了 t.loopOrder，把普通关的通用动作串进 boss 关。
    const segs = jobGetChainOrder(t, which, board, forceBoss);

    // 无间隔组至少两步。同槽连续落点可能压成一段，只有实际剩下一步才清除孤立标记。
    for (let _i = 0; _i < segs.length; _i++) {
        const _s = segs[_i];
        if (!_s || _s.noint !== true) continue;
        const _p = segs[_i - 1], _n = segs[_i + 1];
        if (_p?.noint === true || _n?.noint === true) continue;
        if (jobSegPlacements(board, _s, which).length < 2) delete _s.noint;
    }

    segs.forEach(function (seg) {
        // ★ 通用动作段（点波/捡豆/加速/等待）：没有格子，直接按"动作"导出
        const ga = jobGenericActionOfKey(seg.key);
        if (ga) {
            const item = {
                key: seg.key,           // 'ga:wave' 等
                slot: null,
                type: 'action',         // 通用动作
                action: ga.id,          // wave | bean | speed | wait
                label: ga.name,         // 点波 / 捡豆 / 加速 / 等待
                mode: (which === 'loop') ? 'loop' : (which === 'end' ? 'end' : 'once'),
                cells: []               // 无落点
            };
            // ★ 等待必须带上毫秒数 —— agent 端用 generic_dsl(action, coords, ms)
            //   编译成 sleep:N，没有 ms 就退化成默认值，作者设的时长会丢。
            if (ga.hasMs) {
                // ★ 空值（''/null/非法）当「没设置」-> 用该动作的缺省，绝不当 0
                const _wms = jobMsValue(seg.ms);
                item.ms = (_wms === null) ? (ga.defaultMs || 1000) : _wms;
            }
            // ★ 带参数的通用动作：把声明的参数逐个带上（声明式 ——
            //   动作定义里加一个参数，这里自动导出，不需要改这段）。
            //   agent 端 dsl.generic_dsl 用它们编译出实际的 DSL。
            jobActionParams(ga).forEach(function (p) {
                const v = jobParamValue(seg, p);
                if (v !== undefined && v !== null) item[p.key] = v;
            });
            // ★ 自定义动作：不走 params 声明，act/from/to/pairs/ms 整袋带上
            //   （agent 端 generic_dsl 的 'custom' 分支按 act 编译）。
            if (ga.id === 'custom') {
                jobCopyCustomFields(seg, item);
                const _cms = jobCustomMsValue(seg);
                if (_cms !== null) item.ms = _cms;
            }
            // ★ 使用神器：快照字段整袋带上 ——
            //   丢了它们 agent 端会退化成纯 click:神器位置（不点体型）。
            if (ga.id === 'artifact' && typeof jobCopyArtifactFields === 'function') {
                jobCopyArtifactFields(seg, item);
            }
            // ★★ 2026-12-10 晚：通用动作的 **DSL 规格**（来自 generic.json 的
            //   dsl / dslTemplate / repeatParam / dslPick）。
            //   导出后 agent 的 generic_dsl 优先按它编译 —— 「改 JSON 就改执行」。
            //   老段没有这些字段 -> agent 走原硬编码分支，行为不变。
            if (typeof jobActionDslFields === 'function') {
                Object.assign(item, jobActionDslFields(seg));
            }
            // ★ 无间隔组「」标记：compile.py 把连续 noint 段合进一个「」块
            if (seg.noint === true) item.noint = true;
            // ★ 点击类动作的连击次数（点波/捡豆/加速/自定义点击；切换形态走 params 已带）
            if (item.times === undefined && Number(seg.times) > 1) item.times = Number(seg.times);
            // ★ 连击间隔（ms，>0 才导出，默认 0）
            if (Number(seg.comboMs) > 0) item.comboMs = Number(seg.comboMs);
            // ★ 连击参与识别（默认开不导出；false = 原子连击）
            if (seg.comboWatch === false) item.comboWatch = false;
            out.push(item);
            if (visit) visit(item, seg);
            return;
        }
        // 该段实际包含的落点（已按 seq 排序，且同一槽内保持落子先后）
        const places = jobSegPlacements(board, seg, which);
        if (!places.length) return;
        // 该段是「单次」还是「循环」或「收尾」形态的落子 —— 由 which 决定
        const mode = (which === 'loop') ? 'loop' : (which === 'end' ? 'end' : 'once');
        const m = /^card(\d+)$/.exec(seg.key);
        const slot = m ? Number(m[1]) : null;

        // 植物槽要带上「这一段用的是哪个植物」（槽位植物表 + 段所属形态）
        //   ★ boss 链按 boss 有效槽位取名（逐槽沿用普通关），agent 日志里看到的才是实际选的卡
        let label = seg.key;
        if (slot !== null) {
            label = (typeof jobSlotNameCtx === 'function')
                ? (jobSlotNameCtx(t, slot, forceBoss === true) || seg.key)
                : ((t.slots && t.slots[slot]) ? t.slots[slot] : seg.key);
        }

        // ★ type 决定 agent 端怎么编译这段。落子动作的 type 由注册表给
        //   （dslType）：tap -> click:格子 / feed、shovel -> swipe:起点,格子
        const _act = (typeof jobBoardActionOfKey === 'function')
            ? jobBoardActionOfKey(seg.key) : null;
        let type;
        if (_act) {
            type = _act.dslType || _act.id;
            if (!label || label === seg.key) label = _act.name;
        } else if (seg.key === 'feed') {
            type = 'feed'; label = '喂豆';       // 注册表未加载时的兼容兜底
        } else if (seg.key === 'shovel') {
            type = 'shovel'; label = '铲子';
        } else {
            type = 'plant';
        }

        const item = {
            key: seg.key,
            slot: slot,                 // 植物槽号；落子动作为 null
            type: type,                 // plant | feed | shovel | tap | ...
            label: label,
            mode: mode,                 // once | loop
            cells: places.map(function (p) { return '格子' + (p.c + 1) + '_' + (p.r + 1); })
        };
        // ★ 无间隔组「」标记：compile.py 把连续 noint 段合进一个「」块
        if (seg.noint === true) item.noint = true;
        // ★★ 2026-12-10 晚：落子动作的 **DSL 规格**（来自 static/data/action/*.json
        //   或 15 的内置定义）。带它一起导出，compile.py 见到就优先按它编译，
        //   于是「改 JSON 就能改执行方式」，不用动 Python。
        //   ⚠️ 老作业集没有这些字段 -> agent 走原来的 dslType 分支，行为不变。
        if (typeof jobBoardActionOfKey === 'function') {
            const _act = jobBoardActionOfKey(seg.key);
            if (_act && typeof jobActionDslFields === 'function') {
                Object.assign(item, jobActionDslFields(_act));
            }
            if (_act && typeof _act.from === 'string' && _act.from) item.dslFrom = _act.from;
        }
        // ★ 点击格子的连击次数 / 连击间隔 / 参与识别
        if (Number(seg.times) > 1) item.times = Number(seg.times);
        if (Number(seg.comboMs) > 0) item.comboMs = Number(seg.comboMs);
        if (seg.comboWatch === false) item.comboWatch = false;
        // ★ 滑动时长（每步独立）：这一段自己的 ms 直接导出（0 = 瞬滑，合法）；
        //   段上没有 ms 才由 compile.py 回落固定缺省 80ms。空值当没设置，绝不当 0。
        const _sMs = jobMsValue(seg.ms);
        if (_sMs !== null) item.ms = _sMs;
        out.push(item);
        if (visit) visit(item, seg, places);
    });

    return out;
}

// 旧字段 sequence 只展平本侧已导出的单次链和循环链，不再按棋盘引用推断关别。
function jobExtractSequence(onceChain, loopChain) {
    const out = [];
    [onceChain, loopChain].forEach(function (chain) {
        chain.forEach(function (seg) {
            seg.cells.forEach(function (cell, i) {
                out.push({
                    slot: seg.slot,
                    order: i + 1,
                    type: seg.type,
                    label: seg.label,
                    cell: cell,
                    mode: seg.mode
                });
            });
        });
    });
    return out;
}

function jobExportChains(t, board, isBoss) {
    // 自由编排和旧链复用同一次动作导出，保留落点顺序、连击、神器、自定义等完整参数。
    const custom = typeof jobHasBlockPlan === 'function' && jobHasBlockPlan(t, isBoss);
    const catalog = [];
    const visit = custom ? jobBlockCollector(t, isBoss, catalog) : null;
    const once = jobBuildChain(t, board, 'once', isBoss, visit);
    const loop = jobBuildChain(t, board, 'loop', isBoss, visit);
    const data = {
        once_chain: once,
        loop_chain: loop,
        end_chain: jobBuildChain(t, board, 'end', isBoss, visit),
        sequence: jobExtractSequence(once, loop)
    };
    if (custom) data.chain_blocks = jobExportBlockPlan(t, isBoss, catalog);
    return data;
}

// ---- 导出 / 保存 ----
function jobExtractPlantOps(board, slots) {
    const bySlot = {};
    if (!board) return [];
    for (let r = 0; r < board.length; r++) {
        for (let c = 0; c < board[r].length; c++) {
            (board[r][c] || []).forEach(item => {
                const m = item.id && /^(card|patch_slot)(\d+)$/.exec(item.id);
                if (!m) return;
                const slot = m[2];
                const cell = `格子${c + 1}_${r + 1}`;
                if (!bySlot[slot]) bySlot[slot] = [];
                bySlot[slot].push(cell);
            });
        }
    }
    return Object.keys(bySlot).map(slot => ({ slot, cells: bySlot[slot] }));
}

function jobExtractCells(board, itemId) {
    const out = [];
    if (!board) return out;
    for (let r = 0; r < board.length; r++) {
        for (let c = 0; c < board[r].length; c++) {
            (board[r][c] || []).forEach(item => {
                if (item.id === itemId) out.push(`格子${c + 1}_${r + 1}`);
            });
        }
    }
    return out;
}

function jobSlotPlants(slots) {
    return [1, 2, 3, 4, 5, 6, 7, 8].map(i => slots[i]).filter(Boolean);
}

// 模型：gpt-6.3-astra，思考强度：ultra
// 草稿比较也会组装作业集。只有写文件时才拦截尚未解决的选卡超限。
function jobBuild({ forWrite = false } = {}) {
    jobSaveCurrentBoard();
    const tables = jobTables.map((t, ti) => {
        // ★ boss 链永远用**本表自己的** boardLate 构建。
        //   以前有 inheritBoss：为 true 时拿上一张表的棋盘来建链 ——
        //   但它在编辑器里没有任何开关、也不随 JSON 持久化，
        //   导致「表2 的 boss 落子改了却按表1 导出」（静默丢配置）。
        const bossBoard = t.boardLate;
        const plants = jobSlotPlants(t.slots);
        // ---- boss 关阵容（有效值导出）--------------------------------------
        // bossLineupMode=''（沿用普通关）-> boss_lineup 与普通关完全一致，
        //   运行时签名相同 -> boss 关跳过清空/选卡直接开打；
        // 'plants' -> 逐槽求值后的完整槽位（bossSlots 三态覆盖层：覆盖用覆盖值、
        //   已删除的槽直接不进列表、其余沿用普通关）；
        // 'deck'   -> boss 关切到指定编队。
        const _bMode = t.bossLineupMode || '';
        const _bArt = (t.bossArtifact !== undefined && t.bossArtifact !== null) ? t.bossArtifact : (t.artifact || null);
        let bossLineup, bossSquad;
        if (_bMode === 'deck') {
            bossLineup = { plants: [], deck: String(t.bossDeckNo || 1), artifact: _bArt };
            bossSquad = Math.min(6, Math.max(1, Number(t.bossDeckNo) || 1));
        } else if (_bMode === 'plants') {
            const bp = [1, 2, 3, 4, 5, 6, 7, 8]
                .map(i => jobSlotNameCtx(t, i, true))   // 三态求值：已删除 -> '' -> 被过滤
                .filter(Boolean);
            bossLineup = { plants: bp, deck: null, artifact: _bArt };
            bossSquad = null;
        } else {
            // 沿用普通关
            bossLineup = (t.lineupMode === 'deck')
                ? { plants: [], deck: String(t.deckNo), artifact: _bArt }
                : { plants: plants.slice(), deck: null, artifact: _bArt };
            bossSquad = (t.lineupMode === 'deck' && t.deckNo) ? Number(t.deckNo) : null;
        }
        jobNormalizeCover(t);
        // from_level/to_level 退化为「仅供参考」的派生值（最小关/最大关+1）：
        //   运行时的权威覆盖字段是 levels（图层模型，见 20/34）。
        const _lv0 = t.levels.length ? t.levels[0] : 1;
        const _lv1 = t.levels.length ? (t.levels[t.levels.length - 1] + 1) : null;
        return {
            from_level: _lv0,
            to_level: _lv1,
            label: String(t.label || ''),
            // 布局弹窗的外观随表保存，未保存提示也据此判断改色、换头像。
            colorIdx: t.colorIdx,
            color: t.color,
            iconMode: t.iconMode || 'auto',
            iconPlant: t.iconPlant || '',
            // ★ 关卡覆盖（图层模型）：levels 是权威字段；cover 是编辑器状态（读回用）
            levels: t.levels.slice(),
            cover: JSON.parse(JSON.stringify(t.cover)),
            lineup: t.lineupMode === 'deck'
                ? { plants: [], deck: String(t.deckNo), artifact: (t.artifact || null) }
                : { plants, deck: null, artifact: (t.artifact || null) },
            boss_lineup: bossLineup,
            slots: { ...t.slots },

            // ★ 编队切换：lineupMode='deck' 时把编队号写进 squad（1..6）。
            //   运行时（agent/jobset/runtime.py 的 _inject_squad）读到后：
            //     · 「清空卡牌」的 next 改成「无尽挑战_切换编队」
            //     · custom 节点「无尽_选择编队」的 custom_action_param.目标编队
            //       改成这个数字（2026-10-23 起：SelectPlants 编队选择闭环模式）
            //   于是「选卡」整段被跳过，直接切编队开打。
            //   'plants' 模式写 null，让运行时把上面两个字段还原（避免残留）。
            squad: (t.lineupMode === 'deck' && t.deckNo) ? Number(t.deckNo) : null,
            // 有效编队号（包括沿用普通关），独立设置与否由 bossLineupMode 决定
            boss_squad: bossSquad,

            // ---- boss 关阵容的编辑器状态（读回用；boss_lineup 是运行时的有效值）----
            bossLineupMode: _bMode,
            bossDeckNo: (typeof t.bossDeckNo === 'number' ? t.bossDeckNo : 1),
            bossSlots: Object.assign({}, t.bossSlots || {}),
            // 神器：zh 名 + 英文名（运行时据此覆盖「无尽挑战_神器」的 template）+
            //   特殊类体型（葫芦：small/mid/big）。
            //   en 在导出时从神器列表现查 —— 改名/加新神器不用动 agent。
            artifact: (t.artifact || null),
            artifact_en: (function () {
                if (!t.artifact || typeof jobArtifactOf !== 'function') return null;
                const _a = jobArtifactOf(t.artifact);
                return _a ? (_a.en || null) : null;
            })(),
            artifact_body: (t.artifactBody || null),
            bossArtifact: (t.bossArtifact !== undefined ? t.bossArtifact : null),
            boss_artifact_en: (function () {
                // ★ 与 boss_lineup.artifact 同源（有效值）：沿用普通关时
                //   也要解析出普通关神器的 en，否则 engine 走 boss 分支拿到空 en
                //   -> 报「没有英文名」选神器整段跳过。
                const _ba = _bArt;
                if (!_ba || typeof jobArtifactOf !== 'function') return null;
                const _a = jobArtifactOf(_ba);
                return _a ? (_a.en || null) : null;
            })(),
            boss_artifact_body: (t.bossArtifactBody || null),
            // ★ 神器核对文本（2026-11-02，pipe「无尽挑战_核对神器」的 OCR expected）：
            //   从 data/artifact.json 的 desc 取「中间那句」（规则见 35 的
            //   jobArtifactVerifyText）。agent 侧没有 static/data/artifact.json，
            //   所以必须导出时算好写进作业集 —— 与 artifact_en 完全同套路。
            //   boss 侧跟「有效值」走（_bArt 已含「沿用普通关」的回退）。
            artifact_verify: (t.artifact && typeof jobArtifactVerifyText === 'function')
                ? jobArtifactVerifyText(t.artifact) : [],
            boss_artifact_verify: (_bArt && typeof jobArtifactVerifyText === 'function')
                ? jobArtifactVerifyText(_bArt) : [],
            // ★ 失败后行为（**每张表单独**，2026-11-02）：把 MAA option「失败后选项」搬进网页。
            //   '' = 跟随 MAA 全局选项 -> runtime **不注入**（旧作业集行为一字不差）
            //   stop / reset / continue -> runtime 换表时盖掉
            //   「无尽挑战_提示_返回地图」的 next（GUI option 做的是同一件事，后盖赢）
            fail_after: (typeof jobNormFailAfter === 'function')
                ? jobNormFailAfter(t.failAfter) : '',
            // ★ 重开换表（表级，2026-11-02）：本关重开满 count 次 -> 切到第 to 张表。
            //   被别的表 to 指向的表 -> agent 侧 engine 自动当「特殊表」（不按关卡选）。
            on_restart: (typeof jobNormOnRestart === 'function')
                ? jobNormOnRestart(t.onRestart) : { count: 0, to: 0 },

            // ---- 编辑器状态（新版）：形态 / 两条链顺序 / 等待节点 ----
            // 这些字段以前没导出，导致保存后再载入「槽位形态、循环链、延迟设置」全丢
            // ★ 普通关与 boss 关**各自独立**（除槽位植物外）
            slotModes: Object.assign({}, t.slotModes || {}),
            slotOrder: Array.isArray(t.slotOrder) ? t.slotOrder.slice() : null,
            loopOrder: Array.isArray(t.loopOrder) ? t.loopOrder.slice() : null,
            endOrder: Array.isArray(t.endOrder) ? t.endOrder.slice() : null,
            waitAfter: Object.assign({}, t.waitAfter || {}),
            ...(t.blockPlan ? { blockPlan: JSON.parse(JSON.stringify(t.blockPlan)) } : {}),
            ...(t.bossBlockPlan ? { bossBlockPlan: JSON.parse(JSON.stringify(t.bossBlockPlan)) } : {}),
            // 收尾参数（收尾链的可调项，网页端棋盘下侧可编辑；仅普通关有）
            endType: (t.endType === 'loops' ? 'loops' : 'detect'),
            endPostDelay: (typeof t.endPostDelay === 'number' ? t.endPostDelay : 15000),
            endLoopCount: (typeof t.endLoopCount === 'number' && t.endLoopCount >= 0 ? t.endLoopCount : 3),
            endAfterAction: ((t.endAfterAction === 'restart' || t.endAfterAction === 'settle') ? t.endAfterAction : 'sub'),
            // 模型：GPT-6，思考强度：未知
            endSettleMs: (typeof t.endSettleMs === 'number' ? t.endSettleMs : JOB_END_SETTLE_MS_DEFAULT),
            endSubAction: (t.endSubAction === 'once' || t.endSubAction === 'end' ? t.endSubAction : 'loop'),
            // boss 关配置：null = 未配置 -> 运行时 boss 关不做种植，只等结算
            // ★ 2026-12-06：boss 也能有收尾链了。
            // ★ 2026-12-07：触发条件与普通关统一成「循环链跑满 N 圈」（endLoopCount）；
            //   「本关重开满 N 次」那个触发已按用户要求删除，不再导出 bossEndAfterRestarts。
            bossSlotModes: Object.assign({}, t.bossSlotModes || {}),
            bossSlotOrder: Array.isArray(t.bossSlotOrder) ? t.bossSlotOrder.slice() : null,
            bossLoopOrder: Array.isArray(t.bossLoopOrder) ? t.bossLoopOrder.slice() : null,
            bossEndOrder: Array.isArray(t.bossEndOrder) ? t.bossEndOrder.slice() : null,
            // ★ boss 收尾参数按关别分开：null = 沿用普通关（2026-12-06）
            bossEndAfterAction: (t.bossEndAfterAction === 'restart'
                || t.bossEndAfterAction === 'settle' || t.bossEndAfterAction === 'sub')
                ? t.bossEndAfterAction : null,
            bossEndSubAction: (t.bossEndSubAction === 'once'
                || t.bossEndSubAction === 'end' || t.bossEndSubAction === 'loop')
                ? t.bossEndSubAction : null,
            bossEndSettleMs: (typeof t.bossEndSettleMs === 'number'
                && t.bossEndSettleMs >= 0) ? t.bossEndSettleMs : null,
            // ★ 2026-12-06：战前动作（§10.28）表级字段 —— 编辑器读回用（camelCase）；
            //   运行时读的是下面 non_boss 里的 snake_case 版本。**只作用于普通关**。
            autoWave: (t.autoWave === true || t.autoWave === false) ? t.autoWave : null,
            zombieSpeed: (t.zombieSpeed === true || t.zombieSpeed === false) ? t.zombieSpeed : null,
            // 战前等待（毫秒）：表级；后端读 battle_wait_ms
            battleWaitMs: (typeof t.battleWaitMs === 'number' && t.battleWaitMs > 0)
                ? Math.floor(t.battleWaitMs) : 0,
            battle_wait_ms: (typeof t.battleWaitMs === 'number' && t.battleWaitMs > 0)
                ? Math.floor(t.battleWaitMs) : 0,
            bossWaitAfter: Object.assign({}, t.bossWaitAfter || {}),
            // 补给选取顺序（boss 关专属，每个阵容独立）
            supplyPicks: Array.isArray(t.supplyPicks)
                ? JSON.parse(JSON.stringify(t.supplyPicks)) : null,
            // （innerWaits 已移除：从未有过消费者，纯遗留字段）

            // ---- 棋盘本体（必须导出！否则保存后载入/切换作业集时阵容全丢）----
            boardEarly: JSON.parse(JSON.stringify(t.boardEarly || [])),
            boardLate: JSON.parse(JSON.stringify(t.boardLate || [])),

            // ---- ★ 预留接口字段（16-jobset-reserved.js，见 HANDOFF §10.10）----
            //   pre_battle   : 开局前额外动作 [{id, side, …参数}]（未消费）
            //   pick_favorite: 选卡同时标收藏（未消费）
            //   pick_tiers   : 选卡时自由切换阶数 {卡片号: 0..5}（未消费）
            //   ★ 现在导出**恒为默认值**（空/假/空表），因为还没有界面能改它们；
            //     先把「存得住 + 读得回」接好，将来实现功能时不用再动导出。
            ...(typeof jobReservedExport === 'function' ? jobReservedExport(t) : {}),

            non_boss: {
                plant: jobExtractPlantOps(t.boardEarly, t.slots),
                feed: jobExtractCells(t.boardEarly, 'feed'),
                shovel: jobExtractCells(t.boardEarly, 'shovel'),
                wave: t.waveEnabled === true,
                // ★ 2026-12-06：战前动作（§10.28；后端待接入）。true=开 / false=关 / null=不设置
                auto_wave: (t.autoWave === true || t.autoWave === false) ? t.autoWave : null,
                zombie_speed: (t.zombieSpeed === true || t.zombieSpeed === false) ? t.zombieSpeed : null,
                loop: t.loopPlant,
                once: t.oncePlant,
                ...jobExportChains(t, t.boardEarly, false)
            },
            boss: {
                // ★ boss 的植物名映射用「boss 有效槽位表」（bossSlots 覆盖 + 普通关兜底）
                plant: jobExtractPlantOps(bossBoard, (typeof jobEffSlots === 'function') ? jobEffSlots(t, true) : t.slots),
                feed: jobExtractCells(bossBoard, 'feed'),
                shovel: jobExtractCells(bossBoard, 'shovel'),
                wave: t.waveEnabled === true,
                ...jobExportChains(t, bossBoard, true)
            }
        };
    });
    return {
        code: jobCurrentCode(),
        name: jobCurrentName(),
        version: '1.0',            // 版本不再让用户填，固定 1.0
        max_level: 149,            // 最大关卡固定 149
        // 模型：GPT-6，思考强度：未知。文件标注用于导入时选世界，不导出本机的作业链和兜底选择。
        world: jobGetWorld(),
        sub_worlds: jobGetSubWorlds(),
        // 植物备注（阶数/挂件标注，仅展示；38-jobset-notes.js）
        plant_notes: (typeof jobGetPlantNotes === 'function') ? jobGetPlantNotes() : {},
        // 神器备注（阶数标注，2026-10-25；38-jobset-notes.js）
        artifact_notes: (typeof jobGetArtifactNotes === 'function') ? jobGetArtifactNotes() : {},
        // 标签（2026-10-26；41-jobset-tags.js）：本作业集适合的打法开关 / 账号档位，纯标注
        tags: (typeof jobGetTags === 'function') ? jobGetTags() : [],
        everyN: jobGetEveryN(),    // 识别结算速率（高级设置，作用于所有组合动作）
        // ★ 滑动时长「总水阀」(swipeMs) 已删除（2026-12-06）：不再导出 ——
        //   每个滑动段自带 ms（每步独立），没有 ms 的段由 compile.py 按固定 80ms 兜底。
        // （动作间隔固定 0.1s = BatchSwipe 默认，不导出、不可调）
        // 模型：gpt-6.3-astra，思考强度：ultra
        // auto 的 plants 只传黄框优先名单，空名单也要启动游戏内补齐。
        outer_pick: (function () {
            const pick = typeof jobOuterPick !== 'undefined' ? jobOuterPick : {};
            const mode = pick.mode || 'auto';
            const plants = (mode === 'auto' && typeof jobOuterEffective === 'function')
                ? jobOuterEffective() : [];
            if (forWrite && typeof jobOuterEffective === 'function' && plants.length > OUTER_PICK_LIMIT) {
                throw new Error(jobOuterLimitError(plants.length));
            }
            return { mode, plants, order: plants.slice(),
                ...(mode === 'auto' ? { fill_remaining: true } : {}),
                // ★ 局外选卡分布建议（2026-12-08，纯标注）：只在用户真的设过时才写，
                //   没设过就不出这个键（保证老作业集导出结果一字不变）。
                dist: (typeof pick.dist === 'object' && pick.dist)
                    ? Object.assign({}, pick.dist) : undefined };
        })(),
        // ★ 预留接口（作业集级，16-jobset-reserved.js / HANDOFF §10.10）：
        //   reserved_version / world_chains（按世界换阵容）/ mode_check（正赛检查）。
        //   现在恒为「未启用」；实现时才第一次真正写值。
        ...(typeof jobReservedTopExport === 'function' ? jobReservedTopExport() : {}),
        tables
    };
}

// 当前作业集的名字：输入框已移除，改由下拉里选中的项 / 本地缓存记录
let jobMeta = { code: '', name: '', everyN: 10 };

function jobCurrentName() { return (jobMeta.name || '').trim(); }

// 由名字推导一个「文件系统安全」的 code（后端要求仅字母数字_-）
// 中文名无法直接做文件名，所以：有中文/符号时用时间戳兜底，纯英文名则清洗后直接用
function jobCodeFromName(name) {
    const raw = (name || '').trim();
    if (!raw) return '';
    const ascii = raw.replace(/[^A-Za-z0-9_-]/g, '');
    // current.json 专用于指向当前作业集。Windows 上大小写变体也会指向同一个文件。
    if (ascii.length >= 2 && ascii.toLowerCase() !== 'current') return ascii;
    // 无可用文件名时用 pvz_ + 时间戳，重名由保存接口检查
    const d = new Date();
    const pad = (n) => String(n).padStart(2, '0');
    return 'pvz_' + d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate())
         + '_' + pad(d.getHours()) + pad(d.getMinutes()) + pad(d.getSeconds());
}

function jobCurrentCode() {
    if (jobMeta.code) return jobMeta.code;
    return jobCodeFromName(jobMeta.name);
}

// 部分内置浏览器支持弹窗但不提供 prompt。原生 dialog 负责焦点、回车和 Esc。
function jobRequestSaveName(name) {
    const modal = document.getElementById('jobSaveModal');
    const input = document.getElementById('jobSaveName');
    if (!modal || !input || typeof modal.showModal !== 'function') {
        return window.prompt('为这个作业集取一个名字吧', name);
    }
    input.value = name;
    modal.returnValue = '';
    return new Promise(function (resolve) {
        modal.onclose = function () {
            modal.onclose = null;
            resolve(modal.returnValue === 'save' ? input.value : null);
        };
        modal.showModal();
        input.select();
    });
}

// 模型：GPT-6，思考强度：未知。导入与编辑保存共用条件写入和同名确认，只有导入允许自动绑定主世界。
async function jobWriteFile(job, payload, createOnly, importing, context) {
    // 模型：GPT-6，思考强度：未知。导入和保存都要防止旧服务忽略末波进入条件。
    let required = 0;
    for (const t of job.tables) {
        for (const plan of [t.non_boss?.chain_blocks, t.boss?.chain_blocks]) {
            if (plan) required = Math.max(required, plan.version || 1);
        }
    }
    if (required > _jobBlockCompiler) {
        // 导入时已在读取文件后刷新服务能力，保存时允许重启服务后直接重试。
        if (!importing) await jobLoadList();
        if (context !== jobMeta) return null;
        if (required > _jobBlockCompiler) {
            return { status: 'error', msg: '编辑服务不支持此种植顺序，请更新并重启编辑服务，刷新网页后重试。' };
        }
    }
    const write = async function (checkName) {
        const headers = { 'Content-Type': 'application/json' };
        if (checkName) headers['If-None-Match'] = '*';
        if (importing) headers['X-Job-Import'] = '1';
        const res = await fetch('/save_job', { method: 'POST', headers, body: payload });
        return res.json();
    };
    let data = await write(createOnly);
    if (context !== jobMeta) return null;
    if (createOnly && data.status === 'exists') {
        if (!window.confirm('本地已有作业集文件「' + job.code + '.json」。\n'
            + '确定用「' + job.name + '」覆盖它吗？引用该文件的世界也会使用新内容。')) return null;
        data = await write(false);
    }
    return data;
}

async function jobSave() {
    const msg = document.getElementById('jobStatus');
    const context = jobMeta;
    if (context.writing) return;
    // ★ 重开换表校验（2026-11-02）：拦两类会「静默改变哪张表上场」的错配
    //   ⚠️ 只用 setStatus（红色状态栏），不弹系统窗 —— 原生弹窗有预算上限（repro_registry 守门）
    {
        const errs = (typeof jobValidateOnRestart === 'function') ? jobValidateOnRestart() : [];
        if (errs.length) {
            if (msg) {
                msg.textContent = '❌ 重开换表配置有误，未保存：' + errs[0]
                    + (errs.length > 1 ? '（共 ' + errs.length + ' 处）' : '');
                msg.style.color = '#dc2626';
            }
            console.warn('[jobset] 重开换表校验未通过：\n' + errs.join('\n'));
            return;
        }
    }
    // ★ 关卡覆盖校验（图层模型）：1-149 必须被铺满，没铺满不让保存
    {
        (jobTables || []).forEach(function (t) { jobNormalizeCover(t); });
        const uncovered = jobUncoveredLevels();
        if (uncovered.length) {
            window.alert(
                '⚠️ 关卡没有铺满：\n\n第 '
                + uncovered.slice(0, 30).join('、')
                + (uncovered.length > 30 ? ' …' : '')
                + ' 关（共 ' + uncovered.length + ' 关）没有任何阵容表覆盖。\n\n'
                + '请到「🗺 布局配置」里补齐后再保存。');
            jobOpenLayout();
            return;
        }
    }
    // 模型：gpt-6.3-astra，思考强度：ultra
    // 优先名单不足 80 株会自动补齐，超限时保留草稿并在保存前提示。
    if (typeof jobOuterPick !== 'undefined' && jobOuterPick.mode === 'auto'
            && typeof jobOuterEffective === 'function') {
        const n = jobOuterEffective().length;
        if (n > OUTER_PICK_LIMIT) {
            const warning = jobOuterLimitError(n);
            if (msg) { msg.textContent = warning; msg.style.color = '#dc2626'; }
            setStatus(warning);
            return;
        }
    }
    // 图片资源检查：阵容表植物缺局内图 / 局外已选植物缺局外图 —— 局内将永远选不到它
    {
        await jobLoadPlants();
        if (context !== jobMeta || context.writing) return;
        const missIn = [], missOut = [];
        (jobTables || []).forEach(function (t) {
            for (let s = 1; s <= 8; s++) {
                // 普通关槽位 + boss 关有效槽位（覆盖层逐槽沿用普通关）都要查
                const names = [t && t.slots ? t.slots[s] : ''];
                if (typeof jobSlotNameCtx === 'function') names.push(jobSlotNameCtx(t, s, true));
                names.forEach(function (n) {
                    if (!n) return;
                    const p = (typeof jobFindPlant === 'function') ? jobFindPlant(n) : null;
                    if ((!p || p.has_img === false) && missIn.indexOf(n) === -1) missIn.push(n);
                });
            }
        });
        if (typeof jobOuterPick !== 'undefined' && jobOuterPick.mode === 'auto'
                && typeof jobOuterEffective === 'function') {
            jobOuterEffective().forEach(function (n) {
                const p = (typeof jobFindPlant === 'function') ? jobFindPlant(n) : null;
                if ((!p || p.has_img_endless === false) && missOut.indexOf(n) === -1) missOut.push(n);
            });
        }
        if (missIn.length || missOut.length) {
            const lines = [];
            missIn.forEach(function (n) { lines.push('· ' + n + ' —— 缺少局内图片资源'); });
            missOut.forEach(function (n) { lines.push('· ' + n + ' —— 缺少局外图片资源'); });
            const go = window.confirm(
                '⚠️ 以下植物缺少图片资源，局内将无法识别选取：\n\n'
                + lines.join('\n')
                + '\n\n确定保存？');
            if (!go) return;
        }
    }
    context.writing = true;
    try {
        const input = await jobRequestSaveName(jobCurrentName());
        if (input === null || context !== jobMeta) return;
        const name = String(input).trim();
        if (!name) { if (msg) { msg.textContent = '❌ 名字不能为空'; msg.style.color = '#dc2626'; } return; }
        // 只改发送的副本，保存失败时保留原文件名、代码和选择。
        const job = jobBuild({ forWrite: true });
        const renamed = name !== context.name;
        if (renamed || !/^[A-Za-z0-9_-]+$/.test(job.code) || /^current$/i.test(job.code)) {
            job.code = jobCodeFromName(name);
        }
        job.name = name;
        const payload = JSON.stringify(job);
        // 直接保存正在编辑的本地文件可覆盖。其他情况由后端在写入时判重，
        // 同时覆盖列表过期、两个标签页同时新建、不同名称生成同一代码等情况。
        // 模型：GPT-6，思考强度：未知
        const createOnly = renamed || context.detached || job.code !== context.code;
        const data = await jobWriteFile(job, payload, createOnly, false, context);
        if (context !== jobMeta) return;
        if (!data) {
            if (msg) { msg.textContent = '已取消覆盖，原文件未修改'; msg.style.color = '#d97706'; }
            return;
        }
        if (msg) {
            msg.textContent = data.status === 'success' ? ('✅ 已保存「' + name + '」') : ('❌ ' + (data.msg || '保存失败'));
            msg.style.color = data.status === 'success' ? '#22a65e' : '#dc2626';
        }
        if (data.status === 'success') {
            jobMeta.name = name;
            jobMeta.code = job.code;
            jobMeta.detached = false;
            jobDirtyMarkClean(payload);
            jobSyncPickLabel();
            jobSaveLocal();
            const updated = await jobSetCurrent(job.code);
            if (context === jobMeta && !updated && msg) {
                msg.textContent = '⚠️ 已保存「' + name + '」，但未能设为当前作业集';
                msg.style.color = '#d97706';
            }
            if (context === jobMeta) {
                if (updated && msg) msg.textContent = '✅ 已保存「' + name + '」并设为当前作业集';
                if (window.obMobile && msg) setStatus(msg.textContent);
                await jobLoadList();
            }
        }
    } catch (e) {
        if (context === jobMeta && msg) { msg.textContent = '❌ 保存失败：' + e; msg.style.color = '#dc2626'; }
    } finally {
        context.writing = false;
    }
}

// 模型：GPT-6，思考强度：未知。当前编辑选择与世界作业链分别写入，切换文件不会清空配置。
// 快速切换时按发起顺序写 current.json，避免旧请求晚返回覆盖最新选择。
let _jobCurrentWrite = Promise.resolve();
function jobSetCurrent(code, selection) {
    _jobCurrentWrite = _jobCurrentWrite.then(async function () {
        const res = await fetch('/set_current_job', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(selection || { code: code || '' })
        });
        const data = await res.json();
        return data.status === 'success';
    }).catch(function (e) {
        console.warn('[jobset] 设为当前失败', e);
        return false;
    });
    return _jobCurrentWrite;
}

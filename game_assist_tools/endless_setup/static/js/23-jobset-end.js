
// ============================================================
// 收尾参数（棋盘下侧面板）
//
//   · 显示条件：收尾**链**里有任何段（棋盘落子的 end 形态，或直接插进
//     endOrder 的通用动作段 —— 通用动作不落棋盘，只看棋盘会把
//     「收尾链只放通用动作」的配置误判成没有收尾）。
//   · ⚠️ 收尾仅对普通关生效（boss 关不能有收尾），所以只在普通关棋盘下侧显示。
//   · 可调项（都在普通关表 t 上）：
//       endType       = 「收尾类型」= detect（识别僵尸头像，默认）/ loops（循环链跑满 N 圈）
//       endPostDelay  = 「收尾前等待」= 「无尽挑战_收尾」检测节点的 post_delay（默认 15000ms，仅 detect）
//       endLoopCount  = 「循环链跑满几圈」（默认 3，仅 loops：跑满 N 圈后直接进收尾链，期间不识别收尾）
//                       ★ 2026-12-07 口径统一：N = **总圈数**（原来普通关是 N+1 圈、boss 是 N 圈，
//                         用户实报「前端设的次数和实际圈数不一致」；0 = 只跑 1 圈就收尾）
//       endAfterAction= 「收尾超时后动作」= sub（执行子动作）/ restart（重开）/ settle（等待结算）
//       endSettleMs   = 「等待结算时长」（默认 15000ms，仅 settle；超时识别不到结算会结束任务）
//       endSubAction  = 「子动作」= once（单次动作）/ loop（循环动作）/ end（收尾动作）
//   （endLastPostDelay 已删除：post_delay 做不到边等边识别，等待结算改用节点 timeout）
// ============================================================

// 棋盘上是否存在「收尾」形态的落子
function jobBoardHasEnd(board) {
    if (!Array.isArray(board)) return false;
    for (let r = 0; r < board.length; r++) {
        const rowArr = board[r] || [];
        for (let c = 0; c < rowArr.length; c++) {
            const items = rowArr[c] || [];
            for (let i = 0; i < items.length; i++) {
                if (jobItemMode(items[i]) === 'end') return true;
            }
        }
    }
    return false;
}

// 取收尾参数（缺省用默认值；★ 2026-12-06：boss 关用自己那套，空/缺省 -> 沿用普通关）
//   ★ 2026-12-12：统一走 jobIntOrDef —— 空串 / 缺字段 / 非数字一律「没设置」-> 默认值，
//     只有**显式 0** 才算 0。以前 `+(t.endPostDelay)` 把 '' 变成 0（Number('')===0，
//     且 Number.isFinite(0) 为真，进不了 : 15000 兜底），于是「清空输入框想恢复默认」
//     实际存成 0 = 收尾前不再等待；jobOnEndParamInput 里是同一个病。
function jobEndParams(t, boss) {
    const post = jobIntOrDef(t.endPostDelay, 15000);
    const loopN = jobIntOrDef(t.endLoopCount, 3);
    // boss 关的「收尾超时后动作 / 子动作 / 等待结算」用 bossEndXxx（为空则沿用普通关）
    const afterRaw = boss ? (t.bossEndAfterAction || t.endAfterAction) : t.endAfterAction;
    const subRaw = boss ? (t.bossEndSubAction || t.endSubAction) : t.endSubAction;
    const normalSettleMs = jobIntOrDef(t.endSettleMs, 15000);
    const settleMs = boss ? jobIntOrDef(t.bossEndSettleMs, normalSettleMs) : normalSettleMs;
    // ★★ 2026-12-07（用户实报）：boss 关**认不了「僵尸头像」** —— 那个检测节点是
    //   普通关「最后一波」的标志（棋盘右上角 ROI），boss 关里没有。
    //   所以 boss 的收尾类型**强制 loops**，不看 t.endType。
    const type = boss ? 'loops' : ((t.endType === 'loops') ? 'loops' : 'detect');
    const after = (afterRaw === 'restart' || afterRaw === 'settle') ? afterRaw : 'sub';
    const sub = (subRaw === 'once' || subRaw === 'end') ? subRaw : 'loop';
    return {
        type: type,
        post: post,
        // 0 圈是有语义的（立刻收尾），所以 0 合法；负数才当没填
        loopN: (loopN >= 0) ? loopN : 3,
        settleMs: settleMs,
        after: after,
        sub: sub
    };
}

// ★ 2026-12-06：收尾参数按关别分开写 —— boss 关写 bossEndXxx，普通关写原字段。
//   （值 = null 表示"沿用普通关"，只有用户真改过才写具体值。）
function jobEndFieldName(base, boss) {
    if (!boss) return base;
    return 'boss' + base.charAt(0).toUpperCase() + base.slice(1);
}

// 渲染普通关棋盘下侧的收尾参数面板（显示/隐藏 + 回填值）
function jobRenderEndParams() {
    const panel = document.getElementById('earlyEndParams');
    if (!panel) return;

    // ★ 2026-12-06：面板原来写死在 #tabEarly 里 —— 切到 boss tab 时整块跟着隐藏，
    //   所以「boss 收尾参数」永远看不到（用户实报）。这里让它跟着当前 tab 走：
    //   boss -> 挪进 #tabLate；普通关 -> 挪回 #tabEarly。节点本身不重建，
    //   输入框上绑过的监听原样保留。
    const boss = jobIsBossBoard();
    const host = document.getElementById(boss ? 'tabLate' : 'tabEarly');
    if (host && panel.parentNode !== host) host.appendChild(panel);

    const t = jobTables[currentTable];
    // ★ 收尾链只看**本关别自己的棋盘**有没有收尾落子（用户要求两边分开）：
    //   普通关 = boardEarly/endOrder；boss 关 = boardLate/bossEndOrder。
    const hasEnd = !!t && (boss
        ? (jobBoardHasEnd(boardLate)
            || (Array.isArray(t.bossEndOrder) && t.bossEndOrder.length > 0))
        : (jobBoardHasEnd(boardEarly)
            || (Array.isArray(t.endOrder) && t.endOrder.length > 0)));

    const custom = typeof jobHasBlockPlan === 'function' && jobHasBlockPlan(t, boss);
    panel.style.display = hasEnd || custom ? 'block' : 'none';
    if (!hasEnd && !custom) return;
    const blockEnd = document.getElementById('earlyBlockEnd');
    if (custom && blockEnd) {
        const plan = boss ? t.bossBlockPlan : t.blockPlan;
        const e = plan.end;
        const target = plan.blocks.find(b => b.id === e.to);
        const text = e.type === 'restart' ? '重开本关'
            : e.type === 'jump' ? '回到 ' + (target?.name || '未指定板块') : '等待结算 ' + e.wait + ' 秒';
        blockEnd.textContent = '自由编排 · ' + text + ' ›';
    }

    const p = jobEndParams(t, boss);
    const setV = function (id, v) { const el = document.getElementById(id); if (el) el.value = v; };
    setV('earlyEndType', p.type);
    setV('earlyEndPostDelay', p.post);
    setV('earlyEndLoopCount', p.loopN);
    setV('earlyEndAfterAction', p.after);
    setV('earlyEndSettleMs', p.settleMs);
    setV('earlyEndSubAction', p.sub);
    // ★ 重开换表（2026-11-02）：两选一 ——「不换表」/「重开 n 次后换表」
    {
        const orr = (typeof jobNormOnRestart === 'function')
            ? jobNormOnRestart(t.onRestart) : { count: 0, to: 0 };
        const on = (orr.count > 0);   // 只看次数：to 还没选时也算「已开启」，否则模式会被打回「不换表」
        const modeSel = document.getElementById('earlyEndOnRestartMode');
        if (modeSel) modeSel.value = on ? '1' : '0';
        const box = document.getElementById('earlyEndOnRestartParam');
        if (box) box.style.display = on ? 'inline-flex' : 'none';
        setV('earlyEndOnRestartCount', orr.count || 1);   // 最低 1（0 = 不换表，靠模式表达）
        const sel = document.getElementById('earlyEndOnRestartTo');
        if (sel) {
            const keep = String(orr.to || 0);
            sel.innerHTML = '';
            const o0 = document.createElement('option');
            o0.value = '0';
            o0.textContent = '（选目标表）';
            sel.appendChild(o0);
            (jobTables || []).forEach(function (x, i) {
                if (i === currentTable) return;          // 不含自己
                const o = document.createElement('option');
                o.value = String(i + 1);
                o.textContent = '表' + (i + 1);
                sel.appendChild(o);
            });
            if (parseInt(keep, 10) > (jobTables || []).length) {
                const o = document.createElement('option');
                o.value = keep;
                o.textContent = '表' + keep + '（已不存在）';
                sel.appendChild(o);
            }
            sel.value = keep;
        }
    }
    jobEndParamsVisibility(p);
}

// 收尾面板的行显隐（类型/超时后动作 联动）
function jobEndParamsVisibility(p) {
    const boss = jobIsBossBoard();
    const show = function (id, on) { const el = document.getElementById(id); if (el) el.style.display = on ? 'flex' : 'none'; };
    const custom = typeof jobHasBlockPlan === 'function' && jobHasBlockPlan(jobTables[currentTable], boss);
    show('earlyBlockEndRow', custom);
    show('earlyEndAfterRow', !custom);
    if (custom) {
        // 重开换表仍是表级设置。其余三链参数保留给「恢复三链」，避免误改未生效的值。
        for (const row of ['Type','Post','Loops','Settle','Sub']) show('earlyEnd' + row + 'Row', false);
        return;
    }
    // ★★ 2026-12-07（用户要求「boss 关设置要和普通关差不多」）：
    //   以前 boss 关只显示「重开 N 次后收尾」+「收尾超时后动作」两行，
    //   收尾类型 / 循环链路数全被砍掉 —— 结果 boss 只能用「重开」触发收尾，
    //   而那条路在收尾重开是死的时候永远等不到（见 HANDOFF §10.29）。
    //   现在两边**同一套控件**：
    //     · 收尾类型（detect / loops）两边都有；
    //     · 「循环链跑满 N 圈」两边都有（字段共用 t.endLoopCount）；
    //     · 「收尾前等待」只有 detect 用得上（loops 模式不识别僵尸头像）；
    //     · boss 额外保留「本关重开满 N 次 -> 收尾」那一行（普通关没有这个触发）。
    show('earlyEndTypeRow', true);
    // ★ 2026-12-07：boss 关的「识别僵尸头像」选项**置灰**（没有那个头像可认），
    //   旁边给一行说明；下拉框本身仍显示，让用户知道「只能用圈数」。
    const typeSel = document.getElementById('earlyEndType');
    if (typeSel) {
        const optDetect = typeSel.querySelector('option[value="detect"]');
        if (optDetect) {
            optDetect.disabled = boss;
            optDetect.textContent = boss ? '识别僵尸头像（boss 关不可用）' : '识别僵尸头像';
        }
        if (boss) typeSel.value = 'loops';
    }
    const bossNote = document.getElementById('earlyEndTypeBossNote');
    if (bossNote) bossNote.style.display = boss ? 'inline' : 'none';
    show('earlyEndPostRow', !boss && p.type === 'detect');     // 收尾前等待 = 僵尸头像检测节点 post_delay
    show('earlyEndLoopsRow', p.type === 'loops');              // 循环链跑满几圈（两边共用）
    show('earlyEndSettleRow', p.after === 'settle');           // 等待结算时长
    show('earlyEndSubRow', p.after === 'sub');                 // 子动作
}

// 数字输入写回当前表并本地保存
function jobOnEndParamInput(which) {
    const t = jobTables[currentTable];
    if (!t) return;
    // [输入框 id, 表字段, 默认值, 下限]
    const map = {
        post:   ['earlyEndPostDelay', 'endPostDelay', 15000, 0],
        loops:  ['earlyEndLoopCount', 'endLoopCount', 3, 0],
        settle: ['earlyEndSettleMs', 'endSettleMs', 15000, 0],
    };
    const m = map[which];
    if (!m) return;
    const input = document.getElementById(m[0]);
    if (!input) return;
    // ★ 2026-12-12：清空输入框 = **恢复默认**，不是填 0（第 8 条）。
    //   以前是 `let v = Number(input.value)` —— Number('') 等于 0 且 Number.isFinite(0)
    //   为真，于是 '' 一路通过校验被写成 0：endPostDelay 变 0 = 收尾前不再等待，
    //   endLoopCount 变 0 = 立刻收尾。更怪的是输入 'abc' 反而能正确回落默认。
    //   现在：'' / 空格 / 非数字 -> 默认值（并把框回填成默认值，让用户看得见）；
    //         显式数字（含显式 0）原样生效，只夹下限。
    let v = jobIntOrDef(input.value, m[2]);
    if (v < m[3]) v = m[3];
    input.value = String(v);
    // ★ 2026-12-06：「等待结算时长」按关别分开（boss 关写 bossEndSettleMs）
    // ★ 2026-12-07：「循环链跑几圈」**两边共用一个字段** `endLoopCount`（用户要求
    //   普通关与 boss 设置一致），所以不用 jobEndFieldName 区分关别。
    t[which === 'settle' ? jobEndFieldName('endSettleMs', jobIsBossBoard()) : m[1]] = v;
    jobSaveLocal();
}

// ★ 2026-12-07：boss「重开 N 次后收尾」那个触发已按用户要求**删除**，
//   对应的输入框与处理函数（jobOnBossEndAfterInput）一并移除。
//   现在 boss 与普通关一样，只由「循环链跑满 N 圈」触发收尾。

// 下拉栏「收尾类型」变化
// ★ 2026-12-07：boss 关**不写 t.endType** —— 它的收尾类型只认圈数（认不了僵尸头像，
//   见 jobEndParams / compile.py 的同一段注释）。这里直接弹回 loops，别把 dirty 写进表。
function jobOnEndTypeChange() {
    const t = jobTables[currentTable];
    if (!t) return;
    const sel = document.getElementById('earlyEndType');
    if (!sel) return;
    if (jobIsBossBoard()) {
        sel.value = 'loops';
        jobEndParamsVisibility(jobEndParams(t, true));
        return;
    }
    t.endType = (sel.value === 'loops') ? 'loops' : 'detect';
    jobEndParamsVisibility(jobEndParams(t));
    jobSaveLocal();
}

// 下拉栏「收尾超时后动作」变化时写回，并刷新行显隐
function jobOnEndAfterChange() {
    const t = jobTables[currentTable];
    if (!t) return;
    const sel = document.getElementById('earlyEndAfterAction');
    if (!sel) return;
    const v = (sel.value === 'restart' || sel.value === 'settle') ? sel.value : 'sub';
    t[jobEndFieldName('endAfterAction', jobIsBossBoard())] = v;
    jobEndParamsVisibility(jobEndParams(t, jobIsBossBoard()));
    jobSaveLocal();
}

// 下拉栏「子动作」变化时写回
function jobOnEndSubChange() {
    const t = jobTables[currentTable];
    if (!t) return;
    const sel = document.getElementById('earlyEndSubAction');
    if (!sel) return;
    const v = (sel.value === 'once' || sel.value === 'end') ? sel.value : 'loop';
    t[jobEndFieldName('endSubAction', jobIsBossBoard())] = v;
    jobSaveLocal();
}

function jobBindEndParams() {
    const endLink = document.getElementById('earlyBlockEnd');
    if (endLink) endLink.onclick = () => jobOpenBlockEditor('end');
    const bindInput = function (id, which) {
        const el = document.getElementById(id);
        if (el && !el._endBound) {
            el._endBound = true;
            el.addEventListener('input', function () { jobOnEndParamInput(which); });
        }
    };
    bindInput('earlyEndPostDelay', 'post');
    bindInput('earlyEndLoopCount', 'loops');
    bindInput('earlyEndSettleMs', 'settle');
    const ts = document.getElementById('earlyEndType');
    if (ts && !ts._endBound) {
        ts._endBound = true;
        ts.addEventListener('change', jobOnEndTypeChange);
    }
    const as = document.getElementById('earlyEndAfterAction');
    if (as && !as._endBound) {
        as._endBound = true;
        as.addEventListener('change', jobOnEndAfterChange);
    }
    const ss = document.getElementById('earlyEndSubAction');
    if (ss && !ss._endBound) {
        ss._endBound = true;
        ss.addEventListener('change', jobOnEndSubChange);
    }
    // ★ 重开换表（2026-11-02）：模式（不换表 / 重开 n 次后换表）+ 次数（最低 1）+ 目标表
    const rm = document.getElementById('earlyEndOnRestartMode');
    if (rm && !rm._endBound) {
        rm._endBound = true;
        rm.addEventListener('change', function () {
            const t = jobTables[currentTable];
            if (!t) return;
            const cur = (typeof jobNormOnRestart === 'function')
                ? jobNormOnRestart(t.onRestart) : { count: 0, to: 0 };
            if (this.value === '1') {
                // 切到「重开换表」：次数最低 1（原来是 0）
                t.onRestart = { count: (cur.count >= 1 ? cur.count : 1), to: cur.to };
            } else {
                t.onRestart = { count: 0, to: 0 };     // 不换表 = 两个都清
            }
            const box = document.getElementById('earlyEndOnRestartParam');
            if (box) box.style.display = (t.onRestart.count > 0)
                ? 'inline-flex' : 'none';
            const ci = document.getElementById('earlyEndOnRestartCount');
            if (ci) ci.value = t.onRestart.count || 1;
            const target = document.getElementById('earlyEndOnRestartTo');
            if (target) target.value = String(t.onRestart.to);
            if (typeof jobRenderTabs === 'function') jobRenderTabs();
            jobSaveLocal();
        });
    }
    const rc = document.getElementById('earlyEndOnRestartCount');
    if (rc && !rc._endBound) {
        rc._endBound = true;
        rc.addEventListener('change', function () {
            const t = jobTables[currentTable];
            if (!t) return;
            const cur = (typeof jobNormOnRestart === 'function')
                ? jobNormOnRestart(t.onRestart) : { count: 0, to: 0 };
            const n = parseInt(this.value, 10);
            // ★ 最低 1：填 0 / 负数 / 垃圾 -> 1
            const cnt = (Number.isFinite(n) && n >= 1) ? Math.min(9999, Math.floor(n)) : 1;
            t.onRestart = { count: cnt, to: cur.to };
            this.value = cnt;
            jobSaveLocal();
        });
    }
    const rt = document.getElementById('earlyEndOnRestartTo');
    if (rt && !rt._endBound) {
        rt._endBound = true;
        rt.addEventListener('change', function () {
            const t = jobTables[currentTable];
            if (!t) return;
            const cur = (typeof jobNormOnRestart === 'function')
                ? jobNormOnRestart(t.onRestart) : { count: 0, to: 0 };
            const to = parseInt(this.value, 10);
            t.onRestart = {
                count: cur.count,
                to: (Number.isFinite(to) && to >= 1 && to !== (currentTable + 1)) ? Math.floor(to) : 0
            };
            this.value = String(t.onRestart.to || 0);
            if (typeof jobRenderTabs === 'function') jobRenderTabs();
            const box = document.getElementById('earlyEndOnRestartParam');
            if (box) box.style.display = (t.onRestart.count > 0)
                ? 'inline-flex' : 'none';
            jobSaveLocal();
        });
    }
}


// 取得某条链的顺序。每一段是 {key, from, to}：
//   key  = 槽位键（card1 / feed / shovel）
//   from = 从该槽的第几个落点开始（0 起算）
//   to   = 到第几个落点为止（不含）；null = 到最后
// 支持同一个槽在链里出现多次 —— 这样才能把「槽1 的 2 株」拆成两块，
// 中间插进别的槽（例如：种槽1 → 喂豆 → 再种槽1）。
function jobGetChainOrder(t, which, board, forceBoss) {
    // ★ 普通关与 boss 关各自独立的链条字段
    //   forceBoss：导出 boss 链时显式声明（board 可能是上一张表的棋盘，
    //   引用判断会失效 —— 见 jobChainField 注释）
    const field = jobChainField(which, board, forceBoss);
    const all = jobAllSlotKeys();
    let raw = Array.isArray(t[field]) ? t[field] : [];

    // 当前正在编辑的棋盘（按 tab 推断）。后面「补空槽」「覆盖率修复」「写回」
    // 都要用它，所以提到最前面算一次。
    let _editingBoard = null;
    try {
        const _tab = document.querySelector('.tab.active')?.dataset.tab;
        _editingBoard = (_tab === 'late') ? boardLate : boardEarly;
    } catch (e) { _editingBoard = null; }

    // 本次调用该用哪块棋盘：优先调用方传入的，否则用当前编辑的那块
    const _useBoard = board || _editingBoard;

    // 兼容旧数据：以前存的是裸键名字符串数组 → 转成 {key, from:0, to:null}
    // ★ 通用动作段（key = 'ga:<id>'）没有格子，用 ga 字段标记，不走 from/to
    let segs = raw.map(function (e) {
        if (typeof e === 'string') {
            return jobGenericActionById(e) ? { key: JOB_GA_PREFIX + e, ga: e }
                                           : { key: e, from: 0, to: null };
        }
        if (e && typeof e === 'object' && e.key) {
            const k = String(e.key);
            if (jobIsGenericKey(k)) {
                const o2 = { key: k, ga: k.slice(JOB_GA_PREFIX.length) };
                if (typeof jobCarryBlockRef === 'function') jobCarryBlockRef(e, o2);
                // ★ 等待动作的毫秒数（其它通用动作没有这个字段）；空值当没设置
                const _gMs = jobMsValue(e.ms);
                if (_gMs !== null) o2.ms = _gMs;
                // ★ 切换形态动作的槽位与次数
                //   —— 必须在这里显式保留，否则「保存后重载」会被静默丢掉，
                //      段变成没有 slot 的 form，运行时判越界直接不执行。
                if (e.slot !== undefined && Number.isFinite(Number(e.slot))) o2.slot = Number(e.slot);
                if (e.times !== undefined && Number.isFinite(Number(e.times))) o2.times = Number(e.times);
                // ★ 连击间隔（ms，默认 0）
                if (e.comboMs !== undefined && Number.isFinite(Number(e.comboMs))) o2.comboMs = Number(e.comboMs);
                // ★ 连击参与识别（默认开不落盘；false 必须保留）
                if (e.comboWatch === false) o2.comboWatch = false;
                // ★★ 2026-12-10 晚：通用动作的 DSL 规格快照 —— 不保留就会被静默丢掉，
                //   重载后段变成"没有规格"，运行时退回硬编码（等于 JSON 白改）。
                if (typeof jobActionDslFields === 'function') {
                    Object.assign(o2, jobActionDslFields(e));
                }
                jobCopyWaveParams(e, o2);
                // ★ 自定义动作的 act/from/to/pairs —— 不保留就被静默丢成空段
                if (o2.ga === 'custom') jobCopyCustomFields(e, o2);
                // ★ 使用神器快照（artName/artType/artBody）—— 同上
                if (o2.ga === 'artifact' && typeof jobCopyArtifactFields === 'function') {
                    jobCopyArtifactFields(e, o2);
                }
                // ★ 无间隔组「」标记
                if (e.noint === true) o2.noint = true;
                return o2;
            }
            const o = {
                key: k,
                from: e.from | 0,
                to: (e.to === null || e.to === undefined) ? null : (e.to | 0)
            };
            if (Array.isArray(e.picked) && e.picked.length) o.picked = e.picked.map(Number);
            // ★ 段内自定义顺序（拖动 chip 打乱块内先后时写入）
            if (Array.isArray(e.order) && e.order.length) o.order = e.order.map(Number);
            // ★ 无间隔组「」标记 / 点击格子的连击次数 / 连击间隔
            if (e.noint === true) o.noint = true;
            if (e.times !== undefined && Number.isFinite(Number(e.times))) o.times = Number(e.times);
            if (e.comboMs !== undefined && Number.isFinite(Number(e.comboMs))) o.comboMs = Number(e.comboMs);
            if (e.comboWatch === false) o.comboWatch = false;
            // ★ 滑动时长（每步独立）：不保留就被静默丢成缺省值；空值当没设置
            const _pMs = jobMsValue(e.ms);
            if (_pMs !== null) o.ms = _pMs;
            return o;
        }
        return null;
    }).filter(function (e) {
        if (!e) return false;
        return jobIsGenericKey(e.key) || all.indexOf(e.key) !== -1;
    });

    // 补齐：每个槽至少要有一段；没有任何段的槽补到末尾。
    //
    // ★ 但只在**有落点**的槽上补 —— 空槽补出来的 {from:0,to:null} 是纯噪音：
    //   渲染时 jobResolveSteps 已经会「严格按棋盘」展示该显示的落点，
    //   这里再补一遍只会在每次渲染时把 card2..card8/feed/shovel 全写进 slotOrder，
    //   把用户的链撑得又大又乱（存盘也一起变大）。
    //   导出时也由 jobResolveSteps/jobSegPlacements 保证覆盖，不需要这些空段。
    all.forEach(function (k) {
        if (segs.some(function (s) { return s.key === k; })) return;
        // 该槽在这个形态下棋盘上确实有落点才补
        if (_useBoard && jobPlacementsOf(_useBoard, k, which).length > 0) {
            segs.push({ key: k, from: 0, to: null });
        }
    });

    // ★ 覆盖率修复：链条里若有落点没被任何段覆盖（常见于「拖出成独立块」
    //   之后那个块又被删掉/拖走），这些植物就永远不会被种 ->
    //   游戏里表现成「某一格种不上」。
    //   这里把「没被覆盖的下标」补成一个附加段，保证链路与棋盘一致。
    segs = jobRepairChainCoverage(segs, _useBoard, which, all);

    // 只有传进来的 board 就是「当前编辑棋盘」时才写回
    // ★ 但 forceBoss=true（导出 boss 链）时**绝不写回** ——
    //   否则会把 boss 段覆盖到普通关链条上。
    if (forceBoss !== true && (!board || board === _editingBoard)) {
        t[field] = segs;
    }
    return segs;
}

// 找出「棋盘上有、但链里没覆盖」的落点下标，补成一个附加段加在末尾。
// 返回（可能被修正过的）段数组；调用方负责写回 t[field]。
function jobRepairChainCoverage(segs, board, which, allKeys) {
    if (!board) return segs;
    (allKeys || jobAllSlotKeys()).forEach(function (key) {
        const total = jobPlacementsOf(board, key, which).length;
        if (!total) return;

        // 统计该槽已被覆盖的下标
        const covered = {};
        segs.forEach(function (s) {
            if (s.key !== key) return;
            if (Array.isArray(s.picked) && s.picked.length) {
                s.picked.forEach(function (g) { if (g >= 0 && g < total) covered[g] = true; });
                return;
            }
            const sf = s.from | 0;
            const st = (s.to === null || s.to === undefined) ? total : (s.to | 0);
            for (let g = sf; g < st; g++) if (g >= 0 && g < total) covered[g] = true;
        });

        // 收集漏掉的下标
        const miss = [];
        for (let g = 0; g < total; g++) if (!covered[g]) miss.push(g);
        if (!miss.length) return;

        // 补一段：连续的用 from/to，离散的用 picked
        let contiguous = true;
        for (let k = 1; k < miss.length; k++) {
            if (miss[k] !== miss[k - 1] + 1) { contiguous = false; break; }
        }
        if (contiguous) {
            segs.push({ key: key, from: miss[0], to: miss[miss.length - 1] + 1 });
        } else {
            segs.push({ key: key, from: -1, to: -1, picked: miss.slice() });
        }
        if (window.console && console.warn) {
            console.warn('[jobset] 链条补全：槽 ' + key + ' 有 ' + miss.length
                + ' 个落点未被任何段覆盖，已补为附加段 -> ' + JSON.stringify(miss));
        }
    });
    return segs;
}

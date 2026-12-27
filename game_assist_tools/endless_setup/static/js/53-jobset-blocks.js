// 执行顺序由链条和步骤引用决定。兼容旧文件的动作存储字段仅用于解析参数。
const JOB_BLOCK_SOURCES = ['once', 'loop', 'end'];

function jobHasBlockPlan(t, isBoss) {
    return !!t?.[isBoss ? 'bossBlockPlan' : 'blockPlan'];
}

// 插入动作时可选的执行板块与编排页的「跳过」标记保持一致。
function jobBlockSkipped(b) {
    return !b.enabled || (b.loop && b.count === 0 && ['count', 'any'].includes(b.rule));
}

// 模型：GPT-6，思考强度：未知
// 与运行时 wave_entry_index 一致，空链和跳过的链不能抢占前面的动作。
function jobBlockWaveIndex(blocks, live) {
    return blocks.findIndex(b => b.enter === 'wave' && !jobBlockSkipped(b)
        && b.actions.some(a => !live || live.has(a.ref)));
}

// 模型：GPT-6，思考强度：未知。紧接末波入口的默认循环持续到末波，手动条件原样保留。
function jobApplyBlockDefaults(blocks, live) {
    const wave = jobBlockWaveIndex(blocks, live);
    blocks.forEach((b, i) => {
        if (b.loop && b.autoRule) b.rule = i === blocks.length - 1 || i + 1 === wave ? 'forever' : 'count';
    });
    return wave;
}

// 模型：GPT-6，思考强度：未知
// 空循环和只剩已删除动作的循环会被调度器跳过，仍要提供结束后的去向。
function jobBlockLoopsForever(b, live) {
    return b.enabled && b.loop && b.rule === 'forever' && b.actions.some(a => live.has(a.ref));
}

// seq 会在跨链时重排，删掉末株后也可能复用。把身份随棋盘项或通用动作一起搬，
// 只在用户确认编排时才写进数据；单纯查看旧表不能改变脏标记或撤销快照。
const _jobBlockRefs = new WeakMap();
let _jobBlockSerial = 0;
function jobBlockRefOf(owner) {
    if (owner.blockRef) return owner.blockRef;
    if (!_jobBlockRefs.has(owner)) {
        const id = globalThis.crypto?.randomUUID?.() ||
            Date.now().toString(36) + '-' + (++_jobBlockSerial).toString(36) + '-' + Math.random().toString(36).slice(2);
        _jobBlockRefs.set(owner, id);
    }
    return _jobBlockRefs.get(owner);
}

// 通用动作在段、步骤和跨链载荷之间转换时没有对应的棋盘项，需显式传递引用。
function jobCarryBlockRef(src, dst) {
    if (src.blockRef) dst.blockRef = src.blockRef;
    else if (_jobBlockRefs.has(src)) _jobBlockRefs.set(dst, _jobBlockRefs.get(src));
}

// 未传 refs 时在副本上补齐序号、解析旧段，不让 jobBuildChain 的修复触及正在编辑的表。
// 提交时只给被引用的步骤分配持久身份；清除编排时一并清理本侧身份字段。
function jobBlockSources(t, board, isBoss, refs) {
    const reading = refs === undefined;
    function bind(item, ref) {
        if (reading) return { ...item, blockRef: ref };
        if (refs === null) delete item.blockRef;
        else if (refs.has(ref)) item.blockRef = ref;
        return item;
    }
    const grid = board.map(row => row.map(cell => cell.map(item => bind(item, jobBlockRefOf(item)))));
    const copy = { ...t };
    for (const source of JOB_BLOCK_SOURCES) {
        const field = jobChainField(source, grid, isBoss);
        const raw = t[field];
        if (!Array.isArray(raw)) continue;
        copy[field] = raw.map((seg, i) => {
            // 极早期作业用裸字符串数组，同一动作可能连续出现多次。
            if (typeof seg === 'string') {
                const key = jobGenericActionById(seg) ? JOB_GA_PREFIX + seg : seg;
                if (!jobIsGenericKey(key)) return seg;
                const ref = jobBlockRefOf(raw) + '-' + i;
                if (!reading && !refs?.has(ref)) return seg;
                const linked = bind({ key }, ref);
                if (!reading) raw[i] = linked;
                return linked;
            }
            return seg && jobIsGenericKey(seg.key) ? bind(seg, jobBlockRefOf(seg)) : seg;
        });
    }
    return { table: copy, grid };
}

// 同一段的多个格子各自可被编排。等待按原 mode、槽、坐标和 seq 精确取值，
// 包括显式的 0，避免同格的另一株等待被误套进来。
function jobBlockCollector(t, isBoss, catalog) {
    const waits = (isBoss ? t.bossWaitAfter : t.waitAfter) || {};
    return function (item, seg, places) {
        const source = item.mode;
        if (!places) {
            if (!seg.blockRef) return;
            let label = item.label;
            if (item.action === 'wait') label += ' · ' + jobWaitMsValue(item.ms) + ' 毫秒';
            else if (item.action === 'custom') label = jobCustomSummary(item);
            else {
                const detail = item.artName || jobParamsSummary(jobGenericActionOfKey(item.key), item);
                if (detail) label += ' · ' + detail;
                else if (item.times > 1) label += ' ×' + item.times;
            }
            catalog.push({ ref: seg.blockRef, source, label, seg: item });
            return;
        }
        places.forEach((p, i) => {
            const ref = p.item.blockRef;
            if (!ref) return;
            const key = jobPlacementKey(source, item.key, p.r, p.c, p.item.seq);
            const seconds = Number(waits[key]);
            const waitAfter = Number.isFinite(seconds) && seconds > 0 ? seconds : 0;
            const label = item.label + ' · ' + (p.c + 1) + ',' + (p.r + 1);
            catalog.push({ ref, source, label, seg: { ...item, cells: [item.cells[i]], waitAfter } });
        });
    };
}

function jobBlockCatalog(t, board, isBoss) {
    const { table, grid } = jobBlockSources(t, board, isBoss);
    const catalog = [];
    const visit = jobBlockCollector(table, isBoss, catalog);
    for (const source of JOB_BLOCK_SOURCES) jobBuildChain(table, grid, source, isBoss, visit);
    return catalog;
}

// 只复制当前侧的落点、等待和三条链。所有步骤在副本里都有稳定身份，
// 因此同名动作、同格多株、重复引用都不需要按显示位置反查。
function jobCreateBlockDraft(t, board, boss) {
    const { table, grid } = jobBlockSources(t, board, boss);
    jobEnsureSeq(grid);
    const wait = boss ? 'bossWaitAfter' : 'waitAfter';
    const data = { [wait]: { ...table[wait] } };
    for (const which of JOB_BLOCK_SOURCES) {
        data[jobChainField(which, grid, boss)] = jobGetChainOrder(table, which, grid, boss);
    }
    return { grid, data, dirty: [], boardChanged: false };
}

// 草稿里的临时身份不写入未编排动作。仅提交操作过的链，保留另一侧和其他表。
function jobCommitBlockDraft(t, board, boss, draft, plan) {
    const refs = new Set(plan?.blocks.flatMap(b => b.actions.map(a => a.ref)));
    function trim(item) {
        if (item.blockRef && !refs.has(item.blockRef)) delete item.blockRef;
    }
    if (draft.boardChanged) {
        draft.grid.forEach(row => row.forEach(cell => cell.forEach(trim)));
        board.splice(0, board.length, ...draft.grid);
        const wait = boss ? 'bossWaitAfter' : 'waitAfter';
        t[wait] = draft.data[wait];
    }
    for (const which of draft.dirty) {
        const field = jobChainField(which, board, boss);
        t[field] = draft.data[field];
        t[field].forEach(trim);
        if (draft.boardChanged) jobPruneWaitAfter(t, board, which);
    }
}

// 文件、缓存和编辑器提交走同一格式。这里重新构造所有对象，草稿不共享任何表内引用。
function jobNormalizeBlockPlan(plan, isBoss) {
    // 模型：GPT-6，思考强度：未知
    if (![1, 2].includes(plan?.version) || !Array.isArray(plan.blocks) || !plan.blocks.length) {
        throw new Error('种植顺序的版本或链条列表无效');
    }
    const number = (value, fallback) => value == null || value === '' || !Number.isFinite(+value) || +value < 0
        ? fallback : +value;
    const rules = ['count', 'time', 'any', 'all', 'forever'];
    if (!isBoss) rules.push('wave');
    const ids = new Set();
    const blocks = plan.blocks.map((b, index) => {
        if (!b || typeof b.id !== 'string' || !b.id || ids.has(b.id) || !Array.isArray(b.actions)) {
            throw new Error('第 ' + (index + 1) + ' 条链的标识或动作列表无效');
        }
        ids.add(b.id);
        // 模型：GPT-6，思考强度：未知
        // 旧版红色标记没有执行语义。只有显式进入条件才启用末波识别。
        if (b.enter !== undefined && b.enter !== 'next' && b.enter !== 'wave') {
            throw new Error('第 ' + (index + 1) + ' 条链的进入条件无效');
        }
        if (isBoss && b.enter === 'wave') throw new Error('Boss 关不支持识别最后一波');
        if (b.enter === 'wave' && b.loop && b.rule === 'wave') {
            throw new Error('第 ' + (index + 1) + ' 条链不能同时用最后一波进入和结束循环');
        }
        const validRule = rules.includes(b.rule);
        return {
            id: b.id, name: String(b.name || ('链 ' + (index + 1))),
            enabled: b.enabled !== false, loop: b.loop === true,
            ...(b.enter === 'wave' ? { enter: 'wave' } : {}),
            ...(b.loop === true || typeof b.autoRule === 'boolean' ? { autoRule: b.autoRule === true || !validRule } : {}),
            rule: validRule ? b.rule : 'count',
            count: Math.floor(number(b.count, 3)), seconds: Math.max(0.001, number(b.seconds, 7)),
            clock: b.clock === 'global' ? 'global' : 'local',
            cut: b.cut === 'action' ? 'action' : 'round', gap: number(b.gap, 0),
            actions: b.actions.map(a => {
                if (!a || typeof a.ref !== 'string' || !a.ref) throw new Error('链条中的动作缺少标识');
                return { ref: a.ref, ...(typeof a.noint === 'boolean' ? { noint: a.noint } : {}), freq: ['first', 'every'].includes(a.freq) ? a.freq : 'all',
                    every: Math.max(1, Math.floor(number(a.every, 1))) };
            })
        };
    });
    jobApplyBlockDefaults(blocks);
    const end = plan.end || {};
    // 模型：GPT-6，思考强度：未知。普通顺序继续使用 v1，旧执行器不会误跑末波作业。
    return { version: blocks.some(b => b.enter === 'wave') ? 2 : 1, blocks, end: {
        // 模型：GPT-6，思考强度：未知
        before: number(end.before, 0), wait: number(end.wait, JOB_END_SETTLE_MS_DEFAULT / 1000),
        type: ['restart', 'jump'].includes(end.type) ? end.type : 'settle',
        to: typeof end.to === 'string' ? end.to : 'loop'
    } };
}

function jobBlockPlan(t, board, isBoss) {
    if (jobHasBlockPlan(t, isBoss)) {
        return jobNormalizeBlockPlan(isBoss ? t.bossBlockPlan : t.blockPlan, isBoss);
    }
    const catalog = jobBlockCatalog(t, board, isBoss);
    const params = jobEndParams(t, isBoss);
    // 旧文件按已有动作和控制流生成链条，打开预览时不回写文件。
    const blocks = JOB_BLOCK_SOURCES.map(id => ({
        id, loop: id === 'loop',
        actions: catalog.filter(a => a.source === id).map(a => ({ ref: a.ref }))
    }));
    const loop = blocks[1];
    const hasEnd = blocks[2].actions.length > 0;
    loop.count = params.loopN;
    // 模型：GPT-6，思考强度：未知
    // 旧三链有收尾时保留原来的轮数或末波判断，无收尾时沿用末尾循环默认值。
    if (hasEnd) loop.rule = params.type === 'detect' ? 'wave' : 'count';
    const type = !hasEnd ? 'settle' : params.after === 'sub' ? 'jump' : params.after;
    const used = blocks.filter(b => b.actions.length || b.rule === 'wave' || (type === 'jump' && b.id === params.sub));
    if (!used.length) used.push(blocks[0]);
    return jobNormalizeBlockPlan({ version: 1, blocks: used, end: {
        before: loop.rule === 'wave' ? params.post / 1000 : 0,
        type, to: type === 'jump' ? params.sub : used[0].id, wait: params.settleMs / 1000
    } }, isBoss);
}

// 同一动作可在多条链上出现，角标和格内顺序都按实际执行位置显示。
function jobBlockLocations(t, board, boss) {
    const plan = (boss ? t.bossBlockPlan : t.blockPlan) || jobBlockPlan(t, board, boss);
    const positions = new Map();
    // 模型：GPT-6，思考强度：未知
    plan.blocks.forEach((b, i) => {
        const type = jobBlockType(b);
        b.actions.forEach(({ ref }, j) => {
            if (!positions.has(ref)) positions.set(ref, []);
            positions.get(ref).push({ id: b.id, name: b.name, index: i + 1, step: j + 1, type });
        });
    });
    return positions;
}

// 调用方统一重绘并调用 jobSaveLocal()；本函数只提交一次数据变更。
function jobSetBlockPlan(t, isBoss, plan, board) {
    const field = isBoss ? 'bossBlockPlan' : 'blockPlan';
    const next = plan === null ? null : jobNormalizeBlockPlan(plan, isBoss);
    const refs = next && new Set(next.blocks.flatMap(b => b.actions.map(a => a.ref)));
    jobBlockSources(t, board ?? jobSideBoardOf(t, isBoss ? 'boss' : 'normal'), isBoss, refs);
    if (next) t[field] = next;
    else delete t[field];
}

function jobExportBlockPlan(t, isBoss, catalog) {
    const plan = jobNormalizeBlockPlan(isBoss ? t.bossBlockPlan : t.blockPlan, isBoss);
    const live = new Map(catalog.map(a => [a.ref, a.seg]));
    for (const block of plan.blocks) {
        // 模型：GPT-6，思考强度：未知
        // 已删步骤仍在编辑计划里供用户核对、撤销；不按旧序号找替身，也不执行旧快照。
        block.actions = block.actions.filter(a => live.has(a.ref)).map(a => {
            const step = { ...live.get(a.ref), freq: a.freq, every: a.every };
            if (a.noint === true) step.noint = true;
            if (a.noint === false) delete step.noint;
            return step;
        });
    }
    // 模型：GPT-6，思考强度：未知。已删除动作不参与末波判断，自动选择状态只留在编辑器。
    jobApplyBlockDefaults(plan.blocks);
    for (const block of plan.blocks) delete block.autoRule;
    return plan;
}

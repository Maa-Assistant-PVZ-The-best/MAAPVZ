// 板块只保存编排和步骤引用。动作参数仍存于原三链，编辑时共享草稿，导出时再展开。
const JOB_BLOCK_SOURCES = ['once', 'loop', 'end'];
const JOB_BLOCK_NAMES = ['单次链', '循环链', '收尾链'];

function jobHasBlockPlan(t, isBoss) {
    return !!t?.[isBoss ? 'bossBlockPlan' : 'blockPlan'];
}

// 插入动作时可选的执行板块与编排页的「跳过」标记保持一致。
function jobBlockSkipped(b) {
    return !b.enabled || (b.loop && b.count === 0 && ['count', 'any'].includes(b.rule));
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
// 提交时只给被引用的步骤分配持久身份；恢复跟随三链时清掉本侧的身份字段。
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
    if (plan?.version !== 1 || !Array.isArray(plan.blocks) || !plan.blocks.length) {
        throw new Error('自由链的版本或板块列表无效');
    }
    const number = (value, fallback) => value == null || value === '' || !Number.isFinite(+value) || +value < 0
        ? fallback : +value;
    const rules = ['count', 'time', 'any', 'all', 'forever'];
    if (!isBoss) rules.push('wave');
    const ids = new Set();
    const blocks = plan.blocks.map((b, index) => {
        if (!b || typeof b.id !== 'string' || !b.id || ids.has(b.id) || !Array.isArray(b.actions)) {
            throw new Error('自由链第 ' + (index + 1) + ' 个板块的标识或动作列表无效');
        }
        ids.add(b.id);
        return {
            id: b.id, name: String(b.name || ('板块 ' + (index + 1))),
            enabled: b.enabled !== false, loop: b.loop === true,
            rule: rules.includes(b.rule) ? b.rule : 'count',
            count: Math.floor(number(b.count, 3)), seconds: Math.max(0.001, number(b.seconds, 7)),
            clock: b.clock === 'global' ? 'global' : 'local',
            cut: b.cut === 'action' ? 'action' : 'round', gap: number(b.gap, 0),
            actions: b.actions.map(a => {
                if (!a || typeof a.ref !== 'string' || !a.ref) throw new Error('自由链动作缺少来源');
                return { ref: a.ref, freq: ['first', 'every'].includes(a.freq) ? a.freq : 'all',
                    every: Math.max(1, Math.floor(number(a.every, 1))) };
            })
        };
    });
    const end = plan.end || {};
    return { version: 1, blocks, end: {
        before: number(end.before, 0), wait: number(end.wait, 15),
        type: ['restart', 'jump'].includes(end.type) ? end.type : 'settle',
        to: typeof end.to === 'string' ? end.to : 'loop'
    } };
}

function jobBlockPlan(t, board, isBoss, useOriginal) {
    if (!useOriginal && jobHasBlockPlan(t, isBoss)) {
        return jobNormalizeBlockPlan(isBoss ? t.bossBlockPlan : t.blockPlan, isBoss);
    }
    const catalog = jobBlockCatalog(t, board, isBoss);
    const params = jobEndParams(t, isBoss);
    const blocks = JOB_BLOCK_SOURCES.map((id, i) => ({
        id, name: JOB_BLOCK_NAMES[i], loop: id === 'loop',
        actions: catalog.filter(a => a.source === id).map(a => ({ ref: a.ref }))
    }));
    const loop = blocks[1];
    const hasEnd = blocks[2].actions.length > 0;
    loop.count = params.loopN;
    if (!hasEnd && loop.actions.length) loop.rule = 'forever';
    if (hasEnd && params.type === 'detect') loop.rule = 'wave';
    return jobNormalizeBlockPlan({ version: 1, blocks, end: {
        before: loop.rule === 'wave' ? params.post / 1000 : 0,
        type: !hasEnd ? 'settle' : params.after === 'sub' ? 'jump' : params.after,
        to: params.sub, wait: params.settleMs / 1000
    } }, isBoss);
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
        // 已删步骤仍在编辑计划里供用户核对、撤销；不按旧序号找替身，也不执行旧快照。
        block.actions = block.actions.filter(a => live.has(a.ref)).map(a => ({
            ...live.get(a.ref), freq: a.freq, every: a.every
        }));
    }
    return plan;
}

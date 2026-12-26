
// ============================================================
// 种植顺序链条：拖动整块，决定「先种哪个槽」
// 顺序存放在 t.slotOrder（该表专属），运行时按此顺序执行
// ============================================================
let seqDrag = null;   // { kind, key, which, ... } 正在拖动的槽 / 等待 / 单株
let jobSeqSel = {};   // 顺序链里勾选的落点：{ 'once:card1#3': {key,gidx,which}, ... }（用于批量拖出）

// 一个槽的稳定标识：植物槽是 'card<N>'，落子动作（喂豆/铲子/点击格子…）
// 直接用它的 id。
//   ★ 由注册表驱动：新增落子动作自动被认出来，不需要在这里加分支。
//     （以前写死 feed|shovel，新动作会被错认成 'card<数字>'。）
function jobSlotKeyOf(s) {
    if (typeof jobBoardActionById === 'function' && jobBoardActionById(s)) return String(s);
    if (typeof jobBoardActionByArmedNo === 'function') {
        const act = jobBoardActionByArmedNo(s);
        if (act) return act.id;
    }
    return 'card' + s;
}

// 该槽在棋盘上是否落了子
function jobSlotHasPlacement(board, key) {
    return jobCollectSlot(board, key).length > 0;
}

// 某槽已落点数量
function jobSlotCount(board, key) { return jobCollectSlot(board, key).length; }

// 收集某槽在棋盘上的全部落点（按当前 seq 排序）
function jobCollectSlot(board, scopeId) {
    const out = [];
    if (!board) return out;
    for (let r = 0; r < board.length; r++) {
        for (let c = 0; c < board[r].length; c++) {
            (board[r][c] || []).forEach((it, i) => {
                if (it.id === scopeId) out.push({ r: r, c: c, idx: i, item: it });
            });
        }
    }
    out.sort(function (a, b) {
        const qa = (typeof a.item.seq === 'number') ? a.item.seq : 9999;
        const qb = (typeof b.item.seq === 'number') ? b.item.seq : 9999;
        return qa - qb;
    });
    return out;
}

// 全部槽位键：槽1~8 + 所有注册的落子动作（喂豆/铲子/点击格子/未来扩展）
//   ★ 落子动作来自 JOB_BOARD_ACTIONS 注册表（15-board-actions.js）——
//     新增一个动作会自动出现在这里，本函数不需要改。
function jobAllSlotKeys() {
    const a = [];
    for (let s = 1; s <= 8; s++) a.push('card' + s);
    if (typeof JOB_BOARD_ACTIONS !== 'undefined') {
        JOB_BOARD_ACTIONS.forEach(function (act) {
            if (act && act.id) a.push(act.id);
        });
    } else {
        a.push('feed');       // 注册表没加载时的兜底
        a.push('shovel');
    }
    return a;
}

// 该槽位键是不是「落子动作」（喂豆/铲子/点击格子…），是则返回定义
function jobBoardActionOfKey(key) {
    if (typeof jobBoardActionById !== 'function') return null;
    return jobBoardActionById(key);
}

// 该槽位键是不是「点一下格子」类的动作（不需要卡槽起点）
function jobIsTapKey(key) {
    const act = jobBoardActionOfKey(key);
    return !!act && act.dslType === 'tap';
}

// 该槽位键在「所有形态」下的落点总数（用于判断要不要显示它的 chip）
//   ★ 2026-12-06：boss 关也有收尾链了，所以两边都数三个形态。
function jobPlacementCountAllModes(key, boss) {
    const modes = JOB_SLOT_MODES;
    const board = boss ? boardLate : boardEarly;
    let n = 0;
    modes.forEach(function (m) {
        n += jobPlacementsOf(board, key, m).length;
    });
    return n;
}

// ★ 落子动作是否「在棋盘里」——决定它要不要**常驻**在左侧面板。
//
//   规则（用户要求）：
//     · 「更多」里选过的动作，只要**该关棋盘上还留着它的落子**，就常驻显示；
//     · 否则不显示（左侧保持干净），W/S 也**不能**循环到它。
//     · 普通关与 boss 关**各自独立**统计 —— 各自读自己的那张 board，
//       所以在普通关放了「点击格子」不会让 boss 关也常驻，反之亦然。
//     · 与形态无关：单次 / 循环 / 收尾 任意一种形态下落了子都算
//       （2026-12-06 起 boss 关也有收尾链，两边都数三形态）。
//
//   注意 boardEarly / boardLate 是全局棋盘引用，跟当前 tab 无关 ——
//   所以必须显式传 boss，不能依赖 jobIsBossBoard()（那只反映当前 tab）。
function jobBoardActionHasPlacement(act) {
    if (!act) return false;
    const key = act.id || act;
    return jobPlacementCountAllModes(key, jobIsBossBoard()) > 0;
}

// W/S 可否循环到某个落子动作 —— 内置动作（喂豆/铲子）永远可以；
// 扩展动作必须已落在当前关的棋盘上。
function jobBoardActionCycleable(act) {
    if (!act) return false;
    if (act.builtin) return true;
    return jobBoardActionHasPlacement(act);
}

// 选中的去向只影响下次落子，切换它不改作业数据、不进入撤销记录。
// 用表对象、关别、槽位和链 ID 定位，改链名或重排后仍能找到原选择。
const _jobPlacementChoices = new WeakMap();

// 模型：GPT-6，思考强度：未知
// 仅普通关按末位推断收尾。两种关别都保留手选的类型和旧版 end 标记。
function jobBlockType(block, index, blocks, boss = false) {
    if (!block) return 'unused';
    if (block.loop === true) return 'loop';
    const finishing = typeof block.finishing === 'boolean' ? block.finishing
        : block.id === 'end' || (!boss && block.enabled !== false && index === blocks?.length - 1);
    return finishing ? 'end' : 'once';
}

function jobChainTypeLabel(type) {
    return { once: '单次', loop: '循环', end: '收尾', unused: '未编排' }[type];
}

function jobPlacementLabel(target, showType = false) {
    if (!target.id) return '未编排';
    const label = '链 ' + target.index;
    const name = target.name && target.name !== label ? label + ' · ' + target.name : label;
    return showType ? name + ' · ' + jobChainTypeLabel(target.type) : name;
}

function jobPlacementTargets(t, boss = jobIsBossBoard()) {
    const plan = t?.[boss ? 'bossBlockPlan' : 'blockPlan'] ||
        (t && typeof jobBlockPlan === 'function' ? jobBlockPlan(t, boss ? boardLate : boardEarly, boss) : null);
    const targets = [];
    if (plan) {
        plan.blocks.forEach((b, i) => {
            if (!b.id || jobBlockSkipped(b)) return;
            targets.push({ id: b.id, name: b.name, index: i + 1, type: jobBlockType(b, i, plan.blocks, boss) });
        });
    } else {
        targets.push({ id: 'once', name: '链 1', index: 1, type: 'once' });
    }
    targets.push({ id: '', name: '未编排', index: 0, type: 'unused' });
    return targets;
}

function jobPlacementTarget(t, key, boss = jobIsBossBoard(), targets = jobPlacementTargets(t, boss)) {
    const choices = _jobPlacementChoices.get(t)?.[boss ? 1 : 0];
    const selected = choices?.get(key);
    return targets.find(target => target.id === selected) || targets[0];
}

function jobChoosePlacement(t, key, id, boss = jobIsBossBoard()) {
    const targets = jobPlacementTargets(t, boss);
    const current = jobPlacementTarget(t, key, boss, targets);
    const next = id === undefined
        ? targets[(targets.indexOf(current) + 1) % targets.length]
        : targets.find(target => target.id === id) || current;
    if (!_jobPlacementChoices.has(t)) _jobPlacementChoices.set(t, [new Map(), new Map()]);
    _jobPlacementChoices.get(t)[boss ? 1 : 0].set(key, next.id);
    return next;
}

// 在写入棋盘前转换旧作业，否则新落点会被旧链解析器自动补入一次。
// 即使选中了「未编排」也要固定原计划，避免下次解析时误执行。
function jobAssignPlacement(t, board, boss, item) {
    const field = boss ? 'bossBlockPlan' : 'blockPlan';
    if (!t[field]) jobSetBlockPlan(t, boss, jobBlockPlan(t, board, boss), board);
    const target = jobPlacementTarget(t, item.id, boss);
    if (!target.id) return;
    item.blockRef = jobBlockRefOf(item);
    t[field].blocks[target.index - 1].actions.push({ ref: item.blockRef, freq: 'all', every: 1 });
}

// 一个棋盘项可被多条链重复引用。按实际删除的对象清理，不能靠可复用的落子序号匹配。
function jobRemovePlacementRefs(t, boss, items) {
    if (!t || !items.length) return;
    const waits = boss ? t.bossWaitAfter : t.waitAfter;
    // 两侧可能存在同格同序号的落点，等待也只删被操作的一侧。
    if (waits) {
        for (const item of items) {
            delete waits[jobPlacementKey(jobItemMode(item), item.id, item.row - 1, item.col - 1, item.seq)];
        }
    }
    const plan = t?.[boss ? 'bossBlockPlan' : 'blockPlan'];
    if (!plan) return;
    const refs = new Set(items.map(item => item.blockRef).filter(Boolean));
    if (!refs.size) return;
    for (const block of plan.blocks) {
        block.actions = block.actions.filter(action => !refs.has(action.ref));
    }
}

// 下列形态字段仅供旧文件和独立加载旧脚本的调用方使用。
// 该槽当前的放置形态：'once'（单次，默认）| 'loop'（循环）| 'end'（收尾）
// ★ 普通关与 boss 关各自独立的形态表（跟当前编辑的 tab 走）
// ★ 2026-12-06 起 **boss 关也允许收尾**（触发条件是「重开满 N 次」，见 §10.27），
//   所以这里不再把 boss 的 end 归一化成 loop。
function jobSlotMode(t, key) {
    const f = jobModesField();
    const m = (t && t[f]) ? t[f][key] : null;
    return JOB_SLOT_MODES.indexOf(m) === -1 ? 'once' : m;
}
// 三个形态是各自独立的摆放；形态决定棋盘标记颜色与所属链
function jobInOnce(t, key) { return jobSlotMode(t, key) === 'once'; }
function jobInLoop(t, key) { return jobSlotMode(t, key) === 'loop'; }
function jobInEnd(t, key)  { return jobSlotMode(t, key) === 'end'; }

// 右键：切换放置形态（普通关 / boss 关都是「单次 → 循环 → 收尾」三态）。
function jobToggleSlotMode(t, key, target) {
    const f = jobModesField();
    if (!t[f]) t[f] = {};
    const cur = jobSlotMode(t, key);
    const i = JOB_SLOT_MODES.indexOf(cur);
    const next = JOB_SLOT_MODES.includes(target) ? target : JOB_SLOT_MODES[(i + 1) % JOB_SLOT_MODES.length];
    t[f][key] = next;
    return next;
}

// 归一化 boss 关槽位形态。
// ★ 2026-12-06：boss 关现在**允许**收尾形态（重开满 N 次后跑收尾链），
//   所以本函数不再改动任何东西 —— 保留它只是为了让 08 的调用点不用改。
function jobNormalizeBossEndModes() {
    return false;
}

function jobModeLabel(m) {
    if (m === 'once') return '单次';
    if (m === 'end') return '收尾';
    return '循环';
}

// 棋盘落点的形态：item.mode（'once' | 'loop' | 'end'）
function jobItemMode(it) {
    const m = it && it.mode;
    return JOB_SLOT_MODES.indexOf(m) !== -1 ? m : 'loop';
}

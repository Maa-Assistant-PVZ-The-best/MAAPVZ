
// ============================================================
// 43. 格内落子队列（右键一个格子 = 「方块」弹窗）
//
// 需求原话（2026-10-31）：
//   「直接右键点击这个多个格子覆盖的落子位置时，显示的是方块格式的样子，
//    （长得和棋盘差不多，角标保留，按照放置顺序排序，不同链不影响，
//     可以拖拽修改这个格子的放置顺序，最左上角就是最先放）
//    右键去除整个格子则是 ctrl+右键」
//
// 做什么：
//   · 右键一个有多个落点或重复引用的格子 → 弹这个窗：把这一格的落子铺成「方块」
//     （品质底图 + 立绘/动作图标 + 角标），**按链条的执行顺序**排列，
//     最左上角 = 最先执行。
//   · 单落点且未被重复引用时，右键仍然直接清空。
//   · **Ctrl+右键 = 直接清空整格**（不再弹窗）。
//   · 拖拽方块 = 改这一格的执行顺序（跨植物 / 跨动作都行）。
//     只重排**这一格里那几个落点所在的步骤位置**，其它步骤的相对顺序一点都不动。
//
// 角标与棋盘共用 jobBlockLocations。同一落点可以在一条或多条链中出现多次，
// 每次引用都是独立的方块。排序只交换本格在这条链占用的步骤，保留每步的执行频率。
// ✕ 只移除当前引用；最后一次引用和未编排项会删除落点。多选、清空按落点删除。
//
// ⚠️ 删落点必须「先钉引用再删」（jobPinSteps）：删掉落点会让同槽 gidx 整体前移，
//    事后按身份找回会删错下一步（§9.2 踩过的坑）。
// ============================================================

let _cqCtx = null;      // { r, c, board } —— 正在编辑的那一格
let _cqDrag = null;     // { which, item, step } —— 正在拖动的那次引用

// 弹窗的上下文还有效吗（换表 / 换棋盘之后棋盘数组换了对象 -> 失效）
function jobCellQueueAlive() {
    if (!_cqCtx) return false;
    if (typeof jobTables === 'undefined' || !jobTables[currentTable]) return false;
    const cur = (typeof jobCurrentBoard === 'function') ? jobCurrentBoard() : null;
    if (cur && _cqCtx.board && cur !== _cqCtx.board) return false;
    return true;
}

// 这一格现在的落子数组（没有返回 []）
function jobCellQueueCell() {
    if (!_cqCtx) return [];
    const b = _cqCtx.board;
    const cell = b && b[_cqCtx.r] && b[_cqCtx.r][_cqCtx.c];
    return Array.isArray(cell) ? cell : [];
}

// 保留真实链号及步号。跳过其他格、空链和通用动作时不能重新从 1 编号。
function jobCellQueueGroups() {
    if (!jobCellQueueAlive()) return [];
    const board = _cqCtx.board;
    const locations = jobBlockLocations(jobTables[currentTable], board, board === boardLate);
    const groups = new Map();
    const unused = { which: '', type: 'unused', label: '未编排', items: [] };
    for (const item of jobCellQueueCell()) {
        const places = locations.get(jobBlockRefOf(item)) || [];
        if (!places.length) unused.items.push({ item, which: '', step: 0 });
        for (const place of places) {
            const { id: which, index, step } = place;
            if (!groups.has(which)) groups.set(which, { which, index, type: place.type, label: jobPlacementLabel(place), items: [] });
            groups.get(which).items.push({ item, which, step, repeated: places.length > 1 });
        }
    }
    const out = Array.from(groups.values()).sort((a, b) => a.index - b.index);
    for (const g of out) g.items.sort((a, b) => a.step - b.step);
    if (unused.items.length) out.push(unused);
    return out;
}

// ============================================================
// 打开 / 关闭 / 渲染
// ============================================================
function jobOpenCellQueue(r, c) {
    const board = (typeof jobCurrentBoard === 'function') ? jobCurrentBoard() : null;
    if (!board || !board[r] || !Array.isArray(board[r][c]) || !board[r][c].length) return false;
    _cqCtx = { r: r, c: c, board: board };
    _cqDrag = null;
    const m = document.getElementById('cellQueueModal');
    if (m) m.classList.add('cq-open');
    jobRenderCellQueue();
    return true;
}

function jobCloseCellQueue() {
    // 换表等操作会直接关闭队列，多选也不能继续引用旧棋盘。
    if (typeof jobCloseCancelPicker === 'function') jobCloseCancelPicker();
    _cqCtx = null;
    _cqDrag = null;
    const m = document.getElementById('cellQueueModal');
    if (m) m.classList.remove('cq-open');
}

// 弹窗刷新（数据变了就重画；一格空了就直接关掉）
function jobRenderCellQueue() {
    const m = document.getElementById('cellQueueModal');
    if (!m) return;
    if (!m.classList.contains('cq-open')) return;
    if (!jobCellQueueAlive()) { jobCloseCellQueue(); return; }
    const cell = jobCellQueueCell();
    const sub = document.getElementById('cqSub');
    const body = document.getElementById('cqBody');
    if (!body) return;
    if (!cell.length) {
        jobCloseCellQueue();
        if (typeof setStatus === 'function') setStatus('这一格已经清空了');
        return;
    }
    body.innerHTML = '';
    const groups = jobCellQueueGroups();
    const total = groups.reduce((a, g) => a + g.items.length, 0);
    if (sub) {
        sub.textContent = '第 (' + (_cqCtx.c + 1) + ', ' + (_cqCtx.r + 1) + ') 格 · 共 ' + total + ' 项'
            + (total > cell.length ? '（' + cell.length + ' 个落点）' : '');
    }
    groups.forEach(function (g) { body.appendChild(_cqBuildGroup(g)); });

    const hint = document.getElementById('cqHint');
    if (hint) {
        const canMove = groups.some(g => g.which && g.items.length > 1);
        hint.textContent = (canMove ? '拖动方块或点 ← / → 调整本格在同一条链中的顺序。' : '')
            + (total > cell.length ? '重复引用时，✕ 只删除这一步。多选删除会移除整个落点。' : '点 ✕ 删除落点。');
    }
}

// 一组（一条链）
function _cqBuildGroup(g) {
    const box = document.createElement('div');
    box.className = 'cq-group';

    const head = document.createElement('div');
    head.className = 'cq-ghead';
    const tag = document.createElement('span');
    tag.className = 'cq-gtag';
    tag.dataset.chainType = g.type;
    tag.textContent = g.label;
    head.appendChild(tag);
    const cnt = document.createElement('span');
    cnt.className = 'cq-gcount';
    cnt.textContent = g.items.length + ' 项';
    head.appendChild(cnt);
    if (g.which && g.items.length > 1) {
        const hint = document.createElement('span');
        hint.className = 'cq-ghint';
        hint.textContent = '← 左上最先';
        head.appendChild(hint);
    }
    box.appendChild(head);

    const grid = document.createElement('div');
    grid.className = 'cq-grid';
    g.items.forEach(function (it, i) {
        grid.appendChild(_cqBuildBlock(g, it, i));
    });
    // 空白处也能接住拖动（放到组尾）
    grid.addEventListener('dragover', function (e) {
        if (!_cqDrag || _cqDrag.which !== g.which) return;
        e.preventDefault();
    });
    grid.addEventListener('drop', function (e) {
        if (!_cqDrag || _cqDrag.which !== g.which) return;
        if (e.__cqHandled) return;
        e.__cqHandled = true;
        e.preventDefault();
        const drag = _cqDrag;
        _cqDrag = null;
        _cqClearOver();
        jobCellQueueMove(drag.which, drag, g.items[g.items.length - 1], true);
    });
    box.appendChild(grid);
    return box;
}

// 一个方块（长得和棋盘上的落子标记同源：品质底图 + 立绘 + 角标）
function _cqBuildBlock(g, entry, idx) {
    const { item: it, step, repeated } = entry;
    const movable = !!g.which && g.items.length > 1;
    const el = document.createElement('div');
    el.className = 'cq-block';
    el.draggable = movable;
    if (!movable) el.style.cursor = 'default';
    const position = g.label + (step ? ' 第 ' + step + ' 步' : '');
    const remove = repeated ? '只删除这一步，保留其他引用' : '删除这个落点';
    el.setAttribute('data-tooltip', _cqItemName(it) + '（' + position + '）\n'
        + (movable ? '拖动换顺序 · ' : '') + '✕ ' + remove);
    el.setAttribute('data-tooltip-delay', '700');

    // 卡面（品质底图）
    const frame = document.createElement('div');
    frame.className = 'cq-frame';
    const rare = jobPlantRare(it.plant);
    if (it.plant && it.plant.img) {
        frame.style.background = 'url(' + jobCardBgPath(rare) + ') center/100% 100% no-repeat';
        const img = document.createElement('img');
        img.className = 'cq-img';
        img.src = it.plant.img;
        img.alt = _cqItemName(it) || '';
        img.draggable = false;
        img.onerror = function () { this.style.display = 'none'; };
        frame.appendChild(img);
    } else {
        // 落子动作（喂豆 / 铲子 / 点击格子 / 未来扩展）—— 图标由注册表给
        const act = (typeof jobBoardActionOfKey === 'function') ? jobBoardActionOfKey(it.id) : null;
        if (act) {
            const img = document.createElement('img');
            img.className = 'cq-img cq-img-act';
            img.src = (typeof jobBoardActionImg === 'function') ? jobBoardActionImg(act) : '';
            img.alt = act.name;
            img.draggable = false;
            img.onerror = function () { this.style.display = 'none'; };
            frame.appendChild(img);
        } else {
            const sp = document.createElement('span');
            sp.className = 'cq-fallback';
            sp.textContent = it.label || it.id || '?';
            frame.appendChild(sp);
        }
    }

    const badge = document.createElement('span');
    badge.className = 'cq-seq';
    badge.dataset.chainType = g.type;
    badge.textContent = step ? g.index + '·' + step : '—';
    frame.appendChild(badge);

    // ✕ 只删这一个
    const x = document.createElement('span');
    x.className = 'cq-x';
    x.textContent = '✕';
    x.title = remove;
    x.addEventListener('click', function (e) {
        e.stopPropagation();
        _cqDeleteEntry(entry);
    });
    frame.appendChild(x);

    el.appendChild(frame);

    const nm = document.createElement('div');
    nm.className = 'cq-name';
    nm.textContent = _cqItemName(it) || '';
    el.appendChild(nm);
    if (!movable) return el;

    // ★ ← / → 移一位（2026-11-02）：**触屏浏览器不支持 HTML5 draggable**，
    //   这是本格内调顺序在手机上唯一的入口。完全复用拖拽的同一个出口
    //   jobCellQueueMove()，所以语义与拖动一致（别的格/别的链一概不动）。
    const nav = document.createElement('div');
    nav.className = 'cq-nav';
    [-1, 1].forEach(function (d) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'cq-nav-btn';
        b.textContent = (d < 0) ? '←' : '→';
        b.title = (d < 0) ? '往前挪一位（先放）' : '往后挪一位（后放）';
        b.addEventListener('click', function (e) {
            e.stopPropagation();
            const target = g.items[idx + d];
            if (!target) {
                if (typeof setStatus === 'function') {
                    setStatus(d < 0 ? '⚠️ 它已经是本格第一个了' : '⚠️ 它已经是本格最后一个了');
                }
                return;
            }
            jobCellQueueMove(g.which, entry, target, d > 0);
        });
        nav.appendChild(b);
    });
    el.appendChild(nav);

    // ---- 拖放 ----
    el.addEventListener('dragstart', function (e) {
        _cqDrag = entry;
        el.classList.add('cq-dragging');
        try {
            e.dataTransfer.effectAllowed = 'move';
            e.dataTransfer.setData('text/plain', 'cqmove');   // Firefox 需要
        } catch (err) { }
    });
    el.addEventListener('dragend', function () {
        el.classList.remove('cq-dragging');
        _cqDrag = null;
        _cqClearOver();
    });
    el.addEventListener('dragover', function (e) {
        if (!_cqDrag) return;
        if (_cqDrag.which !== g.which) return;      // 跨链不许拖（不同链没有可比性）
        if (_cqDrag === entry) return;
        e.preventDefault();
        try { e.dataTransfer.dropEffect = 'move'; } catch (err) { }
        _cqMarkOver(el, _cqDropAfter(e, el));
    });
    el.addEventListener('dragleave', function (e) {
        if (el.contains(e.relatedTarget)) return;
        el.classList.remove('cq-over-before', 'cq-over-after');
    });
    el.addEventListener('drop', function (e) {
        if (!_cqDrag || _cqDrag.which !== g.which) return;
        if (e.__cqHandled) return;
        e.__cqHandled = true;
        e.preventDefault();
        const drag = _cqDrag;
        const after = _cqDropAfter(e, el);
        _cqDrag = null;
        _cqClearOver();
        jobCellQueueMove(drag.which, drag, entry, after);
    });
    return el;
}

function _cqItemName(it) {
    if (!it) return '';
    return it.label || (it.plant && it.plant.name) || it.id || '';
}

function _cqDropAfter(e, el) {
    const r = el.getBoundingClientRect();
    // 方块是横向排的：以中线分左右
    return (e.clientX - r.left) > (r.width / 2);
}

function _cqMarkOver(el, after) {
    _cqClearOver();
    el.classList.add(after ? 'cq-over-after' : 'cq-over-before');
}

function _cqClearOver() {
    document.querySelectorAll('.cq-block.cq-over-before, .cq-block.cq-over-after').forEach(function (b) {
        b.classList.remove('cq-over-before', 'cq-over-after');
    });
}

// ============================================================
// 拖动和手机箭头共用此入口。旧调用可传原落点，重复引用须同时指定链和步号。
function jobCellQueueMove(which, dragItem, targetItem, after) {
    if (!which || !dragItem || !targetItem || dragItem === targetItem) return false;
    const g = jobCellQueueGroups().find(group => group.which === which);
    if (!g) return false;
    const find = value => {
        if (value.item) return g.items.findIndex(e => e.item === value.item && e.which === value.which && e.step === value.step);
        const i = g.items.findIndex(e => e.item === value);
        return g.items.some((e, j) => j !== i && e.item === value) ? -1 : i;
    };
    const from = find(dragItem), target = find(targetItem);
    if (from < 0 || target < 0 || from === target) return false;
    const to = target + (after ? 1 : 0) - (from < target ? 1 : 0);
    if (to === from) return false;

    const t = jobTables[currentTable], board = _cqCtx.board, boss = board === boardLate;
    const plan = jobBlockPlan(t, board, boss);
    const block = plan.blocks.find(b => b.id === which);
    if (!block) return false;
    // 只填回本格的步号，其他格和通用动作不动。引用的频率与间隔随整步移动。
    const order = g.items.map(e => block.actions[e.step - 1]);
    if (order.some((a, i) => a?.ref !== jobBlockRefOf(g.items[i].item))) return false;
    const [moved] = order.splice(from, 1);
    order.splice(to, 0, moved);
    g.items.forEach((e, i) => { block.actions[e.step - 1] = order[i]; });
    jobSetBlockPlan(t, boss, plan, board);
    jobAfterCellQueueChange('🔀 已调整本格「' + g.label + '」的执行顺序（Ctrl+Z 可撤销）');
    return true;
}

// 重复引用只移除当前方块。重新核对位置，旧窗口的按钮不得删除新动作或落点。
function _cqDeleteEntry(entry) {
    const g = jobCellQueueGroups().find(group => group.which === entry.which);
    const current = g?.items.find(e => e.item === entry.item && e.step === entry.step);
    if (!current || current.repeated !== entry.repeated) return;
    if (!current.repeated) return jobCellQueueDelete([entry.item]);

    const t = jobTables[currentTable], board = _cqCtx.board, boss = board === boardLate;
    const plan = jobBlockPlan(t, board, boss);
    const block = plan.blocks.find(b => b.id === entry.which);
    if (block?.actions[entry.step - 1]?.ref !== jobBlockRefOf(entry.item)) return;
    block.actions.splice(entry.step - 1, 1);
    jobSetBlockPlan(t, boss, plan, board);
    jobAfterCellQueueChange('已删除「' + g.label + '」第 ' + entry.step + ' 步，保留其他引用（Ctrl+Z 可撤销）');
}

// ============================================================
// 删落点（单个 ✕ / 清空整格 / 多选删除 都走这里）
//   ★ 先给每条链的步骤钉上「落点对象引用」，再从棋盘删，最后解钉刷 gidx
//     （顺序反了会删错下一步，见文件头）
// ============================================================
function jobCellQueueDeleteItems(items) {
    if (!jobCellQueueAlive() || !items || !items.length) return 0;
    const t = jobTables[currentTable];
    const board = _cqCtx.board;
    if (!t || !board) return 0;
    const cell = jobCellQueueCell();
    const selected = new Set(items);
    items = cell.filter(item => selected.has(item));
    if (!items.length) return 0;

    // ★ 动手前先记一笔（与 placeOp / placePlantOnBoard 里的 saveBoardState() 同款）：
    //   内容没变时 jobUndoRecord 会自动去重，等于零成本；
    //   收尾那条 post 记录万一被打断，用户至少还能 Ctrl+Z 撤回这一步。
    if (typeof jobUndoRecord === 'function') { try { jobUndoRecord(); } catch (e) { } }

    // 这里只维护落点参数所在的旧段，与执行链分组无关。
    const forms = [...new Set(items.map(jobItemMode))];
    const ctxs = forms.map(function (w) {
        const steps = jobResolveSteps(t, w, board);
        const unpin = jobPinSteps(steps, board, w);
        const victims = {};
        items.forEach(function (it) {
            if (jobItemMode(it) !== w) return;
            const places = jobPlacementsOf(board, it.id, w);
            let g = -1;
            for (let k = 0; k < places.length; k++) {
                if (places[k].item === it) { g = k; break; }
            }
            if (g === -1) return;
            for (let i = 0; i < steps.length; i++) {
                const s = steps[i];
                if (s && s.kind === 'plant' && s.key === it.id && s.gidx === g) { victims[i] = true; break; }
            }
        });
        return { w: w, steps: steps, unpin: unpin, victims: victims };
    });

    // 从棋盘上删（按对象身份，不按 gidx）
    for (let i = cell.length - 1; i >= 0; i--) {
        if (selected.has(cell[i])) cell.splice(i, 1);
    }
    jobRemovePlacementRefs(t, board === boardLate, items);

    // 解钉 + 剔除被删的步 + 存回
    ctxs.forEach(function (o) {
        const alive = o.unpin();
        const rest = o.steps.filter(function (s, i) { return alive[i] && !o.victims[i]; });
        jobStoreSteps(t, o.w, board, rest);
    });
    return items.length;
}

function jobCellQueueDelete(items) {
    if (!items || !items.length) return;
    const n = jobCellQueueDeleteItems(items);
    if (!n) return;
    const left = jobCellQueueCell().length;
    jobAfterCellQueueChange('🗑 已删掉 ' + n + ' 个落点'
        + (left ? '（本格还剩 ' + left + ' 个）' : '（这一格空了）') + '，Ctrl+Z 可撤销');
}

// Ctrl+右键 / 「清空整格」按钮
//   ★ 也支持从棋盘直接调（那时弹窗没开）：临时借一下上下文，做完**原样还回去**，
//     否则会把正在编辑的那一格上下文搞乱。
function jobCellQueueClear(r, c) {
    const board = (typeof jobCurrentBoard === 'function') ? jobCurrentBoard() : null;
    if (!board || !board[r] || !Array.isArray(board[r][c])) return 0;
    const keep = _cqCtx;
    _cqCtx = { r: r, c: c, board: board };
    const items = jobCellQueueCell().slice();
    const n = jobCellQueueDeleteItems(items);
    _cqCtx = keep;                       // 还原上下文（弹窗开着时它要靠这个重画）
    if (n) jobAfterCellQueueChange('🗑️ 已清空第 (' + (c + 1) + ', ' + (r + 1) + ') 格的 '
        + n + ' 个落子（Ctrl+Z 可撤销）');
    return n;
}

// 改完统一收尾：**先渲染、最后存**（顺序不能反！）+ 状态提示
//
// ⚠️ 为什么 jobSaveLocal() 必须放最后（2026-10-31 用户实锤「Ctrl+右键清空不能
//    Ctrl+Z 撤回」）：
//    渲染不是只读的 ——
//      · jobRenderCurrentBoard → renderBoard → jobEnsureSeq/jobEnsureOrd
//        会给落点补 seq / ord；
//      · jobRenderSeqChains / jobBuildGlobalSeq → jobGetChainOrder 会把
//        「覆盖率修复」补出来的段**写回** t[field]（见 23-jobset-end.js 末尾）。
//    撤销快照（04-cards.js 的 jobUndoSnapshot）是用「棋盘 + 整表」算 sig 的，
//    所以「先存快照 → 再渲染」等于记了一个**渲染前**的旧状态；等用户按 Ctrl+Z，
//    undoBoard 开头那次 jobUndoRecord() 发现 sig 变了，又压一条新的 ——
//    于是第一下 Ctrl+Z 只是回到"看起来一模一样"的旧状态（白按一下）。
//    全仓其它改动点（落子 / 拖链 / 删除）都是 render… → jobSaveLocal() 收尾，
//    这里必须一致。
function jobAfterCellQueueChange(msg) {
    const t = jobTables[currentTable];
    // ① 表里那份棋盘拷贝先同步（updatePreview / 导出读的是它）
    if (t) { try { jobSaveCurrentBoard(); } catch (e) { } }
    // ② 渲染（★ 会改数据的都在这里：补 seq/ord、链条覆盖率段写回）
    try { jobRenderSeqChains(); } catch (e) { }
    try { jobRenderCurrentBoard(); } catch (e) { }
    try { if (typeof updatePreview === 'function') updatePreview(); } catch (e) { }
    try { jobRenderCellQueue(); } catch (e) { }
    // ③ ★ 撤销记录点必须最后：数据已经定型，快照才等于用户看到的状态
    if (t) { try { jobSaveLocal(); } catch (e) { } }
    if (msg && typeof setStatus === 'function') setStatus(msg);
}

// ============================================================
// 「☑ 多选删除」= 复用原有的多选窗（27 的 jobPickItemsToCancel）
// ============================================================
function jobCellQueueMultiDelete() {
    if (!jobCellQueueAlive()) return;
    if (typeof jobPickItemsToCancel !== 'function') return;
    const items = jobCellQueueCell().slice();
    if (!items.length) return;
    jobPickItemsToCancel(_cqCtx.r, _cqCtx.c, items, function (chosen) {
        if (!chosen || !chosen.length) return;
        jobCellQueueDelete(chosen);
    });
}

// ============================================================
// 绑定（29 的 jobInit 里调；DOM 不在就沉默跳过）
// ============================================================
function jobBindCellQueue() {
    const m = document.getElementById('cellQueueModal');
    if (!m) return;
    // 长按棋盘会在抬手前打开队列。阻止浏览器在原坐标再补一次点击，
    // 否则会误点新出现的遮罩或删除按钮。队列内开始的触摸不经过棋盘。
    for (const id of ['gridEarly', 'gridLate']) {
        document.getElementById(id)?.addEventListener('touchend', e => {
            if (e.cancelable && m.classList.contains('cq-open')) e.preventDefault();
        }, { passive: false });
    }
    m.addEventListener('click', function (e) { if (e.target === m) jobCloseCellQueue(); });
    const close = document.getElementById('cqClose');
    if (close) close.addEventListener('click', jobCloseCellQueue);
    const multi = document.getElementById('cqMulti');
    if (multi) multi.addEventListener('click', jobCellQueueMultiDelete);
    const clr = document.getElementById('cqClear');
    if (clr) clr.addEventListener('click', function () {
        if (!jobCellQueueAlive()) { jobCloseCellQueue(); return; }
        jobCellQueueClear(_cqCtx.r, _cqCtx.c);
    });
    document.addEventListener('keydown', function (e) {
        if (e.key !== 'Escape' || !m.classList.contains('cq-open')) return;
        e.preventDefault();
        const picker = document.getElementById('cellCancelPicker');
        if (picker && picker.classList.contains('cc-open')) jobCloseCancelPicker();
        else jobCloseCellQueue();
    });
}


// ============================================================
// 布局配置弹窗（34）—— 1-149 关的图层覆盖编辑
//
//   · 表列表 = 图层栈：上面的表优先盖住下面的表（先盖先赢）。
//   · 每张表的覆盖 = (区间 ∪ 相位 ∪ 散点) \ 排除，物化成 levels
//     （见 20-jobset-core.js 的 jobNormalizeCover）。
//   · 宫格点一下 = 当前表加这关；再点 = 去掉（从 picks 移除）。
//   · 5 的倍数 = BOSS 关：覆盖它 = 用这张表的 boss 配置；普通关照常。
//   · 某关没有任何表覆盖 = 不合法（保存时拦截，这里实时红字提示）。
// ============================================================

function jobLayoutModal() { return document.getElementById('layoutModal'); }

function jobLayoutMobile() {
    return document.body && document.body.classList && document.body.classList.contains('m-app');
}

function jobLayoutTouchLabels(active) {
    const labels = { lzFormulaBtn: '按公式', lzAddTable: '＋ 新表', lzClearCur: '清空本表', lzFillRest: '补齐空关' };
    for (const id of Object.keys(labels)) {
        const button = document.getElementById(id);
        if (!button) continue;
        if (active && !button.dataset.fullLabel) button.dataset.fullLabel = button.textContent;
        if (button.dataset.fullLabel) button.textContent = active ? labels[id] : button.dataset.fullLabel;
    }
}

// ---------------- Ctrl+Z 撤回 ----------------
//   普通操作只存布局字段，增删或调层才需要整表快照（含重开换表的引用）。
//   只在弹窗打开期间累积，开弹窗时清空；上限 50 步。
let _lzUndo = [];

function jobLayoutSnap(orderChanged) {
    try {
        const tables = orderChanged ? jobTables : jobTables.map(jobTableIdentity);
        _lzUndo.push({
            cur: currentTable,
            orderChanged: !!orderChanged,
            tables: JSON.parse(JSON.stringify(tables))
        });
        if (_lzUndo.length > 50) _lzUndo.shift();
    } catch (e) { /* 快照失败就不撤，别打断操作 */ }
}

function jobLayoutUndo() {
    const s = _lzUndo.pop();
    if (!s) { setStatus('↩ 没有可撤回的布局操作'); return; }
    if (s.orderChanged) {
        jobTables = s.tables;
    } else {
        jobTables.forEach(function (t, i) {
            JOB_UNDO_TABLE_IDENTITY.forEach(function (k) { delete t[k]; });
            Object.assign(t, s.tables[i]);
        });
    }
    jobTables.forEach(function (t) { jobNormalizeCover(t); });
    jobLayoutReload(Math.min(s.cur, jobTables.length - 1), s.orderChanged);
    setStatus('↩ 已撤回（还剩 ' + _lzUndo.length + ' 步可撤）');
}

function jobOpenLayout() {
    const m = jobLayoutModal();
    if (!m) return;
    _lzUndo = [];                // 撤回栈只在本次弹窗会话内有效
    _lzLastClick = 0;
    if (jobLayoutMobile()) {
        jobLayoutTouchLabels(true);
        const undo = document.createElement('button');
        undo.type = 'button';
        undo.className = 'lz-multi';
        undo.id = 'lzTouchUndo';
        undo.textContent = '撤销';
        undo.addEventListener('click', jobLayoutUndo);
        if (!document.getElementById(undo.id)) m.querySelector('.lz-multi-row').appendChild(undo);
    }
    // ★ 旧档可能带叠加声称（早期图层版存的）：开弹窗时做一次全局去重，
    //   上面的表赢，下面的表把撞关让出来。
    jobTables.forEach(function (t) { jobNormalizeCover(t); });
    // 重开才会用到的表可以保留原有布局，不能从按关卡上场的表里扣掉这些关。
    const higher = new Set();
    for (const i of jobLevelTableIndices()) {
        const t2 = jobTables[i];
        const before = t2.cover.picks.length;
        t2.cover.picks = t2.cover.picks.filter(function (v) { return !higher.has(v); });
        if (t2.cover.picks.length !== before) jobNormalizeCover(t2);
        t2.levels.forEach(function (lv) { higher.add(lv); });
    }
    jobRenderLayout();
    m.classList.add('lz-open');
    if (jobLayoutMobile()) {
        const row = m.querySelector('.lz-row-active');
        if (row) row.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    }
}
function jobCloseLayout() {
    const m = jobLayoutModal();
    const undo = document.getElementById('lzTouchUndo');
    if (undo) {
        jobLayoutTouchLabels(false);
        undo.remove();
    }
    if (m) m.classList.remove('lz-open');
    jobCloseColorPicker();
    jobRenderTabs();            // 主界面的「当前表」标签跟着刷新
}

// ---------------- 列表（左栏：图层栈） ----------------

function jobRenderLayoutList() {
    const box = document.getElementById('lzList');
    if (!box) return;
    box.innerHTML = '';
    jobTables.forEach(function (t, i) {
        jobNormalizeCover(t);
        const row = document.createElement('div');
        row.className = 'lz-row' + (i === currentTable ? ' lz-row-active' : '');

        const name = document.createElement('span');
        name.className = 'lz-row-name';
        // 色块 + 植物头像 双标识：都点开同一个「样式弹层」（头像 + 颜色一起改）
        const chip = document.createElement('span');
        chip.className = 'lz-chip lz-chip-click';
        chip.style.background = jobTableColor(i);
        chip.title = '点击更换头像 / 颜色';
        chip.addEventListener('click', function (e) {
            e.stopPropagation();
            jobOpenStylePicker(i, chip);
        });
        name.appendChild(chip);
        const icon = jobTableIcon(i);
        if (icon) {
            const av = document.createElement('img');
            av.className = 'lz-avatar';
            av.src = icon.img;
            av.alt = icon.zh;
            av.title = icon.zh + '（点击更换头像 / 颜色）';
            av.addEventListener('error', function () { av.remove(); });  // 图没了就摘掉
            av.addEventListener('click', function (e) {
                e.stopPropagation();
                jobOpenStylePicker(i, av);
            });
            name.appendChild(av);
        }
        name.appendChild(document.createTextNode(
            (i === currentTable ? '🖌 ' : '') + jobTableName(i)));
        name.title = '点击拿起这支笔（主界面跟着切过去）；双击改名';
        row.appendChild(name);

        const sub = document.createElement('span');
        sub.className = 'lz-row-sub';
        sub.textContent = jobCoverText(t);
        row.appendChild(sub);

        const ops = document.createElement('span');
        ops.className = 'lz-row-ops';
        const mk = function (txt, title, fn, danger) {
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'lz-op' + (danger ? ' lz-op-danger' : '');
            b.textContent = txt;
            b.title = title;
            b.addEventListener('click', function (e) { e.stopPropagation(); fn(); });
            ops.appendChild(b);
        };
        mk('↑', '上移一层（更优先）', function () { jobLayoutMove(i, -1); });
        mk('↓', '下移一层（更靠后）', function () { jobLayoutMove(i, 1); });
        mk('✏️', '重命名', function () { jobLayoutRenameInline(i, row); });
        mk('✕', '删除这张表（Ctrl+Z 可撤回）', function () {
            // 在触发删除动画之前提示，避免对仍在使用的表播放删除效果。
            if (jobLayoutCanDelete(i)) jobLayoutDel(i);
        }, true);
        row.appendChild(ops);

        row.addEventListener('click', function () {
            if (i === currentTable) return;
            jobLoadTable(i);                 // 切表（含保存当前棋盘）
            jobSaveLocal();
            jobRenderLayout();
        });
        row.addEventListener('dblclick', function () { jobLayoutRenameInline(i, row); });
        box.appendChild(row);
    });
}

function jobLayoutReload(idx, orderChanged) {
    const sameIndex = idx === currentTable;
    // 仅撤销布局字段时先保存活棋盘，不能读回 300ms 防抖之前的旧落点。
    // 增删或调层时表序已变，快照里的棋盘才是准的。
    jobLoadTable(idx, orderChanged);
    // 换表会自动重置棋盘撤销栈。即使当前表没动，旧快照也可能引用已失效的表号。
    // 表序变化由布局自己的 Ctrl+Z 整体撤销。
    if (sameIndex && orderChanged) jobUndoReset();
    jobRenderLayout();
    jobSaveLocal();
}

// 换表目标用 1 起的序号存储。按移动/删除前的对象位置找回目标，避免改指同号的另一张表。
function jobLayoutReindex(before) {
    const numbers = new Map(jobTables.map(function (t, i) { return [t, i + 1]; }));
    const selected = before[currentTable];
    jobTables.forEach(function (t) {
        const old = jobNormOnRestart(t.onRestart);
        const target = before[old.to - 1];
        if (!target) return;   // 未设置或本来就悬空，留给保存校验
        const to = numbers.get(target) || 0;
        if (old.to === to) return;
        t.onRestart = { count: old.count, to: to };
    });
    const next = numbers.has(selected) ? numbers.get(selected) - 1 : Math.min(currentTable, jobTables.length - 1);
    jobLayoutReload(next, true);
}

// 上移/下移一层（图层对调，覆盖关系随表走）
function jobLayoutMove(i, dir) {
    const j = i + dir;
    if (!jobTables[i] || !jobTables[j] || i === j) return;
    jobSaveCurrentBoard();
    jobLayoutSnap(true);
    const before = jobTables.slice();
    jobTables[i] = before[j];
    jobTables[j] = before[i];
    jobLayoutReindex(before);
}

function jobLayoutCanDelete(i) {
    if (!jobTables[i]) return false;
    const refs = jobTablesReferencing(i + 1).filter(function (no) { return no !== i + 1; });
    let msg = '';
    if (jobTables.length <= 1) msg = '⚠ 至少保留一张表';
    else if (refs.length) msg = '⚠ 请先修改表' + refs.join('、表') + '的「重开换表」目标，再删除表' + (i + 1);
    if (!msg) return true;
    const warn = document.getElementById('lzWarn');
    if (warn) {
        warn.textContent = msg;
        if (jobLayoutMobile()) warn.classList.add('lz-blocked');
    }
    setStatus(msg);
    return false;
}

function jobLayoutDel(i) {
    if (!jobLayoutCanDelete(i)) return;
    // 不弹确认：删错了 Ctrl+Z 一步撤回
    jobSaveCurrentBoard();
    jobLayoutSnap(true);
    const before = jobTables.slice();
    const nm = jobTableName(i);
    jobTables.splice(i, 1);
    jobLayoutReindex(before);
    if (typeof jobOuterRefreshBadge === 'function') jobOuterRefreshBadge();
    setStatus('🗑 已删除 ' + nm + '（Ctrl+Z 可撤回）');
}

function jobLayoutAdd() {
    jobSaveCurrentBoard();
    jobLayoutSnap(true);
    jobNewTable();                        // 已切到新表，按表序变化重建棋盘撤销基线
    jobLayoutReload(currentTable, true);
    // ★ 创建即命名：直接给新表弹出行内改名框（留空提交 = 默认「表N」）
    const rows = document.querySelectorAll('#lzList .lz-row');
    const row = rows[rows.length - 1];
    if (row) jobLayoutRenameInline(jobTables.length - 1, row);
    setStatus('✅ 已新建一张表（输入名字或留空用默认「表' + jobTables.length + '」），然后在右侧圈关');
}

// ---------------- 独占覆盖：当前表盖到的关，直接从其它表抢过来 ----------------
//   用户语义：「选中这个表，盖到谁就覆盖谁」—— 不允许两张表声称同一关，
//   所以当前表每次变更后，把它的 levels 从其它所有表的 picks 里抠掉。
function jobLayoutSteal() {
    const cur = jobTables[currentTable];
    const candidates = jobLevelTableIndices();
    if (!cur || !candidates.includes(currentTable)) return;
    jobNormalizeCover(cur);
    if (!cur.levels.length) return;
    const mine = {};
    cur.levels.forEach(function (lv) { mine[lv] = 1; });
    candidates.forEach(function (i) {
        if (i === currentTable) return;
        const t2 = jobTables[i];
        const before = t2.cover.picks.length;
        t2.cover.picks = t2.cover.picks.filter(function (v) { return !mine[v]; });
        if (t2.cover.picks.length !== before) jobNormalizeCover(t2);
    });
}

// ---------------- 多选模式（开启后拖动 = 拖两端选中整段） ----------------

let _lzMulti = false;
let _lzErase = false;    // 橡皮擦模式：涂到谁就把谁（归属表）的那关擦掉
let _lzSpan = null;      // 拖动多选状态 {a: 起笔关, b: 当前关}，null=没在拖；松手整段反选

function jobRenderLayoutMulti() {
    const b = document.getElementById('lzMulti');
    if (!b) return;
    b.classList.toggle('lz-multi-on', _lzMulti);
    const grid = document.getElementById('lzGrid');
    if (grid) grid.classList.toggle('lz-span-mode', _lzMulti);
    if (jobLayoutMobile()) {
        b.textContent = '连选';
        b.setAttribute('aria-pressed', String(_lzMulti));
        return;
    }
    b.textContent = _lzMulti
        ? (_lzErase ? '🔢 多选模式：开（拖动 = 整段擦除）' : '🔢 多选模式：开（拖动 = 整段反选）')
        : '🔢 多选模式：关';
}

function jobRenderLayoutErase() {
    const b = document.getElementById('lzErase');
    if (!b) return;
    b.classList.toggle('lz-erase-on', _lzErase);
    b.textContent = _lzErase ? '🧽 橡皮擦：开（涂到谁擦谁）' : '🧽 橡皮擦：关';
    if (jobLayoutMobile()) {
        b.textContent = '擦除';
        b.setAttribute('aria-pressed', String(_lzErase));
    }
    const g = document.getElementById('lzGrid');
    if (g) g.classList.toggle('lz-erase-mode', _lzErase);
}

// 擦掉第 n 关的覆盖（从归属表的 picks 里抠；没人覆盖就无事发生）
function jobLayoutEraseCell(n) {
    const owner = jobLevelOwner(n);
    if (owner === -1) return;
    const t2 = jobTables[owner];
    t2.cover.picks = t2.cover.picks.filter(function (v) { return v !== n; });
    jobNormalizeCover(t2);
}

// 拖动多选的即时高亮：[a,b] 整段打预览框（松手后统一重绘成正式色）
function jobLayoutSpanTick(n) {
    if (!_lzSpan) return;
    _lzSpan.b = n;
    const box = document.getElementById('lzGrid');
    if (!box) return;
    const lo = Math.min(_lzSpan.a, _lzSpan.b), hi = Math.max(_lzSpan.a, _lzSpan.b);
    const cells = box.children;
    for (let i = 0; i < cells.length; i++) {
        const lv = i + 1;
        cells[i].classList.remove('lz-span');
        if (lv >= lo && lv <= hi) cells[i].classList.add('lz-span');
    }
}

// 松手：把拖出的整段处理掉（橡皮擦开着 = 整段擦除，否则 = 整段反选）
function jobLayoutSpanEnd() {
    if (!_lzSpan) return;
    const s = _lzSpan;
    _lzSpan = null;
    jobLayoutSnap();
    const lo = Math.min(s.a, s.b || s.a), hi = Math.max(s.a, s.b || s.a);
    for (let i = lo; i <= hi; i++) {
        if (_lzErase) jobLayoutEraseCell(i);
        else jobLayoutInvertCell(i);
    }
    _lzLastClick = hi;
    jobLayoutChanged();
}

// ---------------- 指定覆盖（公式选关） ----------------
//   规则：关卡 L 被选中 ⟺ 存在正整数 x（1,2,3…）使 f(x)=L。
//   例：5x=BOSS关，5x-1=BOSS前一关，5x+1=BOSS后一关，2x=偶数关，x^2=平方关，x=全部。

// 安全的表达式解析（递归下降；支持 + - * / ^ ( ) x、数字、隐式乘法如 5x / 2(x+1)）
function jobParseFx(src) {
    const s = String(src || '').replace(/\s+/g, '');
    if (!s) return null;
    let pos = 0;
    function peek() { return s[pos]; }
    function eat(ch) { if (s[pos] === ch) { pos++; return true; } return false; }
    // 判断当前位置是否能开始一个 primary（用于隐式乘法）
    function startsPrimary() {
        const c = s[pos];
        return c === 'x' || c === '(' || (c >= '0' && c <= '9') || c === '.';
    }
    function parseExpr() {          // expr := term (('+'|'-') term)*
        let v = parseTerm();
        if (v === null) return null;
        while (peek() === '+' || peek() === '-') {
            const op = s[pos++];
            const r = parseTerm();
            if (r === null) return null;
            v = (op === '+') ? v + r : v - r;
        }
        return v;
    }
    function parseTerm() {          // term := factor (( '*'|'/'|隐式 ) factor)*
        let v = parseFactor();
        if (v === null) return null;
        for (;;) {
            if (eat('*')) { const r = parseFactor(); if (r === null) return null; v *= r; }
            else if (eat('/')) { const r = parseFactor(); if (r === null || r === 0) return null; v /= r; }
            else if (startsPrimary()) { const r = parseFactor(); if (r === null) return null; v *= r; }  // 5x
            else break;
        }
        return v;
    }
    function parseFactor() {        // factor := primary ('^' factor)?   （右结合）
        const base = parsePrimary();
        if (base === null) return null;
        if (eat('^')) {
            const ex = parseFactor();
            if (ex === null) return null;
            return Math.pow(base, ex);
        }
        return base;
    }
    function parsePrimary() {       // primary := 数 | x | '(' expr ')' | '-' primary | '+' primary
        if (eat('-')) { const v = parsePrimary(); return v === null ? null : -v; }
        if (eat('+')) return parsePrimary();
        if (eat('x')) return _fx;
        if (eat('(')) {
            const v = parseExpr();
            if (v === null || !eat(')')) return null;
            return v;
        }
        let m = /^(\d+\.?\d*|\.\d+)/.exec(s.slice(pos));
        if (!m) return null;
        pos += m[0].length;
        return parseFloat(m[0]);
    }
    let _fx = 0;
    const f = function (x) { _fx = x; pos = 0; const v = parseExpr(); return (pos === s.length) ? v : null; };
    // 试算一次确认能跑通
    const t0 = f(1);
    return (t0 === null || typeof t0 !== 'number' || !isFinite(t0)) ? null : f;
}

// 公式 -> 1..149 中被覆盖的关卡列表；解析失败返回 null
function jobFxLevels(expr) {
    const f = jobParseFx(expr);
    if (!f) return null;
    const out = [];
    for (let x = 1; x <= JOB_MAX_LV; x++) {
        const v = f(x);
        if (v === null || !isFinite(v)) continue;
        if (Math.abs(v - Math.round(v)) > 1e-9) continue;   // 非整数不算关
        const L = Math.round(v);
        if (L >= 1 && L <= JOB_MAX_LV && out.indexOf(L) === -1) out.push(L);
    }
    return out.sort(function (a, b) { return a - b; });
}

// 应用公式：把命中的关加入当前表（抢夺语义照旧走 jobLayoutChanged）
function jobLayoutApplyFx(expr, fromLabel) {
    if (!jobLevelTableIndices().includes(currentTable)) return;
    const lv = jobFxLevels(expr);
    if (lv === null) { setStatus('⚠ 表达式看不懂：' + expr); return; }
    if (!lv.length) { setStatus('⚠ 「' + expr + '」在 1-149 里没有命中任何关'); return; }
    jobLayoutSnap();
    const t = jobTables[currentTable];
    lv.forEach(function (n) { if (t.cover.picks.indexOf(n) === -1) t.cover.picks.push(n); });
    jobLayoutChanged();
    setStatus('🎯 ' + (fromLabel || expr) + ' → ' + jobTableName(currentTable) + ' 覆盖 ' + lv.length + ' 关（Ctrl+Z 可撤回）');
}

function jobRenderFxPreview() {
    const inp = document.getElementById('lzFxInput');
    const pv = document.getElementById('lzFxPreview');
    if (!inp || !pv) return;
    const expr = inp.value.trim();
    if (!expr) { pv.textContent = '输入表达式，例如 5x+1'; pv.className = 'lz-fx-preview'; return; }
    const lv = jobFxLevels(expr);
    if (lv === null) { pv.textContent = '✗ 表达式看不懂'; pv.className = 'lz-fx-preview lz-fx-bad'; return; }
    if (!lv.length) { pv.textContent = '✗ 没有命中任何关'; pv.className = 'lz-fx-preview lz-fx-bad'; return; }
    const head = lv.slice(0, 20).join(', ');
    pv.textContent = '✓ 命中 ' + lv.length + ' 关：' + head + (lv.length > 20 ? ' …' : '');
    pv.className = 'lz-fx-preview lz-fx-ok';
}

// 公式弹窗三级视图切换：choices（选模式）/ baby / pro
function jobFxShow(view) {
    const map = { choices: 'lzFxChoices', baby: 'lzFxBaby', pro: 'lzFxPro' };
    Object.keys(map).forEach(function (k) {
        const el = document.getElementById(map[k]);
        if (el) el.style.display = (k === view) ? '' : 'none';
    });
    if (view === 'pro') {
        const inp = document.getElementById('lzFxInput');
        if (inp) { jobRenderFxPreview(); inp.focus(); }
    }
}

function jobOpenFormula() {
    const m = document.getElementById('lzFormulaModal');
    if (!m) return;
    jobFxShow('choices');
    m.classList.add('lz-open');
}
function jobCloseFormula() {
    const m = document.getElementById('lzFormulaModal');
    if (m) m.classList.remove('lz-open');
}

// Esc 和安卓系统返回共用一次退一层的规则。
function jobLayoutBack() {
    if (_lzStylePop) return jobCloseColorPicker();
    const fx = document.getElementById('lzFormulaModal');
    if (fx && fx.classList.contains('lz-open')) {
        const ch = document.getElementById('lzFxChoices');
        if (ch && ch.style.display === 'none') return jobFxShow('choices');
        return jobCloseFormula();
    }
    jobCloseLayout();
}

function jobBindFormula() {
    const open = document.getElementById('lzFormulaBtn');
    if (open) open.addEventListener('click', jobOpenFormula);
    const m = document.getElementById('lzFormulaModal');
    if (!m) return;
    const done = document.getElementById('lzFxClose');
    if (done) done.addEventListener('click', jobCloseFormula);
    m.addEventListener('click', function (e) { if (e.target === m) jobCloseFormula(); });
    // 一级：选模式；二级：返回
    const pickBaby = document.getElementById('lzFxPickBaby');
    if (pickBaby) pickBaby.addEventListener('click', function () { jobFxShow('baby'); });
    const pickPro = document.getElementById('lzFxPickPro');
    if (pickPro) pickPro.addEventListener('click', function () { jobFxShow('pro'); });
    m.querySelectorAll('[data-fxback]').forEach(function (b) {
        b.addEventListener('click', function () { jobFxShow('choices'); });
    });
    // 宝宝模式三个快捷项
    const baby = [
        ['lzFxBoss', '5x', '覆盖 BOSS 关'],
        ['lzFxBossPre', '5x-1', '覆盖 BOSS 前一关'],
        ['lzFxBossPost', '5x+1', '覆盖 BOSS 后一关']
    ];
    baby.forEach(function (cfg) {
        const b = document.getElementById(cfg[0]);
        if (!b) return;
        b.addEventListener('click', function () {
            const inp = document.getElementById('lzFxInput');
            if (inp) { inp.value = cfg[1]; jobRenderFxPreview(); }
            jobLayoutApplyFx(cfg[1], cfg[2]);
        });
    });
    // 大佬模式：输入预览 + 应用
    const inp = document.getElementById('lzFxInput');
    if (inp) {
        inp.addEventListener('input', jobRenderFxPreview);
        inp.addEventListener('keydown', function (e) {
            e.stopPropagation();
            if (e.key === 'Enter') jobLayoutApplyFx(inp.value.trim());
            if (e.key === 'Escape') jobCloseFormula();
        });
    }
    const apply = document.getElementById('lzFxApply');
    if (apply) apply.addEventListener('click', function () {
        const v = document.getElementById('lzFxInput');
        if (v) jobLayoutApplyFx(v.value.trim());
    });
}

// ---------------- 宫格（画笔模式：点表=拿笔，按住拖动=涂色/擦除） ----------------



// 每表一个固定色（colorIdx 随表走：删表不复位、调层不变色、新建复用最小空位；
//   t.color = 用户用调色盘自选的 hex，优先级高于 colorIdx）
const LZ_PALETTE = ['#2d7aff', '#16a34a', '#ea580c', '#9333ea', '#0891b2',
                    '#dc2626', '#ca8a04', '#db2777', '#4f46e5', '#65a30d'];
function jobEffColorIdx(i) {
    const t = jobTables[i];
    return (t && Number.isInteger(t.colorIdx)) ? t.colorIdx : i;
}
function jobEffColor(i) {
    const t = jobTables[i] || {};
    if (typeof t.color === 'string' && /^#[0-9a-fA-F]{6}$/.test(t.color)) {
        return t.color.toLowerCase();
    }
    return LZ_PALETTE[jobEffColorIdx(i) % LZ_PALETTE.length];
}
function jobTableColor(i) { return jobEffColor(i); }
// ★ 颜色严格查重：返回占用该有效色的其它表下标，没有 = -1
function jobColorOwner(hex, exceptIdx) {
    hex = String(hex || '').toLowerCase();
    let owner = -1;
    jobTables.forEach(function (x, xi) {
        if (xi !== exceptIdx && owner === -1 && jobEffColor(xi) === hex) owner = xi;
    });
    return owner;
}

// ---------------- 表格样式弹层（头像 + 色块一体） ----------------
let _lzStylePop = null;
function jobCloseColorPicker() {
    if (_lzStylePop) { _lzStylePop.remove(); _lzStylePop = null; }
}

// ★ 表格头像：默认 = 槽1 植物；用户可指定任意植物（t.iconPlant）；
//   t.iconMode='color' = 不要头像（只剩色块）。返回 {zh, img} 或 null。
function jobTableIcon(i) {
    const t = jobTables[i] || {};
    if (t.iconMode === 'color') return null;
    let zh = (typeof t.iconPlant === 'string' && t.iconPlant) ? t.iconPlant : '';
    if (!zh && t.slots && t.slots[1]) zh = String(t.slots[1]);
    if (!zh) return null;
    const p = (plantCache || []).find(function (x) { return x && x.name === zh; });
    if (!p || !p.img) return null;
    return { zh: zh, img: p.img };
}

// 统一样式弹层：上 = 头像（跟随槽1 / 不要头像 / 植物网格），下 = 色块（预设 + 调色盘）
function jobOpenStylePicker(i, anchor) {
    const t = jobTables[i];
    if (!t) return;
    if (_lzStylePop && _lzStylePop._for === i) { jobCloseColorPicker(); return; }  // 再点收起
    jobCloseColorPicker();
    const pop = document.createElement('div');
    pop.className = 'lz-plant-pop';
    pop._for = i;
    const rerender = function () { jobSaveLocal(); jobRenderLayout(); };
    const curColor = jobEffColor(i);

    // ---- 头像区 ----
    const bar = document.createElement('div');
    bar.className = 'lz-plant-bar';
    const mkBar = function (txt, title, fn) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'lz-plant-barbtn';
        b.textContent = txt;
        b.title = title;
        b.addEventListener('click', function (e) { e.stopPropagation(); fn(); });
        bar.appendChild(b);
    };
    mkBar('🌱 跟随槽1', '头像跟着槽位 1 的植物走（默认）', function () {
        jobLayoutSnap();
        t.iconPlant = '';
        t.iconMode = 'auto';
        rerender(); jobCloseColorPicker();
        setStatus('🌱 ' + jobTableName(i) + ' 头像恢复为跟随槽1（Ctrl+Z 可撤回）');
    });
    mkBar('🚫 不要头像', '不显示植物头像，只留色块', function () {
        jobLayoutSnap();
        t.iconMode = 'color';
        rerender(); jobCloseColorPicker();
        setStatus('🚫 ' + jobTableName(i) + ' 已隐藏头像（Ctrl+Z 可撤回）');
    });
    pop.appendChild(bar);

    const search = document.createElement('input');
    search.type = 'text';
    search.className = 'lz-plant-search';
    search.placeholder = '搜索植物头像…';
    pop.appendChild(search);

    const grid = document.createElement('div');
    grid.className = 'lz-plant-grid';
    pop.appendChild(grid);

    const renderGrid = function (kw) {
        grid.innerHTML = '';
        (plantCache || []).forEach(function (p) {
            if (!p || !p.img) return;
            if (kw && String(p.name || '').indexOf(kw) === -1) return;
            const cell = document.createElement('button');
            cell.type = 'button';
            cell.className = 'lz-plant-cell'
                + ((t.iconMode !== 'color' && t.iconPlant === p.name) ? ' lz-plant-cur' : '');
            cell.title = p.name;
            const im = document.createElement('img');
            im.src = p.img;
            im.alt = p.name;
            cell.appendChild(im);
            cell.addEventListener('click', function (e) {
                e.stopPropagation();
                jobLayoutSnap();
                t.iconPlant = p.name;
                t.iconMode = 'plant';
                rerender(); jobCloseColorPicker();
                setStatus('🌱 ' + jobTableName(i) + ' 头像换成「' + p.name + '」（Ctrl+Z 可撤回）');
            });
            grid.appendChild(cell);
        });
    };
    renderGrid('');
    search.addEventListener('input', function () { renderGrid(search.value.trim()); });
    search.addEventListener('click', function (e) { e.stopPropagation(); });

    // ---- 色块区：预设快选（被占用 = 禁用）+ 内置调色盘（自由取色，严格查重）----
    const cHead = document.createElement('div');
    cHead.className = 'lz-color-head';
    cHead.textContent = '色块（颜色全表唯一，被占用的选不了）';
    pop.appendChild(cHead);

    const cGrid = document.createElement('div');
    cGrid.className = 'lz-color-row';
    LZ_PALETTE.forEach(function (c) {
        const owner = jobColorOwner(c, i);
        const sw = document.createElement('button');
        sw.type = 'button';
        sw.className = 'lz-color-sw'
            + (c === curColor ? ' lz-color-cur' : '')
            + (owner !== -1 ? ' lz-color-taken' : '');
        sw.style.background = c;
        sw.title = c === curColor ? '当前颜色'
            : (owner === -1 ? '换成这个颜色' : '已被 ' + jobTableName(owner) + ' 占用');
        sw.addEventListener('click', function (e) {
            e.stopPropagation();
            if (c === curColor) { jobCloseColorPicker(); return; }
            if (owner !== -1) {
                setStatus('⚠️ 这个颜色已被 ' + jobTableName(owner) + ' 占用，换一个');
                return;
            }
            jobLayoutSnap();
            delete t.color;                 // 回到预设 = 清掉自定义色
            t.colorIdx = LZ_PALETTE.indexOf(c);
            rerender(); jobCloseColorPicker();
            setStatus('🎨 ' + jobTableName(i) + ' 颜色已更换（Ctrl+Z 可撤回）');
        });
        cGrid.appendChild(sw);
    });
    pop.appendChild(cGrid);

    const cRow = document.createElement('div');
    cRow.className = 'lz-color-custom';
    const cInp = document.createElement('input');
    cInp.type = 'color';
    cInp.value = curColor;
    cInp.title = '调色盘：自由取色';
    const cTip = document.createElement('span');
    cTip.className = 'lz-color-tip';
    cTip.textContent = '调色盘自由取色';
    cInp.addEventListener('click', function (e) { e.stopPropagation(); });
    cInp.addEventListener('change', function (e) {
        e.stopPropagation();
        const hex = String(cInp.value || '').toLowerCase();
        const owner = jobColorOwner(hex, i);
        if (owner !== -1) {
            cInp.value = curColor;
            setStatus('⚠️ ' + hex + ' 已被 ' + jobTableName(owner) + ' 占用，换一个');
            return;
        }
        jobLayoutSnap();
        t.color = hex;
        rerender(); jobCloseColorPicker();
        setStatus('🎨 ' + jobTableName(i) + ' 颜色已更换为 ' + hex + '（Ctrl+Z 可撤回）');
    });
    cRow.appendChild(cInp);
    cRow.appendChild(cTip);
    pop.appendChild(cRow);

    document.body.appendChild(pop);
    const r = anchor.getBoundingClientRect();
    if (!jobLayoutMobile()) {
        pop.style.left = Math.min(r.left, window.innerWidth - 285) + 'px';
        pop.style.top = (r.bottom + 4) + 'px';
    }
    _lzStylePop = pop;
}

let _lzLastClick = 0;      // shift 连选的锚点（上次点击的关卡）
let _lzPaint = null;       // 涂抹状态 {done:{}}，null=没在涂；反选语义：每格一次手势只翻一次

// 把第 n 关设为「当前表覆盖 / 不覆盖」（picks 语义收口在这里）
function jobLayoutSetCell(n, wantOn) {
    const t = jobTables[currentTable];
    if (!t) return;
    const covered = t.levels.indexOf(n) !== -1;
    if (wantOn === covered) return;                 // 没变化
    if (covered) {
        t.cover.picks = t.cover.picks.filter(function (v) { return v !== n; });
    } else {
        if (t.cover.picks.indexOf(n) === -1) t.cover.picks.push(n);
    }
    jobNormalizeCover(t);
}

// ★ 反选第 n 关：有 = 去掉，没有 = 加上
function jobLayoutInvertCell(n) {
    const t = jobTables[currentTable];
    if (!t) return;
    jobLayoutSetCell(n, t.levels.indexOf(n) === -1);
}

// 拖动涂抹中的即时视觉反馈（数据已改，样式先临时刻上去，松手后统一重绘）
function jobLayoutPaintTick(cell, n) {
    if (_lzPaint.done[n]) return;                   // 同一笔里来回拖不反复翻
    _lzPaint.done[n] = 1;
    if (_lzPaint.erase) {
        // 橡皮擦：擦掉归属表的这关
        jobLayoutEraseCell(n);
        cell.classList.remove('lz-paint-on', 'lz-paint-off');
        cell.classList.add('lz-paint-off');
        return;
    }
    jobLayoutInvertCell(n);
    const nowOn = jobTables[currentTable].levels.indexOf(n) !== -1;
    cell.classList.remove('lz-paint-on', 'lz-paint-off');
    cell.classList.add(nowOn ? 'lz-paint-on' : 'lz-paint-off');
}

function jobRenderLayoutGrid() {
    const box = document.getElementById('lzGrid');
    if (!box) return;
    box.innerHTML = '';
    const mobile = jobLayoutMobile();
    const t = jobTables[currentTable];
    if (t) jobNormalizeCover(t);
    const candidates = jobLevelTableIndices();
    const active = candidates.includes(currentTable);
    for (let lv = 1; lv <= JOB_MAX_LV; lv++) {
        const cell = document.createElement('button');
        cell.type = 'button';
        const isBoss = lv % 5 === 0;
        const owner = jobLevelOwner(lv, candidates);
        let cls = 'lz-cell';
        let tip = '第 ' + lv + ' 关';
        if (isBoss) { cls += ' lz-cell-boss'; tip += '（BOSS，走该表 boss 配置）'; }
        if (owner !== -1) {
            // ★ 全图着色：谁的就是谁的颜色；当前表的格子加亮边
            if (mobile) {
                cell.style.setProperty('--lz-color', jobTableColor(owner));
            } else {
                cell.style.background = jobTableColor(owner);
                if (!isBoss) cell.style.borderColor = jobTableColor(owner);   // BOSS 格保留金框
                cell.style.color = '#fff';
            }
            cls += (owner === currentTable) ? ' lz-cell-cur' : ' lz-cell-other';
            tip += '｜' + jobTableName(owner) + ' 覆盖中';
            // 角标：属于第几张表
            const badge = document.createElement('span');
            badge.className = 'lz-badge';
            badge.textContent = owner + 1;
            badge.style.background = jobTableColor(owner);
            cell.textContent = lv;
            if (!mobile || candidates.length > 1) cell.appendChild(badge);
        } else {
            cls += ' lz-cell-free';
            tip += '｜无人覆盖';
            cell.textContent = lv;
        }
        cell.className = cls;
        cell.title = tip;
        if (mobile) {
            cell.dataset.level = lv;
            cell.setAttribute('aria-label', tip);
        }
        if (!active) {
            cell.disabled = true;
            box.appendChild(cell);
            continue;
        }
        cell.addEventListener(mobile && window.PointerEvent ? 'pointerdown' : 'mousedown', (function (n, el) {
            return function (ev) {
                if (ev.pointerType && ev.pointerType !== 'mouse') return;
                ev.preventDefault();
                const tt = jobTables[currentTable];
                if (!tt) return;
                // shift+点 = 从锚点连选一段（橡皮擦开着 = 整段擦除，否则整段反选）
                if (ev.shiftKey && _lzLastClick >= 1) {
                    jobLayoutSnap();
                    const a = Math.min(_lzLastClick, n), b = Math.max(_lzLastClick, n);
                    for (let i = a; i <= b; i++) {
                        if (_lzErase) jobLayoutEraseCell(i);
                        else jobLayoutInvertCell(i);
                    }
                    _lzLastClick = n;
                    jobLayoutChanged();
                    return;
                }
                // ★ 多选模式：起笔 = 拖段选择（松手才整段反选）
                if (_lzMulti) {
                    _lzSpan = { a: n, b: n };
                    jobLayoutSpanTick(n);
                    return;
                }
                // ★ 普通涂抹：起笔反选这一格，拖到哪儿反选到哪儿
                //   （橡皮擦模式下 = 擦掉归属表的覆盖）
                jobLayoutSnap();
                _lzPaint = { done: {}, erase: _lzErase };
                _lzLastClick = n;
                jobLayoutPaintTick(el, n);
            };
        })(lv, cell));
        cell.addEventListener('mouseenter', (function (n, el) {
            return function () {
                if (_lzSpan) jobLayoutSpanTick(n);
                else if (_lzPaint) jobLayoutPaintTick(el, n);
            };
        })(lv, cell));
        box.appendChild(cell);
    }
}

// 手机上纵划默认交给网格滚动。只预览触到的格子，抬手后才提交一次，
// 因而浏览器接管滚动、系统中断或另一根手指碰到时不会改表或消耗撤销记录。
function jobBindLayoutTouch(grid) {
    let stroke = null;
    let frame = 0;
    function preview(cell) {
        if (!cell || cell.parentNode !== grid || cell.disabled || cell === stroke.last) return;
        const n = Number(cell.dataset.level);
        if (!n) return;
        if (stroke.span) {
            jobLayoutSpanTick(n);
        } else {
            // 快速横划时事件可能跨过几格，同一行里把中间各格补上。
            const prev = stroke.last;
            const from = prev && prev.offsetTop === cell.offsetTop ? Number(prev.dataset.level) : n;
            for (let i = Math.min(from, n); i <= Math.max(from, n); i++) {
                const el = grid.children[i - 1];
                stroke.cells.add(el);
                el.classList.add(_lzErase || el.classList.contains('lz-cell-cur')
                    ? 'lz-paint-off' : 'lz-paint-on');
            }
        }
        stroke.last = cell;
    }
    function track() {
        frame = 0;
        if (!stroke) return;
        const rect = grid.getBoundingClientRect();
        const { x, y } = stroke;
        // 连选贴近上下边缘时滚动，可跨屏选到第 149 关。
        if (stroke.span && rect.height > 80) {
            const step = y < rect.top + 26 ? -7 : y > rect.bottom - 26 ? 7 : 0;
            if (step) {
                const before = grid.scrollTop;
                grid.scrollTop += step;
                if (before !== grid.scrollTop) frame = requestAnimationFrame(track);
            }
        }
        const yy = Math.max(rect.top + 14, Math.min(rect.bottom - 14, y));
        const hit = document.elementFromPoint(x, yy);
        preview(hit && hit.closest('.lz-cell'));
    }
    function finish(ev) {
        if (!stroke || ev.pointerId !== stroke.id) return;
        if (frame) cancelAnimationFrame(frame);
        frame = 0;
        const s = stroke;
        stroke = null;
        if (ev.type !== 'pointerup' || s.table !== jobTables[currentTable]
                || !jobLayoutMobile() || !jobLayoutModal().classList.contains('lz-open')) {
            _lzSpan = null;
            for (const el of grid.children) el.classList.remove('lz-span', 'lz-paint-on', 'lz-paint-off');
            return;
        }
        if (s.span) { jobLayoutSpanEnd(); return; }
        jobLayoutSnap();
        _lzPaint = { done: {}, erase: _lzErase };
        for (const el of s.cells) jobLayoutPaintTick(el, Number(el.dataset.level));
        jobLayoutPaintEnd();
    }
    grid.addEventListener('pointerdown', function (ev) {
        if (!jobLayoutMobile() || ev.pointerType === 'mouse' || !ev.isPrimary || stroke) return;
        const cell = ev.target.closest('.lz-cell');
        if (!cell || cell.disabled) return;
        grid.setPointerCapture(ev.pointerId);
        stroke = { id: ev.pointerId, table: jobTables[currentTable], span: _lzMulti, cells: new Set(),
            startX: ev.clientX, startY: ev.clientY };
        if (_lzMulti) _lzSpan = { a: Number(cell.dataset.level) };
        preview(cell);
    });
    grid.addEventListener('pointermove', function (ev) {
        if (!stroke || ev.pointerId !== stroke.id) return;
        if (!stroke.span && stroke.cells.size === 1
                && Math.abs(ev.clientY - stroke.startY) > Math.abs(ev.clientX - stroke.startX)) return;
        stroke.x = ev.clientX;
        stroke.y = ev.clientY;
        if (!frame) track();
    });
    // 已开始划选时阻止浏览器把抬手后的动作当作惯性滚动；正常纵向滚动仍由浏览器接管。
    grid.addEventListener('touchmove', function (ev) {
        if (stroke && ev.cancelable && (stroke.span || stroke.cells.size > 1)) ev.preventDefault();
    }, { passive: false });
    grid.addEventListener('pointerup', finish);
    grid.addEventListener('pointercancel', finish);
    grid.addEventListener('lostpointercapture', finish);
}

function jobLayoutPaintEnd() {
    if (_lzSpan) { jobLayoutSpanEnd(); return; }
    if (!_lzPaint) return;
    _lzPaint = null;
    jobLayoutChanged();
}

// 一键补齐：未覆盖的关全给当前表
function jobLayoutFillRest() {
    const t = jobTables[currentTable];
    if (!t || !jobLevelTableIndices().includes(currentTable)) return;
    const rest = jobUncoveredLevels();
    if (!rest.length) { setStatus('✅ 已经全部覆盖，没有要补的'); return; }
    jobLayoutSnap();
    rest.forEach(function (lv) {
        if (t.cover.picks.indexOf(lv) === -1) t.cover.picks.push(lv);
    });
    jobLayoutChanged();
    setStatus('🧹 已把 ' + rest.length + ' 个未覆盖关补给 ' + jobTableName(currentTable));
}

// 清空当前表的覆盖（空出来的关会标红，可用旁边的「未覆盖的全给当前表」补给别人）
function jobLayoutClearCur() {
    const t = jobTables[currentTable];
    if (!t || !jobLevelTableIndices().includes(currentTable)) return;
    if (!t.levels.length) { setStatus('当前表本来就没有覆盖任何关'); return; }
    // 不弹确认：Ctrl+Z 一步撤回
    jobLayoutSnap();
    t.cover.picks = [];
    jobLayoutChanged();
    setStatus('🧽 已清空 ' + jobTableName(currentTable) + ' 的覆盖（Ctrl+Z 可撤回）');
}

// 行内重命名：把表名换成输入框，Enter/失焦提交，Esc 取消
function jobLayoutRenameInline(i, row) {
    const t = jobTables[i];
    if (!t) return;
    const nameEl = row.querySelector('.lz-row-name');
    if (!nameEl || nameEl.querySelector('input')) return;
    const chipHtml = '<span class="lz-chip" style="background:' + jobTableColor(i) + '"></span>';
    nameEl.innerHTML = chipHtml;
    const inp = document.createElement('input');
    inp.type = 'text';
    inp.className = 'lz-rename-input';
    inp.value = t.label || '';
    inp.placeholder = '表' + (i + 1);
    inp.maxLength = 20;
    nameEl.appendChild(inp);
    inp.focus();
    inp.select();
    let done = false;
    const commit = function (save) {
        if (done) return;
        done = true;
        if (save) {
            jobLayoutSnap();
            t.label = inp.value.trim();
            jobSaveLocal();
        }
        jobRenderLayout();
    };
    inp.addEventListener('keydown', function (e) {
        e.stopPropagation();
        if (e.key === 'Enter') commit(true);
        else if (e.key === 'Escape') commit(false);
    });
    inp.addEventListener('blur', function () { commit(true); });
    inp.addEventListener('click', function (e) { e.stopPropagation(); });
    inp.addEventListener('mousedown', function (e) { e.stopPropagation(); });
}

// ---------------- 统计 / 警告 ----------------

function jobRenderLayoutStat() {
    const stat = document.getElementById('lzStat');
    const warn = document.getElementById('lzWarn');
    const t = jobTables[currentTable];
    const uncovered = jobUncoveredLevels();
    const active = jobLevelTableIndices().includes(currentTable);
    for (const id of ['lzFillRest', 'lzClearCur', 'lzFormulaBtn', 'lzErase', 'lzMulti']) {
        const button = document.getElementById(id);
        if (button) button.disabled = !active;
    }
    if (stat) {
        stat.textContent = (active && t ? ('当前表覆盖 ' + t.levels.length + ' 关 · ')
            : '此表仅在重开时换入，请选其他表圈关 · ')
            + (uncovered.length ? ('⚠ 未覆盖 ' + uncovered.length + ' 关') : '✅ 1-149 已全部覆盖');
        stat.className = 'lz-stat' + (uncovered.length ? ' lz-stat-bad' : ' lz-stat-ok');
    }
    if (warn) {
        if (jobLayoutMobile()) warn.classList.remove('lz-blocked');
        warn.textContent = uncovered.length
            ? ('未覆盖：' + uncovered.slice(0, 20).join('、') + (uncovered.length > 20 ? ' …' : '') + ' —— 保存前必须铺满')
            : '';
    }
    const undo = document.getElementById('lzTouchUndo');
    if (undo) undo.disabled = !_lzUndo.length;
}

// ---------------- 总渲染 / 变更 ----------------

function jobRenderLayout() {
    jobCloseColorPicker();           // 重绘会重建左侧列表，弹层锚点失效
    jobRenderLayoutList();
    jobRenderLayoutMulti();
    jobRenderLayoutErase();
    jobRenderLayoutGrid();
    jobRenderLayoutStat();
}

// 覆盖变了：物化 → 从其它表把撞关抢过来（独占覆盖）→ 重绘 → 存本地
function jobLayoutChanged() {
    jobLayoutSteal();
    jobSaveLocal();
    jobRenderLayout();
}

// ---------------- 绑定 ----------------

function jobBindLayout() {
    const m = jobLayoutModal();
    if (!m) return;
    const open = document.getElementById('jobLayoutBtn');
    if (open) open.addEventListener('click', jobOpenLayout);
    const close = document.getElementById('lzClose');
    if (close) close.addEventListener('click', jobCloseLayout);
    const done = document.getElementById('lzDone');
    if (done) done.addEventListener('click', jobCloseLayout);
    m.addEventListener('click', function (e) { if (e.target === m) jobCloseLayout(); });
    document.addEventListener('keydown', function (e) {
        if (!m.classList.contains('lz-open')) return;
        if (e.key === 'Escape') {
            e.preventDefault();
            jobLayoutBack();
            return;
        }
        // ★ Ctrl+Z 撤回（输入框里的 Ctrl+Z 还给浏览器自己）
        if ((e.ctrlKey || e.metaKey) && !e.shiftKey && (e.key === 'z' || e.key === 'Z')) {
            const tag = (e.target && e.target.tagName) || '';
            if (tag === 'INPUT' || tag === 'TEXTAREA') return;
            e.preventDefault();
            jobLayoutUndo();
        }
    });

    const add = document.getElementById('lzAddTable');
    if (add) add.addEventListener('click', jobLayoutAdd);

    // 多选模式开关（可与橡皮擦复合：多选+橡皮 = 拖段擦除）
    const multi = document.getElementById('lzMulti');
    if (multi) multi.addEventListener('click', function () {
        _lzMulti = !_lzMulti;
        jobRenderLayoutMulti();
    });

    // 橡皮擦开关（可与多选复合）
    const er = document.getElementById('lzErase');
    if (er) er.addEventListener('click', function () {
        _lzErase = !_lzErase;
        jobRenderLayoutErase();
        jobRenderLayoutMulti();      // 多选按钮文案跟着组合状态变
    });

    // 涂抹：松手收尾（在弹窗任何位置/弹窗外松手都算）
    document.addEventListener('mouseup', jobLayoutPaintEnd);
    const grid = document.getElementById('lzGrid');
    if (grid) jobBindLayoutTouch(grid);
    // 点弹层外面 = 收起样式弹层
    document.addEventListener('mousedown', function (e) {
        if (!_lzStylePop) return;
        const el = e.target;
        const inPop = _lzStylePop.contains(el);
        const isTrigger = el && el.classList
            && (el.classList.contains('lz-chip-click')
                || el.classList.contains('lz-avatar'));
        if (!inPop && !isTrigger) jobCloseColorPicker();
    });

    // 一键补齐 / 清空当前
    const fill = document.getElementById('lzFillRest');
    if (fill) fill.addEventListener('click', jobLayoutFillRest);
    const clr = document.getElementById('lzClearCur');
    if (clr) clr.addEventListener('click', jobLayoutClearCur);

    // 指定覆盖（公式选关）弹窗
    jobBindFormula();
}

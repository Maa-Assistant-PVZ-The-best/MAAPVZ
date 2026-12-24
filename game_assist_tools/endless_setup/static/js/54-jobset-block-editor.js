// 种植顺序内直接调参和编排。原链与板块共用撤销历史，关闭时一起应用，取消一起放弃。
(function () {
    'use strict';

    const sources = { once: '单次链', loop: '循环链', end: '收尾链' };
    const rules = { count: '按轮数', time: '按时长', any: '任一满足', all: '全部满足', wave: '末波信号', forever: '直到结算' };
    const ends = { settle: '等待结算', restart: '重开本关', jump: '回到指定板块' };
    const glyph = {
        plus: 'M12 5v14M5 12h14', close: 'M6 6l12 12M6 18L18 6',
        edit: 'M3 6h5m4 0h9M3 18h10m4 0h4M10 4v4M15 16v4M3 12h2m4 0h12M7 10v4',
        up: 'M12 20V4m-7 7 7-7 7 7', down: 'M12 4v16m-7-7 7 7 7-7',
        copy: 'M9 9h11v12H9zM5 15H3V3h11v2',
        del: 'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
        undo: 'M3 10l5-5m-5 5 5 5M4 10h10a6 6 0 0 1 6 6v2',
        redo: 'M21 10l-5-5m5 5-5 5m4-5H10a6 6 0 0 0-6 6v2',
        flag: 'M5 21V3l14 3-2 4 2 4-14-3', clock: 'M12 3a9 9 0 1 0 .01 0M12 7v5l3 2',
        chain: 'M3 5h3v3H3zM10 6.5h11M3 16h3v3H3zm7 1.5h11',
        loop: 'M4 10V8a2 2 0 0 1 2-2h13l-3-3m3 3-3 3M20 14v2a2 2 0 0 1-2 2H5l3 3m-3-3 3-3',
        done: 'M4 13l5 5L20 6', next: 'M4 12h16m-5-5 5 5-5 5'
    };
    const icon = key => `<svg class="jb-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${glyph[key]}"/></svg>`;
    const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    })[ch]);
    const num = i => String(i + 1).padStart(2, '0');
    const clone = o => JSON.parse(JSON.stringify(o));
    let root, s;
    const get = selector => root.querySelector(selector);
    const blocks = () => s.plan.blocks;
    const active = () => blocks()[s.index];
    const action = () => active().actions[s.step];
    const title = (b, i) => b.name.trim() || '板块 ' + num(i);
    const timed = b => ['time', 'any', 'all'].includes(b.rule);
    const counted = b => ['count', 'any', 'all'].includes(b.rule);

    function button(cmd, label, image, cls = '', disabled = false, attrs = '') {
        return `<button type="button" data-jb="${cmd}" class="${cls}" aria-label="${esc(label)}" title="${esc(label)}"
            ${disabled ? 'disabled' : ''} ${attrs}>${image ? icon(image) : ''}<span>${esc(label)}</span></button>`;
    }
    function ops(prefix, i, total) {
        const what = prefix === 'step' ? '动作' : '板块';
        return `<div class="jb-tools">
            ${button(prefix + '-up', '上移', 'up', '', !i)}
            ${button(prefix + '-down', '下移', 'down', '', i === total - 1)}
            ${button(prefix + '-copy', '复制' + what, 'copy')}
            ${button(prefix + '-del', prefix === 'step' ? '移除这步' : '删除板块', 'del', 'jb-red', prefix === 'block' && total === 1)}
        </div>`;
    }
    function field(label, key, value, options, min = 0, integer = false) {
        const attrs = `data-field="${key}" aria-label="${label}"`;
        if (options) {
            const rows = Object.entries(options).map(([k, v]) =>
                `<option value="${esc(k)}" ${k === value ? 'selected' : ''}>${esc(v)}</option>`);
            return `<label>${label}<select ${attrs}>${rows.join('')}</select></label>`;
        }
        return `<label>${label}<input ${attrs} type="number" inputmode="${integer ? 'numeric' : 'decimal'}"
            step="${integer ? 1 : 'any'}" min="${min}" max="${integer ? Number.MAX_SAFE_INTEGER : 2147483.647}"
            required value="${esc(value)}"></label>`;
    }
    function segment(cmd, choices, value) {
        return `<div class="jb-segment">${Object.entries(choices).map(([k, label]) =>
            button(cmd, label, '', '', false, `data-val="${k}" aria-pressed="${k === value}"`)).join('')}</div>`;
    }
    function summary(b) {
        if (jobBlockSkipped(b)) return '跳过';
        if (!b.loop) return '单次';
        const n = b.count + ' 轮', t = b.seconds + ' 秒';
        return { count: n, time: t, any: n + ' 或 ' + t, all: n + ' 且 ' + t }[b.rule] || rules[b.rule];
    }
    function endText() {
        const e = s.plan.end;
        const i = blocks().findIndex(b => b.id === e.to);
        let msg = ends[e.type];
        if (e.type === 'settle') msg += ' · ' + e.wait + ' 秒';
        if (e.type === 'jump') msg = i < 0 ? '请选择跳转目标' : '回到 ' + num(i) + ' ' + title(blocks()[i], i);
        return (e.before ? '末块前等 ' + e.before + ' 秒 · ' : '') + msg;
    }
    function blockHint(b) {
        if (!b.enabled) return '保留动作，执行时跳过本块。';
        if (!b.loop) return '按下方顺序执行一次。';
        if (jobBlockSkipped(b)) return '轮数为 0，执行时跳过本块。';
        return {
            count: '完成指定轮数后切换。只在两轮之间等待。',
            time: '计时包含动作和等待。到时按所选方式切换。',
            any: '轮数或时长满足一项就切换。',
            all: '轮数和时长都满足才切换。',
            wave: '沿用普通关的末波信号，收到信号后进入下一块。',
            forever: '持续循环直到结算，后续板块将不会执行。'
        }[b.rule];
    }
    function blockPanel(b, i) {
        const available = { ...rules };
        if (s.boss) delete available.wave;
        let fields = '';
        if (b.loop && b.enabled) {
            fields = field('退出条件', 'block.rule', b.rule, available)
                + field('轮间等待（秒）', 'block.gap', b.gap);
            if (counted(b)) fields += field('执行轮数', 'block.count', b.count, null, 0, true);
            if (timed(b)) fields += field('时间上限（秒）', 'block.seconds', b.seconds, null, .001)
                + field('计时范围', 'block.clock', b.clock, { local: '从本块开始', global: '从本局开始' })
                + `<div>达到时限后${segment('cut', {action:'做完当前动作', round:'跑完本轮'}, b.cut)}</div>`;
        }
        return `<div class="jb-detail">
            <div class="jb-name-row"><input aria-label="板块名称" data-field="block.name" value="${esc(b.name)}" placeholder="板块 ${num(i)}">
                ${ops('block', i, blocks().length)}</div>
            ${segment('mode', { once: '单次', loop: '循环', skip: '跳过' }, !b.enabled ? 'skip' : b.loop ? 'loop' : 'once')}
            ${fields && `<div class="jb-fields">${fields}</div>`}
            <div class="jb-tip" data-hint>${blockHint(b)}</div>
            <div class="jb-row">${button('insert','在此后插入','plus')}${button('fold','完成','done','jb-main')}</div>
        </div>`;
    }
    function endPanel() {
        const e = s.plan.end;
        let fields = field('末块执行前等待（秒）', 'end.before', e.before)
            + field('末块执行后', 'end.type', e.type, ends);
        if (e.type === 'settle') fields += field('结算超时（秒）', 'end.wait', e.wait);
        if (e.type === 'jump') fields += field('回到板块', 'end.to', e.to, targets(true));
        const tips = {
            restart: '重开次数与换表规则沿用当前阵容表的设置。',
            settle: '收尾设置始终跟随最后一块。',
            jump: '回跳重置板块轮数和计时，本局计时继续。若跳转后整轮都没有动作可执行，会自动等待结算。'
        };
        return `<div class="jb-detail"><div class="jb-fields">${fields}</div><div class="jb-row">
            <p class="jb-tip">${tips[e.type]}</p>${button('fold','完成','done','jb-main')}</div></div>`;
    }
    function targets(includeCurrent) {
        const opts = { '': includeCurrent ? '请选择板块' : '选择目标板块' };
        blocks().forEach((b, i) => { if (includeCurrent || i !== s.index) opts[b.id] = num(i) + ' ' + title(b, i); });
        return opts;
    }
    function frequencyHint(b, a) {
        if (!b.loop) return '单次执行全部动作，频率只在循环时生效。';
        if (a.freq !== 'every') return '频率按本块轮数计算。';
        if (['count', 'any'].includes(b.rule) && a.every > b.count) return '首次执行轮数超过本块轮数，此动作不会执行。';
        return '从第 ' + a.every + ' 轮开始，每 ' + a.every + ' 轮执行一次。';
    }
    const currentRef = () => s.pane === 'unused' ? s.unused : action().ref;
    const stepsOf = which => jobResolveSteps(s.draft.data, which, s.draft.grid);
    const draftTable = () => ({ ...s.table, ...s.draft.data });
    const originalChains = () => jobBlockPlan(draftTable(), s.draft.grid, s.boss, true);

    function readCatalog() {
        // Symbol 不随 JSON 历史快照保存，撤销后重新标记副本。
        s.draft.data[JOB_CHAIN_DRAFT] = { boss: s.boss };
        s.catalog = jobBlockCatalog(draftTable(), s.draft.grid, s.boss);
        s.lookup = new Map(s.catalog.map(entry => [entry.ref, entry]));
    }
    function changedChains(...chains) {
        for (const w of chains) if (!s.draft.dirty.includes(w)) s.draft.dirty.push(w);
        readCatalog();
        if (s.follow) s.plan = originalChains();
    }
    function stepPanel(b) {
        const a = b && action(), ref = currentRef(), entry = s.lookup.get(ref);
        const count = s.uses.get(ref) || 0;
        const shared = count > 1 ? `<span class="jb-shared">参数同步到 ${count} 处</span>` : '';
        let fields = '';
        if (a) {
            fields += field(b.loop ? '执行频率' : '执行频率（循环时生效）', 'step.freq', a.freq, { all: '每一轮', first: '仅第一轮', every: '每 N 轮' });
            if (a.freq === 'every') fields += field('间隔轮数 N', 'step.every', a.every, null, 1, true);
            if (blocks().length > 1) fields += field('移到其他板块', 'move', '', targets(false));
        } else fields = field('加入执行板块', 'assign', '', targets(true));
        let source = '';
        if (entry) {
            const chain = s.catalog.filter(e => e.source === entry.source);
            const pos = chain.indexOf(entry);
            const del = entry.seg.type === 'action' ? '删除原动作' : '从棋盘删除';
            source = `<details class="jb-origin">
                <summary>${sources[entry.source]} · 第 ${pos + 1} 步</summary>
                <div class="jb-origin-tools">
                    ${field('所属链', 'chain', entry.source, sources)}
                    ${button('earlier','原链前移','up','',pos === 0)}
                    ${button('later','原链后移','down','',pos === chain.length - 1)}
                    ${button('remove-source',del,'del','jb-red')}
                </div>
                <div class="jb-row jb-confirm" hidden><span>删除原动作和所有引用？</span>
                    ${button('keep','保留')}${button('confirm-remove','确认删除','del','jb-red')}</div>
            </details>`;
        }
        return `<div class="jb-detail jb-inline">
            <div class="jb-name-row"><strong><span data-caption>${esc(entry?.label || '动作已删除')}</span>${shared}</strong>
                ${a ? ops('step', s.step, b.actions.length) : ''}</div>
            ${entry ? '<div class="jb-params"></div>' : ''}
            <div class="jb-fields">${fields}</div>
            ${a && b.loop ? `<span class="jb-tip" data-step-tip>${frequencyHint(b, a)}</span>` : ''}
            <div class="jb-row jb-finish">${source}
                ${entry && a ? button('wait','插入等待','clock') : ''}
                ${button('fold','完成','done','jb-main')}</div></div>`;
    }

    // 原来的单步/批量参数表单只负责生成控件。改动按真实落点或动作身份写入
    // 草稿，保持输入框、光标和待点击的按钮不动，所有引用的摘要一起更新。
    function mountParams(box, refs, multiple) {
        if (!box) return;
        const groups = new Map(), rows = [];
        for (const ref of new Set(refs)) {
            const which = s.lookup.get(ref)?.source;
            if (!which) continue;
            if (!groups.has(which)) groups.set(which, stepsOf(which));
            const st = groups.get(which).find(item => item.uid === ref);
            if (!st || (multiple && (st.kind === 'wait' || st.key === 'ga:timed_wave'))) continue;
            rows.push({ which, st });
        }
        if (!rows.length) {
            box.textContent = multiple ? '等待和定时点波请单独调参。' : '找不到原动作。';
            return;
        }
        function save(patch, replace = []) {
            if (!s || box.isConnected === false) return;
            const dirty = new Set();
            for (const { which, st } of rows) {
                if (multiple && 'ms' in patch && !jobSegNeedsSwipeMs(st.key)) continue;
                const before = JSON.stringify(st);
                for (const key of replace) delete st[key];
                for (const [key, value] of Object.entries(patch)) {
                    if (value === undefined) delete st[key];
                    else st[key] = value;
                }
                if (JSON.stringify(st) !== before) dirty.add(which);
            }
            if (!dirty.size) return;
            record(null, true);
            for (const w of dirty) jobStoreSteps(s.draft.data, w, s.draft.grid, groups.get(w));
            changedChains(...dirty);
            get('.jb-flow').querySelectorAll('.jb-chip').forEach(chip => {
                const entry = s.lookup.get(chip.dataset.ref);
                if (entry) chip.querySelector('.jb-label').textContent = chipLabel(entry);
            });
            const caption = get('[data-caption]');
            if (caption) caption.textContent = s.lookup.get(currentRef()).label;
            syncSpace();
        }
        jobRenderStepCfgParams(box, {
            st: rows[0].st, save, bulk: multiple ? rows : null,
            setField(key, value) { save({ [key]: value }); }
        });
    }

    function editSource(cmd, dest) {
        const ref = currentRef(), which = s.lookup.get(ref).source;
        const steps = stepsOf(which), pos = steps.findIndex(st => st.uid === ref);
        if (pos < 0) return;
        const st = steps[pos], {data, grid} = s.draft;
        record(null, true);
        let focus = ref;
        if (cmd === 'wait') {
            focus = jobInsertWaitAfter(data, which, grid, st).blockRef;
            if (!s.follow) active().actions.splice(s.step + 1, 0, { ref: focus, freq: 'all', every: 1 });
            s.step++;
        } else if (cmd === 'confirm-remove') {
            jobDeleteStep(data, which, grid, st);
            if (st.kind === 'plant') s.draft.boardChanged = true;
            for (const block of blocks()) block.actions = block.actions.filter(a => a.ref !== ref);
            s.pane = '';
        } else if (cmd === 'chain') {
            jobMoveStepsToChain(data, grid, { which, step: st }, dest, null, true);
            if (st.kind === 'plant') s.draft.boardChanged = true;
        } else {
            const after = cmd === 'later';
            jobApplyDrop({ which, step: st }, { t: data, board: grid, which, step: steps[pos + (after ? 1 : -1)], after });
        }
        changedChains(which, dest || which);
        if (s.follow && s.pane) {
            s.index = blocks().findIndex(b => b.id === (dest || which));
            s.step = active().actions.findIndex(a => a.ref === focus);
        }
        render(true);
        if (['chain','earlier','later'].includes(cmd)) {
            const origin = get('.jb-origin');
            origin.open = true;
            origin.scrollIntoView({block: 'nearest'});
        }
    }

    // 使用当前作业集的植物和动作图；缺图走现有图标回退。
    function art(entry) {
        const seg = entry.seg || {};
        let img;
        if (seg.type === 'plant') {
            const name = seg.label || entry.label.split(' · ')[0];
            img = jobFindPlant(name)?.img;
        } else if (seg.type === 'action') {
            img = jobGenericActionById(seg.action)?.img;
        } else {
            const act = jobBoardActionOfKey(seg.key || seg.type);
            if (act) img = jobBoardActionImg(act);
        }
        if (!img) return icon(seg.action === 'wait' ? 'clock' : 'chain');
        return `<span class="jb-art" data-img="${esc(img)}"></span>`;
    }
    function mountImages(scope) {
        scope.querySelectorAll('.jb-art').forEach(el => {
            jobAppendIconImg(el, el.dataset.img, { size: 24, fallbackText: '◇' });
        });
    }
    function chipLabel(entry) {
        const seg = entry.seg;
        let text = entry.label;
        if (seg.type !== 'action' && seg.times > 1) text += ' ×' + seg.times;
        if (seg.noint) text += ' · 无间隔';
        return text;
    }
    const picked = (i, j) => s.multi?.some(p => p.i === i && p.j === j);
    function stepChip(a, i, j) {
        const entry = s.lookup.get(a.ref);
        const block = blocks()[i];
        const selected = !block ? s.pane === 'unused' && s.unused === a.ref
            : s.multi ? picked(i,j) : s.pane === 'step' && s.index === i && s.step === j;
        const freq = !block?.loop ? '' : a.freq === 'first' ? '首轮' : a.freq === 'every' ? '每' + a.every + '轮' : '';
        return `<button type="button" class="jb-chip" data-ref="${esc(a.ref)}" data-jb="${block ? 'step' : 'unused'}"
            draggable="${!s.multi || selected}" data-step="${j}" aria-pressed="${selected}">
            ${s.multi ? `<span class="jb-check">${selected ? icon('done') : ''}</span>` : ''}
            ${entry ? art(entry) + '<span class="jb-label">' + esc(chipLabel(entry)) + '</span>' : '<span class="jb-red">动作已删除</span>'}
            ${freq && `<small>${esc(freq)}</small>`}</button>${selected && !s.multi ? stepPanel(block) : ''}`;
    }
    function card(b, i) {
        const selected = i === s.index;
        const editing = selected && s.pane === 'block';
        const last = i === blocks().length - 1;
        const chips = b.actions.map((a, j) => stepChip(a, i, j)).join(icon('next'));
        const empty = !b.actions.some(a => s.lookup.has(a.ref));
        let notice = '';
        if (empty) notice = b.enabled && b.loop && b.rule === 'wave'
            ? '没有动作，仍会等待末波信号。' : '没有可执行的动作，将跳过本块。';
        else if (!last && b.enabled && b.loop && b.rule === 'forever') notice = '循环直到结算，后续板块不会执行。';
        return `<article class="jb-card" data-i="${i}" data-tone="${i % 5}" data-skip="${jobBlockSkipped(b)}" aria-current="${selected}">
            <div class="jb-row jb-top">
                <span class="jb-num">${num(i)}</span>
                <button type="button" class="jb-title" data-jb="${s.multi ? 'select-all' : 'block'}" aria-expanded="${editing}">
                    <b>${esc(title(b,i))}</b>
                    <small>${icon(b.loop && b.enabled ? 'loop' : 'next')}<span>${esc(summary(b))}</span></small>
                </button>
                ${s.multi ? button('select-all', b.actions.length && b.actions.every((_, j) => picked(i, j)) ? '取消本块' : '全选本块', 'chain', '', !b.actions.length)
                    : button('add-step', '添加动作', 'plus', 'jb-mini') +
                      button('block', editing ? '收起' : '设置', editing ? 'up' : 'edit', 'jb-mini', false, `aria-expanded="${editing}"`)}
            </div>
            <div class="jb-chips">${chips || button('add-step', '添加动作', 'plus', 'jb-empty', !!s.multi)}</div>
            ${notice ? `<p class="jb-notice">${notice}</p>` : ''}
            ${editing ? blockPanel(b, i) : ''}
            ${last && !s.multi ? `<button type="button" class="jb-end" data-jb="end" aria-expanded="${s.pane === 'end'}">
                ${icon('flag')}<b>收尾处理</b><span>${esc(endText())}</span>${icon(s.pane === 'end' ? 'up' : 'edit')}</button>
                ${s.pane === 'end' ? endPanel() : ''}` : ''}
        </article>`;
    }

    function batchBar() {
        const bar = get('.jb-batch');
        bar.hidden = !s.multi;
        const multi = get('[data-jb="multi"]');
        multi.setAttribute('aria-pressed', String(!!s.multi));
        const label = s.multi ? '退出多选' : '多选';
        multi.setAttribute('aria-label', label);
        multi.title = label;
        multi.querySelector('span').textContent = label;
        if (!s.multi) { bar.innerHTML = ''; return; }
        const n = s.multi.length;
        bar.innerHTML = `<div class="jb-batch-tools">
            <b>${n ? '已选 ' + n + ' 步' : '点选动作'}</b>
            ${button('batch-up','上移','up','jb-mini',!n)}${button('batch-down','下移','down','jb-mini',!n)}
            ${button('group','无间隔组','','',!n)}
            ${button('params',s.bulk ? '收起参数' : '批量调参','edit','jb-toggle',!n)}
            ${button('clear','清空选择','','',!n)}
            ${blocks().length > 1 && n ? field('移到板块','batch-move','',targets(true)) : ''}
        </div>${s.bulk && n ? '<div class="jb-params"></div>' : ''}`;
        if (s.bulk && n) mountParams(bar.querySelector('.jb-params'), selectedRefs(), true);
    }
    const selectedRefs = () => s.multi.map(p => blocks()[p.i].actions[p.j].ref);
    function selectSteps(i, j, range) {
        const list = blocks()[i].actions;
        if (!list.length) return;
        if (!s.multi) {
            // 直接 Shift 点选时，以当前展开的动作作为范围起点。
            const anchor = s.pane === 'step' && (s.index !== i || s.step !== j);
            s.multi = anchor ? [{ i: s.index, j: s.step }] : [];
            s.pane = '';
            s.bulk = false;
        }
        const all = j === undefined;
        const prev = s.multi[s.multi.length - 1];
        const start = all ? 0 : range && prev?.i === i ? prev.j : j;
        const end = all ? list.length - 1 : j;
        const remove = all ? list.every((_, k) => picked(i, k)) : picked(i, j);
        const lo = Math.min(start, end), hi = Math.max(start, end);
        s.multi = s.multi.filter(p => p.i !== i || p.j < lo || p.j > hi);
        if (!remove) {
            for (let k = start; ; k += start > end ? -1 : 1) {
                s.multi.push({ i, j: k });
                if (k === end) break;
            }
        }
        render();
    }
    function toggleGroup() {
        const refs = new Set(selectedRefs());
        const chains = new Set([...refs].map(ref => s.lookup.get(ref)?.source));
        if (chains.size !== 1 || chains.has(undefined)) return message('请选择同一条原链里的连续动作。');
        const [which] = chains, steps = stepsOf(which);
        const result = jobEditNointGroup(steps, steps.flatMap((st, i) => refs.has(st.uid) ? [i] : []));
        if (result.error) return message(result.error);
        record(null, true);
        jobStoreSteps(s.draft.data, which, s.draft.grid, steps);
        changedChains(which);
        render();
        message(result.message);
    }

    // 未编排动作按 ref 新建执行位置。已编排的只移动所选位置，保留其他同名引用。
    function moveSteps({ steps = [], unusedRef }, dest, at, { dragging = false } = {}) {
        const order = steps.slice().sort((a,b) => a.i - b.i || a.j - b.j);
        const start = at - order.filter(p => p.i === dest && p.j < at).length;
        if (unusedRef) {
            if (!s.lookup.has(unusedRef) || s.uses.has(unusedRef)) return;
        } else if (order.every((p, k) => p.i === dest && p.j === start + k)) return;
        const moved = unusedRef ? [{ ref: unusedRef, freq: 'all', every: 1 }]
            : order.map(p => blocks()[p.i].actions[p.j]);
        record();
        for (const p of order.reverse()) blocks()[p.i].actions.splice(p.j, 1);
        blocks()[dest].actions.splice(start, 0, ...moved);
        s.index = dest;
        if (s.multi) s.multi = moved.map((_, k) => ({ i: dest, j: start + k }));
        else if (dragging) s.pane = '';
        else { s.pane = 'step'; s.step = start; }
        render(!dragging);
    }
    function nudgeBatch(delta) {
        const { i } = s.multi[0];
        if (s.multi.some(p => p.i !== i)) return message('上下移动时，请只选择一个板块内的动作。');
        const positions = s.multi.map(p => p.j);
        const at = delta < 0 ? Math.min(...positions) - 1 : Math.max(...positions) + 2;
        if (at >= 0 && at <= blocks()[i].actions.length) moveSteps({ steps: s.multi }, i, at);
    }

    // 直接拖动执行步骤，和下拉框移动共用同一个写入口。空板块也能接收。
    function dragStep(e) {
        if (!s) return;
        let chip = e.target.closest('.jb-chip');
        const card = e.target.closest('article[data-i]');
        const i = Number(card?.dataset.i);
        if (e.type === 'dragstart') {
            const j = Number(chip?.dataset.step);
            if (!chip || s.picks || s.prompt || (s.multi && !picked(i,j)) || !validInput()) return e.preventDefault();
            s.drag = chip.dataset.jb === 'unused' ? { unusedRef: chip.dataset.ref } : { steps: s.multi || [{ i, j }] };
            e.dataTransfer.effectAllowed = 'move';
            e.dataTransfer.setData('text/plain', chip.textContent.trim());
            return;
        }
        if (!s.drag) return;
        get('.jb-drop-before,.jb-drop-after,.jb-drop-end')?.classList.remove('jb-drop-before','jb-drop-after','jb-drop-end');
        if (e.type === 'dragend') { s.drag = null; return; }
        if (!card) return;
        e.preventDefault();
        let after = false;
        if (chip) {
            const r = chip.getBoundingClientRect();
            after = s.stage ? e.clientY > r.top + r.height / 2 : e.clientX > r.left + r.width / 2;
        } else if (e.target.classList?.contains('jb-chips')) {
            // 箭头和换行间隙落在容器上，插到指针后面的第一步之前。
            for (const next of e.target.querySelectorAll('.jb-chip')) {
                const r = next.getBoundingClientRect();
                if (e.clientY < r.top || (e.clientY < r.bottom && e.clientX < r.left)) {
                    chip = next;
                    break;
                }
            }
        }
        if (e.type === 'dragover') {
            (chip || card).classList.add(!chip ? 'jb-drop-end' : after ? 'jb-drop-after' : 'jb-drop-before');
        } else {
            const from = s.drag;
            s.drag = null;
            const at = chip ? Number(chip.dataset.step) + Number(after) : blocks()[i].actions.length;
            moveSteps(from, i, at, { dragging: true });
        }
    }

    // 动作选择保留点选顺序，同一动作允许添加多次。
    function pickList() {
        const search = get('.jb-search').value.trim().toLowerCase();
        const pane = get('.jb-list');
        const groups = [];
        for (const [key, name] of Object.entries(sources)) {
            const items = [];
            s.catalog.forEach((entry, i) => {
                if (entry.source !== key || !entry.label.toLowerCase().includes(search)) return;
                const unused = s.uses.has(entry.ref) ? '' : ' · 未编排';
                items.push(`<button type="button" data-jb="pick" data-pos="${i}">
                    ${art(entry)}<span>${esc(entry.label)}${unused}</span><small></small>${icon('plus')}</button>`);
            });
            if (items.length) groups.push(`<h4>${name} · ${items.length}</h4>${items.join('')}`);
        }
        pane.innerHTML = groups.join('') || `<p class="jb-tip">${search ? '没有匹配的动作。' : '还没有可复用的动作。可直接新建通用动作，或在棋盘上落子。'}</p>`;
        mountImages(pane);
        pickCount();
    }
    function pickCount() {
        const counts = new Map();
        s.picks.forEach(i => counts.set(i, (counts.get(i) || 0) + 1));
        get('.jb-list').querySelectorAll('button').forEach(btn => {
            const n = counts.get(Number(btn.dataset.pos));
            btn.querySelector('small').textContent = n ? '× ' + n : '';
            btn.classList.toggle('jb-picked', !!n);
        });
        get('[data-jb="unpick"]').disabled = !s.picks.length;
        get('.jb-quick').querySelectorAll('button').forEach(btn => { btn.disabled = !!s.picks.length; });
        const submit = get('[data-jb="add-picked"]');
        submit.disabled = !s.picks.length;
        submit.querySelector('span').textContent = '添加 ' + s.picks.length + ' 个动作';
    }
    function openPicker() {
        s.picks = [];
        const panel = get('.jb-picker');
        get(`[data-i="${s.index}"] .jb-top`).after?.(panel);
        const quick = [...jobInsertableActions(), ...JOB_MORE_ACTIONS].filter(ga => !ga.customPicker);
        panel.hidden = false;
        panel.innerHTML = `<div class="jb-row"><h3>加入「${esc(title(active(), s.index))}」</h3>${button('cancel-pick','返回','close','jb-icon-only')}</div>
            <div class="jb-quick"><b>新建</b>${quick.map(ga => button('new',ga.name,'','',false,`data-val="${esc(ga.id)}"`)).join('')}</div>
            <input class="jb-search" type="search" aria-label="查找原链动作" placeholder="搜索动作名或坐标">
            <p class="jb-tip">下方可重复选用已有动作，参数同步修改。</p>
            <div class="jb-list"></div>
            <div class="jb-row">${button('unpick','撤回上一步','undo')}${button('add-picked','添加动作','plus','jb-main')}</div>`;
        pickList();
        panel.scrollIntoView({block:'nearest'});
        get('[data-jb="cancel-pick"]').focus({preventScroll:true});
    }
    function closePicker() {
        s.picks = null;
        message('');
        const panel = get('.jb-picker');
        panel.hidden = true;
        panel.innerHTML = '';
        get('.jb-shell').appendChild(panel);
        get(`[data-i="${s.index}"] [data-jb="add-step"]`)?.focus({preventScroll:true});
    }

    function newAction(id) {
        const ga = jobGenericActionById(id);
        if (!ga || ga.customPicker) return;
        const block = active();
        const which = JOB_BLOCK_SOURCES.includes(block.id) ? block.id : block.loop ? 'loop' : 'once';
        const seg = jobGenericSegment(ga);
        seg.blockRef = jobBlockRefOf(seg);
        record(null, true);
        s.draft.data[jobChainField(which, s.draft.grid, s.boss)].push(seg);
        if (!s.follow) block.actions.push({ ref: seg.blockRef, freq: 'all', every: 1 });
        changedChains(which);
        closePicker();
        s.step = active().actions.findIndex(a => a.ref === seg.blockRef);
        s.pane = 'step';
        render(true);
    }

    function pickFromSpace(i, j) {
        if (!s || s.picks || s.prompt || !blocks()[i] || !validInput()) return;
        if (s.multi) return selectSteps(i, blocks()[i].actions[j] ? j : undefined);
        s.index = i;
        s.step = Number.isInteger(j) && blocks()[i].actions[j] ? j : -1;
        s.pane = s.step < 0 ? 'block' : 'step';
        render(true);
    }
    function syncSpace() {
        // 原三链星图读取的是已应用的棋盘。改过原动作后改用草稿绘制，避免点错位置。
        const live = s.follow && !s.draft.dirty.length;
        const index = s.pane && s.pane !== 'unused' ? s.index : -1;
        s.stage?.showPlan(s.plan, s.catalog, live, index, s.step);
    }
    function message(text) {
        const msg = get('.jb-msg');
        msg.hidden = !text;
        msg.textContent = text;
    }
    function render(reveal = false) {
        s.drag = null;
        if (s.pane !== 'step') s.step = -1;
        message('');
        const list = get('.jb-flow');
        s.uses = new Map();
        for (const b of blocks()) for (const {ref} of b.actions) s.uses.set(ref, (s.uses.get(ref) || 0) + 1);
        const missing = [...s.uses.keys()].some(ref => !s.lookup.has(ref));
        const unused = s.catalog.filter(entry => !s.uses.has(entry.ref));
        const tray = !s.multi && unused.length ? `<section class="jb-card jb-unused">
            <b>未编排 · ${unused.length}</b><span class="jb-tip">${jobActionTouchUI() ? '点动作调参或加入板块' : '拖入下方顺序链，或单击调参'}</span>
            <div class="jb-chips">${unused.map((e,j) => stepChip(e,-1,j)).join('')}</div></section>` : '';
        list.innerHTML = tray + blocks().map(card).join('') + (s.multi ? '' : button('append', '添加板块', 'plus', 'jb-add'));
        mountImages(list);
        if (s.pane === 'step' || s.pane === 'unused') {
            // 先排完当前一行再放参数，点第一株时同排的其他落点不会被挤到下面。
            const panel = list.querySelector('.jb-inline');
            let last = panel?.previousElementSibling;
            if (last && !s.stage) {
                panel.hidden = true;
                const bottom = last.offsetTop + last.offsetHeight;
                for (let next = panel.nextElementSibling; next; next = next.nextElementSibling) {
                    if (!next.classList.contains('jb-chip')) continue;
                    if (next.offsetTop >= bottom) break;
                    last = next;
                }
                last.after(panel);
                panel.hidden = false;
            }
            mountParams(list.querySelector('.jb-params'), [currentRef()], false);
        }
        batchBar();
        const hint = get('.jb-source-hint');
        if (unused.length) {
            const count = unused.length > 1 ? '等 ' + unused.length + ' 个动作' : '';
            hint.textContent = '「' + unused[0].label + '」' + count + '未编排。';
        } else {
            hint.textContent = jobActionTouchUI() ? '点动作调参数、插入等待或调整顺序。' : '单击调参，拖动排序，按住 Shift 点击可连续多选。';
        }
        const total = blocks().reduce((sum, b) => sum + b.actions.length, 0);
        get('.jb-summary').textContent = `${s.boss ? 'Boss 关' : '普通关'} · ${blocks().length} 块 · ${total} 步`;
        get('.jb-note').textContent = missing ? '有动作已从原链删除，执行时将跳过。'
            : s.follow ? '跟随原三链，修改编排后独立保存。' : '按板块顺序执行。';
        get('.jb-note').classList.toggle('jb-red', missing);
        historyButtons();
        syncSpace();
        if (reveal) {
            const card = get('[aria-current="true"]');
            const target = get('.jb-detail') || (s.multi && get('.jb-chip[aria-pressed="true"]')) || card;
            if (target) target.scrollIntoView({block: 'nearest', inline: 'nearest'});
        }
    }
    function historyButtons() {
        get('[data-jb="undo"]').disabled = !s.past.length;
        get('[data-jb="redo"]').disabled = !s.future.length;
    }
    function snapshot() {
        const { plan, index, step, follow, pane, draft, unused, multi, bulk } = s;
        return clone({ plan, index, step, follow, pane, draft, unused, multi, bulk });
    }
    function record(field, sourceOnly = false) {
        message('');
        if (!field || s.typing !== field) {
            s.past.push(snapshot());
            if (s.past.length > 40) s.past.shift();
            s.future = [];
        }
        s.typing = field;
        if (!sourceOnly) s.follow = false;
        historyButtons();
    }
    function travel(from, to) {
        if (!from.length) return;
        to.push(snapshot());
        Object.assign(s, from.pop());
        s.typing = null;
        readCatalog();
        render(true);
    }
    function insert(i, copy) {
        const b = copy ? clone(copy) : {
            enabled: true, loop: false, rule: 'count', count: 3, seconds: 30, clock: 'local',
            cut: 'round', gap: 0, actions: []
        };
        let n = blocks().length + 1;
        while (blocks().some(item => item.id === 'block-' + n)) n++;
        b.id = 'block-' + n;
        b.name = copy ? title(copy, i - 1) + ' 副本' : '板块 ' + num(i);
        blocks().splice(i, 0, b);
        s.index = i;
        s.pane = 'block';
    }
    function reorder(kind, cmd) {
        const isStep = kind === 'step';
        const arr = isStep ? active().actions : blocks();
        const key = isStep ? 'step' : 'index';
        const i = s[key];
        if (cmd === 'del' && arr.length === 1 && !isStep) return;
        record();
        if (cmd === 'del') {
            arr.splice(i, 1);
            s[key] = Math.min(i, arr.length - 1);
            s.pane = '';
            if (!isStep && s.plan.end.type === 'jump' && !blocks().some(b => b.id === s.plan.end.to)) {
                s.plan.end.to = '';
                s.index = blocks().length - 1;
                s.pane = 'end';
            }
        } else if (cmd === 'copy') {
            if (!isStep) insert(i + 1, active());
            else {
                arr.splice(i + 1, 0, clone(arr[i]));
                s.step++;
            }
        } else {
            const j = cmd === 'up' ? i - 1 : i + 1;
            if (j < 0 || j >= arr.length) return;
            arr.splice(j, 0, arr.splice(i, 1)[0]);
            s[key] = j;
        }
    }
    function hasEdits() {
        // 旧作业试调后改回原值，继续跟随原三链。显式恢复则要清掉已有自定义标记。
        return s.draft.dirty.length > 0 || (s.follow ? !s.originalFollow : JSON.stringify(s.plan) !== s.originalPlan);
    }
    function switchPrompt(next) {
        const show = !!next;
        s.prompt = next;
        get('.jb-proceed').hidden = !show;
        get('.jb-foot').hidden = show;
        get('.jb-scroll').inert = show;
        get('.jb-batch').inert = show;
        get(show ? '[data-jb="stay"]' : '[data-jb="back"]').focus({ preventScroll: true });
    }
    function navigate(next) {
        if (s.prompt || s.picks || !validInput()) return;
        if (hasEdits()) return switchPrompt(next);
        close(true);
        next();
    }
    function apply(next) {
        flushInput();
        if (!validInput()) return;
        if (s.table !== jobTables[currentTable] || jobIsBossBoard() !== s.boss || jobCurrentBoard() !== s.board) {
            message('当前阵容表或棋盘已切换，请取消后重新打开。');
            return;
        }
        const e = s.plan.end, changed = hasEdits();
        if (changed && e.type === 'jump' && !blocks().some(b => b.id === e.to)) {
            s.multi = null;
            s.index = blocks().length - 1;
            s.pane = 'end';
            render(true);
            message('请选择收尾跳转的目标板块。');
            return;
        }
        const { table, boss, plan, board, draft } = s;
        const follow = s.follow || (s.originalFollow && JSON.stringify(plan) === JSON.stringify(originalChains()));
        if (changed) {
            blocks().forEach((b, i) => { b.name = title(b, i); });
            if (typeof jobUndoRecord === 'function') jobUndoRecord();
            if (draft.dirty.length) jobCommitBlockDraft(table, board, boss, draft, follow ? null : plan);
            jobSetBlockPlan(table, boss, follow ? null : plan, board);
            if (draft.boardChanged) jobSaveCurrentBoard();
        }
        close(typeof next === 'function');
        if (changed) {
            jobRenderSeqChains();
            if (draft.dirty.length) jobRenderCurrentBoard();
            if (typeof jobRenderEndParams === 'function') jobRenderEndParams();
            if (typeof updatePreview === 'function') updatePreview();
            jobSaveLocal();
            const text = (boss ? 'Boss 关' : '普通关') + (follow ? '已应用三链修改' : '已应用 ' + plan.blocks.length + ' 个板块')
                + '，保存作业集后才会用于执行。';
            setStatus(text);
            // 桌面没有手机的状态浮条，回到棋盘后在作业集工具栏显示结果。
            const status = document.getElementById('jobStatus');
            if (next === 'apply' && status && !document.body.classList.contains('m-app')) {
                status.style.color = '#22a65e';
                status.textContent = text;
            }
        }
        if (next === 'save') return jobSave();
        if (typeof next === 'function') return next();
    }
    function onClick(event) {
        if (!s) return;
        if (!s.stage && event.target === root) return back();
        const btn = event.target.closest('[data-jb]');
        if (!btn || btn.disabled) return;
        const { jb: cmd, val } = btn.dataset;
        if (cmd === 'back') return back();
        if (s.prompt) {
            const next = s.prompt;
            switchPrompt(false);
            if (cmd === 'apply-switch') apply(next);
            return;
        }
        if (cmd === 'cancel-pick') return closePicker();
        if (cmd === 'new' && !s.picks?.length) return newAction(val);
        if (cmd === 'pick' || cmd === 'unpick') {
            if (cmd === 'pick') s.picks.push(Number(btn.dataset.pos));
            else s.picks.pop();
            return pickCount();
        }
        if (s.picks && cmd !== 'add-picked') {
            if (s.picks.length) {
                get('.jb-picker').scrollIntoView({block:'nearest'});
                return message('请添加选中的动作，或点选择框右上角的 × 放弃选择。');
            }
            closePicker();
        }
        if (cmd === 'cancel') return close();
        if (cmd === 'undo') return travel(s.past, s.future);
        if (cmd === 'redo') return travel(s.future, s.past);
        if (cmd === 'apply' || cmd === 'save') return apply(cmd);
        if (!validInput()) return;
        if (cmd === 'multi' || cmd === 'clear') {
            s.multi = cmd === 'clear' || !s.multi ? [] : null;
            s.bulk = false;
            s.pane = '';
            return render();
        }
        const row = btn.closest('[data-i]');
        if (cmd === 'step' && (s.multi || event.shiftKey)) {
            return selectSteps(Number(row.dataset.i), Number(btn.dataset.step), event.shiftKey);
        }
        if (s.multi && cmd !== 'restore') {
            if (cmd === 'params') { s.bulk = !s.bulk; return batchBar(); }
            if (cmd === 'group') return toggleGroup();
            if (cmd === 'batch-up' || cmd === 'batch-down') return nudgeBatch(cmd === 'batch-up' ? -1 : 1);
            if (cmd === 'select-all') return selectSteps(Number(row.dataset.i));
            return;
        }
        if (cmd === 'remove-source' || cmd === 'keep') {
            get('.jb-confirm').hidden = cmd === 'keep';
            return;
        }
        if (['earlier','later','wait','confirm-remove'].includes(cmd)) return editSource(cmd);
        const same = row && s.index === Number(row.dataset.i);
        if (row) s.index = Number(row.dataset.i);
        if (cmd === 'add-step') {
            if (!same || s.pane) {
                s.pane = '';
                s.step = -1;
                render();
            }
            return openPicker();
        }
        if (cmd === 'add-picked') {
            record();
            for (const i of s.picks) active().actions.push({ ref: s.catalog[i].ref, freq: 'all', every: 1 });
            closePicker();
            s.pane = '';
        } else if (cmd === 'unused') {
            s.pane = s.pane === 'unused' && s.unused === btn.dataset.ref ? '' : 'unused';
            s.unused = btn.dataset.ref;
        } else if (cmd === 'fold') {
            s.pane = '';
        } else if (['block', 'step', 'end'].includes(cmd)) {
            const j = Number(btn.dataset.step);
            const collapse = same && s.pane === cmd && (cmd !== 'step' || j === s.step);
            s.pane = collapse ? '' : cmd;
            s.step = cmd === 'step' ? j : -1;
        } else if (cmd === 'restore') {
            record();
            s.plan = originalChains();
            s.multi = null;
            s.follow = true;
            s.index = 0;
            s.pane = '';
        } else if (cmd === 'mode' || cmd === 'cut') {
            const current = cmd === 'cut' ? active().cut : !active().enabled ? 'skip' : active().loop ? 'loop' : 'once';
            if (val === current) return;
            record();
            if (cmd === 'cut') active().cut = val;
            else {
                active().enabled = val !== 'skip';
                if (active().enabled) active().loop = val === 'loop';
            }
        } else if (cmd === 'insert' || cmd === 'append') {
            record();
            insert(cmd === 'append' ? blocks().length : s.index + 1);
        } else if (/^(block|step)-(up|down|copy|del)$/.test(cmd)) {
            reorder(...cmd.split('-'));
        } else return;
        render(true);
        if (cmd === 'restore') message('已恢复三链预览，应用后重新跟随原链。');
    }

    function validInput() {
        const invalid = get('.jb-flow input:invalid');
        if (!invalid) return true;
        // 部分 WebView 不显示浏览器的原生校验气泡。
        message(invalid.validationMessage || '请先修正标红的输入项。');
        invalid.reportValidity();
        return false;
    }
    function onField(event) {
        // Esc 或系统返回会先结束编排，移除仍聚焦的输入框时浏览器才补发 change。
        if (!s) return;
        const el = event.target;
        if (el.classList.contains('jb-search')) {
            if (event.type === 'input') pickList();
            return;
        }
        const path = el.dataset.field;
        if (!path) return;
        const select = el.tagName === 'SELECT';
        if (select && event.type === 'input') return;
        if (!select && event.type === 'change') {
            s.typing = null;
            if (el.checkValidity()) syncSpace();
            return;
        }
        if (!el.checkValidity()) return;
        if (select && !validInput()) { render(true); return; }
        if (path === 'chain') return editSource('chain', el.value);
        if (path === 'move' || path === 'assign' || path === 'batch-move') {
            const dest = blocks().findIndex(b => b.id === el.value);
            if (dest < 0) return;
            const from = path === 'assign' ? { unusedRef: s.unused } : { steps: s.multi || [{ i: s.index, j: s.step }] };
            return moveSteps(from, dest, blocks()[dest].actions.length);
        }
        const [kind, key] = path.split('.');
        const owner = kind === 'block' ? active() : kind === 'step' ? action() : s.plan.end;
        const value = el.type === 'number' ? el.valueAsNumber : el.value;
        if (owner[key] === value) return;
        record(select ? null : el);
        owner[key] = value;
        if (select) {
            if (path === 'end.type' && value === 'jump' && !blocks().some(b => b.id === owner.to)) {
                owner.to = blocks()[0].id;
            }
            render(true);
            return;
        }
        // 连续打字时不重建输入框，保留光标与安卓输入法。
        const row = get('[aria-current="true"]');
        if (kind === 'block') {
            row.querySelector('.jb-title b').textContent = title(active(), s.index);
            row.querySelector('.jb-title small span').textContent = summary(active());
            row.dataset.skip = String(jobBlockSkipped(active()));
            row.querySelector('[data-hint]').textContent = blockHint(active());
        } else if (kind === 'step') {
            const badge = row.querySelector('.jb-chip[aria-pressed="true"] small');
            if (badge) badge.textContent = '每' + value + '轮';
            const tip = row.querySelector('[data-step-tip]');
            if (tip) tip.textContent = frequencyHint(active(), action());
        }
        get('.jb-end span').textContent = endText();
        get('.jb-note').textContent = '按板块顺序执行。';
    }

    function close(keepStage = false) {
        const { trigger, stage } = s;
        window.removeEventListener('keydown', onKey, true);
        root.classList.remove('open');
        s = null;
        if (stage) stage.endEdit(keepStage);
        else root.replaceChildren();
        if (!keepStage) trigger?.focus({ preventScroll: true });
    }
    function back() {
        // 选择器和切换确认有自己的返回层。展开的板块设置属于编辑器本身。
        if (s.prompt) return switchPrompt(false);
        if (s.picks) return closePicker();
        return apply('apply');
    }
    // 参数控件由 change 提交，Esc、手机返回和直接刷新可能早于浏览器自动失焦。
    function flushInput() {
        const el = document.activeElement;
        if (el?.closest?.('#jobBlockEditor .jb-params')) el.blur();
    }
    // 在 29 的 pagehide 写缓存前应用已编辑的板块。切到后台或取消离开时不触发。
    window.addEventListener('pagehide', () => {
        if (s) flushInput();
        if (s && hasEdits()) apply('apply');
    }, true);
    function onKey(e) {
        if (s.stage && !s.picks && !s.prompt && (e.key === 'Tab'
            || (e.key !== 'Escape' && e.target.closest?.('.sq-right,.orb-bar,#seqToggle')))) return;
        e.stopPropagation();
        if (e.key === 'Escape') {
            e.preventDefault();
            if (!e.repeat) back();
        } else if (e.key === 'Tab') {
            const panel = get(s.prompt ? '.jb-proceed' : s.picks ? '.jb-picker' : '.jb-work');
            const controls = panel.querySelectorAll('button:not(:disabled),input,select');
            const first = controls[0], last = controls[controls.length - 1];
            if (e.target === (e.shiftKey ? first : last) || !panel.contains(e.target)) {
                e.preventDefault();
                (e.shiftKey ? last : first).focus();
            }
        } else if (!s.picks && !s.prompt && (e.ctrlKey || e.metaKey) && !e.target.matches('input,select')) {
            if (['z', 'y'].includes(e.key.toLowerCase())) {
                e.preventDefault();
                if (e.shiftKey || e.key.toLowerCase() === 'y') travel(s.future, s.past);
                else travel(s.past, s.future);
            }
        }
    }

    window.jobOpenBlockEditor = function (section) {
        if (s) return;
        const table = jobTables[currentTable], board = jobCurrentBoard(), boss = jobIsBossBoard();
        if (!table || !board) return;
        const stage = jobFrontendIsOrganic() ? window.obOrbit : null;
        s = {
            stage, table, board, boss, draft: jobCreateBlockDraft(table, board, boss),
            multi: null, bulk: false, unused: null,
            plan: jobBlockPlan(table, board, boss), follow: !jobHasBlockPlan(table, boss),
            index: 0, step: -1, pane: '', past: [], future: [], trigger: document.activeElement
        };
        readCatalog();
        s.originalPlan = JSON.stringify(s.plan);
        s.originalFollow = s.follow;
        if (!root) {
            root = document.getElementById('jobBlockEditor');
            if (!root) {
                root = document.createElement('div');
                root.id = 'jobBlockEditor';
                document.body.appendChild(root);
            }
            root.setAttribute('role', stage ? 'region' : 'dialog');
            if (!stage) root.setAttribute('aria-modal', 'true');
            root.setAttribute('aria-label', '种植顺序');
            root.addEventListener('click', onClick);
            root.addEventListener('input', onField);
            root.addEventListener('change', onField);
            for (const event of ['dragstart','dragover','drop','dragend']) root.addEventListener(event, dragStep);
        }
        root.innerHTML = `<div class="jb-shell">
            <div class="jb-work">
                <div class="jb-head jb-row">
                    <div class="jb-heading"><h2>种植顺序</h2><div class="jb-summary"></div></div>
                    ${button('multi','多选','chain','jb-toggle')}
                    ${button('undo','撤销','undo','jb-icon-only')}
                    ${button('redo','重做','redo','jb-icon-only')}
                    ${button('back','关闭','close','jb-icon-only')}
                </div>
                <div class="jb-batch" hidden></div>
                <div class="jb-scroll">
                    <div class="jb-source">
                        <span>${stage ? '' : '<b>' + esc(table.label || '表 ' + (currentTable + 1)) + '</b> · '}<span class="jb-source-hint"></span></span>
                    </div>
                    <div class="jb-flow"></div>
                </div>
                <div class="jb-msg" role="status" hidden></div>
                <div class="jb-proceed" hidden>
                    <b>先应用当前改动，再切换表或关别？</b>
                    ${button('stay','留在本页')}${button('apply-switch','应用并切换','done','jb-main')}
                </div>
                <div class="jb-foot jb-row">
                    ${button('restore','恢复三链','undo')}
                    <div class="jb-notes">
                        <span class="jb-note"></span>
                        <span>关闭自动应用到草稿，保存作业集后才会用于执行。</span>
                    </div>
                    ${button('cancel','取消')}${button('apply','仅应用')}${button('save','应用并保存','done','jb-main')}
                </div>
            </div>
            <div class="jb-picker" hidden></div>
        </div>`;
        if (stage) stage.beginEdit(root, { navigate, back, pick: pickFromSpace, plan: s.plan });
        root.classList.add('open');
        if (section === 'end') {
            s.index = blocks().length - 1;
            s.pane = 'end';
        }
        render(section === 'end');
        get('[data-jb="back"]').focus({ preventScroll: true });
        window.addEventListener('keydown', onKey, true);
    };
})();

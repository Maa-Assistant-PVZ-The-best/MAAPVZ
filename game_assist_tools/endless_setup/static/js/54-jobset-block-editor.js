// 板块只编排原链动作的引用。关闭时一次应用到当前表，显式取消才放弃本次修改。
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
            ${button(prefix + '-del', '删除' + what, 'del', 'jb-red', prefix === 'block' && total === 1)}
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
    function stepPanel(b) {
        const a = action(), entry = s.lookup.get(a.ref);
        const label = entry ? sources[entry.source] + ' · ' + entry.label : '原链动作已删除，执行时会跳过。';
        let fields = field('执行频率', 'step.freq', a.freq, { all: '每一轮', first: '仅第一轮', every: '每 N 轮' });
        if (a.freq === 'every') fields += field('间隔轮数 N', 'step.every', a.every, null, 1, true);
        if (blocks().length > 1) fields += field('移到其他板块', 'move', '', targets(false));
        return `<div class="jb-detail">
            <div class="jb-name-row"><strong>${esc(label)}</strong>${ops('step', s.step, b.actions.length)}</div>
            <div class="jb-fields">${fields}</div>
            <div class="jb-row"><span class="jb-tip" data-step-tip>${frequencyHint(b, a)}</span>
                ${button('fold','完成','done','jb-main')}</div></div>`;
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
        if (!img) return icon(seg.action === 'wait' ? 'clock' : 'star');
        return `<span class="jb-art" data-img="${esc(img)}"></span>`;
    }
    function mountImages(scope) {
        scope.querySelectorAll('.jb-art').forEach(el => {
            jobAppendIconImg(el, el.dataset.img, { size: 24, fallbackText: '◇' });
        });
    }
    function stepChip(a, i, j) {
        const entry = s.lookup.get(a.ref);
        const selected = s.pane === 'step' && s.index === i && s.step === j;
        const freq = !blocks()[i].loop ? '' : a.freq === 'first' ? '首轮' : a.freq === 'every' ? '每' + a.every + '轮' : '';
        return `<button type="button" class="jb-chip" data-jb="step" data-step="${j}" aria-pressed="${selected}">
            ${entry ? art(entry) + '<span>' + esc(entry.label) + '</span>' : '<span class="jb-red">动作已删除</span>'}
            ${freq && `<small>${esc(freq)}</small>`}</button>`;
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
                <button type="button" class="jb-title" data-jb="block" aria-expanded="${editing}">
                    <b>${esc(title(b,i))}</b>
                    <small>${icon(b.loop && b.enabled ? 'loop' : 'next')}<span>${esc(summary(b))}</span></small>
                </button>
                ${button('add-step', '添加动作', 'plus', 'jb-mini')}
                ${button('block', editing ? '收起' : '设置', editing ? 'up' : 'edit', 'jb-mini', false, `aria-expanded="${editing}"`)}
            </div>
            <div class="jb-chips">${chips || button('add-step', '从原链添加动作', 'plus', 'jb-empty')}</div>
            ${notice ? `<p class="jb-notice">${notice}</p>` : ''}
            ${editing ? blockPanel(b, i) : selected && s.pane === 'step' ? stepPanel(b) : ''}
            ${last ? `<button type="button" class="jb-end" data-jb="end" aria-expanded="${s.pane === 'end'}">
                ${icon('flag')}<b>收尾处理</b><span>${esc(endText())}</span>${icon(s.pane === 'end' ? 'up' : 'edit')}</button>
                ${s.pane === 'end' ? endPanel() : ''}` : ''}
        </article>`;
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
                const unused = s.usedRefs.has(entry.ref) ? '' : ' · 未编排';
                items.push(`<button type="button" data-jb="pick" data-pos="${i}">
                    ${art(entry)}<span>${esc(entry.label)}${unused}</span><small></small>${icon('plus')}</button>`);
            });
            if (items.length) groups.push(`<h4>${name} · ${items.length}</h4>${items.join('')}`);
        }
        pane.innerHTML = groups.join('') || `<p class="jb-tip">${search ? '没有匹配的动作。' : '原链还没有动作。请先在棋盘落子，或在顺序页添加通用动作。'}</p>`;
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
        const submit = get('[data-jb="add-picked"]');
        submit.disabled = !s.picks.length;
        submit.querySelector('span').textContent = '添加 ' + s.picks.length + ' 个动作';
    }
    function openPicker() {
        s.picks = [];
        get('.jb-work').inert = true;
        const panel = get('.jb-picker');
        panel.hidden = false;
        panel.innerHTML = `<div class="jb-row"><h3>加入「${esc(title(active(), s.index))}」</h3>${button('cancel-pick','返回','close','jb-icon-only')}</div>
            <input class="jb-search" type="search" aria-label="查找原链动作" placeholder="搜索动作名或坐标">
            <p class="jb-tip">按点选顺序追加到末尾，重复点选可添加多次。</p>
            <div class="jb-list"></div>
            <div class="jb-row">${button('unpick','撤回上一步','undo')}${button('add-picked','添加动作','plus','jb-main')}</div>`;
        pickList();
        get('[data-jb="cancel-pick"]').focus();
    }
    function closePicker() {
        s.picks = null;
        get('.jb-work').inert = false;
        get('.jb-picker').hidden = true;
        get('.jb-picker').innerHTML = '';
        get(`[data-i="${s.index}"] [data-jb="add-step"]`)?.focus({preventScroll:true});
    }

    function pickFromSpace(i, j) {
        if (!s || s.picks || s.prompt || !blocks()[i] || !validInput()) return;
        s.index = i;
        s.step = Number.isInteger(j) && blocks()[i].actions[j] ? j : -1;
        s.pane = s.step < 0 ? 'block' : 'step';
        render(true);
    }
    function syncSpace() {
        s.stage?.showPlan(s.plan, s.catalog, s.follow, s.pane ? s.index : -1, s.step);
    }
    function message(text) {
        const msg = get('.jb-msg');
        msg.hidden = !text;
        msg.textContent = text;
    }
    function render(reveal = false) {
        if (s.pane !== 'step') s.step = -1;
        message('');
        const list = get('.jb-flow');
        list.innerHTML = blocks().map(card).join('') + button('append', '添加板块', 'plus', 'jb-add');
        mountImages(list);
        s.usedRefs = new Set(blocks().flatMap(b => b.actions.map(a => a.ref)));
        const missing = [...s.usedRefs].some(ref => !s.lookup.has(ref));
        const unused = s.catalog.filter(entry => !s.usedRefs.has(entry.ref));
        const hint = get('.jb-source-hint');
        if (unused.length) {
            const count = unused.length > 1 ? '等 ' + unused.length + ' 个动作' : '';
            hint.textContent = '「' + unused[0].label + '」' + count + '未编排。点目标板块的「添加动作」选入。';
        } else {
            hint.textContent = '在动作来源编辑参数，在下方板块调整执行顺序。' + (s.stage ? '' : '换表或切关请先回棋盘。');
        }
        const total = blocks().reduce((sum, b) => sum + b.actions.length, 0);
        get('.jb-summary').textContent = `${s.boss ? 'Boss 关' : '普通关'} · ${blocks().length} 块 · ${total} 步`;
        get('.jb-note').textContent = missing ? '有动作已从原链删除，执行时将跳过。'
            : s.follow ? '跟随原三链，修改编排后独立保存。' : '自由编排中。新动作可从原链添加。';
        get('.jb-note').classList.toggle('jb-red', missing);
        historyButtons();
        syncSpace();
        if (reveal) {
            const card = get('[aria-current="true"]');
            const target = card?.querySelector('.jb-detail') || card;
            if (target) target.scrollIntoView({block: 'nearest', inline: 'nearest'});
        }
    }
    function historyButtons() {
        get('[data-jb="undo"]').disabled = !s.past.length;
        get('[data-jb="redo"]').disabled = !s.future.length;
    }
    function snapshot() {
        const { plan, index, step, follow, pane } = s;
        return clone({ plan, index, step, follow, pane });
    }
    function record(field) {
        message('');
        if (!field || s.typing !== field) {
            s.past.push(snapshot());
            if (s.past.length > 40) s.past.shift();
            s.future = [];
        }
        s.typing = field;
        s.follow = false;
        historyButtons();
    }
    function travel(from, to) {
        if (!from.length) return;
        to.push(snapshot());
        Object.assign(s, from.pop());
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
        return s.follow ? !s.originalFollow : JSON.stringify(s.plan) !== s.originalPlan;
    }
    function sourcePrompt(next) {
        const show = !!next;
        s.prompt = next;
        get('.jb-proceed b').textContent = next === 'sources'
            ? '先应用当前改动，再打开动作来源？' : '先应用当前改动，再切换视图？';
        get('.jb-proceed').hidden = !show;
        get('.jb-foot').hidden = show;
        get('.jb-scroll').inert = show;
        get(show ? '[data-jb="stay"]' : '[data-jb="sources"]').focus({ preventScroll: true });
    }
    function navigate(next) {
        if (s.prompt || s.picks || !validInput()) return;
        if (hasEdits()) return sourcePrompt(next);
        close(true);
        if (typeof next === 'function') next();
        else window.jobOpenBlockSources();
    }
    function apply(next) {
        if (!validInput()) return;
        if (s.table !== jobTables[currentTable] || jobIsBossBoard() !== s.boss || jobCurrentBoard() !== s.board) {
            message('当前阵容表或棋盘已切换，请取消后重新打开。');
            return;
        }
        const e = s.plan.end, changed = hasEdits();
        if (changed && e.type === 'jump' && !blocks().some(b => b.id === e.to)) {
            s.index = blocks().length - 1;
            s.pane = 'end';
            render(true);
            message('请选择收尾跳转的目标板块。');
            return;
        }
        const { table, boss, plan, follow, board } = s;
        if (changed) {
            blocks().forEach((b, i) => { b.name = title(b, i); });
            if (typeof jobUndoRecord === 'function') jobUndoRecord();
            jobSetBlockPlan(table, boss, follow ? null : plan, board);
        }
        close(next === 'sources' || typeof next === 'function');
        if (changed) {
            jobRenderSeqChains();
            if (typeof jobRenderEndParams === 'function') jobRenderEndParams();
            if (typeof updatePreview === 'function') updatePreview();
            jobSaveLocal();
            const text = (boss ? 'Boss 关' : '普通关') + (follow ? '已恢复跟随原三链' : '已应用 ' + plan.blocks.length + ' 个板块')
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
        if (next === 'sources') window.jobOpenBlockSources();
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
            sourcePrompt(false);
            if (cmd === 'apply-sources') apply(next);
            return;
        }
        if (cmd === 'cancel') return close();
        if (cmd === 'cancel-pick') return closePicker();
        if (cmd === 'pick' || cmd === 'unpick') {
            if (cmd === 'pick') s.picks.push(Number(btn.dataset.pos));
            else s.picks.pop();
            return pickCount();
        }
        if (cmd === 'undo') return travel(s.past, s.future);
        if (cmd === 'redo') return travel(s.future, s.past);
        if (cmd === 'apply' || cmd === 'save') return apply(cmd);
        if (cmd === 'sources') return navigate('sources');
        if (!validInput()) return;
        const row = btn.closest('[data-i]');
        const same = row && s.index === Number(row.dataset.i);
        if (row) s.index = Number(row.dataset.i);
        if (cmd === 'add-step') {
            if (!same) {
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
        } else if (cmd === 'fold') {
            s.pane = '';
        } else if (['block', 'step', 'end'].includes(cmd)) {
            const j = Number(btn.dataset.step);
            const collapse = same && s.pane === cmd && (cmd !== 'step' || j === s.step);
            s.pane = collapse ? '' : cmd;
            s.step = cmd === 'step' ? j : -1;
        } else if (cmd === 'restore') {
            record();
            s.plan = jobBlockPlan(s.table, s.board, s.boss, true);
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
        if (path === 'move') {
            const dest = blocks().findIndex(b => b.id === el.value);
            if (dest < 0 || dest === s.index) return;
            record();
            const [step] = active().actions.splice(s.step, 1);
            s.index = dest;
            s.step = active().actions.push(step) - 1;
            render(true);
            return;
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
            row.querySelector('[data-step-tip]').textContent = frequencyHint(active(), action());
        }
        get('.jb-end span').textContent = endText();
        get('.jb-note').textContent = '自由编排中。新动作可从原链添加。';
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
        if (s.prompt) return sourcePrompt(false);
        if (s.picks) return closePicker();
        return apply('apply');
    }
    // 在 29 的 pagehide 写缓存前应用已编辑的板块。切到后台或取消离开时不触发。
    window.addEventListener('pagehide', () => {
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
        const catalog = jobBlockCatalog(table, board, boss);
        const stage = jobFrontendIsOrganic() ? window.obOrbit : null;
        s = {
            stage, table, board, boss, catalog, lookup: new Map(catalog.map(entry => [entry.ref, entry])),
            plan: jobBlockPlan(table, board, boss), follow: !jobHasBlockPlan(table, boss),
            index: 0, step: -1, pane: '', past: [], future: [], trigger: document.activeElement
        };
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
            root.setAttribute('aria-label', '自由编排');
            root.addEventListener('click', onClick);
            root.addEventListener('input', onField);
            root.addEventListener('change', onField);
        }
        root.innerHTML = `<div class="jb-shell">
            <div class="jb-work">
                <div class="jb-head jb-row">
                    <div class="jb-heading"><h2>自由编排</h2><div class="jb-summary"></div></div>
                    ${button('undo','撤销','undo','jb-icon-only')}
                    ${button('redo','重做','redo','jb-icon-only')}
                    ${button('back','关闭','close','jb-icon-only')}
                </div>
                <div class="jb-scroll">
                    <div class="jb-source">
                        ${button('sources','动作来源','chain','jb-toggle')}
                        <span>${stage ? '' : '<b>' + esc(table.label || '表 ' + (currentTable + 1)) + '</b> · '}<span class="jb-source-hint"></span></span>
                    </div>
                    <div class="jb-flow"></div>
                </div>
                <div class="jb-msg" role="status" hidden></div>
                <div class="jb-proceed" hidden>
                    <b>先应用当前改动，再打开动作来源？</b>
                    ${button('stay','留在本页')}${button('apply-sources','应用并打开','done','jb-main')}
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

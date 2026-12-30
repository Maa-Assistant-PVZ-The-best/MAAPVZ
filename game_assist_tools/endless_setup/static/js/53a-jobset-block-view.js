// 种植顺序视图。只读取本次编辑的状态，交互通过 data-jb / data-field 交给 54。
function jobBlockView(s, access) {
    'use strict';
    const { get, blocks, active, action, title, picked, currentRef } = access;

    const rules = {
        count: '跑够指定轮数', time: '计时结束', any: '轮数或时间先到',
        all: '轮数和时间都到', wave: '循环至最后一波（旧版）', forever: '一直循环'
    };
    const ends = { settle: '等待结算', restart: '重开本关', jump: '回到指定链条' };
    const glyph = {
        bricks: 'M4 4h6v2h4V4h6v7H4zM4 14h6v2h4v-2h6v7H4z',
        grip: 'M9 5v.5m6-.5v.5M9 12v.5m6-.5v.5M9 19v.5m6-.5v.5',
        swap: 'M4 8h16l-4-4m4 12H4l4 4',
        launch: 'M4 20l5-2 9-9 2-5-5 2-9 9zM5 8l4 1M15 15l1 4',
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
    const timed = b => ['time', 'any', 'all'].includes(b.rule);
    const counted = b => ['count', 'any', 'all'].includes(b.rule);

    function button(cmd, label, image, cls = '', disabled = false, attrs = '') {
        return `<button type="button" data-jb="${cmd}" class="${cls}" aria-label="${esc(label)}" title="${esc(label)}"
            ${disabled ? 'disabled' : ''} ${attrs}>${image ? icon(image) : ''}<span>${esc(label)}</span></button>`;
    }
    function ops(prefix, i, total) {
        const what = prefix === 'step' ? '动作' : '链条';
        return `<div class="jb-tools">
            ${button(prefix + '-up', '上移', 'up', '', !i)}
            ${button(prefix + '-down', '下移', 'down', '', i === total - 1)}
            ${button(prefix + '-copy', '复制' + what, 'copy')}
            ${button(prefix + '-del', prefix === 'step' ? '移除这步' : '删除链条', 'del', 'jb-red', prefix === 'block' && total === 1)}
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
            button(cmd, label, '', '', false, `data-val="${k}" aria-pressed="${k === value}"`
                + (cmd === 'mode' && k !== 'skip' ? ` data-chain-type="${k}"` : ''))).join('')}</div>`;
    }
    function summary(b) {
        if (jobBlockSkipped(b)) return '跳过';
        const entry = b.enter === 'wave' ? '末波 · ' : '';
        if (!b.loop) return entry + '单次';
        const n = b.count + ' 轮', t = b.seconds + ' 秒';
        return entry + ({ count: n, time: t, any: n + ' 或 ' + t, all: n + ' 且 ' + t }[b.rule] || rules[b.rule]);
    }
    function endText() {
        const e = s.plan.end;
        const i = blocks().findIndex(b => b.id === e.to);
        let msg = ends[e.type];
        if (e.type === 'settle') msg += ' · ' + e.wait + ' 秒';
        if (e.type === 'jump') msg = i < 0 ? '请选择跳转目标' : '回到 ' + num(i) + ' ' + title(blocks()[i], i);
        return (e.before ? '最后一条链前等 ' + e.before + ' 秒 · ' : '') + msg;
    }
    function blockHint(b) {
        if (!b.enabled) return '保留动作，执行时跳过本链。';
        const last = b === blocks()[blocks().length - 1];
        const next = last ? ends[s.plan.end.type] + '。'
            : s.index + 1 === s.wave ? '等待最后一波。' : '执行下一条链。';
        if (!b.loop) return '按顺序执行一次，然后' + next;
        if (jobBlockSkipped(b)) return '轮数为 0，执行时跳过本链。';
        if (b.rule === 'wave' && s.wave >= 0) {
            return s.index > s.wave ? '进入本链时已经是最后一波，将跳过这个旧版循环。'
                : '识别到最后一波时，做完当前动作就进入第 ' + (s.wave + 1) + ' 条链。';
        }
        if (b.rule === 'forever') {
            if (s.wave > s.index) return '持续循环，识别到最后一波后，做完当前动作就进入第 ' + (s.wave + 1) + ' 条链。';
            if (!jobBlockLoopsForever(b, s.lookup)) return '添加动作后，这条链会一直循环到本局结束。';
            return last ? '一直重复这条链，直到本局结束。'
                : '一直重复这条链，直到本局结束。后面的链条不会执行。';
        }
        const rounds = b.count + ' 轮', seconds = b.seconds + ' 秒';
        return {
            count: '跑完 ' + rounds + '后，',
            time: '计时达到 ' + seconds + '后，',
            any: '跑完 ' + rounds + ' 或计时达到 ' + seconds + '，满足其中一个就',
            all: (b.count ? '至少跑完 ' + rounds + '，并且' : '') + '计时达到 ' + seconds + '后，才',
            wave: '检测到最后一波僵尸时，结束循环并'
        }[b.rule] + next;
    }
    function blockPanel(b, i) {
        // 旧循环退出条件原样显示，新作业在目标链选择进入条件。
        const available = { ...rules };
        if (s.boss || b.rule !== 'wave') delete available.wave;
        let fields = s.boss || !b.enabled ? '' : field('进入条件', 'block.enter', b.enter || 'next', {
            next: i ? '上一条执行完' : '开局执行', wave: '识别到最后一波'
        });
        if (b.loop && b.enabled) {
            fields += field('循环结束条件', 'block.rule', b.rule, available)
                + field('每轮之间等待（秒）', 'block.gap', b.gap);
            if (counted(b)) fields += field('循环轮数', 'block.count', b.count, null, 0, true);
            if (timed(b)) fields += field('计时时长（秒）', 'block.seconds', b.seconds, null, .001)
                + field('从何时开始计时', 'block.clock', b.clock, { local: '从本链开始', global: '从本局开始' })
                + `<div>时间到了怎么办${segment('cut', {action:'做完当前动作', round:'跑完这一轮'}, b.cut)}</div>`;
            if (i === blocks().length - 1 && jobBlockLoopsForever(b, s.lookup)) {
                fields += field('开始循环前等待（秒）', 'end.before', s.plan.end.before);
            }
        }
        return `<div class="jb-detail">
            <div class="jb-name-row"><input aria-label="链条名称" data-field="block.name" value="${esc(b.name)}" placeholder="链 ${i + 1}">
                ${ops('block', i, blocks().length)}</div>
            ${segment('mode', { once: '单次', loop: '循环', skip: '跳过' }, !b.enabled ? 'skip' : b.loop ? 'loop' : 'once')}
            ${fields && `<div class="jb-fields">${fields}</div>`}
            ${!jobBlockSkipped(b) && b.enter === 'wave' && b.actions.some(a => s.lookup.has(a.ref)) ? `<div class="jb-tip">${s.wave >= 0 && i > s.wave
                ? '本局只识别一次末波，前面的末波链执行后按顺序进入本链。'
                : '识别到最后一波时，做完当前动作就进入本链。提前到达这里会等待最后一波。'}</div>` : ''}
            <div class="jb-tip" data-hint>${blockHint(b)}</div>
            <div class="jb-row">${button('insert','在此后插入','plus')}${button('fold','完成','done','jb-main')}</div>
        </div>`;
    }
    function endPanel() {
        const e = s.plan.end;
        let fields = field('最后一条链执行前等待（秒）', 'end.before', e.before)
            + field('最后一条链执行后', 'end.type', e.type, ends);
        if (e.type === 'settle') fields += field('结算超时（秒）', 'end.wait', e.wait);
        if (e.type === 'jump') fields += field('回到链条', 'end.to', e.to, targets(true));
        const tips = {
            restart: '重开次数与换表规则沿用当前阵容表的设置。',
            settle: '最后一条链执行完后，等待本局结算。',
            jump: '回跳重置链条轮数和计时，本局计时继续。' + (s.wave >= 0 ? '已触发的末波不会再次打断动作。' : '')
                + '若跳转后整轮都没有动作可执行，会自动等待结算。'
        };
        return `<div class="jb-detail"><div class="jb-fields">${fields}</div><div class="jb-row">
            <p class="jb-tip">${tips[e.type]}</p>${button('fold','完成','done','jb-main')}</div></div>`;
    }
    function targets(includeCurrent) {
        const opts = { '': includeCurrent ? '请选择链条' : '选择目标链条' };
        blocks().forEach((b, i) => { if (includeCurrent || i !== s.index) opts[b.id] = num(i) + ' ' + title(b, i) + (jobBlockSkipped(b) ? '（跳过）' : ''); });
        return opts;
    }
    function frequencyBadge(a) {
        if (a.freq === 'first') return '只在第 1 轮';
        if (a.freq === 'every') return a.every === 1 ? '每轮' : '每 ' + a.every + ' 轮一次';
        return '';
    }
    function frequencyHint(b, a) {
        if (jobBlockSkipped(b)) return '这条链会被跳过，里面的动作都不会执行。';
        if (a.freq !== 'every') return '';
        const n = a.every;
        // “轮数和时间都到”可能跑过设定轮数，只有 count 和 any 能确定最多跑几轮。
        const limit = ['count', 'any'].includes(b.rule) ? b.count : Infinity;
        if (n > limit) return '这条链最多跑 ' + limit + ' 轮，跑不到第 ' + n + ' 轮，这一步不会执行。';
        if (n === 1) return '填 1 就是每轮都执行。';
        const rounds = [n, 2 * n, 3 * n].filter(r => r <= limit && Number.isSafeInteger(r));
        const more = 4 * n <= limit ? '…' : '';
        return '这条链跑到第 ' + rounds.join('、') + more + ' 轮时才执行这一步，其他轮跳过。';
    }
    function stepPanel(b) {
        const a = b && action(), ref = currentRef(), entry = s.lookup.get(ref);
        const count = s.uses.get(ref) || 0;
        const shared = count > 1 ? `<span class="jb-shared">参数同步到 ${count} 处</span>` : '';
        const hint = a && b.loop && frequencyHint(b, a);
        let fields = '';
        if (a) {
            if (b.loop) {
                fields += `<div class="jb-frequency">
                    ${field('附带动作', 'step.freq', a.freq, { all: '每轮都执行', first: '只在第 1 轮', every: '每几轮执行一次' })}
                    <button type="button" data-jb="frequency-help" aria-label="附带动作说明" title="附带动作说明"
                        aria-controls="jb-frequency-help" aria-expanded="false"><span class="sc-help">?</span></button>
                </div>`;
                if (a.freq === 'every') fields += field('每几轮一次？', 'step.every', a.every, null, 1, true);
            }
            if (blocks().length > 1) fields += field('移到其他链条', 'move', '', targets(false));
        } else fields = field('加入执行链条', 'assign', '', targets(true));
        const remove = entry && a ? button('remove-source', entry.seg.type === 'action' ? '彻底删除' : '从棋盘删除', 'del', 'jb-red') : '';
        return `<div class="jb-detail jb-inline">
            <div class="jb-name-row"><strong><span data-caption>${esc(entry?.label || '动作已删除')}</span>${shared}</strong>
                ${a ? ops('step', s.step, b.actions.length) : ''}</div>
            ${entry ? '<div class="jb-params"></div>' : ''}
            ${fields && `<div class="jb-fields">${fields}</div>`}
            ${a && b.loop ? `<div id="jb-frequency-help" class="jb-tip" hidden>
                这条链跑一遍算一轮。这里的设置只影响当前这一步。<br>
                比如，补种选「每轮都执行」，喂豆选「每几轮执行一次」并填 3。<strong>每执行 3 轮，就喂豆一次。</strong>
                也就是每轮都补种，只在第 3、6、9…轮喂豆。
            </div>` : ''}
            ${hint ? `<span class="jb-tip" data-step-tip aria-live="polite">${hint}</span>` : ''}
            <div class="jb-row jb-confirm" hidden><span>删除此动作和所有执行位置？</span>
                ${button('keep','保留')}${button('confirm-remove','确认删除','del','jb-red')}</div>
            <div class="jb-row jb-finish">${remove}
                ${entry && a ? button('wait','插入等待','clock') : ''}
                ${button('fold','完成','done','jb-main')}</div></div>`;
    }

    // 仅描述积木外观。新增通用动作默认沿用动作清单中的名称、图标和参数。
    const faces = {
        form: { kind: 'skill', icon: 'swap' },
        missile: { kind: 'skill', icon: 'launch' },
        custom: { kind: 'skill', icon: 'edit' },
        wait: { kind: 'time', icon: 'clock' },
        timed_wave: { kind: 'time', icon: 'clock' }
    };
    function face(seg) {
        if (!seg) return { kind: 'missing' };
        if (seg.type === 'plant') return { kind: 'plant' };
        if (seg.type !== 'action') return { kind: 'board' };
        return faces[seg.action] || { kind: 'action' };
    }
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
        if (!img) return icon(face(seg).icon || 'chain');
        return `<span class="jb-art" data-img="${esc(img)}"></span>`;
    }
    function mountImages(scope) {
        scope.querySelectorAll('.jb-art').forEach(el => {
            jobAppendIconImg(el, el.dataset.img, { size: 24, fallbackText: '◇' });
        });
    }
    function chipLabel(entry, position) {
        const seg = entry.seg;
        let text = entry.label;
        if (seg.type !== 'action' && seg.times > 1) text += ' ×' + seg.times;
        if (position?.noint ?? seg.noint) text += ' · 无间隔';
        return text;
    }
    const deleteUnusedLabel = entry => (entry.seg.type === 'action' ? '删除' : '从棋盘删除') + '「' + entry.label + '」';
    const checkLabel = (entry, step) => '第 ' + (step + 1) + ' 步 · ' + (entry?.label || '动作已删除');
    function stepChip(a, i, j) {
        const entry = s.lookup.get(a.ref);
        const block = blocks()[i];
        const selected = !block ? s.pane === 'unused' && s.unused === a.ref
            : s.multi ? picked(i,j) : s.pane === 'step' && s.index === i && s.step === j;
        const freq = block?.loop ? frequencyBadge(a) : '';
        let chip = `<button type="button" class="jb-chip jb-piece" data-kind="${face(entry?.seg).kind}"
            data-ref="${esc(a.ref)}" data-jb="${block ? 'step' : 'unused'}"
            draggable="${!s.multi || selected}" data-step="${j}" aria-pressed="${selected}">
            ${icon('grip')}
            ${block ? `<span class="jb-order">${num(j)}</span>` : ''}
            ${entry ? art(entry) + '<span class="jb-label">' + esc(chipLabel(entry, a)) + '</span>' : '<span>动作已删除</span>'}
            ${freq && `<small>${esc(freq)}</small>`}</button>`;
        if (block) {
            const checked = !!picked(i, j);
            const check = `<button type="button" class="jb-check" data-step="${j}" data-jb="check"
                role="checkbox" aria-checked="${checked}" aria-label="${esc(checkLabel(entry, j))}"
                title="${checked ? '取消选择' : '多选动作'}"><span>${checked ? icon('done') : ''}</span></button>`;
            chip = `<div class="jb-step-row">${chip}${check}</div>`;
        } else {
            const remove = button('delete-unused', deleteUnusedLabel(entry), 'del', 'jb-icon-only jb-red', false, `data-ref="${esc(a.ref)}"`);
            chip = `<div class="jb-unused-item">${chip}${remove}</div>`;
        }
        return chip + (selected && !s.multi ? stepPanel(block) : '');
    }
    function card(b, i) {
        const selected = i === s.index;
        const editing = selected && s.pane === 'block';
        const last = i === blocks().length - 1;
        const type = jobBlockType(b);
        const symbol = { once: 'next', loop: 'loop', wave: 'flag' }[type];
        const chips = b.actions.map((a, j) => stepChip(a, i, j)).join('');
        const empty = !b.actions.some(a => s.lookup.has(a.ref));
        let notice = '';
        if (b.enabled && b.loop && b.rule === 'wave' && s.wave >= 0 && i > s.wave) {
            if (!editing) notice = '到达本链时已是最后一波，将跳过这个旧版循环。';
        } else if (empty) notice = b.enabled && b.loop && b.rule === 'wave'
            ? '没有动作，仍会等到最后一波出现。' : '没有可执行的动作，将跳过本链。';
        else if (!last && !editing && jobBlockLoopsForever(b, s.lookup)) notice = s.wave > i
            ? '识别到最后一波时，做完当前动作就进入第 ' + (s.wave + 1) + ' 条链。'
            : '这条链会一直循环，后面的链条不会执行。';
        return `<article class="jb-card" data-i="${i}" data-chain-type="${type}" data-skip="${jobBlockSkipped(b)}" aria-current="${selected}">
            <div class="jb-row jb-top">
                <span class="jb-num">${num(i)}</span>
                <button type="button" class="jb-title" data-jb="${s.multi ? 'select-all' : 'block'}" aria-expanded="${editing}">
                    <b>${esc(title(b,i))}</b>
                    <small data-chain-type="${type}">${icon(symbol)}<span>${esc(summary(b))}</span></small>
                </button>
                ${s.multi ? button('select-all', b.actions.length && b.actions.every((_, j) => picked(i, j)) ? '取消本链' : '全选本链', 'chain', '', !b.actions.length)
                    : button('add-step', '添加动作', 'plus', 'jb-mini') +
                      button('block', editing ? '收起' : '设置', editing ? 'up' : 'edit', 'jb-mini', false, `aria-expanded="${editing}"`)}
            </div>
            ${editing ? blockPanel(b, i) : ''}
            <div class="jb-chips">${chips || button('add-step', jobActionTouchUI() ? '点此添加动作' : '拖入积木或点击添加动作', 'plus', 'jb-empty', !!s.multi)}</div>
            <div class="jb-tail" aria-hidden="true">${b.loop && b.enabled ? icon('loop') : ''}</div>
            ${notice ? `<p class="jb-notice">${notice}</p>` : ''}
            ${last && !s.multi && (!jobBlockLoopsForever(b, s.lookup) || s.pane === 'end') ? `<button type="button" class="jb-end" data-jb="end" aria-expanded="${s.pane === 'end'}">
                ${icon('next')}<b>结束后</b><span>${esc(endText())}</span>${icon(s.pane === 'end' ? 'up' : 'edit')}</button>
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
            ${blocks().length > 1 && n ? field('移到链条','batch-move','',targets(true)) : ''}
        </div>${s.bulk && n ? '<div class="jb-params"></div>' : ''}`;
    }
    // 动作选择保留点选顺序，同一动作允许添加多次。
    function pickList() {
        const search = get('.jb-search').value.trim().toLowerCase();
        const pane = get('.jb-list');
        const items = [];
        s.catalog.forEach((entry, i) => {
            if (!entry.label.toLowerCase().includes(search)) return;
            const unused = s.uses.has(entry.ref) ? '' : ' · 未编排';
            items.push(`<button type="button" data-jb="pick" data-pos="${i}">
                ${art(entry)}<span>${esc(entry.label)}${unused}</span><small></small>${icon('plus')}</button>`);
        });
        pane.innerHTML = items.join('') || `<p class="jb-tip">${search ? '没有匹配的动作。' : '还没有可复用的动作。可直接新建通用动作，或在棋盘上落子。'}</p>`;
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
    // 侧栏和链内选择器共用动作来源。带专用选择器的动作仍由棋盘创建。
    function quickButtons(library) {
        const quick = [...jobInsertableActions(), ...JOB_MORE_ACTIONS].filter(ga => !ga.customPicker);
        return quick.map(ga => {
            const seg = { type: 'action', action: ga.id };
            return `<button type="button" class="jb-piece" data-kind="${face(seg).kind}"
                data-jb="${library ? 'quick' : 'new'}" data-val="${esc(ga.id)}" draggable="${library}"
                title="${esc(ga.desc || ga.name)}">${art({ seg })}<span>${esc(ga.name)}</span>${library ? icon('plus') : ''}</button>`;
        }).join('');
    }
    function picker(reuse) {
        const panel = get('.jb-picker');
        const row = get(`article[data-i="${s.index}"]`);
        if (!s.picks) {
            panel.hidden = true;
            panel.replaceChildren();
            get('.jb-shell').appendChild(panel);
            row.querySelector('[data-jb="add-step"]')?.focus({ preventScroll: true });
            return;
        }
        row.querySelector('.jb-top').after(panel);
        panel.hidden = false;
        panel.innerHTML = `<div class="jb-row"><h3>加入「${esc(title(active(), s.index))}」</h3>${button('cancel-pick','返回','close','jb-icon-only')}</div>
            <b>新建动作</b><div class="jb-quick">${quickButtons(false)}</div>
            <b>复用动作</b>
            <input class="jb-search" type="search" aria-label="查找已有动作" placeholder="搜索动作名或坐标">
            <p class="jb-tip">可重复选择，复用的动作共享参数。</p>
            <div class="jb-list"></div>
            <div class="jb-row">${button('unpick','撤回上一步','undo')}${button('add-picked','添加动作','plus','jb-main')}</div>`;
        mountImages(panel);
        pickList();
        const focus = reuse ? get('.jb-search') : get('[data-jb="cancel-pick"]');
        if (reuse) focus.scrollIntoView({ block: 'center' });
        else panel.scrollIntoView({ block: 'nearest' });
        focus.focus({ preventScroll: true });
    }
    function library() {
        return `<aside class="jb-library" aria-label="积木库">
            <h3>${icon('bricks')}积木库</h3>
            <p class="jb-tip">拖到指定位置，或点击添加到末尾。<strong data-destination></strong></p>
            <div class="jb-palette">${quickButtons(true)}</div>
            ${button('add-step', '复用已有动作', 'copy', 'jb-reuse')}
            <nav aria-label="链条导航"><h3>${icon('chain')}链条</h3><div class="jb-index"></div></nav>
        </aside>`;
    }
    function refreshIndex() {
        const index = get('.jb-index');
        if (!index) return;
        const target = get('[data-destination]');
        target.textContent = '当前链条 · ' + title(active(), s.index);
        target.title = title(active(), s.index);
        index.innerHTML = blocks().map((b, i) =>
            `<button type="button" data-jb="locate" data-val="${i}" data-chain-type="${jobBlockType(b)}"
                aria-pressed="${s.index === i}" title="${esc(title(b, i))}">
                <span>${num(i)}</span><b>${esc(title(b, i))}</b><small>${b.actions.length} 步</small>
            </button>`).join('');
    }
    function shell() {
        const { stage, table } = s;
        return `<div class="jb-shell">
            <div class="jb-work">
                <div class="jb-head jb-row">
                    <div class="jb-heading"><h2>种植顺序</h2><div class="jb-summary"></div></div>
                    ${button('multi','多选','chain','jb-toggle')}
                    ${button('undo','撤销','undo','jb-icon-only')}
                    ${button('redo','重做','redo','jb-icon-only')}
                    ${button('back','关闭','close','jb-icon-only')}
                </div>
                <div class="jb-batch" hidden></div>
                <div class="jb-workspace">
                    ${stage ? '' : library()}
                    <div class="jb-scroll">
                        <div class="jb-source">
                            <span>${stage ? '' : '<b>' + esc(table.label || '表 ' + (currentTable + 1)) + '</b> · '}<span class="jb-source-hint"></span></span>
                        </div>
                        <div class="jb-flow"></div>
                    </div>
                </div>
                <div class="jb-msg" role="status" hidden></div>
                <div class="jb-proceed" hidden>
                    <b>先应用当前改动，再切换表或关别？</b>
                    ${button('stay','留在本页')}${button('apply-switch','应用并切换','done','jb-main')}
                </div>
                <div class="jb-foot jb-row">
                    <div class="jb-notes">
                        <span class="jb-note"></span>
                        <span>关闭时更新草稿。回到主界面后，点「保存此作业集」写入文件。</span>
                    </div>
                    ${button('cancel','取消')}${button('apply','完成','done','jb-main')}
                </div>
            </div>
            <div class="jb-picker" hidden></div>
        </div>`;
    }
    function render() {
        const list = get('.jb-flow');
        const sidebar = get('.jb-library');
        if (sidebar) {
            sidebar.inert = !!s.multi;
            refreshIndex();
        }
        const missing = [...s.uses.keys()].some(ref => !s.lookup.has(ref));
        const unused = s.catalog.filter(entry => !s.uses.has(entry.ref));
        const tray = !s.multi && unused.length ? `<section class="jb-card jb-unused">
            <b>未编排 · ${unused.length}</b><span class="jb-tip">${jobActionTouchUI() ? '点动作调参或加入链条' : '拖入下方顺序链，或单击调参'}</span>
            <div class="jb-chips">${unused.map((e,j) => stepChip(e,-1,j)).join('')}</div></section>` : '';
        list.innerHTML = tray + blocks().map(card).join('') + (s.multi ? '' : button('append', '添加链条', 'plus', 'jb-add'));
        mountImages(list);
        const hint = get('.jb-source-hint');
        if (unused.length) {
            const count = unused.length > 1 ? '等 ' + unused.length + ' 个动作' : '';
            hint.textContent = '「' + unused[0].label + '」' + count + '未编排。';
        } else {
            hint.textContent = jobActionTouchUI() ? '点积木调参，勾选右侧方框可多选。'
                : '点击积木调参，拖动排序。勾选或按 Ctrl / ⌘ 多选，Shift 连选。';
        }
        const total = blocks().reduce((sum, b) => sum + b.actions.length, 0);
        get('.jb-summary').textContent = `${s.boss ? 'Boss 关' : '普通关'} · ${blocks().length} 条链 · ${total} 步`;
        get('.jb-note').textContent = missing ? '部分动作已删除，执行时将跳过。'
            : s.wave >= 0 ? '最后一波进入第 ' + (s.wave + 1) + ' 条链。' : '按链条顺序执行。';
        get('.jb-note').classList.toggle('jb-red', missing);
    }
    function refreshField(kind, key) {
        const row = get('[aria-current="true"]');
        if (kind === 'block') {
            if (key === 'name') refreshIndex();
            row.querySelector('.jb-title b').textContent = title(active(), s.index);
            row.querySelector('.jb-title small span').textContent = summary(active());
            row.dataset.skip = String(jobBlockSkipped(active()));
            row.querySelector('[data-hint]').textContent = blockHint(active());
        } else if (kind === 'step') {
            const badge = row.querySelector('.jb-chip[aria-pressed="true"] small');
            if (badge) badge.textContent = frequencyBadge(action());
            const tip = row.querySelector('[data-step-tip]');
            if (tip) tip.textContent = frequencyHint(active(), action());
        }
        const endSummary = get('.jb-end span');
        if (endSummary) endSummary.textContent = endText();
    }

    function refreshParams() {
        get('.jb-flow').querySelectorAll('.jb-chip').forEach(chip => {
            const entry = s.lookup.get(chip.dataset.ref);
            if (!entry) return;
            const card = chip.closest('article[data-i]');
            const action = card && blocks()[card.dataset.i].actions[chip.dataset.step];
            chip.querySelector('.jb-label').textContent = chipLabel(entry, action);
            if (card) chip.nextElementSibling.setAttribute('aria-label', checkLabel(entry, Number(chip.dataset.step)));
            if (chip.dataset.jb === 'unused') {
                const remove = chip.nextElementSibling;
                remove.title = deleteUnusedLabel(entry);
                remove.setAttribute('aria-label', remove.title);
            }
        });
        const caption = get('[data-caption]');
        if (caption) caption.textContent = s.lookup.get(currentRef()).label;
    }

    // 两套界面都按纵向卡口定位。指针在积木右边、表单或空隙上也能插入。
    function dropTarget(card, chip, y) {
        const belowMiddle = el => {
            const r = el.getBoundingClientRect();
            return y > r.top + r.height / 2;
        };
        if (!chip) {
            const steps = card.querySelectorAll('.jb-chip');
            if (!steps.length) return { target: card, at: 0, marker: 'jb-drop-end' };
            chip = Array.from(steps).find(el => !belowMiddle(el)) || steps[steps.length - 1];
        }
        const after = belowMiddle(chip);
        return {
            target: chip, at: Number(chip.dataset.step) + Number(after),
            marker: after ? 'jb-drop-after' : 'jb-drop-before'
        };
    }

    return { shell, render, batchBar, refreshField, refreshParams, picker, pickList, pickCount, mountImages, dropTarget };
}

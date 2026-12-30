// 种植顺序内直接调参和编排。动作与链条共用撤销历史，关闭时一起应用，取消一起放弃。
(function () {
    'use strict';

    const clone = o => JSON.parse(JSON.stringify(o));
    let root, s, view;
    const get = selector => root.querySelector(selector);
    const blocks = () => s.plan.blocks;
    const active = () => blocks()[s.index];
    const action = () => active().actions[s.step];
    const title = (b, i) => b.name.trim() || '链 ' + (i + 1);
    const currentRef = () => s.pane === 'unused' ? s.unused : action().ref;
    const stepsOf = which => jobResolveSteps(s.draft.data, which, s.draft.grid);
    const draftTable = () => ({ ...s.table, ...s.draft.data });

    function readCatalog() {
        // Symbol 不随 JSON 历史快照保存，撤销后重新标记副本。
        s.draft.data[JOB_CHAIN_DRAFT] = { boss: s.boss };
        s.catalog = jobBlockCatalog(draftTable(), s.draft.grid, s.boss);
        s.lookup = new Map(s.catalog.map(entry => [entry.ref, entry]));
    }
    function changedChains(...chains) {
        for (const w of chains) if (!s.draft.dirty.includes(w)) s.draft.dirty.push(w);
        readCatalog();
    }
    const picked = (i, j) => s.multi?.some(p => p.i === i && p.j === j);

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
            box.textContent = multiple ? '等待和定时点波请单独调参。' : '找不到此动作。';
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
            record();
            for (const w of dirty) jobStoreSteps(s.draft.data, w, s.draft.grid, groups.get(w));
            changedChains(...dirty);
            view.refreshParams();
            syncSpace();
        }
        jobRenderStepCfgParams(box, {
            st: rows[0].st, save, bulk: multiple ? rows : null,
            setField(key, value) { save({ [key]: value }); }
        });
    }

    function editSource(cmd, ref = currentRef()) {
        const direct = cmd === 'delete-unused';
        const entry = s.lookup.get(ref);
        if (!entry || (direct && s.uses.has(ref))) return;
        const which = entry.source;
        const steps = stepsOf(which), pos = steps.findIndex(st => st.uid === ref);
        if (pos < 0) return;
        const st = steps[pos], {data, grid} = s.draft;
        record(null, { keepScroll: direct });
        if (cmd === 'wait') {
            const focus = jobInsertWaitAfter(data, which, grid, st).blockRef;
            active().actions.splice(s.step + 1, 0, { ref: focus, freq: 'all', every: 1 });
            s.step++;
        } else if (cmd === 'confirm-remove' || direct) {
            jobDeleteStep(data, which, grid, st);
            if (st.kind === 'plant') s.draft.boardChanged = true;
            if (!direct) {
                for (const block of blocks()) block.actions = block.actions.filter(a => a.ref !== ref);
            }
            if (!direct || (s.pane === 'unused' && s.unused === ref)) s.pane = '';
            if (s.unused === ref) s.unused = null;
        }
        changedChains(which);
        render(!direct);
        if (direct) message(`已${st.kind === 'plant' ? '从棋盘' : ''}删除「${entry.label}」，可撤销。`);
    }

    function renderBatch() {
        view.batchBar();
        if (s.bulk && s.multi?.length) mountParams(get('.jb-batch .jb-params'), selectedRefs(), true);
    }
    const selectedRefs = () => s.multi.map(p => blocks()[p.i].actions[p.j].ref);
    function selectSteps(i, j, range, trigger) {
        const list = blocks()[i].actions;
        if (!list.length) return;
        const anchorY = trigger?.getBoundingClientRect().top;
        if (!s.multi) {
            // 修饰键可从正在调参的一步开始选，直接勾选则只选勾到的动作。
            const anchor = (range || trigger?.dataset.jb === 'step') && s.pane === 'step' && (s.index !== i || s.step !== j);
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
        // 首次多选会展开批量工具栏、收起参数和未编排区，保持同一动作在指针下。
        if (trigger) {
            const next = get(`article[data-i="${i}"] [data-jb="${trigger.dataset.jb}"][data-step="${j}"]`);
            const scroll = get('.jb-scroll');
            const area = scroll.getBoundingClientRect();
            const rect = next.getBoundingClientRect();
            const top = Math.max(area.top, Math.min(anchorY, area.bottom - rect.height));
            scroll.scrollTop += rect.top - top;
            next.focus({ preventScroll: true });
        }
    }
    function toggleGroup() {
        if (!s.multi.length) return;
        const i = s.multi[0].i;
        if (s.multi.some(p => p.i !== i)) return message('请选择同一条链中的连续动作。');
        const actions = blocks()[i].actions;
        // 无间隔组属于执行位置，同一动作在另一条链上可有不同的相邻步骤。
        const steps = actions.map(a => ({ noint: a.noint ?? !!s.lookup.get(a.ref)?.seg.noint }));
        const result = jobEditNointGroup(steps, s.multi.map(p => p.j).sort((a,b) => a - b));
        if (result.error) return message(result.error);
        record();
        actions.forEach((a, j) => {
            const inherited = !!s.lookup.get(a.ref)?.seg.noint;
            if (!!steps[j].noint === inherited) delete a.noint;
            else a.noint = !!steps[j].noint;
        });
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
        if (s.multi.some(p => p.i !== i)) return message('上下移动时，请只选择一条链内的动作。');
        const positions = s.multi.map(p => p.j);
        const at = delta < 0 ? Math.min(...positions) - 1 : Math.max(...positions) + 2;
        if (at >= 0 && at <= blocks()[i].actions.length) moveSteps({ steps: s.multi }, i, at);
    }

    // 直接拖动执行步骤，和下拉框移动共用同一个写入口。空链条也能接收。
    function dragStep(e) {
        if (!s) return;
        const chip = e.target.closest('.jb-chip, [data-jb="quick"]');
        const card = e.target.closest('article[data-i]');
        const i = Number(card?.dataset.i);
        if (e.type === 'dragstart') {
            const j = Number(chip?.dataset.step);
            if (!chip || s.picks || s.prompt || (s.multi && !picked(i,j)) || !validInput()) return e.preventDefault();
            if (chip.dataset.jb === 'quick') s.drag = { create: chip.dataset.val };
            else if (chip.dataset.jb === 'unused') s.drag = { unusedRef: chip.dataset.ref };
            else s.drag = { steps: s.multi || [{ i, j }] };
            e.dataTransfer.effectAllowed = s.drag.create ? 'copy' : 'move';
            e.dataTransfer.setData('text/plain', chip.textContent.trim());
            return;
        }
        if (!s.drag) return;
        get('.jb-drop-before,.jb-drop-after,.jb-drop-end')?.classList.remove('jb-drop-before','jb-drop-after','jb-drop-end');
        if (e.type === 'dragend') { s.drag = null; return; }
        if (!card) return;
        e.preventDefault();
        const { target, marker, at } = view.dropTarget(card, chip, e.clientY);
        if (e.type === 'dragenter' || e.type === 'dragover') {
            e.dataTransfer.dropEffect = s.drag.create ? 'copy' : 'move';
            target.classList.add(marker);
        } else {
            const from = s.drag;
            s.drag = null;
            if (from.create) newAction(from.create, { i, at });
            else moveSteps(from, i, at, { dragging: true });
        }
    }

    function openPicker(reuse) {
        s.picks = [];
        view.picker(reuse);
    }
    function closePicker() {
        s.picks = null;
        message('');
        view.picker();
    }

    function newAction(id, drop) {
        const ga = jobGenericActionById(id);
        if (!ga || ga.customPicker) return;
        const which = 'once';
        const seg = jobGenericSegment(ga);
        seg.blockRef = jobBlockRefOf(seg);
        record();
        if (drop) s.index = drop.i;
        const at = drop ? drop.at : active().actions.length;
        s.draft.data[jobChainField(which, s.draft.grid, s.boss)].push(seg);
        active().actions.splice(at, 0, { ref: seg.blockRef, freq: 'all', every: 1 });
        changedChains(which);
        if (s.picks) closePicker();
        s.step = at;
        s.pane = drop ? '' : 'step';
        render(!drop);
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
        const index = s.pane && s.pane !== 'unused' ? s.index : -1;
        s.stage?.showPlan(s.plan, s.catalog, index, s.step);
    }
    function message(text) {
        const msg = get('.jb-msg');
        msg.hidden = !text;
        msg.textContent = text;
    }
    function render(reveal = false) {
        // 增删动作、跳过和移动链条都会改变首个有效的末波入口。
        s.wave = jobApplyBlockDefaults(blocks(), s.lookup);
        s.drag = null;
        if (s.pane !== 'step') s.step = -1;
        message('');
        s.uses = new Map();
        for (const b of blocks()) for (const {ref} of b.actions) s.uses.set(ref, (s.uses.get(ref) || 0) + 1);
        view.render();
        if (s.pane === 'step' || s.pane === 'unused') {
            mountParams(get('.jb-flow .jb-params'), [currentRef()], false);
        }
        renderBatch();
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
    function snapshot(keepScroll) {
        const { plan, index, step, pane, draft, unused, multi, bulk } = s;
        const state = clone({ plan, index, step, pane, draft, unused, multi, bulk });
        return { state, scrollTop: keepScroll ? get('.jb-scroll').scrollTop : null };
    }
    function record(field, { keepScroll = false } = {}) {
        message('');
        if (!field || s.typing !== field) {
            s.past.push(snapshot(keepScroll));
            if (s.past.length > 40) s.past.shift();
            s.future = [];
        }
        s.typing = field;
        historyButtons();
    }
    function travel(from, to) {
        if (!from.length) return;
        // 未编排区删除后撤销或重做，回到原位置，避免跳到下方已选链条。
        const { state, scrollTop } = from.pop();
        to.push(snapshot(scrollTop !== null));
        Object.assign(s, state);
        s.typing = null;
        readCatalog();
        render(scrollTop === null);
        if (scrollTop !== null) get('.jb-scroll').scrollTop = scrollTop;
    }
    function insert(i, copy) {
        const b = copy ? clone(copy) : {
            enabled: true, loop: false, rule: 'count', count: 3, seconds: 30, clock: 'local',
            cut: 'round', gap: 0, actions: []
        };
        let n = blocks().length + 1;
        while (blocks().some(item => item.id === 'block-' + n)) n++;
        b.id = 'block-' + n;
        const names = new Set(blocks().map(title));
        const label = copy ? title(copy, i - 1) + ' 副本' : '链';
        let suffix = copy ? 1 : blocks().length + 1;
        b.name = copy ? label : label + ' ' + suffix;
        while (names.has(b.name)) b.name = label + ' ' + (++suffix);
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
        return s.draft.dirty.length > 0 || JSON.stringify(s.plan) !== s.originalPlan;
    }
    function switchPrompt(next) {
        const show = !!next;
        s.prompt = next;
        get('.jb-proceed').hidden = !show;
        get('.jb-foot').hidden = show;
        get('.jb-workspace').inert = show;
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
            message('请选择结束后要回到的链条。');
            return;
        }
        const { table, boss, plan, board, draft } = s;
        if (changed) {
            blocks().forEach((b, i) => { b.name = title(b, i); });
            if (typeof jobUndoRecord === 'function') jobUndoRecord();
            if (draft.dirty.length) jobCommitBlockDraft(table, board, boss, draft, plan);
            jobSetBlockPlan(table, boss, plan, board);
            if (draft.boardChanged) jobSaveCurrentBoard();
        }
        close(typeof next === 'function');
        if (changed) {
            jobRenderSeqChains();
            if (typeof jobRenderSlots === 'function') jobRenderSlots();
            jobRenderCurrentBoard();
            if (typeof jobRenderEndParams === 'function') jobRenderEndParams();
            if (typeof updatePreview === 'function') updatePreview();
            jobSaveLocal();
            const text = (boss ? 'Boss 关' : '普通关') + '种植顺序已更新到草稿。请点「保存此作业集」写入文件。';
            setStatus(text);
            // 桌面没有手机的状态浮条，回到棋盘后在作业集工具栏显示结果。
            const status = document.getElementById('jobStatus');
            if (next === 'apply' && status && !document.body.classList.contains('m-app')) {
                status.style.color = '#22a65e';
                status.textContent = text;
            }
        }
        if (typeof next === 'function') return next();
    }
    function onClick(event) {
        if (!s) return;
        if (!s.stage && event.target === root) return back();
        const btn = event.target.closest('[data-jb]');
        if (!btn || btn.disabled) return;
        const { jb: cmd, val } = btn.dataset;
        if (cmd === 'back') return back();
        // 查看示例不重绘表单，也不改动草稿或撤销记录。
        if (cmd === 'frequency-help') {
            const help = get('#jb-frequency-help');
            help.hidden = !help.hidden;
            btn.setAttribute('aria-expanded', String(!help.hidden));
            if (!help.hidden) help.scrollIntoView({ block: 'nearest' });
            return;
        }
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
            return view.pickCount();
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
        if (cmd === 'apply') return apply(cmd);
        if (!validInput()) return;
        if (cmd === 'multi' || cmd === 'clear') {
            if (cmd === 'clear') s.multi = [];
            else if (s.multi) s.multi = null;
            else s.multi = s.pane === 'step' ? [{ i: s.index, j: s.step }] : [];
            s.bulk = false;
            s.pane = '';
            return render();
        }
        const row = btn.closest('[data-i]');
        if (cmd === 'check' || (cmd === 'step' && (s.multi || event.shiftKey || event.ctrlKey || event.metaKey))) {
            return selectSteps(Number(row.dataset.i), Number(btn.dataset.step), event.shiftKey, btn);
        }
        if (s.multi) {
            if (cmd === 'params') { s.bulk = !s.bulk; return renderBatch(); }
            if (cmd === 'group') return toggleGroup();
            if (cmd === 'batch-up' || cmd === 'batch-down') return nudgeBatch(cmd === 'batch-up' ? -1 : 1);
            if (cmd === 'select-all') return selectSteps(Number(row.dataset.i));
            return;
        }
        if (cmd === 'delete-unused') return editSource(cmd, btn.dataset.ref);
        if (cmd === 'quick') return newAction(val);
        if (cmd === 'locate') {
            s.index = Number(val);
            s.pane = '';
            render();
            const card = get(`article[data-i="${s.index}"]`);
            card.scrollIntoView({ block: 'start' });
            card.querySelector('.jb-title').focus({ preventScroll: true });
            return;
        }
        if (cmd === 'remove-source' || cmd === 'keep') {
            get('.jb-confirm').hidden = cmd === 'keep';
            return;
        }
        if (['wait','confirm-remove'].includes(cmd)) return editSource(cmd);
        const same = row && s.index === Number(row.dataset.i);
        if (row) s.index = Number(row.dataset.i);
        if (cmd === 'add-step') {
            if (!same || s.pane) {
                s.pane = '';
                s.step = -1;
                render();
            }
            return openPicker(btn.classList.contains('jb-reuse'));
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
        } else if (cmd === 'mode' || cmd === 'cut') {
            const b = active();
            const current = cmd === 'cut' ? b.cut : !b.enabled ? 'skip' : b.loop ? 'loop' : 'once';
            if (val === current) return;
            record();
            if (cmd === 'cut') b.cut = val;
            else {
                b.enabled = val !== 'skip';
                if (b.enabled) {
                    // 恢复被跳过的循环时保留原条件。首次切换为循环时才按位置选默认值。
                    if (val === 'loop') b.autoRule ??= true;
                    if (val !== 'loop' && b.autoRule) {
                        delete b.autoRule;
                        b.rule = 'count';
                    }
                    b.loop = val === 'loop';
                }
            }
        } else if (cmd === 'insert' || cmd === 'append') {
            record();
            insert(cmd === 'append' ? blocks().length : s.index + 1);
        } else if (/^(block|step)-(up|down|copy|del)$/.test(cmd)) {
            reorder(...cmd.split('-'));
        } else return;
        render(true);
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
            if (event.type === 'input') view.pickList();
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
        if (path === 'block.enter' && value === 'next') delete owner.enter;
        // 旧循环按末波退出。主动改为末波进入时改按轮数退出，避免一进入就结束。
        const replaceWaveExit = path === 'block.enter' && value === 'wave' && owner.rule === 'wave';
        if (replaceWaveExit) {
            owner.rule = 'count';
            owner.count ||= 1;
            owner.autoRule = false;
        }
        // 手动选择结束条件或修改默认轮数后，移动到末尾也不能覆盖用户设置。
        if (path === 'block.rule' || path === 'block.count') owner.autoRule = false;
        if (select) {
            if (path === 'end.type' && value === 'jump' && !blocks().some(b => b.id === owner.to)) {
                owner.to = blocks()[0].id;
            }
            render(true);
            if (replaceWaveExit && owner.loop) message('已改为末波进入，循环跑完 ' + owner.count + ' 轮后结束。可调整轮数或结束条件。');
            return;
        }
        // 连续打字时不重建输入框，保留光标与安卓输入法。
        view.refreshField(kind, key);
    }

    function close(keepStage = false) {
        const { trigger, stage } = s;
        window.removeEventListener('keydown', onKey, true);
        root.classList.remove('open');
        s = view = null;
        if (stage) stage.endEdit(keepStage);
        else root.replaceChildren();
        if (!keepStage) trigger?.focus({ preventScroll: true });
    }
    function back() {
        // 选择器和切换确认有自己的返回层。展开的链条设置属于编辑器本身。
        if (s.prompt) return switchPrompt(false);
        if (s.picks) return closePicker();
        return apply('apply');
    }
    // 参数控件由 change 提交，Esc、手机返回和直接刷新可能早于浏览器自动失焦。
    function flushInput() {
        const el = document.activeElement;
        if (el?.closest?.('#jobBlockEditor .jb-params')) el.blur();
    }
    // 在 29 的 pagehide 写缓存前应用已编辑的链条。切到后台或取消离开时不触发。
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
            const controls = [...panel.querySelectorAll('button:not(:disabled),input,select')]
                .filter(el => !el.closest('[inert]') && el.getClientRects().length);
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
            plan: jobBlockPlan(table, board, boss),
            index: 0, step: -1, pane: '', past: [], future: [], trigger: document.activeElement
        };
        readCatalog();
        // 失效引用不应使打开再关闭也产生一次改动。
        jobApplyBlockDefaults(blocks(), s.lookup);
        s.originalPlan = JSON.stringify(s.plan);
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
            for (const event of ['dragstart','dragenter','dragover','drop','dragend']) root.addEventListener(event, dragStep);
        }
        view = jobBlockView(s, { get, blocks, active, action, title, picked, currentRef });
        root.innerHTML = view.shell();
        view.mountImages(root);
        if (stage) stage.beginEdit(root, { navigate, back, pick: pickFromSpace, plan: s.plan });
        root.classList.add('open');
        if (section === 'end') {
            s.index = blocks().length - 1;
            s.pane = jobBlockLoopsForever(active(), s.lookup) ? 'block' : 'end';
        } else if (section?.selection?.length) {
            // 扩展可以带入选区，之后仍由这里管理草稿、调参、多选和撤销。
            const [{ i, j }] = section.selection;
            s.index = i;
            if (section.multi) s.multi = section.selection;
            else {
                s.step = j;
                s.pane = 'step';
            }
        }
        render(section === 'end' || !!section?.selection?.length);
        get('[data-jb="back"]').focus({ preventScroll: true });
        window.addEventListener('keydown', onKey, true);
    };
})();

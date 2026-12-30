// 连续打关只编辑有序的 {code, count} 列表。单关编辑器负责请求和刷新作业库。
window.bindAutoPlaySeries = function (options) {
    'use strict';
    const {el, button, ask, applyDrop, save, sceneName} = options;
    const byId = id => document.getElementById(id);
    const toggle = byId('jobChainBtn'), panel = byId('chainPanel'), list = byId('chainRows');
    const select = byId('chainJob'), add = byId('chainAdd'), submit = byId('chainSave');
    const summary = byId('jobChainSummary'), state = byId('chainState');
    const groups = byId('chainGroups');
    const playable = item => item?.level?.world && !item.needsSetup;
    let jobs = new Map(), saved = [], rows = [], readError = '';

    function changed() {
        return rows.length !== saved.length ||
            rows.some((row, i) => row.code !== saved[i].code || row.count !== saved[i].count);
    }

    // 保存单关不覆盖连续打关草稿。删除单关时同步移除草稿里的全部引用。
    function sync(data, removed) {
        const keepDraft = changed();
        jobs = new Map([...data.jobs, ...(data.builtins || [])].map(item => [item.code, item]));
        groups.replaceChildren();
        for (const group of data.builtinGroups || []) {
            const append = button('＋ ' + group.name, '添加到末尾 · ' + group.name,
                () => appendRows(group.codes));
            append.className = 'btn';
            groups.append(append);
        }
        groups.hidden = !groups.childElementCount;
        toggle.hidden = !Array.isArray(data.chain);
        saved = toggle.hidden ? [] : data.chain;
        readError = data.chainError;
        rows = keepDraft ? rows.filter(row => row.code !== removed) : saved.map(row => ({...row}));
    }

    function levelName(item) {
        if (!playable(item)) return '作业已失效';
        if (item.code.startsWith('@')) return '回忆作业包';
        const {world, level, mode} = item.level;
        const unit = sceneName(item.level) === '世界地图' ? '关' : '天';
        return world + ' · ' + mode + '第 ' + level + ' ' + unit;
    }

    function render(editing) {
        if (toggle.hidden) return;
        select.replaceChildren();
        for (const item of jobs.values()) {
            if (!playable(item)) continue;
            const current = item.code === editing;
            const label = (current ? '正在编辑 · ' : '') + item.name + '（' + levelName(item) + '）';
            select.add(new Option(label, item.code, false, current));
        }
        add.disabled = select.disabled = !select.options.length;
        if (select.disabled) select.add(new Option('请先保存一份战斗作业', ''));
        drawRows();
    }

    // 输入局数时只更新局号和汇总，保留焦点。无效输入不显示错误的后续局号。
    function updateStatus() {
        const dirty = changed();
        const missing = list.querySelector('.chain-missing');
        const invalid = list.querySelector('input:invalid');
        const error = (!dirty && readError) || (missing && '请移除已失效的作业。') ||
            (invalid && '每项局数请填 1 至 99 的整数。');
        let total = 0;
        list.querySelectorAll('.chain-range').forEach((range, index) => {
            const start = total + 1;
            total += rows[index].count;
            range.textContent = error ? '' : '第 ' + (start === total ? start : start + '–' + total) + ' 局';
        });
        summary.textContent = error ? '待修正' : (dirty ? '未保存 · ' : '') +
            (rows.length || dirty ? total + ' 局' : '');
        const stats = rows.length + ' 项 · 共 ' + total + ' 局';
        state.textContent = error || (dirty ? '未保存 · ' + stats : rows.length ? '已保存 · ' + stats :
            add.disabled ? '请先在下方编排并保存一份作业。' : '选择作业，点「添加到末尾」开始编排。');
        state.classList.toggle('error', Boolean(error));
        submit.disabled = !!(missing || invalid) || (!dirty && !readError);
    }

    function drawRows() {
        list.replaceChildren();
        rows.forEach((row, index) => {
            const item = jobs.get(row.code);
            const li = el('li');
            const name = el('div', null, 'chain-name');
            name.append(el('b', item?.name || '找不到这份作业'), el('span', levelName(item), 'tip'),
                el('span', null, 'chain-range'));
            if (!playable(item)) li.className = 'chain-missing';
            const count = el('input');
            Object.assign(count, {type:'number', min:'1', max:'99', required:true, inputMode:'numeric', value:row.count ?? ''});
            const prefix = '第 ' + (index + 1) + ' 项';
            count.setAttribute('aria-label', prefix + '打关次数');
            count.oninput = () => {
                row.count = count.value === '' ? null : count.valueAsNumber;
                updateStatus();
            };
            const times = el('label', '打');
            times.append(count, '局');
            // 排序沿用棋盘的对象引用规则，同一作业出现多次时仍可分别移动。
            const move = delta => applyDrop({which:'once', step:row},
                {which:'once', step:rows[index + delta], after:delta > 0},
                {steps:rows, commit(ordered) {
                    rows = ordered;
                    drawRows();
                    const buttons = list.children[index + delta].querySelectorAll('button');
                    const target = buttons[delta < 0 ? 0 : 1];
                    (target.disabled ? buttons[delta < 0 ? 1 : 0] : target).focus();
                }});
            const up = button('↑', '上移' + prefix, () => move(-1));
            const down = button('↓', '下移' + prefix, () => move(1));
            up.className = down.className = 'btn';
            up.disabled = index === 0;
            down.disabled = index === rows.length - 1;
            const remove = button('移除', '移除' + prefix, () => {
                rows.splice(index, 1);
                drawRows();
            });
            remove.className = 'btn btn-danger';
            li.append(el('strong', index + 1), name, times, up, down, remove);
            list.append(li);
        });
        updateStatus();
    }

    toggle.onclick = () => {
        panel.hidden = !panel.hidden;
        toggle.setAttribute('aria-expanded', String(!panel.hidden));
    };
    // 整组与单项都追加到现有草稿，重复项可独立修改局数和位置。
    function appendRows(codes) {
        for (const code of codes) rows.push({code, count:1});
        drawRows();
        list.lastElementChild.scrollIntoView({block:'nearest'});
    }
    add.onclick = () => appendRows([select.value]);
    submit.onclick = () => {
        const persist = () => save(rows);
        if (readError && !saved.length) ask('原连续打关配置无法读取，确定用当前列表覆盖吗？', persist);
        else if (!rows.length) ask('确定清空连续打关列表？单份作业仍会保留。', persist);
        else persist();
    };

    return {sync, render, changed, includes:code => [...rows, ...saved].some(row => row.code === code)};
};

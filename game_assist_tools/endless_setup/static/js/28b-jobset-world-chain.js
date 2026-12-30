// 无尽世界作业链绑定本地文件代码。默认文件和各世界覆盖独立于棋盘及其撤销记录。
function jobReadWorldChain(data) {
    // 旧服务没有这两个字段，不能把空配置误当成可写。
    return data.chain && typeof data.chain === 'object' && !Array.isArray(data.chain)
        && typeof data.fallback === 'string' ? { chain: data.chain, fallback: data.fallback, current: data.current } : null;
}

// 只改动用户选择的那一项。保留其他窗口的最新绑定，并剔除已经删除的文件代码。
function jobMergeWorldChain(snapshot, jobs, world, code, oldCode) {
    const latest = world ? snapshot.chain[world] || '' : snapshot.fallback;
    if (latest !== oldCode && latest !== code) throw new Error('该项已在别处更改，请核对最新选择。');
    const available = new Set(jobs.map(job => job.code));
    if (code && !available.has(code)) throw new Error('作业集已被删除，请重新选择。');
    const chain = Object.fromEntries(Object.entries(snapshot.chain).filter(([, id]) => available.has(id)));
    let fallback = available.has(snapshot.fallback) ? snapshot.fallback : '';
    if (!world) fallback = code;
    else if (code) chain[world] = code;
    else delete chain[world];
    return { chain, fallback };
}

// 世界和默认选择共用一份本地列表，同名时显示各自的文件代码。
function jobRenderWorldChain() {
    const panel = document.getElementById('jpChain');
    if (!panel) return;
    const worlds = JOB_WORLDS;
    const byCode = new Map(_jobListCache.map(job => [job.code, job]));
    const count = _jobChain ? worlds.filter(w => byCode.has(_jobChain.chain[w])).length : 0;
    // 首页显示覆盖范围，打开后再生成下拉选项。
    document.getElementById('jobChainSummary').textContent = _jobChain && worlds.length ? count + '/' + worlds.length : '';
    if (panel.hidden) return;
    const top = document.getElementById('jpDefault');
    const rows = document.getElementById('jpChainRows');
    top.replaceChildren();
    rows.replaceChildren();
    document.getElementById('jpChainCount').textContent = '已指定 ' + count + ' / ' + worlds.length;
    if (!_jobChain || !worlds.length) {
        rows.textContent = !_jobChain ? '未读到作业链，请确认编辑服务已更新并重新打开。' : '等待世界清单加载…';
        return;
    }
    const names = new Set(), duplicates = new Set();
    for (const job of byCode.values()) {
        const name = job.name || job.code;
        if (names.has(name)) duplicates.add(name);
        names.add(name);
    }
    function optionName(job) {
        const name = job.name || job.code;
        return duplicates.has(name) ? name + ' · ' + job.code : name;
    }
    // 弹窗只展示一份文件列表，优先列出主世界匹配的文件，允许跨世界选用。
    const dialog = document.getElementById('jpAssignment');
    const current = byCode.get(_jobChain.current);
    const defaultJob = byCode.get(_jobChain.fallback) || current;
    function openChoices(world, oldCode) {
        const list = document.getElementById('jpAssignmentList');
        const search = document.getElementById('jpAssignmentSearch');
        const empty = document.getElementById('jpAssignmentEmpty');
        document.getElementById('jpAssignmentTitle').textContent = world ? '为' + world + '选择作业集' : '选择默认作业集';
        search.value = '';
        search.hidden = byCode.size < 6;
        list.replaceChildren();
        function addChoice(code, name, detail, markedWorld) {
            const item = document.createElement('button');
            item.type = 'button';
            item.setAttribute('aria-pressed', String(code === oldCode));
            const text = item.appendChild(document.createElement('span'));
            text.textContent = name;
            if (detail) text.appendChild(document.createElement('small')).textContent = detail;
            if (code) {
                const badge = item.appendChild(document.createElement('span'));
                badge.className = 'jp-origin';
                badge.textContent = markedWorld || '未标注世界';
                if (world && world === markedWorld) badge.classList.add('jp-match');
            }
            item.addEventListener('click', () => {
                dialog.close();
                jobChangeWorldChain(world, code, oldCode);
            });
            list.appendChild(item);
        }
        const inherited = world ? defaultJob : current;
        addChoice('', world ? '默认' : '跟随当前编辑', inherited ? '使用「' + optionName(inherited) + '」' : '尚未选择已保存的作业集');
        const files = [...byCode.values()];
        if (world) files.sort((a, b) => Number(b.world === world) - Number(a.world === world));
        for (const file of files) {
            const name = file.name || file.code;
            addChoice(file.code, name, name === file.code ? '' : file.code, file.world);
        }
        empty.hidden = files.length > 0;
        empty.textContent = '还没有本地作业集，请先导入或保存。';
        search.oninput = () => {
            const query = search.value.trim().toLowerCase();
            let hits = 0;
            for (const item of list.children) {
                item.hidden = !item.textContent.toLowerCase().includes(query);
                if (!item.hidden) hits++;
            }
            empty.hidden = hits > 0;
            empty.textContent = '没有匹配的作业集';
            list.scrollTop = 0;
        };
        dialog.showModal();
        list.scrollTop = 0;
    }
    function row(world, code, placeholder) {
        const label = document.createElement('label');
        if (byCode.has(code)) label.classList.add('jp-assigned');
        if (world) {
            const image = document.createElement('img');
            image.alt = '';
            image.loading = 'lazy';
            if (JOB_WORLD_IMG[world]) image.src = WORLD_IMG_DIR + JOB_WORLD_IMG[world];
            label.appendChild(image);
        }
        const name = world || '默认作业集';
        label.appendChild(document.createElement('span')).textContent = name;
        // 标注始终来自文件，跨世界分配时保留其原世界。
        const file = byCode.get(code);
        const title = file ? optionName(file) : code ? '文件缺失 · ' + code : placeholder;
        const supported = typeof dialog.showModal === 'function';
        const choice = document.createElement(supported ? 'button' : 'select');
        choice.className = 'jp-choice';
        choice.disabled = _jobPickerBusy;
        choice.title = file && file.world !== world ? [title, file.world || '未标注世界'].join(' · ') : title;
        choice.setAttribute('aria-label', name + '，' + choice.title);
        if (supported) {
            choice.type = 'button';
            choice.setAttribute('aria-haspopup', 'dialog');
            choice.setAttribute('aria-controls', dialog.id);
            choice.appendChild(document.createElement('span')).textContent = title;
            if (file && file.world && file.world !== world) choice.appendChild(document.createElement('small')).textContent = file.world;
            choice.addEventListener('click', () => openChoices(world, code || ''));
        } else {
            // 旧版 WebView 仍可从带世界标注的系统列表选取。
            choice.add(new Option(placeholder, ''));
            for (const job of byCode.values()) choice.add(new Option(optionName(job) + ' · ' + (job.world || '未标注世界'), job.code));
            if (code && !file) choice.add(new Option(title, code));
            choice.value = code || '';
            choice.addEventListener('change', () => jobChangeWorldChain(world, choice.value, code || ''));
        }
        label.appendChild(choice);
        (world ? rows : top).appendChild(label);
        // 世界清单可能晚于导入到达，按名称定位，不依赖列表顺序。
        if (panel.dataset.importWorld === world) {
            label.classList.add('jp-imported');
            requestAnimationFrame(() => {
                if (label.isConnected) label.scrollIntoView({ block: 'nearest' });
            });
        }
        return label;
    }
    const fallback = row('', _jobChain.fallback, current ? '跟随当前编辑 · ' + optionName(current) : '跟随当前编辑');
    const hint = fallback.appendChild(document.createElement('small'));
    hint.textContent = '未识别世界或下方选「默认」时使用。' + (byCode.has(_jobChain.fallback)
        ? '切换编辑中的作业集不会改变此选择。' : '未选择作业集时使用当前编辑的作业集（已保存版本）。');
    if (_jobChain.fallback && !byCode.has(_jobChain.fallback)) hint.textContent += '默认文件缺失，请重新选择。';
    if (!byCode.has(_jobChain.fallback) && !current) hint.textContent += '请先导入或保存一份作业集。';
    for (const world of worlds) row(world, _jobChain.chain[world], '默认');
}

// 只合并本次改动，避免另外一个窗口导入或删除后的映射被旧列表写回。
async function jobChangeWorldChain(world, code, oldCode) {
    if (_jobPickerBusy || code === oldCode) return;
    jobPickerBusy(true);
    jobPickerFeedback('正在保存…');
    try {
        if (!await jobLoadList(true) || !_jobChain) throw new Error('无法读取最新作业链，请重新打开。');
        const { chain, fallback } = jobMergeWorldChain(_jobChain, _jobListCache, world, code, oldCode);
        if (!await jobSetCurrent('', { chain, fallback })) throw new Error('作业链保存失败，请重试。');
        _jobChain = { ..._jobChain, chain, fallback };
        jobPickerFeedback('已保存' + (world ? '「' + world + '」的选择' : '默认作业集设置'));
    } catch (e) {
        jobPickerFeedback(e.message, true);
    } finally {
        jobPickerBusy(false);
        // 手动分配后不再跳回上次导入的世界。
        delete document.getElementById('jpChain').dataset.importWorld;
        jobRenderWorldChain();
        const target = document.querySelectorAll('#jpChain .jp-choice')[world ? JOB_WORLDS.indexOf(world) + 1 : 0];
        if (target) target.focus({ preventScroll: true });
    }
}

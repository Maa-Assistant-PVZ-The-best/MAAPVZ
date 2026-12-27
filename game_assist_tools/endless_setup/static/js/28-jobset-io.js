
// ============================================================
// 作业集下拉栏：列出本地作业集 / 载入某个作业集 / 下载远程作业集
// ============================================================

// ★ 作业集列表缓存：选择弹窗（#jobPickModal）从这份缓存渲染
let _jobListCache = [];
let _jobBlockCompiler = 0;
let _jobListSeq = 0;
let _jobSelectSeq = 0;  // 连续点选或导入时，只应用最后一次读取结果
// 模型：GPT-6，思考强度：未知。链按本地文件代码绑定，独立于编辑器当前选中的文件和撤销栈。
let _jobChain = null;
let _jobPickerBusy = false;

// 选择器只跟随真正装进编辑器的作业集。离线草稿尚未关联本地文件。
function jobSyncPickLabel() {
    const sel = document.getElementById('jobSelect');
    const lab = document.getElementById('jobPickLabel');
    if (!sel) return;
    sel.value = jobMeta.detached ? '' : jobMeta.code;
    if (sel.selectedIndex < 0) sel.value = '';  // 新文件可能还没出现在列表里
    if (!lab) return;
    const op = sel.options[sel.selectedIndex];
    lab.textContent = (sel.value && op) ? op.textContent.replace(' ★当前', '')
        : (jobMeta.name || jobMeta.code || '— 请选择 —');
}

async function jobLoadList(preserveChainView) {
    const sel = document.getElementById('jobSelect');
    if (!sel) return;
    const request = ++_jobListSeq;
    try {
        const res = await fetch('/list_jobs');
        const data = await res.json();
        if (request !== _jobListSeq) return;
        if (data.status !== 'success' || !Array.isArray(data.jobs)) throw new Error(data.msg || '未读到本地作业集');
        const jobs = data.jobs;
        _jobBlockCompiler = data?.chain_blocks_version || 0;
        _jobListCache = jobs;
        // 模型：GPT-6，思考强度：未知。旧服务没有这两个字段，不能把空配置误当成可写。
        _jobChain = data.chain && typeof data.chain === 'object' && !Array.isArray(data.chain)
            && typeof data.fallback === 'string' ? { chain: data.chain, fallback: data.fallback, current: data.current } : null;

        sel.innerHTML = '';
        const ph = document.createElement('option');
        ph.value = '';
        ph.textContent = jobs.length ? '— 请选择 —' : '（本地还没有作业集）';
        sel.appendChild(ph);

        jobs.forEach(function (j) {
            const op = document.createElement('option');
            op.value = j.code;
            op.textContent = (j.name || j.code) + (j.current ? ' ★当前' : '');
            sel.appendChild(op);
        });
        jobSyncPickLabel();
        if (preserveChainView !== true) jobRenderWorldChain();
        return data;
    } catch (e) {
        if (request !== _jobListSeq) return;
        _jobChain = null;
        jobRenderWorldChain();
        console.warn('[jobset] 读取作业集列表失败', e);
    }
}

// 模型：GPT-6，思考强度：未知。世界和默认选择共用一份本地列表，同名时显示各自的文件代码。
function jobPickerFeedback(message, warning) {
    const line = document.getElementById('jpFeedback');
    line.textContent = message;
    line.classList.toggle('jp-warning', !!warning);
}

function jobPickerBusy(busy) {
    _jobPickerBusy = busy;
    document.querySelectorAll('#jpChain .jp-choice, #jpImport, #jpChainToggle, #jpClose, #jpDone, #jpBody .jp-item').forEach(el => { el.disabled = busy; });
}

function jobRenderWorldChain() {
    const panel = document.getElementById('jpChain');
    if (!panel) return;
    const worlds = JOB_WORLDS;
    const byCode = new Map(_jobListCache.map(job => [job.code, job]));
    const count = _jobChain ? worlds.filter(w => byCode.has(_jobChain.chain[w])).length : 0;
    // 模型：GPT-6，思考强度：未知。首页显示覆盖范围，打开后再生成下拉选项。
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
    // 模型：GPT-6，思考强度：未知。弹窗只展示一份文件列表，优先列出主世界匹配的文件，允许跨世界选用。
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
        // 模型：GPT-6，思考强度：未知。标注始终来自文件，跨世界分配时保留其原世界。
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
        // 模型：GPT-6，思考强度：未知。世界清单可能晚于导入到达，按名称定位，不依赖列表顺序。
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

// 模型：GPT-6，思考强度：未知。只合并本次改动，避免另外一个窗口导入或删除后的映射被旧列表写回。
async function jobChangeWorldChain(world, code, oldCode) {
    if (_jobPickerBusy || code === oldCode) return;
    jobPickerBusy(true);
    jobPickerFeedback('正在保存…');
    try {
        if (!await jobLoadList(true) || !_jobChain) throw new Error('无法读取最新作业链，请重新打开。');
        const latest = world ? _jobChain.chain[world] || '' : _jobChain.fallback;
        if (latest !== oldCode && latest !== code) throw new Error('该项已在别处更改，请核对最新选择。');
        if (code && !_jobListCache.some(job => job.code === code)) throw new Error('作业集已被删除，请重新选择。');
        // 手动删掉文件时仍允许重新指定作业集，避免多个失效选择互相阻塞保存。
        const available = new Set(_jobListCache.map(job => job.code));
        const chain = Object.fromEntries(Object.entries(_jobChain.chain).filter(([, id]) => available.has(id)));
        let fallback = available.has(_jobChain.fallback) ? _jobChain.fallback : '';
        if (!world) fallback = code;
        else if (code) chain[world] = code;
        else delete chain[world];
        if (!await jobSetCurrent('', { chain, fallback })) throw new Error('作业链保存失败，请重试。');
        _jobChain = { ..._jobChain, chain, fallback };
        jobPickerFeedback('已保存' + (world ? '「' + world + '」的选择' : '默认作业集设置'));
    } catch (e) {
        jobPickerFeedback(e.message, true);
    } finally {
        jobPickerBusy(false);
        // 模型：GPT-6，思考强度：未知。手动分配后不再跳回上次导入的世界。
        delete document.getElementById('jpChain').dataset.importWorld;
        jobRenderWorldChain();
        const target = document.querySelectorAll('#jpChain .jp-choice')[world ? JOB_WORLDS.indexOf(world) + 1 : 0];
        if (target) target.focus({ preventScroll: true });
    }
}

function jobPickerView(chain, importWorld) {
    // 模型：GPT-6，思考强度：未知。复用作业集窗口，导入和手动打开走同一个视图。
    const toggle = document.getElementById('jpChainToggle');
    document.getElementById('jobPickModal').classList.toggle('jp-chain-open', chain);
    document.getElementById('jpDone').hidden = !chain;
    const panel = document.getElementById('jpChain');
    if (importWorld === undefined) delete panel.dataset.importWorld;
    else panel.dataset.importWorld = importWorld;
    panel.hidden = !chain;
    panel.scrollTop = 0;
    document.getElementById('jpBody').hidden = chain;
    document.getElementById('jpExport').hidden = chain;
    document.querySelector('#jobPickModal .jp-title').textContent = chain ? '世界作业链' : '选择作业集';
    toggle.setAttribute('aria-pressed', String(chain));
    toggle.textContent = chain ? '作业集列表' : '配置作业链';
    const search = document.getElementById('jpSearch');
    if (search) search.hidden = chain;
    jobPickerFeedback('');
    if (chain) jobRenderWorldChain();
}

// ============================================================
// 作业集选择弹窗（#jobPickModal，替代原下拉栏）
//   列表 = 空白模板（永远在最上面）+ 本地作业集（从 /list_jobs 缓存渲染）。
//   载入成功后才更新隐藏的 #jobSelect。
// ============================================================
function jobOpenJobPicker(chain) {
    const modal = document.getElementById('jobPickModal');
    if (!modal) return;
    if (document.body && document.body.classList && document.body.classList.contains('m-app')) {
        const search = document.createElement('input');
        search.type = 'search';
        search.id = 'jpSearch';
        search.placeholder = '搜索作业名、代码或标签';
        search.setAttribute('aria-label', search.placeholder);
        search.addEventListener('input', jobFilterPicker);
        if (!document.getElementById(search.id)) modal.querySelector('.jp-head').appendChild(search);
    }
    // 模型：GPT-6，思考强度：未知。文件按钮传入 click 事件，只有显式 true 打开作业链。
    jobPickerView(chain === true);
    jobRenderJobPicker();
    modal.classList.add('jp-open');
    // 每次打开都重新拉一遍列表（别的窗口可能刚保存/删过）
    jobLoadList().then(jobRenderJobPicker);
}

function jobCloseJobPicker() {
    // 模型：GPT-6，思考强度：未知。写入过程中保留反馈，避免用户误以为关闭弹窗能撤销已提交的操作。
    if (_jobPickerBusy) return;
    const modal = document.getElementById('jobPickModal');
    if (modal) modal.classList.remove('jp-open');
    delete document.getElementById('jpChain').dataset.importWorld;
    // 模型：GPT-6，思考强度：未知。普通导入后先配置作业链，关闭窗口时再提示查看本次载入的备注。
    if (modal && modal.dataset.notesCode) {
        if (modal.dataset.notesCode === jobMeta.code && typeof jobPromptViewNotes === 'function') {
            jobPromptViewNotes(jobMeta.name || jobMeta.code);
        }
        delete modal.dataset.notesCode;
    }
    const search = document.getElementById('jpSearch');
    if (search) search.remove();
}

function jobFilterPicker() {
    const search = document.getElementById('jpSearch');
    if (!search) return;
    const body = document.getElementById('jpBody');
    const query = search.value.trim().toLowerCase();
    body.classList.toggle('jp-searching', !!query);
    let hits = 0;
    body.querySelectorAll('.jp-item').forEach(function (item) {
        const match = item.textContent.toLowerCase().includes(query);
        item.hidden = !match;
        if (match) hits++;
    });
    body.classList.toggle('jp-no-match', !!query && hits === 0);
    body.scrollTop = 0;
}

function jobRenderJobPicker() {
    const body = document.getElementById('jpBody');
    if (!body) return;
    body.innerHTML = '';
    const sel = document.getElementById('jobSelect');
    const curCode = sel ? sel.value : '';

    const pick = function (code) {
        jobCloseJobPicker();
        jobOnSelect(code);
    };

    // ★ 空白模板：永远在最上面
    const blank = document.createElement('button');
    blank.type = 'button';
    blank.className = 'jp-item jp-blank' + (curCode ? '' : ' jp-item-on');
    blank.innerHTML = '<span class="jp-item-ico">✨</span><span>'
        + '<div class="jp-item-name">空白模板</div>'
        + '<div class="jp-item-code">从零开始（清空当前编辑器）</div></span>'
        + (curCode ? '' : '<span class="jp-item-cur">当前</span>');
    blank.addEventListener('click', function () { pick(''); });
    body.appendChild(blank);

    // 本地作业集
    (_jobListCache || []).forEach(function (j) {
        const item = document.createElement('button');
        item.type = 'button';
        const on = (j.code === curCode);
        item.className = 'jp-item' + (on ? ' jp-item-on' : '');

        const ico = document.createElement('span');
        ico.className = 'jp-item-ico';
        ico.textContent = '📚';
        item.appendChild(ico);

        const mid = document.createElement('span');
        const nameDiv = document.createElement('div');
        nameDiv.className = 'jp-item-name';
        nameDiv.textContent = (j.name || j.code);
        mid.appendChild(nameDiv);
        const codeDiv = document.createElement('div');
        codeDiv.className = 'jp-item-code';
        // 模型：GPT-6，思考强度：未知。普通作业集列表也显示文件标注的主世界。
        codeDiv.textContent = (j.world || '未标注世界') + ' · ' + j.code;
        mid.appendChild(codeDiv);
        // 标签（41-jobset-tags.js 导出；服务端 /list_jobs 顺带带回）
        const tags = (Array.isArray(j.tags) ? j.tags : []).filter(function (t) {
            return typeof t === 'string' && t;
        });
        if (tags.length) {
            const tw = document.createElement('div');
            tw.className = 'jp-item-tags';
            tags.forEach(function (t) {
                const chip = document.createElement('span');
                chip.className = 'jp-item-tag';
                chip.textContent = t;
                tw.appendChild(chip);
            });
            mid.appendChild(tw);
        }
        item.appendChild(mid);

        if (on) {
            const cur = document.createElement('span');
            cur.className = 'jp-item-cur';
            cur.textContent = '当前';
            item.appendChild(cur);
        }
        item.addEventListener('click', function () { pick(j.code); });
        body.appendChild(item);
    });

    if (!(_jobListCache || []).length) {
        const empty = document.createElement('div');
        empty.className = 'jp-empty';
        empty.textContent = '（本地还没有作业集 —— 配好后点「💾 保存此作业集」）';
        body.appendChild(empty);
    }
    jobFilterPicker(); // 弹层打开后异步刷新列表，保留用户刚输入的筛选。
}

// ★ 导出当前显示的作业集：浏览器直接下载 JSON（导出的是编辑器里的最新状态，
//   不依赖有没有保存过 —— 走 jobBuild() 现算）。
function jobExportJobset() {
    const msg = document.getElementById('jobStatus');
    let data;
    try {
        // 模型：gpt-6.3-astra，思考强度：ultra
        data = jobBuild({ forWrite: true });
    } catch (e) {
        if (msg) { msg.textContent = '❌ 导出失败：' + e; msg.style.color = '#dc2626'; }
        return;
    }
    const fname = (jobMeta.name || jobMeta.code || '作业集').replace(/[\\/:*?"<>|]/g, '_') + '.json';
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = fname;
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 400);
    if (msg) { msg.textContent = '📤 已导出「' + fname + '」'; msg.style.color = '#22a65e'; }
}

// 模型：GPT-6，思考强度：未知。普通导入保存后载入，链内导入只更新本地文件和映射，保留当前棋盘。
async function jobImportJobset(file) {
    const msg = document.getElementById('jobStatus');
    if (!file || _jobPickerBusy || jobMeta.writing || document.getElementById('jpAssignment').open) return;
    const chainOnly = !document.getElementById('jpChain').hidden;
    const context = jobMeta;
    const request = ++_jobSelectSeq;
    jobPickerBusy(true);
    jobPickerFeedback('正在读取文件…');
    let close = false;
    try {
        const job = JSON.parse((await file.text()).replace(/^\uFEFF/, ''));
        // jobPrepareTables 会把运行时字段换成编辑器字段，验证副本，保留原文件交给编译器。
        jobPrepareTables(JSON.parse(JSON.stringify(job?.tables || [])), false);
        await jobLoadList();
        if (request !== _jobSelectSeq || context !== jobMeta) return;
        if (!_jobChain) {
            if (chainOnly) throw new Error('当前服务无法配置作业链，请重启编辑服务并刷新页面。');
            if (jobApplyLoaded(job, '', true) === false) return;
            close = true;
            if (msg) {
                msg.textContent = '仅载入草稿，请重启编辑服务并刷新页面，再到顶部「配置作业链」导入文件。';
                msg.style.color = '#d97706';
            }
            return;
        }
        job.name = (typeof job.name === 'string' && job.name.trim()) || file.name.replace(/\.json$/i, '') || '未命名作业集';
        if (typeof job.code !== 'string' || !/^[A-Za-z0-9_-]+$/.test(job.code) || /^current$/i.test(job.code)) {
            job.code = jobCodeFromName(job.name);
        }
        // 链内导入要保留棋盘。如与正在编辑的文件同名，就以副本导入，避免旧棋盘再次保存时覆盖新内容。
        const copy = chainOnly && !context.detached && context.code
            && context.code.toLowerCase() === job.code.toLowerCase();
        if (copy) {
            const existing = new Set(_jobListCache.map(item => item.code.toLowerCase()));
            const base = job.code;
            let suffix = 2;
            do { job.code = base + '_' + suffix++; } while (existing.has(job.code.toLowerCase()));
        }
        if (!chainOnly && !jobConfirmDiscard('导入文件')) {
            jobPickerFeedback('已取消导入。');
            return;
        }
        jobPickerFeedback('正在保存并配置作业链…');
        const data = await jobWriteFile(job, JSON.stringify(job), true, true, context);
        if (request !== _jobSelectSeq || context !== jobMeta) return;
        if (!data) {
            jobPickerFeedback('已取消覆盖，原文件和作业链未修改。');
            return;
        }
        if (data.status !== 'success') throw new Error(data.msg || '保存失败');
        // 模型：GPT-6，思考强度：未知。普通导入继续载入棋盘，链内导入仅配置。成功后共用同一份分配结果。
        let updated = true;
        if (!chainOnly) {
            jobApplyLoaded(job, data.code, false, true);
            if (msg) msg.textContent = '';
            updated = await jobSetCurrent(data.code);
            if (request !== _jobSelectSeq) return;
        }
        const list = await jobLoadList(true);
        if (request !== _jobSelectSeq) return;
        jobRenderJobPicker();
        const saved = list?.jobs.find(item => item.code === data.code);
        // 模型：GPT-6，思考强度：未知。旧文件可能标注了清单外的世界，不能误报为已有绑定。
        const marked = data.chain_world || saved?.world || '';
        const world = _jobChain?.chain[marked] ? marked : '';
        jobPickerView(true, world);
        let result = copy ? '已导入副本「' + data.code + '」。' : '已导入「' + job.name + '」。';
        if (!saved || !_jobChain) result += '请从作业集区顶部重新打开「配置作业链」核对分配。';
        else {
            if (!world) result += (marked ? '未匹配到世界' : '文件未标注世界') + '，请手动分配或设为默认作业集。';
            else if (_jobChain.chain[world] === data.code) result += '「' + world + '」已使用这份作业集。';
            else result += '「' + world + '」保留了原选择，可在高亮行改选。';
            result += '下次可从作业集区顶部的「配置作业链」进入。';
        }
        if (!updated) result += '未能设为当前作业集。';
        jobPickerFeedback(result, !updated || !saved || !_jobChain);
    } catch (e) {
        jobPickerFeedback('导入失败：' + e.message, true);
    } finally {
        jobPickerBusy(false);
        if (close) jobCloseJobPicker();
    }
}

function jobBindJobPicker() {
    const modal = document.getElementById('jobPickModal');
    if (!modal) return;
    const open = document.getElementById('jobPickBtn');
    if (open) open.addEventListener('click', jobOpenJobPicker);
    // 模型：GPT-6，思考强度：未知。复用原作业集弹窗，手机端和桌面端共用入口。
    document.getElementById('jobChainBtn').addEventListener('click', () => jobOpenJobPicker(true));
    document.getElementById('jpChainToggle').addEventListener('click', () => {
        jobPickerView(document.getElementById('jpChain').hidden);
        jobLoadList().then(jobRenderJobPicker);
    });
    const close = document.getElementById('jpClose');
    if (close) close.addEventListener('click', jobCloseJobPicker);
    // 模型：GPT-6，思考强度：未知。「完成」沿用关闭和写入保护。
    document.getElementById('jpDone').addEventListener('click', jobCloseJobPicker);
    // 模型：GPT-6，思考强度：未知。内层原生弹窗接管 Esc 和手机返回，取消时保留作业链的位置。
    const assignment = document.getElementById('jpAssignment');
    document.getElementById('jpAssignmentClose').addEventListener('click', () => assignment.close());
    assignment.addEventListener('click', e => {
        if (e.target !== assignment) return;
        const bounds = assignment.getBoundingClientRect();
        if (e.clientX < bounds.left || e.clientX > bounds.right || e.clientY < bounds.top || e.clientY > bounds.bottom) assignment.close();
    });
    // 底部：导出当前 / 导入文件
    const exp = document.getElementById('jpExport');
    if (exp) exp.addEventListener('click', jobExportJobset);
    const impBtn = document.getElementById('jpImport');
    const impFile = document.getElementById('jpImportFile');
    if (impBtn && impFile) {
        impBtn.addEventListener('click', function () { impFile.click(); });
        impFile.addEventListener('change', function () {
            const f = this.files && this.files[0];
            this.value = '';                 // 允许重复选同一个文件
            jobImportJobset(f);
        });
    }
    modal.addEventListener('click', function (e) {
        if (e.target === modal) jobCloseJobPicker();
    });
    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && !assignment.open && modal.classList.contains('jp-open')) jobCloseJobPicker();
    });
}

// 选中下拉项 → 载入该作业集到棋盘，并设为当前（供 endless_ref.json 使用）
// 选中「— 请选择 —」（空值）→ 清空编辑器，避免上一个作业集残留在场上
async function jobOnSelect(requestedCode) {
    const sel = document.getElementById('jobSelect');
    const code = typeof requestedCode === 'string' ? requestedCode : (sel ? sel.value : '');
    const msg = document.getElementById('jobStatus');
    const request = ++_jobSelectSeq;
    jobSyncPickLabel();    // 原生 change 事件触发时，先恢复到当前编辑的文件

    if (!code) {                       // ★ 切到「空白模板」= 清空所有设置
        if (jobResetEditor() === false) return;
        const updated = await jobSetCurrent('');
        if (request !== _jobSelectSeq) return;
        if (msg) {
            msg.textContent = updated ? '已清空（空白模板）' : '⚠️ 编辑器已清空，但未能清除当前作业集指向';
            msg.style.color = updated ? '#94a3b8' : '#d97706';
        }
        return;
    }

    try {
        const res = await fetch('/load_job?code=' + encodeURIComponent(code));
        const data = await res.json();
        if (request !== _jobSelectSeq) return;
        if (data.status !== 'success' || !data.job) {
            if (msg) { msg.textContent = '❌ ' + (data.msg || '载入失败'); msg.style.color = '#dc2626'; }
            return;
        }
        if (jobApplyLoaded(data.job, code) === false) return;
        const updated = await jobSetCurrent(code);
        if (request !== _jobSelectSeq) return;
        await jobLoadList();
        if (request !== _jobSelectSeq) return;
        if (msg) {
            const loaded = '已载入「' + (jobMeta.name || code) + '」';
            msg.textContent = updated ? '✅ ' + loaded : '⚠️ ' + loaded + '，但未能设为当前作业集';
            msg.style.color = updated ? '#22a65e' : '#d97706';
        }
    } catch (e) {
        if (request !== _jobSelectSeq) return;
        if (msg) { msg.textContent = '❌ 载入失败：' + e; msg.style.color = '#dc2626'; }
    }
}

// 清空编辑器到「空白作业集」状态（并写进本地缓存，刷新后依然是空白）
// quiet=true 只供已经确认过的载入和删除内部调用，最终缓存由调用方处理。
function jobResetEditor(quiet) {
    if (!quiet && !jobConfirmDiscard('新建空白作业集')) return false;
    // 每次换作业集更换对象，异步保存/删除据此判断是否仍在编辑原来的文件。
    jobMeta = { code: '', name: '', everyN: JOB_EVERY_DEFAULT };
    jobArmedSlot = 0;
    currentSlotEditing = -1;
    jobLastDrop = null;
    currentTable = 0;

    jobTables = [];
    jobNewTable();                     // 建一张干净的空白表（默认覆盖 1-149）

    // 模型：gpt-6.3-astra，思考强度：ultra
    // 局外选卡（作业集级）一并清空
    if (typeof jobOuterPick !== 'undefined') {
        jobOuterPick.order = [];
        jobOuterPick.mode = 'auto';
        delete jobOuterPick.dist;      // 分布建议（2026-12-08）跟着作业集一起清
        if (typeof jobOuterRefreshBadge === 'function') jobOuterRefreshBadge();
    }

    // 选择世界清空
    if (typeof jobSetWorldUI === 'function') jobSetWorldUI('', []);
    // 预留接口（作业集级）清空：world_chains / mode_check 回到「未启用」（§10.10）
    if (typeof jobReservedTopDefaults === 'function') jobReservedTopDefaults();
    // 标签清空（41-jobset-tags.js）
    if (typeof jobSetTags === 'function') jobSetTags([]);
    // 植物备注清空
    if (typeof jobSetPlantNotes === 'function') jobSetPlantNotes({});
    // 神器备注清空
    if (typeof jobSetArtifactNotes === 'function') jobSetArtifactNotes({});

    // 阵容表表单恢复默认
    const set = function (id, v) { const el = document.getElementById(id); if (el) el.value = v; };
    set('tfLineupMode', 'plants'); set('tfDeckNo', '1');

    boardEarly = jobBoardOrBlank([]);
    boardLate = jobBoardOrBlank([]);

    jobLoadTable(0, true);
    jobRenderTabs();
    jobRenderSlots();
    jobRenderSeqChains();
    jobHideCellDetail();

    // ★ 清空编辑器 = 换上下文：撤销栈作废（否则撤销会把上一个作业集的棋盘灌回来）
    if (typeof jobUndoReset === 'function') jobUndoReset();
    if (!quiet) {
        jobSyncPickLabel();
        jobDirtyMarkClean();
        jobSaveLocal();
    }
}

// 与 engine.JobSet.pick_table 一致。必须先读完所有表的 onRestart，才能排除特殊表。
function jobRestoreLevelCovers(tables) {
    const pool = jobLevelTableIndices(tables);
    const starts = tables.map(t => parseInt(t.from_level, 10) || 1);
    const stops = tables.map(t => parseInt(t.to_level, 10));
    if (!pool.some(i => Array.isArray(tables[i].levels))) {
        // 纯旧格式按起始关切换，第一张兜底。只排序索引，不改原表序和换表目标。
        pool.sort((a, b) => starts[a] - starts[b] || a - b);
        pool.forEach((i, n) => { stops[i] = n + 1 < pool.length ? starts[pool[n + 1]] : JOB_MAX_LV + 1; });
        starts[pool[0]] = 1;
    }
    tables.forEach(function (t, i) {
        if (Array.isArray(t.levels)) {
            t.cover = { picks: t.levels.slice() };
            return;
        }
        // 混合图层中没有 levels 的表仍按 [from_level, to_level) 判断。
        const stop = Number.isFinite(stops[i]) ? Math.min(stops[i], JOB_MAX_LV + 1) : JOB_MAX_LV + 1;
        t.cover = { picks: [] };
        for (let lv = Math.max(1, starts[i]); lv < stop; lv++) t.cover.picks.push(lv);
    });
}

// 旧文件可能只携带运行端阵容。与 engine._norm_plants 一样去空、去重并保留顺序。
function jobLegacyPlants(lineup) {
    if (!lineup || !Array.isArray(lineup.plants)) return null;
    return Array.from(new Set(lineup.plants.map(n => typeof n === 'string' ? n.trim() : '').filter(Boolean)));
}

// 文件和本地缓存共用校验、旧版迁移。这里只处理刚解析的临时表，全部成功后再替换编辑器。
// 文件存的是运行时字段，缓存存的是编辑器字段。老缓存里两者可能并存，应保留用户最后的编辑。
function jobPrepareTables(tables, fromCache) {
    if (!Array.isArray(tables) || !tables.length) {
        throw new Error('不是有效的作业集文件（缺 tables）');
    }
    function readField(editor, runtime) {
        if (fromCache && editor !== undefined) return editor;
        return runtime === undefined ? editor : runtime;
    }
    tables.forEach(function (t) {
        if (!t || typeof t !== 'object' || Array.isArray(t)) throw new Error('阵容表格式错误');
        if (t.slots && (typeof t.slots !== 'object' || Array.isArray(t.slots))) throw new Error('卡槽格式错误');
        if (!t.slots) {
            t.slots = {};
            (jobLegacyPlants(t.lineup) || []).forEach((name, i) => { t.slots[i + 1] = name; });
        }
        // ★ 失败后行为（每张表单独，2026-11-02）：旧作业集没有该字段 ->
        //   '' = 跟随 MAA 全局选项（runtime 不注入，行为与旧版一字不差）
        t.failAfter = jobNormFailAfter(readField(t.failAfter, t.fail_after));
        // ★ 重开换表（表级，2026-11-02）：旧作业集没有 -> {count:0,to:0} = 不切换
        t.onRestart = jobNormOnRestart(readField(t.onRestart, t.on_restart));
        delete t.fail_after;
        delete t.on_restart;
        for (let i = 1; i <= 8; i++) if (t.slots[i] === undefined) t.slots[i] = '';
        if (!Array.isArray(t.boardEarly)) t.boardEarly = [];
        if (!Array.isArray(t.boardLate)) t.boardLate = [];
        if (!t.slotModes || typeof t.slotModes !== 'object') t.slotModes = {};
        for (let s = 1; s <= 8; s++) { const k = 'card' + s; if (!t.slotModes[k]) t.slotModes[k] = 'once'; }
        // ★ 落子动作（喂豆/铲子/点击格子/未来扩展）由注册表驱动补默认值
        if (typeof JOB_BOARD_ACTIONS !== 'undefined') {
            JOB_BOARD_ACTIONS.forEach(function (act) {
                if (act && act.id && !t.slotModes[act.id]) t.slotModes[act.id] = 'once';
            });
        } else {
            if (!t.slotModes['feed']) t.slotModes['feed'] = 'once';
            if (!t.slotModes['shovel']) t.slotModes['shovel'] = 'once';
        }
        if (!t.waitAfter || typeof t.waitAfter !== 'object') t.waitAfter = {};
        // ---- boss 关独立配置 ----
        // ★ 旧作业集没有 boss* 字段 -> **保持 null**，boss 关只会等结算、不做种植。
        //   不自动从普通关拷贝（用户明确要求）。
        // ★ 2026-12-06：boss 关也能有收尾链 —— 恢复 bossEndOrder。
        // ★ 2026-12-07：触发改成与普通关统一「循环链跑满 N 圈」（endLoopCount）；
        //   「本关重开满 N 次」的触发已删除，读回时**丢掉** `bossEndAfterRestarts`。
        if (!t.bossSlotModes || typeof t.bossSlotModes !== 'object') t.bossSlotModes = {};
        if (!Array.isArray(t.bossSlotOrder)) t.bossSlotOrder = null;
        if (!Array.isArray(t.bossLoopOrder)) t.bossLoopOrder = null;
        if (!Array.isArray(t.bossEndOrder)) t.bossEndOrder = null;
        if ('bossEndAfterRestarts' in t) delete t.bossEndAfterRestarts;
        // ★ boss 收尾参数（2026-12-06）：null = 沿用普通关；非法值也归 null。
        if (t.bossEndAfterAction !== 'restart' && t.bossEndAfterAction !== 'settle'
            && t.bossEndAfterAction !== 'sub') t.bossEndAfterAction = null;
        if (t.bossEndSubAction !== 'once' && t.bossEndSubAction !== 'end'
            && t.bossEndSubAction !== 'loop') t.bossEndSubAction = null;
        if (!(typeof t.bossEndSettleMs === 'number' && t.bossEndSettleMs >= 0)) {
            t.bossEndSettleMs = null;
        }
        if (!t.bossWaitAfter || typeof t.bossWaitAfter !== 'object') t.bossWaitAfter = {};
        // ★ 2026-12-06：战前动作（§10.28，只作用于普通关）—— 只认 true/false，其余归 null
        const normal = t.non_boss || {};
        t.autoWave = readField(t.autoWave, normal.auto_wave);
        t.zombieSpeed = readField(t.zombieSpeed, normal.zombie_speed);
        ['autoWave', 'zombieSpeed'].forEach(function (k) {
            if (t[k] !== true && t[k] !== false) t[k] = null;
        });
        // 战前等待（毫秒）：非数字/负数归 0
        t.battleWaitMs = readField(t.battleWaitMs, t.battle_wait_ms);
        delete t.battle_wait_ms;
        if (!(typeof t.battleWaitMs === 'number' && t.battleWaitMs >= 0)) t.battleWaitMs = 0;
        // 收尾参数（仅普通关；endLastPostDelay 已删除，等待结算改用节点 timeout）
        if (t.endType !== 'loops') t.endType = 'detect';
        if (typeof t.endPostDelay !== 'number') t.endPostDelay = 15000;
        if (!(typeof t.endLoopCount === 'number' && t.endLoopCount >= 0)) t.endLoopCount = 3;
        if (t.endAfterAction !== 'restart' && t.endAfterAction !== 'settle') t.endAfterAction = 'sub';
        // 模型：GPT-6，思考强度：未知
        if (typeof t.endSettleMs !== 'number') t.endSettleMs = JOB_END_SETTLE_MS_DEFAULT;
        if (t.endSubAction !== 'once' && t.endSubAction !== 'end') t.endSubAction = 'loop';
        // 补给选取：数组（null/缺失都留空，由 jobSupplyList 填默认）
        if (!Array.isArray(t.supplyPicks)) t.supplyPicks = null;

        // ★ 预留接口字段（16-jobset-reserved.js，见 HANDOFF §10.10）：
        //   pre_battle / pick_favorite / pick_tiers —— 旧作业集没有这些字段，
        //   走默认值（空列表 / false / 空表），行为与旧版**完全一致**。
        if (fromCache) {
            if (typeof jobReservedDefaults === 'function') jobReservedDefaults(t);
        } else if (typeof jobReservedImport === 'function') jobReservedImport(t, t);

        // ★ 编队切换：squad（1..6）是运行时读的权威字段。
        //   读回来时同步成编辑器的 lineupMode / deckNo，
        //   这样「换阵」下拉框和编队号输入框能正确显示。
        //   · squad 是合法 1..6 -> lineupMode='deck', deckNo=它
        //   · 否则                -> 'plants'，编队号给个默认 1（但不生效）
        const _sq = Number(fromCache && t.lineupMode !== undefined
            ? (t.lineupMode === 'deck' ? t.deckNo : null)
            : (t.squadEnabled === false ? null : t.squad));
        if (Number.isInteger(_sq) && _sq >= 1 && _sq <= 6) {
            t.lineupMode = 'deck';
            t.deckNo = _sq;
        } else {
            t.lineupMode = 'plants';
            if (!t.deckNo) t.deckNo = 1;
        }
        delete t.squad;   // 编辑器内部只留 lineupMode/deckNo，导出时再由 jobBuild 生成
        delete t.squadEnabled;

        // ---- boss 关阵容（boss_lineup 是运行时有效值；编辑器状态字段优先）----
        //   bossLineupMode: '' = 沿用普通关 | 'plants' | 'deck'
        //   bossSlots: boss 关槽位覆盖层，三态 —— key 不存在=沿用 / null=已删除 / 字符串=覆盖
        //   旧作业集没有这些字段 -> '' + {} = boss 完全沿用普通关（行为与旧版一致）
        const _bsq = Number(t.boss_squad);
        const _bsqValid = Number.isInteger(_bsq) && _bsq >= 1 && _bsq <= 6;
        const bossPlants = jobLegacyPlants(t.boss_lineup);
        // 空字符串明确表示沿用，不能把导出的有效编队号误当成独立设置。
        if (!['', 'plants', 'deck'].includes(t.bossLineupMode)) {
            t.bossLineupMode = _bsqValid ? 'deck' : (bossPlants && bossPlants.length ? 'plants' : '');
        }
        if (t.bossLineupMode === 'deck' && _bsqValid && (!fromCache || t.bossDeckNo === undefined)) {
            t.bossDeckNo = _bsq;
        } else if (!t.bossDeckNo || !Number.isFinite(Number(t.bossDeckNo))) {
            t.bossDeckNo = 1;
        }
        delete t.boss_squad;
        const hasBossSlots = t.bossSlots && typeof t.bossSlots === 'object' && !Array.isArray(t.bossSlots);
        if (!hasBossSlots) t.bossSlots = {};
        // 旧文件可能仅有完整选卡，覆盖层只是空壳。缓存中用户刚清空的覆盖和显式删除的槽位优先。
        if (t.bossLineupMode === 'plants' && bossPlants && (!fromCache || !hasBossSlots)
                && Object.values(t.bossSlots).every(v => v === '' || v === undefined)) {
            // 导出数组会跳过空槽。与沿用阵容相同就保持原槽号，等统一压实再搬。
            const inherited = jobSlotPlants(t.slots);
            if (inherited.length !== bossPlants.length || inherited.some((name, i) => name !== bossPlants[i])) {
                for (let i = 1; i <= 8; i++) {
                    const name = bossPlants[i - 1] || '';
                    // Boss 比普通关少的槽必须标为删除，否则再导出时会补回普通关的植物。
                    if (name !== t.slots[i]) t.bossSlots[i] = name || null;
                }
            }
        }
        if (t.artifact === undefined) t.artifact = (t.lineup && t.lineup.artifact) || null;
        if (t.bossArtifact === undefined) t.bossArtifact = (t.boss_lineup && t.boss_lineup.artifact) || null;
        // 文件中是下划线字段，缓存优先保留最新编辑（含显式清空）。
        t.artifactBody = readField(t.artifactBody, t.artifact_body) || null;
        t.bossArtifactBody = readField(t.bossArtifactBody, t.boss_artifact_body) || null;
        delete t.artifact_body;
        delete t.boss_artifact_body;
        // 可再生的导出和编译结果不进入自动缓存或每一步撤销快照。
        delete t.boss_lineup;
        delete t.lineup;
        delete t.compiled;
        // （innerWaits 已移除：从未有过消费者，纯遗留字段）
        // 三条链的顺序（缺了会让链条顺序错乱 / 收尾链看起来是空的）
        if (!Array.isArray(t.slotOrder)) t.slotOrder = null;
        if (!Array.isArray(t.loopOrder)) t.loopOrder = null;
        if (!Array.isArray(t.endOrder)) t.endOrder = null;
        // 模型：GPT-6，思考强度：未知。导入时服务直接编译原文件，末波入口必须与编辑器一致。
        // 本地草稿只保存步骤引用，导出时才重建 chain_blocks。
        if (typeof jobNormalizeBlockPlan === 'function') {
            for (const field of ['blockPlan', 'bossBlockPlan']) {
                const boss = field === 'bossBlockPlan';
                const source = t[field];
                const runtime = (boss ? t.boss : t.non_boss)?.chain_blocks;
                if (source != null) t[field] = jobNormalizeBlockPlan(source, boss);
                if (fromCache) continue;
                const plan = t[field];
                const versions = [source?.version, plan?.version, runtime?.version];
                if (!versions.includes(2)) continue;
                if (versions.some(v => v !== 2) || !Array.isArray(runtime.blocks)
                    || plan.blocks.length !== runtime.blocks.length || plan.blocks.some((b, i) => {
                        const run = runtime.blocks[i];
                        return !run || b.id !== run.id || b.enabled !== run.enabled
                            || (b.enter === 'wave') !== (run.enter === 'wave');
                    })) {
                    throw new Error('末波进入条件与执行计划不一致，请从原编辑器重新导出作业集。');
                }
            }
        }
        delete t.non_boss;
        delete t.boss;
        // 棋盘落点补齐 mode/seq（旧数据没有这两个字段）
        ['boardEarly', 'boardLate'].forEach(function (bk) {
            t[bk].forEach(function (rowArr) {
                if (!Array.isArray(rowArr)) throw new Error('棋盘行格式错误');
                rowArr.forEach(function (cellItems) {
                    if (!Array.isArray(cellItems)) throw new Error('棋盘格格式错误');
                    cellItems.forEach(function (it) {
                        if (!it || typeof it !== 'object' || Array.isArray(it)) throw new Error('落子格式错误');
                        if (typeof it.mode !== 'string') it.mode = 'loop';
                    });
                });
            });
        });

        if (typeof t.label !== 'string') t.label = '';
        if (!Number.isInteger(t.colorIdx) || t.colorIdx < 0) t.colorIdx = null;
        if (typeof t.color !== 'string' || !/^#[0-9a-f]{6}$/i.test(t.color)) delete t.color;
        if (typeof t.iconPlant !== 'string') t.iconPlant = '';
        if (!['auto', 'color', 'plant'].includes(t.iconMode)) t.iconMode = t.iconPlant ? 'plant' : 'auto';
        if (fromCache && !Array.isArray(t.levels) && t.cover && Array.isArray(t.cover.picks))
            t.levels = t.cover.picks.slice();
    });
    jobRestoreLevelCovers(tables);
    return tables;
}

// 自动选卡以外的模式不从文件导入植物，但本地缓存应保留用户临时切换前的选择。
function jobRestoreOuterPick(raw, fromCache) {
    // 模型：gpt-6.3-astra，思考强度：ultra
    const _op = raw && typeof raw === 'object' ? raw : {};
    const mode = typeof _op.mode === 'string' ? _op.mode.trim() : '';
    const preferred = [_op.order, _op.plants].filter(Array.isArray).flat()
        .map(name => typeof name === 'string' ? name.trim() : '').filter(Boolean);
    // 与 JobSet 一致，旧文件未配置时复用。先判断原始名单，再过滤不属于黄框的手选项。
    // 没有关联文件的新建草稿继续沿用编辑器默认值。
    const auto = mode === 'auto' || _op.fill_remaining === true || preferred.length > 0
        || (fromCache && !jobMeta.code);
    jobOuterPick.mode = mode === 'oneclick' || mode === 'confirm' ? mode : (auto ? 'auto' : 'confirm');
    const keep = fromCache || jobOuterPick.mode === 'auto';
    jobOuterPick.order = keep ? jobOuterEffective(preferred) : [];
    const dist = {};
    if (_op.dist && typeof _op.dist === 'object') {
        for (const rarity of ['白', '绿', '蓝', '紫', '橙']) {
            const n = parseInt(_op.dist[rarity], 10);
            if (Number.isFinite(n) && n >= 0) dist[rarity] = n;
        }
    }
    if (Object.keys(dist).length) jobOuterPick.dist = dist;
    else delete jobOuterPick.dist;
    if (typeof jobOuterRefreshBadge === 'function') jobOuterRefreshBadge();
}

// 模型：GPT-6，思考强度：未知。普通导入在写文件前已确认放弃草稿，避免保存完成后再问一次。
function jobApplyLoaded(job, code, imported, confirmed) {
    const tables = jobPrepareTables(job && job.tables, false);
    if (!confirmed && !jobConfirmDiscard(imported ? '导入文件' : '载入作业集')) return false;
    jobResetEditor(true);
    jobMeta.code = code || (typeof job.code === 'string' ? job.code : '');
    jobMeta.name = typeof job.name === 'string' ? job.name : '';
    jobMeta.detached = !!imported;
    jobMeta.everyN = (Number.isFinite(+job.everyN) && +job.everyN >= 1)
        ? Math.floor(+job.everyN) : JOB_EVERY_DEFAULT;
    jobTables = tables;
    // jobNextFreeColorIdx 按全局表列表分配色块，必须等新表全部到位。
    jobTables.forEach(jobNormalizeCover);
    currentTable = 0;
    // 选择世界（旧作业集没有该字段 -> 未选择）
    if (typeof jobSetWorldUI === 'function') jobSetWorldUI(job.world, job.sub_worlds);
    // 标签（旧作业集没有该字段 -> 无标签）
    if (typeof jobSetTags === 'function') jobSetTags(job.tags);
    // 植物备注（旧作业集没有该字段 -> 空）
    if (typeof jobSetPlantNotes === 'function') jobSetPlantNotes(job.plant_notes);
    // 神器备注（旧作业集没有该字段 -> 空）
    if (typeof jobSetArtifactNotes === 'function') jobSetArtifactNotes(job.artifact_notes);
    jobRestoreOuterPick(job.outer_pick, false);
    // ★ 预留接口（作业集级）：world_chains（按世界换阵容）/ mode_check（正赛检查）
    //   旧作业集没有这两个字段 -> 回到「未启用」，行为不变（见 §10.10）。
    if (typeof jobReservedTopImport === 'function') jobReservedTopImport(job);
    // ★ 旧作业集里可能带着"中间空槽"（老版本允许卸中间槽 / 手写 JSON）——
    //   卡槽必须从槽1 起连续（游戏卡条紧排），所以载入即压实（42-jobset-batch.js）。
    //   ★ 必须在 jobLoadTable 之前：压实要改各表自己的 boardEarly/boardLate。
    if (typeof jobCompactAllTables === 'function') {
        try {
            const _cp = jobCompactAllTables();
            if (_cp.tables) console.info('[compact] 载入时压实了 ' + _cp.tables + ' 张表（普通关 ' + _cp.normal + ' / boss ' + _cp.boss + ' 个槽）');
        } catch (e) { console.warn('[compact] 载入压实失败', e); }
    }
    jobLoadTable(0, true);
    jobRenderTabs();
    jobFillForm();
    jobRenderSlots();
    jobRenderSeqChains();
    // ★ 载入新的作业集 = 换上下文：撤销栈整体作废（绝不跨作业集撤销）
    if (typeof jobUndoReset === 'function') jobUndoReset();
    jobSyncPickLabel();
    if (imported) jobDirtyMarkUnsaved();
    else jobDirtyMarkClean();
    jobSaveLocal();
    // 模型：GPT-6，思考强度：未知。导入成功时弹窗仍在最上层，暂存备注提示，避免在背后过期。
    if (_jobPickerBusy && confirmed) document.getElementById('jobPickModal').dataset.notesCode = code;
    else if (typeof jobPromptViewNotes === 'function') jobPromptViewNotes(job.name || code);
}

// 删除当前选中的作业集
async function jobDelete() {
    const sel = document.getElementById('jobSelect');
    const msg = document.getElementById('jobStatus');
    const code = sel ? sel.value : '';
    if (!code) {
        if (msg) { msg.textContent = '请先载入要删除的本地作业集'; msg.style.color = '#d97706'; }
        return;
    }
    if (code !== jobMeta.code || jobMeta.detached) {
        jobSyncPickLabel();
        if (msg) { msg.textContent = '选择与正在编辑的作业集不一致，已取消删除'; msg.style.color = '#dc2626'; }
        return;
    }
    if (jobMeta.writing) return;
    const context = jobMeta;
    const label = jobMeta.name || code;
    const warning = jobIsDirty() ? '未保存的改动也会丢失。\n' : '';
    if (!window.confirm('确定删除作业集「' + label + '」（' + code + '）？\n' + warning + '此操作不可恢复。')) return;
    const before = JSON.stringify(jobBuild());
    context.writing = true;
    try {
        const res = await fetch('/delete_job', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ code: code })
        });
        const data = await res.json();
        if (context !== jobMeta) return;
        if (data.status !== 'success') {
            if (msg) { msg.textContent = '❌ ' + (data.msg || '删除失败'); msg.style.color = '#dc2626'; }
            return;
        }
        // 等待服务器时新做的编辑不在删除确认范围内，保留为草稿。
        if (before !== JSON.stringify(jobBuild())) {
            jobMeta.detached = true;
            jobDirtyMarkUnsaved();
            jobSaveLocal();
            if (msg) { msg.textContent = '已删除原文件，后续改动已保留为草稿'; msg.style.color = '#d97706'; }
        } else {
            jobResetEditor(true);
            jobDirtyMarkClean();
            jobClearLocal();
            if (msg) { msg.textContent = '✅ 已删除「' + label + '」'; msg.style.color = '#22a65e'; }
        }
        jobSyncPickLabel();
        await jobLoadList();
    } catch (e) {
        if (context === jobMeta && msg) { msg.textContent = '❌ 删除失败：' + e; msg.style.color = '#dc2626'; }
    } finally {
        context.writing = false;
    }
}

// ============================================================
// 远程作业集入口：「🌐 远程作业集」按钮 -> 选择弹窗
//   · ⬆ 上传本地作业集（走 GitHub Issue 提交，待接入）
//   · ⬇ 下载远程作业集（跳转远程作业集网站，地址在 JOB_REMOTE_SITE）
// ============================================================

// ★ 远程作业集网站地址（GitPages，2026-10-10 上线）
const JOB_REMOTE_SITE = 'https://daoyanxiaoz.github.io/maapvz-remote-assignment-set-integration/index.html';

// 入口弹窗的样式（注入一次）
(function _jobRemoteInjectStyle() {
    if (document.getElementById('jobRemoteStyle')) return;
    const st = document.createElement('style');
    st.id = 'jobRemoteStyle';
    st.textContent =
        '@keyframes jobRemotePop { from { opacity:0; transform:scale(.94) translateY(6px); } to { opacity:1; transform:none; } }\n' +
        '.job-remote-panel { animation: jobRemotePop .18s ease-out both; }\n' +
        '.job-remote-opt { display:flex; flex-direction:column; align-items:center; gap:6px; flex:1;' +
        ' padding:16px 10px; border:1px solid #e2e8f0; border-radius:10px; background:#fff;' +
        ' cursor:pointer; text-align:center; transition:border-color .15s, background .15s, transform .12s; }\n' +
        '.job-remote-opt:hover { border-color:#3b82f6; background:#eff6ff; transform:translateY(-2px); }\n' +
        '.job-remote-opt .opt-ico { font-size:26px; }\n' +
        '.job-remote-opt .opt-title { font-size:14px; font-weight:700; color:#1e293b; }\n' +
        '.job-remote-opt .opt-desc { font-size:11px; color:#94a3b8; margin-top:2px; line-height:1.5; }\n';
    document.head.appendChild(st);
})();

function _jobRemoteEnsureModal(id, title, bodyHtml) {
    let modal = document.getElementById(id);
    if (modal) return modal;
    modal = document.createElement('div');
    modal.id = id;
    modal.style.cssText =
        'display:none; position:fixed; top:0; left:0; width:100%; height:100%;' +
        'background:rgba(15,23,42,0.5); z-index:10100; justify-content:center; align-items:center;';
    modal.innerHTML =
        '<div class="job-remote-panel" style="background:#fff; padding:20px 24px; border-radius:14px;' +
        ' max-width:420px; width:90%; box-shadow:0 8px 24px rgba(0,0,0,0.25); position:relative;">' +
        '  <button class="job-remote-close" style="position:absolute; top:10px; right:12px;' +
        '   border:none; background:none; font-size:16px; cursor:pointer; color:#94a3b8;">✕</button>' +
        '  <div style="font-size:16px; font-weight:700; margin-bottom:12px;">' + title + '</div>' +
        '  <div class="job-remote-body" style="font-size:13px; color:#334155;">' + bodyHtml + '</div>' +
        '</div>';
    document.body.appendChild(modal);
    modal.querySelector('.job-remote-close').onclick = function () {
        modal.style.display = 'none';
    };
    return modal;
}

function _jobRemoteShow(id, title, bodyHtml) {
    const modal = _jobRemoteEnsureModal(id, title, bodyHtml);
    modal.style.display = 'flex';
}

// 选择弹窗：上传 or 下载
function jobRemoteMenuOpen() {
    let modal = document.getElementById('jobRemoteMenu');
    if (!modal) {
        modal = document.createElement('div');
        modal.id = 'jobRemoteMenu';
        modal.style.cssText =
            'display:none; position:fixed; top:0; left:0; width:100%; height:100%;' +
            'background:rgba(15,23,42,0.5); z-index:10099; justify-content:center; align-items:center;';
        modal.innerHTML =
            '<div class="job-remote-panel" style="background:#fff; padding:22px 24px; border-radius:14px;' +
            ' max-width:430px; width:90%; box-shadow:0 8px 24px rgba(0,0,0,0.25); position:relative;">' +
            '  <button id="jobRemoteMenuClose" style="position:absolute; top:10px; right:12px;' +
            '   border:none; background:none; font-size:16px; cursor:pointer; color:#94a3b8;">✕</button>' +
            '  <div style="font-size:17px; font-weight:700; margin-bottom:4px;">🌐 远程作业集</div>' +
            '  <div style="font-size:12px; color:#94a3b8; margin-bottom:14px;">分享你的打法，或抄别人的</div>' +
            '  <div style="display:flex; gap:12px;">' +
            '  <button class="job-remote-opt" id="jobRemoteUpload">' +
            '    <span class="opt-ico">⬆️</span>' +
            '    <span class="opt-title">上传本地作业集</span>' +
            '    <div class="opt-desc">把当前作业集分享到远程仓库（走 Issue 提交）</div>' +
            '  </button>' +
            '  <button class="job-remote-opt" id="jobRemoteDownload">' +
            '    <span class="opt-ico">⬇️</span>' +
            '    <span class="opt-title">下载远程作业集</span>' +
            '    <div class="opt-desc">打开远程作业集网站，挑一个抄回来</div>' +
            '  </button>' +
            '  </div>' +
            '</div>';
        document.body.appendChild(modal);
        document.getElementById('jobRemoteMenuClose').onclick = function () {
            modal.style.display = 'none';
        };
        document.getElementById('jobRemoteUpload').onclick = function () {
            modal.style.display = 'none';
            jobRemoteUploadOpen();
        };
        document.getElementById('jobRemoteDownload').onclick = function () {
            modal.style.display = 'none';
            jobRemoteDownloadOpen();
        };
    }
    modal.style.display = 'flex';
}

// 上传弹窗（占位壳——接入时往 body 填表单）
function jobRemoteUploadOpen() {
    _jobRemoteShow('jobRemoteUploadModal', '⬆️ 上传本地作业集', '');
}

// 下载：跳转远程作业集网站（地址在 JOB_REMOTE_SITE）
function jobRemoteDownloadOpen() {
    if (JOB_REMOTE_SITE) {
        window.open(JOB_REMOTE_SITE, '_blank');
        return;
    }
    _jobRemoteShow('jobRemoteDownloadModal', '⬇️ 下载远程作业集',
        '<div style="color:#94a3b8; padding:18px 0; text-align:center;">远程作业集网站建设中，敬请期待～</div>');
}

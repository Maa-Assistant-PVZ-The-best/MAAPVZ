// 作业集选择和世界分配共用同一弹窗。保留全局打开、渲染入口供有机主题包装。
let _jobPickerBusy = false;

function jobPickerFeedback(message, warning) {
    const line = document.getElementById('jpFeedback');
    line.textContent = message;
    line.classList.toggle('jp-warning', !!warning);
}

function jobPickerBusy(busy) {
    _jobPickerBusy = busy;
    document.querySelectorAll('#jpChain .jp-choice, #jpImport, #jpChainToggle, #jpClose, #jpDone, #jpBody .jp-item').forEach(el => { el.disabled = busy; });
}

function jobPickerView(chain, importWorld) {
    // 复用作业集窗口，导入和手动打开走同一个视图。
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
    // 文件按钮传入 click 事件，只有显式 true 打开作业链。
    jobPickerView(chain === true);
    jobRenderJobPicker();
    modal.classList.add('jp-open');
    // 每次打开都重新拉一遍列表（别的窗口可能刚保存/删过）
    jobLoadList().then(jobRenderJobPicker);
}

function jobCloseJobPicker() {
    // 写入过程中保留反馈，避免用户误以为关闭弹窗能撤销已提交的操作。
    if (_jobPickerBusy) return;
    const modal = document.getElementById('jobPickModal');
    if (modal) modal.classList.remove('jp-open');
    delete document.getElementById('jpChain').dataset.importWorld;
    // 普通导入后先配置作业链，关闭窗口时再提示查看本次载入的备注。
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
        // 普通作业集列表也显示文件标注的主世界。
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

function jobBindJobPicker() {
    const modal = document.getElementById('jobPickModal');
    if (!modal) return;
    const open = document.getElementById('jobPickBtn');
    if (open) open.addEventListener('click', jobOpenJobPicker);
    // 复用原作业集弹窗，手机端和桌面端共用入口。
    document.getElementById('jobChainBtn').addEventListener('click', () => jobOpenJobPicker(true));
    document.getElementById('jpChainToggle').addEventListener('click', () => {
        jobPickerView(document.getElementById('jpChain').hidden);
        jobLoadList().then(jobRenderJobPicker);
    });
    const close = document.getElementById('jpClose');
    if (close) close.addEventListener('click', jobCloseJobPicker);
    // 「完成」沿用关闭和写入保护。
    document.getElementById('jpDone').addEventListener('click', jobCloseJobPicker);
    // 内层原生弹窗接管 Esc 和手机返回，取消时保留作业链的位置。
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

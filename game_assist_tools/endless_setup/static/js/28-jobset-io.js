// 本地文件读写和当前编辑上下文。列表与选中项分别按请求序号防止旧响应覆盖新状态。
// ★ 作业集列表缓存：选择弹窗（#jobPickModal）从这份缓存渲染
let _jobListCache = [];
let _jobBlockCompiler = 0;
let _jobListSeq = 0;
let _jobSelectSeq = 0;  // 连续点选或导入时，只应用最后一次读取结果
// 链按本地文件代码绑定，独立于编辑器当前选中的文件和撤销栈。
let _jobChain = null;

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
        _jobChain = jobReadWorldChain(data);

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

// ★ 导出当前显示的作业集：浏览器直接下载 JSON（导出的是编辑器里的最新状态，
//   不依赖有没有保存过 —— 走 jobBuild() 现算）。
function jobExportJobset() {
    const msg = document.getElementById('jobStatus');
    let data;
    try {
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

// 普通导入保存后载入，链内导入只更新本地文件和映射，保留当前棋盘。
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
        // 普通导入继续载入棋盘，链内导入仅配置。成功后共用同一份分配结果。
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
        // 旧文件可能标注了清单外的世界，不能误报为已有绑定。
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

// 普通导入在写文件前已确认放弃草稿，避免保存完成后再问一次。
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
    // 导入成功时弹窗仍在最上层，暂存备注提示，避免在背后过期。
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

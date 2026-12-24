
// ============================================================
// 作业集本地缓存（刷新网页不丢配置）
// ============================================================
const jobEditorInstall = document.querySelector?.('meta[name="maapvz-editor-install"]')?.content;
const JOBSET_LS_KEY = jobEditorInstall ? 'maapvz_jobset_v1:' + jobEditorInstall : 'maapvz_jobset_v1';
let _jobSaveTimer = null;

function jobSaveLocal() {
    // ★ 撤销栈的统一记录点（2026-10-30）：
    //   全仓所有「改数据」的入口最后都会调 jobSaveLocal()，所以在这里拍快照
    //   能一次覆盖落子 / 拖链条 / 切形态 / 改等待 / 补给 / 收尾参数 …
    //   内容没变会被 jobUndoRecord 自动去重，不会灌一堆无意义条目。
    if (typeof jobUndoRecord === 'function') { try { jobUndoRecord(); } catch (e) { console.warn('[undo] record', e); } }
    if (_jobSaveTimer) clearTimeout(_jobSaveTimer);
    _jobSaveTimer = setTimeout(jobFlushLocal, 300);
}

// 页面在防抖期间关闭时，补写最后一次编辑。只写缓存，不重复记录撤销。
function jobFlushLocal() {
    clearTimeout(_jobSaveTimer);
    _jobSaveTimer = null;
    try {
        jobSyncForm();
        // jobIsDirty 经 jobBuild 同步两块棋盘，避免重复深拷贝。
        const dirty = typeof jobIsDirty === 'function' && jobIsDirty();
        if (typeof jobIsDirty !== 'function') jobSaveCurrentBoard();
        const data = {
            // 只存草稿标记，避免在缓存中再复制一份完整的作业集。
            dirty,
            meta: {
                code: jobMeta.code || '',
                name: jobMeta.name || '',
                detached: !!jobMeta.detached,
                version: '1.0',
                // 选择世界：主适配世界 + 副世界（运行时与 GUI「选择世界」比对告警）
                world: jobGetWorld(),
                sub_worlds: jobGetSubWorlds(),
                // ★ 作业集级参数：识别速率。
                //   ★ 滑动时长「总水阀」(swipeMs) 已删除（2026-12-06）——
                //     滑动时长只有每步段上的 ms，缺省固定 80ms（见 24）。
                everyN: jobGetEveryN()
            },
            reserved: typeof jobReservedTopExport === 'function' ? jobReservedTopExport() : undefined,
            currentTable: currentTable,
            tables: jobTables,
            rarityFilter: plantRarityFilter,
            // 作业集标签（41-jobset-tags.js）
            tags: (typeof jobGetTags === 'function') ? jobGetTags() : [],
            // 植物备注（阶数/挂件标注，38-jobset-notes.js）
            plantNotes: (typeof jobGetPlantNotes === 'function') ? jobGetPlantNotes() : {},
            // 神器备注（阶数标注，2026-10-25）
            artifactNotes: (typeof jobGetArtifactNotes === 'function') ? jobGetArtifactNotes() : {},
            // 局外选卡（作业集级；32-jobset-outer.js）
            outerPick: (typeof jobOuterPick !== 'undefined')
                ? {
                    plants: (jobOuterPick.plants || []).slice(),
                    mode: jobOuterPick.mode || 'auto',
                    order: (jobOuterPick.order || []).slice(),
                    // 分布建议（纯标注）：没设过就不写这个键
                    dist: (jobOuterPick.dist && typeof jobOuterPick.dist === 'object')
                        ? Object.assign({}, jobOuterPick.dist) : undefined
                }
                : { plants: [], mode: 'auto', order: [] }
        };
        localStorage.setItem(JOBSET_LS_KEY, JSON.stringify(data));
    } catch (e) { console.warn('[jobset] 本地保存失败', e); }
}

function jobLoadLocal() {
    try {
        const raw = localStorage.getItem(JOBSET_LS_KEY);
        if (!raw) return false;
        const data = JSON.parse(raw);
        jobTables = jobPrepareTables(data && data.tables, true);
        jobTables.forEach(jobNormalizeCover);
        const m = data.meta || {};
        // 元信息只有「名字 + 代码」（代码/版本/最大关卡输入框已移除）
        jobMeta.name = typeof m.name === 'string' ? m.name : '';
        jobMeta.code = typeof m.code === 'string' ? m.code : '';
        jobMeta.detached = !!m.detached;
        if (data.dirty && typeof jobDirtyMarkUnsaved === 'function') jobDirtyMarkUnsaved();
        // 识别结算速率（高级设置）；旧数据没有 -> 用默认 10
        jobMeta.everyN = (Number.isFinite(+m.everyN) && +m.everyN >= 1)
            ? Math.floor(+m.everyN) : JOB_EVERY_DEFAULT;
        // ★ 滑动时长「总水阀」(m.swipeMs) 已删除（2026-12-06）：旧缓存里的该字段
        //   一律忽略；也不再往用户段里固化缺省值（缺省固定 80ms，编译端兜底）。
        // 选择世界（旧缓存没有 -> 未选择）
        jobSetWorldUI(m.world, m.sub_worlds);
        // 标签（旧缓存没有 -> 无标签）
        if (typeof jobSetTags === 'function') jobSetTags(data.tags);
        // 植物备注（旧缓存没有 -> 空）
        if (typeof jobSetPlantNotes === 'function') jobSetPlantNotes(data.plantNotes);
        // 神器备注（旧缓存没有 -> 空）
        if (typeof jobSetArtifactNotes === 'function') jobSetArtifactNotes(data.artifactNotes);
        if (typeof data.rarityFilter === 'string') plantRarityFilter = data.rarityFilter;
        if (typeof jobOuterPick !== 'undefined') jobRestoreOuterPick(data.outerPick, true);
        if (typeof jobReservedTopImport === 'function') jobReservedTopImport(data.reserved);
        currentTable = Math.min(Math.max(0, parseInt(data.currentTable) || 0), jobTables.length - 1);
        return true;
    } catch (e) { console.warn('[jobset] 本地恢复失败', e); return false; }
}

function jobClearLocal() {
    clearTimeout(_jobSaveTimer);
    _jobSaveTimer = null;
    try { localStorage.removeItem(JOBSET_LS_KEY); } catch (e) {}
}


// ---- 选择世界（主/副）的读写函数 jobGetWorld/jobGetSubWorlds/jobSetWorldUI
//      已挪到 37-jobset-world.js（立绘轮播弹窗版），这里只留调用 ----


function jobInit() {
    window.addEventListener('pagehide', function () {
        if (_jobSaveTimer !== null) jobFlushLocal();
    });
    // 选择世界弹窗（立绘轮播选主世界 + 图库多选副世界）
    if (typeof jobWorldInit === 'function') jobWorldInit();
    // 备注配置弹窗（神器/植物总览 + 阶数/挂件标注）
    if (typeof jobNotesInit === 'function') jobNotesInit();
    // 作业集标签（备注弹窗顶部那排「点一下就挂上」，41-jobset-tags.js）
    if (typeof jobTagInit === 'function') jobTagInit();
    // 表格映射对照（🔍 把别的作业集的棋盘叠加到当前棋盘）
    if (typeof jobRefInit === 'function') jobRefInit();
    // ★ 设置总览弹窗（工具栏「📋 总览」，47-jobset-overview.js）
    //   47 的 <script> 排在最后，但本函数由 window.onload 触发 -> 那时它已加载
    if (typeof jobOverviewInit === 'function') jobOverviewInit();
    // ★ 前端外观快捷开关（工具栏「📋 总览」右边那颗，18-frontend-ask.js）
    //   只是本机 UI 偏好，不碰作业集数据；标签由它自己同步成"当前那套"。
    if (typeof jobFrontendBindToolbar === 'function') jobFrontendBindToolbar();

    // 优先恢复本地缓存（刷新网页不丢配置），否则新建一张表
    const restored = jobLoadLocal();
    if (!restored) jobNewTable();
    // ★ 从本地缓存恢复的旧数据同样可能有"中间空槽" -> 载入即压实
    //   （必须早于 jobLoadTable：压实改的是各表自己的 boardEarly/boardLate）
    if (typeof jobCompactAllTables === 'function') {
        try { jobCompactAllTables(); } catch (e) { console.warn('[compact] 本地缓存压实失败', e); }
    }
    jobLoadTable(currentTable, true);   // skipSave：避免用空棋盘覆盖已恢复的数据
    jobLoadFavs();                      // 恢复右键收藏（localStorage）
    if (typeof jobOuterLoadFavs === 'function') jobOuterLoadFavs();   // 局外选卡收藏（与局内分开）

    // ★ 预加载自定义动作的坐标表（coords.json）——
    //   这样「更多->自定义动作」和「⚙ 调配参数」点开就是现成的类别/坐标列表
    if (typeof jobFetchCoords === 'function') jobFetchCoords();
    jobBindEndParams();                 // 收尾参数面板的输入监听
    jobRenderEndParams();               // 初始显隐（按当前棋盘是否有收尾落子）
    jobRenderSlots();
    jobBindBoardMore();                 // 左侧落子区「更多」弹窗的事件绑定
    // 键盘快捷键：W/S 切换槽位，F 切换该槽位的形态（= 所属的链）
    jobInstallSlotHotkeys();
    // ⚠️ 必须带 catch：jobLoadPlants 内部是 fetch('/plants')，一旦失败 Promise 会静默 reject，
    //    .then 永不执行 → 槽位面板就一直是空的（不报错，只是没内容）。
    jobLoadPlants().then(function () {
        jobRenderSlots();                 // 头像需要 plantCache，加载完成后再渲染一次
        if (restored) jobRenderPlantGrid();
    }).catch(function (e) {
        console.warn('[jobset] 植物列表加载失败', e);
        jobRenderSlots();                 // 至少把槽位框架渲染出来（没有头像也要能选中/落子）
        setStatus('⚠️ 植物列表加载失败（仅缺头像）—— 请确认 Flask 在运行，然后 Ctrl+F5');
    });
    jobLoadList();       // 选择跟随恢复出的作业集，不能用服务器 current 覆盖本地草稿
    if (restored) setStatus('已恢复上次编辑的配置（本地缓存）');

    // 事件绑定：阵容表的 新建/删除/排序/改名 已全部搬进「布局配置」弹窗
    // （34-jobset-layout.js 的 jobBindLayout，下面 init 末尾绑定）。

    // ============ 补给选取（boss 关专属）============
    const spToggle = document.getElementById('supplyToggle');
    if (spToggle) {
        // 点「补给选取」直接弹窗（与「可选补给项」同一个窗）
        spToggle.addEventListener('click', function () { jobOpenSupplyPicker(); });
    }
    // 弹窗：关闭 / 完成 / 点遮罩关闭 / Esc 关闭
    const spClose = document.getElementById('supplyPickerClose');
    if (spClose) spClose.addEventListener('click', jobCloseSupplyPicker);
    const spDone = document.getElementById('supplyPickerDone');
    if (spDone) spDone.addEventListener('click', jobCloseSupplyPicker);
    const spModal = document.getElementById('supplyPicker');
    if (spModal) {
        spModal.addEventListener('click', function (e) {
            if (e.target === spModal) jobCloseSupplyPicker();   // 点遮罩关闭
        });
    }
    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape') jobCloseSupplyPicker();
    });

    // ============ 取消格内项目（多选）弹窗 ============
    const ccClose = document.getElementById('ccClose');
    if (ccClose) ccClose.addEventListener('click', jobCloseCancelPicker);
    const ccOk = document.getElementById('ccOk');
    if (ccOk) ccOk.addEventListener('click', jobConfirmCancelPicker);
    const ccModal = document.getElementById('cellCancelPicker');
    if (ccModal) {
        ccModal.addEventListener('click', function (e) {
            if (e.target === ccModal) jobCloseCancelPicker();
        });
    }
    // Esc 由 jobBindCellQueue 逐层处理，避免多选和队列同时关闭。
    const spReset = document.getElementById('supplyReset');
    if (spReset) {
        spReset.addEventListener('click', function () {
            const t = jobTables[currentTable];
            if (!t) return;
            if (!window.confirm('恢复默认补给顺序？当前设置会丢失。')) return;
            t.supplyPicks = SUPPLY_DEFAULTS.slice(0, 5).map(function (d) {
                return { id: d.id, name: d.name, img: d.img };
            });
            jobSaveLocal();
            jobRenderSupply();
            setStatus('↺ 已恢复默认补给顺序');
        });
    }
    jobSyncSupplyVisibility();

    // 高级设置（识别结算速率）
    jobBindAdv();

    // 步骤设置弹窗（每步的 ⚙：插入等待 / 调配参数）
    if (typeof jobBindStepCfg === 'function') jobBindStepCfg();

    // 作业集选择弹窗（📂 按钮 -> 空白模板 + 本地作业集列表）
    if (typeof jobBindJobPicker === 'function') jobBindJobPicker();

    // 复制阵容弹窗（📋 按钮 -> 把其它阵容表的内容拷进当前表）
    if (typeof jobBindTableCopy === 'function') jobBindTableCopy();

    // 删除植物弹窗（槽位胶囊 ✕ -> 「只删本表 / 删所有表」二选一；42-jobset-batch.js）
    if (typeof jobBindPlantDelete === 'function') jobBindPlantDelete();

    // 格内落子顺序方块窗（右键多落点格子 -> 拖拽改本格顺序；43-jobset-cell-queue.js）
    if (typeof jobBindCellQueue === 'function') jobBindCellQueue();

    // ★ 战前动作弹窗（「⏱ 战前动作」按钮；21-jobset-levels.js，设计见 HANDOFF §10.28）
    if (typeof jobBindBattlePre === 'function') jobBindBattlePre();

    // 布局配置弹窗（🗺 按钮 -> 1-149 关图层覆盖）
    if (typeof jobBindLayout === 'function') jobBindLayout();

    ['tfLineupMode','tfDeckNo','tfBossLineupMode','tfBossDeckNo','tfFailAfter'].forEach(function (id) {
        const el = document.getElementById(id);
        if (!el) return;
        el.addEventListener('input', jobSyncForm);
        el.addEventListener('change', jobSyncForm);
    });
    document.getElementById('tfLineupMode').addEventListener('change', () => {
        document.getElementById('tfDeckBox').style.display = document.getElementById('tfLineupMode').value === 'deck' ? 'inline-flex' : 'none';
    });
    document.getElementById('tfBossLineupMode').addEventListener('change', () => {
        document.getElementById('tfBossDeckBox').style.display = document.getElementById('tfBossLineupMode').value === 'deck' ? 'inline-flex' : 'none';
    });
    const _jp = document.getElementById('jobsetPanel');
    if (_jp) {
        // 注意：#jobSelect 也在这个面板里，它的 change 会冒泡到这里。
        // 若不过滤，「切换作业集」会先触发 jobSaveLocal → 把当前(?旧)棋盘写回 → 覆盖刚载入的数据。
        const _panelGuard = function (e) {
            const t = e.target;
            if (t && (t.id === 'jobSelect' || t.id === 'jobSaveBtn' || t.id === 'jobDeleteBtn' || t.id === 'jobDownloadBtn' || t.id === 'jobRefreshBtn')) return;
            jobSaveLocal();
        };
        _jp.addEventListener('input', _panelGuard);
        _jp.addEventListener('change', _panelGuard);
    }
    document.getElementById('jobSaveBtn').addEventListener('click', jobSave);
    // 棋盘下方的「🧹 清空棋盘」按钮（普通关 / boss 关各一个）
    const _cbE = document.getElementById('clearBoardEarly');
    if (_cbE) _cbE.addEventListener('click', function () { jobClearBoardUI(false); });
    const _cbL = document.getElementById('clearBoardLate');
    if (_cbL) _cbL.addEventListener('click', function () { jobClearBoardUI(true); });
    const _sel = document.getElementById('jobSelect');
    if (_sel) _sel.addEventListener('change', jobOnSelect);
    const _del = document.getElementById('jobDeleteBtn');
    if (_del) _del.addEventListener('click', jobDelete);
    const _dl = document.getElementById('jobDownloadBtn');
    if (_dl) _dl.addEventListener('click', jobRemoteMenuOpen);
    const _rf = document.getElementById('jobRefreshBtn');
    if (_rf) _rf.addEventListener('click', function () { jobLoadList(); });
    // 手机专用「⤢ 放大 / 适应」棋盘开关（桌面 CSS 里 display:none，这里绑定无害）
    const _bz = document.getElementById('boardZoomBtn');
    if (_bz) _bz.addEventListener('click', function () { jobToggleBoardZoom(); });
    if (typeof jobRestoreBoardZoom === 'function') jobRestoreBoardZoom();
    jobInitSeqDrawer();   // 右侧「种植顺序」抽屉
    jobRenderSeqChains();
    document.getElementById('plantPickerClose').addEventListener('click', jobClosePicker);
    document.getElementById('plantSearch').addEventListener('input', jobRenderPlantGrid);
    document.getElementById('plantPicker').addEventListener('click', (e) => {
        if (e.target === document.getElementById('plantPicker')) jobClosePicker();
    });
    document.addEventListener('keydown', (e) => {
        const picker = document.getElementById('plantPicker');
        if (!picker || picker.style.display === 'none') return;
        if (e.key === 'Escape') { jobClosePicker(); return; }
        // 在搜索框里打字时不抢按键
        const inSearch = e.target && e.target.id === 'plantSearch';
        if (e.key === 'Enter') { e.preventDefault(); jobConfirmPick(); return; }
        if (inSearch) return;
        const k = (e.key || '').toLowerCase();
        if (k === 'w' || e.key === 'ArrowUp') { e.preventDefault(); jobMovePick(-1); }
        else if (k === 's' || e.key === 'ArrowDown') { e.preventDefault(); jobMovePick(1); }
        else if (k === 'a' || e.key === 'ArrowLeft') { e.preventDefault(); jobMovePick(-5); }
        else if (k === 'd' || e.key === 'ArrowRight') { e.preventDefault(); jobMovePick(5); }
    });
    if (!restored || !jobIsDirty()) jobDirtyMarkClean();
}


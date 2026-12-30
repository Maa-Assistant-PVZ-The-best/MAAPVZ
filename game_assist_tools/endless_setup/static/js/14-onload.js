
// ============================================================
// 14. 事件绑定与初始化
// ============================================================
window.onload = async function() {
    enableTooltips('[data-tooltip]');
    observeNewElements();

    slotRemarksEarly = Array(8).fill('');
    slotRemarksLate = Array(7).fill('');
    renderSlotRemarks();
    initBoards();
    renderAllBoards();
    initTabs();

    const container = document.getElementById('optionTree');
    buildOptionUI(container, getRootOptionNames());
    const currentTab = document.querySelector('.tab.active')?.dataset.tab || 'early';
    renderQuickSwitches(currentTab);
    document.querySelector('.tab[data-tab="early"]').click();

    isBatchMode = true;   // 批量放置开关已移除

    renderRightPanelSwitches();
    updateRightPanelSwitches();

    const returnLateInput = document.getElementById('customReturnLate');
    if (returnLateInput) {
        returnLateInput.value = currentValues['frame_wj_custom_回到后期']?.data?.关卡 || '';
        returnLateInput.addEventListener('input', function() {
            const val = this.value.trim();
            if (!currentValues['frame_wj_custom_回到后期']) {
                currentValues['frame_wj_custom_回到后期'] = { data: {} };
            }
            currentValues['frame_wj_custom_回到后期'].data.关卡 = val;
            if (val !== '') {
                currentValues['自定义布阵'] = { index: 1 };
            }
            updatePreview();
        });
    }

    // 导入按钮事件（导入/导出/复制等旧工具栏按钮已移除，保留空值保护）
    const _impBtn = document.getElementById('importBtn');
    if (_impBtn) _impBtn.addEventListener('click', function() {
        const f = document.getElementById('importFileInput');
        if (f) f.click();
    });
    const _impFile = document.getElementById('importFileInput');
    if (_impFile) _impFile.addEventListener('change', function(e) {
        const file = e.target.files[0];
        if (!file) return;
        const reader = new FileReader();
        reader.onload = function(ev) {
            importFromJSONText(ev.target.result);
        };
        reader.readAsText(file);
        this.value = '';
    });

    // 撤销/重做按钮
    const _undo = document.getElementById('undoBtn');
    if (_undo) _undo.addEventListener('click', undoBoard);
    const _redo = document.getElementById('redoBtn');
    if (_redo) _redo.addEventListener('click', redoBoard);

    // 旧工具栏的 导出/默认选项/复制 已移除；对应的输入框也没了，
    // 这里一律补空值保护，避免任何一个缺失元素中断 onload（后面所有绑定都会失效）
    const _exp = document.getElementById('exportBtn');
    if (_exp) _exp.addEventListener('click', exportJSON);
    const _def = document.getElementById('loadDefaultBtn');
    if (_def) _def.addEventListener('click', loadDefaults);
    const _cp = document.getElementById('copyBtn');
    if (_cp) _cp.addEventListener('click', copyPreview);

    ['configName','controllerName','resourceName','taskEntry'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.addEventListener('input', updatePreview);
    });

    currentValues['无尽模式'] = { index: 1 };

    // 初始化间隔区域
    initLateFeedIntervals();
    updateLateFeedIntervalsVisibility();
    initEarlyFeedIntervals();
    updateEarlyFeedIntervalsVisibility();

    // 初始渲染
    updatePreview();
    loadDefaults();

    // 恢复缓存的首次绘制就会规范化并写回链条。动作清单未就绪时，
    // jobGetChainOrder 会把加速等合法动作当成未知键删掉，事后重绘无法恢复。
    document.body.inert = true;
    const ready = typeof jobLoadActions === 'function' && await jobLoadActions();
    document.body.inert = false;
    if (!ready) {
        const retry = document.createElement('button');
        retry.type = 'button';
        retry.className = 'btn btn-primary';
        retry.textContent = '动作清单加载失败，已保留本地草稿。点击重新加载';
        retry.addEventListener('click', () => location.reload());
        document.body.replaceChildren(retry);
        return;
    }

    // loadDefaults 会重置棋盘，必须在其之后再恢复本地缓存。
    jobInit();
    jobRenderGenActions();

    // 地图机制层数据（static/data/mech.json，40-jobset-mech.js）异步载入：
    // 到达后自己补一次棋盘重绘（首屏 renderBoard 早于数据，那时机制层是空操作）。
    // 纯显示层 —— 加载失败只提示，不影响作业集编辑。
    if (typeof jobMechLoad === 'function') jobMechLoad();

    // ★ 2026-12-10：手动维护的对照表改走 JSON（用户要求「用 json 管理资源」）。
    //   全部异步 + 到达后补画，与 mech.json / plants.json 同一套模式：
    //     数据文件统一放 static/data/（用户要求建一个文件夹归类）
    //     static/data/worlds.json   -> JOB_WORLDS + JOB_WORLD_IMG（20 读，37 填立绘）
    //     static/data/tags.json     -> JOB_TAG_GROUPS + JOB_TAGS（41）
    //     static/data/pendants.json -> JOB_PENDANTS + JOB_PENDANT_IMG（38）
    //     static/data/refs.json     -> 稀有度/配色/属性定义（38）+ 神器类型名/体型名（35）
    //   ⚠️ 引用点全在函数里（点开弹窗才读），所以「到达前为空」不会画错东西。
    //   ⚠️ 必须放在 jobInit() 之后：jobInit 里会渲染槽位/标签等，那些渲染函数
    //      读的是空数据（无害），数据到达后各自补画一次。
    if (typeof jobLoadWorlds === 'function') jobLoadWorlds();
    if (typeof jobLoadTags === 'function') jobLoadTags();
    if (typeof jobLoadRefs === 'function') jobLoadRefs();
    if (typeof jobLoadArtifactRefs === 'function') jobLoadArtifactRefs();
    if (typeof jobUiRuntime !== 'undefined') jobUiRuntime.start();
};

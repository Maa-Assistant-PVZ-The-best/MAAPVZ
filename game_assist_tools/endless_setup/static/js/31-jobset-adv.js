
// ============================================================
// 高级设置（作业集级）
//
//   · 入口：作业集工具栏右侧的「⚙ 高级设置」按钮。
//   · 「识别结算速率」= BatchSwipe 的 every:N
//       每执行 N 次动作识别一遍「有没有结算」，命中即停本批、跟随 next。
//       识别本身耗时，N 太小（如 1）会让动作明显变慢。
//       默认 10。链跑完后会直接进 next，那里还会识别一次，所以不必在链尾补查。
//   · 存进作业集顶层字段 everyN，跟随作业集保存 / 导出。
// ============================================================

const JOB_EVERY_DEFAULT = 10;

// 取当前作业集的识别结算速率（读 jobMeta，缺省 10）
function jobGetEveryN() {
    const v = +(jobMeta && jobMeta.everyN);
    if (!Number.isFinite(v) || v < 1) return JOB_EVERY_DEFAULT;
    return Math.floor(v);
}

// 打开高级设置弹窗（回填当前值）
function jobOpenAdv() {
    const modal = document.getElementById('jobAdvModal');
    if (!modal) return;
    const input = document.getElementById('jobAdvEvery');
    if (input) input.value = jobGetEveryN();
    const uiSel = document.getElementById('jobFrontendSel');
    if (uiSel) uiSel.value = jobGetFrontendMode();
    modal.classList.add('ja-open');
}

function jobCloseAdv() {
    const modal = document.getElementById('jobAdvModal');
    if (modal) modal.classList.remove('ja-open');
}

// 写回识别结算速率
function jobSetEveryN(v) {
    let n = parseInt(v, 10);
    if (!Number.isFinite(n) || n < 1) n = JOB_EVERY_DEFAULT;
    jobMeta.everyN = n;
    jobSaveLocal();
}

// ---- 前端外观（经典 / 有机，判据在 17-frontend-mode.js）----
// ★ 只存本机 localStorage，**不进作业集 JSON**，也不调 jobSaveLocal（不是数据改动）。
// ★ 切换 = 存 + 自动刷新（17 的 jobFrontendCommit，三个入口共用，见 HANDOFF §10.25）。
function jobGetFrontendMode() {
    return typeof jobFrontendMode === 'function' ? jobFrontendMode() : 'classic';
}

function jobSetFrontendMode(v) {
    if (typeof jobFrontendCommit === 'function') {
        const r = jobFrontendCommit(v);
        if (typeof jobFrontendSyncToolbar === 'function') jobFrontendSyncToolbar();
        if (r.overridden) {
            setStatus('⚠️ 地址栏 ?ui= 正在覆盖本次打开；已记住「' + r.label + '」，去掉参数后刷新才生效');
        } else if (!r.changed) {
            setStatus('前端外观：' + r.label + '（未变化）');
        }
        return r.mode;
    }
    // 兜底（17 未加载）：只存不刷新
    if (typeof jobFrontendSet !== 'function') return 'classic';
    const mode = jobFrontendSet(v);
    const label = typeof jobFrontendLabel === 'function' ? jobFrontendLabel(mode) : mode;
    setStatus('已选「' + label + '」，刷新页面生效');
    return mode;
}

// 绑定（初始化时调一次）
function jobBindAdv() {
    const modal = document.getElementById('jobAdvModal');
    if (!modal) return;

    const open = document.getElementById('jobAdvBtn');
    if (open) open.addEventListener('click', jobOpenAdv);

    const close = document.getElementById('jobAdvClose');
    if (close) close.addEventListener('click', jobCloseAdv);

    modal.addEventListener('click', function (e) {
        if (e.target === modal) jobCloseAdv();
    });

    const input = document.getElementById('jobAdvEvery');
    if (input) {
        // change 而不是 input：避免打字中途（如删空）被强行改成默认值
        input.addEventListener('change', function () {
            jobSetEveryN(this.value);
            this.value = jobGetEveryN();
        });
    }

    // 前端外观：换完立刻存，但**不自动刷新**（用户按提示 Ctrl+F5）
    const uiSel = document.getElementById('jobFrontendSel');
    if (uiSel) {
        uiSel.addEventListener('change', function () {
            jobSetFrontendMode(this.value);
            this.value = jobGetFrontendMode();
            // 工具栏那颗「🌿 界面」也要跟着变（同一份数据，两处入口）
            if (typeof jobFrontendSyncToolbar === 'function') jobFrontendSyncToolbar();
        });
    }

    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape') jobCloseAdv();
    });
}

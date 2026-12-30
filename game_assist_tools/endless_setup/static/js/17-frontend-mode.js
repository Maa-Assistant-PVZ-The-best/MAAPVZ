// 17. 仅管理本机界面偏好。新增外观在这里登记，工具栏、首次选择和高级设置共用。
// id 用作存储和 URL 的稳定键。默认沿用经典交互，shell 指定有机交互层（44 与 48~51 互斥）。
const JOB_FRONTEND_KEY = 'jobFrontend';
const JOB_FRONTENDS = [
    { id: 'classic', label: '经典', description: '蓝白配色，网格选植物' },
    {
        id: 'organic', label: '有机', description: '草绿配色，支持植物轮盘和链条星图',
        aliases: ['新', 'new', '1', 'on'], shell: 'organic', css: '/static/css/organic.css'
    }
];

// v1 主题继承内置外观。v2 独立页面使用经典编辑器作为功能宿主。
function jobFrontendSyncThemes() {
    for (let i = JOB_FRONTENDS.length - 1; i >= 0; i--) {
        if (JOB_FRONTENDS[i].theme || JOB_FRONTENDS[i].pack) JOB_FRONTENDS.splice(i, 1);
    }
    for (const { id, theme } of jobThemes.load()) {
        const base = JOB_FRONTENDS.find(mode => mode.id === theme.base);
        JOB_FRONTENDS.push({
            id, theme, shell: base.shell, css: base.css, label: theme.name,
            description: theme.description || '基于' + base.label + '界面'
        });
    }
    for (const [id, pack] of jobUiLibrary.list()) {
        JOB_FRONTENDS.push({ id, pack, label: pack.name, description: '完整前端 · ' + (pack.description || '含 JavaScript') });
    }
}

function jobFrontendDefinition(value) {
    const key = String(value ?? '').trim().toLowerCase();
    return JOB_FRONTENDS.find(item => item.id === key)
        || JOB_FRONTENDS.find(item => !item.theme && !item.pack && (item.label.toLowerCase() === key || item.aliases?.includes(key)))
        || JOB_FRONTENDS[0];
}

function jobFrontendLabel(mode) { return jobFrontendDefinition(mode).label; }
function jobFrontendNorm(value) { return jobFrontendDefinition(value).id; }

// URL 覆盖（?ui=xxx）——只对本次打开有效
function jobFrontendOverride() {
    try {
        const v = new URLSearchParams(location.search).get('ui');
        if (!v) return '';
        return jobFrontendNorm(v);
    } catch (e) { return ''; }
}

// 当前模式：URL 覆盖 > localStorage > 默认 classic
function jobFrontendMode() {
    const ov = jobFrontendOverride();
    if (ov) return ov;
    try {
        const raw = localStorage.getItem(JOB_FRONTEND_KEY);
        if (raw) return jobFrontendNorm(raw);
    } catch (e) { /* 隐私模式 / 存储被禁 -> 经典 */ }
    return JOB_FRONTENDS[0].id;
}

function jobFrontendIsOrganic() {
    return jobFrontendDefinition(jobFrontendMode()).shell === 'organic';
}

// 写选择（供 ⚙ 高级设置 / 工具栏 / 首次横条调；不负责刷新）
function jobFrontendSet(mode) {
    const m = jobFrontendNorm(mode);
    try { localStorage.setItem(JOB_FRONTEND_KEY, m); } catch (e) { /* ignore */ }
    return m;
}

// 切换内置样式仍按原逻辑刷新。独立前端的加载和卸载不重建经典编辑器。
//   三个入口（教学横条 / 工具栏那颗 / ⚙ 高级设置下拉）都只调这一个函数，别再各写一遍。
//   · 内置模式真的变了才刷新；
//   · `?ui=` 覆盖期间只写存储、不刷新 —— 刷新后仍是覆盖值，等于没变；
//   · 刷新前先在状态栏说一句，避免"点了没反应"的错觉；
//   · 160ms 让 setStatus 先画出来；此时若有未保存改动，45 的 beforeunload 会拦一下
//     （用户取消就停在原页面，横条里还有「立即刷新」兜底）。
function jobFrontendCommit(mode) {
    const ov = jobFrontendOverride();
    const before = jobFrontendMode();
    const m = jobFrontendSet(mode);
    const label = jobFrontendLabel(m);
    if (ov) return { mode: m, changed: false, overridden: true, label: label };
    // 独立前端和经典编辑器共用同一份状态，切换时保留撤销栈和草稿。
    const next = jobFrontendDefinition(m);
    if ((next.pack || jobFrontendDefinition(before).pack) && (next.pack || m === 'classic') &&
        !document.body.classList.contains('ob-on') && !document.body.dataset.jobTheme) {
        if (m !== before) jobUiRuntime.activate(next);
        else if (next.pack) jobUiRuntime.resume();
        return { mode: m, changed: false, overridden: false, label };
    }
    if (m !== before) {
        try { if (typeof setStatus === 'function') setStatus('🎨 界面切换为「' + label + '」，正在刷新…'); } catch (e) { }
        setTimeout(function () { try { location.reload(); } catch (e) { } }, 160);
        return { mode: m, changed: true, overridden: false, label: label };
    }
    return { mode: m, changed: false, overridden: false, label: label };
}

// 页面启动时只加载所选外观。其余样式不影响本页。
function jobFrontendApplyCss() {
    const mode = jobFrontendDefinition(jobFrontendMode());
    if (jobFrontendIsOrganic()) document.body.classList.add('ob-on');
    function sheet(id, url) {
        if (!url || document.getElementById(id)) return;
        const link = document.createElement('link');
        link.id = id;
        link.rel = 'stylesheet';
        link.href = url;
        document.head.appendChild(link);
    }
    sheet('jobFrontendCss', mode.css);
    if (mode.theme) {
        document.body.dataset.jobTheme = mode.id;
        jobThemes.apply(document.body, mode.theme);
        sheet('jobPlayerThemeCss', '/static/css/jobset-theme.css');
    }
}

jobFrontendSyncThemes();
jobFrontendApplyCss();

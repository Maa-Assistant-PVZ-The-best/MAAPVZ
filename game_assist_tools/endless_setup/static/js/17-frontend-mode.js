// ============================================================
// 17. 前端外观：经典 / 有机（2026-12-05）
//
//   · 两套前端共用**同一份 index.html 与同一份数据层**：
//       「经典」= 仓库原有界面（44 手机壳 + 右缘链条抽屉 + 网格选植物）
//       「有机」= 覆盖层（48~51：标尺/碎裂/标本展/植物轮盘/星体舞台/载入动画/三屏手机壳）
//     有机层不做任何数据读写，全部转调原函数（AGENTS 铁律 9）。
//   · 用户选择：⚙ 高级设置 →「前端外观」；默认「经典」；
//     **切换后刷新（Ctrl+F5）才生效** —— 有机层是在启动时"装配"的
//     （包全局函数 / 搬 #seqChains / 换手机壳），热拆卸风险远大于收益。
//   · 存储：localStorage['jobFrontend']；★ 只是**本机 UI 偏好**，不写进作业集 JSON。
//   · 调试覆盖：URL 带 ?ui=organic / ?ui=classic 时**只影响本次打开**，不读也不写存储。
//   · ★ 门控唯一出口 = jobFrontendIsOrganic()：
//       有机层每个文件（48~51）首行自检，不命中直接 return；
//       「经典手机壳」44 反过来自检，命中就 return。
//     所以本文件必须排在 16 之后、20 之前 —— 上面两个消费者都排在它后面
//     （index.html 的 <script> 顺序就是契约）。
// ============================================================

const JOB_FRONTEND_KEY = 'jobFrontend';
const JOB_FRONTEND_CSS = '/static/css/organic.css';
const JOB_FRONTEND_MODES = ['classic', 'organic'];
const JOB_FRONTEND_NAMES = { classic: '经典', organic: '有机' };

// 显示名（弹窗 / 状态栏文案的唯一来源）
function jobFrontendLabel(mode) {
    return JOB_FRONTEND_NAMES[jobFrontendNorm(mode)];
}

// 归一化：认 id，也认中文名 / 常见写法；非法值一律回「经典」
function jobFrontendNorm(v) {
    const s = String(v == null ? '' : v).trim().toLowerCase();
    if (s === 'organic' || s === '有机' || s === '新' || s === 'new' || s === '1' || s === 'on') return 'organic';
    return 'classic';
}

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
    return 'classic';
}

function jobFrontendIsOrganic() {
    return jobFrontendMode() === 'organic';
}

// 写选择（供 ⚙ 高级设置 / 工具栏 / 首次横条调；不负责刷新）
function jobFrontendSet(mode) {
    const m = jobFrontendNorm(mode);
    try { localStorage.setItem(JOB_FRONTEND_KEY, m); } catch (e) { /* ignore */ }
    return m;
}

// ★ 2026-12-05（用户实报「切换 ui 后不会刷新，必须要主动刷新」）：切换 = 存偏好 + **自动刷新**。
//   三个入口（教学横条 / 工具栏那颗 / ⚙ 高级设置下拉）都只调这一个函数，别再各写一遍。
//   · 模式**真的变了**才刷新（点的是当前那套 -> 什么都不做，白刷一次很烦）；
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
    if (m !== before) {
        try { if (typeof setStatus === 'function') setStatus('🎨 界面切换为「' + label + '」，正在刷新…'); } catch (e) { }
        setTimeout(function () { try { location.reload(); } catch (e) { } }, 160);
        return { mode: m, changed: true, overridden: false, label: label };
    }
    return { mode: m, changed: false, overridden: false, label: label };
}

// 有机层样式表：只在有机模式下注入。
//   · 不放进 index.html 的 <link>，是为了让经典模式**一个字节都不加载**；
//   · 有机模式下它在 body 末尾注入（与 48~51 同一时刻），首次绘制可能先看到经典一瞬，
//     这是可以接受的代价（换成 media="not all" 预载就不会闪，但经典模式要多下 30KB）。
function jobFrontendApplyCss() {
    if (!jobFrontendIsOrganic()) return;
    if (document.getElementById('jobFrontendCss')) return;
    const link = document.createElement('link');
    link.id = 'jobFrontendCss';
    link.rel = 'stylesheet';
    link.href = JOB_FRONTEND_CSS;
    document.head.appendChild(link);
    document.body.classList.add('ob-on');           // 有机层代码 / 测试的唯一判据
}

jobFrontendApplyCss();

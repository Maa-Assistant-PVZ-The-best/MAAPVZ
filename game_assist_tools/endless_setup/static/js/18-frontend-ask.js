// ============================================================
// 18-frontend-ask.js —— 首次「选一套界面」提示（2026-12-05）
//
// ★ 需求原话：「初次载入看完教学后，可以自由选择使用哪套前端」。
//   所以这个提示**只由教学完成触发**（36-jobset-guide.js 派 `job-guide-done`），
//   不在首屏硬弹、不挡操作（底部一条不遮屏幕的横条）。
// ★ 只问一次：选完（或按 ✕ 保持经典）就记 localStorage['jobFrontendAsked']，
//   之后想改就回「⚙ 高级设置 → 前端外观」——那里是唯一常驻入口。
// ★ 不碰数据：只写 jobFrontend（本机 UI 偏好），不调 jobSaveLocal、不进作业集 JSON。
// ★ 为什么用 createElement 而不是 innerHTML 拼串：本文件的按钮 id 要能被
//   tests/repro_organic.js 的假 DOM 看到（假 DOM 不解析 innerHTML）。
// ============================================================
(function () {
'use strict';

const ASKED_KEY = 'jobFrontendAsked';
const ASK_ID = 'jobFrontendAsk';

function asked() {
    try { return localStorage.getItem(ASKED_KEY) === '1'; } catch (e) { return true; }
}
function markAsked() {
    try { localStorage.setItem(ASKED_KEY, '1'); } catch (e) { /* 无痕模式等：忽略 */ }
}

// 该不该问：问过 / 地址栏临时指定 / 已经选了非经典 —— 都不问
function shouldAsk() {
    if (asked()) return false;
    if (typeof jobFrontendOverride === 'function' && jobFrontendOverride()) return false;
    if (typeof jobFrontendMode === 'function' && jobFrontendMode() !== 'classic') return false;
    return true;
}

function setStatusSafe(msg) {
    try {
        if (typeof setStatus === 'function') setStatus(msg);
    } catch (e) { /* ignore */ }
}

function mk(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
}

function removeBar() {
    const n = document.getElementById(ASK_ID);
    if (n && n.parentNode) n.parentNode.removeChild(n);
}

// 换完自动刷新（17 的 jobFrontendCommit 负责 reload）；这里只把横条改成
// 「正在刷新…」+「立即刷新」兜底 —— 万一被 45 的 beforeunload（未保存改动）拦下，
// 用户还有一颗按钮可点，不会卡在半路。
function showReloader(bar, label) {
    const row = document.createElement('div');
    row.className = 'jfa-row';
    row.appendChild(mk('span', 'jfa-done', '已切换为「' + label + '」，正在刷新…（没自动跳就点右边）'));

    const go = mk('button', 'jfa-btn jfa-primary', '立即刷新');
    go.type = 'button';
    go.id = 'jobFrontendReload';
    go.onclick = function () { location.reload(); };
    row.appendChild(go);

    const later = mk('button', 'jfa-btn', '稍后');
    later.type = 'button';
    later.id = 'jobFrontendLater';
    later.onclick = function () { removeBar(); };
    row.appendChild(later);

    bar.innerHTML = '';
    bar.className = 'jfa-bar jfa-done-bar';
    bar.appendChild(row);
}

function choose(mode) {
    markAsked();
    const bar = document.getElementById(ASK_ID);
    if (typeof jobFrontendCommit === 'function') {          // 存 + 自动刷新（唯一出口在 17）
        const r = jobFrontendCommit(mode);
        syncToolbar();
        if (!r.changed) { if (bar) removeBar(); return; }
        if (bar) showReloader(bar, r.label);
        return;
    }
    // 兜底（17 没加载时）：只存不刷新
    const label = typeof jobFrontendLabel === 'function' ? jobFrontendLabel(mode) : mode;
    if (typeof jobFrontendSet === 'function') jobFrontendSet(mode);
    if (bar) showReloader(bar, label);
}

function show() {
    if (document.getElementById(ASK_ID)) return;

    const bar = document.createElement('div');
    bar.id = ASK_ID;
    bar.className = 'jfa-bar';
    bar.setAttribute('role', 'dialog');
    bar.setAttribute('aria-label', '选择界面外观');

    const title = mk('div', 'jfa-title', '界面外观：你想用哪一套？');
    const desc = mk('div', 'jfa-desc', '两套功能完全一样 —— 只换皮。以后随时可在「⚙ 高级设置 → 前端外观」里切换。');
    const row = document.createElement('div');
    row.className = 'jfa-row';

    const classic = mk('button', 'jfa-btn', '经典（现在的界面）');
    classic.type = 'button';
    classic.id = 'jobFrontendPickClassic';
    classic.onclick = function () { choose('classic'); };
    row.appendChild(classic);

    const organic = mk('button', 'jfa-btn jfa-primary', '有机（新皮肤）');
    organic.type = 'button';
    organic.id = 'jobFrontendPickOrganic';
    organic.onclick = function () { choose('organic'); };
    row.appendChild(organic);

    // ✕ = 保持经典，并且不再问（想改去高级设置）
    const close = mk('button', 'jfa-close', '✕');
    close.type = 'button';
    close.id = 'jobFrontendAskClose';
    close.title = '保持经典，不再提示';
    close.onclick = function () { choose('classic'); };

    bar.appendChild(close);
    bar.appendChild(title);
    bar.appendChild(desc);
    bar.appendChild(row);
    document.body.appendChild(bar);
}

// 教学看完（36 在「完成 / 看完了」两个出口派这个事件）
document.addEventListener('job-guide-done', function () {
    if (!shouldAsk()) return;
    // 让教学气泡先淡出（180ms）再出现，别两个浮层抢位置
    setTimeout(function () { if (shouldAsk()) show(); }, 420);
});

// 供测试与手动调试：window.jobFrontendAsk()
window.jobFrontendAsk = function () { if (shouldAsk()) show(); return shouldAsk(); };

/* ============================================================
 * 工具栏快捷开关（2026-12-05，用户要求「在总览旁边加一个切换 ui 的选项」）
 *
 *   · 位置：`#jobOverviewBtn`（📋 总览）右边那颗，id = jobFrontendBtn；
 *   · 标签永远显示**当前**是哪套（「🌿 界面：经典 / 有机」），点一下切另一套；
 *   · 和 ⚙ 高级设置 里的下拉、首次横条是**同一份数据**（localStorage['jobFrontend']）；
 *   · 切换只改偏好、不刷新：提示 Ctrl+F5（有机层是启动时装配的，热切风险大）；
 *   · `?ui=` 覆盖时标签显示覆盖值，title 说明"这次不写存储"。
 * ============================================================ */
const TOOLBAR_ID = 'jobFrontendBtn';

function syncToolbar() {
    const b = document.getElementById(TOOLBAR_ID);
    if (!b) return;
    const mode = typeof jobFrontendMode === 'function' ? jobFrontendMode() : 'classic';
    const name = typeof jobFrontendLabel === 'function' ? jobFrontendLabel(mode) : mode;
    b.textContent = '🌿 界面：' + name;
    const ov = typeof jobFrontendOverride === 'function' ? jobFrontendOverride() : '';
    b.title = ov
        ? '本次由地址栏 ?ui=' + ov + ' 临时指定；点一下仍会记住你的选择，去掉参数并刷新后生效'
        : '在两套界面之间切换（经典 / 有机）。切换后按 Ctrl+F5 刷新生效；也可以去「⚙ 高级设置 → 前端外观」改';
    // 有机态给个淡淡的绿（样式在 base.css 的 .btn.jf-organic，无 !important）
    if (b.classList) b.classList.toggle('jf-organic', mode === 'organic');
}

function onToolbarClick() {
    if (typeof jobFrontendCommit !== 'function') return;     // 唯一出口在 17：存 + 自动刷新
    const cur = typeof jobFrontendMode === 'function' ? jobFrontendMode() : 'classic';
    const next = cur === 'organic' ? 'classic' : 'organic';
    const r = jobFrontendCommit(next);
    syncToolbar();
    if (r.overridden) {
        setStatusSafe('⚠️ 地址栏 ?ui= 正在覆盖本次打开；已记住「' + r.label + '」，去掉参数后刷新才生效');
    } else if (!r.changed) {
        setStatusSafe('已经是「' + r.label + '」了');
    }
}

function bindToolbar() {
    const b = document.getElementById(TOOLBAR_ID);
    if (!b) return;
    if (b.dataset && b.dataset.jfaBound === '1') return;      // jobInit 可能被调用多次
    if (b.dataset) b.dataset.jfaBound = '1';
    b.addEventListener('click', onToolbarClick);
    syncToolbar();
}

window.jobFrontendBindToolbar = bindToolbar;
window.jobFrontendSyncToolbar = syncToolbar;
})();

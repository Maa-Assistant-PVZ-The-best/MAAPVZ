// 18. 界面选择。教学完成后提示一次，平时从工具栏或高级设置选择。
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

function shouldAsk() {
    return !asked() && !jobFrontendOverride() && jobFrontendMode() === JOB_FRONTENDS[0].id;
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
    const result = jobFrontendCommit(mode);
    syncToolbar();
    if (bar && result.changed) showReloader(bar, result.label);
    else if (bar) removeBar();
    if (result.overridden && typeof setStatus === 'function') {
        setStatus('已记住「' + result.label + '」，移除地址栏的 ?ui= 参数后生效');
    }
    return result.mode;
}

function show() {
    if (document.getElementById(ASK_ID)) return;

    const bar = mk('div', 'jfa-bar');
    bar.id = ASK_ID;
    bar.setAttribute('role', 'dialog');
    bar.setAttribute('aria-label', '选择界面外观');

    const title = mk('div', 'jfa-title', '选择界面');
    const desc = mk('div', 'jfa-desc', '切换后页面会自动刷新。以后可以从工具栏的「界面」重新选择。');
    const row = mk('div', 'jfa-row');
    const current = jobFrontendMode();
    for (const mode of JOB_FRONTENDS) {
        const selected = mode.id === current;
        const pick = mk('button', selected ? 'jfa-btn jfa-primary' : 'jfa-btn', mode.label + (selected ? '（当前）' : ''));
        pick.type = 'button';
        pick.id = 'jobFrontendPick' + mode.id.charAt(0).toUpperCase() + mode.id.slice(1);
        pick.title = mode.description || mode.label;
        pick.onclick = () => choose(mode.id);
        row.appendChild(pick);
    }

    const close = mk('button', 'jfa-close', '✕');
    close.type = 'button';
    close.id = 'jobFrontendAskClose';
    close.title = '保持当前界面，不再提示';
    close.onclick = function () { markAsked(); removeBar(); };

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

const TOOLBAR_ID = 'jobFrontendBtn';

function syncToolbar() {
    const b = document.getElementById(TOOLBAR_ID);
    if (!b) return;
    b.textContent = '🌿 界面：' + jobFrontendLabel(jobFrontendMode());
    b.title = jobFrontendOverride() ? '选择默认界面，本次仍使用地址栏指定的界面' : '选择界面或导入前端扩展';
}

function onToolbarClick() {
    const dialog = document.getElementById('jobFrontendPicker');
    // 旧版 WebView 可在高级设置中使用原生下拉框。
    if (typeof dialog?.showModal !== 'function') return jobOpenAdv();

    jobThemeEditor.open(renderChoices);
    dialog.showModal();
    dialog.querySelector('[aria-pressed="true"]').focus();
}

function renderChoices(focusId) {
    const dialog = document.getElementById('jobFrontendPicker');
    const current = jobFrontendMode();
    const list = document.getElementById('jobFrontendChoices');
    list.replaceChildren();
    for (const mode of JOB_FRONTENDS) {
        const pick = mk('button', 'jf-option jf-' + mode.id);
        pick.type = 'button';
        pick.setAttribute('aria-pressed', String(mode.id === current));
        const text = mk('span', '', mode.label);
        if (mode.description) text.appendChild(mk('small', '', mode.description));
        pick.appendChild(text);
        pick.onclick = () => { dialog.close(); choose(mode.id); };
        if (mode.theme || mode.pack) {
            const item = mk('div', mode.pack ? 'jt-entry ju-pack' : 'jt-entry');
            const edit = mk('button', 'jt-edit', mode.pack ? '管理' : '编辑');
            edit.type = 'button';
            edit.setAttribute('aria-label', edit.textContent + '「' + mode.label + '」');
            edit.onclick = () => mode.pack ? jobThemeEditor.manage(mode) : jobThemeEditor.edit(mode);
            if (mode.theme) jobThemes.apply(item, mode.theme);
            item.append(pick, edit);
            list.appendChild(item);
        } else list.appendChild(pick);
        if (mode.id === focusId) pick.focus();
    }
    document.getElementById('jobFrontendHelp').textContent = jobFrontendOverride()
        ? '地址栏已指定本次界面。新选择会在移除 ?ui= 参数后生效。'
        : '界面保存在当前浏览器。切换内置样式时可能会刷新。';
}

function bindToolbar() {
    const b = document.getElementById(TOOLBAR_ID);
    if (!b) return;
    b.addEventListener('click', onToolbarClick);
    const dialog = document.getElementById('jobFrontendPicker');
    if (typeof dialog?.showModal === 'function') {
        document.getElementById('jobFrontendClose').onclick = () => dialog.close();
        dialog.onclick = e => { if (e.target === dialog) dialog.close(); };
    } else {
        b.setAttribute('aria-controls', 'jobAdvModal');
    }
    syncToolbar();
}

window.jobSetFrontendMode = choose;
window.jobFrontendBindToolbar = bindToolbar;
window.jobFrontendSyncToolbar = syncToolbar;
})();

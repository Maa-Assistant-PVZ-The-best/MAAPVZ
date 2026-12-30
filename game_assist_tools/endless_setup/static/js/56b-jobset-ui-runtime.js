// 只在独立文档中运行界面包。宿主不解析扩展的 HTML、样式或脚本。
const jobUiRuntime = (() => {
    'use strict';
    const byId = id => document.getElementById(id);
    const workspace = byId('jobUiWorkspace');
    const stage = byId('jobUiStage');
    const back = byId('jobUiReturn');
    let active = null;

    // 此函数作为源码放进隔离文档，不能引用外层作用域。
    function bootstrap() {
        'use strict';
        const nonce = document.currentScript.nonce;
        window.addEventListener('message', event => {
            if (event.source !== parent || !event.ports[0]) return;
            const port = event.ports[0];
            const { pack } = event.data;
            let state = event.data.state;
            const pending = new Map(), subscribers = new Set();
            let sequence = 0;
            const report = text => port.postMessage({ fault: String(text).slice(0, 240) });
            window.addEventListener('error', e => report(e.message || '脚本运行出错'));
            window.addEventListener('unhandledrejection', e => report(e.reason?.message || e.reason));
            port.onmessage = ({ data }) => {
                const request = pending.get(data.id);
                if (request) pending.delete(data.id);
                if (data.error) {
                    request?.reject(new Error(data.error));
                    return;
                }
                state = data.state;
                request?.resolve(state);
                if (data.changed) for (const subscriber of subscribers) subscriber(state);
            };
            // 只允许由用户在此界面发起编辑，加载脚本或响应状态变化时不自动执行命令。
            let gesture = -Infinity;
            for (const type of ['click', 'change', 'keydown', 'pointerdown', 'pointerup', 'drop', 'contextmenu']) {
                document.addEventListener(type, e => {
                    if (e.isTrusted) gesture = performance.now();
                }, true);
            }
            window.MaaPvz = Object.freeze({
                getState: () => state,
                subscribe(fn) {
                    subscribers.add(fn);
                    fn(state);
                    return () => subscribers.delete(fn);
                },
                run(action, args = {}) {
                    return new Promise((resolve, reject) => {
                        if (performance.now() - gesture > 1500) throw new Error('请从界面上的点击或键盘操作发起命令。');
                        const id = ++sequence;
                        port.postMessage({ id, action, args });
                        pending.set(id, { resolve, reject });
                    });
                },
                native() { port.postMessage({ native: true }); }
            });
            const style = document.createElement('style');
            style.textContent = pack.css;
            document.head.appendChild(style);
            document.body.innerHTML = pack.html;
            const script = document.createElement('script');
            script.nonce = nonce;
            script.textContent = pack.js;
            document.body.appendChild(script);
            port.postMessage({ ready: true });
        }, { once: true });
    }

    function frameDocument() {
        const nonce = crypto.getRandomValues(new Uint32Array(4)).join('');
        const policy = "default-src 'none'; base-uri 'none'; form-action 'none'; frame-src 'none'; " +
            "script-src 'nonce-" + nonce + "'; style-src 'unsafe-inline'; img-src data:; font-src data:";
        return '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">' +
            '<meta http-equiv="Content-Security-Policy" content="' + policy + '">' +
            '<meta name="referrer" content="no-referrer"><meta name="viewport" content="width=device-width,initial-scale=1">' +
            '</head><body><script nonce="' + nonce + '">(' + bootstrap.toString() + ')();</script></body></html>';
    }

    function visible(show) {
        workspace.hidden = !show;
        back.hidden = show || !active;
        document.body.classList.toggle('ju-on', show);
        // 植物与局外选卡弹窗也在 .app 下，只禁用被覆盖的原生操作区。
        for (const element of document.querySelectorAll('.app > :is(h1, .toolbar, #jobsetPanel, .flex-row, #mAppHead, #mNav, #seqToggle)')) {
            element.inert = show;
        }
        if (show) active.frame.focus();
    }

    function stop() {
        if (!active) return;
        clearTimeout(active.timeout);
        clearTimeout(active.refresh);
        active.port.close();
        active.observer.disconnect();
        active = null;
        stage.replaceChildren();
        visible(false);
    }

    function fail(reason) {
        stop();
        if (!jobFrontendOverride()) jobFrontendSet('classic');
        jobFrontendSyncToolbar();
        byId('jobFrontendBtn').click();
        jobThemeEditor.error('前端运行失败，已恢复内置编辑器。' + reason);
    }

    function snapshot() {
        const state = jobUiActions.snapshot();
        const dirty = byId('jobDirtyBadge')?.classList.contains('on');
        byId('jobUiStatus').textContent = state.name || '未命名作业集';
        byId('jobUiSave').textContent = dirty ? '保存 *' : '保存';
        return state;
    }

    function update(id, force = false) {
        const state = snapshot();
        const signature = JSON.stringify(state);
        const changed = force || signature !== active.signature;
        if (id || changed) active.port.postMessage({ id, state, changed });
        active.signature = signature;
    }

    function receive({ data }) {
        if (!active || !data) return;
        if (data.fault) return fail(data.fault);
        if (data.ready) {
            clearTimeout(active.timeout);
            active.ready = true;
            update();
            return;
        }
        if (!active.ready || workspace.hidden) return;
        if (data.native) {
            visible(false);
            return;
        }
        if (!Number.isSafeInteger(data.id)) return;
        try {
            jobUiActions.run(data.action, data.args);
            update(data.id);
        } catch (e) {
            active.port.postMessage({ id: data.id, error: e.message || '操作未完成。' });
        }
    }

    function activate(mode) {
        stop();
        if (!mode.pack) return;
        try {
            const frame = document.createElement('iframe');
            frame.title = mode.label + ' · 作业集扩展界面';
            frame.setAttribute('sandbox', 'allow-scripts');
            frame.referrerPolicy = 'no-referrer';
            const channel = new MessageChannel();
            // 内置弹窗异步写回后刷新扩展。多次 DOM 更新合并读取，避免常驻轮询。
            const observer = new MutationObserver(() => {
                if (!active?.ready || workspace.hidden || active.refresh) return;
                active.refresh = setTimeout(() => {
                    active.refresh = null;
                    if (!workspace.hidden) update();
                }, 80);
            });
            const session = { frame, port: channel.port1, observer };
            active = session;
            session.timeout = setTimeout(() => fail('扩展没有按时启动。'), 6000);
            channel.port1.onmessage = event => {
                if (session === active) receive(event);
            };
            let connected = false;
            frame.onload = () => {
                if (active !== session) return;
                if (connected) return fail('扩展页面发生跳转。');
                connected = true;
                const state = snapshot();
                session.signature = JSON.stringify(state);
                frame.contentWindow.postMessage({ pack: mode.pack, state }, '*', [channel.port2]);
            };
            observer.observe(document.querySelector('.app'), { subtree: true, childList: true, attributes: true, characterData: true });
            byId('jobUiName').textContent = mode.label;
            frame.srcdoc = frameDocument();
            stage.appendChild(frame);
            visible(true);
        } catch (e) { fail(e.message); }
    }

    async function start() {
        if (!(await jobUiLibrary.ready)) return;
        jobFrontendSyncThemes();
        jobFrontendSyncToolbar();
        const mode = jobFrontendDefinition(jobFrontendMode());
        if (mode.pack) activate(mode);
    }

    function resume() {
        if (!active || !workspace.hidden || jobAnyModalOpen()) return;
        visible(true);
        update(undefined, true);
    }
    back.onclick = resume;
    byId('jobUiNative').onclick = () => visible(false);
    byId('jobUiChoose').onclick = () => byId('jobFrontendBtn').click();
    byId('jobUiOpen').onclick = () => byId('jobPickBtn').click();
    byId('jobUiSave').onclick = () => byId('jobSaveBtn').click();
    return { start, activate, resume };
})();

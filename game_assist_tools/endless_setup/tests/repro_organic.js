// ============================================================
// 「有机」前端回归（repro_organic.js）—— 不开浏览器，只跑门控与装配
//
// ★ 这套测什么（也是这一层最容易出事的三件事）：
//   ① **经典模式零副作用**：48~51 一个都不装配、不注入 CSS、不加 body 类；
//   ② **有机模式能装起来**：17 注入 organic.css + body.ob-on，
//      48 建 window.OB、49 建 window.obOrbit、50 接管 OB.loader、51 建 window.obMobile；
//   ③ **两套手机壳互斥**：有机模式下 44 必须直接 return（不定义 jobMobileDiag）。
//   外加两条"别退回离线版"的约定：49 不许运行时 push 登记表；教程锚点只在有机模式改。
//
// ★ 为什么用假 DOM 而不是真浏览器：本环境跑不了无头浏览器（HANDOFF §7）。
//   假 DOM 只提供**加载期**真正会被摸到的节点，不追求完整；样式/动画仍然要靠人眼。
//
// 运行：node tests\repro_organic.js
// ============================================================
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const H = require('./harness');

const ok = H.ok;
const ROOT = path.join(__dirname, '..');
const JSDIR = path.join(ROOT, 'static', 'js');
const readJs = function (f) { return fs.readFileSync(path.join(JSDIR, f), 'utf8'); };

function section(t) { console.log('\n' + t); }

// ---- 假 DOM：只造加载期会用到的那些节点 ----
function makeSandbox(opts) {
    const store = Object.assign({}, opts && opts.store);
    const reg = {};
    const doc = {
        body: H.mkEl('body', reg),
        head: H.mkEl('head', reg),
        documentElement: H.mkEl('html', reg),
        createElement: function (t) { return H.mkEl(t, reg); },
        createTextNode: function (t) { return { nodeType: 3, textContent: String(t) }; },
        getElementById: function (id) { return reg[id] || null; },
        querySelector: function () { return null; },
        querySelectorAll: function () { return []; },
        _h: {},
        addEventListener: function (t, fn) { (doc._h[t] = doc._h[t] || []).push(fn); },
        removeEventListener: function (t, fn) {
            const a = doc._h[t] || [];
            const i = a.indexOf(fn);
            if (i !== -1) a.splice(i, 1);
        },
        listeners: function (t) { return doc._h[t] || []; },
        dispatchEvent: function (ev) {
            (doc._h[ev.type] || []).forEach(function (fn) { fn(ev); });
            return true;
        },
    };
    // 有机层启动时会直接摸的节点（其余一律 null，靠各文件自己的判空）
    ['jobPickModal', 'plantPicker', 'plantPickerBody', 'plantSearch',
        'seqDrawer', 'seqToggle'].forEach(function (id) {
            const n = H.mkEl('div', reg);
            n.id = id;
            doc.body.appendChild(n);
        });
    // 植物选择器的关闭按钮必须有 parentNode（48 的 buildSwitch 会 insertBefore）
    const close = H.mkEl('button', reg);
    close.id = 'plantPickerClose';
    reg['plantPicker'].appendChild(close);

    const sb = {
        console: console,
        document: doc,
        location: { search: '', reload: function () { /* 测试里不真的刷新 */ } },
        localStorage: {
            getItem: function (k) { return Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null; },
            setItem: function (k, v) { store[k] = String(v); },
        },
        MutationObserver: function () { this.observe = function () { }; this.disconnect = function () { }; },
        ResizeObserver: function () { this.observe = function () { }; },
        matchMedia: function () { return { matches: false, addEventListener: function () { } }; },
        addEventListener: function () { }, removeEventListener: function () { },
        requestAnimationFrame: function () { return 0; }, cancelAnimationFrame: function () { },
        setTimeout: (opts && opts.immediateTimers)
            ? function (fn) { fn(); return 0; }
            : setTimeout,
        clearTimeout: clearTimeout,
        getComputedStyle: function () { return { position: 'static' }; },
        performance: { now: function () { return 0; } },
        navigator: {},
        URLSearchParams: URLSearchParams,
        // 业务函数桩：只要"存在"，本测试不验证它们的行为
        setStatus: function () { },
        JOB_MODAL_SELECTORS: [],
        jobTables: [],
        jobMeta: {},
        plantPickList: [],
        plantPickIndex: 0,
        currentTable: 0,
        jobRenderTabs: function () { },
        jobRenderPlantGrid: function () { },
        jobOpenPicker: function () { },
        jobRenderJobPicker: function () { },
        jobOpenJobPicker: function () { },
        jobLoadTable: function () { },
        jobLayoutDel: function () { },
        jobRenderSeqChains: function () { },
        jobSaveCurrentBoard: function () { },
        jobTableName: function () { return '表'; },
        jobCoverText: function () { return ''; },
        jobFindPlant: function () { return null; },
        jobImportJobset: function () { },
        jobCycleTable: function () { },
        jobSaveLocal: function () { },
    };
    const ctx = vm.createContext(sb);
    sb.window = sb;
    sb.globalThis = sb;
    return { sb: sb, ctx: ctx, reg: reg, store: store, doc: doc };
}

function run(ctx, file) {
    vm.runInContext(readJs(file), ctx, { filename: file });
}

// ============================================================
section('1. 经典模式（默认）：有机层一个都不装配');
{
    const s = makeSandbox({ store: {} });
    run(s.ctx, '17-frontend-mode.js');
    ok(s.sb.jobFrontendMode() === 'classic', '默认模式 = classic');
    ok(s.sb.jobFrontendIsOrganic() === false, 'jobFrontendIsOrganic() = false');
    ok(!s.doc.body.classList.contains('ob-on'), 'body 上没有 ob-on');
    ok(s.doc.head.children.length === 0, 'head 里没有注入 organic.css（经典模式零字节）');

    const beforeStatus = s.sb.setStatus;
    run(s.ctx, '48-organic-core.js');
    run(s.ctx, '49-organic-sequence.js');
    run(s.ctx, '50-organic-loader.js');
    run(s.ctx, '51-organic-mobile.js');
    ok(s.sb.OB === undefined, '48 没建 window.OB');
    ok(s.sb.obOrbit === undefined, '49 没建 window.obOrbit');
    ok(s.sb.obMobile === undefined, '51 没建 window.obMobile');
    ok(s.sb.setStatus === beforeStatus, 'setStatus 没被包一层（经典版状态栏原封不动）');
    ok(s.doc.head.children.length === 0, '仍然没有注入任何样式/脚本');
}

// ============================================================
section('2. 有机模式：门控放开，四块依次装配');
{
    const s = makeSandbox({ store: { jobFrontend: 'organic' } });
    // 教程步骤表（36 的形状）+ 两条待改的锚点
    s.sb.JOB_GUIDE_STEPS = [{
        title: '链条', interactive: {
            stages: [
                { targetSel: '#seqToggle', html: '旧文案', next: 'click' },
                { targetSel: '#seqDrawer', html: '旧文案2', next: 'done' },
            ]
        }
    }];
    run(s.ctx, '17-frontend-mode.js');
    ok(s.sb.jobFrontendIsOrganic() === true, 'jobFrontendIsOrganic() = true');
    ok(s.doc.body.classList.contains('ob-on'), 'body 挂上了 ob-on');
    const link = s.doc.head.children.filter(function (n) { return n.tagName === 'link'; })[0];
    ok(!!link && String(link.href).indexOf('organic.css') !== -1, '17 注入了 organic.css');

    run(s.ctx, '48-organic-core.js');
    ok(!!s.sb.OB && typeof s.sb.OB.loadThree === 'function', '48 建好 window.OB + loadThree');
    const three = s.doc.head.children.filter(function (n) { return n.tagName === 'script'; })
        .map(function (n) { return String(n.src); }).join(',');
    ok(three.indexOf('three.min.js') !== -1, '48 启动时懒加载 three.min.js（不内嵌）');

    run(s.ctx, '49-organic-sequence.js');
    ok(!!s.sb.obOrbit && typeof s.sb.obOrbit.open === 'function', '49 建好 window.obOrbit');
    const stages = s.sb.JOB_GUIDE_STEPS[0].interactive.stages;
    ok(stages[1].targetSel === '#orbStage .orb-bar', '教程锚点 #seqDrawer → #orbStage .orb-bar');
    ok(stages[0].html.indexOf('顺序链视图') !== -1, '教程 #seqToggle 文案改成"进入顺序链视图"');

    run(s.ctx, '50-organic-loader.js');
    ok(s.sb.OB.loader.length === 2, '50 接管 OB.loader（host, kind）');

    run(s.ctx, '51-organic-mobile.js');
    ok(!!s.sb.obMobile && typeof s.sb.obMobile.go === 'function', '51 建好 window.obMobile');
}

// ============================================================
section('3. 两套手机壳互斥：有机模式下 44 直接 return');
{
    const s = makeSandbox({ store: { jobFrontend: 'organic' } });
    run(s.ctx, '17-frontend-mode.js');
    run(s.ctx, '44-jobset-mobile.js');
    ok(s.sb.jobMobileDiag === undefined, '44 没定义 jobMobileDiag（经典壳没装配）');
    ok(s.sb.jobMobileActive === undefined, '44 没定义 jobMobileActive');
    ok(!s.doc.body.classList.contains('m-app'), '44 没给 body 挂 m-app');
}
{
    const s = makeSandbox({ store: {} });
    run(s.ctx, '17-frontend-mode.js');
    run(s.ctx, '44-jobset-mobile.js');
    ok(typeof s.sb.jobMobileDiag === 'function', '经典模式下 44 照常装配（jobMobileDiag 在）');
}

// ============================================================
section('4. 别退回离线版的三条约定（源码级）');
{
    const src49 = readJs('49-organic-sequence.js');
    ok(src49.indexOf("JOB_MODAL_SELECTORS.push('#orbStage.on')") === -1,
        '49 没有运行时 push 登记表（改由 27e 静态登记）');
    const src27e = readJs('27e-jobset-hotkeys.js');
    ok(src27e.indexOf("'#orbStage.on'") !== -1, '27e 的 JOB_MODAL_SELECTORS 里有 #orbStage.on');
    const src17 = readJs('17-frontend-mode.js');
    ok(src17.indexOf('/static/css/organic.css') !== -1, '17 是 organic.css 的唯一注入点');
    const baseCss = fs.readFileSync(path.join(ROOT, 'static', 'css', 'base.css'), 'utf8');
    ok(/body\.ob-seq #shutdownWrap\s*\{[^}]*display:\s*none/.test(baseCss),
        '舞台开着时隐藏「✕ 关闭后台」（它是 z-index 10100，会压住右上角「批量台账」）');
    ok(readJs('index.html'.replace('index.html', '48-organic-core.js')).indexOf('__OFFLINE_ASSETS') !== -1,
        '48 仍兼容离线版的 assetURL（仓库里没有那个全局，走原路径）');
}

// ============================================================
section('5. 首次「选界面」提示（18）：教学看完才问一次，选完记住');
{
    const src36 = readJs('36-jobset-guide.js');
    ok(src36.indexOf("dispatchEvent(new CustomEvent('job-guide-done'))") !== -1,
        '36 在教学看完时派 job-guide-done（唯一出口 jobGuideDone）');
    ok((src36.match(/jobGuideDone\(\)/g) || []).length >= 3,
        '两个完成点都调了 jobGuideDone()（静态课题「看完了」+ 交互指引「完成」）');

    // ① 第一次：教学完成后应弹，且只弹一次
    //    immediateTimers：18 会等 420ms 让教学气泡淡出，测试里直接把定时器跑成立即
    const s = makeSandbox({ store: {}, immediateTimers: true });
    run(s.ctx, '17-frontend-mode.js');
    run(s.ctx, '18-frontend-ask.js');
    ok(s.doc.listeners('job-guide-done').length === 1, '18 挂上了 job-guide-done 监听');
    ok(!s.doc.getElementById('jobFrontendAsk'), '没人看完教学之前不弹（不打扰首屏）');

    s.doc.dispatchEvent({ type: 'job-guide-done' });      // 模拟 36 派事件
    ok(!!s.doc.getElementById('jobFrontendAsk'), '教学看完后弹出「选界面」条');
    ok(!!s.doc.getElementById('jobFrontendPickClassic') && !!s.doc.getElementById('jobFrontendPickOrganic'),
        '两个选项都在（经典 / 有机）');
    ok(s.sb.jobFrontendAsk() === true, '再问一次仍是 pending（还没选）');

    // ② 选有机：存偏好 + 记住已问 + **自动刷新**（用户实报「切换后不会刷新」）
    let reloads = 0;
    s.sb.location.reload = function () { reloads++; };
    s.doc.getElementById('jobFrontendPickOrganic').onclick();
    ok(s.store.jobFrontend === 'organic', '选择写进 localStorage["jobFrontend"] = organic');
    ok(s.store.jobFrontendAsked === '1', '记下已问过（不会再弹第二次）');
    ok(reloads === 1, '切换后**自动刷新**（不再需要手动 Ctrl+F5）');
    ok(!!s.doc.getElementById('jobFrontendReload'), '同时留一颗「立即刷新」兜底（被 beforeunload 拦下时用）');
    const barNow = s.doc.getElementById('jobFrontendAsk');
    ok(barNow.children.every(function (n) { return n.id !== 'jobFrontendPickClassic'; }),
        '选项按钮已收起（只剩刷新/稍后）');

    // ②b 选「经典」= 当前就是经典 -> 什么都不刷（选择没变就别白刷一次）
    {
        const s0 = makeSandbox({ store: {}, immediateTimers: true });
        let r0 = 0;
        s0.sb.location.reload = function () { r0++; };
        run(s0.ctx, '17-frontend-mode.js');
        run(s0.ctx, '18-frontend-ask.js');
        s0.doc.dispatchEvent({ type: 'job-guide-done' });
        s0.doc.getElementById('jobFrontendPickClassic').onclick();
        ok(s0.store.jobFrontendAsked === '1', '按「经典」也算问过了（不再弹）');
        ok(r0 === 0, '没换壳（经典->经典）就不刷新');
    }

    // ③ 已问过 -> 不再弹
    const s2 = makeSandbox({ store: { jobFrontendAsked: '1' }, immediateTimers: true });
    run(s2.ctx, '17-frontend-mode.js');
    run(s2.ctx, '18-frontend-ask.js');
    s2.doc.dispatchEvent({ type: 'job-guide-done' });
    ok(!s2.doc.getElementById('jobFrontendAsk'), '问过之后不再弹（想改去 ⚙ 高级设置）');

    // ④ 地址栏 ?ui= 临时指定时也不弹（那是调试用的一次性覆盖）
    const s3 = makeSandbox({ store: {}, immediateTimers: true });
    s3.sb.location.search = '?ui=organic';
    run(s3.ctx, '17-frontend-mode.js');
    run(s3.ctx, '18-frontend-ask.js');
    s3.doc.dispatchEvent({ type: 'job-guide-done' });
    ok(!s3.doc.getElementById('jobFrontendAsk'), '?ui= 覆盖时不弹（不写存储、不打扰）');
}

// ============================================================
section('6. 工具栏快捷开关：「📋 总览」右边那颗（jobFrontendBtn）');
{
    const html = fs.readFileSync(path.join(ROOT, 'static', 'index.html'), 'utf8');
    const iOverview = html.indexOf('id="jobOverviewBtn"');
    const iSwitch = html.indexOf('id="jobFrontendBtn"');
    ok(iOverview !== -1 && iSwitch > iOverview, 'index.html 里按钮就在「📋 总览」后面');
    ok(html.indexOf('🌿 界面：经典') !== -1, '初始标签是「🌿 界面：经典」（默认经典）');
    ok(readJs('29-jobset-init.js').indexOf('jobFrontendBindToolbar') !== -1,
        '29 的 jobInit 会绑定这颗按钮');

    const s = makeSandbox({ store: {}, immediateTimers: true });
    const btn = H.mkEl('button', s.reg);
    btn.id = 'jobFrontendBtn';
    s.doc.body.appendChild(btn);
    let reloads = 0;
    s.sb.location.reload = function () { reloads++; };
    run(s.ctx, '17-frontend-mode.js');
    run(s.ctx, '18-frontend-ask.js');
    ok(typeof s.sb.jobFrontendCommit === 'function', '17 提供唯一写入口 jobFrontendCommit（存 + 自动刷新）');
    s.sb.jobFrontendBindToolbar();
    ok(btn.textContent === '🌿 界面：经典', '标签同步成当前那套（经典）');
    ok(!btn.classList.contains('jf-organic'), '经典态没有淡绿底');

    btn.listeners('click')[0]();               // 点一下 = 切到另一套
    ok(s.store.jobFrontend === 'organic', '点一下写进 localStorage = organic');
    ok(btn.textContent === '🌿 界面：有机', '点了之后标签立刻变成有机');
    ok(btn.classList.contains('jf-organic'), '有机态挂上 jf-organic（淡绿）');
    ok(reloads === 1, '点完自动刷新（不用手动 Ctrl+F5）');

    btn.listeners('click')[0]();               // 再点一下切回来
    ok(s.store.jobFrontend === 'classic', '再点一下切回经典');
    ok(reloads === 2, '切回来也自动刷新');

    s.sb.jobFrontendBindToolbar();             // 幂等：jobInit 可能跑多次
    ok(btn.listeners('click').length === 1, '重复 bindToolbar 不会重复挂监听');
}

H.done('有机前端：门控 / 装配 / 互斥');

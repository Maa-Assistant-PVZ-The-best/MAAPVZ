// ============================================================
// 「有机」前端回归（repro_organic.js）—— 不开浏览器，跑门控、装配与手机交互
//
// ★ 这套测什么：
//   ① **经典模式零副作用**：48~51 一个都不装配、不注入 CSS、不加 body 类；
//   ② **有机模式能装起来**：17 注入 organic.css + body.ob-on，
//      48 建 window.OB、49 建 window.obOrbit、50 接管 OB.loader、51 建 window.obMobile；
//   ③ **两套手机壳互斥**：有机模式下 44 必须直接 return（不定义 jobMobileDiag）。
//   ④ **手机擦除状态**：选卡、取消和切换棋盘时，按钮高亮与实际点击一致。
//   外加两条"别退回离线版"的约定：49 不许运行时 push 登记表；教程锚点只在有机模式改。
//
// ★ 为什么用假 DOM 而不是真浏览器：本环境跑不了无头浏览器（HANDOFF §7）。
//   假 DOM 只提供测试用到的节点，不追求完整；样式/动画仍然要靠人眼。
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
    ['jobPickModal', 'plantPicker', 'plantPickerBody', 'plantSearch', 'plantReplacePanel', 'plantGrid',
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
    ok(stages[1].targetSel === '#jobBlockEditor .jb-head' && stages[1].html.includes('添加链条'), '旧教程指向种植顺序的链条设置');
    ok(stages[0].html.includes('种植顺序') && stages[0].html.includes('参数'), '教程说明同页调整动作顺序和参数');

    run(s.ctx, '50-organic-loader.js');
    ok(s.sb.OB.loader.length === 2, '50 接管 OB.loader（host, kind）');
    s.doc.body.classList.add('m-app');
    const host = s.doc.createElement('div');
    for (const kind of ['plant', 'layout', 'world', 'outer']) s.sb.OB.loader(host, kind);
    ok(!host.children.length, '手机端连续选卡跳过装饰动画');
    s.sb.OB.loader(host, 'chain');
    ok(host.children.length === 1 && host.children[0].innerHTML.includes('接通种植顺序'), '手机顺序入口保留原加载动画');
    const reduced = s.sb.OB.reduced;
    s.sb.OB.reduced = () => true;
    s.sb.OB.loader(host, 'chain');
    ok(host.children.length === 1, '减少动画模式下跳过顺序页进场动画');
    s.sb.OB.reduced = reduced;
    s.doc.body.classList.remove('m-app');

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

// ============================================================
section('7. 手机端：选卡、取消与切换棋盘时，擦除高亮和实际点击必须一致');
{
    const { sb, ctx, reg, doc } = makeSandbox({ store: { jobFrontend: 'organic' }, immediateTimers: true });
    run(ctx, '17-frontend-mode.js');
    run(ctx, '22-jobset-chain.js');
    run(ctx, '27e-jobset-hotkeys.js');
    run(ctx, '48-organic-core.js');
    // harness 不解析 innerHTML，补上 51 顶栏和工具坞的子节点。
    const parts = { b: H.mkEl('b'), small: H.mkEl('small'), '.md-slots': H.mkEl('div'), '.md-tools': H.mkEl('div'), '.ms-card': H.mkEl('div') };
    doc.createElement = function (tag) {
        const n = H.mkEl(tag, reg);
        if (tag === 'header' || tag === 'div') n.querySelector = sel => parts[sel] || null;
        return n;
    };
    ['mNav', 'colBoard', 'tabHeaders'].forEach(id => { doc.createElement('div').id = id; });
    let changed, media, layouts = 0;
    const mq = { matches: true, addEventListener(type, fn) { if (type === 'change') changed = fn; } };
    Object.assign(sb, {
        matchMedia: query => { media = query; return mq; },
        requestAnimationFrame(fn) { fn(); return 0; },
        MouseEvent: function (type) { this.type = type; },
        obOrbit: { isOpen: () => false }, scrollTo() {},
        jobTables: [{ slots: { 1: '向日葵' } }, { slots: {} }],
        jobArmedSlot: 0, jobSlotNameCtx: (t, i) => t.slots[i],
        jobSlotCycleList: () => [1, 2], jobBlockSkipped: b => !b.enabled,
        jobLoadTable(i) { sb.currentTable = i; },
        jobRenderSlots() {}, jobRenderPlantGrid() {}, jobHideCellDetail() {}, jobOpenLayout() { layouts++; },
        jobSyncNormalSlotPlant: () => false, jobOpenBoardMoreList() {},
    });
    run(ctx, '51-organic-mobile.js');
    const tool = act => [...parts['.md-tools'].children, ...reg.mDock.children].find(b => b.dataset.act === act);
    const tap = target => reg.mDock.dispatchEvent({ type: 'click', target });
    function startErase() {
        sb.obMobile.go('board');  // 每个场景从未开启擦除开始
        tap(tool('erase'));
    }
    const cell = H.mkEl('div');
    cell.closest = () => cell;
    let erased = 0;
    cell.addEventListener('contextmenu', () => erased++);
    function checkErase(expected, msg) {
        const active = tool('erase').classList.contains('on');
        let stopped = false;
        erased = 0;
        reg.colBoard.dispatchEvent({ type: 'click', target: cell, stopPropagation() { stopped = true; }, preventDefault() {} });
        H.eq([active, stopped, erased], [expected, expected, expected ? 1 : 0], msg);
    }
    startErase();
    checkErase(true, '主动开启擦除后，点击一次仅触发一次右键');
    tap(parts['.md-slots'].children[1]);
    vm.runInContext("plantPickList = [{ name: '豌豆射手' }]", ctx);
    sb.jobConfirmPick();
    ok(sb.jobArmedSlot === 2 && sb.jobTables[0].slots[2] === '豌豆射手', '从空槽选卡后自动选中槽 2');
    checkErase(false, '选完植物后，棋盘点击交给落子逻辑');
    startErase();
    tap(parts['.md-slots'].children[2]);
    sb.jobClosePicker();
    checkErase(false, '打开空槽后取消选卡也退出擦除');
    startErase();
    tap(tool('more'));
    checkErase(false, '打开更多后未选动作，按钮也取消高亮');
    startErase();
    sb.jobCycleSlot(1);
    checkErase(false, '快捷键切到植物后退出擦除');
    startErase();
    doc.dispatchEvent({ type: 'ob:seq', detail: true });
    doc.dispatchEvent({ type: 'ob:seq', detail: false });
    checkErase(false, '从顺序页返回棋盘后退出擦除');
    startErase();
    sb.jobLoadTable(1);
    checkErase(false, '换表不会把擦除模式带到新棋盘');
    startErase();
    reg.tabHeaders.dispatchEvent({ type: 'click' });
    checkErase(false, '切普通关和 boss 关时退出擦除');

    ok(media === '(max-width: 900px), (pointer: coarse) and (max-width: 1180px)', '安卓横屏与经典皮肤共用断点');
    const layout = H.mkEl('button');
    layout.dataset.act = 'layout';
    reg.mTop.dispatchEvent({ type: 'click', target: layout });
    ok(layouts === 1, '点顶栏表名进入已有布局配置');
    sb.jobTables[0].blockPlan = { blocks: ['先手', '跳过', '补种', '补豆', '备用 <后排>'].map((name, i) =>
        ({id: 'choice-' + i, name, enabled: i !== 1, loop: i === 2, finishing: i === 4})) };
    sb.jobLoadTable(0);
    tap(parts['.md-slots'].children[0]);
    tap(parts['.md-slots'].children[0]);
    ok(reg.mSlotSheet.classList.contains('m-open'), '再点已选槽位打开操作单');
    const choices = () => parts['.ms-card'].children.find(el => el.className === 'ms-seg').children;
    H.eq(choices().map(b => b.textContent),
        ['链 1 · 先手 · 单次', '链 3 · 补种 · 循环', '链 4 · 补豆 · 单次', '链 5 · 备用 <后排> · 收尾', '未编排'],
        '操作单显示链名、原序号和执行类型');
    H.eq(choices().map(b => b.dataset.chainType), ['once', 'loop', 'once', 'end', 'unused'],
        '有机选链按钮和经典下拉框使用同一套类型配色');
    const badge = () => parts['.md-slots'].children[0].children.find(el => el.tagName === 'em');
    const choose = i => reg.mSlotSheet.dispatchEvent({type:'click', target:choices()[i]});
    choose(3);
    ok(parts['.md-slots'].children[0].getAttribute('aria-label').includes('备用 <后排>') &&
        badge().dataset.chainType === 'end', '选择第 5 条链后更新槽位上的目标和收尾角标');
    tap(parts['.md-slots'].children[0]);
    H.eq(choices().map(b => b.getAttribute('aria-pressed')), ['false', 'false', 'false', 'true', 'false'],
        '同类型可有多条链，重新打开时仅勾选当前目标');
    choose(4);
    ok(parts['.md-slots'].children[0].getAttribute('aria-label').includes('未编排') &&
        badge().dataset.chainType === 'unused', '空目标可选，槽位用未编排角标提示暂不执行');
    tap(parts['.md-slots'].children[0]);
    doc.dispatchEvent({ type: 'keydown', key: 'Escape', preventDefault() {} });
    ok(!reg.mSlotSheet.classList.contains('m-open'), 'Esc 关闭槽位操作单');
    tap(parts['.md-slots'].children[0]);
    sb.jobLoadTable(1);
    ok(!reg.mSlotSheet.classList.contains('m-open'), '切换阵容表后不能继续操作旧槽位');

    let timer;
    sb.setTimeout = fn => { timer = fn; return 1; };
    sb.clearTimeout = id => { if (id === 1) timer = null; };
    cell.__tagChild = H.mkEl('span');
    const touch = (type, x) => reg.colBoard.dispatchEvent({ type, target: cell, touches: [{ clientX: x, clientY: 12 }] });
    const nativeContext = () => {
        let stopped = false;
        reg.colBoard.dispatchEvent({ type: 'contextmenu', target: cell, isTrusted: true,
            stopPropagation() { stopped = true; }, preventDefault() {} });
        if (!stopped) erased++;
    };
    erased = 0;
    touch('touchstart', 12);
    timer();
    nativeContext();
    ok(erased === 1, '网页长按先触发时拦截迟到的系统菜单，不重复删除');
    touch('touchstart', 12);
    nativeContext();
    ok(timer === null && erased === 2, '系统菜单先触发时取消长按计时');
    touch('touchstart', 12);
    sb.jobLoadTable(0);
    nativeContext();
    ok(timer === null && erased === 2, '换表后系统补发的右键不能删除新表同一格');
    touch('touchstart', 12);
    cell.isConnected = false;
    timer();
    ok(erased === 2, '旧棋盘重绘后，未到时的长按随旧格子作废');
    cell.isConnected = true;
    touch('touchstart', 12);
    touch('touchmove', 32);
    ok(timer === null, '横向拖动滚动棋盘取消长按');
    startErase();
    touch('touchstart', 12);
    mq.matches = false;
    changed();
    ok(timer === null && !sb.jobMobileActive() && !doc.body.dataset.mtab, '离开触屏布局时取消未完成的手势');
    mq.matches = true;
    changed();
    checkErase(false, '重新进入手机布局后不再擦除');
    ok(reg.colBoard.listeners('touchstart').length === 1, '反复横竖屏切换不重复绑定触摸事件');
    let opened = 0;
    sb.jobOpenBlockEditor = () => opened++;
    sb.obMobile.go('order');
    ok(opened === 1 && doc.body.dataset.mtab === 'board', '有机手机点顺序直达种植顺序，关闭后仍可使用棋盘');

    const stage = doc.createElement('div'), bar = H.mkEl('div');
    stage.id = 'orbStage';
    stage.querySelector = sel => sel === '.orb-bar' ? bar : sel === '.orb-stars' ? bar.children[0] : null;
    doc.dispatchEvent({ type: 'ob:seq', detail: true });
    const stars = bar.children[0];
    stars.remove = () => bar.removeChild(stars);
    stars.dispatchEvent({ type: 'click', stopPropagation() {} });
    ok(stage.classList.contains('orb-list-only') && stars.getAttribute('aria-pressed') === 'false', '可收起星图让出完整步骤列表');
    doc.dispatchEvent({ type: 'ob:seq', detail: false });
    doc.dispatchEvent({ type: 'ob:seq', detail: true });
    ok(bar.children.length === 1 && stage.classList.contains('orb-list-only'), '重开顺序页不重复创建星图按钮，也不丢选择');
    mq.matches = false;
    changed();
    ok(!bar.children.length && !stage.classList.contains('orb-list-only'), '桌面不保留手机星图控制和折叠状态');
    stage.querySelector = sel => sel === '.sq-right.no-gl' ? {} : null;
    mq.matches = true;
    changed();
    doc.dispatchEvent({ type: 'ob:seq', detail: true });
    ok(stage.classList.contains('orb-list-only') && !bar.children.length, '无 WebGL 时直接给步骤列表完整高度');
    stage.querySelector = sel => sel === '.orb-bar' ? bar : sel === '.sq-right.no-gl' ? {} : null;
    stage.classList.add('orb-editing');
    doc.dispatchEvent({ type: 'ob:seq', detail: true });
    ok(!stage.classList.contains('orb-list-only') && bar.children.length === 1, '种植顺序有 Canvas 降级，无 WebGL 也能展开星图');
}

// ============================================================
section('8. 顺序页：拖动途中换表或关闭，不把旧步骤写入当前棋盘');
{
    const { sb, ctx, reg, doc } = makeSandbox({ store: { jobFrontend: 'organic' }, immediateTimers: true });
    run(ctx, '17-frontend-mode.js');
    run(ctx, '48-organic-core.js');
    const list = H.mkEl('div'), bar = H.mkEl('div'), moves = [];
    const parts = { '.sq-list': list, '.orb-bar': bar, '.orb-ledger': H.mkEl('div') };
    parts['.orb-ledger'].querySelector = () => H.mkEl('div');
    doc.createElement = function (tag) {
        const n = H.mkEl(tag, reg);
        n.querySelector = sel => parts[sel] || H.mkEl('div');
        return n;
    };
    doc.createElement('div').id = 'seqChains';
    Object.assign(sb, {
        addEventListener: doc.addEventListener, removeEventListener: doc.removeEventListener,
        CustomEvent: function (type, opts) { this.type = type; this.detail = opts.detail; },
        jobTables: [{ board: 'A' }, { board: 'B' }],
        jobCurrentBoard: () => sb.jobTables[sb.currentTable].board,
        jobCycleTable() { sb.currentTable = 1 - sb.currentTable; },
        jobEnsureSeq() {}, jobGenericActionOfKey: () => null, jobIsPicked: () => false,
        jobResolveSteps: (t, w) => w === 'once' ? [{ kind: 'wait', key: 'wait', ms: 1000 }] : [],
        jobStepId: st => st.key,
        jobMoveStepsToChain(t, board, drag, to) { moves.push([board, drag.which, to]); return true; },
    });
    run(ctx, '49-organic-sequence.js');
    sb.obOrbit.open();
    const next = H.mkEl('button');
    next.parentNode = H.mkEl('div');
    next.parentNode.dataset.k = 'table';
    next.dataset.v = '1';
    const switchTable = () => bar.dispatchEvent({ type: 'click', target: next });
    function press() {
        // 将循环链设为唯一命中的落点，模拟按住单次链的拖柄移过去。
        const [once, , loop] = list.children;
        const main = once.children[1].children[0].children[0], grip = main.children[0];
        main.classList.add('sq-main');
        grip.classList.add('sq-grip');
        main.cloneNode = () => Object.assign(H.mkEl('div'), { remove() { this.parentNode.removeChild(this); } });
        loop.classList.add('sq-stage');
        loop.querySelector = () => loop.children[1];
        list.__qsa = { '.sq-stage:not(.off)': [loop] };
        list.dispatchEvent({ type: 'pointerdown', pointerId: 1, pointerType: 'touch', target: grip, clientX: 0, clientY: 0 });
    }
    const move = () => doc.dispatchEvent({ type: 'pointermove', pointerId: 1, clientX: 10, clientY: 30, preventDefault() {} });
    const release = () => doc.dispatchEvent({ type: 'pointerup', pointerId: 1 });
    press(); move(); release();
    H.eq(moves, [['A', 'once', 'loop']], '正常拖动仍通过原入口跨链一次');
    moves.length = 0;
    press(); move(); switchTable(); release();
    H.eq(moves, [], '拖动中另一指换表，松手不能修改新表');
    press(); switchTable(); move(); release();
    H.eq(moves, [], '刚按下还没移出起拖距离时换表，也取消旧手势');
    press(); move(); sb.obOrbit.close(); release();
    H.eq(moves, [], '拖动中关闭顺序页，松手不再提交');
}

section('删除非当前表时保留正在编辑的棋盘');
{
    const { sb, ctx, doc } = makeSandbox({ store: { jobFrontend: 'organic' } });
    const current = { label: '正在编辑' };
    sb.jobTables = [{ label: '另一张' }, current];
    sb.currentTable = 1;
    let probes = 0;
    sb.jobLayoutDel = i => {
        sb.jobTables.splice(i, 1);
        sb.currentTable = sb.jobTables.indexOf(current);
    };
    run(ctx, '17-frontend-mode.js');
    run(ctx, '48-organic-core.js');
    sb.THREE = {};
    const create = doc.createElement;
    doc.createElement = tag => {
        if (tag === 'canvas') probes++;
        return create(tag);
    };
    sb.jobLayoutDel(0);
    ok(sb.jobTables.length === 1 && sb.jobTables[sb.currentTable] === current, '删除仍落到指定表');
    ok(probes === 0, '删除其它表不为当前棋盘启动碎裂动画');
}
H.done('有机前端：门控 / 装配 / 互斥 / 手机擦除 / 顺序拖动 / 删表');
